// SPDX-License-Identifier: MIT
// test_pool_world.cpp — package C, W1 (plan charcas-individuales, DIP §7, E22).
// Water state z >= xi, dry streaks, salinity per cell, wet_pools_within order.
#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>
#include <vector>

#include "mal_abm_fast/pool_world.hpp"

using namespace mal_abm_fast;

namespace {

PoolsCfg default_cfg() {
    PoolsCfg c;
    c.n0_per_km2 = 800.0;
    c.area_ln_mu = 1.34;
    c.area_ln_sigma = 1.5;
    c.area_min_m2 = 0.02;
    c.area_max_m2 = 100.0;
    c.area_xi_correlation = 0.9;
    c.block_degrees = 0.0009;
    c.water_block_min_fraction = 0.01;
    c.shoreline_width_m = 0.5;
    return c;
}

Pool make_pool(uint32_t id, float x, float y, float xi, uint32_t cell = 0) {
    Pool p;
    p.id = id;
    p.x = x;
    p.y = y;
    p.xi = xi;
    p.cell = cell;
    p.area_m2 = 1.0F;
    return p;
}

}  // namespace

TEST(PoolWorld, E22FractionWetEqualsZ) {
    // ~10^4 random pools (35 x 36 grass blocks), 4 x 4 cells of 1 km.
    PoolArtifact art;
    art.contract_version = "5.0";
    art.block_degrees = 0.0009;
    art.origin_ix = -223;
    art.origin_iy = 6333;
    art.block_x = 35;
    art.block_y = 36;
    art.counts.assign(static_cast<size_t>(35 * 36 * 9), 0);
    for (size_t b = 0; b < static_cast<size_t>(35 * 36); ++b) art.counts[b * 9 + 2] = 100;
    GridGeometry g;
    g.lon0 = static_cast<double>(art.origin_ix) * art.block_degrees;
    g.lat0 = static_cast<double>(art.origin_iy) * art.block_degrees;
    g.width = 4;
    g.height = 4;
    PoolRegistry reg = PoolRegistry::generate(art, default_cfg(), 99, g);
    const size_t n = reg.size();
    ASSERT_GT(n, 9000U);
    ASSERT_LT(n, 11500U);
    PoolWorld world(std::move(reg), g.n_cells(), 70.0);
    for (const float z : {0.2F, 0.5F, 0.8F}) {
        const std::vector<float> zc(g.n_cells(), z);
        world.begin_day(zc.data());
        size_t wet = 0;
        for (uint32_t i = 0; i < world.size(); ++i) wet += world.is_wet(i) ? 1U : 0U;
        EXPECT_NEAR(static_cast<double>(wet) / static_cast<double>(n), static_cast<double>(z), 0.02)
            << "z=" << z;
    }
}

TEST(PoolWorld, WaterStateUsesCellOfThePoolAndDryStreak) {
    // two cells; pool 0 in cell 0 (xi 0.3), pool 1 in cell 1 (xi 0.3), pool 2 permanent in cell 1
    PoolWorld w(PoolRegistry::from_explicit({make_pool(0, 10, 10, 0.3F, 0), make_pool(1, 20, 20, 0.3F, 1),
                                             make_pool(2, 30, 30, 0.0F, 1)}),
                2, 70.0);
    EXPECT_FALSE(w.is_wet(0));
    EXPECT_EQ(w.dry_streak_days(0), 0);  // before the first begin_day
    float z[2] = {0.5F, 0.1F};
    w.begin_day(z);
    EXPECT_TRUE(w.is_wet(0));
    EXPECT_FALSE(w.is_wet(1));
    EXPECT_TRUE(w.is_wet(2));
    EXPECT_EQ(w.dry_streak_days(0), 0);
    EXPECT_EQ(w.dry_streak_days(1), 1);
    z[0] = 0.0F;
    w.begin_day(z);
    w.begin_day(z);
    EXPECT_FALSE(w.is_wet(0));
    EXPECT_EQ(w.dry_streak_days(0), 2);
    EXPECT_EQ(w.dry_streak_days(1), 3);
    EXPECT_TRUE(w.is_wet(2));  // xi = 0 is wet even with z = 0
    EXPECT_EQ(w.dry_streak_days(2), 0);
    z[1] = 0.3F;  // z == xi counts as wet (z >= xi)
    w.begin_day(z);
    EXPECT_TRUE(w.is_wet(1));
    EXPECT_EQ(w.dry_streak_days(1), 0);
    w.begin_day(z);
    EXPECT_TRUE(w.is_wet(1));
}

TEST(PoolWorld, DryStreakSaturatesAtUint16) {
    PoolWorld w(PoolRegistry::from_explicit({make_pool(0, 0, 0, 0.5F)}), 1, 70.0);
    const float z = 0.0F;
    for (int i = 0; i < 65600; ++i) w.begin_day(&z);
    EXPECT_EQ(w.dry_streak_days(0), 65535);
    const float wet = 1.0F;
    w.begin_day(&wet);
    EXPECT_EQ(w.dry_streak_days(0), 0);
}

TEST(PoolWorld, SalinityIsThatOfThePoolCell) {
    PoolWorld w(PoolRegistry::from_explicit({make_pool(0, 0, 0, 0.5F, 0), make_pool(1, 5, 5, 0.5F, 2)}), 3, 70.0);
    EXPECT_FLOAT_EQ(w.salinity_psu(0), 0.0F);
    const float s[3] = {1.5F, 9.0F, 7.25F};
    w.set_salinity(s);
    EXPECT_FLOAT_EQ(w.salinity_psu(0), 1.5F);
    EXPECT_FLOAT_EQ(w.salinity_psu(1), 7.25F);
}

TEST(PoolWorld, WetPoolsWithinIsAscendingAndWetOnly) {
    // ids 0..5 around (100, 100); xi decides the water state
    std::vector<Pool> v = {make_pool(0, 100, 100, 0.9F), make_pool(1, 110, 100, 0.1F),
                           make_pool(2, 100, 120, 0.1F), make_pool(3, 100, 100, 0.0F),
                           make_pool(4, 300, 300, 0.0F), make_pool(5, 160, 100, 0.2F)};
    PoolWorld w(PoolRegistry::from_explicit(v), 1, 70.0);
    const float z = 0.5F;
    w.begin_day(&z);
    std::vector<uint32_t> out = {42};
    w.wet_pools_within(100, 100, 70.0F, out);
    EXPECT_EQ(out, (std::vector<uint32_t>{1, 2, 3, 5}));  // 0 is dry, 4 is far
    w.wet_pools_within(100, 100, 15.0F, out);
    EXPECT_EQ(out, (std::vector<uint32_t>{1, 3}));
    const float z0 = 0.05F;
    w.begin_day(&z0);
    w.wet_pools_within(100, 100, 70.0F, out);
    EXPECT_EQ(out, (std::vector<uint32_t>{3}));
}

TEST(PoolWorld, RejectsPoolOutsideCellArray) {
    EXPECT_THROW(PoolWorld(PoolRegistry::from_explicit({make_pool(0, 0, 0, 0.5F, 4)}), 4, 70.0),
                 std::invalid_argument);
}
