// SPDX-License-Identifier: MIT
// pool_cohort_bank.hpp — per-pool aquatic cohort bank (package D, plan
// charcas-individuales, TP §5-§6 and §8, DIP §4). Implements IPoolBank.
//
// Sub-cohorts are keyed (pool_id, arrival day, stage, instar) and carry
// count, development (fraction of the stage/instar, 0..1), ln_p (log of the
// whole-phase Beverton-Holt survival of their lot) and phi
// ((instar - 1 + development) / n_instars, 0 for eggs). A lot's survival to
// pupa is p, spread over development as p^dphi per day, so it does not depend
// on the larval duration. The existing aquatic_cohort_bank.* is untouched.
#pragma once

#include <array>
#include <cstdint>
#include <functional>
#include <map>
#include <string>
#include <vector>

#include "mal_abm_fast/aquatic_stages.hpp"
#include "mal_abm_fast/pool_interfaces.hpp"
#include "mal_abm_fast/prng.hpp"

namespace mal_abm_fast {

class PoolCohortBank final : public IPoolBank {
public:
    struct SubCohort {
        uint32_t pool_id = 0;
        int arrival_day = 0;
        AquaticStage stage = AquaticStage::EGG;
        uint8_t instar = 0;      ///< 1..4 for larvae, 0 otherwise
        int64_t count = 0;
        double development = 0.0;  ///< fraction of the current stage / instar, [0,1)
        double ln_p = 0.0;
        double phi = 0.0;          ///< larval progress [0,1]; 0 for eggs, 1 for pupae
        /// Entered the bank already as a larva (L1 lot or seeded larval sub-cohort).
        /// Only for the run counters; such cohorts never merge with egg-hatched ones.
        bool seeded = false;
        uint64_t uid = 0;          ///< stable id for the state API (0 = not assigned yet)
    };

    struct Options {
        uint64_t master_seed = 0;
        /// Test seam. When set, replaces the thermal development rate (fraction of
        /// the stage per day) of every stage; default: thermal_responses.hpp.
        std::function<double(AquaticStage, float temp_c)> rate_override;
    };

    PoolCohortBank();
    explicit PoolCohortBank(const Options& options);

    // --- IPoolBank ---
    void add_lot(const Lot& lot) override;
    void advance_day(const IPoolWorld& world, const DayForcing& forcing,
                     const PoolParams& params) override;
    void resolve_arrivals(const IPoolWorld& world, const PoolParams& params) override;
    std::vector<Emergence> collect_emergence() override;
    uint64_t larvae_alive(uint32_t pool_id) const override;

    /// Seeds a sub-cohort directly (initial seeding of non-L1 stages; scenarios load
    /// them with ln p = 0). `instar` is ignored for eggs and pupae.
    void add_subcohort(uint32_t pool_id, int arrival_day, AquaticStage stage, uint8_t instar,
                       int64_t count, double development, double ln_p, int n_instars);

    // --- queries (tests / diagnostics) ---
    const std::vector<SubCohort>& subcohorts() const { return cohorts_; }

    // -- State API (plan abm-state-api P4/P3b): cohorts are addressed by a stable uid.
    uint64_t api_add(uint32_t pool_id, int arrival_day, AquaticStage stage, uint8_t instar, int64_t count,
                     double development, double ln_p, int n_instars);
    bool api_set_count(uint64_t uid, int64_t count);   // 0 removes; false when the uid is unknown
    void api_remove_pool(uint32_t pool_id);            // drops every cohort of the pool
    void api_remove_pools(const std::vector<uint8_t>& gone);   // batch form: gone[pool_id] != 0 drops its cohorts
    void assign_uids();
    uint64_t count_by_stage(uint32_t pool_id, AquaticStage stage, int instar = -1) const;
    /// p and N of the last resolve_arrivals for the pool (NaN when it never had lots).
    double last_p(uint32_t pool_id) const;
    double last_n(uint32_t pool_id) const;

    // --- run counters (diagnostics; they never feed back into the model) ---
    // "Seeded" larvae entered the bank directly as larvae (L1 lots, larval
    // sub-cohorts); eggs laid later by the emerged females do not count, so the
    // counters follow the initial cohort of a run.
    /// Seeded larvae that entered the bank.
    uint64_t larvae_entered() const { return larvae_entered_; }
    /// Seeded larvae that completed L4 (became pupae).
    uint64_t pupated() const { return pupated_; }
    /// Seeded larvae still alive (L1-L4), over all pools.
    uint64_t seeded_larvae_alive() const;
    /// Larvae alive at the start of the last advance_day, and larval deaths during it
    /// (rain loss, desiccation and the p^dphi survival).
    uint64_t last_day_larvae_at_risk() const { return day_at_risk_; }
    uint64_t last_day_larval_deaths() const { return day_deaths_; }
    /// Rain step alone (TP §8 step 3) of the last advance_day: larvae in wet pools
    /// when the step started and larvae it killed. This is what Paaijmans' excess
    /// loss measures, so E21 reads it.
    uint64_t last_day_rain_at_risk() const { return day_rain_at_risk_; }
    uint64_t last_day_rain_deaths() const { return day_rain_deaths_; }
    /// Totals over all pools (`instar` < 0 = any).
    uint64_t total_by_stage(AquaticStage stage, int instar = -1) const;
    /// The `_aquatic.json` diagnostic of the pool route (adds `top_pools`).
    void write_diagnostics(const std::string& path, int day) const;

    /// Development rate (fraction of the stage per day) used by the bank.
    double development_rate(AquaticStage stage, float temp_c) const;

private:
    void sort_cohorts();
    void merge_cohorts(const PoolParams& params);

    Options options_;
    Prng rng_;
    std::vector<SubCohort> cohorts_;
    std::vector<Lot> lots_;
    std::vector<float> last_temp_c_;  ///< per-cell temperature of the last advance_day
    std::map<uint32_t, uint64_t> emerged_;
    std::map<uint32_t, double> last_p_;
    std::map<uint32_t, double> last_n_;
    uint64_t next_uid_ = 1;
    uint64_t larvae_entered_ = 0;
    uint64_t pupated_ = 0;
    uint64_t day_at_risk_ = 0;
    uint64_t day_deaths_ = 0;
    uint64_t day_rain_at_risk_ = 0;
    uint64_t day_rain_deaths_ = 0;
};

}  // namespace mal_abm_fast
