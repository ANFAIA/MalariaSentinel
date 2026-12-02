// SPDX-License-Identifier: MIT
// test_cohort_merge.cpp — merge of per-pool sub-cohorts, TP §5 (package D, DIP §7).
#include <gtest/gtest.h>

#include <cmath>
#include <vector>

#include "fake_pool_world.hpp"
#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/pool_cohort_bank.hpp"
#include "mal_abm_fast/species_params.hpp"

using namespace mal_abm_fast;
using mal_abm_fast::testing::FakePoolWorld;

namespace {

PoolParams make_params() {
    static const SpeciesParams species{};
    const ModelConfig& cfg = load_config();
    PoolParams p;
    p.larva = cfg.larva;
    p.rain_loss = cfg.rain_loss;
    p.cohort = cfg.cohort;
    p.aquatic_stress = cfg.aquatic_stress;
    p.aquatic_stages = cfg.aquatic_stages;
    p.oviposition = cfg.oviposition;
    p.species = &species;
    p.aquatic_stages.pupa_daily_mort = 0.0;
    p.aquatic_stages.egg_daily_mort = 0.0;
    return p;
}

// A day at 5 C: nothing develops, so only the merge step acts.
void frozen_day(PoolCohortBank& bank, const IPoolWorld& world, const PoolParams& params) {
    const std::vector<float> rain = {0.0F};
    const std::vector<float> temp = {5.0F};
    const std::vector<float> sal = {0.0F};
    DayForcing f;
    f.n_cells = 1;
    f.rain_mm = rain.data();
    f.temp_c = temp.data();
    f.salinity_psu = sal.data();
    bank.advance_day(world, f, params);
}

}  // namespace

TEST(CohortMerge, MergesCompatibleSubcohortsWithWeightedMeans) {
    const PoolParams params = make_params();
    const int n_inst = params.aquatic_stages.last_larval_instar;
    FakePoolWorld world;
    const uint32_t id = world.add(0, 0, 10.0F);
    PoolCohortBank bank;
    bank.add_subcohort(id, 0, AquaticStage::LARVA, 2, 300, 0.50, -1.00, n_inst);
    bank.add_subcohort(id, 2, AquaticStage::LARVA, 2, 100, 0.51, -1.04, n_inst);
    frozen_day(bank, world, params);
    ASSERT_EQ(bank.subcohorts().size(), 1U);
    const auto& c = bank.subcohorts()[0];
    EXPECT_EQ(c.count, 400);
    EXPECT_NEAR(c.development, (0.50 * 300 + 0.51 * 100) / 400.0, 1e-12);
    EXPECT_NEAR(c.ln_p, (-1.00 * 300 + -1.04 * 100) / 400.0, 1e-12);
    EXPECT_EQ(c.arrival_day, 0);
}

TEST(CohortMerge, NoMergeWhenLnPDiffersByTolerance) {
    const PoolParams params = make_params();
    const int n_inst = params.aquatic_stages.last_larval_instar;
    ASSERT_DOUBLE_EQ(params.cohort.merge_lnp_tolerance, 0.05);
    FakePoolWorld world;
    const uint32_t id = world.add(0, 0, 10.0F);
    PoolCohortBank bank;
    bank.add_subcohort(id, 0, AquaticStage::LARVA, 2, 100, 0.50, -1.00, n_inst);
    bank.add_subcohort(id, 1, AquaticStage::LARVA, 2, 100, 0.50, -1.05, n_inst);  // |d ln p| = 0.05
    bank.add_subcohort(id, 2, AquaticStage::LARVA, 2, 100, 0.50, -1.30, n_inst);
    frozen_day(bank, world, params);
    EXPECT_EQ(bank.subcohorts().size(), 3U);
}

TEST(CohortMerge, NoMergeAcrossDevelopmentToleranceStageInstarOrPool) {
    const PoolParams params = make_params();
    const int n_inst = params.aquatic_stages.last_larval_instar;
    ASSERT_DOUBLE_EQ(params.cohort.merge_tolerance, 0.02);
    FakePoolWorld world;
    const uint32_t a = world.add(0, 0, 10.0F);
    const uint32_t b = world.add(1, 1, 10.0F);
    PoolCohortBank bank;
    bank.add_subcohort(a, 0, AquaticStage::LARVA, 2, 100, 0.50, 0.0, n_inst);
    bank.add_subcohort(a, 1, AquaticStage::LARVA, 2, 100, 0.52, 0.0, n_inst);  // |d dev| = 0.02
    bank.add_subcohort(a, 1, AquaticStage::LARVA, 3, 100, 0.50, 0.0, n_inst);  // other instar
    bank.add_subcohort(a, 1, AquaticStage::PUPA, 0, 100, 0.50, 0.0, n_inst);   // other stage
    bank.add_subcohort(b, 1, AquaticStage::LARVA, 2, 100, 0.50, 0.0, n_inst);  // other pool
    frozen_day(bank, world, params);
    EXPECT_EQ(bank.subcohorts().size(), 5U);
}

TEST(CohortMerge, EmergenceDelayWithinToleranceOfTheStageDuration) {
    PoolParams params = make_params();
    const int n_inst = params.aquatic_stages.last_larval_instar;
    const double stage_days = 1000.0;  // pupal rate 0.001 / day
    PoolCohortBank::Options opt;
    opt.master_seed = 9;
    opt.rate_override = [](AquaticStage, float) { return 0.001; };

    auto emergence_days = [&](const PoolParams& pp) {
        FakePoolWorld world;
        const uint32_t id = world.add(0, 0, 10.0F);
        PoolCohortBank bank(opt);
        bank.add_subcohort(id, 0, AquaticStage::PUPA, 0, 100, 0.500, 0.0, n_inst);
        bank.add_subcohort(id, 1, AquaticStage::PUPA, 0, 100, 0.519, 0.0, n_inst);
        const std::vector<float> rain = {0.0F};
        const std::vector<float> temp = {25.0F};
        const std::vector<float> sal = {0.0F};
        DayForcing f;
        f.n_cells = 1;
        f.rain_mm = rain.data();
        f.temp_c = temp.data();
        f.salinity_psu = sal.data();
        std::vector<int> days;  // one entry per emerged adult batch
        for (int d = 1; d <= 700; ++d) {
            bank.advance_day(world, f, pp);
            for (const auto& e : bank.collect_emergence()) {
                for (uint32_t k = 0; k < e.n; k += 100) days.push_back(d);
            }
        }
        return days;
    };

    PoolParams no_merge = params;
    no_merge.cohort.merge_tolerance = 0.0;
    const std::vector<int> separate = emergence_days(no_merge);  // 500 d and 481 d
    const std::vector<int> merged = emergence_days(params);      // both at ~491 d
    ASSERT_EQ(separate.size(), 2U);
    ASSERT_EQ(merged.size(), 2U);
    ASSERT_EQ(merged[0], merged[1]);  // really merged
    // Cohort emerging first (0.519) is delayed, the other advanced: max delay <= delta * duration.
    const int delay = merged[0] - separate[0];
    EXPECT_GT(delay, 0);
    EXPECT_LE(static_cast<double>(delay), params.cohort.merge_tolerance * stage_days);
}
