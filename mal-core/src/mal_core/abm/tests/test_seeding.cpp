// SPDX-License-Identifier: MIT
// test_seeding.cpp — GoogleTest pin for the detection-based initial seeding
// subsystem on the pool route (contract 5.0).
//
// The candidate cells are the cells that hold a breeding pool; the planners
// work on their (lon, lat) and (row, col) arrays and emit no ids.
//
// Properties pinned here:
//
//   1. UNIFORM mode: the planner emits nothing (the engine seeds every
//      candidate cell with the explicit counts).
//   2. RANDOM_VIABLE mode: N distinct candidate cells, deterministic given
//      the seed; counts honoured; lon/lat of the chosen cell.
//   3. EXPLICIT mode: a point within radius snaps to the nearest candidate
//      cell; a point outside the radius is dropped.
//   4. The MosquitoSubmodel seeding constructor places the adults of each
//      instruction at its cell and seeds no immature (the immatures go to
//      the pools of the cell, see the engine).
#include <gtest/gtest.h>

#include <array>
#include <cstdint>
#include <set>
#include <utility>
#include <vector>

#include "aoi.hpp"
#include "mosquito_submodel.hpp"
#include "prng.hpp"
#include "seeding.hpp"
#include "wire.hpp"

namespace {

// 100 candidate cells on a 10x10 grid, each cell 1 deg wide; the (lon, lat)
// of a cell is its centre. Cell i sits at (row i/10, col i%10).
struct FakeCells {
    std::vector<std::array<double, 2>> lonlat;
    std::vector<std::array<int32_t, 2>> rowcol;
};

FakeCells make_fake_cells() {
    FakeCells h;
    h.lonlat.reserve(100);
    h.rowcol.reserve(100);
    for (int32_t i = 0; i < 100; ++i) {
        h.lonlat.push_back({static_cast<double>(i % 10) + 0.5,
                            static_cast<double>(i / 10) + 0.5});
        h.rowcol.push_back({i / 10, i % 10});
    }
    return h;
}

// Index of the cell a planner instruction refers to (row * 10 + col).
int32_t cell_index(const mal_abm_fast::SeedInstruction& inst) {
    return inst.row * 10 + inst.col;
}

}  // namespace

// ---------------------------------------------------------------------------
// build_seed_instructions_for_patches — UNIFORM mode
// ---------------------------------------------------------------------------

TEST(MalAbmFastSeeding, UniformModeReturnsEmptyInstructions) {
    auto h = make_fake_cells();
    mal_abm_fast::SeedingConfig cfg;
    cfg.mode = mal_abm_fast::SeedingMode::UNIFORM;
    mal_abm_fast::Prng rng(42);
    const auto out = mal_abm_fast::build_seed_instructions_for_patches(
        cfg, h.lonlat, h.rowcol, rng);
    EXPECT_TRUE(out.empty());
}

TEST(MalAbmFastSeeding, UniformModeDoesNotConsumeRng) {
    // UNIFORM is a no-op; the Prng state should be unchanged.
    auto h = make_fake_cells();
    mal_abm_fast::SeedingConfig cfg;
    cfg.mode = mal_abm_fast::SeedingMode::UNIFORM;
    mal_abm_fast::Prng rng(42);
    const auto state_before = rng.peek_state();
    const auto out = mal_abm_fast::build_seed_instructions_for_patches(
        cfg, h.lonlat, h.rowcol, rng);
    EXPECT_TRUE(out.empty());
    EXPECT_EQ(rng.peek_state(), state_before);
}

// ---------------------------------------------------------------------------
// build_seed_instructions_for_patches — RANDOM_VIABLE mode
// ---------------------------------------------------------------------------

TEST(MalAbmFastSeeding, RandomViablePicksNCells) {
    auto h = make_fake_cells();
    mal_abm_fast::SeedingConfig cfg;
    cfg.mode = mal_abm_fast::SeedingMode::RANDOM_VIABLE;
    cfg.n_detections = 5;
    cfg.n_adults_per_detection = 20;
    cfg.n_larvae_per_detection = 10;
    mal_abm_fast::Prng rng(42);
    const auto out = mal_abm_fast::build_seed_instructions_for_patches(
        cfg, h.lonlat, h.rowcol, rng);
    ASSERT_EQ(out.size(), 5u);

    // All chosen cells must be distinct and within the candidate set.
    std::set<int32_t> seen;
    for (const auto& inst : out) {
        EXPECT_GE(cell_index(inst), 0);
        EXPECT_LT(cell_index(inst), 100);
        EXPECT_TRUE(seen.insert(cell_index(inst)).second)
            << "duplicate cell " << cell_index(inst);
        EXPECT_EQ(inst.n_adults, 20);
        EXPECT_EQ(inst.n_larvae, 10);
    }
}

TEST(MalAbmFastSeeding, RandomViableClampedToCandidateSetSize) {
    // n_detections > candidate count -> capped at the candidate count.
    auto h = make_fake_cells();
    mal_abm_fast::SeedingConfig cfg;
    cfg.mode = mal_abm_fast::SeedingMode::RANDOM_VIABLE;
    cfg.n_detections = 10000;  // way more than 100 cells
    mal_abm_fast::Prng rng(42);
    const auto out = mal_abm_fast::build_seed_instructions_for_patches(
        cfg, h.lonlat, h.rowcol, rng);
    EXPECT_EQ(out.size(), 100u);
}

TEST(MalAbmFastSeeding, RandomViableIsDeterministic) {
    // Two calls with the same seed produce the same selection.
    auto h = make_fake_cells();
    mal_abm_fast::SeedingConfig cfg;
    cfg.mode = mal_abm_fast::SeedingMode::RANDOM_VIABLE;
    cfg.n_detections = 10;
    mal_abm_fast::Prng rng1(123);
    mal_abm_fast::Prng rng2(123);
    const auto a = mal_abm_fast::build_seed_instructions_for_patches(
        cfg, h.lonlat, h.rowcol, rng1);
    const auto b = mal_abm_fast::build_seed_instructions_for_patches(
        cfg, h.lonlat, h.rowcol, rng2);
    ASSERT_EQ(a.size(), b.size());
    for (size_t i = 0; i < a.size(); ++i) {
        EXPECT_EQ(cell_index(a[i]), cell_index(b[i]));
    }
}

TEST(MalAbmFastSeeding, RandomViableSetsLonLatFromCell) {
    auto h = make_fake_cells();
    mal_abm_fast::SeedingConfig cfg;
    cfg.mode = mal_abm_fast::SeedingMode::RANDOM_VIABLE;
    cfg.n_detections = 1;
    mal_abm_fast::Prng rng(7);
    const auto out = mal_abm_fast::build_seed_instructions_for_patches(
        cfg, h.lonlat, h.rowcol, rng);
    ASSERT_EQ(out.size(), 1u);
    // The instruction's (row, col) and (lon, lat) must match the cell it
    // refers to in the candidate arrays.
    const size_t c = static_cast<size_t>(cell_index(out[0]));
    EXPECT_EQ(out[0].row, h.rowcol[c][0]);
    EXPECT_EQ(out[0].col, h.rowcol[c][1]);
    EXPECT_DOUBLE_EQ(out[0].lon, h.lonlat[c][0]);
    EXPECT_DOUBLE_EQ(out[0].lat, h.lonlat[c][1]);
}

TEST(MalAbmFastSeeding, RandomViableEmptyCandidateListReturnsEmpty) {
    // Edge case: no candidate cells (no pool in the run).
    mal_abm_fast::SeedingConfig cfg;
    cfg.mode = mal_abm_fast::SeedingMode::RANDOM_VIABLE;
    cfg.n_detections = 5;
    mal_abm_fast::Prng rng(1);
    const auto out = mal_abm_fast::build_seed_instructions_for_patches(
        cfg, /*lonlat*/ {}, /*rowcol*/ {}, rng);
    EXPECT_TRUE(out.empty());
}

// ---------------------------------------------------------------------------
// build_seed_instructions_for_patches — EXPLICIT mode
// ---------------------------------------------------------------------------

TEST(MalAbmFastSeeding, ExplicitSinglePointSnapsToNearest) {
    auto h = make_fake_cells();
    mal_abm_fast::SeedingConfig cfg;
    cfg.mode = mal_abm_fast::SeedingMode::EXPLICIT;
    cfg.detection_radius_km = 50.0;  // large radius so the snap always works
    // Point at (1.5, 2.5): the cell centre of row 2, col 1.
    mal_abm_fast::DetectionPoint dp;
    dp.lat = 2.5;
    dp.lon = 1.5;
    dp.n_adults = 7;
    dp.n_larvae = 3;
    cfg.detections.push_back(dp);
    mal_abm_fast::Prng rng(1);
    const auto out = mal_abm_fast::build_seed_instructions_for_patches(
        cfg, h.lonlat, h.rowcol, rng);
    ASSERT_EQ(out.size(), 1u);
    EXPECT_EQ(out[0].row, 2);
    EXPECT_EQ(out[0].col, 1);
    EXPECT_DOUBLE_EQ(out[0].lon, 1.5);
    EXPECT_DOUBLE_EQ(out[0].lat, 2.5);
    EXPECT_EQ(out[0].n_adults, 7);
    EXPECT_EQ(out[0].n_larvae, 3);
}

TEST(MalAbmFastSeeding, ExplicitPointOutsideRadiusDropsSilently) {
    auto h = make_fake_cells();
    mal_abm_fast::SeedingConfig cfg;
    cfg.mode = mal_abm_fast::SeedingMode::EXPLICIT;
    cfg.detection_radius_km = 0.001;  // ~1 m — no cell close enough
    // Mid-cell (0.55, 0.55): the nearest centre (0.5, 0.5) is ~7.87 km away.
    mal_abm_fast::DetectionPoint dp;
    dp.lat = 0.55;
    dp.lon = 0.55;
    cfg.detections.push_back(dp);
    mal_abm_fast::Prng rng(1);
    const auto out = mal_abm_fast::build_seed_instructions_for_patches(
        cfg, h.lonlat, h.rowcol, rng);
    EXPECT_TRUE(out.empty());
}

TEST(MalAbmFastSeeding, ExplicitMultiplePointsSomeDropped) {
    auto h = make_fake_cells();
    mal_abm_fast::SeedingConfig cfg;
    cfg.mode = mal_abm_fast::SeedingMode::EXPLICIT;
    cfg.detection_radius_km = 1.0;  // ~0.009 deg
    // In-grid points (snap to the nearest cell).
    mal_abm_fast::DetectionPoint p1; p1.lat = 0.5; p1.lon = 0.5;
    mal_abm_fast::DetectionPoint p2; p2.lat = 9.5; p2.lon = 9.5;
    // Out-of-grid point with 1.0 km radius: ~55 km from any cell centre.
    mal_abm_fast::DetectionPoint p3; p3.lat = 50.0; p3.lon = 50.0;
    cfg.detections.push_back(p1);
    cfg.detections.push_back(p2);
    cfg.detections.push_back(p3);
    mal_abm_fast::Prng rng(1);
    const auto out = mal_abm_fast::build_seed_instructions_for_patches(
        cfg, h.lonlat, h.rowcol, rng);
    // p1 snaps to (0,0); p2 snaps to (9,9); p3 dropped.
    ASSERT_EQ(out.size(), 2u);
    EXPECT_EQ(cell_index(out[0]), 0);
    EXPECT_EQ(cell_index(out[1]), 99);
}

TEST(MalAbmFastSeeding, ExplicitNoDetectionPointsReturnsEmpty) {
    auto h = make_fake_cells();
    mal_abm_fast::SeedingConfig cfg;
    cfg.mode = mal_abm_fast::SeedingMode::EXPLICIT;
    cfg.detections.clear();
    mal_abm_fast::Prng rng(1);
    const auto out = mal_abm_fast::build_seed_instructions_for_patches(
        cfg, h.lonlat, h.rowcol, rng);
    EXPECT_TRUE(out.empty());
}

TEST(MalAbmFastSeeding, ExplicitFallsBackToConfigCounts) {
    // Per-point n_adults/n_larvae = 0 -> use config defaults.
    auto h = make_fake_cells();
    mal_abm_fast::SeedingConfig cfg;
    cfg.mode = mal_abm_fast::SeedingMode::EXPLICIT;
    cfg.detection_radius_km = 50.0;
    cfg.n_adults_per_detection = 11;
    cfg.n_larvae_per_detection = 13;
    mal_abm_fast::DetectionPoint dp;
    dp.lat = 2.5;
    dp.lon = 1.5;
    dp.n_adults = 0;  // sentinel for "use config default"
    dp.n_larvae = 0;
    cfg.detections.push_back(dp);
    mal_abm_fast::Prng rng(1);
    const auto out = mal_abm_fast::build_seed_instructions_for_patches(
        cfg, h.lonlat, h.rowcol, rng);
    ASSERT_EQ(out.size(), 1u);
    EXPECT_EQ(out[0].n_adults, 11);
    EXPECT_EQ(out[0].n_larvae, 13);
}

// ---------------------------------------------------------------------------
// MosquitoSubmodel seeding constructor (adults only)
// ---------------------------------------------------------------------------

TEST(MalAbmFastSeeding, SubmodelSeedingConstructorPlacesAdultsAtTheCell) {
    std::vector<mal_abm_fast::SeedInstruction> instructions;
    mal_abm_fast::SeedInstruction inst;
    inst.row = 1;
    inst.col = 2;
    inst.lon = 2.5;
    inst.lat = 1.5;
    inst.n_adults = 10;
    inst.n_larvae = 5;  // the immatures go to the pools: not in the submodel
    instructions.push_back(inst);

    mal_abm_fast::MosquitoSubmodel sub(instructions, /*seed*/ 42);
    EXPECT_EQ(sub.total_agents(), 10);
    int32_t n_adults = 0;
    int32_t n_immatures = 0;
    for (int64_t i = 0; i < sub.soa().n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (sub.soa().stage[si] == 1) ++n_adults;
        else ++n_immatures;
        EXPECT_EQ(sub.soa().row[si], 1);
        EXPECT_EQ(sub.soa().col[si], 2);
        EXPECT_FLOAT_EQ(sub.soa().lon[si], 2.5f);
        EXPECT_FLOAT_EQ(sub.soa().lat[si], 1.5f);
    }
    EXPECT_EQ(n_adults, 10);
    EXPECT_EQ(n_immatures, 0);
}

TEST(MalAbmFastSeeding, SubmodelSeedingConstructorMultipleCells) {
    // 3 cells, each with 4 adults: 12 adults in total.
    std::vector<mal_abm_fast::SeedInstruction> instructions;
    for (int32_t i = 0; i < 3; ++i) {
        mal_abm_fast::SeedInstruction inst;
        inst.row = i;
        inst.col = 0;
        inst.lon = 0.5;
        inst.lat = static_cast<double>(i) + 0.5;
        inst.n_adults = 4;
        inst.n_larvae = 2;
        instructions.push_back(inst);
    }
    mal_abm_fast::MosquitoSubmodel sub(instructions, 42);
    EXPECT_EQ(sub.total_agents(), 12);
}

TEST(MalAbmFastSeeding, SubmodelSeedingConstructorEmptyIsEmpty) {
    // Empty instructions -> zero agents.
    mal_abm_fast::MosquitoSubmodel sub(/*instructions*/ {}, /*seed*/ 42);
    EXPECT_EQ(sub.total_agents(), 0);
}

// ---------------------------------------------------------------------------
// End-to-end: build instructions + construct submodel
// ---------------------------------------------------------------------------

TEST(MalAbmFastSeeding, EndToEndRandomViableBuildsSeededSubmodel) {
    auto h = make_fake_cells();
    mal_abm_fast::SeedingConfig cfg;
    cfg.mode = mal_abm_fast::SeedingMode::RANDOM_VIABLE;
    cfg.n_detections = 4;
    cfg.n_adults_per_detection = 25;
    cfg.n_larvae_per_detection = 15;
    mal_abm_fast::Prng rng(99);
    const auto instructions = mal_abm_fast::build_seed_instructions_for_patches(
        cfg, h.lonlat, h.rowcol, rng);
    ASSERT_EQ(instructions.size(), 4u);

    mal_abm_fast::MosquitoSubmodel sub(instructions, 7);
    // 4 * 25 = 100 adults in SoA.
    EXPECT_EQ(sub.total_agents(), 100);
    // Exactly 4 distinct cells hold adults.
    std::set<std::pair<int32_t, int32_t>> cells;
    for (int64_t i = 0; i < sub.soa().n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        cells.insert({sub.soa().row[si], sub.soa().col[si]});
    }
    EXPECT_EQ(cells.size(), 4u);
}
