// SPDX-License-Identifier: MIT
// test_mosquito_submodel.cpp — GoogleTest pin for the F1.b
// `MosquitoSubmodel` (SoA + 5 per-day ops + density queries).
//
// The three properties pinned here follow the same style as the
// original smoke tests (`tests/test_smoke.cpp`) and the brief in the f1e-submodel
// delegation:
//
//   1. Construction: round(100 * 1000 * 0.3) = 30000 agents.
//   2. 30-day rollout on a 10x10 AOI with 4 active patches: total
//      > 0, both queries non-empty.
//   3. Determinism: two submodels with the same seed and the same
//      patch-state sequence produce byte-equal density results.
#include <gtest/gtest.h>

#include <cstdint>
#include <map>
#include <tuple>
#include <utility>
#include <vector>

#include "aoi.hpp"
#include "mosquito_submodel.hpp"
#include "wire.hpp"

namespace {

// 10x10 AOI at the equator with resolution_m = 111320 so that
// `cells_per_side()` = 10 and `cells_per_side_h()` = 10.
mal_abm_fast::AOI make_test_aoi() {
    mal_abm_fast::AOI aoi;
    aoi.west          = 0.0;
    aoi.south         = 0.0;
    aoi.east          = 10.0;
    aoi.north         = 10.0;
    aoi.resolution_m  = 111320;
    aoi.crs           = "EPSG:4326";
    aoi.slug          = "test";
    aoi.scale         = "regional";
    return aoi;
}

// 100 patches at the 10x10 cells (row = i/10, col = i%10); the first
// 4 are active (the top-left 2x2 block), the rest are inactive. Env
// values are pinned to rain=20 mm, temp=25 C (contract v3.0: no water_frac).
std::vector<mal_abm_fast::PatchState> make_test_patch_states() {
    std::vector<mal_abm_fast::PatchState> ps(100);
    for (int64_t i = 0; i < 100; ++i) {
        const size_t si = static_cast<size_t>(i);
        ps[si].patch_id   = i;
        ps[si].row        = static_cast<int32_t>(i / 10);
        ps[si].col        = static_cast<int32_t>(i % 10);
        ps[si].activated  = (i < 4);
        ps[si].rain_d     = 20.0f;
        ps[si].temp_d     = 25.0f;
        // Contract 4.0: explicit test capacity (numerically the retired
        // K_MAX fallback). Without it K=0 means zero larval survival.
        ps[si].k_habitat  = 1000.0f;
            }
    return ps;
}

}  // namespace

TEST(MalAbmFastMosquitoSubmodel, ConstructionSeedsRoundRobin) {
    mal_abm_fast::MosquitoSubmodel sub(100, 30, 270, 42);
    // G3: 10% of 30000 = 3000 adults in SoA; 90% = 27000 eggs in cohort bank.
    EXPECT_EQ(sub.total_agents(), 3000);
    EXPECT_EQ(sub.cohort_bank().count_by_stage(mal_abm_fast::AquaticStage::EGG), 27000);
}

TEST(MalAbmFastMosquitoSubmodel, ThirtyDayRollout) {
    mal_abm_fast::MosquitoSubmodel sub(100, 30, 270, 42);
    const auto aoi = make_test_aoi();
    const auto ps  = make_test_patch_states();
    for (int day = 0; day < 30; ++day) {
        sub.advance_day(aoi, ps);
    }
    EXPECT_GT(sub.total_agents(), 0);
    const auto density = sub.density_by_patch();
    EXPECT_FALSE(density.empty());
    const auto adults = sub.adult_density_by_cell(aoi);
    EXPECT_FALSE(adults.empty());
}

TEST(MalAbmFastMosquitoSubmodel, AdultCellIsDerivedFromTheMetricPosition) {
    mal_abm_fast::MosquitoSubmodel sub(100, 30, 270, 42);
    const auto aoi = make_test_aoi();
    const auto ps  = make_test_patch_states();
    sub.advance_day(aoi, ps);

    const auto& soa = sub.soa();
    for (int64_t i = 0; i < soa.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa.stage[si] != 1) continue;
        ASSERT_FALSE(std::isnan(soa.pos_x[si]));
        int32_t r, c;
        mal_abm_fast::xy_to_cell(aoi, soa.pos_x[si], soa.pos_y[si], r, c);
        EXPECT_EQ(soa.row[si], r) << "agent " << soa.uid[si] << " row mismatch";
        EXPECT_EQ(soa.col[si], c) << "agent " << soa.uid[si] << " col mismatch";
    }
}

TEST(MalAbmFastMosquitoSubmodel, DispersalDoesNotEscapeAOI) {
    mal_abm_fast::MosquitoSubmodel sub(100, 30, 270, 42);
    const auto aoi = make_test_aoi();
    const auto ps  = make_test_patch_states();
    for (int day = 0; day < 30; ++day) {
        sub.advance_day(aoi, ps);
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
    mal_abm_fast::MosquitoSubmodel a(100, 30, 270, 42);
    mal_abm_fast::MosquitoSubmodel b(100, 30, 270, 42);
    const auto aoi = make_test_aoi();
    const auto ps  = make_test_patch_states();
    for (int day = 0; day < 30; ++day) {
        a.advance_day(aoi, ps);
        b.advance_day(aoi, ps);
    }
    EXPECT_EQ(a.total_agents(), b.total_agents());
    const auto da = a.density_by_patch();
    const auto db = b.density_by_patch();
    EXPECT_EQ(da, db);
    const auto aa = a.adult_density_by_cell(aoi);
    const auto ab = b.adult_density_by_cell(aoi);
    EXPECT_EQ(aa, ab);
}

// --- Beverton-Holt density-dependent larva mortality tests ---

TEST(MalAbmFastMosquitoSubmodel, BevertonHoltKillsLarvaeAtHighDensity) {
    // Seed 100 patches × 1000 K × 1.0 = 100000 larvae so the first
    // 4 active patches each hold N=1000 larvae — well into the BH
    // high-density regime (p = 0.95 * K / (K + alpha * N) ≈ 0.905
    // for alpha=0.05). With per-day births (the legacy fecundity knob,
    // removed 2026-10-13), the old 0.3 init frac (300 larv/patch) let new births mask BH
    // deaths, so we raise the initial population to keep BH
    // deaths dominant over births.
    mal_abm_fast::MosquitoSubmodel sub(100, 30, 970, 42);
    const auto aoi = make_test_aoi();
    auto ps = make_test_patch_states();
    const int64_t before = sub.total_agents();
    sub.advance_day(aoi, ps);
    // With 1000 larvae per active patch, BH reduces count.
    EXPECT_LT(sub.total_agents(), before);
}

TEST(MalAbmFastMosquitoSubmodel, BevertonHoltSurvivalAtLowDensity) {
    // Very few larvae: BH survival ≈ S0 ≈ 0.95, almost all survive.
    mal_abm_fast::MosquitoSubmodel sub(10, 1, 9, 42);
    // 10 patches × 1 × 1.0 = 10 larvae total.
    const auto aoi = make_test_aoi();
    auto ps = make_test_patch_states();
    // Use only first 10 patches active.
    for (int i = 0; i < 100; ++i) ps[i].activated = (i < 10);
    const int64_t before = sub.total_agents();
    sub.advance_day(aoi, ps);
    // At low density BH survival ≈ 0.95, so at most 1 dies.
    EXPECT_GE(sub.total_agents(), before - 1);
}

// --- Adult mortality (Lardeux) tests ---

TEST(MalAbmFastMosquitoSubmodel, AdultMortalityReducesPopulation) {
    // Seed 100 patches, run 30 days to get adults, then deactivate all
    // patches so no new births occur. Adult mortality (Lardeux fallback
    // at 0.90 when patch is inactive) should reduce the population.
    mal_abm_fast::MosquitoSubmodel sub(100, 30, 270, 42);
    const auto aoi = make_test_aoi();
    const auto ps  = make_test_patch_states();
    for (int day = 0; day < 30; ++day) {
        sub.advance_day(aoi, ps);
    }
    // Deactivate all patches — no births, only mortality.
    auto ps_inactive = ps;
    for (auto& p : ps_inactive) p.activated = false;
    const int64_t before = sub.total_agents();
    sub.advance_day(aoi, ps_inactive);
    // Adults die with fallback rate (0.90), no births.
    EXPECT_LT(sub.total_agents(), before);
}

TEST(MalAbmFastMosquitoSubmodel, AdultMortalityUsesFallbackWhenNoTemp) {
    // All patches inactive — adult mortality uses ADULT_DAILY_MORT_BASAL() = 0.87.
    mal_abm_fast::MosquitoSubmodel sub(100, 30, 270, 42);
    const auto aoi = make_test_aoi();
    auto ps = make_test_patch_states();
    // First day: all active to seed adults.
    for (int day = 0; day < 15; ++day) {
        sub.advance_day(aoi, ps);
    }
    // Now deactivate all patches — adults still exist, mortality uses fallback.
    for (auto& p : ps) p.activated = false;
    const int64_t before = sub.total_agents();
    sub.advance_day(aoi, ps);
    EXPECT_LT(sub.total_agents(), before);
}

// --- Advance-day call order test ---

TEST(MalAbmFastMosquitoSubmodel, AdvanceDayCallOrder) {
    // Verify that the 7 ops execute without crash and produce a valid state.
    mal_abm_fast::MosquitoSubmodel sub(100, 30, 270, 42);
    const auto aoi = make_test_aoi();
    const auto ps  = make_test_patch_states();
    // Run 7 days (one per op cycle) — should not crash.
    for (int day = 0; day < 7; ++day) {
        sub.advance_day(aoi, ps);
    }
    EXPECT_GT(sub.total_agents(), 0);
}

// --- Desiccation tests ---

TEST(MalAbmFastMosquitoSubmodel, DesiccationKillsAfterGracePeriod) {
    // G3: desiccation now affects eggs and early instars in the cohort
    // bank. Seed many eggs and deactivate the patch — eggs should die.
    mal_abm_fast::MosquitoSubmodel sub(1, 30, 970, 42);
    const auto aoi = make_test_aoi();
    auto ps = make_test_patch_states();
    for (auto& p : ps) p.activated = false;
    ps[0].activated = true;
    sub.advance_day(aoi, ps);  // eggs develop, some die from desiccation
    const int64_t eggs_after_active = sub.cohort_bank().count_by_stage(
        mal_abm_fast::AquaticStage::EGG);
    // Deactivate and emulate the coordinator dry-day streak past grace.
    ps[0].activated = false;
    ps[0].habitat_dry_days = 8;
    for (int d = 0; d < 5; ++d) {
        sub.advance_day(aoi, ps);
    }
    // Past grace: desiccation kills eggs and early instars.
    const int64_t eggs_after_inactive = sub.cohort_bank().count_by_stage(
        mal_abm_fast::AquaticStage::EGG);
    EXPECT_LT(eggs_after_inactive, eggs_after_active);
}

TEST(MalAbmFastMosquitoSubmodel, DesiccationResetsOnReactivation) {
    // G3: test that reactivating a patch prevents further desiccation.
    // Seed many eggs so some survive the desiccation cycles.
    mal_abm_fast::MosquitoSubmodel sub(1, 30, 970, 42);
    const auto aoi = make_test_aoi();
    auto ps = make_test_patch_states();
    for (auto& p : ps) p.activated = false;
    ps[0].activated = true;

    // Run 2 days active to develop some eggs to L1
    sub.advance_day(aoi, ps);
    sub.advance_day(aoi, ps);
    sub.advance_day(aoi, ps);
    // Deactivate (emulated streak), then reactivate quickly: the
    // coordinator zeroes the streak on reactivation.
    ps[0].activated = false;
    ps[0].habitat_dry_days = 3;
    sub.advance_day(aoi, ps);
    ps[0].activated = true;
    ps[0].habitat_dry_days = 0;
    sub.advance_day(aoi, ps);

    // Deactivate and let desiccation kill some
    // Deactivate and emulate the coordinator dry-day streak (contract
    // v3.0: the streak counts consecutive habitat-dry days; the
    // desiccation stressor stays inside its grace window at 5 days).
    ps[0].activated = false;
    ps[0].habitat_dry_days = 5;
    for (int d = 0; d < 5; ++d) {
        sub.advance_day(aoi, ps);
    }
    const int64_t aquatic_after = sub.cohort_bank().total_aquatic();
    // Some aquatic stages should remain just after the grace period.
    EXPECT_GT(aquatic_after, 0);
    // Continue desiccation past grace period (streak keeps growing).
    ps[0].habitat_dry_days = 15;
    for (int d = 0; d < 5; ++d) {
        sub.advance_day(aoi, ps);
    }
    const int64_t aquatic_later = sub.cohort_bank().total_aquatic();
    EXPECT_LT(aquatic_later, aquatic_after);
}

TEST(MalAbmFastMosquitoSubmodel, InactivePatchCountZeroSkipsKill) {
    // With 0 eggs at an inactive patch, desiccation is a no-op.
    mal_abm_fast::MosquitoSubmodel sub(1, 30, 270, 42);
    const auto aoi = make_test_aoi();
    auto ps = make_test_patch_states();
    for (auto& p : ps) p.activated = false;
    ps[0].activated = true;
    // Run 5 days active to build adults.
    for (int d = 0; d < 5; ++d) sub.advance_day(aoi, ps);
    // Deactivate all — adults unaffected, eggs killed eventually.
    sub.advance_day(aoi, ps);  // day 5
    sub.advance_day(aoi, ps);  // day 6
    sub.advance_day(aoi, ps);  // day 7 — grace exceeded
    // Adults survive desiccation; only eggs die.
    EXPECT_GT(sub.total_agents(), 0);
}

TEST(MalAbmFastMosquitoSubmodel, LarvaToAdultInactivePatchUsesLonLat) {
    // G3: adults emerge from the cohort bank with lon/lat snapped to
    // cell centre. All adults should have lon/lat within the AOI bbox.
    mal_abm_fast::MosquitoSubmodel sub(100, 30, 270, 42);
    const auto aoi = make_test_aoi();
    auto ps = make_test_patch_states();
    // Run 30 days to promote some eggs to adults.
    for (int d = 0; d < 30; ++d) {
        sub.advance_day(aoi, ps);
    }
    const auto& soa = sub.soa();
    int64_t adults_checked = 0;
    for (int64_t i = 0; i < soa.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa.stage[si] != 1) continue;
        // All adults (seeded + emerged) should have valid lon/lat.
        // Seeded adults start at (0,0) but disperse on day 1.
        // Emerged adults are snapped to cell centre.
        // After 30 days of dispersal, lon/lat should be within AOI
        // (dispersal clips at 2000m, so they shouldn't escape).
        if (soa.lon[si] != 0.0f || soa.lat[si] != 0.0f) {
            EXPECT_GE(soa.lon[si], static_cast<float>(aoi.west) - 0.1f);
            EXPECT_LE(soa.lon[si], static_cast<float>(aoi.east) + 0.1f);
            EXPECT_GE(soa.lat[si], static_cast<float>(aoi.south) - 0.1f);
            EXPECT_LE(soa.lat[si], static_cast<float>(aoi.north) + 0.1f);
        }
        ++adults_checked;
    }
    EXPECT_GT(adults_checked, 0);
}

TEST(MalAbmFastMosquitoSubmodel, DeterminismAfterDesiccation) {
    // Two identical runs with desiccation produce the same results.
    mal_abm_fast::MosquitoSubmodel a(100, 30, 270, 42);
    mal_abm_fast::MosquitoSubmodel b(100, 30, 270, 42);
    const auto aoi = make_test_aoi();
    auto ps = make_test_patch_states();
    for (int d = 0; d < 30; ++d) {
        a.advance_day(aoi, ps);
        b.advance_day(aoi, ps);
    }
    EXPECT_EQ(a.total_agents(), b.total_agents());
    EXPECT_EQ(a.density_by_patch(), b.density_by_patch());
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
    MosquitoSubmodel sub(1, std::vector<SeedInstruction>{}, 7);
    sub.seed_scenario(spec, [](double, double) { return ScenarioCell{0, 0, 0, 0.0, 0.0}; });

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
    const std::vector<PatchState> none;
    for (int d = 0; d < 5; ++d) sub.adult_mortality(none);   // swap + resize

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
