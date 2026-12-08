// SPDX-License-Identifier: MIT
// mosquito_submodel.hpp — Vectorised mosquito half of the ABM.
//
// The submodel owns the adult mosquito population as a `MosquitoSoA`. The
// immature stages live in the individual breeding pools (PoolRuntime, plan
// charcas-individuales); the submodel only drives the adults against them.
// `advance_day` is the per-day orchestrator (TP section 8):
//
//   1. pools.bank().advance_day()      — aquatic development and mortality
//   2. collect_emergence()             — pupa -> adult events
//   3. adult pass: gravid search and oviposition into pools
//   4. adult_dispersal() / cascade     — flight of the adults
//   5. adult_mortality()
//
// Determinism
// -----------
// The submodel's `Prng` is the single RNG source for the adults.
#pragma once

#include <cstdint>
#include <functional>
#include <memory>
#include <optional>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

#include "aoi.hpp"
#include "mal_abm_fast/config.hpp"
#include "prng.hpp"
#include "seeding.hpp"
#include "wire.hpp"
#include "mosquito_state.hpp"
#include "aquatic_stages.hpp"
#include "bite_ledger.hpp"
#include "gonotrophic_cycle.hpp"
#include "host_landscape.hpp"
#include "multirate_scheduler.hpp"
#include "swarm_site_field.hpp"
#include "mal_abm_fast/host_landscape.hpp"
#include "mal_abm_fast/wind_field.hpp"
#include "mal_abm_fast/species_params.hpp"
#include "mal_abm_fast/host_cascade.hpp"
#include "mal_abm_fast/round_model.hpp"

namespace mal_abm_fast {

class HumanCompartmentGrid;
class PoolRuntime;
struct TransmissionParams;

/// Egg batch of one oviposition at water temperature `temp_c` (NaN: no modifier).
/// One binomial draw, scaled by the EFD thermal modifier. The clamp to
/// [egg_batch_min, egg_batch_max] applies only to a POSITIVE draw: a draw of 0
/// (temperature outside the EFD range, modifier 0) stays 0 (poblacion-y-charcas §7).
int32_t draw_egg_batch(Prng& rng, const GonotrophicParams& p, float temp_c);

/// Per-day population statistics, populated by advance_day().
struct DailyStats {
    int64_t day             = 0;
    int64_t n_alive         = 0;
    int64_t n_adults        = 0;
    int64_t n_larvae        = 0;
    int64_t n_births        = 0;
    int64_t n_deaths        = 0;
    int64_t n_maturation    = 0;
    int64_t n_females       = 0;
    int64_t n_males         = 0;
    int64_t n_host_seeking  = 0;
    float   eip_frac        = 0.0f;  // fraction of adults with eip >= threshold
    int64_t n_eggs          = 0;     // pooled eggs (pool bank)
    int64_t n_pupae         = 0;     // pooled pupae (pool bank)
    int64_t n_emerged       = 0;     // adults emerged this day
    // G4: gonotrophic cycle stats
    int64_t n_feeding_attempts = 0;
    int64_t n_successful_feeds = 0;
    int64_t n_ovipositions     = 0;  // eggs deposited via gonotrophic cycle
    // Paso 8: male layer, measured at the night pass of the day (before mortality).
    int64_t n_males_no_site         = 0;  // live males with no site (loose or none within reach)
    int64_t n_females_uninseminated = 0;  // live adult females not inseminated yet
    int64_t n_matings               = 0;  // pairs formed tonight (inseminated females)
    int64_t n_males_assigned        = 0;  // males assigned to a site today (births + day-1 seeds)
    int64_t n_sites_occupied        = 0;  // sites with M(s) > 0
    int64_t n_sites_above_reference = 0;  // sites with M(s) >= male_swarm_reference_size
    int64_t swarm_size_max          = 0;  // largest M(s)
    double  swarm_gini              = 0.0;  // Gini index of M(s) over ALL sites (0 = even)
    int64_t n_sites_turnover        = 0;  // sites whose occupied/empty status changed since yesterday
    int64_t n_swarm_arrivals        = 0;  // uninseminated females that reached a capture disc in the window (Paso 8c)
};

/// One pair formed at a swarm site (the rows of the debug `_mating.parquet`).
struct MatingEvent {
    int32_t day = 0;            // 1-based simulated day
    int64_t male_uid = 0;
    int64_t female_uid = 0;
    int32_t swarm_site_id = 0;
};

/// One female-day of the two-phase non-human biting mechanism, kept when the
/// reference log is on (stage C1 of plan individualization-calibracion-picaduras;
/// the calibration package of stage C2 reads it). `truth` is the full cascade's
/// answer to "was there a human round?" (oracle mode only); `q` is the model's
/// probability for the same round (-1 when no model is registered).
struct RoundRecord {
    int64_t uid   = 0;
    int32_t day   = 0;
    float   x     = 0.0f;       ///< metric position at the start of the round
    float   y     = 0.0f;
    uint8_t truth = 0;
    float   q     = -1.0f;
    /// The raw inputs of q at the start of the round (read over the people index of the
    /// phase in course, with the whole vocabulary of D-A): what the package trains on.
    RoundInputs inputs;
};

/// Counters of the two-phase mechanism, accumulated serially (deterministic),
/// written to the run manifest. They let E28 measure the human fraction CONDITIONAL
/// on a human round (h = human / (human + animal of phase 2), plan section 4)
/// apart from the D-F bites, which are not part of it.
struct RoundStats {
    int64_t female_days       = 0;   ///< host-seeking females that took part
    int64_t human_rounds      = 0;   ///< phase 1 said yes (oracle: the cascade landed)
    int64_t no_human_rounds   = 0;   ///< phase 1 said no -> D-F
    int64_t split_animal      = 0;   ///< phase 2 -> animal: jump and meal
    int64_t split_person      = 0;   ///< phase 2 -> person (the cascade's meal)
    int64_t human_meals       = 0;   ///< meals on a person
    int64_t df_encounters     = 0;   ///< D-F: found an animal and bit it (S1)
    int64_t df_misses         = 0;   ///< D-F: no animal found, no bite
    int64_t oracle_human_rounds = 0; ///< reference truth (oracle mode)
    double  jump_distance_sum_m = 0.0; ///< sum of the phase-2 jumps (mean = sum / split_animal)
};

// Probability that a female present in a site's capture disc is inseminated tonight
// (plan §8.1). `M` = males assigned to the site (all, the swarm stimulus reads them);
// `M_disp` = males not yet inseminated at the start of the night (the only ones that
// can pair); `n_present` = females in the disc. Rule "quota" (the plan's current
// rule): cupos = M_disp × p_mate_male_fraction × (M / ref)^(−exponent), shared by the
// females present. Rule "male_detection" (plan §8.1, new): each male that is still
// free detects the female with probability q, so p = 1 − (1 − q)^M_disp; `n_present`
// does not enter.
double swarm_pairing_probability(const MatingCfg& mc, int64_t M, int64_t M_disp,
                                 size_t n_present);

class MosquitoSubmodel {
public:
    MosquitoSubmodel() = default;

    // Seeds the adults of the seeding plan: `n_adults` agents at each
    // instruction's cell centre (stage = adult, ready to disperse on day 1).
    // The immatures of the plan (`n_larvae`) are placed in the pools by the
    // engine and are not seeded here.
    MosquitoSubmodel(const std::vector<SeedInstruction>& adults, uint64_t seed);

    // SCENARIO seeding (plan 13.3): one adult per AgentSpec at the spec's
    // metric positions. `locate` maps a metric (x, y) to its grid cell.
    // Sex, state and infection come from the spec; nothing is drawn from the RNG.
    void seed_scenario(const ScenarioSpec& spec,
                       const std::function<ScenarioCell(double, double)>& locate);

    // Read-only access to the SoA (the submodel owns it; the
    // coordinator reads it for density aggregation).
    const MosquitoSoA& soa() const { return soa_; }

    // Alias used by the native GIF renderer: individuals are drawn one disc
    // per live adult, never an aggregate.
    const MosquitoSoA& agents() const { return soa_; }

    // Mutable access to the SoA (for transmission EIP / infection updates).
    MosquitoSoA& soa_mutable() { return soa_; }

    // Read-only access to the bite ledger (G4).
    const BiteLedger& bite_ledger() const { return bite_ledger_; }
    BiteLedger& bite_ledger_mutable() { return bite_ledger_; }

    // Paso 5: perception cascade. With individual people carrying a spatial
    // index (set_human_compartment_grid + build_spatial_index) and cascade
    // parameters set, host-seeking females fly the cascade.
    void set_cascade(const CascadeParams& p, uint64_t micro_seed) {
        cascade_ = p; cascade_set_ = true; micro_seed_ = micro_seed;
    }
    bool cascade_enabled() const;
    // Threads of the flight pass; the results do not depend on it.
    void set_flight_threads(int n) { flight_threads_ = n > 1 ? n : 1; }
    const CascadeParams& cascade_params() const { return cascade_; }
    uint64_t micro_seed() const { return micro_seed_; }

    // -- Non-human biting: phase 1 heuristic (plan calibracion-picaduras) ----
    // The mode ("oracle": full cascade; "approx": the model q). `approx` needs a
    // registered model (stage C2); `validate_heuristic()` throws a clear error
    // otherwise, and the day pass calls it too.
    void set_heuristic_mode(HeuristicMode m) { heuristic_mode_ = m; }
    HeuristicMode heuristic_mode() const { return heuristic_mode_; }
    void set_round_model(std::shared_ptr<const RoundModel> m) { round_model_ = std::move(m); }
    const RoundModel* round_model() const { return round_model_.get(); }
    void validate_heuristic() const;
    // Keep one RoundRecord per female-day (the reference log; off by default).
    void set_record_reference(bool on) { record_reference_ = on; }
    const std::vector<RoundRecord>& reference_records() const { return reference_; }
    const RoundStats& round_stats() const { return round_stats_; }
    // The people index a round queries: the index of the PHASE IN COURSE. Seam
    // for individualization-paso-2d.md (phase 2): once the people move by phase
    // and the index is rebuilt per phase, this is the one place to change.
    // With the daily mobility on, `cascade_feeding_pass` moves the SAME grid with
    // `set_phase` (needs the mutable pointer below), so this pointer always IS
    // the index of the phase in course; q is read at the start of the day, over DAY.
    const HumanCompartmentGrid* round_people_index() const { return human_grid_; }

    // Paso 8: the static swarm-site field (non-owning share; the coordinator
    // caches it) and the seed of the assignment / pairing streams. Without a
    // field every male is "without site" (-1): he does not reproduce.
    void set_swarm_field(std::shared_ptr<const SwarmSiteField> field, uint64_t seed) {
        swarm_field_ = std::move(field);
        swarm_seed_ = seed;
    }
    const SwarmSiteField* swarm_field() const { return swarm_field_.get(); }
    // Pairs formed in the night pass of the last advance_day().
    const std::vector<MatingEvent>& mating_events_today() const { return mating_events_today_; }

    // Read-only access to gonotrophic parameters.
    const GonotrophicParams& gonotrophic_params() const { return gonotrophic_params_; }

    // Mutable access to gonotrophic parameters (for CLI overrides).
    GonotrophicParams& gonotrophic_params_mutable() { return gonotrophic_params_; }

    // Host landscape (HOST_WEIGHTED seeding and the cascade's host set).
    void set_host_landscape(const HostLandscape* h) { host_landscape_ = h; }

    // Transmission (M7.4).
    void set_human_compartment_grid(const HumanCompartmentGrid* h) { human_grid_ = h; human_grid_mut_ = nullptr; }
    // The mutable form is what the daily mobility (Paso 2d) needs: the flight
    // loop moves the people with `set_phase`.
    void set_human_compartment_grid(HumanCompartmentGrid* h) { human_grid_ = h; human_grid_mut_ = h; }
    void set_transmission_params(const TransmissionParams* p) { transmission_params_ = p; }

    // Species (M7.8): active species + params. Sets the default species_id
    // for newly created mosquitoes and the salinity context for breeding.
    void set_species(const SpeciesParams& sp) { species_params_ = sp; }
    const SpeciesParams& species_params() const { return species_params_; }

    // The pool runtime (non-owning; the Engine owns it): the aquatic bank, the
    // pool world and the gravid pool search of every female.
    void set_pool_runtime(PoolRuntime* pools) { pools_ = pools; }

    // Wind field setter (M7.6 — windborne migration).
    void set_wind_field(const WindField* w) { wind_field_ = w; }
    void set_current_month(int m) { current_month_ = m; }
    void set_current_hour(int h) { current_hour_ = h; }
    void set_current_day_index(int d) { current_day_index_ = d; }

    // Total live agent count (= soa().n_alive).
    int64_t total_agents() const { return soa_.n_alive; }

    // Per-day orchestrator (see the file header for the order).
    void advance_day(const AOI& aoi);

    /// Per-day stats from the most recent advance_day() call.
    const DailyStats& last_day_stats() const { return last_day_stats_; }

    // Per-day births / deaths / emergences. Rate-limited: every day for the
    // first 10 days, then every 5 days. Default off — does not change the
    // per-day RNG stream or the state COG output.
    void set_debug_population(bool on) { debug_population_ = on; }

    // -- per-day operations -----------------------------------------------

    // 1. Adult dispersal: windborne migration (the cascade moves the others).
    void adult_dispersal(const AOI& aoi);

    // 2. Adult mortality — thermo-dependent daily survival of each adult at
    //    the temperature of her cell (pools.forcing()).
    void adult_mortality();

    // 1b. Paso 5: one day of the perception cascade for every host-seeking
    // female (phase clock, flight budget, micro-integrator). Returns via
    // out-params the attempts and successful feeds of the day.
    void cascade_feeding_pass(const AOI& aoi, int64_t day_idx,
                              int64_t& n_attempts, int64_t& n_feeds);
    // Derive the metric position of adults seeded without one.
    void init_positions(const AOI& aoi);

    // Paso 8 (plan §8.2): assigns every male born or seeded today (swarm_site_id
    // = kSwarmSitePending) to a swarm site, in id order, with his own stream. The
    // site is drawn among those within `male_move_capacity_m` of the male (the
    // position of the mother), with weight (females within reach, not inseminated)
    // x (1 + males already assigned); the option "loose" has weight w_suelto. The
    // male flies to the site: his displacement never exceeds `male_move_capacity_m`.
    void assign_pending_males(const AOI& aoi);

    // Paso 8 (plan §8.1): the night of the swarm window. Rebuilds M(s) and M_disp(s)
    // from the males, takes the females inside each site disc, draws the pairs and
    // records the day's diagnostics. Called once per day by advance_day().
    void swarm_night_pass(int64_t day_idx);

    // Test seam: when set, the night pass reads the male layer from this copy instead
    // of load_config().mating (the pairing rule and q are otherwise global). Not used by
    // the engine itself.
    void set_mating_override(const MatingCfg& cfg) { mating_override_ = cfg; }
    void clear_mating_override() { mating_override_.reset(); }

    // -- queries used by the coordinator -----------------------------------

    // adult_density_by_cell: vector of (row, col, n_adults) where row/col are
    // computed by snapping each adult's post-dispersal (lon, lat) to the AOI
    // grid (clamp to grid bounds). The coordinator builds the state COG band
    // `adult_cell_count` from it.
    std::vector<std::tuple<int32_t, int32_t, int64_t>>
    adult_density_by_cell(const AOI& aoi) const;

private:
    // Egg batch of one oviposition at water temperature `temp_c` (NaN: no modifier).
    int32_t draw_egg_batch_(float temp_c);
    // Appends one adult (emergence or seeding) at the given cell and lon/lat.
    void push_adult_(int64_t uid, int32_t row, int32_t col, uint8_t sex,
                     float lon, float lat, float pos_x, float pos_y, uint32_t pool_id);
    // Places an adult at (x, y) metres (clamped into the AOI) and derives cell and lon/lat.
    void set_position_(size_t si, const AOI& aoi, double x, double y);
    // Adds today's emergence of the pool bank as adults at the pool positions.
    int64_t emerge_from_pools_(const AOI& aoi);
    // The daily pool search of one OVIPOSITION_SEEKING female; returns eggs laid.
    int64_t pool_search_(size_t si, const AOI& aoi);

    PoolRuntime* pools_ = nullptr;

    // Paso 8: swarm-site field, its seed and the day's mating events.
    std::shared_ptr<const SwarmSiteField> swarm_field_ = std::make_shared<SwarmSiteField>();
    uint64_t swarm_seed_ = 0;
    std::vector<MatingEvent> mating_events_today_;
    std::vector<uint8_t> prev_site_occupied_;   // occupancy of yesterday, by site index
    // Paso 8c: (uid, site index) of the females that reached a capture disc in today's
    // swarm window; written by the cascade, read (and cleared) by swarm_night_pass.
    std::vector<std::pair<int64_t, int32_t>> swarm_presence_today_;
    std::optional<MatingCfg> mating_override_;   // test seam, see set_mating_override

    MosquitoSoA  soa_;
    Prng         rng_;

    DailyStats last_day_stats_{};

    // G4: gonotrophic cycle
    GonotrophicParams gonotrophic_params_;
    BiteLedger        bite_ledger_;
    MultirateDayState night_state_;

    // Host landscape (non-owning; Engine owns it).
    const HostLandscape*         host_landscape_ = nullptr;

    // Non-human biting (plan calibracion-picaduras).
    HeuristicMode                      heuristic_mode_ = HeuristicMode::ORACLE;
    std::shared_ptr<const RoundModel>  round_model_;
    bool                               record_reference_ = false;
    std::vector<RoundRecord>           reference_;
    RoundStats                         round_stats_;

    // Paso 5 cascade state.
    CascadeParams cascade_;
    bool          cascade_set_ = false;
    uint64_t      micro_seed_  = 0;

    // Transmission (M7.4 non-owning pointers).
    const HumanCompartmentGrid*  human_grid_             = nullptr;
    HumanCompartmentGrid*        human_grid_mut_         = nullptr;   // same object, when writable
    int flight_threads_ = 1;
    const TransmissionParams*    transmission_params_    = nullptr;

    // M7.8: active species params. Default = An. coluzzii.
    SpeciesParams species_params_ = species_params_for(MosquitoSpeciesId::ANOPHELES_COLUZZII);

    // Wind field (M7.6 — non-owning pointer; Engine owns it).
    const WindField*        wind_field_        = nullptr;
    int                     current_month_     = 1;  // 1-12, set daily by Engine
    int                     current_hour_      = 20; // 0-23, set daily by Engine
    int                     current_day_index_ = 0;  // 0-based simulation day for wind lookup

    // -- debug instrumentation state (see set_debug_population) -----
    bool     debug_population_      = false;
    int64_t  day_counter_           = 0;
};

}  // namespace mal_abm_fast
