// SPDX-License-Identifier: MIT
// test_competition.cpp — Beverton-Holt per lot of the per-pool bank (package D,
// plan charcas-individuales, DIP §7 "BH por lote", E20-like case of the bank alone).
#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>
#include <numeric>
#include <vector>

#include "fake_pool_world.hpp"
#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/pool_aquatic.hpp"
#include "mal_abm_fast/pool_cohort_bank.hpp"
#include "mal_abm_fast/species_params.hpp"
#include "mal_abm_fast/thermal_responses.hpp"

using namespace mal_abm_fast;
using mal_abm_fast::testing::FakePoolWorld;

namespace {

struct Forcing {
    std::vector<float> rain{0.0F};
    std::vector<float> temp{25.0F};
    std::vector<float> sal{0.0F};
    DayForcing f;
    explicit Forcing(float temp_c = 25.0F, float rain_mm = 0.0F, int day = 0) {
        temp[0] = temp_c;
        rain[0] = rain_mm;
        f.day = day;
        f.n_cells = 1;
        f.rain_mm = rain.data();
        f.temp_c = temp.data();
        f.salinity_psu = sal.data();
    }
};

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

uint64_t run_to_emergence(PoolCohortBank& bank, const IPoolWorld& world, const PoolParams& params,
                          int days) {
    uint64_t emerged = 0;
    for (int day = 1; day <= days; ++day) {
        Forcing fd(25.0F, 0.0F, day);
        bank.advance_day(world, fd.f, params);
        for (const auto& e : bank.collect_emergence()) emerged += e.n;
    }
    return emerged;
}

}  // namespace

TEST(Competition, SimultaneousLotsShareP_AnyPermutation) {
    const PoolParams params = make_params();
    FakePoolWorld world;
    const uint32_t id = world.add(0, 0, 10.0F);
    Forcing forc;

    std::vector<Lot> lots = {{id, 0, 120.0F, true}, {id, 0, 80.0F, true}, {id, 0, 50.0F, false}};
    std::vector<size_t> perm(lots.size());
    std::iota(perm.begin(), perm.end(), size_t{0});
    double ref_p = -1.0;
    do {
        PoolCohortBank bank;
        bank.advance_day(world, forc.f, params);  // stores the cell temperature
        for (const size_t k : perm) bank.add_lot(lots[k]);
        bank.resolve_arrivals(world, params);
        ASSERT_FALSE(bank.subcohorts().empty());
        for (const auto& c : bank.subcohorts()) {
            EXPECT_EQ(c.ln_p, bank.subcohorts().front().ln_p);  // identical p for all lots
        }
        if (ref_p < 0) ref_p = bank.last_p(id);
        EXPECT_EQ(bank.last_p(id), ref_p);
    } while (std::next_permutation(perm.begin(), perm.end()));

    // p = s0 K / (K + N), N = eggs discounted over d_egg + the L1 lot.
    const double d_egg = 1.0 / egg_development_rate(25.0F);
    const double surv = std::pow(1.0 - params.aquatic_stages.egg_daily_mort, d_egg);
    const double n = (120.0 + 80.0) * surv + 50.0;
    const double k = params.larva.capacity_per_m2 * 10.0;
    EXPECT_NEAR(ref_p, params.larva.survival_s0 * k / (k + n), 1e-6);
}

TEST(Competition, Cuj4_NCountsAliveLarvaePlusDiscountedEggs) {
    const PoolParams params = make_params();
    FakePoolWorld world;
    const uint32_t id = world.add(0, 0, 3.8F);
    Forcing forc;
    PoolCohortBank bank;
    bank.advance_day(world, forc.f, params);
    bank.add_subcohort(id, -3, AquaticStage::LARVA, 2, 3000, 0.1, 0.0,
                       params.aquatic_stages.last_larval_instar);
    ASSERT_EQ(bank.larvae_alive(id), 3000U);
    bank.add_lot({id, 0, 120.0F, true});
    bank.resolve_arrivals(world, params);
    EXPECT_NEAR(bank.last_n(id), 3000.0 + 120.0 * 0.91, 3.0);  // CUJ 4: ~3109
    EXPECT_NEAR(bank.last_p(id), 0.35, 0.005);
    // The lot does not count as larvae until it has hatched.
    EXPECT_EQ(bank.larvae_alive(id), 3000U);
}

TEST(Competition, CumulativeSurvivalToPupaIndependentOfLarvalDuration) {
    PoolParams params = make_params();
    params.aquatic_stages.pupa_daily_mort = 0.0;  // measure survival to pupa alone
    FakePoolWorld world;
    const uint32_t id = world.add(0, 0, 100.0F);
    const int64_t n0 = 20000;
    const double k = params.larva.capacity_per_m2 * 100.0;
    const double p_expected = params.larva.survival_s0 * k / (k + static_cast<double>(n0));

    // Per-instar rate 0.5 -> 8 d of larval life; 0.225 -> 17.8 d (ODD at 25 C).
    for (const double instar_rate : {0.5, 0.225}) {
        PoolCohortBank::Options opt;
        opt.master_seed = 11;
        opt.rate_override = [instar_rate](AquaticStage s, float t) -> double {
            if (s == AquaticStage::LARVA) return instar_rate;
            if (s == AquaticStage::EGG) return egg_development_rate(t);
            return 0.5;
        };
        PoolCohortBank bank(opt);
        Forcing forc;
        bank.advance_day(world, forc.f, params);
        bank.add_lot({id, 0, static_cast<float>(n0), false});
        bank.resolve_arrivals(world, params);
        const uint64_t emerged = run_to_emergence(bank, world, params, 80);
        EXPECT_NEAR(static_cast<double>(emerged) / static_cast<double>(n0), p_expected, 0.01)
            << "instar rate " << instar_rate;
    }
    // The pure helper agrees: same p at 8 d and at 17.8 d.
    const std::vector<double> fast(20, 0.5);
    const std::vector<double> slow(40, 0.225);
    EXPECT_NEAR(survival_to_pupa(p_expected, 1.0, fast, 4), p_expected, 1e-9);
    EXPECT_NEAR(survival_to_pupa(p_expected, 1.0, slow, 4), p_expected, 1e-9);
}

TEST(Competition, SalinityFactorIsAppliedOverTheWholePhase) {
    PoolParams params = make_params();
    params.aquatic_stages.pupa_daily_mort = 0.0;
    FakePoolWorld world;
    const SpeciesParams& sp = *params.species;
    const float psu = 0.5F * (sp.salinity_opt_ppt + sp.salinity_hi_tol_ppt);
    const float s_hat = salinity_suitability(sp, psu);
    ASSERT_GT(s_hat, 0.0F);
    ASSERT_LT(s_hat, 1.0F);
    const uint32_t id = world.add(0, 0, 100.0F, PoolType::Open, true, psu);
    PoolCohortBank::Options opt;
    opt.master_seed = 5;
    PoolCohortBank bank(opt);
    Forcing forc;
    bank.advance_day(world, forc.f, params);
    const int64_t n0 = 20000;
    bank.add_lot({id, 0, static_cast<float>(n0), false});
    bank.resolve_arrivals(world, params);
    const uint64_t emerged = run_to_emergence(bank, world, params, 60);
    const double expected = bank.last_p(id) * static_cast<double>(s_hat);
    EXPECT_NEAR(static_cast<double>(emerged) / static_cast<double>(n0), expected, 0.01);
}

TEST(Competition, E20LikeLotsInOneSmallPool) {
    // One pool of 0.096 m2 (K = 154), one L1 lot, no rain, no desiccation: survival to
    // pupa = s0 K / (K + N) = 0.44 / 0.29 / 0.12 for 32 / 128 / 512 larvae.
    PoolParams params = make_params();
    params.aquatic_stages.pupa_daily_mort = 0.0;
    const struct {
        float n;
        double expected;
    } cases[] = {{32.0F, 0.44}, {128.0F, 0.29}, {512.0F, 0.12}};
    for (const auto& c : cases) {
        double sum = 0.0;
        const int replicas = 200;
        for (int r = 0; r < replicas; ++r) {
            FakePoolWorld world;
            const uint32_t id = world.add(0, 0, 0.096F);
            PoolCohortBank::Options opt;
            opt.master_seed = static_cast<uint64_t>(1000 + r);
            PoolCohortBank bank(opt);
            Forcing forc;
            bank.advance_day(world, forc.f, params);
            bank.add_lot({id, 0, c.n, false});
            bank.resolve_arrivals(world, params);
            const uint64_t emerged = run_to_emergence(bank, world, params, 60);
            sum += static_cast<double>(emerged) / static_cast<double>(c.n);
        }
        EXPECT_NEAR(sum / replicas, c.expected, 0.02) << "lot " << c.n;
    }
}

TEST(Competition, SameSeedSameResult) {
    const PoolParams params = make_params();
    auto run = [&](uint64_t seed) {
        FakePoolWorld world;
        const uint32_t a = world.add(0, 0, 1.0F);
        const uint32_t b = world.add(5, 5, 2.0F);
        PoolCohortBank::Options opt;
        opt.master_seed = seed;
        PoolCohortBank bank(opt);
        Forcing forc;
        bank.advance_day(world, forc.f, params);
        bank.add_lot({b, 0, 300.0F, false});
        bank.add_lot({a, 0, 200.0F, false});
        bank.resolve_arrivals(world, params);
        for (int day = 1; day <= 12; ++day) {
            Forcing fd(25.0F, 0.0F, day);
            bank.advance_day(world, fd.f, params);
        }
        return std::vector<uint64_t>{bank.larvae_alive(a), bank.larvae_alive(b)};
    };
    EXPECT_EQ(run(7), run(7));
}
