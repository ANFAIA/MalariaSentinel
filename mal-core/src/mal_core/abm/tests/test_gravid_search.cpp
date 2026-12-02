// SPDX-License-Identifier: MIT
// test_gravid_search.cpp — package E (plan charcas-individuales, DIP §7 row W1-E):
// daily search of the gravid female without a target (TP §4).
#include <gtest/gtest.h>

#include <cmath>
#include <cstdint>

#include "fake_pool_world.hpp"
#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/pool_oviposition.hpp"
#include "mal_abm_fast/prng.hpp"

namespace mal_abm_fast {
namespace {

using Kind = GravidSearchOutcome::Kind;
using testing::FakePoolWorld;

GravidSearchParams params() { return GravidSearchParams::from_config(load_config()); }

constexpr float kEggs = 120.0F;

TEST(GravidSearch, ParamsComeFromTheConfig) {
    const GravidSearchParams p = params();
    const ModelConfig& cfg = load_config();
    EXPECT_DOUBLE_EQ(p.perception_radius_m, cfg.oviposition.perception_radius_m);
    EXPECT_DOUBLE_EQ(p.none_weight, cfg.oviposition.none_weight);
    EXPECT_EQ(p.timeout_days, cfg.oviposition.timeout_days);
    // w_max is the largest of the five used weights; the best pool at d = 0 weighs 1.
    double mx = 0.0;
    for (const double w : p.type_weight) mx = std::max(mx, w);
    EXPECT_DOUBLE_EQ(p.w_max, mx);
    EXPECT_NEAR(p.decay_scale_m(), p.perception_radius_m / std::log(1.0 / p.edge_weight), 1e-12);
    EXPECT_EQ(p.exploration_steps(), static_cast<int>(std::floor(p.daily_move_capacity_m / p.exploration_step_m)));
    EXPECT_GE(p.exploration_steps(), 1);
}

// CUJ 2: open pool at 20 m (wet), urban pool at 60 m (wet), open pool at 30 m (dry).
// Expected 0.62 / 0.12 / 0.26 (none), +-0.02 with 1e5 draws.
TEST(GravidSearch, ProbabilitiesOfCuj2) {
    const GravidSearchParams prm = params();
    FakePoolWorld w;
    const uint32_t open20 = w.add(20.0F, 0.0F, 10.0F, PoolType::Open, true);
    const uint32_t urban60 = w.add(0.0F, 60.0F, 10.0F, PoolType::Urban, true);
    const uint32_t dry30 = w.add(-30.0F, 0.0F, 10.0F, PoolType::Open, false);

    // Analytic values first (the draw below must agree with them).
    const ChoiceProbabilities cp = gravid_choice_probabilities(prm, w, 0.0, 0.0);
    ASSERT_EQ(cp.ids.size(), 2U);
    EXPECT_EQ(cp.ids[0], open20);
    EXPECT_EQ(cp.ids[1], urban60);
    EXPECT_NEAR(cp.p[0], 0.62, 0.01);
    EXPECT_NEAR(cp.p[1], 0.12, 0.01);
    EXPECT_NEAR(cp.p_none, 0.26, 0.01);

    Prng rng(20260301);
    const int N = 100000;
    int n_open = 0, n_urban = 0, n_none = 0, n_dry = 0;
    for (int i = 0; i < N; ++i) {
        GravidSearchState st;
        FemaleWalk walk;    // at the origin each time
        const GravidSearchOutcome o = gravid_search_day(prm, w, st, walk, 5, kEggs, rng);
        if (o.kind == Kind::Oviposited) {
            if (o.target_pool_id == open20) ++n_open;
            else if (o.target_pool_id == urban60) ++n_urban;
            else if (o.target_pool_id == dry30) ++n_dry;
        } else {
            ++n_none;
        }
    }
    EXPECT_NEAR(static_cast<double>(n_open) / N, 0.62, 0.02);
    EXPECT_NEAR(static_cast<double>(n_urban) / N, 0.12, 0.02);
    EXPECT_NEAR(static_cast<double>(n_none) / N, 0.26, 0.02);
    EXPECT_EQ(n_dry, 0);   // a dry pool never enters
}

TEST(GravidSearch, ChosenPoolArrivesTheSameDayWithTheWholeLot) {
    const GravidSearchParams prm = params();
    FakePoolWorld w;
    w.add(0.0F, 0.0F, 10.0F, PoolType::Open, false);                     // dry, id 0
    const uint32_t p = w.add(10.0F, 0.0F, 10.0F, PoolType::Open, true);  // id 1
    Prng rng(5);
    int laid = 0;
    for (int i = 0; i < 200 && laid == 0; ++i) {
        GravidSearchState st;
        FemaleWalk walk;
        const GravidSearchOutcome o = gravid_search_day(prm, w, st, walk, 42, kEggs, rng);
        if (o.kind != Kind::Oviposited) continue;
        ++laid;
        EXPECT_TRUE(o.arrives_today);
        EXPECT_EQ(o.target_pool_id, p);
        EXPECT_EQ(o.lot.pool_id, p);
        EXPECT_EQ(o.lot.day, 42);
        EXPECT_FLOAT_EQ(o.lot.count, kEggs);
        EXPECT_TRUE(o.lot.is_eggs);
        EXPECT_DOUBLE_EQ(walk.x, 10.0);
        EXPECT_DOUBLE_EQ(walk.y, 0.0);
        EXPECT_EQ(st.days_searched, 0);
        EXPECT_EQ(st.target_pool_id, kNoPool);
    }
    EXPECT_EQ(laid, 1);
}

TEST(GravidSearch, AllDryMeansNoCandidateAndNeverOviposits) {
    const GravidSearchParams prm = params();
    FakePoolWorld w;
    w.add(10.0F, 0.0F, 10.0F, PoolType::Open, false);
    w.add(0.0F, 15.0F, 10.0F, PoolType::Open, false);
    Prng rng(9);
    for (int i = 0; i < 2000; ++i) {
        GravidSearchState st;
        FemaleWalk walk;
        EXPECT_NE(gravid_search_day(prm, w, st, walk, 1, kEggs, rng).kind, Kind::Oviposited);
    }
}

TEST(GravidSearch, NoPoolInRangeExploresAndRetriesTomorrow) {
    const GravidSearchParams prm = params();
    FakePoolWorld w;   // empty world
    Prng rng(3);
    GravidSearchState st;
    FemaleWalk walk{1000.0, 1000.0, 0.0, false};
    const GravidSearchOutcome o = gravid_search_day(prm, w, st, walk, 1, kEggs, rng);
    EXPECT_EQ(o.kind, Kind::Explored);
    EXPECT_FALSE(o.arrives_today);
    EXPECT_EQ(st.days_searched, 1);
    EXPECT_EQ(st.target_pool_id, kNoPool);
    EXPECT_TRUE(walk.has_heading);
    // She moved, by at most n steps of exploration_step_m.
    const double moved = std::hypot(walk.x - 1000.0, walk.y - 1000.0);
    EXPECT_GT(moved, 0.0);
    EXPECT_LE(moved, prm.exploration_steps() * prm.exploration_step_m + 1e-9);

    // She keeps walking from where she ended; a pool appearing within range is found.
    const uint32_t pid = w.add(static_cast<float>(walk.x) + 5.0F, static_cast<float>(walk.y), 10.0F,
                               PoolType::Open, true);
    bool laid = false;
    for (int day = 2; day < 400 && !laid; ++day) {
        GravidSearchState s2 = st;
        FemaleWalk w2 = walk;
        const GravidSearchOutcome o2 = gravid_search_day(prm, w, s2, w2, day, kEggs, rng);
        if (o2.kind == Kind::Oviposited) {
            laid = true;
            EXPECT_EQ(o2.target_pool_id, pid);
        }
    }
    EXPECT_TRUE(laid);
}

TEST(GravidSearch, ExplorationStaysInsideTheAoi) {
    const GravidSearchParams prm = params();
    FakePoolWorld w;
    Prng rng(8);
    GravidSearchState st;
    FemaleWalk walk{5.0, 5.0, 0.0, false};
    for (int i = 0; i < 20; ++i) {
        st = GravidSearchState{};
        gravid_search_day(prm, w, st, walk, 1, kEggs, rng, 100.0, 100.0);
        EXPECT_GE(walk.x, 0.0);
        EXPECT_LT(walk.x, 100.0);
        EXPECT_GE(walk.y, 0.0);
        EXPECT_LT(walk.y, 100.0);
    }
}

TEST(GravidSearch, AbandonsTheBatchAfterTimeoutDays) {
    const GravidSearchParams prm = params();
    ASSERT_EQ(prm.timeout_days, 7);
    FakePoolWorld w;
    Prng rng(4);
    GravidSearchState st;
    FemaleWalk walk;
    for (int day = 1; day <= prm.timeout_days - 1; ++day) {
        const GravidSearchOutcome o = gravid_search_day(prm, w, st, walk, day, kEggs, rng);
        EXPECT_EQ(o.kind, Kind::Explored) << "day " << day;
        EXPECT_EQ(st.days_searched, day);
    }
    const GravidSearchOutcome last = gravid_search_day(prm, w, st, walk, prm.timeout_days, kEggs, rng);
    EXPECT_EQ(last.kind, Kind::Abandoned);
    EXPECT_FALSE(last.arrives_today);
    EXPECT_EQ(st.days_searched, 0);   // state reset: she goes back to look for a host
    EXPECT_EQ(st.target_pool_id, kNoPool);
}

TEST(GravidSearch, SalinityAtOrAboveTheCapGivesWeightZero) {
    const GravidSearchParams prm = params();
    FakePoolWorld w;
    const uint32_t salty = w.add(5.0F, 0.0F, 10.0F, PoolType::Open, true,
                                 static_cast<float>(prm.salinity_hi_tol_ppt));   // exactly the cap
    const uint32_t fresh = w.add(0.0F, 5.0F, 10.0F, PoolType::Open, true, 0.0F);
    const ChoiceProbabilities cp = gravid_choice_probabilities(prm, w, 0.0, 0.0);
    ASSERT_EQ(cp.ids.size(), 2U);
    EXPECT_EQ(cp.ids[0], salty);
    EXPECT_DOUBLE_EQ(cp.p[0], 0.0);
    EXPECT_GT(cp.p[1], 0.0);
    Prng rng(6);
    int n_fresh = 0;
    for (int i = 0; i < 20000; ++i) {
        GravidSearchState st;
        FemaleWalk walk;
        const GravidSearchOutcome o = gravid_search_day(prm, w, st, walk, 1, kEggs, rng);
        EXPECT_NE(o.target_pool_id, salty);
        if (o.kind == Kind::Oviposited && o.target_pool_id == fresh) ++n_fresh;
    }
    EXPECT_NEAR(static_cast<double>(n_fresh) / 20000.0, cp.p[1], 0.02);
}

TEST(GravidSearch, PerceptionRadiusCutsBetween69And71Metres) {
    const GravidSearchParams prm = params();
    ASSERT_DOUBLE_EQ(prm.perception_radius_m, 70.0);
    FakePoolWorld w;
    const uint32_t in = w.add(69.0F, 0.0F, 10.0F, PoolType::Open, true);
    const uint32_t out = w.add(0.0F, -71.0F, 10.0F, PoolType::Open, true);
    const ChoiceProbabilities cp = gravid_choice_probabilities(prm, w, 0.0, 0.0);
    ASSERT_EQ(cp.ids.size(), 1U);
    EXPECT_EQ(cp.ids[0], in);
    // At 69 m the weight is ~edge_weight (0.3), and at 71 m it is exactly 0 by the cut.
    Prng rng(12);
    int n_in = 0;
    const int N = 40000;
    for (int i = 0; i < N; ++i) {
        GravidSearchState st;
        FemaleWalk walk;
        const GravidSearchOutcome o = gravid_search_day(prm, w, st, walk, 1, kEggs, rng);
        EXPECT_NE(o.target_pool_id, out);
        if (o.kind == Kind::Oviposited && o.target_pool_id == in) ++n_in;
    }
    const double w_in = std::exp(-69.0 / prm.decay_scale_m());
    const double p_in = w_in / (prm.none_weight + w_in);
    EXPECT_NEAR(static_cast<double>(n_in) / N, p_in, 0.02);
}

TEST(GravidSearch, TheDrawIsDeterministicGivenTheSeed) {
    const GravidSearchParams prm = params();
    FakePoolWorld w;
    w.add(20.0F, 0.0F, 10.0F, PoolType::Open, true);
    w.add(0.0F, 40.0F, 10.0F, PoolType::Urban, true);
    Prng a(77), b(77);
    for (int i = 0; i < 500; ++i) {
        GravidSearchState sa, sb;
        FemaleWalk wa, wb;
        const auto oa = gravid_search_day(prm, w, sa, wa, i, kEggs, a);
        const auto ob = gravid_search_day(prm, w, sb, wb, i, kEggs, b);
        ASSERT_EQ(oa.kind, ob.kind);
        ASSERT_EQ(oa.target_pool_id, ob.target_pool_id);
        ASSERT_DOUBLE_EQ(wa.x, wb.x);
    }
}

}  // namespace
}  // namespace mal_abm_fast
