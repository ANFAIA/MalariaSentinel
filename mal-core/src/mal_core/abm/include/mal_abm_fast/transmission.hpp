// SPDX-License-Identifier: MIT
// transmission.hpp — Ross-Macdonald spatial SEIR-SEI malaria transmission model.
//
// M7.4: Implements bidirectional transmission between mosquitoes and humans:
//   Vector: S_V -> E_V -> I_V
//   Human:  S_H -> E_H -> I_H -> R_H -> S_H
//
// Force of infection:
//   lambda_H(x) = 1 - exp(- sum_s [ a_s(x) * beta_vh_s * I_V_s(x) / H(x) ])
//   lambda_V(x) = beta_hv * I_H(x) / H(x)  (per blood meal on human)
#pragma once

#include <atomic>
#include <cstdint>
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include "aoi.hpp"
#include "bite_ledger.hpp"
#include "climate.hpp"
#include "eip.hpp"
#include "human_state.hpp"
#include "mosquito_state.hpp"
#include "prng.hpp"
#include "wire.hpp"

namespace mal_abm_fast {

/// Event counters shared by TransmissionModel and the mosquito feed step.
/// They are drained/reset by record_daily_stats() after each day's events.
struct TransmissionDailyEventCounters {
    std::atomic<int64_t> vector_new_exposures{0};
    std::atomic<int64_t> vector_eip_completions{0};

    void reset() {
        vector_new_exposures.store(0, std::memory_order_relaxed);
        vector_eip_completions.store(0, std::memory_order_relaxed);
    }

    std::pair<int64_t, int64_t> take() {
        return {
            vector_new_exposures.exchange(0, std::memory_order_relaxed),
            vector_eip_completions.exchange(0, std::memory_order_relaxed)
        };
    }
};

/// Parameters for SEIR-SEI transmission.
///
/// Model values are read from ``transmission:`` in model_constants.yaml by
/// the default constructor (single source, R1). Seeding/outbreak knobs stay
/// as scenario defaults (CLI, classified (iii) in task-07): they are not
/// model parameters of the transmission equations.
struct TransmissionParams {
    bool enabled = false;

    // Transmission efficiencies (model_constants.yaml: transmission.*)
    float beta_hv;
    float beta_vh;

    // Human epidemiology durations (days)
    int32_t human_incubation_days;
    int32_t human_infectious_days;
    int32_t immunity_duration_days;
    bool    immunity_enabled       = false; // If false: SIS-like I_H -> S_H recovery

    // Initial infection conditions
    double initial_human_prevalence;
    double initial_vector_infected_frac;
    std::string initial_infected_path   = "";   // Optional raster/json path

    // Focal seeding & outbreak control (M7.4.1)
    std::string human_seeding_mode        = "random-viable"; // "random-viable" | "explicit" | "uniform-legacy" | "none"
    int32_t     human_outbreak_day        = 0;               // Day to trigger human outbreak (0 = day 0)
    int32_t     human_outbreak_foci       = 3;               // Number of random foci
    double      human_outbreak_cases      = 50.0;            // Cases per focus
    double      human_min_cell_pop        = 50.0;            // Minimum human population in candidate cell
    std::string human_foci_coords         = "";              // "r1,c1:N1;r2,c2:N2"
    // Cluster mode (M7.4.1 iteration): when > 0, all outbreak cases are
    // seeded as ONE spatially concentrated outbreak — a single core cell
    // (random-viable: highest-population viable cell; explicit: the given
    // coordinate) plus satellite cells within this radius (in grid cells;
    // radius_km is converted with the AOI resolution_m). Cases are split
    // across cluster cells ∝ cell population. 0 = legacy behaviour
    // (independent foci wherever viability picks them).
    double      human_cluster_radius_km   = 0.0;
    int32_t     human_cluster_radius_cells = 0;               // derived by the CLI from radius_km / resolution
    // Adaptive trigger (M7.4.1): when > 0, the outbreak waits (daily
    // retry) until the best viable core cell reaches this many adult
    // mosquitoes (contract 4.0: raw per-cell adult counts, no K_MAX
    // normalization).
    // Guarantees the concentrated outbreak lands where the vector
    // population is actually established.
    float       human_outbreak_min_density = 0.0f;
    // Core population cap (M7.4.1): cells above this population are NOT
    // cluster cores — in dense urban cells the seeded vectors dilute
    // across thousands of humans (m = vectors/human << 1) and the chain
    // mathematically cannot reach R >= 1. Rural/periurban cells of a few
    // thousand people with established vectors are the sustainable
    // outbreak archetype. 0 = no cap.
    double      human_cluster_max_core_pop = 0.0;

    // Output-only threshold for the active-transmission focus band
    // (diagnostic classification, not a model-rate parameter). Single
    // source: the CLI initialises its override from this field.
    float focus_threshold = 0.01f;

    // Shared event sink: TransmissionParams is copied into TransmissionModel,
    // then its copy is passed to MosquitoSubmodel. Successful human-to-vector
    // acquisitions and EIP transitions are counted here without changing the
    // stochastic path. record_daily_stats() drains these after the day's work.
    std::shared_ptr<TransmissionDailyEventCounters> daily_event_counters =
        std::make_shared<TransmissionDailyEventCounters>();

    void record_vector_new_exposure() const {
        if (daily_event_counters) {
            daily_event_counters->vector_new_exposures.fetch_add(
                1, std::memory_order_relaxed);
        }
    }
    void record_vector_eip_completion() const {
        if (daily_event_counters) {
            daily_event_counters->vector_eip_completions.fetch_add(
                1, std::memory_order_relaxed);
        }
    }
    void reset_daily_event_counters() const {
        if (daily_event_counters) daily_event_counters->reset();
    }
    std::pair<int64_t, int64_t> take_daily_event_counts() const {
        return daily_event_counters
            ? daily_event_counters->take() : std::pair<int64_t, int64_t>{0, 0};
    }

    TransmissionParams();
};

inline TransmissionParams::TransmissionParams() {
    const TransmissionCfg& cfg = load_config().transmission;
    beta_hv = static_cast<float>(cfg.beta_hv);
    beta_vh = static_cast<float>(cfg.beta_vh);
    human_incubation_days = cfg.human_incubation_days;
    human_infectious_days = cfg.human_infectious_days;
    immunity_duration_days = cfg.human_immunity_days;
    initial_human_prevalence = cfg.initial_human_prevalence;
    initial_vector_infected_frac = cfg.initial_vector_infected_frac;
}

/// Daily aggregated statistics for transmission.
struct TransmissionDailyStats {
    int64_t day = 0;

    // Human compartments & rates
    double total_humans     = 0.0;
    double human_s          = 0.0;
    double human_e          = 0.0;
    double human_i          = 0.0;
    double human_r          = 0.0;
    double human_incidence  = 0.0;  // new E_H today
    double human_prevalence = 0.0;  // I_H / H

    // Vector compartments
    int64_t vector_s     = 0;
    int64_t vector_e     = 0;
    int64_t vector_i     = 0;
    int64_t vector_total = 0;

    // Initial infections are a baseline condition, not incidence. This value
    // is repeated in daily rows for provenance; the accessor on TransmissionModel
    // exposes it directly for a true pre-step day-0 I_V sample.
    int64_t vector_seeded_initial = 0;
    // Successful susceptible-female -> exposed acquisitions from a human feed
    // with positive human prevalence and enabled transmission, counted today.
    int64_t vector_new_exposures = 0;
    // Exposed-female -> infectious transitions when the accumulated EIP crosses
    // its threshold today; distinct from new human-to-vector exposures.
    int64_t vector_eip_completions = 0;

    // Feeding & transmission pressure
    int64_t total_bites_on_humans = 0;
    int64_t infectious_bites      = 0;
    double  r_eff_approx          = 0.0;
};

class TransmissionModel {
public:
    TransmissionModel() = default;

    /// Initialize transmission model with grid dimensions, host landscape, and parameters.
    void init(int32_t h, int32_t w,
              const std::vector<float>& human_density,
              const TransmissionParams& params,
              uint64_t seed,
              double cell_m = 1000.0,
              const std::vector<float>& male_fraction = {});

    /// Seed initial vector infections in adult females (fraction of females become I_V).
    void seed_vector_infections(MosquitoSoA& soa, double fraction);

    /// Seeds the vector infections again with `fraction`, as if that had been the value at construction: the
    /// females of the last seeding get their previous state back and the stream is rewound to its state before
    /// that seeding. Valid only while the females are those of the seeding (no entity edit since).
    void reseed_vector_infections(MosquitoSoA& soa, double fraction);

    /// Seed explicit human infections at a specific cell.
    void seed_human_infections(int32_t row, int32_t col, double count);

    /// Seed random viable foci: picks up to n_foci cells and injects cases.
    std::vector<std::pair<int32_t, int32_t>> seed_random_viable_foci(
        int32_t n_foci,
        double cases_per_focus,
        double min_pop,
        const std::vector<float>& mosquito_density);

    /// Seed explicit foci: vector of (row, col, cases).
    void seed_explicit_foci(
        const std::vector<std::tuple<int32_t, int32_t, double>>& foci);

    /// Check and trigger human outbreak if day matches human_outbreak_day.
    void check_and_trigger_outbreak(int64_t day_index, const std::vector<float>& mosquito_density);

    bool outbreak_triggered() const { return outbreak_triggered_; }

    /// Audit record for one seeded focus (plan §5.2: foci must be logged).
    struct FociLogEntry {
        int32_t row  = 0;
        int32_t col  = 0;
        double  cases           = 0.0;  // actually seeded (post-truncation)
        double  cell_population = 0.0;  // human population of the cell
        float   mosquito_density = 0.0f; // adult density in the cell at seed time
        bool    truncated = false;      // true when cases were capped by cell pop
    };

    /// Foci seeded by the most recent (successful) outbreak trigger.
    const std::vector<FociLogEntry>& last_foci_log() const { return last_foci_log_; }

    /// Dump the last foci log to `path` as a small JSON sidecar.
    void write_foci_log(const std::string& path) const;

    /// Advance extrinsic incubation period (EIP) for all exposed adult females (E_V -> I_V).
    void advance_vector_eip(MosquitoSoA& soa,
                            const ClimateEngine& climate,
                            const AOI& aoi);

    /// Advance the human SEIR timers one day, then apply today's infectious
    /// bites. A bite whose event identifies the person (cascade, Paso 5)
    /// exposes THAT person with probability beta_vh and nobody else; infectious
    /// bites without an identified person (legacy per-cell paths) land on a
    /// uniform person of the bitten cell. There is no per-cell force of
    /// infection. The event's `new_infection` flag is set when it exposed
    /// the person.
    void advance_human_transmission(BiteLedger& bite_ledger, const AOI& aoi);

    /// Record daily stats from current state.
    void record_daily_stats(int64_t day,
                            const MosquitoSoA& soa,
                            const BiteLedger& bite_ledger);

    // Accessors
    const HumanCompartmentGrid& human_grid() const { return human_grid_; }
    HumanCompartmentGrid& human_grid_mutable() { return human_grid_; }
    const TransmissionParams& params() const { return params_; }
    TransmissionParams& params_mutable() { return params_; }

    const TransmissionDailyStats& last_day_stats() const { return last_day_stats_; }
    const std::vector<TransmissionDailyStats>& history() const { return history_; }

    /// True pre-step day-0 I_V baseline: actual initially infectious adult females
    /// captured after initial vector seeding (zero when no infection was seeded).
    /// Daily history day 0 is recorded after that day's simulation step, so use
    /// this accessor when a renderer needs the initial point before day 0 runs.
    int64_t initial_vector_infected() const { return initial_vector_infected_; }

    bool is_enabled() const { return params_.enabled; }

    /// Infectious bites on humans delivered today per cell (row-major, h*w),
    /// read from the bite ledger's per-cell aggregate.
    static std::vector<float> infectious_pressure_from_ledger(
        const BiteLedger& bite_ledger, int32_t h, int32_t w);

private:
    HumanCompartmentGrid human_grid_;
    TransmissionParams   params_;
    Prng                 rng_;

    int32_t h_ = 0;
    int32_t w_ = 0;

    TransmissionDailyStats last_day_stats_{};
    std::vector<TransmissionDailyStats> history_;
    int64_t initial_vector_infected_ = 0;
    bool outbreak_triggered_ = false;
    // What the last vector seeding changed, so that reseed_vector_infections can undo it.
    struct SeedUndo { int64_t index; uint8_t vector_state; float eip; };
    bool vector_seeded_ = false;
    Prng seed_rng_before_;
    std::vector<SeedUndo> seed_undo_;
    std::vector<FociLogEntry> last_foci_log_;
};

}  // namespace mal_abm_fast
