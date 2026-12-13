// SPDX-License-Identifier: MIT
// seeding.cpp — detection-based initial seeding implementation.
//
// Three modes:
//
//   * UNIFORM: emit zero instructions. The submodel seeds the
//              SeedingConfig explicit per-patch counts in every
//              candidate patch (via build_uniform_seed_instructions).
//   * RANDOM_VIABLE: pick N random candidate cells (cells with a pool),
//              where each chosen patch receives
//              `n_adults_per_detection` adults (ready to disperse)
//              and `n_larvae_per_detection` larvae (need EIP).
//   * EXPLICIT: for each user-supplied DetectionPoint, find the
//              nearest candidate cell within `detection_radius_km`
//              (Euclidean metric on lon/lat — a proper geodesic
//              metric is a future improvement). If no patch is
//              within radius, the point is silently dropped.
//
// Distance is computed in degrees (Euclidean on the (lon, lat)
// grid). The Ghana regional AOI spans a few degrees, so the degree
// conversion is coarse but stable: the km radius is divided by the
// geodesy metres-per-degree accessor. This is a coarse approximation
// but adequate for "snap a village to the nearest patch".
#include "mal_abm_fast/seeding.hpp"
#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/host_cascade.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <stdexcept>
#include <vector>

#include <nlohmann/json.hpp>

namespace mal_abm_fast {

namespace {

// Flat-tangent-plane degree conversion: latitude uses the local
// km-per-degree factor; longitude varies with latitude (cos(lat)).
// The combined factors keep the squared-distance formula isotropic
// in the AOI's local tangent plane.
constexpr double kKmPerDegLat = 111.32;

inline double km_per_deg_lon(double lat_deg) {
    return kKmPerDegLat * std::cos(lat_deg * (3.14159265358979323846 / 180.0));
}

// Approximate distance in km between two (lon, lat) points using
// a simple equirectangular projection. Good enough for snapping
// a user detection to the nearest habitat patch on a regional
// AOI; not suitable for continental or polar scales.
inline double haversine_km(double lon1, double lat1,
                           double lon2, double lat2) {
    // Use the equirectangular approximation since the radius is
    // small (a few km). Convert to km: dlon * km_per_deg_lon at
    // the midpoint latitude, dlat * km_per_deg_lat.
    const double mid_lat = 0.5 * (lat1 + lat2);
    const double dlon_km = (lon1 - lon2) * km_per_deg_lon(mid_lat);
    const double dlat_km = (lat1 - lat2) * kKmPerDegLat;
    return std::sqrt(dlon_km * dlon_km + dlat_km * dlat_km);
}

// Find the index (into the candidate cells) of the nearest cell
// to (lon, lat) within `radius_km`. Returns -1 if no patch is
// within radius. Operates on the parallel arrays directly to
// avoid a hashmap allocation.
inline int32_t find_nearest_patch(
    double lon, double lat, double radius_km,
    const std::vector<std::array<double, 2>>& patch_lonlat) {
    int32_t best_idx = -1;
    double  best_dist = radius_km;
    for (size_t i = 0; i < patch_lonlat.size(); ++i) {
        const double plon = patch_lonlat[i][0];
        const double plat = patch_lonlat[i][1];
        const double d = haversine_km(lon, lat, plon, plat);
        if (d <= best_dist) {
            best_dist = d;
            best_idx = static_cast<int32_t>(i);
        }
    }
    return best_idx;
}

}  // namespace

std::vector<SeedInstruction> build_seed_instructions_host_weighted(
    const SeedingConfig& config,
    const std::vector<std::array<double, 2>>& patch_lonlat,
    const std::vector<std::array<int32_t, 2>>& patch_rowcol,
    const std::vector<float>& cell_host_score,
    int32_t grid_h,
    int32_t grid_w,
    float cell_size_m,
    Prng& rng) {
    std::vector<SeedInstruction> out;
    const size_t n_patches = patch_lonlat.size();
    if (n_patches == 0 || cell_host_score.empty() ||
        grid_h <= 0 || grid_w <= 0 || !(cell_size_m > 0.0f)) {
        return out;
    }
    if (cell_host_score.size() !=
        static_cast<size_t>(grid_h) * static_cast<size_t>(grid_w)) {
        throw std::runtime_error(
            "build_seed_instructions_host_weighted: cell_host_score size "
            "does not match grid dimensions");
    }

    // -- 1. Per-patch weight: Σ nearby host score with Gaussian decay ---
    // Mirrors HostSeekingModel::cell_attraction's distance kernel
    // (exp(-dist/scale)) but sums host density rather than a single
    // target cell: patches surrounded by preferred hosts weigh most.
    const double scale_m = static_cast<double>(config.host_weighting_scale_m);
    if (!(scale_m > 0.0)) {
        throw std::invalid_argument(
            "build_seed_instructions: host_weighting_scale_m not injected by "
            "the engine (no default: model_constants.yaml species.<name>."
            "host_weighting_scale_m is the single source; review-a3 P1-4)");
    }
    const double radius_km = std::max(0.05, config.host_weight_radius_km);
    const int32_t search_cells = static_cast<int32_t>(
        std::ceil(radius_km * 1000.0 / static_cast<double>(cell_size_m)));
    const double radius_m = radius_km * 1000.0;

    std::vector<double> weights(n_patches, 0.0);
    for (size_t i = 0; i < n_patches; ++i) {
        const int32_t pr = patch_rowcol[i][0];
        const int32_t pc = patch_rowcol[i][1];
        if (pr < 0 || pr >= grid_h || pc < 0 || pc >= grid_w) continue;
        const int32_t r_min = std::max(0, pr - search_cells);
        const int32_t r_max = std::min(grid_h - 1, pr + search_cells);
        const int32_t c_min = std::max(0, pc - search_cells);
        const int32_t c_max = std::min(grid_w - 1, pc + search_cells);
        double w = 0.0;
        for (int32_t r = r_min; r <= r_max; ++r) {
            const double dy = (static_cast<double>(r) - static_cast<double>(pr))
                * static_cast<double>(cell_size_m);
            for (int32_t c = c_min; c <= c_max; ++c) {
                const double dx = (static_cast<double>(c) - static_cast<double>(pc))
                    * static_cast<double>(cell_size_m);
                const double dist_m = std::sqrt(dx * dx + dy * dy);
                if (dist_m > radius_m) continue;
                const float score = cell_host_score[static_cast<size_t>(r) *
                    static_cast<size_t>(grid_w) + static_cast<size_t>(c)];
                if (score <= 0.0f) continue;
                w += static_cast<double>(score) * std::exp(-dist_m / scale_m);
            }
        }
        weights[i] = w;
    }

    double total = 0.0;
    for (const double w : weights) total += w;
    if (total <= 0.0) {
        std::cerr << "seeding: host-weighted mode found no hosts within "
                  << radius_km << " km of any viable patch; nothing seeded\n";
        return out;
    }

    // -- 2. Weighted sampling without replacement (roulette w/ removal) --
    std::vector<double> remaining = weights;
    const int32_t n = std::min<int32_t>(
        config.n_detections, static_cast<int32_t>(n_patches));
    out.reserve(static_cast<size_t>(n));
    for (int32_t k = 0; k < n; ++k) {
        double tot = 0.0;
        for (const double w : remaining) tot += w;
        if (tot <= 0.0) break;
        const double draw = rng.uniform_double() * tot;
        size_t chosen = n_patches;
        double cum = 0.0;
        for (size_t i = 0; i < n_patches; ++i) {
            cum += remaining[i];
            if (cum >= draw) { chosen = i; break; }
        }
        if (chosen == n_patches) {
            // Floating-point edge: fall back to the last non-zero patch.
            for (size_t i = n_patches; i-- > 0;) {
                if (remaining[i] > 0.0) { chosen = i; break; }
            }
            if (chosen == n_patches) break;
        }
        SeedInstruction inst;
        inst.row      = patch_rowcol[chosen][0];
        inst.col      = patch_rowcol[chosen][1];
        inst.lon      = patch_lonlat[chosen][0];
        inst.lat      = patch_lonlat[chosen][1];
        inst.n_adults = config.n_adults_per_detection;
        inst.n_larvae = config.n_larvae_per_detection;
        out.push_back(inst);
        remaining[chosen] = 0.0;  // removal: spread across distinct patches
    }
    return out;
}

std::vector<SeedInstruction> build_seed_instructions_for_patches(
    const SeedingConfig& config,
    const std::vector<std::array<double, 2>>& patch_lonlat,
    const std::vector<std::array<int32_t, 2>>& patch_rowcol,
    Prng& rng) {
    std::vector<SeedInstruction> out;

    switch (config.mode) {
        case SeedingMode::UNIFORM:
            // UNIFORM instructions are built by
            // CoordinatorModel::build_uniform_seed_instructions (the
            // day-0 patch union). No instructions here.
            return out;

        case SeedingMode::RANDOM_VIABLE: {
            if (patch_lonlat.empty()) return out;
            if (patch_rowcol.size() != patch_lonlat.size()) {
                throw std::runtime_error(
                    "build_seed_instructions: patch_lonlat / "
                    "patch_rowcol size mismatch");
            }
            const int32_t n = std::min<int32_t>(
                config.n_detections,
                static_cast<int32_t>(patch_lonlat.size()));
            if (n <= 0) return out;

            // Sample without replacement using a Fisher-Yates
            // partial shuffle on the first `n` slots. The Prng
            // stream is consumed in `n + (n_patches - n)` draws so
            // two calls with the same seed produce the same
            // selection.
            const int32_t nv = static_cast<int32_t>(patch_lonlat.size());
            std::vector<int32_t> idx(static_cast<size_t>(nv));
            for (int32_t i = 0; i < nv; ++i) idx[static_cast<size_t>(i)] = i;
            for (int32_t i = 0; i < n; ++i) {
                const int32_t j = i + static_cast<int32_t>(
                    rng.uniform_double() * static_cast<double>(nv - i));
                if (j != i) {
                    std::swap(idx[static_cast<size_t>(i)],
                              idx[static_cast<size_t>(j)]);
                }
            }

            out.reserve(static_cast<size_t>(n));
            for (int32_t k = 0; k < n; ++k) {
                const int32_t i = idx[static_cast<size_t>(k)];
                SeedInstruction inst;
                inst.row      = patch_rowcol[static_cast<size_t>(i)][0];
                inst.col      = patch_rowcol[static_cast<size_t>(i)][1];
                inst.lon      = patch_lonlat[static_cast<size_t>(i)][0];
                inst.lat      = patch_lonlat[static_cast<size_t>(i)][1];
                inst.n_adults = config.n_adults_per_detection;
                inst.n_larvae = config.n_larvae_per_detection;
                out.push_back(inst);
            }
            return out;
        }

        case SeedingMode::EXPLICIT: {
            if (config.detections.empty()) return out;
            if (patch_lonlat.empty()) return out;
            if (patch_rowcol.size() != patch_lonlat.size()) {
                throw std::runtime_error(
                    "build_seed_instructions: patch_lonlat / "
                    "patch_rowcol size mismatch");
            }
            out.reserve(config.detections.size());
            for (const auto& det : config.detections) {
                const int32_t idx = find_nearest_patch(
                    det.lon, det.lat, config.detection_radius_km,
                    patch_lonlat);
                if (idx < 0) continue;  // no patch within radius
                SeedInstruction inst;
                inst.row      = patch_rowcol[static_cast<size_t>(idx)][0];
                inst.col      = patch_rowcol[static_cast<size_t>(idx)][1];
                inst.lon      = patch_lonlat[static_cast<size_t>(idx)][0];
                inst.lat      = patch_lonlat[static_cast<size_t>(idx)][1];
                inst.n_adults = det.n_adults > 0
                    ? det.n_adults
                    : config.n_adults_per_detection;
                inst.n_larvae = det.n_larvae > 0
                    ? det.n_larvae
                    : config.n_larvae_per_detection;
                out.push_back(inst);
            }
            return out;
        }
    }
    return out;
}


// ---------------------------------------------------------------------------
// Scenario JSON loader (plan 13.2 / 13.3.1). Strict: every key is checked
// against an allow-list, so a typo fails loudly instead of seeding nothing.
// ---------------------------------------------------------------------------

namespace {

using Json = nlohmann::json;

[[noreturn]] void scenario_fail(const std::string& path,
                                const std::string& where,
                                const std::string& what) {
    throw std::runtime_error("scenario '" + path + "': " + where + ": " + what);
}

void check_keys(const Json& obj, const std::set<std::string>& allowed,
                const std::string& path, const std::string& where) {
    if (!obj.is_object()) scenario_fail(path, where, "must be a JSON object");
    for (auto it = obj.begin(); it != obj.end(); ++it) {
        if (allowed.count(it.key()) == 0) {
            scenario_fail(path, where + "." + it.key(), "unknown key");
        }
    }
}

double number_field(const Json& obj, const char* key, const std::string& path,
                    const std::string& where) {
    if (!obj.contains(key) || !obj.at(key).is_number()) {
        scenario_fail(path, where + "." + key, "required number");
    }
    return obj.at(key).get<double>();
}

double optional_number(const Json& obj, const char* key, double fallback,
                       const std::string& path, const std::string& where) {
    if (!obj.contains(key)) return fallback;
    if (!obj.at(key).is_number()) {
        scenario_fail(path, where + "." + key, "must be a number");
    }
    return obj.at(key).get<double>();
}

GonotrophicState parse_state(const std::string& name, const std::string& path,
                             const std::string& where) {
    if (name == "TENERAL")  return GonotrophicState::TENERAL;
    if (name == "HOST_SEEKING") return GonotrophicState::HOST_SEEKING;
    if (name == "BLOOD_FED") return GonotrophicState::BLOOD_FED;
    if (name == "RESTING")  return GonotrophicState::RESTING;
    if (name == "GRAVID")   return GonotrophicState::GRAVID;
    if (name == "MATE_SEEKING") return GonotrophicState::MATE_SEEKING;
    if (name == "EGG_MATURING") return GonotrophicState::EGG_MATURING;
    if (name == "OVIPOSITION_SEEKING") return GonotrophicState::OVIPOSITION_SEEKING;
    scenario_fail(path, where,
                  "unsupported agent state '" + name +
                  "' (expected TENERAL, MATE_SEEKING, HOST_SEEKING, BLOOD_FED, RESTING, EGG_MATURING, "
                  "GRAVID or OVIPOSITION_SEEKING)");
}

// Stage names: EGG, L1..L4 (LARVA with instar), PUPA.
void parse_stage(const std::string& name, const std::string& path,
                 const std::string& where, AquaticStage& stage, uint8_t& instar) {
    if (name == "EGG")  { stage = AquaticStage::EGG;  instar = 0; return; }
    if (name == "PUPA") { stage = AquaticStage::PUPA; instar = 0; return; }
    if (name.size() == 2 && name[0] == 'L' && name[1] >= '1' && name[1] <= '4') {
        stage = AquaticStage::LARVA;
        instar = static_cast<uint8_t>(name[1] - '0');
        return;
    }
    scenario_fail(path, where,
                  "unsupported stage '" + name + "' (expected EGG, L1..L4, PUPA)");
}

// Pool-form stage: "egg" | "larva" (needs instar 1..4) | "pupa", any case,
// or the legacy names EGG, L1..L4, PUPA.
void parse_pool_stage(const Json& c, const std::string& path, const std::string& where,
                      AquaticStage& stage, uint8_t& instar) {
    if (!c.contains("stage") || !c.at("stage").is_string()) {
        scenario_fail(path, where + ".stage", "required string");
    }
    std::string name = c.at("stage").get<std::string>();
    for (char& ch : name) ch = static_cast<char>(std::toupper(static_cast<unsigned char>(ch)));
    const int given = c.contains("instar") ? static_cast<int>(c.at("instar").get<double>()) : -1;
    if (name == "LARVA") {
        if (given < 1 || given > 4) {
            scenario_fail(path, where + ".instar", "a larva needs an instar in 1..4");
        }
        stage = AquaticStage::LARVA;
        instar = static_cast<uint8_t>(given);
        return;
    }
    parse_stage(name, path, where + ".stage", stage, instar);
    if (given > 0 && given != instar) {
        scenario_fail(path, where + ".instar", "disagrees with the stage");
    }
}

PoolType parse_pool_type(const std::string& name, const std::string& path,
                         const std::string& where) {
    if (name == "Open") return PoolType::Open;
    if (name == "Crop") return PoolType::Crop;
    if (name == "Urban") return PoolType::Urban;
    if (name == "Surface") return PoolType::Surface;
    if (name == "Wetland") return PoolType::Wetland;
    scenario_fail(path, where, "must be Open, Crop, Urban, Surface or Wetland");
}

// The nightly rain depths of rain_sample source "paaijmans_nights": the
// calibration CSV (columns doy, rain_mm, ...), taken from MAL_PAAIJMANS_NIGHTS
// or searched upwards from the constants file in use, the scenario file, the
// executable and the working directory.
std::vector<double> load_paaijmans_nights(const std::string& scenario_path) {
    namespace fs = std::filesystem;
    constexpr const char* kName = "paaijmans2007_fig1_nightly_rain.csv";
    std::string found;
    std::error_code ec;
    if (const char* env = std::getenv("MAL_PAAIJMANS_NIGHTS")) {
        found = env;
    } else {
        const std::vector<fs::path> roots = {
            fs::path(resolve_config_path()), fs::path(scenario_path),
            fs::path(executable_dir()) / "mal_abm_fast", fs::current_path(ec)};
        for (const auto& root : roots) {
            fs::path dir = fs::absolute(root, ec);
            for (int depth = 0; depth < 10 && found.empty(); ++depth) {
                for (const fs::path& cand :
                     {dir / "calibration" / kName, dir / "config" / "calibration" / kName,
                      dir / "mal-core" / "config" / "calibration" / kName}) {
                    if (fs::is_regular_file(cand, ec)) {
                        found = cand.string();
                        break;
                    }
                }
                if (!dir.has_parent_path() || dir.parent_path() == dir) break;
                dir = dir.parent_path();
            }
            if (!found.empty()) break;
        }
    }
    std::ifstream in(found);
    if (found.empty() || !in) {
        throw std::runtime_error(std::string("rain_sample: cannot find ") + kName +
                                 " (set MAL_PAAIJMANS_NIGHTS)");
    }
    std::vector<double> nights;
    std::string line;
    int col = -1;
    while (std::getline(in, line)) {
        if (line.empty() || line[0] == '#') continue;
        std::vector<std::string> cells;
        size_t start = 0;
        for (;;) {
            const size_t comma = line.find(',', start);
            cells.push_back(line.substr(start, comma == std::string::npos ? comma : comma - start));
            if (comma == std::string::npos) break;
            start = comma + 1;
        }
        if (col < 0) {
            for (size_t i = 0; i < cells.size(); ++i) {
                if (cells[i].rfind("rain_mm", 0) == 0) col = static_cast<int>(i);
            }
            if (col < 0) throw std::runtime_error("rain_sample: no rain_mm column in " + found);
            continue;
        }
        nights.push_back(std::stod(cells.at(static_cast<size_t>(col))));
    }
    if (nights.empty()) throw std::runtime_error("rain_sample: no nights in " + found);
    return nights;
}

}  // namespace

ScenarioSpec load_scenario_spec(const std::string& path) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error("scenario: cannot open '" + path + "'");
    Json root;
    try {
        root = Json::parse(in);
    } catch (const std::exception& e) {
        throw std::runtime_error("scenario '" + path + "': invalid JSON: " + e.what());
    }
    return parse_scenario_spec(root, path);
}

ScenarioSpec parse_scenario_spec(const nlohmann::json& root, const std::string& path) {
    check_keys(root,
               {"id", "mode", "seed", "days", "agents", "aquatic", "humans",
                "livestock", "overrides", "variants", "expectations",
                // pool route (plan charcas-individuales, DIP section 2)
                "pools", "z_fixed", "rain_series_mm", "rain_sample", "salinity_psu",
                "females", "observe_from_day",
                // male layer (plan §8, Paso 8)
                "swarm_sites", "swarm_markers_per_km2"},
               path, "$");

    ScenarioSpec spec;
    if (!root.contains("id") || !root.at("id").is_string()) {
        scenario_fail(path, "$.id", "required string");
    }
    spec.id = root.at("id").get<std::string>();

    spec.mode = root.contains("mode") ? root.at("mode").get<std::string>() : "report";
    if (spec.mode != "gate" && spec.mode != "report") {
        scenario_fail(path, "$.mode", "must be 'gate' or 'report'");
    }

    if (!root.contains("seed") || !root.at("seed").is_number_unsigned()) {
        scenario_fail(path, "$.seed", "required non-negative integer");
    }
    spec.seed = root.at("seed").get<uint64_t>();

    const double days = number_field(root, "days", path, "$");
    if (days < 1.0 || days != static_cast<double>(static_cast<int32_t>(days))) {
        scenario_fail(path, "$.days", "must be an integer >= 1");
    }
    spec.days = static_cast<int32_t>(days);

    // `variants` are expanded by the harness into one file per variant; the
    // engine never receives a file that still declares them.
    if (root.contains("variants") && !root.at("variants").empty()) {
        scenario_fail(path, "$.variants",
                      "variants must be expanded by the harness before the engine runs");
    }

    // -- agents (required, may be empty) -----------------------------------
    if (!root.contains("agents") || !root.at("agents").is_array()) {
        scenario_fail(path, "$.agents", "required array");
    }
    for (size_t i = 0; i < root.at("agents").size(); ++i) {
        const std::string where = "$.agents[" + std::to_string(i) + "]";
        const Json& a = root.at("agents")[i];
        check_keys(a, {"x", "y", "sex", "state", "age_days", "infective", "swarm_site_id",
                       "inseminated"}, path, where);
        ScenarioAgent ag;
        ag.x = number_field(a, "x", path, where);
        ag.y = number_field(a, "y", path, where);
        if (!a.contains("sex") || !a.at("sex").is_string()) {
            scenario_fail(path, where + ".sex", "required 'MALE' or 'FEMALE'");
        }
        const std::string sex = a.at("sex").get<std::string>();
        if (sex == "MALE") ag.sex = AdultSex::MALE;
        else if (sex == "FEMALE") ag.sex = AdultSex::FEMALE;
        else scenario_fail(path, where + ".sex", "must be 'MALE' or 'FEMALE'");
        if (a.contains("state")) {
            ag.state = parse_state(a.at("state").get<std::string>(), path, where + ".state");
        }
        ag.age_days = static_cast<int32_t>(
            optional_number(a, "age_days", 0.0, path, where));
        if (a.contains("infective")) {
            if (!a.at("infective").is_boolean()) {
                scenario_fail(path, where + ".infective", "must be a boolean");
            }
            ag.infective = a.at("infective").get<bool>();
        }
        if (a.contains("swarm_site_id")) {
            const auto& v = a.at("swarm_site_id");
            if (!v.is_number_integer() || v.get<int64_t>() < -1) {
                scenario_fail(path, where + ".swarm_site_id",
                              "must be an integer >= -1 (-1 = no site)");
            }
            ag.swarm_site_id = static_cast<int32_t>(v.get<int64_t>());
        }
        if (a.contains("inseminated")) {
            if (!a.at("inseminated").is_boolean()) {
                scenario_fail(path, where + ".inseminated", "must be a boolean");
            }
            ag.inseminated = a.at("inseminated").get<bool>();
        }
        spec.agents.push_back(ag);
    }

    // -- aquatic cohorts ----------------------------------------------------
    if (root.contains("aquatic")) {
        for (size_t i = 0; i < root.at("aquatic").size(); ++i) {
            const std::string where = "$.aquatic[" + std::to_string(i) + "]";
            const Json& c = root.at("aquatic")[i];
            if (c.is_object() && c.contains("pool_id")) {
                check_keys(c, {"pool_id", "stage", "instar", "development", "count"}, path, where);
                ScenarioAquatic pa;
                const double pid = number_field(c, "pool_id", path, where);
                if (pid < 0.0 || pid != std::floor(pid)) {
                    scenario_fail(path, where + ".pool_id", "must be a non-negative integer");
                }
                pa.pool_id = static_cast<int64_t>(pid);
                parse_pool_stage(c, path, where, pa.stage, pa.instar);
                pa.development =
                    static_cast<float>(optional_number(c, "development", 0.0, path, where));
                if (pa.development < 0.0f || pa.development >= 1.0f) {
                    scenario_fail(path, where + ".development", "must lie in [0, 1)");
                }
                const double n = number_field(c, "count", path, where);
                if (n < 0.0 || n != static_cast<double>(static_cast<int64_t>(n))) {
                    scenario_fail(path, where + ".count", "must be a non-negative integer");
                }
                pa.count = static_cast<int64_t>(n);
                spec.aquatic.push_back(pa);
                continue;
            }
            scenario_fail(path, where,
                          "the x/y/cell_id aquatic form is retired (charcas-individuales W3): "
                          "declare the cohort by pool_id");
        }
    }

    // -- humans (declared now, seeded by Paso 2) ---------------------------
    if (root.contains("humans")) {
        for (size_t i = 0; i < root.at("humans").size(); ++i) {
            const std::string where = "$.humans[" + std::to_string(i) + "]";
            const Json& h = root.at("humans")[i];
            check_keys(h, {"x", "y", "state", "timer"}, path, where);
            ScenarioHuman hu;
            hu.x = number_field(h, "x", path, where);
            hu.y = number_field(h, "y", path, where);
            if (h.contains("state")) hu.state = h.at("state").get<std::string>();
            if (hu.state != "SUSCEPTIBLE" && hu.state != "EXPOSED" &&
                hu.state != "INFECTIOUS" && hu.state != "RECOVERED") {
                scenario_fail(path, where + ".state",
                              "must be SUSCEPTIBLE, EXPOSED, INFECTIOUS or RECOVERED");
            }
            hu.timer_days = optional_number(h, "timer", 0.0, path, where);
            spec.humans.push_back(hu);
        }
    }

    // -- livestock (declared now, seeded later) ----------------------------
    if (root.contains("livestock")) {
        for (size_t i = 0; i < root.at("livestock").size(); ++i) {
            const std::string where = "$.livestock[" + std::to_string(i) + "]";
            const Json& l = root.at("livestock")[i];
            check_keys(l, {"x", "y", "species"}, path, where);
            ScenarioLivestock ls;
            ls.x = number_field(l, "x", path, where);
            ls.y = number_field(l, "y", path, where);
            if (l.contains("species")) ls.species = l.at("species").get<std::string>();
            spec.livestock.push_back(ls);
        }
    }

    // -- overrides (applied from Paso 5): numeric overrides of the cascade
    // keys. An unknown key is an error, never a silent no-op (a sensitivity
    // band would otherwise run with the canonical value and look like a pass).
    if (root.contains("overrides")) {
        const auto& ov = root.at("overrides");
        if (!ov.is_object()) scenario_fail(path, "$.overrides", "must be an object");
        for (auto it = ov.begin(); it != ov.end(); ++it) {
            if (!CascadeParams::is_overridable(it.key())) {
                scenario_fail(path, "$.overrides." + it.key(),
                              "not an overridable cascade key");
            }
            if (!it.value().is_number()) {
                scenario_fail(path, "$.overrides." + it.key(), "must be a number");
            }
            spec.overrides[it.key()] = it.value().get<double>();
        }
    }

    // -- pool route (plan charcas-individuales, DIP section 2) --------------
    if (root.contains("pools")) {
        std::set<uint32_t> ids;
        for (size_t i = 0; i < root.at("pools").size(); ++i) {
            const std::string where = "$.pools[" + std::to_string(i) + "]";
            const Json& pj = root.at("pools")[i];
            check_keys(pj, {"id", "x", "y", "area_m2", "xi", "type"}, path, where);
            ScenarioPool pl;
            const double id = number_field(pj, "id", path, where);
            if (id < 0.0 || id != std::floor(id)) {
                scenario_fail(path, where + ".id", "must be a non-negative integer");
            }
            pl.id = static_cast<uint32_t>(id);
            pl.x = number_field(pj, "x", path, where);
            pl.y = number_field(pj, "y", path, where);
            pl.area_m2 = number_field(pj, "area_m2", path, where);
            pl.xi = number_field(pj, "xi", path, where);
            if (!(pl.area_m2 > 0.0)) scenario_fail(path, where + ".area_m2", "must be > 0");
            if (pl.xi < 0.0 || pl.xi > 1.0) scenario_fail(path, where + ".xi", "must lie in [0, 1]");
            if (!pj.contains("type") || !pj.at("type").is_string()) {
                scenario_fail(path, where + ".type", "required string");
            }
            pl.type = parse_pool_type(pj.at("type").get<std::string>(), path, where + ".type");
            if (!ids.insert(pl.id).second) scenario_fail(path, where + ".id", "repeated id");
            spec.pools.push_back(pl);
        }
        if (!ids.empty() && *ids.rbegin() != ids.size() - 1) {
            scenario_fail(path, "$.pools", "ids must be 0..n-1");
        }
    }
    for (const auto& aq : spec.aquatic) {
        if (aq.pool_id >= 0 && aq.pool_id >= static_cast<int64_t>(spec.pools.size()) &&
            !spec.pools.empty()) {
            scenario_fail(path, "$.aquatic",
                          "pool_id " + std::to_string(aq.pool_id) + " is not in $.pools");
        }
    }
    if (root.contains("z_fixed")) {
        const double z = number_field(root, "z_fixed", path, "$");
        if (z < 0.0 || z > 1.0) scenario_fail(path, "$.z_fixed", "must lie in [0, 1]");
        spec.z_fixed = z;
    }
    if (root.contains("rain_series_mm") && root.contains("rain_sample")) {
        scenario_fail(path, "$.rain_sample", "excludes rain_series_mm");
    }
    if (root.contains("rain_series_mm")) {
        for (const auto& v : root.at("rain_series_mm")) {
            if (!v.is_number() || v.get<double>() < 0.0) {
                scenario_fail(path, "$.rain_series_mm", "must hold numbers >= 0");
            }
            spec.rain_series_mm.push_back(v.get<double>());
        }
        if (spec.rain_series_mm.size() != static_cast<size_t>(spec.days)) {
            scenario_fail(path, "$.rain_series_mm", "length must equal days");
        }
    }
    if (root.contains("rain_sample")) {
        const Json& rs = root.at("rain_sample");
        check_keys(rs, {"source", "n"}, path, "$.rain_sample");
        if (!rs.contains("source") || rs.at("source") != "paaijmans_nights") {
            scenario_fail(path, "$.rain_sample.source", "must be 'paaijmans_nights'");
        }
        spec.rain_sample_nights = load_paaijmans_nights(path);
        const double n = number_field(rs, "n", path, "$.rain_sample");
        if (n != static_cast<double>(spec.rain_sample_nights.size())) {
            scenario_fail(path, "$.rain_sample.n",
                          "the calibration file holds " +
                              std::to_string(spec.rain_sample_nights.size()) + " nights");
        }
    }
    if (root.contains("salinity_psu")) {
        const double psu = number_field(root, "salinity_psu", path, "$");
        if (psu < 0.0) scenario_fail(path, "$.salinity_psu", "must be >= 0");
        spec.salinity_psu = psu;
    }
    if (root.contains("females")) {
        for (size_t i = 0; i < root.at("females").size(); ++i) {
            const std::string where = "$.females[" + std::to_string(i) + "]";
            const Json& f = root.at("females")[i];
            check_keys(f, {"x", "y", "state"}, path, where);
            ScenarioAgent ag;
            ag.x = number_field(f, "x", path, where);
            ag.y = number_field(f, "y", path, where);
            ag.sex = AdultSex::FEMALE;
            const std::string st = (f.contains("state") && f.at("state").is_string())
                                       ? f.at("state").get<std::string>()
                                       : std::string();
            if (st == "gravid") ag.state = GonotrophicState::GRAVID;
            else if (st == "host_seeking") ag.state = GonotrophicState::HOST_SEEKING;
            else scenario_fail(path, where + ".state", "must be 'gravid' or 'host_seeking'");
            spec.agents.push_back(ag);
            ++spec.n_females;
        }
    }
    // -- male layer (plan §8, Paso 8): the explicit swarm sites of the scenario
    // (same entries as the swarm_sites.json artefact) and, alternatively, the
    // density of a field generated for it.
    if (root.contains("swarm_sites")) {
        if (!root.at("swarm_sites").is_array()) {
            scenario_fail(path, "$.swarm_sites", "must be an array");
        }
        std::set<int32_t> sids;
        for (size_t i = 0; i < root.at("swarm_sites").size(); ++i) {
            const std::string where = "$.swarm_sites[" + std::to_string(i) + "]";
            const Json& sj = root.at("swarm_sites")[i];
            check_keys(sj, {"id", "x_m", "y_m", "marker_type", "capacity"}, path, where);
            SwarmSite st;
            const double id = number_field(sj, "id", path, where);
            if (id < 0.0 || id != std::floor(id)) {
                scenario_fail(path, where + ".id", "must be a non-negative integer");
            }
            st.id = static_cast<int32_t>(id);
            st.x_m = number_field(sj, "x_m", path, where);
            st.y_m = number_field(sj, "y_m", path, where);
            if (!sj.contains("marker_type") || !sj.at("marker_type").is_string()) {
                scenario_fail(path, where + ".marker_type", "required string");
            }
            st.marker_type = sj.at("marker_type").get<std::string>();
            if (sj.contains("capacity")) {
                if (!sj.at("capacity").is_number_integer() || sj.at("capacity").get<int64_t>() < 1) {
                    scenario_fail(path, where + ".capacity", "must be an integer >= 1");
                }
                st.capacity = sj.at("capacity").get<int64_t>();
            }
            if (!sids.insert(st.id).second) scenario_fail(path, where + ".id", "repeated id");
            spec.swarm_sites.push_back(std::move(st));
        }
    }
    if (root.contains("swarm_markers_per_km2")) {
        if (root.contains("swarm_sites")) {
            scenario_fail(path, "$.swarm_markers_per_km2", "excludes swarm_sites");
        }
        const double d = number_field(root, "swarm_markers_per_km2", path, "$");
        if (d < 0.0) scenario_fail(path, "$.swarm_markers_per_km2", "must be >= 0");
        spec.swarm_markers_per_km2 = d;
    }
    if (!spec.swarm_sites.empty()) {
        std::set<int32_t> known;
        for (const auto& st : spec.swarm_sites) known.insert(st.id);
        for (size_t i = 0; i < spec.agents.size(); ++i) {
            const int32_t sid = spec.agents[i].swarm_site_id;
            if (sid >= 0 && known.count(sid) == 0) {
                scenario_fail(path, "$.agents[" + std::to_string(i) + "].swarm_site_id",
                              "site " + std::to_string(sid) + " is not in $.swarm_sites");
            }
        }
    }
    {   // the seeding must respect the capacity of each swarm (plan D-capacity, S43d)
        std::map<int32_t, int64_t> assigned;
        for (const auto& a : spec.agents)
            if (a.sex == AdultSex::MALE && a.swarm_site_id >= 0) ++assigned[a.swarm_site_id];
        for (const auto& st : spec.swarm_sites) {
            const auto it = assigned.find(st.id);
            if (st.capacity > 0 && it != assigned.end() && it->second > st.capacity)
                scenario_fail(path, "$.swarm_sites", "CAPACITY_EXCEEDED: site " + std::to_string(st.id) +
                              " holds " + std::to_string(it->second) + " males, capacity " +
                              std::to_string(st.capacity));
        }
    }
    if (root.contains("observe_from_day")) {
        const double d = number_field(root, "observe_from_day", path, "$");
        if (d < 0.0 || d >= days || d != std::floor(d)) {
            scenario_fail(path, "$.observe_from_day", "must be an integer in [0, days)");
        }
        spec.observe_from_day = static_cast<int32_t>(d);
    }
    return spec;
}

}  // namespace mal_abm_fast
