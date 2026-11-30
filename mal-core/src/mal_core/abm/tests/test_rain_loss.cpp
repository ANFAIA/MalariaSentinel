// SPDX-License-Identifier: MIT
// test_rain_loss.cpp — larval loss by rain, TP §6 / CUJ 5 (package D, DIP §7).
#include <gtest/gtest.h>

#include <cmath>
#include <vector>

#include "fake_pool_world.hpp"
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
    return p;
}

// The provisional W0 values of TP §6 (l_max 0.6, Q_ref 23.7 mm), independent of the YAML.
RainLossCfg provisional() {
    RainLossCfg c;
    c.l_max = 0.6;
    c.q_ref = 23.7;
    c.stage_ratio_l1 = 1.0;
    c.stage_ratio_l2 = 0.76;
    c.stage_ratio_l3 = 0.51;
    c.stage_ratio_l4 = 0.27;
    c.egg_ratio = 0.0;
    c.pupa_ratio = 0.0;
    return c;
}

}  // namespace

TEST(RainLoss, ZeroMonotoneSaturating) {
    const RainLossCfg c = provisional();
    EXPECT_EQ(rain_loss_excess(c, 0.0), 0.0);
    EXPECT_EQ(rain_loss_excess(c, -3.0), 0.0);
    double prev = 0.0;
    double prev_step = 1e9;
    for (double r = 1.0; r <= 200.0; r += 1.0) {
        const double l = rain_loss_excess(c, r);
        EXPECT_GT(l, prev);
        EXPECT_LT(l - prev, prev_step + 1e-15);  // concave: increments shrink
        prev_step = l - prev;
        prev = l;
        EXPECT_LT(l, c.l_max);
    }
    EXPECT_NEAR(rain_loss_excess(c, 1e6), c.l_max, 1e-12);
}

TEST(RainLoss, Cuj5HandComputedAt25mm) {
    // l(25) = 0.6 * (1 - exp(-25 / 23.7)) = 0.39105; times the stage ratios.
    const RainLossCfg c = provisional();
    EXPECT_NEAR(rain_loss_excess(c, 25.0), 0.3911, 1e-4);
    EXPECT_NEAR(rain_loss(c, 25.0, AquaticStage::LARVA, 1), 0.3911, 1e-4);
    EXPECT_NEAR(rain_loss(c, 25.0, AquaticStage::LARVA, 2), 0.2972, 1e-4);
    EXPECT_NEAR(rain_loss(c, 25.0, AquaticStage::LARVA, 3), 0.1994, 1e-4);
    EXPECT_NEAR(rain_loss(c, 25.0, AquaticStage::LARVA, 4), 0.1056, 1e-4);
    EXPECT_EQ(rain_loss(c, 25.0, AquaticStage::EGG, 0), 0.0);
    EXPECT_EQ(rain_loss(c, 25.0, AquaticStage::PUPA, 0), 0.0);
}

TEST(RainLoss, YamlDefaultsAreTheCalibratedPair) {
    // tools/calibrate_rain_loss.py best fit (config/calibration/rain_loss_region.json).
    const RainLossCfg& y = load_config().rain_loss;
    EXPECT_DOUBLE_EQ(y.l_max, 0.49);
    EXPECT_DOUBLE_EQ(y.q_ref, 13.88);
    EXPECT_DOUBLE_EQ(y.stage_ratio_l1, 1.0);
    EXPECT_DOUBLE_EQ(y.stage_ratio_l4, 0.27);
}

TEST(RainLoss, BankAppliesBinomialLossToWetPoolsOnly) {
    PoolParams params = make_params();
    params.rain_loss = provisional();
    params.aquatic_stages.egg_daily_mort = 0.0;
    params.aquatic_stages.pupa_daily_mort = 0.0;
    FakePoolWorld world;
    const uint32_t wet = world.add(0, 0, 10.0F);
    const uint32_t dry = world.add(1, 1, 10.0F, PoolType::Open, false);
    const int n_inst = params.aquatic_stages.last_larval_instar;

    const int64_t n = 200000;
    PoolCohortBank::Options opt;
    opt.master_seed = 3;
    PoolCohortBank bank(opt);
    for (const uint32_t pid : {wet, dry}) {
        bank.add_subcohort(pid, 0, AquaticStage::LARVA, 1, n, 0.0, 0.0, n_inst);
        bank.add_subcohort(pid, 0, AquaticStage::LARVA, 4, n, 0.0, 0.0, n_inst);
        bank.add_subcohort(pid, 0, AquaticStage::EGG, 0, n, 0.0, 0.0, n_inst);
        bank.add_subcohort(pid, 0, AquaticStage::PUPA, 0, n, 0.0, 0.0, n_inst);
    }
    // Temperature 5 C: below every development threshold, so only rain acts.
    const std::vector<float> rain = {25.0F};
    const std::vector<float> temp = {5.0F};
    const std::vector<float> sal = {0.0F};
    DayForcing f;
    f.day = 1;
    f.n_cells = 1;
    f.rain_mm = rain.data();
    f.temp_c = temp.data();
    f.salinity_psu = sal.data();
    bank.advance_day(world, f, params);

    const double nn = static_cast<double>(n);
    EXPECT_NEAR(1.0 - static_cast<double>(bank.count_by_stage(wet, AquaticStage::LARVA, 1)) / nn,
                0.3911, 0.004);
    EXPECT_NEAR(1.0 - static_cast<double>(bank.count_by_stage(wet, AquaticStage::LARVA, 4)) / nn,
                0.1056, 0.004);
    EXPECT_EQ(bank.count_by_stage(wet, AquaticStage::EGG), static_cast<uint64_t>(n));
    EXPECT_EQ(bank.count_by_stage(wet, AquaticStage::PUPA), static_cast<uint64_t>(n));
    // A dry pool takes no rain loss (the dry streak of 1 day is within the grace).
    EXPECT_EQ(bank.count_by_stage(dry, AquaticStage::LARVA, 1), static_cast<uint64_t>(n));
    EXPECT_EQ(bank.count_by_stage(dry, AquaticStage::LARVA, 4), static_cast<uint64_t>(n));
}

TEST(RainLoss, NoRainNoLoss) {
    PoolParams params = make_params();
    FakePoolWorld world;
    const uint32_t id = world.add(0, 0, 10.0F);
    PoolCohortBank bank;
    bank.add_subcohort(id, 0, AquaticStage::LARVA, 1, 50000, 0.0, 0.0,
                       params.aquatic_stages.last_larval_instar);
    const std::vector<float> rain = {0.0F};
    const std::vector<float> temp = {5.0F};
    const std::vector<float> sal = {0.0F};
    DayForcing f;
    f.n_cells = 1;
    f.rain_mm = rain.data();
    f.temp_c = temp.data();
    f.salinity_psu = sal.data();
    bank.advance_day(world, f, params);
    EXPECT_EQ(bank.larvae_alive(id), 50000U);
}
