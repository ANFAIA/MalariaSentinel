// SPDX-License-Identifier: MIT
// mosquito_submodel.hpp — Vectorised mosquito half of the ABM.
//
// The submodel owns the mosquito population as a `MosquitoSoA`
// (adults only) and an `AquaticCohortBank` (eggs, larvae, pupas).
// The constructor seeds adults + eggs. `advance_day` is the
// per-day orchestrator:
//
//   1. aquatic_cohort_bank.advance_day() — egg/larva/pupa lifecycle
//   2. aquatic_cohort_bank.collect_emergence() — pupa → adult
//   3. Add emerged adults to MosquitoSoA
//   4. adult_dispersal() (windborne migration)
//   5. adult_mortality()
//
// Determinism
// -----------
// The submodel's `Prng` is the single RNG source for adult dispersal
// (clipped Gaussian draws). Aquatic lifecycle uses deterministic
// development rates and binomial mortality.
#pragma once

#include <array>
#include <cstdint>
#include <functional>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

#include "aoi.hpp"
#include "prng.hpp"
#include "seeding.hpp"
#include "wire.hpp"
#include "mosquito_state.hpp"
#include "aquatic_stages.hpp"
#include "aquatic_cohort_bank.hpp"
#include "bite_ledger.hpp"
#include "gonotrophic_cycle.hpp"
#include "host_landscape.hpp"
#include "multirate_scheduler.hpp"
#include "mal_abm_fast/host_landscape.hpp"
#include "mal_abm_fast/oviposition_seeking.hpp"
#include "mal_abm_fast/wind_field.hpp"
#include "mal_abm_fast/species_params.hpp"
#include "mal_abm_fast/host_cascade.hpp"

namespace mal_abm_fast {

class HumanCompartmentGrid;
class PoolRuntime;
struct TransmissionParams;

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
    int64_t n_eggs          = 0;     // aquatic cohort bank: egg count
    int64_t n_pupae         = 0;     // aquatic cohort bank: pupa count
    int64_t n_emerged       = 0;     // adults emerged this day
    // G4: gonotrophic cycle stats
    int64_t n_feeding_attempts = 0;
    int64_t n_successful_feeds = 0;
    int64_t n_ovipositions     = 0;  // eggs deposited via gonotrophic cycle
};

/// Per-patch reproductive flux for one simulated day (plan 04 §3).
///
/// Cleared at the start of `advance_day` and filled by the same day's
/// oviposition (`eggs_laid`) and emergence (`emerged`) events. It is a
/// diagnostic counter for the native GIF, not a model state: it does not
/// feed back into the simulation and does not change the RNG stream.
struct PatchDailyFlux {
    int64_t eggs_laid = 0;   // eggs deposited today by ovipositing females
    int64_t emerged   = 0;   // adults emerging today from pupae
};

class MosquitoSubmodel {
public:
    MosquitoSubmodel() = default;
    // Round-robin constructor with explicit per-patch counts (the
    // contract 4.0 replacement of the retired `k_per_patch ×
    // init_frac` path): every one of the `n_patches` patches receives
    // `n_adults_per_patch` adults (SoA) plus `n_immatures_per_patch`
    // immatures as age-staggered egg cohorts (1/5 each at dev
    // 0.00/0.20/0.40/0.60/0.80). Adults start with stage=1 so they
    // disperse on day 1.
    MosquitoSubmodel(int32_t n_patches,
                     int32_t n_adults_per_patch,
                     int32_t n_immatures_per_patch,
                     uint64_t seed,
                     RuntimeOverrides overrides = {});

    // Detection-based constructor (the only one since contract 4.0):
    // seed a mix of adults and larvae at specific patches via the
    // supplied SeedInstruction list. Adults start with
    // `development_progress = EIP_THRESHOLD_GD()` so they are ready to
    // disperse on day 1; larvae start with `development_progress = 0`
    // and must accumulate growing-degree-days before promotion.
    // Requested counts seed verbatim — no per-patch adult cap.
    MosquitoSubmodel(int32_t n_patches,
                     const std::vector<SeedInstruction>& instructions,
                     uint64_t seed,
                     RuntimeOverrides overrides = {});

    // SCENARIO seeding (plan 13.3): one adult per AgentSpec and one aquatic
    // cohort per AquaticSpec, at the spec's metric positions. `locate` maps
    // a metric (x, y) to its grid cell and the pid registered for it. Call
    // on a submodel built with an empty instruction list. Sex, state and
    // infection come from the spec; nothing is drawn from the RNG.
    void seed_scenario(const ScenarioSpec& spec,
                       const std::function<ScenarioCell(double, double)>& locate);

    // Read-only access to the SoA (the submodel owns it; the
    // coordinator reads it for density aggregation).
    const MosquitoSoA& soa() const { return soa_; }

    // Alias used by the native GIF renderer (plan 04 §3): individuals are
    // drawn one disc per live adult, never an aggregate.
    const MosquitoSoA& agents() const { return soa_; }

    // Today's per-patch reproductive flux (plan 04 §3). Empty before the
    // first advance_day(). Keys are PatchState::patch_id.
    const std::unordered_map<int64_t, PatchDailyFlux>& patch_daily_flux() const {
        return patch_daily_flux_;
    }

    // Mutable access to the SoA (for transmission EIP / infection updates).
    MosquitoSoA& soa_mutable() { return soa_; }

    // Read-only access to the aquatic cohort bank.
    const AquaticCohortBank& cohort_bank() const { return cohort_bank_; }

    // Mutable access to the aquatic cohort bank (for seeding eggs).
    AquaticCohortBank& cohort_bank_mutable() { return cohort_bank_; }

    // Read-only access to the bite ledger (G4).
    const BiteLedger& bite_ledger() const { return bite_ledger_; }
    BiteLedger& bite_ledger_mutable() { return bite_ledger_; }

    // Paso 5: perception cascade. With individual people carrying a spatial
    // index (set_human_compartment_grid + build_spatial_index) and cascade
    // parameters set, host-seeking females fly the cascade; otherwise the
    // legacy per-cell paths run (runs without individual people).
    void set_cascade(const CascadeParams& p, uint64_t micro_seed) {
        cascade_ = p; cascade_set_ = true; micro_seed_ = micro_seed;
    }
    bool cascade_enabled() const;
    const CascadeParams& cascade_params() const { return cascade_; }

    // Read-only access to gonotrophic parameters.
    const GonotrophicParams& gonotrophic_params() const { return gonotrophic_params_; }

    // Mutable access to gonotrophic parameters (for CLI overrides).
    GonotrophicParams& gonotrophic_params_mutable() { return gonotrophic_params_; }

    // Host-seeking component setters (G14).
    void set_host_landscape(const HostLandscape* h) { host_landscape_ = h; }
    void set_oviposition_seeking_model(const OvipositionSeekingModel* o) { oviposition_seeking_ = o; }
    void set_habitat_engine(const HabitatEngine* h) { habitat_engine_for_ovip_ = h; }

    // Transmission (M7.4).
    void set_human_compartment_grid(const HumanCompartmentGrid* h) { human_grid_ = h; }
    void set_transmission_params(const TransmissionParams* p) { transmission_params_ = p; }

    // Species (M7.8): active species + params. Sets the default species_id
    // for newly created mosquitoes and the salinity context for breeding.
    void set_species(const SpeciesParams& sp) { species_params_ = sp; }
    const SpeciesParams& species_params() const { return species_params_; }

    // Pool route (pools.enabled = true; non-owning, the Engine owns it). With it
    // set, advance_day runs the per-pool aquatic bank and the gravid pool search
    // instead of the patch cohort bank and the patch oviposition. `cell_pid` is
    // the patch id of every grid cell (CoordinatorModel::register_all_cells).
    void set_pool_runtime(PoolRuntime* pools, std::vector<int64_t> cell_pid) {
        pools_ = pools;
        cell_pid_ = std::move(cell_pid);
    }

    // Wind field setter (M7.6 — windborne migration).
    void set_wind_field(const WindField* w) { wind_field_ = w; }
    void set_current_month(int m) { current_month_ = m; }
    void set_current_hour(int h) { current_hour_ = h; }
    void set_current_day_index(int d) { current_day_index_ = d; }

    // Total live agent count (= soa().n_alive).
    int64_t total_agents() const { return soa_.n_alive; }

    // Per-day orchestrator. New G3 lifecycle flow:
    //   1. cohort_bank_.advance_day() — aquatic development + mortality
    //   2. cohort_bank_.collect_emergence() — pupa → adult events
    //   3. Add emerged adults to MosquitoSoA
    //   4. adult_dispersal() (windborne migration)
    //   5. adult_mortality()
    void advance_day(const AOI& aoi,
                     const std::vector<PatchState>& patch_states);

    /// Per-day stats from the most recent advance_day() call.
    const DailyStats& last_day_stats() const { return last_day_stats_; }

    // Host-seeking components (optional; set after construction by Engine).
    // (setters are above, near gonotrophic_params)

    /// Per-day stats from the most recent advance_day() call.
    // per-day births / deaths / larva-to-adult maturations. Rate-
    // limited: every day for the first 10 days, then every 5 days.
    // Default off — does not change the per-day RNG stream or the
    // state COG output. Use for diagnosing population-crash regressions
    // without rerunning the ABM.
    void set_debug_population(bool on) { debug_population_ = on; }

    // Record the (patch_id, row, col) used for the most recent
    // detection-based seeding pass. The advance_day() debug log
    // reports the daily survival probability at this cell on each logged
    // day, which pinpoints whether the seeding patch is hitting the
    // mortality floor (T too low / NaN) or the calibrated curve.
    void set_debug_seeding_patch(int64_t patch_id, int32_t row, int32_t col) {
        debug_seeding_pid_  = patch_id;
        debug_seeding_row_  = row;
        debug_seeding_col_  = col;
    }

    // -- per-day operations -----------------------------------------------

    // 1. Adult dispersal: windborne migration only (the Gaussian kernel is retired).
    void adult_dispersal(const AOI& aoi);

    // 2. Adult mortality — thermo-dependent daily survival.
    void adult_mortality(const std::vector<PatchState>& patch_states);

    // 1b. Paso 5: one day of the perception cascade for every host-seeking
    // female (phase clock, flight budget, micro-integrator). Returns via
    // out-params the attempts and successful feeds of the day.
    void cascade_feeding_pass(const AOI& aoi, int64_t day_idx,
                              int64_t& n_attempts, int64_t& n_feeds);
    // Derive the metric position of adults seeded without one.
    void init_positions(const AOI& aoi);

    // 3. Patch tracking: update patch_id after position change (Plan D).
    void update_patch_id(int64_t idx, int32_t new_row, int32_t new_col,
                         const std::vector<PatchState>& patch_states,
                         const AOI& aoi);

    // -- queries used by the coordinator -----------------------------------

    // density_by_patch: vector of (patch_id, count), one row per
    // active patch with at least one agent. The coordinator uses
    // this to build the (H, W) density grid via bincount over
    // (row, col).
    std::vector<std::pair<int64_t, int64_t>>
    density_by_patch() const;

    // adult_density_by_cell: vector of (row, col, n_adults) where
    // row/col are computed by snapping each adult's post-dispersal
    // (lon, lat) to the AOI grid (clamp to grid bounds). The
    // coordinator uses this to build the (H, W) suitability grid.
    std::vector<std::tuple<int32_t, int32_t, int64_t>>
    adult_density_by_cell(const AOI& aoi) const;

private:
    // Appends one adult with the default (newly emerged) fields.
    void push_adult_(int64_t uid, int64_t patch_id, int32_t row, int32_t col, uint8_t sex,
                     float lon, float lat, float pos_x, float pos_y, uint32_t pool_id);
    // Egg batch of one oviposition at water temperature `temp_c` (NaN: no modifier).
    int32_t draw_egg_batch_(float temp_c);
    // Places an adult at (x, y) metres (clamped into the AOI) and derives cell and lon/lat.
    void set_position_(size_t si, const AOI& aoi, double x, double y);
    // Adds today's emergence of the pool bank as adults at the pool positions.
    int64_t emerge_from_pools_(const AOI& aoi);
    // The daily pool search of one OVIPOSITION_SEEKING female; returns eggs laid.
    int64_t pool_search_(size_t si, const AOI& aoi);

    PoolRuntime* pools_ = nullptr;
    std::vector<int64_t> cell_pid_;

    MosquitoSoA  soa_;
    AquaticCohortBank cohort_bank_;
    Prng         rng_;
    RuntimeOverrides overrides_;

    DailyStats last_day_stats_{};

    // Per-patch reproductive flux for the current day (plan 04 §3).
    std::unordered_map<int64_t, PatchDailyFlux> patch_daily_flux_;

    // G4: gonotrophic cycle
    GonotrophicParams gonotrophic_params_;
    BiteLedger        bite_ledger_;
    MultirateDayState night_state_;

    // Host-seeking (non-owning pointers; Engine owns the components).
    const HostLandscape*         host_landscape_         = nullptr;
    const OvipositionSeekingModel* oviposition_seeking_  = nullptr;
    const HabitatEngine*         habitat_engine_for_ovip_ = nullptr;

    // Paso 5 cascade state.
    CascadeParams cascade_;
    bool          cascade_set_ = false;
    uint64_t      micro_seed_  = 0;

    // Transmission (M7.4 non-owning pointers).
    const HumanCompartmentGrid*  human_grid_             = nullptr;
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
    int64_t  debug_seeding_pid_     = -1;
    int32_t  debug_seeding_row_     = 0;
    int32_t  debug_seeding_col_     = 0;
};

}  // namespace mal_abm_fast
