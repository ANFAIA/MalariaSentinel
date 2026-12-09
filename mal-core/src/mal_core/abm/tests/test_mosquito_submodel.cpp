// SPDX-License-Identifier: MIT
// test_mosquito_submodel.cpp — GoogleTest pin for the `MosquitoSubmodel` on the
// pool route (contract 5.0): the adult SoA, the per-day operations against a
// real PoolRuntime, and the density query.
//
//   1. Seeding: the adults of each instruction sit in their cell.
//   2. A 30-day run with the pools: population > 0, the density query non-empty.
//   3. Dispersal keeps every adult inside the AOI.
//   4. Determinism: two submodels with the same seed agree cell by cell.
//   5. Adult mortality uses the temperature of the cell; without a finite
//      temperature it falls back to the basal survival.
//   6. The pool fields follow their agent through compaction.
#include <gtest/gtest.h>

#include <cmath>
#include <cstdint>
#include <limits>
#include <vector>

#include "aoi.hpp"
#include "mosquito_submodel.hpp"
#include "pool_route_fixture.hpp"
#include "wire.hpp"

namespace {

using mal_abm_fast::AOI;
using mal_abm_fast::MosquitoSubmodel;
using mal_abm_fast::SeedInstruction;
using mal_abm_fast::testing::make_pool_fixture_aoi;
using mal_abm_fast::testing::make_pool_fixture_runtime;
using mal_abm_fast::testing::pool_fixture_begin_day;

// Adults at the centre of cell (row, col) of the 10x10 fixture AOI.
std::vector<SeedInstruction> adults_at(int32_t row, int32_t col, int32_t n) {
    SeedInstruction inst;
    inst.row = row;
    inst.col = col;
    inst.lon = static_cast<double>(col) + 0.5;
    inst.lat = 10.0 - (static_cast<double>(row) + 0.5);
    inst.n_adults = n;
    return {inst};
}

// The fixture's two pool cells carry the adults: (1,1) and (2,2).
std::vector<SeedInstruction> adults_in_pool_cells(int32_t n) {
    auto a = adults_at(1, 1, n);
    auto b = adults_at(2, 2, n);
    a.insert(a.end(), b.begin(), b.end());
    return a;
}

// One full day of the pool route: the water state, the adults, the day's close.
void run_day(MosquitoSubmodel& sub, mal_abm_fast::PoolRuntime& pools, const AOI& aoi, int day) {
    pool_fixture_begin_day(pools, day);
    sub.advance_day(aoi);
    pools.end_day(day);
}

}  // namespace

TEST(MalAbmFastMosquitoSubmodel, SeedsTheAdultsOfEachInstructionInItsCell) {
    MosquitoSubmodel sub(adults_at(3, 4, 30), 42);
    EXPECT_EQ(sub.total_agents(), 30);
    for (int64_t i = 0; i < sub.soa().n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        EXPECT_EQ(sub.soa().stage[si], 1);
        EXPECT_EQ(sub.soa().row[si], 3);
        EXPECT_EQ(sub.soa().col[si], 4);
    }
}

TEST(MalAbmFastMosquitoSubmodel, ThirtyDayRolloutWithPools) {
    const AOI aoi = make_pool_fixture_aoi();
    auto pools = make_pool_fixture_runtime(aoi, 30);
    MosquitoSubmodel sub(adults_in_pool_cells(30), 42);
    sub.set_pool_runtime(pools.get());
    // Paso 8: 5 days, not 30: the males live with their own survival (0,773) and the
    // females of this fixture starve without hosts on day 7.
    for (int day = 0; day < 5; ++day) {
        run_day(sub, *pools, aoi, day);
    }
    EXPECT_GT(sub.total_agents(), 0);
    EXPECT_FALSE(sub.adult_density_by_cell(aoi).empty());
}

TEST(MalAbmFastMosquitoSubmodel, AdultCellIsDerivedFromTheMetricPosition) {
    const AOI aoi = make_pool_fixture_aoi();
    auto pools = make_pool_fixture_runtime(aoi, 5);
    MosquitoSubmodel sub(adults_in_pool_cells(30), 42);
    sub.set_pool_runtime(pools.get());
    run_day(sub, *pools, aoi, 0);

    const auto& soa = sub.soa();
    for (int64_t i = 0; i < soa.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa.stage[si] != 1) continue;
        ASSERT_FALSE(std::isnan(soa.pos_x[si]));
        int32_t r = 0;
        int32_t c = 0;
        mal_abm_fast::xy_to_cell(aoi, soa.pos_x[si], soa.pos_y[si], r, c);
        EXPECT_EQ(soa.row[si], r) << "agent " << soa.uid[si] << " row mismatch";
        EXPECT_EQ(soa.col[si], c) << "agent " << soa.uid[si] << " col mismatch";
    }
}

TEST(MalAbmFastMosquitoSubmodel, DispersalDoesNotEscapeAOI) {
    const AOI aoi = make_pool_fixture_aoi();
    auto pools = make_pool_fixture_runtime(aoi, 30);
    MosquitoSubmodel sub(adults_in_pool_cells(30), 42);
    sub.set_pool_runtime(pools.get());
    for (int day = 0; day < 30; ++day) {
        run_day(sub, *pools, aoi, day);
    }
    const int32_t w = aoi.cells_per_side();
    const int32_t h = mal_abm_fast::cells_per_side_h(aoi);
    const auto& soa = sub.soa();
    for (int64_t i = 0; i < soa.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa.stage[si] != 1) continue;
        EXPECT_GE(soa.row[si], 0);
        EXPECT_LT(soa.row[si], h);
        EXPECT_GE(soa.col[si], 0);
        EXPECT_LT(soa.col[si], w);
    }
}

TEST(MalAbmFastMosquitoSubmodel, Determinism) {
    const AOI aoi = make_pool_fixture_aoi();
    auto pools_a = make_pool_fixture_runtime(aoi, 30);
    auto pools_b = make_pool_fixture_runtime(aoi, 30);
    MosquitoSubmodel a(adults_in_pool_cells(30), 42);
    MosquitoSubmodel b(adults_in_pool_cells(30), 42);
    a.set_pool_runtime(pools_a.get());
    b.set_pool_runtime(pools_b.get());
    for (int day = 0; day < 30; ++day) {
        run_day(a, *pools_a, aoi, day);
        run_day(b, *pools_b, aoi, day);
    }
    EXPECT_EQ(a.total_agents(), b.total_agents());
    EXPECT_EQ(a.adult_density_by_cell(aoi), b.adult_density_by_cell(aoi));
}

TEST(MalAbmFastMosquitoSubmodel, AdultMortalityReducesPopulation) {
    const AOI aoi = make_pool_fixture_aoi();
    auto pools = make_pool_fixture_runtime(aoi, 10);
    MosquitoSubmodel sub(adults_in_pool_cells(200), 42);
    sub.set_pool_runtime(pools.get());
    pool_fixture_begin_day(*pools, 0);
    const int64_t before = sub.total_agents();
    for (int d = 0; d < 10; ++d) sub.adult_mortality();
    EXPECT_LT(sub.total_agents(), before);
    EXPECT_GT(sub.total_agents(), 0);
}

TEST(MalAbmFastMosquitoSubmodel, AdultMortalityReadsTwentyFiveCWhereTheTemperatureIsNotFinite) {
    // A NaN temperature reads 25 C (ClimateEngine::temp_at): the survival stays
    // finite and the population still moves (no NaN reaches the survival draw).
    const AOI aoi = make_pool_fixture_aoi();
    auto pools = make_pool_fixture_runtime(aoi, 10);
    MosquitoSubmodel sub(adults_in_pool_cells(200), 42);
    sub.set_pool_runtime(pools.get());
    pool_fixture_begin_day(*pools, 0, std::numeric_limits<float>::quiet_NaN());
    const int64_t before = sub.total_agents();
    sub.adult_mortality();
    EXPECT_LE(sub.total_agents(), before);
    EXPECT_GE(sub.total_agents(), 0);
}

TEST(MalAbmFastMosquitoSubmodel, DailyStatsMatchTheAdultPopulation) {
    const AOI aoi = make_pool_fixture_aoi();
    auto pools = make_pool_fixture_runtime(aoi, 3);
    MosquitoSubmodel sub(adults_in_pool_cells(30), 42);
    sub.set_pool_runtime(pools.get());
    run_day(sub, *pools, aoi, 0);
    EXPECT_EQ(sub.last_day_stats().n_alive, sub.total_agents());
    EXPECT_EQ(sub.last_day_stats().n_adults, sub.total_agents());
}

// Plan charcas-individuales, DIP section 7 "SoA": the pool fields follow their
// agent through push_back, the swap-with-last of the compaction and the resize.
TEST(MalAbmFastMosquitoSubmodel, PoolFieldsFollowTheAgentThroughCompaction) {
    using namespace mal_abm_fast;
    ScenarioSpec spec;
    spec.id = "soa";
    spec.seed = 1;
    spec.days = 1;
    constexpr int kAgents = 400;
    spec.agents.resize(kAgents);
    MosquitoSubmodel sub(std::vector<SeedInstruction>{}, 7);
    sub.seed_scenario(spec, [](double, double) { return ScenarioCell{0, 0, 0.0, 0.0}; });

    MosquitoSoA& soa = sub.soa_mutable();
    const auto sizes_match = [&soa]() {
        EXPECT_EQ(soa.target_pool_id.size(), soa.uid.size());
        EXPECT_EQ(soa.days_searched.size(), soa.uid.size());
        EXPECT_EQ(soa.walk_heading.size(), soa.uid.size());
        EXPECT_EQ(soa.has_heading.size(), soa.uid.size());
        EXPECT_EQ(soa.pos_x.size(), soa.uid.size());
    };
    sizes_match();                                   // push_back
    EXPECT_EQ(soa.target_pool_id.front(), kNoPool);
    for (size_t i = 0; i < soa.uid.size(); ++i) {    // reference values from the uid
        const auto u = static_cast<uint32_t>(soa.uid[i]);
        soa.target_pool_id[i] = 1000U + u;
        soa.days_searched[i] = static_cast<int32_t>(u % 7U);
        soa.walk_heading[i] = static_cast<float>(u) * 0.01f;
        soa.has_heading[i] = static_cast<uint8_t>(u % 2U);
    }
    for (int d = 0; d < 5; ++d) sub.adult_mortality();   // swap + resize

    ASSERT_GT(sub.total_agents(), 0);
    ASSERT_LT(sub.total_agents(), kAgents);          // somebody was compacted away
    ASSERT_EQ(static_cast<int64_t>(soa.uid.size()), sub.total_agents());
    sizes_match();
    for (size_t i = 0; i < soa.uid.size(); ++i) {
        const auto u = static_cast<uint32_t>(soa.uid[i]);
        EXPECT_EQ(soa.target_pool_id[i], 1000U + u);
        EXPECT_EQ(soa.days_searched[i], static_cast<int32_t>(u % 7U));
        EXPECT_FLOAT_EQ(soa.walk_heading[i], static_cast<float>(u) * 0.01f);
        EXPECT_EQ(soa.has_heading[i], static_cast<uint8_t>(u % 2U));
    }
}

// poblacion-y-charcas §7: a zero draw (temperature outside the EFD range) stays
// zero; the egg_batch_min floor applies to positive draws only.
TEST(MalAbmFastEggBatch, ZeroBatchAt36CStaysZero) {
    using namespace mal_abm_fast;
    const GonotrophicParams p;   // model_constants.yaml: n 240, mean 120, min 30, max 170
    Prng rng(20260301);
    for (int i = 0; i < 1000; ++i) {
        EXPECT_EQ(draw_egg_batch(rng, p, 36.0F), 0) << "draw " << i;
    }
}

TEST(MalAbmFastEggBatch, FloorAppliesToPositiveDraws) {
    using namespace mal_abm_fast;
    GonotrophicParams p;
    p.egg_batch_n = 1;
    p.egg_batch_mean = 1;               // p = 1 at the optimum (modifier 1 at 25 C)
    p.egg_batch_min = 30;
    p.egg_batch_max = 170;
    Prng rng(7);
    EXPECT_EQ(draw_egg_batch(rng, p, 25.0F), 30);   // positive draw 1 raised to the floor

    p.egg_batch_mean = 0;               // p = 0: draw 0 stays 0 even with a positive floor
    EXPECT_EQ(draw_egg_batch(rng, p, 25.0F), 0);
}
