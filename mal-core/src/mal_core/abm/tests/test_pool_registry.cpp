// SPDX-License-Identifier: MIT
// test_pool_registry.cpp — package C, W1 (plan charcas-individuales, DIP §7).
// Poisson, Phi / Phi^-1, truncated lognormal, xi (uniform + rank correlation),
// bbox invariance, permanent pools, ids order, from_explicit. Fixed seeds.
#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <numeric>
#include <set>
#include <tuple>
#include <vector>

#include "mal_abm_fast/pool_artifact_reader.hpp"
#include "mal_abm_fast/pool_registry.hpp"
#include "mal_abm_fast/prng.hpp"

using namespace mal_abm_fast;

namespace {

PoolsCfg default_cfg(double rho_c = 0.9) {
    PoolsCfg c;
    c.n0_per_km2 = 800.0;
    c.area_ln_mu = 1.34;
    c.area_ln_sigma = 1.5;
    c.area_min_m2 = 0.02;
    c.area_max_m2 = 100.0;
    c.area_xi_correlation = rho_c;
    c.block_degrees = 0.0009;
    c.water_block_min_fraction = 0.01;
    c.shoreline_width_m = 0.5;
    return c;
}

/// Artefact of nx x ny blocks, every block filled by `fill(bx, by, counts[9])`.
template <class Fill>
PoolArtifact make_artifact(int32_t nx, int32_t ny, int64_t ix0, int64_t iy0, Fill fill) {
    PoolArtifact a;
    a.contract_version = "5.0";
    a.block_degrees = 0.0009;
    a.origin_ix = ix0;
    a.origin_iy = iy0;
    a.block_x = nx;
    a.block_y = ny;
    a.counts.assign(static_cast<size_t>(nx) * static_cast<size_t>(ny) * 9, 0);
    for (int32_t by = 0; by < ny; ++by) {
        for (int32_t bx = 0; bx < nx; ++bx) {
            uint8_t c[9] = {};
            fill(bx, by, c);
            for (int k = 0; k < 9; ++k) {
                a.counts[(static_cast<size_t>(by) * static_cast<size_t>(nx) + static_cast<size_t>(bx)) * 9 +
                         static_cast<size_t>(k)] = c[k];
            }
        }
    }
    return a;
}

PoolArtifact grass_artifact(int32_t nx, int32_t ny) {
    return make_artifact(nx, ny, -223, 6333, [](int32_t, int32_t, uint8_t* c) { c[kDwGrass] = 100; });
}

GridGeometry geometry_for(const PoolArtifact& a) {
    GridGeometry g;
    g.lon0 = static_cast<double>(a.origin_ix) * a.block_degrees;
    g.lat0 = static_cast<double>(a.origin_iy) * a.block_degrees;
    g.width = 64;
    g.height = 64;
    return g;
}

double spearman(const std::vector<double>& a, const std::vector<double>& b) {
    auto ranks = [](const std::vector<double>& v) {
        std::vector<size_t> idx(v.size());
        std::iota(idx.begin(), idx.end(), size_t{0});
        std::sort(idx.begin(), idx.end(), [&](size_t i, size_t j) { return v[i] < v[j]; });
        std::vector<double> r(v.size());
        size_t i = 0;
        while (i < idx.size()) {
            size_t j = i;
            while (j + 1 < idx.size() && v[idx[j + 1]] == v[idx[i]]) ++j;
            const double avg = 0.5 * static_cast<double>(i + j) + 1.0;
            for (size_t k = i; k <= j; ++k) r[idx[k]] = avg;
            i = j + 1;
        }
        return r;
    };
    const std::vector<double> ra = ranks(a), rb = ranks(b);
    const double n = static_cast<double>(a.size());
    const double ma = (n + 1.0) / 2.0;
    double sab = 0, saa = 0, sbb = 0;
    for (size_t i = 0; i < a.size(); ++i) {
        sab += (ra[i] - ma) * (rb[i] - ma);
        saa += (ra[i] - ma) * (ra[i] - ma);
        sbb += (rb[i] - ma) * (rb[i] - ma);
    }
    return sab / std::sqrt(saa * sbb);
}

}  // namespace

// -- Poisson (Knuth) -------------------------------------------------------------

TEST(PoolRegistryPoisson, MeanAndVarianceWithin3SE) {
    for (const double lambda : {1.0, 8.0}) {
        uint64_t st = pool_math::pool_seed(20260101ULL, 0, 0, 0, 0);
        constexpr int kN = 100000;
        double sum = 0, sum2 = 0;
        for (int i = 0; i < kN; ++i) {
            const double k = pool_math::poisson_knuth(lambda, st);
            sum += k;
            sum2 += k * k;
        }
        const double mean = sum / kN;
        const double var = (sum2 - kN * mean * mean) / (kN - 1);
        const double se_mean = std::sqrt(lambda / kN);
        const double se_var = std::sqrt((lambda + 2.0 * lambda * lambda) / kN);
        EXPECT_NEAR(mean, lambda, 3.0 * se_mean) << "lambda=" << lambda;
        EXPECT_NEAR(var, lambda, 3.0 * se_var) << "lambda=" << lambda;
    }
}

TEST(PoolRegistryPoisson, ZeroLambdaIsZero) {
    uint64_t st = 7;
    EXPECT_EQ(pool_math::poisson_knuth(0.0, st), 0U);
}

// -- Phi / Phi^-1 -----------------------------------------------------------------

TEST(PoolRegistryNormal, RoundTrip) {
    using pool_math::normal_cdf;
    using pool_math::normal_quantile;
    std::vector<double> qs;
    for (double e = -12.0; e <= -0.30103; e += 0.05) {
        const double q = std::pow(10.0, e);
        qs.push_back(q);
        qs.push_back(1.0 - q);
    }
    qs.push_back(0.5);
    qs.push_back(1e-12);
    qs.push_back(1.0 - 1e-12);
    for (const double q : qs) {
        EXPECT_LE(std::abs(normal_cdf(normal_quantile(q)) - q), 1e-12) << "q=" << q;
    }
}

TEST(PoolRegistryNormal, KnownValuesAndSymmetry) {
    using pool_math::normal_cdf;
    using pool_math::normal_quantile;
    EXPECT_NEAR(normal_quantile(0.975), 1.959963984540054, 1e-12);
    EXPECT_NEAR(normal_quantile(0.5), 0.0, 1e-15);
    EXPECT_NEAR(normal_quantile(0.8413447460685429), 1.0, 1e-12);
    EXPECT_NEAR(normal_cdf(0.0), 0.5, 1e-16);
    EXPECT_NEAR(normal_quantile(0.3), -normal_quantile(0.7), 1e-12);
}

TEST(PoolRegistryNormal, FiniteForGeneratorUniforms) {
    uint64_t st = pool_math::pool_seed(1, 3, 4, 0, 0);
    for (int i = 0; i < 200000; ++i) {
        EXPECT_TRUE(std::isfinite(pool_math::normal_quantile(open_unit(st))));
    }
    // the extreme uniforms of the generator (open interval, 53 bits)
    EXPECT_TRUE(std::isfinite(pool_math::normal_quantile(0.5 / 9007199254740992.0)));
    EXPECT_TRUE(std::isfinite(pool_math::normal_quantile(std::nextafter(1.0, 0.0))));
}

// -- Stream seeds ---------------------------------------------------------------------

TEST(PoolRegistrySeed, DistinctStatesAndUniformFirstDraws) {
    // The frozen mix64 gives only 256 distinct states for these 80000 keys; pool_seed must give all.
    std::set<uint64_t> states;
    std::vector<double> u;
    for (int ix = 0; ix < 100; ++ix) {
        for (int iy = 0; iy < 100; ++iy) {
            for (uint32_t j = 0; j < 8; ++j) {
                uint64_t st = pool_math::pool_seed(42, ix, iy, 0, j);
                states.insert(st);
                u.push_back(open_unit(st));
            }
        }
    }
    EXPECT_EQ(states.size(), 80000U);
    std::sort(u.begin(), u.end());
    double d = 0.0;
    const double n = static_cast<double>(u.size());
    for (size_t i = 0; i < u.size(); ++i) {
        d = std::max({d, std::abs(static_cast<double>(i + 1) / n - u[i]), std::abs(u[i] - static_cast<double>(i) / n)});
    }
    EXPECT_LT(d, 1.6276 / std::sqrt(n));
    EXPECT_NE(pool_math::pool_seed(1, 0, 0, 0, 0), pool_math::pool_seed(2, 0, 0, 0, 0));
    EXPECT_NE(pool_math::pool_seed(1, 0, 0, 0, 0), pool_math::pool_seed(1, 0, 0, 1, 0));
}

// -- Truncated lognormal ------------------------------------------------------------

TEST(PoolRegistryArea, TruncatedLognormalMedianAndBounds) {
    const PoolsCfg cfg = default_cfg();
    const PoolArtifact art = grass_artifact(120, 120);  // ~1.1e5 pools
    const PoolRegistry reg = PoolRegistry::generate(art, cfg, 42, geometry_for(art));
    ASSERT_GT(reg.size(), 90000U);
    std::vector<double> areas;
    areas.reserve(reg.size());
    for (const Pool& p : reg.pools()) {
        ASSERT_GE(p.area_m2, static_cast<float>(cfg.area_min_m2));
        ASSERT_LE(p.area_m2, static_cast<float>(cfg.area_max_m2));
        areas.push_back(p.area_m2);
    }
    std::sort(areas.begin(), areas.end());
    const double median = areas[areas.size() / 2];
    const double lo = pool_math::normal_cdf((std::log(cfg.area_min_m2) - cfg.area_ln_mu) / cfg.area_ln_sigma);
    const double hi = pool_math::normal_cdf((std::log(cfg.area_max_m2) - cfg.area_ln_mu) / cfg.area_ln_sigma);
    const double expected =
        std::exp(cfg.area_ln_mu + cfg.area_ln_sigma * pool_math::normal_quantile(0.5 * (lo + hi)));
    EXPECT_NEAR(median / expected, 1.0, 0.05);
}

TEST(PoolRegistryArea, CountMatchesPoissonExpectation) {
    const PoolsCfg cfg = default_cfg();
    const PoolArtifact art = grass_artifact(120, 120);
    const PoolRegistry reg = PoolRegistry::generate(art, cfg, 42, geometry_for(art));
    double lambda_sum = 0.0;
    for (int32_t by = 0; by < art.block_y; ++by) {
        lambda_sum += 120.0 * cfg.n0_per_km2 * pool_math::block_area_km2(art.origin_iy + by, cfg.block_degrees);
    }
    EXPECT_NEAR(static_cast<double>(reg.size()), lambda_sum, 3.0 * std::sqrt(lambda_sum));
}

// -- xi: uniform and rank correlation ---------------------------------------------------

TEST(PoolRegistryXi, UniformAndRankCorrelation) {
    const PoolArtifact art = grass_artifact(120, 120);
    for (const double rho : {0.0, 0.9, 1.0}) {
        const PoolRegistry reg = PoolRegistry::generate(art, default_cfg(rho), 4242, geometry_for(art));
        const size_t n = reg.size();
        ASSERT_GT(n, 90000U);
        std::vector<double> xi, area;
        for (const Pool& p : reg.pools()) {
            ASSERT_GE(p.xi, 0.0F);
            ASSERT_LT(p.xi, 1.0F);
            xi.push_back(p.xi);
            area.push_back(p.area_m2);
        }
        // Kolmogorov-Smirnov vs U(0,1): p > 0.01  <=>  D < 1.6276 / sqrt(n).
        std::vector<double> s = xi;
        std::sort(s.begin(), s.end());
        double d = 0.0;
        for (size_t i = 0; i < n; ++i) {
            const double f = static_cast<double>(i + 1) / static_cast<double>(n);
            const double f0 = static_cast<double>(i) / static_cast<double>(n);
            d = std::max({d, std::abs(f - s[i]), std::abs(s[i] - f0)});
        }
        EXPECT_LT(d, 1.6276 / std::sqrt(static_cast<double>(n))) << "rho_c=" << rho;

        const double rs = spearman(area, xi);
        const double expected = -(6.0 / M_PI) * std::asin(rho / 2.0);
        if (rho == 1.0) {
            EXPECT_NEAR(rs, -1.0, 1e-4) << "rho_c = 1: xi = 1 - q, monotone in the area";
        } else {
            EXPECT_NEAR(rs, expected, 0.02) << "rho_c=" << rho;
        }
    }
}

TEST(PoolRegistryXi, RhoOneGivesXiEqualOneMinusQ) {
    // With rho_c = 1 the area is a decreasing function of xi, exactly.
    const PoolArtifact art = grass_artifact(30, 30);
    const PoolRegistry reg = PoolRegistry::generate(art, default_cfg(1.0), 5, geometry_for(art));
    std::vector<std::pair<float, float>> v;  // (xi, area)
    for (const Pool& p : reg.pools()) v.emplace_back(p.xi, p.area_m2);
    std::sort(v.begin(), v.end());
    for (size_t i = 1; i < v.size(); ++i) EXPECT_GE(v[i - 1].second, v[i].second);
}

// -- Determinism and bbox invariance ---------------------------------------------------------

namespace {
using Key = std::tuple<float, float, float, float, int>;
std::set<Key> keys_of(const PoolRegistry& r) {
    std::set<Key> s;
    for (const Pool& p : r.pools()) s.insert({p.x, p.y, p.area_m2, p.xi, static_cast<int>(p.type)});
    return s;
}
void mixed_fill(int64_t ix, int64_t iy, uint8_t* c) {
    // content a function of the GEOGRAPHIC block (so two AOIs agree on the overlap)
    const int64_t h = (ix * 31 + iy * 17) % 5;
    c[kDwGrass] = 40;
    c[kDwCrops] = static_cast<uint8_t>(10 * h);
    c[kDwBuilt] = static_cast<uint8_t>(30 - 5 * h);
    if (h == 0) c[kDwWater] = 20;
    if (h == 1) c[kDwFlooded] = 5;
}
}  // namespace

TEST(PoolRegistryDeterminism, SameSeedSamePoolsDifferentSeedDifferent) {
    const PoolArtifact art = grass_artifact(20, 20);
    const GridGeometry g = geometry_for(art);
    const PoolRegistry a = PoolRegistry::generate(art, default_cfg(), 9, g);
    const PoolRegistry b = PoolRegistry::generate(art, default_cfg(), 9, g);
    const PoolRegistry c = PoolRegistry::generate(art, default_cfg(), 10, g);
    ASSERT_EQ(a.size(), b.size());
    for (size_t i = 0; i < a.size(); ++i) {
        EXPECT_EQ(a[i].x, b[i].x);
        EXPECT_EQ(a[i].xi, b[i].xi);
        EXPECT_EQ(a[i].area_m2, b[i].area_m2);
    }
    EXPECT_NE(keys_of(a), keys_of(c));
}

TEST(PoolRegistryBbox, OverlappingAoisGenerateSamePoolsInOverlap) {
    const int64_t ix0 = -223, iy0 = 6333;
    // AOI A: 30 x 30 blocks; AOI B: 14 x 12 blocks starting at offset (8, 10) inside A.
    const PoolArtifact a = make_artifact(30, 30, ix0, iy0, [&](int32_t bx, int32_t by, uint8_t* c) {
        mixed_fill(ix0 + bx, iy0 + by, c);
    });
    const PoolArtifact b = make_artifact(14, 12, ix0 + 8, iy0 + 10, [&](int32_t bx, int32_t by, uint8_t* c) {
        mixed_fill(ix0 + 8 + bx, iy0 + 10 + by, c);
    });
    GridGeometry g;  // same local frame on both sides: only the bbox differs
    g.lon0 = static_cast<double>(ix0) * 0.0009;
    g.lat0 = static_cast<double>(iy0) * 0.0009;
    g.width = 8;
    g.height = 8;
    const PoolRegistry ra = PoolRegistry::generate(a, default_cfg(), 777, g);
    const PoolRegistry rb = PoolRegistry::generate(b, default_cfg(), 777, g);
    ASSERT_GT(rb.size(), 100U);
    // Restrict A to the pools in the overlap: recover the block from the position.
    const double mx = 111320.0 * std::cos(g.lat0 * M_PI / 180.0);
    const double my = 110574.0;
    std::set<Key> a_overlap;
    for (const Pool& p : ra.pools()) {
        const int64_t bx = static_cast<int64_t>(std::floor((g.lon0 + p.x / mx) / 0.0009)) - ix0;
        const int64_t by = static_cast<int64_t>(std::floor((g.lat0 + p.y / my) / 0.0009)) - iy0;
        if (bx >= 8 && bx < 22 && by >= 10 && by < 22) {
            a_overlap.insert({p.x, p.y, p.area_m2, p.xi, static_cast<int>(p.type)});
        }
    }
    EXPECT_EQ(a_overlap, keys_of(rb));
}

// -- Permanent pools, ids, geometry ------------------------------------------------------------

TEST(PoolRegistryPermanent, WaterAndWetlandBlocks) {
    // Block (0,0) pure water (f0 = 1), (1,0) 1 flooded px (f3 = 0.01) + 50 grass,
    // (2,0) 0 flooded px, (3,0) 1 water px (0.01), (0,1) trees, (1,1) all zero (sea), (2,1) 99 water.
    const PoolArtifact art = make_artifact(4, 2, -223, 6333, [](int32_t bx, int32_t by, uint8_t* c) {
        if (by == 0 && bx == 0) c[kDwWater] = 100;
        if (by == 0 && bx == 1) { c[kDwFlooded] = 1; c[kDwGrass] = 50; }
        if (by == 0 && bx == 2) { c[kDwGrass] = 0; }
        if (by == 0 && bx == 3) c[kDwWater] = 1;
        if (by == 1 && bx == 0) c[1] = 100;  // trees
        if (by == 1 && bx == 2) c[kDwWater] = 99;
    });
    const PoolsCfg cfg = default_cfg();
    const PoolRegistry reg = PoolRegistry::generate(art, cfg, 3, geometry_for(art));
    int surface = 0, wetland = 0;
    std::set<double> perm_areas;
    for (const Pool& p : reg.pools()) {
        if (p.type == PoolType::Surface) {
            ++surface;
            EXPECT_EQ(p.xi, 0.0F);
            perm_areas.insert(p.area_m2);
        }
        if (p.type == PoolType::Wetland) {
            ++wetland;
            EXPECT_EQ(p.xi, 0.0F);
        }
        if (p.type == PoolType::Open || p.type == PoolType::Crop || p.type == PoolType::Urban) {
            EXPECT_GT(p.xi, 0.0F);
        }
    }
    EXPECT_EQ(surface, 3);  // blocks (0,0), (3,0), (2,1) have f0 >= 0.01
    EXPECT_EQ(wetland, 1);
    // Habitat is the shore strip (0.5 m wide), not the water surface.
    const double s0 = std::sqrt(pool_math::block_area_km2(6333, 0.0009) * 1e6);
    const double s1 = std::sqrt(pool_math::block_area_km2(6334, 0.0009) * 1e6);
    // (0,0) full water: its dry-land neighbour is (0,1) trees only; (1,0) holds wetland.
    const double a00 = 1.0 * s0 * 0.5;
    const double a21 = 0.4 * s1 * 0.5;  // 99 px: one dry pixel, perimeter 4 pixel sides
    const double a30 = 0.4 * s0 * 0.5;  // 1 px: perimeter 4 pixel sides
    for (const double want : {a00, a21, a30}) {
        bool found = false;
        for (const double got : perm_areas) found = found || std::abs(got / want - 1.0) < 1e-5;
        EXPECT_TRUE(found) << "permanent area " << want << " m2 not found";
    }
}

TEST(PoolRegistryPermanent, ShorelineEstimate) {
    EXPECT_NEAR(pool_math::shoreline_m(50, 0, 100.0), 100.0, 1e-9);  // half and half: one side
    EXPECT_NEAR(pool_math::shoreline_m(1, 0, 100.0), 40.0, 1e-9);
    EXPECT_NEAR(pool_math::shoreline_m(99, 0, 100.0), 40.0, 1e-9);
    EXPECT_NEAR(pool_math::shoreline_m(100, 0, 100.0), 0.0, 1e-9);   // open water
    EXPECT_NEAR(pool_math::shoreline_m(100, 2, 100.0), 200.0, 1e-9);
    EXPECT_NEAR(pool_math::shoreline_m(0, 4, 100.0), 0.0, 1e-9);
}

TEST(PoolRegistryPermanent, BelowMinimumFractionAndSeaBlocksHaveNoPools) {
    // f0 = 0.005 would need a half pixel; with min fraction 0.02, one pixel (0.01) is below it.
    PoolsCfg cfg = default_cfg();
    cfg.water_block_min_fraction = 0.02;
    const PoolArtifact art = make_artifact(3, 1, -223, 6333, [](int32_t bx, int32_t, uint8_t* c) {
        if (bx == 0) c[kDwWater] = 1;   // below 0.02
        if (bx == 1) c[kDwFlooded] = 1; // below 0.02
        // bx == 2: sea / no data (all zero)
    });
    const PoolRegistry reg = PoolRegistry::generate(art, cfg, 3, geometry_for(art));
    EXPECT_EQ(reg.size(), 0U);
    // trees (class 1) and snow (class 8) never generate pools
    const PoolArtifact art2 = make_artifact(5, 5, -223, 6333, [](int32_t bx, int32_t by, uint8_t* c) {
        if ((bx + by) % 2 == 0) c[1] = 100; else c[8] = 100;
    });
    EXPECT_EQ(PoolRegistry::generate(art2, default_cfg(), 3, geometry_for(art2)).size(), 0U);
}

TEST(PoolRegistryIds, OrderedByRowColumnTypeAndPermanentLast) {
    const int64_t ix0 = -223, iy0 = 6333;
    const PoolArtifact art = make_artifact(12, 10, ix0, iy0, [&](int32_t bx, int32_t by, uint8_t* c) {
        mixed_fill(ix0 + bx, iy0 + by, c);
    });
    const GridGeometry g = geometry_for(art);
    const PoolRegistry reg = PoolRegistry::generate(art, default_cfg(), 11, g);
    const double mx = 111320.0 * std::cos(g.lat0 * M_PI / 180.0);
    const double my = 110574.0;
    std::tuple<int64_t, int64_t, int> prev{-1, -1, -1};
    for (size_t i = 0; i < reg.size(); ++i) {
        const Pool& p = reg[i];
        ASSERT_EQ(p.id, i);
        const int64_t bx = static_cast<int64_t>(std::floor((g.lon0 + p.x / mx) / 0.0009)) - ix0;
        const int64_t by = static_cast<int64_t>(std::floor((g.lat0 + p.y / my) / 0.0009)) - iy0;
        const std::tuple<int64_t, int64_t, int> key{by, bx, static_cast<int>(p.type)};
        if (i > 0) EXPECT_GE(key, prev) << "id " << i;
        prev = key;
    }
}

TEST(PoolRegistryGeometry, CellIndexAndLocalFrame) {
    GridGeometry g;
    g.lon0 = 1.0;
    g.lat0 = 5.0;
    g.cell_size_m = 1000.0;
    g.width = 4;
    g.height = 3;
    double x = 0, y = 0;
    g.to_local(1.0, 5.0, x, y);
    EXPECT_DOUBLE_EQ(x, 0.0);
    EXPECT_DOUBLE_EQ(y, 0.0);
    g.to_local(1.0 + 0.01, 5.0 + 0.01, x, y);
    EXPECT_NEAR(x, 0.01 * 111320.0 * std::cos(5.0 * M_PI / 180.0), 1e-6);
    EXPECT_NEAR(y, 0.01 * 110574.0, 1e-6);
    // row 0 = north: y in the top cell -> row 0
    EXPECT_EQ(g.cell_of(10.0, 2999.0), 0U);                 // row 0, col 0
    EXPECT_EQ(g.cell_of(3500.0, 2999.0), 3U);               // row 0, col 3
    EXPECT_EQ(g.cell_of(10.0, 10.0), 2U * 4U + 0U);         // row 2, col 0 (south-west)
    EXPECT_EQ(g.cell_of(-50.0, -50.0), 2U * 4U + 0U);       // clamped
    EXPECT_EQ(g.cell_of(9999.0, 9999.0), 3U);               // clamped to row 0, col 3
    g.cos_at_point = true;
    g.to_local(1.01, 5.5, x, y);
    EXPECT_NEAR(x, 0.01 * 111320.0 * std::cos(5.5 * M_PI / 180.0), 1e-6);
}

TEST(PoolRegistryGeometry, PoolCellMatchesPosition) {
    const PoolArtifact art = grass_artifact(40, 40);
    GridGeometry g = geometry_for(art);
    g.width = 5;
    g.height = 5;
    const PoolRegistry reg = PoolRegistry::generate(art, default_cfg(), 8, g);
    for (const Pool& p : reg.pools()) {
        EXPECT_EQ(p.cell, g.cell_of(static_cast<double>(p.x), static_cast<double>(p.y)));
        EXPECT_LT(p.cell, 25U);
    }
}

// -- from_explicit ---------------------------------------------------------------------------------

TEST(PoolRegistryExplicit, SortsByIdAndRejectsGaps) {
    Pool a, b, c;
    a.id = 2; a.x = 2.0F;
    b.id = 0; b.x = 0.0F;
    c.id = 1; c.x = 1.0F;
    const PoolRegistry r = PoolRegistry::from_explicit({a, b, c});
    ASSERT_EQ(r.size(), 3U);
    EXPECT_EQ(r[0].x, 0.0F);
    EXPECT_EQ(r[2].x, 2.0F);
    Pool d;
    d.id = 5;
    EXPECT_THROW(PoolRegistry::from_explicit({b, d}), std::invalid_argument);
    EXPECT_EQ(PoolRegistry::from_explicit({}).size(), 0U);
}

TEST(PoolRegistryGenerate, RejectsBlockDegreesMismatch) {
    PoolArtifact art = grass_artifact(2, 2);
    art.block_degrees = 0.001;
    EXPECT_THROW(PoolRegistry::generate(art, default_cfg(), 1, geometry_for(art)), std::runtime_error);
}
