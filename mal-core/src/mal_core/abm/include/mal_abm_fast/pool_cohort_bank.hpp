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

#include <cstdint>
#include <functional>
#include <map>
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
    uint64_t count_by_stage(uint32_t pool_id, AquaticStage stage, int instar = -1) const;
    /// p and N of the last resolve_arrivals for the pool (NaN when it never had lots).
    double last_p(uint32_t pool_id) const;
    double last_n(uint32_t pool_id) const;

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
};

}  // namespace mal_abm_fast
