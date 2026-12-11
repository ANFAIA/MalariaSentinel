// SPDX-License-Identifier: MIT
// pool_registry.cpp — see pool_registry.hpp (plan charcas-individuales, DIP §2).
#include "mal_abm_fast/pool_registry.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <string>

#include "mal_abm_fast/prng.hpp"

namespace mal_abm_fast {

namespace {

constexpr double kPi = 3.14159265358979323846;
constexpr double kDegToRad = kPi / 180.0;
// Frozen geometry conventions of DIP §2 (block area, in km per degree).
constexpr double kKmPerDegLonEq = 111.32;
constexpr double kKmPerDegLat = 110.574;
/// Reserved j of the Poisson count of a (block, type) (DIP §2).
constexpr uint32_t kCountIndex = 0xFFFFFFFFU;

/// Largest float strictly below 1 (xi lives in [0, 1)).
const float kXiMax = std::nextafter(1.0F, 0.0F);

/// Random pool types and the Dynamic World classes that feed them.
struct RandomType {
    PoolType type;
    int classes[3];
    int n_classes;
};
constexpr RandomType kRandomTypes[3] = {
    {PoolType::Open, {kDwGrass, kDwShrub, kDwBare}, 3},
    {PoolType::Crop, {kDwCrops, 0, 0}, 1},
    {PoolType::Urban, {kDwBuilt, 0, 0}, 1},
};

}  // namespace

// -- GridGeometry ---------------------------------------------------------------

void GridGeometry::to_local(double lon, double lat, double& x, double& y) const {
    const double c = std::cos((cos_at_point ? lat : lat0) * kDegToRad);
    x = (lon - lon0) * m_per_deg_lon_eq * c;
    y = (lat - lat0) * m_per_deg_lat;
}

uint32_t GridGeometry::cell_of(double x, double y) const {
    if (width <= 0 || height <= 0) return 0;
    // Same definition as xy_to_cell (aoi.hpp): west border in, east out; north border in, south out.
    int64_t col = static_cast<int64_t>(std::floor(x / cell_size_m));
    int64_t row = static_cast<int64_t>(height) - 1 - (static_cast<int64_t>(std::ceil(y / cell_size_m)) - 1);
    col = std::clamp<int64_t>(col, 0, width - 1);
    row = std::clamp<int64_t>(row, 0, height - 1);
    return static_cast<uint32_t>(row * width + col);
}

// -- pool_math ------------------------------------------------------------------

namespace pool_math {

double normal_cdf(double x) { return 0.5 * std::erfc(-x / std::sqrt(2.0)); }

double normal_quantile(double p) {
    // Acklam's rational approximation (relative error ~1.15e-9) ...
    static const double a[] = {-3.969683028665376e+01, 2.209460984245205e+02,
                               -2.759285104469687e+02, 1.383577518672690e+02,
                               -3.066479806614716e+01, 2.506628277459239e+00};
    static const double b[] = {-5.447609879822406e+01, 1.615858368580409e+02,
                               -1.556989798598866e+02, 6.680131188771972e+01,
                               -1.328068155288572e+01};
    static const double c[] = {-7.784894002430293e-03, -3.223964580411365e-01,
                               -2.400758277161838e+00, -2.549732539343734e+00,
                               4.374664141464968e+00, 2.938163982698783e+00};
    static const double d[] = {7.784695709041462e-03, 3.224671290700398e-01,
                               2.445134137142996e+00, 3.754408661907416e+00};
    constexpr double p_low = 0.02425;

    if (!(p > 0.0 && p < 1.0)) {
        if (p == 0.0) return -std::numeric_limits<double>::infinity();
        if (p == 1.0) return std::numeric_limits<double>::infinity();
        return std::numeric_limits<double>::quiet_NaN();
    }
    // Work in the lower half: Phi is relatively accurate there (erfc), and the
    // Halley step is well conditioned. Phi^-1(p) = -Phi^-1(1 - p).
    if (p > 0.5) return -normal_quantile(1.0 - p);

    double x;
    if (p < p_low) {
        const double q = std::sqrt(-2.0 * std::log(p));
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) /
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0);
    } else {
        const double q = p - 0.5;
        const double r = q * q;
        x = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q /
            (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0);
    }
    // ... plus one Halley refinement step (absolute error <= 1e-12).
    const double e = normal_cdf(x) - p;
    const double u = e * std::sqrt(2.0 * kPi) * std::exp(x * x / 2.0);
    return x - u / (1.0 + x * u / 2.0);
}

uint32_t poisson_knuth(double lambda, uint64_t& state) {
    if (!(lambda > 0.0)) return 0;
    const double limit = std::exp(-lambda);
    uint32_t k = 0;
    double prod = 1.0;
    do {
        ++k;
        prod *= open_unit(state);
    } while (prod > limit);
    return k - 1;
}

uint64_t pool_seed(uint64_t seed, int32_t ix, int32_t iy, uint32_t type, uint32_t j) {
    return mix64(seed, ix, iy, type, j);
}

double shoreline_m(int n_wet, int dry_neighbours, double side_m) {
    if (n_wet <= 0) return 0.0;
    if (n_wet >= 100) return side_m * static_cast<double>(dry_neighbours);
    // Perimeter of a compact patch of n pixels (side side_m / 10), of water in
    // land or of land in water, capped at one straight shore across the block.
    const int n = std::min(n_wet, 100 - n_wet);
    return std::min(side_m, 4.0 * (side_m / 10.0) * std::sqrt(static_cast<double>(n)));
}

double block_area_km2(int64_t iy, double block_degrees) {
    const double lat_c = (static_cast<double>(iy) + 0.5) * block_degrees;
    return (block_degrees * kKmPerDegLonEq * std::cos(lat_c * kDegToRad)) *
           (block_degrees * kKmPerDegLat);
}

}  // namespace pool_math

// -- PoolRegistry ---------------------------------------------------------------

PoolRegistry PoolRegistry::generate(const PoolArtifact& art, const PoolsCfg& cfg, uint64_t seed,
                                    const GridGeometry& geo) {
    std::vector<PoolKey> keys;
    return generate(art, cfg, seed, geo, keys);
}

PoolRegistry PoolRegistry::generate(const PoolArtifact& art, const PoolsCfg& cfg, uint64_t seed,
                                    const GridGeometry& geo, std::vector<PoolKey>& keys) {
    keys.clear();
    if (std::abs(art.block_degrees - cfg.block_degrees) > 1e-12) {
        throw std::runtime_error("PoolRegistry::generate: artefact block_degrees " +
                                 std::to_string(art.block_degrees) + " != pools.block_degrees " +
                                 std::to_string(cfg.block_degrees));
    }
    const double bd = cfg.block_degrees;
    const double mu = cfg.area_ln_mu;
    const double sigma = cfg.area_ln_sigma;
    const double rho = cfg.area_xi_correlation;
    const double resid = std::sqrt(std::max(0.0, 1.0 - rho * rho));
    const double phi_lo = pool_math::normal_cdf((std::log(cfg.area_min_m2) - mu) / sigma);
    const double phi_hi = pool_math::normal_cdf((std::log(cfg.area_max_m2) - mu) / sigma);

    PoolRegistry reg;
    auto& out = reg.pools_;

    auto place = [&](Pool& p, int64_t ix, int64_t iy, double u1, double u2) {
        const double lon = (static_cast<double>(ix) + u1) * bd;
        const double lat = (static_cast<double>(iy) + u2) * bd;
        double x = 0.0;
        double y = 0.0;
        geo.to_local(lon, lat, x, y);
        p.x = static_cast<float>(x);
        p.y = static_cast<float>(y);
        p.cell = geo.cell_of(x, y);
    };

    // A neighbour is a shore only if it is land with no water: all-zero blocks
    // (sea, no data) and blocks outside the artefact do not count.
    auto is_dry_land = [&](int32_t by, int32_t bx) {
        if (by < 0 || bx < 0 || by >= art.block_y || bx >= art.block_x) return false;
        int total = 0;
        for (int k = 0; k < 9; ++k) total += art.count(by, bx, k);
        return total > 0 && art.count(by, bx, kDwWater) + art.count(by, bx, kDwFlooded) == 0;
    };

    for (int32_t by = 0; by < art.block_y; ++by) {
        const int64_t iy = art.origin_iy + by;
        const double a_b = pool_math::block_area_km2(iy, bd);
        for (int32_t bx = 0; bx < art.block_x; ++bx) {
            const int64_t ix = art.origin_ix + bx;
            const int32_t ix32 = static_cast<int32_t>(ix);
            const int32_t iy32 = static_cast<int32_t>(iy);

            // Random pools: Open, Crop, Urban (type order = id order).
            for (const RandomType& rt : kRandomTypes) {
                int n_px = 0;
                for (int k = 0; k < rt.n_classes; ++k) n_px += art.count(by, bx, rt.classes[k]);
                if (n_px == 0) continue;
                const double f = static_cast<double>(n_px) / 100.0;
                const double lambda = cfg.n0_per_km2 * a_b * f;
                const uint32_t tcode = static_cast<uint32_t>(rt.type);
                uint64_t st_n = pool_math::pool_seed(seed, ix32, iy32, tcode, kCountIndex);
                const uint32_t n = pool_math::poisson_knuth(lambda, st_n);
                for (uint32_t j = 0; j < n; ++j) {
                    uint64_t st = pool_math::pool_seed(seed, ix32, iy32, tcode, j);
                    const double u1 = open_unit(st);
                    const double u2 = open_unit(st);
                    const double q = open_unit(st);
                    const double u4 = open_unit(st);
                    const double eps = pool_math::normal_quantile(u4);
                    const double z_a = pool_math::normal_quantile(q);

                    double area = std::exp(
                        mu + sigma * pool_math::normal_quantile(phi_lo + q * (phi_hi - phi_lo)));
                    area = std::clamp(area, cfg.area_min_m2, cfg.area_max_m2);
                    const double y_lat = rho * z_a + resid * eps;

                    Pool p;
                    p.id = static_cast<uint32_t>(out.size());
                    p.type = rt.type;
                    p.area_m2 = static_cast<float>(area);
                    // xi = 1 - Phi(Y) = Phi(-Y): same value, no cancellation near 1.
                    p.xi = std::min(static_cast<float>(pool_math::normal_cdf(-y_lat)), kXiMax);
                    place(p, ix, iy, u1, u2);
                    out.push_back(p);
                    keys.push_back(PoolKey{ix32, iy32, tcode, j});
                }
            }

            // Permanent pools: Surface (water) then Wetland (flooded vegetation).
            // Breeding habitat is the shore strip, not the whole water surface; the
            // shore of the block is shared between the two classes by pixel count.
            const int n_wet = art.count(by, bx, kDwWater) + art.count(by, bx, kDwFlooded);
            const int dry = static_cast<int>(is_dry_land(by - 1, bx)) +
                            static_cast<int>(is_dry_land(by + 1, bx)) +
                            static_cast<int>(is_dry_land(by, bx - 1)) +
                            static_cast<int>(is_dry_land(by, bx + 1));
            const double strip_m2 =
                pool_math::shoreline_m(n_wet, dry, std::sqrt(a_b * 1.0e6)) * cfg.shoreline_width_m;
            const struct {
                PoolType type;
                int cls;
            } perm[2] = {{PoolType::Surface, kDwWater}, {PoolType::Wetland, kDwFlooded}};
            for (const auto& pm : perm) {
                const double f = static_cast<double>(art.count(by, bx, pm.cls)) / 100.0;
                if (f <= 0.0 || f + 1e-12 < cfg.water_block_min_fraction) continue;
                if (strip_m2 <= 0.0) continue;  // open water: no shore in this block
                uint64_t st = pool_math::pool_seed(seed, ix32, iy32, static_cast<uint32_t>(pm.type), 0U);
                const double u1 = open_unit(st);
                const double u2 = open_unit(st);
                Pool p;
                p.id = static_cast<uint32_t>(out.size());
                p.type = pm.type;
                p.area_m2 = static_cast<float>(strip_m2 * f * 100.0 / n_wet);
                p.xi = 0.0F;
                place(p, ix, iy, u1, u2);
                out.push_back(p);
                keys.push_back(PoolKey{ix32, iy32, static_cast<uint32_t>(pm.type), 0U});
            }
        }
    }
    return reg;
}

PoolRegistry PoolRegistry::from_explicit(std::vector<Pool> pools) {
    std::sort(pools.begin(), pools.end(),
              [](const Pool& a, const Pool& b) { return a.id < b.id; });
    for (size_t i = 0; i < pools.size(); ++i) {
        if (pools[i].id != static_cast<uint32_t>(i)) {
            throw std::invalid_argument("PoolRegistry::from_explicit: pool ids must be 0..n-1 "
                                        "without gaps or repeats (found id " +
                                        std::to_string(pools[i].id) + " at position " +
                                        std::to_string(i) + ")");
        }
    }
    PoolRegistry reg;
    reg.pools_ = std::move(pools);
    return reg;
}

}  // namespace mal_abm_fast
