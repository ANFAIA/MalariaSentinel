// SPDX-License-Identifier: MIT
// pool_registry.hpp — registry of individual breeding pools
// (plan charcas-individuales, TP §3, DIP §2/§4 package C).
//
// The registry is generated ONCE at start-up from the 100 m class-count
// artefact (pool_artifact_reader.hpp) and a run seed. Generation unit: the
// geographic 100 m block (ix, iy) = (floor(lon / 0.0009), floor(lat / 0.0009)),
// independent of the AOI bbox, so two AOIs that overlap generate identical
// pools in the overlap. Per block and random type g in {Open, Crop, Urban}:
//   n ~ Poisson(N0 * a_b * f_g)   (Knuth; seed mix64(seed, ix, iy, g, 0xFFFFFFFF))
//   pool j = 0..n-1 (seed mix64(seed, ix, iy, g, j)): u1..u4 = open_unit stream
//     lon = (ix + u1)*bd, lat = (iy + u2)*bd, q = u3, eps = PhiInv(u4)
//     A  = exp(mu + sigma * PhiInv(Phi_lo + q (Phi_hi - Phi_lo)))   (truncated lognormal)
//     Y  = rho_c * PhiInv(q) + sqrt(1 - rho_c^2) * eps ;  xi = 1 - Phi(Y)
// plus one permanent pool (xi = 0, area f*a_b, j = 0, u1,u2 = position) of
// type Surface (class 0) / Wetland (class 3) when f >= water_block_min_fraction.
// Ids are assigned by (iy, ix, type, j) ascending.
//
// ---------------------------------------------------------------------------
// GridGeometry — convention for the integrator (W2)
// ---------------------------------------------------------------------------
// Pool (x, y) are LOCAL METRES of the engine frame: metres from the SOUTH-WEST
// corner (lon0, lat0) of the AOI, x east, y north (the frame of aoi.hpp).
// DIP §2 freezes the projection used by the registry and by the Python mirror
// (mal_core/habitat/pools.py):
//     x = (lon - lon0) * 111320 * cos(lat0)     [m]
//     y = (lat - lat0) * 110574                 [m]
// `GridGeometry` defaults to exactly that. NOTE for the integrator: the engine's
// own lonlat_to_xy() (aoi.hpp) uses geodesy.metres_per_deg_lat (111195.08 m/deg)
// and cos(lat) of the point; these differ by ~0.1 % (60 m over 60 km). To make
// pool coordinates and female positions agree EXACTLY, set
//     g.m_per_deg_lat = kMetresPerDegLat();  g.m_per_deg_lon_eq = kMetresPerDegLat();
//     g.cos_at_point  = true;
// (then x = (lon-lon0)*mpd*cos(lat), the aoi.hpp formula); the parity gate with
// Python uses the DIP defaults. Keep the same geometry on both sides.
// The 1 km cell of a pool (`Pool::cell`) is the engine's flat index
// row * width + col with col = floor(x / cell_size_m) and
// row = height - ceil(y / cell_size_m) (row 0 = northernmost, as aoi.hpp
// xy_to_cell), clamped into the grid.
#pragma once

#include <cstddef>
#include <cstdint>
#include <tuple>
#include <vector>

#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/pool_artifact_reader.hpp"
#include "mal_abm_fast/pool_interfaces.hpp"

namespace mal_abm_fast {

/// Engine local-metre frame and 1 km cell grid (see the header comment).
struct GridGeometry {
    double lon0 = 0.0;  ///< west edge of the AOI (deg)
    double lat0 = 0.0;  ///< south edge of the AOI (deg)
    double m_per_deg_lat = 110574.0;     ///< DIP §2
    double m_per_deg_lon_eq = 111320.0;  ///< metres per degree of longitude at the equator, DIP §2
    bool cos_at_point = false;           ///< false: cos(lat0) (DIP); true: cos(lat of the point) (aoi.hpp)
    double cell_size_m = 1000.0;         ///< side of the env cell (m)
    int32_t width = 0;                   ///< cells east-west
    int32_t height = 0;                  ///< cells north-south

    /// (lon, lat) in degrees -> local metres.
    void to_local(double lon, double lat, double& x, double& y) const;
    /// Flat index (row * width + col) of the cell holding (x, y), clamped into the grid.
    /// Returns 0 when the grid is empty (width or height 0).
    uint32_t cell_of(double x, double y) const;
    size_t n_cells() const { return static_cast<size_t>(width) * static_cast<size_t>(height); }
};

/// Numerical building blocks (exposed for the tests and the Python mirror).
namespace pool_math {
/// Standard normal CDF, 0.5 * erfc(-x / sqrt(2)).
double normal_cdf(double x);
/// Inverse standard normal CDF: Acklam rational approximation plus one Halley
/// step (absolute error <= 1e-12 on [1e-12, 1 - 1e-12]). Requires 0 < p < 1.
double normal_quantile(double p);
/// Poisson draw by Knuth's multiplicative method (L = e^-lambda; successive
/// open uniforms from `state` until the product drops below L).
uint32_t poisson_knuth(double lambda, uint64_t& state);
/// Stream state of one (block, type, j): alias of `mix64` (prng.hpp), whose chain feeds the MIXED
/// output of splitmix64 back as the state (the first W0 text discarded it: 256 distinct states
/// out of 80000 keys, found by package C).
uint64_t pool_seed(uint64_t seed, int32_t ix, int32_t iy, uint32_t type, uint32_t j);
/// Estimated shore length (m) inside a block of side `side_m` from its count of
/// wet 10 m pixels (0-100). Mixed block: compact patch, capped at one side.
/// Full block: one side per dry-land 4-neighbour. Not validated against 10 m data.
double shoreline_m(int n_wet, int dry_neighbours, double side_m);

/// Area of a 100 m block in km2: (bd*111.32*cos(lat_c)) * (bd*110.574), lat_c = centre latitude.
double block_area_km2(int64_t iy, double block_degrees);
}  // namespace pool_math

/// Identity of a generated pool: its block (ix, iy), its type and its index j within (block, type). The seed of
/// (block, type, j) does not depend on the constants of the generation, so the key of a pool survives a change of
/// n0, of the area law or of xi (the re-derivation at the day boundary matches the pools by key).
struct PoolKey {
    int32_t ix = 0;
    int32_t iy = 0;
    uint32_t type = 0;
    uint32_t j = 0;
    friend bool operator<(const PoolKey& a, const PoolKey& b) {
        return std::tie(a.ix, a.iy, a.type, a.j) < std::tie(b.ix, b.iy, b.type, b.j);
    }
};

/// The flat array of pools (ids = indices).
class PoolRegistry {
public:
    PoolRegistry() = default;

    /// Generates every block of the artefact. `seed` is the run seed.
    /// Throws std::runtime_error if the artefact's block_degrees differs from cfg.block_degrees.
    static PoolRegistry generate(const PoolArtifact& artifact, const PoolsCfg& cfg, uint64_t seed,
                                 const GridGeometry& geometry);
    /// The same, and `keys` receives the key of every pool (keys[i] is the key of the pool with id i).
    static PoolRegistry generate(const PoolArtifact& artifact, const PoolsCfg& cfg, uint64_t seed,
                                 const GridGeometry& geometry, std::vector<PoolKey>& keys);

    /// Explicit pools (scenarios, tests). Sorted by id; ids must be 0..n-1
    /// (throws std::invalid_argument otherwise).
    static PoolRegistry from_explicit(std::vector<Pool> pools);

    const std::vector<Pool>& pools() const { return pools_; }
    size_t size() const { return pools_.size(); }
    const Pool& operator[](size_t i) const { return pools_[i]; }
    /// State API: append a pool (its id is the next index; ids are never reused).
    Pool& mutable_pool(size_t i) { return pools_[i]; }
    uint32_t append(Pool p) { p.id = static_cast<uint32_t>(pools_.size()); pools_.push_back(p); return p.id; }

private:
    std::vector<Pool> pools_;
};

}  // namespace mal_abm_fast
