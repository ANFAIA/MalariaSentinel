// SPDX-License-Identifier: MIT
// swarm_site_field.cpp — the static swarm-site field (plan §8.2, Paso 8).
//
// See the header for the generation rule and the artefact format.
#include "mal_abm_fast/swarm_site_field.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <limits>
#include <set>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <nlohmann/json.hpp>

#include "mal_abm_fast/prng.hpp"

namespace mal_abm_fast {

namespace {

using Json = nlohmann::json;

// The marker types the literature reports (Diabaté 2011; Niang 2021). The type
// explains none of the variance of the swarm size (F = 0,40, P = 0,26): it is
// a label of the artefact, not a model parameter.
constexpr const char* kMarkerTypes[] = {"firewood_pile", "refuse_heap", "well"};
constexpr size_t kNMarkerTypes = sizeof(kMarkerTypes) / sizeof(kMarkerTypes[0]);

// Throws away a draw after this many consecutive rejections: the AOI has no
// room left for the separation asked for (algorithmic bound, not a model value).
constexpr int kMaxRejections = 400;

[[noreturn]] void field_fail(const std::string& path, const std::string& where,
                             const std::string& what) {
    throw std::runtime_error("swarm_sites '" + path + "': " + where + ": " + what);
}

}  // namespace

// ---------------------------------------------------------------------------
// SwarmSiteField
// ---------------------------------------------------------------------------

SwarmSiteField::SwarmSiteField(std::vector<SwarmSite> sites, double bin_m)
    : sites_(std::move(sites)), bin_m_(bin_m) {
    if (!(bin_m_ > 0.0)) throw std::invalid_argument("SwarmSiteField: bin_m must be > 0");
    by_id_.reserve(sites_.size());
    for (size_t i = 0; i < sites_.size(); ++i) {
        const SwarmSite& s = sites_[i];
        if (s.id < 0) throw std::invalid_argument("SwarmSiteField: negative site id");
        if (!by_id_.emplace(s.id, static_cast<int32_t>(i)).second) {
            throw std::invalid_argument("SwarmSiteField: repeated site id " + std::to_string(s.id));
        }
        const int32_t bx = static_cast<int32_t>(std::floor(s.x_m / bin_m_));
        const int32_t by = static_cast<int32_t>(std::floor(s.y_m / bin_m_));
        bins_[bin_key(bx, by)].push_back(static_cast<int32_t>(i));
    }
}

int64_t SwarmSiteField::index_of(int32_t id) const {
    const auto it = by_id_.find(id);
    return it == by_id_.end() ? -1 : it->second;
}

void SwarmSiteField::query(double x, double y, double r, std::vector<int32_t>& out) const {
    out.clear();
    if (sites_.empty() || r < 0.0) return;
    const int32_t b0x = static_cast<int32_t>(std::floor((x - r) / bin_m_));
    const int32_t b1x = static_cast<int32_t>(std::floor((x + r) / bin_m_));
    const int32_t b0y = static_cast<int32_t>(std::floor((y - r) / bin_m_));
    const int32_t b1y = static_cast<int32_t>(std::floor((y + r) / bin_m_));
    const double r2 = r * r;
    for (int32_t bx = b0x; bx <= b1x; ++bx) {
        for (int32_t by = b0y; by <= b1y; ++by) {
            const auto it = bins_.find(bin_key(bx, by));
            if (it == bins_.end()) continue;
            for (const int32_t i : it->second) {
                const double dx = sites_[static_cast<size_t>(i)].x_m - x;
                const double dy = sites_[static_cast<size_t>(i)].y_m - y;
                if (dx * dx + dy * dy <= r2) out.push_back(i);
            }
        }
    }
    std::sort(out.begin(), out.end());
}

int32_t SwarmSiteField::nearest_within(double x, double y, double r) const {
    thread_local std::vector<int32_t> hits;
    query(x, y, r, hits);
    int32_t best = -1;
    double best_d2 = std::numeric_limits<double>::infinity();
    for (const int32_t i : hits) {
        const double dx = sites_[static_cast<size_t>(i)].x_m - x;
        const double dy = sites_[static_cast<size_t>(i)].y_m - y;
        const double d2 = dx * dx + dy * dy;
        if (d2 < best_d2) {   // ascending indices: a tie keeps the lowest
            best_d2 = d2;
            best = i;
        }
    }
    return best;
}

double SwarmSiteField::min_pair_distance() const {
    double best = std::numeric_limits<double>::infinity();
    std::vector<int32_t> near;
    for (size_t i = 0; i < sites_.size(); ++i) {
        // Any pair closer than the current best lies within `bin_m_` when the best
        // is finite and not larger than a bin; otherwise scan the neighbour bins.
        const double r = std::min(best, bin_m_);
        query(sites_[i].x_m, sites_[i].y_m, r, near);
        for (const int32_t j : near) {
            if (static_cast<size_t>(j) <= i) continue;
            const double dx = sites_[static_cast<size_t>(j)].x_m - sites_[i].x_m;
            const double dy = sites_[static_cast<size_t>(j)].y_m - sites_[i].y_m;
            best = std::min(best, std::sqrt(dx * dx + dy * dy));
        }
    }
    return best;
}

// ---------------------------------------------------------------------------
// Generation
// ---------------------------------------------------------------------------

namespace {

// Poisson draw with mean `lambda`. Knuth's product method below 30; above, the
// normal approximation round(lambda + sqrt(lambda) N(0,1)), clamped at 0.
int64_t draw_poisson(Prng& rng, double lambda) {
    if (!(lambda > 0.0)) return 0;
    if (lambda < 30.0) {
        const double limit = std::exp(-lambda);
        int64_t k = 0;
        double p = 1.0;
        do {
            ++k;
            p *= rng.uniform_double();
        } while (p > limit);
        return k - 1;
    }
    const double x = std::round(lambda + std::sqrt(lambda) * rng.normal());
    return x < 0.0 ? 0 : static_cast<int64_t>(x);
}

}  // namespace

std::vector<int64_t> draw_swarm_capacities(size_t n, uint64_t seed, const SwarmSizeLaw& law) {
    if (!(law.mean > 0.0) || !(law.sd > 0.0) || !(law.max_observed >= law.mean)) {
        throw std::invalid_argument(
            "draw_swarm_capacities: need mean > 0, sd > 0 and max_observed >= mean");
    }
    const double cv = law.sd / law.mean;
    const double sigma = std::sqrt(std::log1p(cv * cv));
    const double mu = std::log(law.mean) - 0.5 * sigma * sigma;
    Prng rng(seed);
    std::vector<int64_t> out(n);
    for (size_t i = 0; i < n; ++i) {
        double v = std::exp(mu + sigma * rng.normal());
        for (int t = 0; t < 1000 && v > law.max_observed; ++t) {
            v = std::exp(mu + sigma * rng.normal());
        }
        if (v > law.max_observed) v = law.max_observed;   // unreachable in practice
        out[i] = std::max<int64_t>(1, static_cast<int64_t>(std::llround(v)));
    }
    return out;
}

SwarmFieldGeneration generate_swarm_sites(double width_m, double height_m,
                                          double density_per_km2,
                                          double min_separation_m, uint64_t seed) {
    if (!(width_m > 0.0) || !(height_m > 0.0)) {
        throw std::invalid_argument("generate_swarm_sites: the extent must be positive");
    }
    if (density_per_km2 < 0.0) {
        throw std::invalid_argument("generate_swarm_sites: negative density");
    }
    if (!(min_separation_m >= 0.0)) {
        throw std::invalid_argument("generate_swarm_sites: separation must be >= 0");
    }
    SwarmFieldGeneration out;
    const double expected = density_per_km2 * width_m * height_m / 1.0e6;
    Prng rng(seed);

    if (min_separation_m == 0.0) {
        // Pure Poisson (decision: no hard core): the count is a Poisson draw.
        out.target = draw_poisson(rng, expected);
        out.sites.reserve(static_cast<size_t>(out.target));
        for (int64_t k = 0; k < out.target; ++k) {
            SwarmSite s;
            s.id = static_cast<int32_t>(k);
            s.x_m = rng.uniform_double() * width_m;
            s.y_m = rng.uniform_double() * height_m;
            s.marker_type = kMarkerTypes[static_cast<size_t>(
                rng.uniform_double() * static_cast<double>(kNMarkerTypes)) % kNMarkerTypes];
            out.sites.push_back(std::move(s));
        }
        return out;
    }

    out.target = static_cast<int64_t>(std::llround(expected));
    if (out.target <= 0) return out;

    // Rejection grid: one bin per `min_separation_m`, so a conflict can only be
    // in the 3 x 3 bins around the candidate.
    const double bin = min_separation_m;
    std::unordered_map<uint64_t, std::vector<int32_t>> grid;
    const double sep2 = min_separation_m * min_separation_m;

    out.sites.reserve(static_cast<size_t>(out.target));
    for (int64_t k = 0; k < out.target; ++k) {
        bool placed = false;
        for (int attempt = 0; attempt < kMaxRejections && !placed; ++attempt) {
            const double x = rng.uniform_double() * width_m;
            const double y = rng.uniform_double() * height_m;
            const int32_t bx = static_cast<int32_t>(std::floor(x / bin));
            const int32_t by = static_cast<int32_t>(std::floor(y / bin));
            bool clash = false;
            for (int32_t ix = bx - 1; ix <= bx + 1 && !clash; ++ix) {
                for (int32_t iy = by - 1; iy <= by + 1 && !clash; ++iy) {
                    const auto it = grid.find(
                        (static_cast<uint64_t>(static_cast<uint32_t>(ix)) << 32) |
                        static_cast<uint64_t>(static_cast<uint32_t>(iy)));
                    if (it == grid.end()) continue;
                    for (const int32_t j : it->second) {
                        const double dx = out.sites[static_cast<size_t>(j)].x_m - x;
                        const double dy = out.sites[static_cast<size_t>(j)].y_m - y;
                        if (dx * dx + dy * dy < sep2) { clash = true; break; }
                    }
                }
            }
            if (clash) continue;
            SwarmSite s;
            s.id = static_cast<int32_t>(out.sites.size());
            s.x_m = x;
            s.y_m = y;
            s.marker_type = kMarkerTypes[static_cast<size_t>(
                rng.uniform_double() * static_cast<double>(kNMarkerTypes)) % kNMarkerTypes];
            grid[(static_cast<uint64_t>(static_cast<uint32_t>(bx)) << 32) |
                 static_cast<uint64_t>(static_cast<uint32_t>(by))]
                .push_back(s.id);
            out.sites.push_back(std::move(s));
            placed = true;
        }
        if (!placed) {
            out.saturated = true;
            break;
        }
    }
    return out;
}

// ---------------------------------------------------------------------------
// Artefact I/O
// ---------------------------------------------------------------------------

void write_swarm_sites_json(const std::string& path, const std::vector<SwarmSite>& sites) {
    Json list = Json::array();
    for (const SwarmSite& s : sites) {
        list.push_back(Json{{"id", s.id}, {"x_m", s.x_m}, {"y_m", s.y_m},
                            {"marker_type", s.marker_type}});
    }
    const std::filesystem::path p(path);
    if (p.has_parent_path()) std::filesystem::create_directories(p.parent_path());
    std::ofstream out(path);
    if (!out) throw std::runtime_error("swarm_sites: cannot write '" + path + "'");
    out << list.dump(1) << "\n";
    if (!out) throw std::runtime_error("swarm_sites: write failed for '" + path + "'");
}

std::vector<SwarmSite> load_swarm_sites_json(const std::string& path,
                                             double width_m, double height_m) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error("swarm_sites: cannot open '" + path + "'");
    Json root;
    try {
        root = Json::parse(in);
    } catch (const std::exception& e) {
        throw std::runtime_error("swarm_sites '" + path + "': invalid JSON: " + e.what());
    }
    if (!root.is_array()) field_fail(path, "$", "expected a JSON list of sites");
    std::vector<SwarmSite> sites;
    sites.reserve(root.size());
    std::set<int32_t> ids;
    for (size_t i = 0; i < root.size(); ++i) {
        const std::string where = "$[" + std::to_string(i) + "]";
        const Json& e = root[i];
        if (!e.is_object()) field_fail(path, where, "expected an object");
        for (auto it = e.begin(); it != e.end(); ++it) {
            const std::string& k = it.key();
            if (k != "id" && k != "x_m" && k != "y_m" && k != "marker_type") {
                field_fail(path, where + "." + k, "unknown key");
            }
        }
        if (!e.contains("id") || !e.at("id").is_number_integer()) {
            field_fail(path, where + ".id", "required integer");
        }
        const int64_t id = e.at("id").get<int64_t>();
        if (id < 0 || id > std::numeric_limits<int32_t>::max()) {
            field_fail(path, where + ".id", "must be a non-negative 32-bit integer");
        }
        for (const char* key : {"x_m", "y_m"}) {
            if (!e.contains(key) || !e.at(key).is_number() ||
                !std::isfinite(e.at(key).get<double>())) {
                field_fail(path, where + "." + key, "required finite number (metres)");
            }
        }
        if (!e.contains("marker_type") || !e.at("marker_type").is_string()) {
            field_fail(path, where + ".marker_type", "required string");
        }
        SwarmSite s;
        s.id = static_cast<int32_t>(id);
        s.x_m = e.at("x_m").get<double>();
        s.y_m = e.at("y_m").get<double>();
        s.marker_type = e.at("marker_type").get<std::string>();
        if (width_m > 0.0 && height_m > 0.0 &&
            !(s.x_m >= 0.0 && s.x_m < width_m && s.y_m >= 0.0 && s.y_m < height_m)) {
            field_fail(path, where, "lies outside the AOI (" + std::to_string(width_m) + " x " +
                                        std::to_string(height_m) + " m)");
        }
        if (!ids.insert(s.id).second) field_fail(path, where + ".id", "repeated id");
        sites.push_back(std::move(s));
    }
    return sites;
}

}  // namespace mal_abm_fast
