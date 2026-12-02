// SPDX-License-Identifier: MIT
// test_desiccation.cpp — desiccation in dry pools, TP §5 / CUJ 6 (package D, DIP §7).
#include <gtest/gtest.h>

#include <cmath>
#include <vector>

#include "fake_pool_world.hpp"
#include "mal_abm_fast/aquatic_stress.hpp"
#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/pool_aquatic.hpp"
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
    p.aquatic_stages.egg_daily_mort = 0.0;   // isolate desiccation
    p.aquatic_stages.pupa_daily_mort = 0.0;
    return p;
}

struct DryDay {
    std::vector<float> rain{0.0F};
    std::vector<float> temp{25.0F};
    std::vector<float> sal{0.0F};
    DayForcing f;
    DryDay() {
        f.n_cells = 1;
        f.rain_mm = rain.data();
        f.temp_c = temp.data();
        f.salinity_psu = sal.data();
    }
};

}  // namespace

TEST(Desiccation, ConstantsAreTheSpecifiedOnes) {
    const AquaticStressCfg& a = load_config().aquatic_stress;
    EXPECT_DOUBLE_EQ(a.desicc_late_grace_days, 1.0);
    EXPECT_DOUBLE_EQ(a.desicc_late_daily, 0.5);
}

TEST(Desiccation, EarlyStagesMatchTheExistingRateFunction) {
    const PoolParams params = make_params();
    for (int d = 0; d <= 20; ++d) {
        const double expected = static_cast<double>(desiccation_rate(d));
        EXPECT_NEAR(desiccation_mortality(params.aquatic_stress, AquaticStage::EGG, 0, d), expected,
                    1e-6);
        EXPECT_NEAR(desiccation_mortality(params.aquatic_stress, AquaticStage::LARVA, 1, d),
                    expected, 1e-6);
        EXPECT_NEAR(desiccation_mortality(params.aquatic_stress, AquaticStage::LARVA, 2, d),
                    expected, 1e-6);
    }
}

TEST(Desiccation, LateStagesHalveEveryDryDayAfterTheGrace) {
    const PoolParams params = make_params();
    EXPECT_EQ(desiccation_mortality(params.aquatic_stress, AquaticStage::LARVA, 3, 1), 0.0);
    EXPECT_EQ(desiccation_mortality(params.aquatic_stress, AquaticStage::LARVA, 4, 2), 0.5);
    EXPECT_EQ(desiccation_mortality(params.aquatic_stress, AquaticStage::PUPA, 0, 5), 0.5);
}

TEST(Desiccation, LateLarvaeAndPupaeSurvival_12p5PercentAfter4Days_1p6After7) {
    const PoolParams params = make_params();
    const int n_inst = params.aquatic_stages.last_larval_instar;
    const int64_t n = 400000;
    FakePoolWorld world;
    const uint32_t id = world.add(0, 0, 10.0F);
    PoolCohortBank::Options opt;
    opt.master_seed = 21;
    PoolCohortBank bank(opt);
    bank.add_subcohort(id, 0, AquaticStage::LARVA, 3, n, 0.3, 0.0, n_inst);
    bank.add_subcohort(id, 0, AquaticStage::LARVA, 4, n, 0.3, 0.0, n_inst);
    bank.add_subcohort(id, 0, AquaticStage::PUPA, 0, n, 0.3, 0.0, n_inst);
    DryDay day;
    for (int d = 1; d <= 7; ++d) {
        world.set_wet(id, false, d);
        day.f.day = d;
        bank.advance_day(world, day.f, params);
        if (d == 4 || d == 7) {
            const double expected = d == 4 ? 0.125 : 0.015625;
            for (const auto& [stage, instar] :
                 {std::pair{AquaticStage::LARVA, 3}, std::pair{AquaticStage::LARVA, 4},
                  std::pair{AquaticStage::PUPA, -1}}) {
                const double surv = static_cast<double>(bank.count_by_stage(id, stage, instar)) /
                                    static_cast<double>(n);
                EXPECT_NEAR(surv, expected, 0.005) << "day " << d;
            }
        }
    }
    // Development paused while dry.
    for (const auto& c : bank.subcohorts()) EXPECT_DOUBLE_EQ(c.development, 0.3);
}

TEST(Desiccation, EggsAndEarlyInstarsFollowTheExistingConstants) {
    const PoolParams params = make_params();
    const int n_inst = params.aquatic_stages.last_larval_instar;
    const int64_t n = 400000;
    FakePoolWorld world;
    const uint32_t id = world.add(0, 0, 10.0F);
    PoolCohortBank::Options opt;
    opt.master_seed = 22;
    PoolCohortBank bank(opt);
    bank.add_subcohort(id, 0, AquaticStage::EGG, 0, n, 0.2, 0.0, n_inst);
    bank.add_subcohort(id, 0, AquaticStage::LARVA, 1, n, 0.2, 0.0, n_inst);
    bank.add_subcohort(id, 0, AquaticStage::LARVA, 2, n, 0.2, 0.0, n_inst);
    DryDay day;
    double expected = 1.0;
    for (int d = 1; d <= 14; ++d) {
        world.set_wet(id, false, d);
        day.f.day = d;
        bank.advance_day(world, day.f, params);
        expected *= 1.0 - static_cast<double>(desiccation_rate(d));
        if (d == 5) EXPECT_EQ(bank.count_by_stage(id, AquaticStage::EGG), static_cast<uint64_t>(n));
    }
    EXPECT_LT(expected, 0.9);  // the ramp did bite by day 14
    for (const auto& [stage, instar] : {std::pair{AquaticStage::EGG, -1},
                                        std::pair{AquaticStage::LARVA, 1},
                                        std::pair{AquaticStage::LARVA, 2}}) {
        const double surv = static_cast<double>(bank.count_by_stage(id, stage, instar)) /
                            static_cast<double>(n);
        EXPECT_NEAR(surv, expected, 0.005);
    }
}

TEST(Desiccation, SurvivorsResumeDevelopmentWhenThePoolRefills) {
    const PoolParams params = make_params();
    const int n_inst = params.aquatic_stages.last_larval_instar;
    FakePoolWorld world;
    const uint32_t id = world.add(0, 0, 10.0F);
    PoolCohortBank bank;
    bank.add_subcohort(id, 0, AquaticStage::LARVA, 4, 100000, 0.3, 0.0, n_inst);
    DryDay day;
    world.set_wet(id, false, 3);
    bank.advance_day(world, day.f, params);
    ASSERT_EQ(bank.subcohorts().size(), 1U);
    EXPECT_DOUBLE_EQ(bank.subcohorts()[0].development, 0.3);
    world.set_wet(id, true);
    bank.advance_day(world, day.f, params);
    ASSERT_EQ(bank.subcohorts().size(), 1U);
    EXPECT_GT(bank.subcohorts()[0].development, 0.3);
}
