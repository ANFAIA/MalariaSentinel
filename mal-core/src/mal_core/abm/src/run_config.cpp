// SPDX-License-Identifier: MIT
// run_config.cpp — the declarative option table and the one place a Config is filled from a dict.
#include "mal_abm_fast/run_config.hpp"

#include <cmath>
#include <filesystem>
#include <functional>
#include <limits>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>

#include <nlohmann/json.hpp>

#include "mal_abm_fast/config.hpp"

namespace mal_abm_fast {

namespace {

using Json = nlohmann::json;

[[noreturn]] void fail(const std::string& msg) { throw std::runtime_error("config: " + msg); }

enum class Kind { Bool, Int, Num, Str, File, Dir, Enum, Custom };
enum class Req { No, Always, WithoutWorld };

constexpr double kInf = std::numeric_limits<double>::infinity();

struct Option {
    std::string name;
    Kind kind;
    Req req;
    bool describes_world;                 // an option of form (A): refused next to `world`
    double lo, hi;
    std::vector<std::string> allowed;     // Kind::Enum
    Json def;                             // null = no default (the model_constants.yaml value, or unset)
    std::string doc;
    std::function<void(Config&, const Json&)> set;   // the value is already type-checked and in range
};

// ---- builders: one line per option, the member pointer does the rest ----------------------------------
template <class T>
Option opt_int(const char* n, T Config::*m, Req r, bool w, double lo, double hi, Json def, const char* doc) {
    return {n, Kind::Int, r, w, lo, hi, {}, def, doc,
            [m](Config& c, const Json& v) { c.*m = static_cast<T>(v.get<int64_t>()); }};
}
template <class T>
Option opt_num(const char* n, T Config::*m, Req r, bool w, double lo, double hi, Json def, const char* doc) {
    return {n, Kind::Num, r, w, lo, hi, {}, def, doc,
            [m](Config& c, const Json& v) { c.*m = static_cast<T>(v.get<double>()); }};
}
Option opt_bool(const char* n, bool Config::*m, bool w, Json def, const char* doc) {
    return {n, Kind::Bool, Req::No, w, -kInf, kInf, {}, def, doc,
            [m](Config& c, const Json& v) { c.*m = v.get<bool>(); }};
}
Option opt_str(const char* n, std::string Config::*m, Req r, bool w, Json def, const char* doc) {
    return {n, Kind::Str, r, w, -kInf, kInf, {}, def, doc,
            [m](Config& c, const Json& v) { c.*m = v.get<std::string>(); }};
}
Option opt_file(const char* n, std::string Config::*m, Req r, bool w, const char* doc) {
    return {n, Kind::File, r, w, -kInf, kInf, {}, Json(), doc,
            [m](Config& c, const Json& v) { c.*m = v.get<std::string>(); }};
}
Option opt_dir(const char* n, std::string Config::*m, const char* doc) {
    return {n, Kind::Dir, Req::No, false, -kInf, kInf, {}, Json(), doc,
            [m](Config& c, const Json& v) { c.*m = v.get<std::string>(); }};
}
Option opt_enum(const char* n, std::string Config::*m, bool w, std::vector<std::string> allowed, Json def,
                const char* doc) {
    return {n, Kind::Enum, Req::No, w, -kInf, kInf, std::move(allowed), def, doc,
            [m](Config& c, const Json& v) { c.*m = v.get<std::string>(); }};
}

std::vector<Option> build_table() {
    constexpr bool W = true;    // describes the world: refused next to `world`
    constexpr bool N = false;
    std::vector<Option> t;
    // -- Spatial & temporal
    t.push_back(opt_str("aoi", &Config::aoi_slug, Req::No, W, Json(),
                        "Area of interest slug (the name of the run). The caller resolves the catalogue: it sends `bbox`."));
    t.push_back({"bbox", Kind::Custom, Req::No, W, -kInf, kInf, {}, Json(),
                 "Bounding box [W, S, E, N] in EPSG:4326 degrees (four numbers).",
                 [](Config& c, const Json& v) {
                     if (!v.is_array() || v.size() != 4) fail("'bbox' must be an array of four numbers [W, S, E, N]");
                     c.bbox.clear();
                     for (const auto& x : v) {
                         if (!x.is_number()) fail("'bbox' must be an array of four numbers [W, S, E, N]");
                         c.bbox.push_back(x.get<double>());
                     }
                     if (!(c.bbox[0] < c.bbox[2]) || !(c.bbox[1] < c.bbox[3]))
                         fail("'bbox' must have west < east and south < north");
                 }});
    t.push_back(opt_str("crs", &Config::crs, Req::No, N, "EPSG:4326", "Coordinate reference system."));
    t.push_back(opt_int("resolution_m", &Config::resolution_m, Req::No, N, 1, 1e7,
                        static_cast<int64_t>(load_config().ingest.cell_size_hint_m),
                        "Ground cell resolution in metres."));
    t.push_back(opt_enum("scale", &Config::scale_str, N, {"regional", "national", "continental"}, "regional",
                         "AOI scale."));
    t.push_back(opt_int("year", &Config::year, Req::Always, N, 1900, 2200, Json(), "Start year."));
    t.push_back(opt_int("month", &Config::month, Req::Always, N, 1, 12, Json(), "Start month: day 1 reads the env band dated the 1st of this month."));
    t.push_back(opt_int("seed", &Config::seed, Req::No, N, 0, 2147483647.0, 1,
                        "RNG seed; rollout i of an ensemble gets seed + i."));
    t.push_back(opt_int("days", &Config::days, Req::No, N, 1, 731, 30, "Days of the run (1..731)."));
    t.push_back(opt_int("warmup_bands", &Config::warmup_bands, Req::No, N, 0, 731, 0,
                        "Env bands integrated before the start (0 = cold start)."));
    t.push_back(opt_int("threads", &Config::threads, Req::No, N, 0, 4096, 0, "OpenMP threads (0 = auto)."));
    // -- Input data
    t.push_back(opt_file("env", &Config::env_path, Req::Always, N, "Daily env NetCDF (contract v3.0)."));
    t.push_back(opt_file("lc_class_fractions", &Config::lc_artifact_path, Req::No, W,
                         "100 m land-cover artefact (contract habitat 5.0); its contract is validated here."));
    t.push_back(opt_str("output", &Config::output_path, Req::WithoutWorld, N, Json(),
                        "Output state COG path (.tif). Required without `world`."));
    t.push_back(opt_file("hosts", &Config::hosts_path, Req::No, N, "Host density grid (.nc)."));
    t.push_back(opt_file("wind_field", &Config::wind_field_path, Req::No, N, "ERA5 6-hourly wind field (.nc)."));
    t.push_back(opt_file("scenario", &Config::scenario_path, Req::No, W,
                         "Scenario JSON file; its seed and days must equal `seed` and `days`; one rollout."));
    t.push_back(opt_file("swarm_sites", &Config::swarm_sites_path, Req::No, W, "swarm_sites.json: the static field."));
    // -- Seeding
    t.push_back(opt_enum("seeding_mode", &Config::seeding_mode, W,
                         {"random-viable", "uniform", "explicit", "host-weighted"}, "random-viable",
                         "Population initialisation mode."));
    t.push_back(opt_int("seed_adults_per_patch", &Config::seed_adults_per_patch, Req::No, W, 0, 1e9, 30,
                        "UNIFORM: adults per candidate patch."));
    t.push_back(opt_int("seed_immatures_per_patch", &Config::seed_immatures_per_patch, Req::No, W, 0, 1e9, 270,
                        "UNIFORM: immatures per candidate patch."));
    t.push_back(opt_num("host_seeding_radius_km", &Config::host_seeding_radius_km, Req::No, W, 1e-12, kInf, 5.0,
                        "HOST_WEIGHTED: search radius (km)."));
    t.push_back(opt_num("detection_radius_km", &Config::detection_radius_km, Req::No, W, 1e-12, kInf, 5.0,
                        "EXPLICIT: snap distance (km)."));
    t.push_back(opt_int("n_detections", &Config::n_detections, Req::No, W, 0, 1e9, 3,
                        "RANDOM_VIABLE: patches to seed."));
    t.push_back(opt_int("n_adults_per_detection", &Config::n_adults_per_detection, Req::No, W, 0, 1e9, 50,
                        "Adults per detection point."));
    t.push_back(opt_int("n_larvae_per_detection", &Config::n_larvae_per_detection, Req::No, W, 0, 1e9, 30,
                        "Larvae per detection point."));
    t.push_back({"detection_points", Kind::Custom, Req::No, W, -kInf, kInf, {}, Json(),
                 "EXPLICIT: array of [lat, lon] pairs.",
                 [](Config& c, const Json& v) {
                     if (!v.is_array()) fail("'detection_points' must be an array of [lat, lon] pairs");
                     c.detection_points.clear();
                     for (const auto& p : v) {
                         if (!p.is_array() || p.size() != 2 || !p[0].is_number() || !p[1].is_number())
                             fail("'detection_points': each point must be [lat, lon]");
                         DetectionPoint dp;
                         dp.lat = p[0].get<double>();
                         dp.lon = p[1].get<double>();
                         dp.n_adults = 50;    // overwritten by the SeedingConfig defaults
                         dp.n_larvae = 30;
                         c.detection_points.push_back(dp);
                     }
                 }});
    // -- Output & debug
    t.push_back(opt_int("snapshot_every", &Config::snapshot_every, Req::No, N, 0, 1e9, 0,
                        "Intermediate snapshot interval in days (0 = final only)."));
    t.push_back(opt_int("max_population", &Config::max_population, Req::No, N, 0, 9e18, 0,
                        "Operational population guard (0 = off)."));
    t.push_back(opt_bool("debug_population", &Config::debug_population, N, false, "Population diagnostics on stderr."));
    t.push_back(opt_str("emit_cohort_log", &Config::cohort_log_path, Req::No, N, "", "Daily cohort log JSON path."));
    t.push_back(opt_str("gif", &Config::gif_path, Req::No, N, "", "Native GIF path."));
    t.push_back(opt_int("gif_every", &Config::gif_every, Req::No, N, 1, 100000, 1, "One GIF frame every N days."));
    t.push_back(opt_int("gif_fps", &Config::gif_fps, Req::No, N, 1, 120, 6, "GIF frames per second."));
    t.push_back(opt_int("gif_max_width", &Config::gif_max_width, Req::No, N, 1, 8192, 1280, "GIF width in pixels."));
    // -- Behaviour
    t.push_back(opt_enum("heuristic_mode", &Config::heuristic_mode_arg, N, {"approx", "oracle"}, Json(),
                         "Non-human bites: 'oracle' or 'approx' (default: the YAML's)."));
    t.push_back(opt_file("round_model", &Config::round_model_arg, Req::No, N, "Trained model q (JSON)."));
    t.push_back(opt_dir("round_model_dir", &Config::round_model_dir_arg, "Directory with <species>.json models."));
    t.push_back({"mobility", Kind::Bool, Req::No, N, -kInf, kInf, {}, Json(),
                 "Daily human mobility on/off (default: the YAML's).",
                 [](Config& c, const Json& v) { c.mobility = v.get<bool>(); }});
    t.push_back(opt_bool("debug", &Config::debug_files, N, false, "Write the per-day debug Parquet files."));
    // -- Transmission
    t.push_back(opt_bool("enable_transmission", &Config::enable_transmission, N, false, "SEIR-SEI transmission."));
    t.push_back(opt_num("beta_hv", &Config::beta_hv, Req::No, N, -kInf, kInf, Json(), "Human-to-vector probability per bite."));
    t.push_back(opt_num("beta_vh", &Config::beta_vh, Req::No, N, -kInf, kInf, Json(), "Vector-to-human probability per bite."));
    t.push_back(opt_int("human_incubation_days", &Config::human_incubation_days, Req::No, N, 1, 1e6, Json(),
                        "Human incubation (days)."));
    t.push_back(opt_int("human_infectious_days", &Config::human_infectious_days, Req::No, N, 1, 1e6, Json(),
                        "Human infectious duration (days)."));
    t.push_back(opt_int("immunity_duration_days", &Config::immunity_duration_days, Req::No, N, 1, 1e6, Json(),
                        "Temporary immunity duration (days)."));
    t.push_back(opt_bool("enable_immunity", &Config::enable_immunity, N, false, "Temporary human immunity."));
    t.push_back(opt_num("initial_human_prevalence", &Config::initial_human_prevalence, Req::No, W, -kInf, kInf, Json(),
                        "Initial infectious fraction of the people."));
    t.push_back(opt_enum("human_seeding_mode", &Config::human_seeding_mode, W,
                         {"random-viable", "explicit", "uniform-legacy", "none"}, "random-viable",
                         "Human infection seeding mode."));
    t.push_back(opt_int("human_outbreak_day", &Config::human_outbreak_day, Req::No, W, -kInf, kInf, 0, "Outbreak day."));
    t.push_back(opt_int("human_outbreak_foci", &Config::human_outbreak_foci, Req::No, W, -kInf, kInf, 3, "Outbreak foci."));
    t.push_back(opt_num("human_outbreak_cases", &Config::human_outbreak_cases, Req::No, W, -kInf, kInf, 50.0,
                        "Cases per focus."));
    t.push_back(opt_num("human_min_cell_pop", &Config::human_min_cell_pop, Req::No, W, -kInf, kInf, 50.0,
                        "Minimum cell population of a focus."));
    t.push_back(opt_str("human_foci_coords", &Config::human_foci_coords, Req::No, W, "",
                        "Explicit foci 'r1,c1:N1;r2,c2:N2'."));
    t.push_back(opt_num("human_cluster_radius_km", &Config::human_cluster_radius_km, Req::No, W, 0, kInf, 0.0,
                        "Concentrated-outbreak radius (km); 0 = independent foci."));
    t.push_back(opt_num("human_outbreak_min_density", &Config::human_outbreak_min_density, Req::No, W, 0, kInf, 0.0,
                        "Adaptive outbreak trigger (adults per cell)."));
    t.push_back(opt_num("human_cluster_max_core_pop", &Config::human_cluster_max_core_pop, Req::No, W, 0, kInf, 0.0,
                        "Cluster core population cap."));
    t.push_back(opt_num("initial_vector_infected_frac", &Config::initial_vector_infected_frac, Req::No, N, -kInf, kInf,
                        Json(), "Initial infectious fraction of the females."));
    t.push_back(opt_num("transmission_focus_threshold", &Config::transmission_focus_threshold, Req::No, N, -kInf, kInf,
                        Json(), "Prevalence threshold of a focus band."));
    t.push_back(opt_int("transmission_snapshot_every", &Config::transmission_snapshot_every, Req::No, N, -kInf, kInf, 0,
                        "Transmission snapshot interval in days."));
    t.push_back(opt_str("emit_transmission_log", &Config::transmission_log_path, Req::No, N, "",
                        "Daily transmission log JSON path."));
    // -- The inline world (form B): read by `read_world`, not by a setter
    t.push_back({"world", Kind::Custom, Req::No, N, -kInf, kInf, {}, Json(),
                 "Inline world: bbox, slug, z_fixed, pools, aquatic, swarm_sites, adults, people, population_limit.",
                 [](Config&, const Json&) {}});
    return t;
}

const std::vector<Option>& option_table() {
    static const std::vector<Option> table = build_table();
    return table;
}

std::string json_type(const Json& v) {
    if (v.is_boolean()) return "a boolean";
    if (v.is_number_integer()) return "an integer";
    if (v.is_number()) return "a number";
    if (v.is_string()) return "a string";
    if (v.is_array()) return "an array";
    if (v.is_object()) return "an object";
    return "null";
}

void check_type(const Option& o, const Json& v) {
    const std::string k = "'" + o.name + "'";
    switch (o.kind) {
        case Kind::Bool: if (!v.is_boolean()) fail(k + " must be a boolean, got " + json_type(v)); break;
        case Kind::Int:
            if (!v.is_number_integer()) fail(k + " must be an integer, got " + json_type(v) + " " + v.dump());
            break;
        case Kind::Num: if (!v.is_number()) fail(k + " must be a number, got " + json_type(v)); break;
        case Kind::Str: case Kind::File: case Kind::Dir: case Kind::Enum:
            if (!v.is_string()) fail(k + " must be a string, got " + json_type(v));
            break;
        case Kind::Custom: break;
    }
    if (o.kind == Kind::Int || o.kind == Kind::Num) {
        const double x = v.get<double>();
        if (x < o.lo || x > o.hi) {
            std::ostringstream m;
            m << k << " = " << v.dump() << " is out of range [";
            if (o.lo == -kInf) m << "-inf"; else m << o.lo;
            m << ", ";
            if (o.hi == kInf) m << "inf"; else m << o.hi;
            m << "]";
            fail(m.str());
        }
    }
    if (o.kind == Kind::Enum) {
        const std::string s = v.get<std::string>();
        bool ok = false;
        for (const auto& a : o.allowed) ok = ok || a == s;
        if (!ok) {
            std::string list;
            for (const auto& a : o.allowed) list += (list.empty() ? "" : ", ") + ("'" + a + "'");
            fail(k + " = '" + s + "' is not valid (expected one of " + list + ")");
        }
    }
    if (o.kind == Kind::File) {
        const std::string p = v.get<std::string>();
        std::error_code ec;
        if (!std::filesystem::is_regular_file(p, ec)) fail(k + ": file not found: " + p);
    }
    if (o.kind == Kind::Dir) {
        const std::string p = v.get<std::string>();
        std::error_code ec;
        if (!std::filesystem::is_directory(p, ec)) fail(k + ": directory not found: " + p);
    }
}

// ---- The inline world -> the JSON of a scenario file ---------------------------------------------------
// Each entry is checked against its own allow-list, so an unknown key names itself ("world.pools[0].foo").
void world_keys(const Json& o, const std::set<std::string>& allowed, const std::string& where) {
    if (!o.is_object()) fail(where + " must be an object");
    for (auto it = o.begin(); it != o.end(); ++it)
        if (!allowed.count(it.key())) fail(where + "." + it.key() + ": unknown key");
}
double w_num(const Json& o, const char* k, const std::string& where) {
    if (!o.contains(k) || !o.at(k).is_number()) fail(where + "." + k + ": required number");
    return o.at(k).get<double>();
}
int64_t w_int(const Json& o, const char* k, const std::string& where) {
    if (!o.contains(k) || !o.at(k).is_number_integer()) fail(where + "." + k + ": required integer");
    return o.at(k).get<int64_t>();
}
const Json& w_list(const Json& w, const char* k) {
    static const Json empty = Json::array();
    if (!w.contains(k)) return empty;
    if (!w.at(k).is_array()) fail(std::string("world.") + k + " must be an array");
    return w.at(k);
}
std::string upper(std::string s) {
    for (char& c : s) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    return s;
}

Json world_to_scenario_json(const Json& w, const AOI& aoi, int seed, int days) {
    Json js = Json::object();
    js["id"] = aoi.slug;
    js["mode"] = "report";
    js["seed"] = static_cast<uint64_t>(seed);
    js["days"] = days;
    if (w.contains("z_fixed") && !w.at("z_fixed").is_null()) {
        if (!w.at("z_fixed").is_number()) fail("world.z_fixed must be a number or null");
        js["z_fixed"] = w.at("z_fixed");
    }
    Json pools = Json::array();
    int i = 0;
    for (const auto& p : w_list(w, "pools")) {
        const std::string where = "world.pools[" + std::to_string(i) + "]";
        world_keys(p, {"x", "y", "area_m2", "xi", "type"}, where);
        if (!p.contains("type") || !p.at("type").is_string()) fail(where + ".type: required string");
        pools.push_back({{"id", i}, {"x", w_num(p, "x", where)}, {"y", w_num(p, "y", where)},
                         {"area_m2", w_num(p, "area_m2", where)}, {"xi", w_num(p, "xi", where)},
                         {"type", p.at("type")}});
        ++i;
    }
    if (!pools.empty()) js["pools"] = pools;
    Json aquatic = Json::array();
    i = 0;
    for (const auto& a : w_list(w, "aquatic")) {
        const std::string where = "world.aquatic[" + std::to_string(i++) + "]";
        world_keys(a, {"stage", "instar", "development", "count", "pool"}, where);
        if (!a.contains("stage") || !a.at("stage").is_string()) fail(where + ".stage: required string");
        Json e = {{"pool_id", w_int(a, "pool", where)}, {"stage", a.at("stage")}, {"count", w_int(a, "count", where)}};
        if (a.contains("instar")) e["instar"] = a.at("instar");
        if (a.contains("development")) e["development"] = a.at("development");
        aquatic.push_back(e);
    }
    if (!aquatic.empty()) js["aquatic"] = aquatic;
    Json sites = Json::array();
    i = 0;
    for (const auto& s : w_list(w, "swarm_sites")) {
        const std::string where = "world.swarm_sites[" + std::to_string(i) + "]";
        world_keys(s, {"x", "y", "capacity"}, where);
        sites.push_back({{"id", i}, {"x_m", w_num(s, "x", where)}, {"y_m", w_num(s, "y", where)},
                         {"marker_type", "state-api"}, {"capacity", w_int(s, "capacity", where)}});
        ++i;
    }
    if (!sites.empty()) js["swarm_sites"] = sites;
    Json agents = Json::array();
    i = 0;
    for (const auto& a : w_list(w, "adults")) {
        const std::string where = "world.adults[" + std::to_string(i++) + "]";
        world_keys(a, {"x", "y", "lat", "lon", "sex", "state", "age_days", "inseminated", "swarm_site"}, where);
        double x, y;
        if (a.contains("lat") || a.contains("lon")) {
            if (a.contains("x") || a.contains("y")) fail(where + ": give x/y or lat/lon, not both");
            const double lat = w_num(a, "lat", where), lon = w_num(a, "lon", where);
            // Metric convention: the east-west scale uses the cosine of the point's own latitude.
            x = (lon - aoi.west) * kMetresPerDegLat() * std::cos(lat * M_PI / 180.0);
            y = (lat - aoi.south) * kMetresPerDegLat();
        } else {
            x = w_num(a, "x", where);
            y = w_num(a, "y", where);
        }
        if (!a.contains("sex") || !a.at("sex").is_string()) fail(where + ".sex: required 'male' or 'female'");
        const std::string sex = upper(a.at("sex").get<std::string>());
        if (sex != "MALE" && sex != "FEMALE") fail(where + ".sex: must be 'male' or 'female'");
        Json e = {{"x", x}, {"y", y}, {"sex", sex},
                  {"state", a.contains("state") ? a.at("state") : Json("HOST_SEEKING")}};
        if (a.contains("age_days")) e["age_days"] = a.at("age_days");
        if (a.contains("inseminated")) e["inseminated"] = a.at("inseminated");
        if (a.contains("swarm_site")) e["swarm_site_id"] = a.at("swarm_site");
        agents.push_back(e);
    }
    js["agents"] = agents;
    Json humans = Json::array();
    i = 0;
    for (const auto& h : w_list(w, "people")) {
        const std::string where = "world.people[" + std::to_string(i++) + "]";
        world_keys(h, {"x", "y", "state", "timer_days"}, where);
        Json e = {{"x", w_num(h, "x", where)}, {"y", w_num(h, "y", where)}};
        if (h.contains("state")) e["state"] = h.at("state");
        if (h.contains("timer_days")) e["timer"] = h.at("timer_days");
        humans.push_back(e);
    }
    if (!humans.empty()) js["humans"] = humans;
    return js;
}

// Reads `world`: the bbox, the slug, the population limit and the ScenarioSpec.
void read_world(const Json& w, Config& c) {
    world_keys(w, {"bbox", "slug", "z_fixed", "pools", "aquatic", "swarm_sites", "adults", "people",
                   "population_limit"}, "world");
    if (!w.contains("bbox")) fail("world.bbox: required array [W, S, E, N]");
    const Json& b = w.at("bbox");
    if (!b.is_array() || b.size() != 4) fail("world.bbox must be an array of four numbers [W, S, E, N]");
    for (const auto& x : b) if (!x.is_number()) fail("world.bbox must be an array of four numbers [W, S, E, N]");
    c.bbox = {b[0].get<double>(), b[1].get<double>(), b[2].get<double>(), b[3].get<double>()};
    if (!(c.bbox[0] < c.bbox[2]) || !(c.bbox[1] < c.bbox[3])) fail("world.bbox must have west < east and south < north");
    if (w.contains("slug")) {
        if (!w.at("slug").is_string()) fail("world.slug must be a string");
        c.aoi_slug = w.at("slug").get<std::string>();
    } else {
        c.aoi_slug = "state-api";
    }
    if (w.contains("population_limit")) {
        if (!w.at("population_limit").is_number_integer() || w.at("population_limit").get<int64_t>() < 0)
            fail("world.population_limit must be an integer >= 0");
        c.max_population = w.at("population_limit").get<int64_t>();
    }
    AOI aoi;
    aoi.west = c.bbox[0]; aoi.south = c.bbox[1]; aoi.east = c.bbox[2]; aoi.north = c.bbox[3];
    aoi.slug = c.aoi_slug;
    const Json js = world_to_scenario_json(w, aoi, c.seed, c.days);
    try {
        c.world_spec = std::make_shared<const ScenarioSpec>(parse_scenario_spec(js, "world"));
    } catch (const std::runtime_error& e) {
        const std::string m = e.what();
        if (m.find("CAPACITY_EXCEEDED") != std::string::npos) throw;
        fail(m);
    }
    c.has_world = true;
}

}  // namespace

Config::Config() {
    const auto& cfg = load_config();
    resolution_m = static_cast<int>(cfg.ingest.cell_size_hint_m);
    beta_hv = static_cast<float>(cfg.transmission.beta_hv);
    beta_vh = static_cast<float>(cfg.transmission.beta_vh);
    human_incubation_days = cfg.transmission.human_incubation_days;
    human_infectious_days = cfg.transmission.human_infectious_days;
    immunity_duration_days = cfg.transmission.human_immunity_days;
    initial_human_prevalence = cfg.transmission.initial_human_prevalence;
    initial_vector_infected_frac = cfg.transmission.initial_vector_infected_frac;
    transmission_focus_threshold = TransmissionParams{}.focus_threshold;
}

void Config::from_json(const Json& dict, Config& c) {
    if (!dict.is_object()) fail("the configuration must be a dict");
    const auto& table = option_table();
    std::map<std::string, const Option*> by_name;
    for (const auto& o : table) by_name[o.name] = &o;

    for (auto it = dict.begin(); it != dict.end(); ++it)
        if (!by_name.count(it.key())) fail("unknown key '" + it.key() + "'");

    const bool world = dict.contains("world");
    if (world) {
        for (const auto& o : table)
            if (o.describes_world && dict.contains(o.name))
                fail("'world' and '" + o.name + "' are exclusive: the world is defined by one or the other");
        if (!dict.at("world").is_object()) fail("'world' must be an object");
    }

    // Defaults of the table, then the given values (validated by the table).
    for (const auto& o : table) {
        if (!o.def.is_null()) o.set(c, o.def);
    }
    for (const auto& o : table) {              // the given values first: a wrong type is reported before a missing key
        if (o.name == "world" || !dict.contains(o.name)) continue;
        const Json& v = dict.at(o.name);
        if (v.is_null()) fail("'" + o.name + "' is null (leave the key out instead)");
        check_type(o, v);
        o.set(c, v);
    }
    for (const auto& o : table) {
        const bool required = o.req == Req::Always || (o.req == Req::WithoutWorld && !world);
        if (required && !dict.contains(o.name)) fail("missing required key '" + o.name + "'");
    }

    // Coherence between fields.
    if (world) {
        if (dict.contains("max_population") && dict.at("world").contains("population_limit"))
            fail("'max_population' and 'world.population_limit' are exclusive");
        read_world(dict.at("world"), c);
        if (dict.contains("max_population")) c.max_population = dict.at("max_population").get<int64_t>();
    } else {
        if (c.bbox.empty())
            fail("'bbox' is required without 'world': the caller resolves the catalogue and sends the bbox of '" +
                 (c.aoi_slug.empty() ? std::string("the AOI") : c.aoi_slug) + "'");
    }
    if (c.seeding_mode == "explicit" && c.detection_points.empty())
        fail("'seeding_mode' = 'explicit' requires at least one point in 'detection_points'");
    if (c.heuristic_mode_arg == "approx" && c.round_model_arg.empty() && c.round_model_dir_arg.empty()) {
        // the model q may also come from MAL_ROUND_MODEL_DIR: checked when the engine is built
    }
}

std::string describe_options() {
    std::ostringstream o;
    for (const auto& opt : option_table()) {
        o << opt.name << (opt.req == Req::Always ? " (required)" : opt.req == Req::WithoutWorld ? " (required without world)" : "")
          << ": " << opt.doc << "\n";
    }
    return o.str();
}

}  // namespace mal_abm_fast
