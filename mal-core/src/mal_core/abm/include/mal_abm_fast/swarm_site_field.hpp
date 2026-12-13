// SPDX-License-Identifier: MIT
// swarm_site_field.hpp — the static swarm-site field of the male layer
// (plan individualization-and-movement §8.2, Paso 8).
//
// A swarm site is a persistent marker (a firewood pile, a refuse heap, a well:
// Diabaté 2011; Niang 2021) over which the males of the area gather at dusk.
// The field is STATIC and PERSISTENT: it is resolved once per run and cached,
// never recomputed per night, and it is its own artefact (`swarm_sites.json`),
// not derived from the habitat (markers are not breeding habitat).
//
// Generation (K-6a): a hard-core Poisson-disk process with an EXPLICIT seed.
// `n = round(density x area)` points are thrown uniformly over the AOI one by
// one; a point closer than `min_separation_m` (11 m, Ouédraogo 2025 [M]) to an
// accepted one is rejected and redrawn. The result depends only on
// (extent, density, separation, seed): deterministic, independent of threads.
//
// Artefact format (plan §Paso 8): a JSON LIST of
//   {"id": int, "x_m": float, "y_m": float, "marker_type": string}
// in projected metres of the AOI (origin = south-west corner of the bbox).
#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <unordered_map>
#include <vector>

namespace mal_abm_fast {

/// `MosquitoSoA::swarm_site_id` values that are not a site id.
/// kNoSwarmSite: first-class state "no site" (§8.2): no site within reach, or
/// loose; such a male does not reproduce and does not die for it (also the value
/// of every female, who has no site). kSwarmSitePending: a male not yet assigned
/// (born or seeded today); the assignment pass of the day resolves it.
inline constexpr int32_t kNoSwarmSite = -1;
inline constexpr int32_t kSwarmSitePending = -2;

/// One swarm marker. Positions are metres from the south-west corner of the AOI.
struct SwarmSite {
    int32_t id = 0;
    double x_m = 0.0;
    double y_m = 0.0;
    std::string marker_type;
    int64_t capacity = 0;   // males the site holds; 0 = drawn from the size law
};

/// Immutable set of swarm sites with a spatial index (hash grid).
class SwarmSiteField {
public:
    SwarmSiteField() = default;

    /// Takes the sites (ids must be unique and >= 0; the order of the vector is
    /// the order of the index) and builds the grid with bins of `bin_m` metres.
    /// Throws std::invalid_argument on a repeated or negative id, or on bin_m <= 0.
    explicit SwarmSiteField(std::vector<SwarmSite> sites, double bin_m = 64.0);

    size_t size() const { return sites_.size(); }
    bool empty() const { return sites_.empty(); }
    const std::vector<SwarmSite>& sites() const { return sites_; }
    const SwarmSite& at(size_t index) const { return sites_[index]; }

    /// Index (position in `sites()`) of the site with this id, or -1.
    int64_t index_of(int32_t id) const;

    /// Clears `out` and fills it with the INDICES of the sites at distance <= r
    /// from (x, y), ascending.
    void query(double x, double y, double r, std::vector<int32_t>& out) const;

    /// Index of the site nearest to (x, y) among those at distance <= r
    /// (ties go to the lowest index), or -1 when there is none.
    int32_t nearest_within(double x, double y, double r) const;

    /// Smallest distance between two sites (infinity when fewer than two).
    double min_pair_distance() const;

private:
    std::vector<SwarmSite> sites_;
    std::unordered_map<int32_t, int32_t> by_id_;
    std::unordered_map<uint64_t, std::vector<int32_t>> bins_;
    double bin_m_ = 64.0;

    static uint64_t bin_key(int32_t bx, int32_t by) {
        return (static_cast<uint64_t>(static_cast<uint32_t>(bx)) << 32) |
               static_cast<uint64_t>(static_cast<uint32_t>(by));
    }
};

/// Result of generate_swarm_sites().
struct SwarmFieldGeneration {
    std::vector<SwarmSite> sites;
    int64_t target = 0;       ///< round(density x area): the sites asked for
    bool saturated = false;   ///< true when the separation left no room for all of them
};

/// Field over a width_m x height_m AOI. With `min_separation_m` > 0 it is a
/// hard-core Poisson-disk process with exactly round(density x area) sites. With
/// `min_separation_m` = 0 it is a PURE Poisson process: the number of sites is a
/// Poisson draw with mean density x area, the positions uniform (no hard core).
/// `density_per_km2` = 0 gives an empty field. Throws std::invalid_argument on a
/// negative density, a non-positive extent or a negative separation.
SwarmFieldGeneration generate_swarm_sites(double width_m, double height_m,
                                          double density_per_km2,
                                          double min_separation_m, uint64_t seed);

/// Peak-size law of a swarm (Diabaté et al. 2011, doi:10.1186/1471-2148-11-184, fig. 3A):
/// mean and SD of the peak number of males, and the largest peak observed (truncation).
struct SwarmSizeLaw {
    double mean = 0.0;
    double sd = 0.0;
    double max_observed = 0.0;
};

/// Capacity K(s): the most males the swarm of each of the `n` sites admits. Drawn
/// from a lognormal with the law's mean and SD (sigma^2 = ln(1 + CV^2),
/// mu = ln(mean) - sigma^2/2), redrawn while above max_observed. Deterministic in
/// (n, seed, law). Every capacity is an integer >= 1. Throws std::invalid_argument
/// when mean or sd is not positive, or max_observed < mean.
std::vector<int64_t> draw_swarm_capacities(size_t n, uint64_t seed, const SwarmSizeLaw& law);

/// How the field of a run was generated (the command line, when no file is given): what the
/// state API needs to generate it again, before the first day, when the density or the separation
/// is edited. `generated` is false for a field given as a file or declared by a scenario.
struct SwarmFieldRecipe {
    bool generated = false;
    double width_m = 0.0;
    double height_m = 0.0;
    double density_per_km2 = 0.0;   ///< the density the field was generated with
    double min_separation_m = 0.0;  ///< the separation the field was generated with
    uint64_t seed = 0;              ///< the field's own seed (derive_substream_seed(master, "swarm_sites"))
    std::string path;               ///< the artefact written beside the output ("" when none)
};

/// Writes the artefact (a JSON list). Creates the parent directory. Throws
/// std::runtime_error when the file cannot be written.
void write_swarm_sites_json(const std::string& path, const std::vector<SwarmSite>& sites);

/// Reads and validates the artefact. Strict: every entry needs `id` (integer
/// >= 0, unique), `x_m`, `y_m` (finite numbers) and `marker_type` (string);
/// unknown keys are an error. When width_m/height_m are positive, a site
/// outside [0, width_m) x [0, height_m) is an error. Throws std::runtime_error
/// naming the file and the offending path.
std::vector<SwarmSite> load_swarm_sites_json(const std::string& path,
                                             double width_m = 0.0, double height_m = 0.0);

}  // namespace mal_abm_fast
