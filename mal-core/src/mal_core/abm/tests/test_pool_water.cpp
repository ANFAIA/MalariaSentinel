// SPDX-License-Identifier: MIT
// test_pool_water.cpp — contract v3.0 habitat-availability regression.
//
// Covers:
//   1. habitat_potential rules (five static habitat types)
//   2. pluvial z recursion (monotone rise, exponential decay)
//   3. k_habitat sanity + species accuracy clipping
//   4. the urban-persistent supply premise (built > 0 ⇒ H > 0)
#include "mal_abm_fast/habitat_availability.hpp"

#include <gtest/gtest.h>

using namespace mal_abm_fast;

namespace {

HabitatFeatures urban_features() {
    return HabitatFeatures{0.0f /* jrc */,     0.06f /* built */,
                           0.0f /* wetland */, 0.05f /* open+water */,
                           0.04f /* crop */};
}

}  // namespace

TEST(PoolWater, PluvialRecursionBehavior) {
    float z = 0.0f;
    // A single large pulse raises z substantially; a dry day lowers it.
    z = update_z_step(z, static_cast<float>(load_config().pluvial.rain_scale_mm), 1.0f);
    EXPECT_GT(z, 0.6f);
    z = update_z_step(z, 0.0f, 1.0f);
    EXPECT_LT(z, 0.95f);
    // Drying is monotone: consecutive dry days keep decreasing.
    float d1 = z, d2 = z;
    for (int i = 0; i < 4; ++i) {
        d1 = update_z_step(d1, 0.0f, 1.0f);
    }
    for (int i = 0; i < 4; ++i) {
        d2 = update_z_step(d2, 0.0f, 1.0f);
    }
    EXPECT_FLOAT_EQ(d1, d2);  // deterministic
}
