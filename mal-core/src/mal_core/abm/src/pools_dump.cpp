// SPDX-License-Identifier: MIT
// pools_dump.cpp — dumps `id,type,x,y,area,xi` of the first N pools generated from
// a 100 m class-count artefact and a seed, as CSV on stdout. Used by the
// C++/Python parity test of the pool registry (DIP §4, W2 gate).
//
// usage: pools_dump --artifact <file.nc> --seed <uint64> [--n <N>]
//                   [--lon0 <deg> --lat0 <deg>] [--rho-c <value>]
// Defaults: N = all pools; (lon0, lat0) = south-west corner of the artefact
// (origin_ix * block_degrees, origin_iy * block_degrees); the pool parameters
// come from model_constants.yaml (`pools:`); the geometry is the DIP §2
// default (GridGeometry). `type` is the integer value of PoolType.
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <string>

#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/pool_artifact_reader.hpp"
#include "mal_abm_fast/pool_registry.hpp"

using namespace mal_abm_fast;

namespace {
int usage() {
    std::fputs("usage: pools_dump --artifact <file.nc> --seed <uint64> [--n <N>] "
               "[--lon0 <deg> --lat0 <deg>] [--rho-c <value>]\n",
               stderr);
    return 2;
}
}  // namespace

int main(int argc, char** argv) {
    std::string artifact_path;
    bool have_seed = false;
    uint64_t seed = 0;
    size_t n_max = static_cast<size_t>(-1);
    bool have_lon0 = false, have_lat0 = false, have_rho = false;
    double lon0 = 0.0, lat0 = 0.0, rho_c = 0.0;
    try {
        for (int i = 1; i < argc; ++i) {
            const std::string a = argv[i];
            if (i + 1 >= argc) return usage();
            const std::string v = argv[++i];
            if (a == "--artifact") {
                artifact_path = v;
            } else if (a == "--seed") {
                seed = std::stoull(v);
                have_seed = true;
            } else if (a == "--n") {
                n_max = static_cast<size_t>(std::stoull(v));
            } else if (a == "--lon0") {
                lon0 = std::stod(v);
                have_lon0 = true;
            } else if (a == "--lat0") {
                lat0 = std::stod(v);
                have_lat0 = true;
            } else if (a == "--rho-c") {
                rho_c = std::stod(v);
                have_rho = true;
            } else {
                return usage();
            }
        }
        if (artifact_path.empty() || !have_seed) return usage();

        const PoolArtifact art = read_pool_artifact(artifact_path);
        PoolsCfg cfg = load_config().pools;
        if (have_rho) cfg.area_xi_correlation = rho_c;
        GridGeometry geo;
        geo.lon0 = have_lon0 ? lon0 : static_cast<double>(art.origin_ix) * art.block_degrees;
        geo.lat0 = have_lat0 ? lat0 : static_cast<double>(art.origin_iy) * art.block_degrees;

        const PoolRegistry reg = PoolRegistry::generate(art, cfg, seed, geo);
        std::puts("id,type,x,y,area,xi");
        const size_t n = reg.size() < n_max ? reg.size() : n_max;
        for (size_t i = 0; i < n; ++i) {
            const Pool& p = reg[i];
            std::printf("%u,%d,%.9g,%.9g,%.9g,%.9g\n", p.id, static_cast<int>(p.type),
                        static_cast<double>(p.x), static_cast<double>(p.y),
                        static_cast<double>(p.area_m2), static_cast<double>(p.xi));
        }
    } catch (const std::exception& e) {
        std::fprintf(stderr, "pools_dump: %s\n", e.what());
        return 1;
    }
    return 0;
}
