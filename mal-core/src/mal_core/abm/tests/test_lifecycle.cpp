// SPDX-License-Identifier: MIT
// test_lifecycle.cpp — GoogleTest tests for the G3 complete lifecycle
// (Egg → Larva L1-L4 → Pupa → Adult) via AquaticCohortBank.
//
// Tests cover:
//   1. Egg→Larva promotion at correct temperature
//   2. Instar progression (L1→L2→L3→L4→Pupa)
//   3. Pupa→Adult emergence
//   4. Density-dependent larva mortality (Beverton-Holt)
//   5. Stage-specific mortality (egg, pupa)
//   6. Desiccation at inactive patches
//   7. Thermal response curves (below threshold → no development)
//   8. Integration with MosquitoSubmodel (advance_day + cohort bank)
#include <gtest/gtest.h>

#include <cmath>
#include <cstdint>
#include <vector>

#include "aoi.hpp"
#include "people_fixture.hpp"
#include "wire.hpp"
#include "thermal_responses.hpp"
#include "mosquito_submodel.hpp"

namespace {

// Helper: create a 10x10 AOI at the equator.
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

}  // namespace

// ---------------------------------------------------------------------------
// Thermal response curve tests
// ---------------------------------------------------------------------------

TEST(ThermalResponses, EggDevelopmentRateAt25C) {
    const float rate = mal_abm_fast::egg_development_rate(25.0f);
    EXPECT_GT(rate, 0.8f);
    EXPECT_LT(rate, 1.1f);
}

TEST(ThermalResponses, EggDevelopmentRateBelowThreshold) {
    EXPECT_EQ(mal_abm_fast::egg_development_rate(5.0f), 0.0f);
    EXPECT_EQ(mal_abm_fast::egg_development_rate(10.0f), 0.0f);
}

TEST(ThermalResponses, EggDevelopmentRateAboveThreshold) {
    EXPECT_EQ(mal_abm_fast::egg_development_rate(40.0f), 0.0f);
    EXPECT_EQ(mal_abm_fast::egg_development_rate(45.0f), 0.0f);
}

TEST(ThermalResponses, LarvaDevelopmentRateAt25C) {
    const float rate = mal_abm_fast::larva_development_rate(25.0f);
    // Recalibrated LARVA_A = 0.001 (was 0.00052).
    // At 25°C: rate = 0.001 × 15 × 15 = 0.225
    // Total 4 instars: 4 / 0.225 ≈ 17.8 days (matches Bayoh & Lindsay 2003: 13–20 d)
    EXPECT_GT(rate, 0.20f);
    EXPECT_LT(rate, 0.25f);
}

TEST(ThermalResponses, LarvaDevelopmentRateBelowThreshold) {
    EXPECT_EQ(mal_abm_fast::larva_development_rate(5.0f), 0.0f);
}

TEST(ThermalResponses, PupaDevelopmentRateAt25C) {
    const float rate = mal_abm_fast::pupa_development_rate(25.0f);
    EXPECT_GT(rate, 0.5f);
    EXPECT_LT(rate, 1.2f);
}

TEST(ThermalResponses, PupaDevelopmentRateBelowThreshold) {
    EXPECT_EQ(mal_abm_fast::pupa_development_rate(8.0f), 0.0f);
}

// ---------------------------------------------------------------------------
// AquaticCohortBank lifecycle tests
// ---------------------------------------------------------------------------
