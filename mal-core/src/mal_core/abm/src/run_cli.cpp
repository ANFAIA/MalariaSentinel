// SPDX-License-Identifier: MIT
// main.cpp — mal_abm_fast CLI (M-perf / F1.b / F1.c / F1.d thin-slice ABM).
//
// Mirrors `python -m mal_ghana_sim.abm.run`. The CLI takes an AOI (or
// custom bbox), loads the 4-band env COG and the habitat patches gpkg,
// runs the Engine for `--days` days, and writes the 2-band state COG
// and sidecar JSON via `Engine::snapshot()`.
//
// F1.c: with `--n-rollouts N`, the engine is rebuilt N times in this
// process, each with a fresh `Prng` instance seeded at
// `seed_rollout = --seed + i`. Each rollout writes its own
// `state_seed{NNNN}.tif` + `.json` sidecar (the N is the number of
// rollouts, NNNN is the 0-indexed rollout id zero-padded to 4
// digits). The legacy single-rollout invocation (no `--n-rollouts`
// flag) is unchanged: it produces `state.tif` + `state.json` (the
// file name is taken verbatim from `--output`).
//
// Usage:
//   mal_abm_fast run \
//     --aoi ghana --year 2024 --month 6 --seed 1 --days 30 \
//     --env    data/runs/ghana/ghana_regional_2024_06_env.tif \
//     --output data/runs/ghana/ghana_regional_2024_06_seed0001.tif
//
// F1.c multi-rollout:
//   mal_abm_fast run --n-rollouts 3 \
//     --aoi ghana --year 2024 --month 6 --seed 1 --days 30 \
//     --env    data/runs/ghana/ghana_regional_2024_06_env.tif \
//     --output /tmp/rollout/state.tif
//   -> /tmp/rollout/state_seed0000.tif
//      /tmp/rollout/state_seed0001.tif
//      /tmp/rollout/state_seed0002.tif
//      (plus the .json sidecars)
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <regex>

#include <CLI/CLI.hpp>
#include <omp.h>

#include "engine.hpp"
#include "output_contract.hpp"
#include "prng.hpp"
#include "seeding.hpp"
#include "viz.hpp"
#include "viz_tx.hpp"
#include "wire.hpp"
#include "transmission.hpp"
#include "transmission_output.hpp"
#include "transmission_debug_log.hpp"
#include "debug_parquet_writer.hpp"
#include "mal_abm_fast/run_cli.hpp"

namespace {

// Minimal in-repo slug registry (mirrors scripts/build_env.py and
// `mal_ghana_sim.abm.run._DEFAULT_REGISTRY`). Only "ghana" is
// registered; custom bboxes use --bbox "W,S,E,N".
mal_abm_fast::AOI resolve_aoi(const std::string& aoi_slug,
                              const std::string& bbox_str,
                              const std::string& crs,
                              int resolution_m,
                              const std::string& scale) {
    mal_abm_fast::AOI aoi;
    if (!bbox_str.empty()) {
        // Parse "W,S,E,N" — sscanf handles the float conversion.
        const int n = std::sscanf(
            bbox_str.c_str(), "%lf,%lf,%lf,%lf",
            &aoi.west, &aoi.south, &aoi.east, &aoi.north);
        if (n != 4) {
            throw CLI::ValidationError(
                "--bbox must be 4 floats 'W,S,E,N'");
        }
        aoi.slug = aoi_slug.empty() ? "custom" : aoi_slug;
    } else if (aoi_slug == "ghana") {
        // resolution_m/scale keep their YAML-bound member defaults here;
        // the caller overwrites both right after this block.
        aoi = mal_abm_fast::AOI{-3.5, 4.5, 1.5, 11.5, "EPSG:4326", "ghana"};
    } else if (!aoi_slug.empty()) {
        throw CLI::ValidationError(
            "unknown --aoi slug '" + aoi_slug +
            "'; use --bbox for a custom region");
    } else {
        throw CLI::ValidationError(
            "either --aoi or --bbox is required");
    }
    aoi.crs          = crs;
    aoi.resolution_m = resolution_m;
    aoi.scale        = scale;
    return aoi;
}

// F1.c: build the per-rollout output path. The base `output_path`
// is the user-supplied `--output` value (e.g. `state.tif` or
// `/tmp/rollout/state.tif`). The rollout's filename replaces the
// leaf with `state_seed{NNNN}.tif` where NNNN is the 0-indexed
// rollout id zero-padded to 4 digits.
//
// If `rollout_index == 0 && n_rollouts == 1` (the legacy single
// rollout case), the file name is returned verbatim. This keeps
// the F1.b CLI output identical: a single-rollout invocation with
// `--output state.tif` writes `state.tif`, not
// `state_seed0000.tif`. The v1.1 sidecar will still carry
// `n_rollouts=1` and `rollout_index=0` so downstream consumers
// can detect the new fields.
//
// Path safety: this function rejects (a) empty paths, (b) paths
// with a trailing separator (the user probably meant a directory
// not a file), and (c) paths whose parent contains `..` traversal
// segments. It does NOT enforce that the path is within the
// current working directory (callers are allowed to write to
// absolute paths like /tmp/foo.tif). The point is to catch
// obvious footguns, not to be a general sandbox.
std::string rollout_output_path(const std::string& output_path,
                                int rollout_index,
                                int n_rollouts) {
    if (output_path.empty()) {
        throw std::runtime_error(
            "rollout_output_path: --output is empty");
    }
    const std::filesystem::path p(output_path);
    if (p.has_parent_path()) {
        for (const auto& seg : p.parent_path()) {
            if (seg == "..") {
                throw std::runtime_error(
                    "rollout_output_path: --output contains '..' "
                    "traversal segment: " + output_path);
            }
        }
    }
    if (n_rollouts == 1 && rollout_index == 0) {
        return output_path;
    }
    const std::filesystem::path parent = p.has_parent_path()
        ? p.parent_path() : std::filesystem::path{};
    const std::string stem = p.stem().string();
    const std::string ext  = p.has_extension() ? p.extension().string() : ".tif";
    std::ostringstream name;
    name << stem << "_seed" << std::setw(4) << std::setfill('0')
         << rollout_index << ext;
    return (parent / name.str()).string();
}

std::string rollout_transmission_log_path(const std::string& requested,
                                          int rollout_index,
                                          int n_rollouts) {
    if (requested.empty()) return {};
    if (n_rollouts == 1 && rollout_index == 0) return requested;
    const std::filesystem::path tp(requested);
    const std::filesystem::path parent = tp.has_parent_path()
        ? tp.parent_path() : std::filesystem::path{};
    const std::string ext = tp.has_extension()
        ? tp.extension().string() : ".json";
    std::ostringstream name;
    name << "transmission_seed" << std::setw(4) << std::setfill('0')
         << rollout_index << ext;
    return (parent / name.str()).string();
}

// Build the per-day intermediate snapshot path.
// Given output_path = "/tmp/rollout/state.tif" and day=5,
// returns "/tmp/rollout/state_day005.tif"
//
// If the output path doesn't end in .tif, append ".tif".
std::string rollout_day_path(const std::string& output_path, int day) {
    if (output_path.empty()) {
        throw std::runtime_error("rollout_day_path: output path is empty");
    }
    const std::filesystem::path p(output_path);
    const std::filesystem::path parent = p.has_parent_path()
        ? p.parent_path() : std::filesystem::path{};
    std::string stem = p.stem().string();
    std::string ext = p.has_extension() ? p.extension().string() : ".tif";
    std::ostringstream name;
    name << stem << "_day" << std::setw(3) << std::setfill('0') << day << ext;
    return (parent / name.str()).string();
}

// Build the per-rollout transmission output path.
std::string rollout_transmission_output_path(const std::string& output_path,
                                            int rollout_index,
                                            int n_rollouts) {
    if (output_path.empty()) {
        throw std::runtime_error("rollout_transmission_output_path: output path is empty");
    }
    const std::filesystem::path p(output_path);
    const std::filesystem::path parent = p.has_parent_path()
        ? p.parent_path() : std::filesystem::path{};
    std::string stem = p.stem().string();
    const std::string ext = p.has_extension() ? p.extension().string() : ".tif";

    const size_t state_pos = stem.find("state");
    if (state_pos != std::string::npos) {
        stem.replace(state_pos, 5, "transmission");
    } else {
        stem += "_transmission";
    }

    std::ostringstream name;
    if (n_rollouts == 1 && rollout_index == 0) {
        name << stem << ext;
    } else {
        name << stem << "_seed" << std::setw(4) << std::setfill('0')
             << rollout_index << ext;
    }
    return (parent / name.str()).string();
}

// Build the per-day intermediate transmission snapshot path.
std::string rollout_transmission_day_path(const std::string& rollout_trans_path, int day) {
    if (rollout_trans_path.empty()) {
        throw std::runtime_error("rollout_transmission_day_path: path is empty");
    }
    const std::filesystem::path p(rollout_trans_path);
    const std::filesystem::path parent = p.has_parent_path()
        ? p.parent_path() : std::filesystem::path{};
    std::string stem = p.stem().string();
    const std::string ext = p.has_extension() ? p.extension().string() : ".tif";
    std::ostringstream name;
    name << stem << "_day" << std::setw(3) << std::setfill('0') << day << ext;
    return (parent / name.str()).string();
}

// Build the per-rollout GIF path (plan 04 §2.5): with n_rollouts > 1 the
// rollout id is inserted as `_seedNNNN` before the `.gif` extension.
// Naming rule for multi-rollout GIFs (D10). The default artifact name is
// `<aoi>_abm_seed{NNNN}.gif`, so appending a second suffix produced
// `..._seed0042_seed0001.gif`. If the stem already ends with `_seed` plus
// four digits, rollout 0 keeps that suffix verbatim and rollout i replaces
// the number with the rollout's own seed (`--seed + i`, the value the engine
// is actually seeded with); otherwise the `_seed{index}` suffix is appended
// exactly as the state COGs do.
std::string rollout_gif_path(const std::string& requested,
                             int rollout_index,
                             int n_rollouts) {
    if (requested.empty()) return {};
    if (n_rollouts == 1 && rollout_index == 0) return requested;
    const std::filesystem::path p(requested);
    const std::filesystem::path parent = p.has_parent_path()
        ? p.parent_path() : std::filesystem::path{};
    std::string stem = p.stem().string();
    const std::string ext = p.has_extension() ? p.extension().string() : ".gif";
    static const std::regex kTrailingSeed("^(.*)_seed([0-9]{4})$");
    std::smatch m;
    std::ostringstream name;
    if (std::regex_match(stem, m, kTrailingSeed)) {
        const int base_seed = std::stoi(m[2].str());
        const int seed_rollout = base_seed + rollout_index;
        name << m[1].str() << "_seed" << std::setw(4)
             << std::setfill('0') << seed_rollout << ext;
    } else {
        name << stem << "_seed" << std::setw(4) << std::setfill('0')
             << rollout_index << ext;
    }
    return (parent / name.str()).string();
}

// Build the structured debug-log sibling of the transmission GIF:
// `<transmission-gif-stem>_debug.jsonl`.
std::string rollout_transmission_debug_log_path(
    const std::string& transmission_gif_path) {
    if (transmission_gif_path.empty()) return {};
    const std::filesystem::path p(transmission_gif_path);
    const std::string stem = p.stem().string() + "_debug.jsonl";
    return p.has_parent_path() ? (p.parent_path() / stem).string() : stem;
}

// Swarm-site field file of one rollout, beside --output. Rollout 0 keeps the
// legacy `swarm_sites.json`; rollout i > 0 follows the `_seedNNNN` convention of
// the other per-rollout files, with the rollout index as the suffix.
std::string rollout_swarm_sites_path(const std::filesystem::path& out_dir,
                                     int rollout_index) {
    if (rollout_index == 0) return (out_dir / "swarm_sites.json").string();
    std::ostringstream name;
    name << "swarm_sites_seed" << std::setw(4) << std::setfill('0')
         << rollout_index << ".json";
    return (out_dir / name.str()).string();
}

// Build the per-rollout TRANSMISSION GIF path (plan 05 §1.3). This GIF is
// produced AUTOMATICALLY on any run with transmission enabled (no new flag),
// so it cannot depend on `--gif`. Base: the map-1 GIF's directory + stem
// when `--gif` is present (the two artifacts then sit side by side with the
// same rollout seed); else the `--output` stem. Result:
// `<stem>_transmission.gif`, honouring the same `_seedNNNN` multi-rollout
// convention as the state COGs and map 1.
std::string rollout_transmission_gif_path(const std::string& gif_path,
                                          const std::string& output_path,
                                          int rollout_index,
                                          int n_rollouts) {
    if (!gif_path.empty()) {
        const std::filesystem::path p(
            rollout_gif_path(gif_path, rollout_index, n_rollouts));
        const std::string stem = p.stem().string() + "_transmission";
        const std::filesystem::path name(stem + ".gif");
        return p.has_parent_path() ? (p.parent_path() / name).string()
                                   : name.string();
    }
    if (output_path.empty()) return {};
    const std::filesystem::path p(output_path);
    const std::string stem = p.stem().string() + "_transmission";
    std::ostringstream name;
    if (n_rollouts == 1 && rollout_index == 0) {
        name << stem << ".gif";
    } else {
        name << stem << "_seed" << std::setw(4) << std::setfill('0')
             << rollout_index << ".gif";
    }
    return p.has_parent_path() ? (p.parent_path() / name.str()).string()
                               : name.str();
}

// Parse a "lat1,lon1;lat2,lon2;..." string into a list of
// DetectionPoint. The default per-point adult / larva counts are
// taken from the supplied SeedingConfig so the user can override
// them on a per-point basis in a future version (today the
// per-point fields are ignored — see the implementation).
std::vector<mal_abm_fast::DetectionPoint> parse_detection_points(
    const std::string& csv_str) {
    std::vector<mal_abm_fast::DetectionPoint> out;
    if (csv_str.empty()) return out;
    std::stringstream ss(csv_str);
    std::string pair_str;
    while (std::getline(ss, pair_str, ';')) {
        if (pair_str.empty()) continue;
        // Allow either "lat,lon" or "lon,lat" via the
        // --detection-points-fmt flag (default: "lat,lon").
        // For now we only support the documented "lat,lon" form.
        double lat = 0.0, lon = 0.0;
        const int n = std::sscanf(pair_str.c_str(), "%lf,%lf", &lat, &lon);
        if (n != 2) {
            throw CLI::ValidationError(
                "--detection-points: each point must be 'lat,lon' "
                "(got '" + pair_str + "')");
        }
        mal_abm_fast::DetectionPoint dp;
        dp.lat = lat;
        dp.lon = lon;
        dp.n_adults = 50;  // overwritten by SeedingConfig defaults below
        dp.n_larvae = 30;
        out.push_back(dp);
    }
    return out;
}

}  // namespace

// A failure of the run: the command line exits; under a hook (the state API) it is thrown.
[[noreturn]] static void fail_run(mal_abm_fast::RunHook* hook) {
    if (hook) throw mal_abm_fast::RunFailed{EXIT_FAILURE};
    std::exit(EXIT_FAILURE);
}

namespace {

/// The state of one command-line run (stage 5.1 of the state-API plan): what `build_config` reads
/// from the command line and the input data, and what the rollouts of `run_cli` then use. The caller
/// keeps it alive for the whole run; it is never copied.
struct RunConfig {
    std::string aoi_slug;
    std::string bbox_str;
    std::string crs         = "EPSG:4326";
    int         resolution_m = static_cast<int>(
        mal_abm_fast::load_config().ingest.cell_size_hint_m);
    std::string scale_str   = "regional";
    int         year        = 2024;
    int         month       = 6;
    int         seed        = 1;
    std::string scenario_path;   // --scenario <file.json> (plan 13.2)
    std::string swarm_sites_path;   // --swarm-sites <swarm_sites.json> (plan §8.2, Paso 8)
    int         days        = 30;
    int         warmup_bands = 0;
    int         n_rollouts  = 1;
    int         snapshot_every = 0;
    int64_t     max_population = 0;
    int         threads = 0;
    std::string env_path;
    std::string output_path;
    std::string lc_artifact_path;   // pool route

    std::string seeding_mode = "random-viable";
    double      detection_radius_km = 5.0;
    int         n_detections = 3;
    int         n_adults_per_detection = 50;
    int         n_larvae_per_detection = 30;
    std::string detection_points_str;
    int32_t     seed_adults_per_patch = 30;      // UNIFORM mode
    int32_t     seed_immatures_per_patch = 270;  // UNIFORM mode
    double      host_seeding_radius_km = 5.0;    // HOST_WEIGHTED mode

    // Host data (optional; if not provided, no host-seeking).
    std::string hosts_path;

    // Wind field (optional; M7.6 windborne migration).
    std::string wind_field_path;

    bool debug_population = false;
    std::string cohort_log_path;

    // Native GIF (plan 04): rendered in-process from live engine state.
    std::string gif_path;
    int gif_every     = 1;
    int gif_fps       = 6;
    int gif_max_width = 1280;

    // Transmission (M7.4/M7.4.1 SEIR-SEI). Model values come from
    // model_constants.yaml (transmission:); the CLI only overrides them.
    bool   enable_transmission          = false;
    bool   debug_files                  = false;   // --debug (Paso 2b)
    std::string heuristic_mode_arg;                // --heuristic-mode ("" = the YAML's)
    std::string round_model_arg;                   // --round-model (a trained q, JSON)
    std::string round_model_dir_arg;               // --round-model-dir (<dir>/<species>.json)
    float  beta_hv = static_cast<float>(mal_abm_fast::load_config().transmission.beta_hv);
    float  beta_vh = static_cast<float>(mal_abm_fast::load_config().transmission.beta_vh);
    int    human_incubation_days = mal_abm_fast::load_config().transmission.human_incubation_days;
    int    human_infectious_days = mal_abm_fast::load_config().transmission.human_infectious_days;
    int    immunity_duration_days = mal_abm_fast::load_config().transmission.human_immunity_days;
    bool   enable_immunity              = false;
    double initial_human_prevalence =
        mal_abm_fast::load_config().transmission.initial_human_prevalence;
    double initial_vector_infected_frac =
        mal_abm_fast::load_config().transmission.initial_vector_infected_frac;
    std::string human_seeding_mode      = "random-viable";
    int    human_outbreak_day           = 0;
    int    human_outbreak_foci          = 3;
    double human_outbreak_cases         = 50.0;
    double human_min_cell_pop           = 50.0;
    double human_cluster_radius_km      = 0.0;
    float  human_outbreak_min_density   = 0.0f;
    double human_cluster_max_core_pop   = 0.0;
    std::string human_foci_coords       = "";
    float  transmission_focus_threshold =
        mal_abm_fast::TransmissionParams{}.focus_threshold;
    int    transmission_snapshot_every  = 0;
    std::string transmission_log_path;

    // ─── Settled by build_config: the objects and values the rollouts share ──
    mal_abm_fast::SeedingConfig seeding_config;
    mal_abm_fast::AOI aoi;
    mal_abm_fast::TransmissionParams transmission_params;
    std::vector<std::string> rollout_swarm_path;
    std::vector<mal_abm_fast::SwarmFieldRecipe> rollout_swarm_recipe;
    std::chrono::sys_days start_date;
    std::shared_ptr<mal_abm_fast::ClimateEngine> shared_climate;
    int run_index = 0;
    int rollout_threads = 1;
    int flight_threads = 1;
};

}  // namespace

// (A) + (B) of the command line: parse and validate the options, then load the data and build the
// objects the rollouts share. Fills `c`; returns false when the run ends here with `exit_code`.
static bool build_config(int argc, char** argv, mal_abm_fast::RunHook* hook, RunConfig& c, int& exit_code) {
    auto& aoi_slug = c.aoi_slug;
    auto& bbox_str = c.bbox_str;
    auto& crs = c.crs;
    auto& resolution_m = c.resolution_m;
    auto& scale_str = c.scale_str;
    auto& year = c.year;
    auto& month = c.month;
    auto& seed = c.seed;
    auto& scenario_path = c.scenario_path;
    auto& swarm_sites_path = c.swarm_sites_path;
    auto& days = c.days;
    auto& warmup_bands = c.warmup_bands;
    auto& n_rollouts = c.n_rollouts;
    auto& snapshot_every = c.snapshot_every;
    auto& max_population = c.max_population;
    auto& threads = c.threads;
    auto& env_path = c.env_path;
    auto& output_path = c.output_path;
    auto& lc_artifact_path = c.lc_artifact_path;
    auto& seeding_mode = c.seeding_mode;
    auto& detection_radius_km = c.detection_radius_km;
    auto& n_detections = c.n_detections;
    auto& n_adults_per_detection = c.n_adults_per_detection;
    auto& n_larvae_per_detection = c.n_larvae_per_detection;
    auto& detection_points_str = c.detection_points_str;
    auto& seed_adults_per_patch = c.seed_adults_per_patch;
    auto& seed_immatures_per_patch = c.seed_immatures_per_patch;
    auto& host_seeding_radius_km = c.host_seeding_radius_km;
    auto& hosts_path = c.hosts_path;
    auto& wind_field_path = c.wind_field_path;
    auto& debug_population = c.debug_population;
    auto& cohort_log_path = c.cohort_log_path;
    auto& gif_path = c.gif_path;
    auto& gif_every = c.gif_every;
    auto& gif_fps = c.gif_fps;
    auto& gif_max_width = c.gif_max_width;
    auto& enable_transmission = c.enable_transmission;
    auto& debug_files = c.debug_files;
    auto& heuristic_mode_arg = c.heuristic_mode_arg;
    auto& round_model_arg = c.round_model_arg;
    auto& round_model_dir_arg = c.round_model_dir_arg;
    auto& beta_hv = c.beta_hv;
    auto& beta_vh = c.beta_vh;
    auto& human_incubation_days = c.human_incubation_days;
    auto& human_infectious_days = c.human_infectious_days;
    auto& immunity_duration_days = c.immunity_duration_days;
    auto& enable_immunity = c.enable_immunity;
    auto& initial_human_prevalence = c.initial_human_prevalence;
    auto& initial_vector_infected_frac = c.initial_vector_infected_frac;
    auto& human_seeding_mode = c.human_seeding_mode;
    auto& human_outbreak_day = c.human_outbreak_day;
    auto& human_outbreak_foci = c.human_outbreak_foci;
    auto& human_outbreak_cases = c.human_outbreak_cases;
    auto& human_min_cell_pop = c.human_min_cell_pop;
    auto& human_cluster_radius_km = c.human_cluster_radius_km;
    auto& human_outbreak_min_density = c.human_outbreak_min_density;
    auto& human_cluster_max_core_pop = c.human_cluster_max_core_pop;
    auto& human_foci_coords = c.human_foci_coords;
    auto& transmission_focus_threshold = c.transmission_focus_threshold;
    auto& transmission_snapshot_every = c.transmission_snapshot_every;
    auto& transmission_log_path = c.transmission_log_path;
    auto& seeding_config = c.seeding_config;
    auto& aoi = c.aoi;
    auto& transmission_params = c.transmission_params;
    auto& rollout_swarm_path = c.rollout_swarm_path;
    auto& rollout_swarm_recipe = c.rollout_swarm_recipe;
    auto& start_date = c.start_date;
    auto& shared_climate = c.shared_climate;
    auto& run_index = c.run_index;
    auto& rollout_threads = c.rollout_threads;
    auto& flight_threads = c.flight_threads;

    CLI::App app;
    app.description(R"mal(
mal_abm_fast — Mosquito ABM for malaria transmission modelling

An agent-based model (ABM) simulating Anopheles gambiae population dynamics,
dispersal, and transmission potential. The engine is written in C++20 with
OpenMP parallelism for multi-rollout execution.

ARCHITECTURE
  Engine
    ├── ClimateEngine      — daily temperature + rainfall, habitat statics
    ├── PoolWorld         — breeding pools from the 100 m artefact (registry, search index)
    ├── HostLandscape       — human/livestock density grids (optional)
    ├── CoordinatorModel   — pool water state, state aggregation
    └── MosquitoSubmodel   — population lifecycle
          ├── AquaticCohortBank  — egg → larva → pupa development
          ├── GonotrophicCycle   — female biting/oviposition state machine
          ├── host_cascade       — perception cascade and flight of the female
          └── MosquitoSoA       — 17 parallel vectors (SoA layout)

DAILY SIMULATION LOOP (Engine::step)
  1. coord_->set_climate_day(day)      — select today's climate slice
  2. coord_->update_habitat_day()      — pluvial z advance; per-cell S and K
  3. coord_->to_dataframe()            — build PatchState vector (candidate
                                        cell union from potential floor)
  4. sub_->advance_day()               — the 5-step mosquito lifecycle:
       a. AquaticCohortBank::advance_day()
          — thermal development (Briere-1 / Quadratic per stage)
          — Beverton-Holt density-dependent larval mortality
          — desiccation on inactive patches (grace + daily rate)
          — stage promotion: EGG→L1→L2→L3→L4→Pupa
       b. collect_emergence()          — pupa → new adults (TENERAL)
       c. Gonotrophic cycle (females)
          — TENERAL → HOST_SEEKING → BLOOD_FEED → GRAVID → OVIPOSITING
          — host-seeking: perception cascade towards individual people
       d. adult_dispersal()            — windborne migration only
       e. adult_mortality()            — Lardeux thermo-dependent model
  5. divergence check                  — population bounds
  6. advance date by 1 day

OUTPUT
  State COG (.tif): 1 band (contract 5.0 — raw adult counts per cell)
    Band 1 — adult_cell_count (adults at their current position)
  Sidecar JSON: metadata, rollout info, contract version
)mal");
    app.set_version_flag("--version", "0.1.0");

    // --run subcommand
    auto* run = app.add_subcommand("run", "Run the ABM simulation");


    // ─── Spatial & Temporal ──────────────────────────────────────────────
    run->add_option("--aoi", aoi_slug,
                    "Area of Interest slug. Built-in: 'ghana'. "
                    "Use --bbox for custom regions.")
        ->group("Spatial & Temporal");
    run->add_option("--bbox", bbox_str,
                    "Custom bounding box 'W,S,E,N' in EPSG:4326 degrees. "
                    "Overrides --aoi. Example: '-3.5,4.5,1.5,11.5'")
        ->group("Spatial & Temporal");
    run->add_option("--crs", crs,
                    "Coordinate Reference System (default 'EPSG:4326').")
        ->group("Spatial & Temporal");
    run->add_option("--resolution-m", resolution_m,
                    "Ground cell resolution in metres "
                    "(default from model_constants.yaml). "
                    "Controls patch density: smaller = more patches.")
        ->group("Spatial & Temporal");
    run->add_option("--scale", scale_str,
                    "AOI scale: 'regional' | 'national' | 'continental'.")
        ->group("Spatial & Temporal");
    run->add_option("--year", year, "Start year (1st day of run).")
        ->required()
        ->group("Spatial & Temporal");
    run->add_option("--month", month, "Start month (1..12).")
        ->required()
        ->check(CLI::Range(1, 12))
        ->group("Spatial & Temporal");
    run->add_option("--seed", seed, "RNG seed (default 1). "
                    "Each rollout gets seed+i.")
        ->default_val(1)
        ->group("Spatial & Temporal");
    run->add_option("--days", days, "One continuous simulation (1..731 days; 2024+2025 = 731).")
        ->default_val(30)
        ->check(CLI::Range(1, 731))
        ->group("Spatial & Temporal");
    run->add_option("--warmup-bands", warmup_bands,
                    "Warm-up: integrate the pluvial state causally over "
                    "this many env-NC bands before the simulation start "
                    "(band index --warmup-bands becomes the start day). "
                    "Default 0 = cold start (legacy band-0 semantics).")
        ->default_val(0)
        ->check(CLI::Range(0, 731))
        ->group("Spatial & Temporal");
    run->add_option("--n-rollouts", n_rollouts,
                    "Parallel rollouts (1+). Each gets fresh PRNG seeded "
                    "at seed+i; outputs: <stem>_seed{NNNN}.tif.")
        ->default_val(1)
        ->check(CLI::PositiveNumber)
        ->group("Spatial & Temporal");
    run->add_option("--threads", threads,
                    "OpenMP threads for parallel rollouts (0=auto).")
        ->default_val(0)
        ->check(CLI::NonNegativeNumber)
        ->group("Spatial & Temporal");

    // ─── Input Data ──────────────────────────────────────────────────────
    run->add_option("--env", env_path,
                    "Daily env NC: rainfall + air_temp_c; static habitat planes "
                    "(jrc_persistent, lc_built, lc_wetland, lc_open_plus_water, "
                    "lc_crop) per contract v3.0.")
        ->required()
        ->group("Input Data");
    run->add_option("--lc-class-fractions", lc_artifact_path,
                    "100 m land-cover class-count artefact (contract habitat 5.0). "
                    "Read only with the pool route: the pool registry is "
                    "generated from it (a scenario with explicit pools needs none).")
        ->check(CLI::ExistingFile)
        ->group("Input Data");
    run->add_option("--output", output_path,
                    "Output state COG path (.tif). When --n-rollouts > 1, "
                    "leaf is rewritten to <stem>_seed{NNNN}.tif.")
        ->required()
        ->group("Input Data");
    run->add_option("--hosts", hosts_path,
                    "Host density grid (.nc). Enables host-seeking model "
                    "with human/cattle/goat/sheep/wildlife density per cell.")
        ->group("Input Data");
    run->add_option("--wind-field", wind_field_path,
                    "ERA5 6-hourly wind field NetCDF (u100, v100). Enables "
                    "windborne long-range migration with night-only flight "
                    "(18-06h) during monsoon/Harmattan season (M7.6).")
        ->group("Input Data");

    // ─── Scenario (plan 13.2) ────────────────────────────────────────────
    run->add_option("--scenario", scenario_path,
                    "Scenario JSON: individuals at metric AOI positions. "
                    "Forces SCENARIO seeding, human seeding 'none' and "
                    "initial human prevalence 0. Its seed and days must equal "
                    "--seed and --days; requires --n-rollouts 1.");

    run->add_option("--swarm-sites", swarm_sites_path,
                    "swarm_sites.json: the static swarm-site field (a JSON list of "
                    "{id, x_m, y_m, marker_type} in projected metres of the AOI; "
                    "manifest key 'swarm_sites'). Without it the field is generated "
                    "from mating.swarm_markers_per_km2 with a seed derived from --seed "
                    "and written to swarm_sites.json beside --output.");

    // ─── Seeding ─────────────────────────────────────────────────────────
    run->add_option("--seeding-mode", seeding_mode,
                    "Population initialisation mode:\n"
                    "  random-viable (default) — N random viable patches, "
                    "each seeded with adults + larvae\n"
                    "  uniform — fixed adult/immature counts in every "
                    "candidate patch (via --seed-adults-per-patch / "
                    "--seed-immatures-per-patch)\n"
                    "  explicit — user lat/lon points snapped to nearest "
                    "habitat patch\n"
                    "  host-weighted — N viable patches sampled in "
                    "proportion to nearby host abundance weighted by the "
                    "species' host preferences (requires --hosts)")
        ->default_val("random-viable")
        ->group("Seeding");
    run->add_option("--seed-adults-per-patch", seed_adults_per_patch,
                    "UNIFORM mode: adult females+males seeded in every "
                    "candidate patch (explicit count, independent of "
                    "any capacity). Default 30 reproduces the retired "
                    "capacity-fraction seeding mix (10% adults).")
        ->default_val(30)
        ->check(CLI::NonNegativeNumber)
        ->group("Seeding");
    run->add_option("--seed-immatures-per-patch", seed_immatures_per_patch,
                    "UNIFORM mode: immatures (eggs+larvae+pupae, "
                    "age-structured) seeded in every candidate patch. "
                    "Default 270 reproduces the retired "
                    "capacity-fraction seeding mix (90% immatures).")
        ->default_val(270)
        ->check(CLI::NonNegativeNumber)
        ->group("Seeding");
    run->add_option("--host-seeding-radius-km", host_seeding_radius_km,
                    "HOST_WEIGHTED mode: search radius (km) around each "
                    "viable patch for host cells when computing its seed "
                    "weight.")
        ->default_val(5.0)
        ->check(CLI::PositiveNumber)
        ->group("Seeding");
    run->add_option("--detection-radius-km", detection_radius_km,
                    "Max snap distance (km) from explicit point to "
                    "nearest patch. EXPLICIT mode only.")
        ->default_val(5.0)
        ->check(CLI::PositiveNumber)
        ->group("Seeding");
    run->add_option("--n-detections", n_detections,
                    "Number of random viable patches to seed. "
                    "RANDOM_VIABLE mode only.")
        ->default_val(3)
        ->check(CLI::NonNegativeNumber)
        ->group("Seeding");
    run->add_option("--n-adults-per-detection", n_adults_per_detection,
                    "Adult mosquitoes per detection point. "
                    "RANDOM_VIABLE / EXPLICIT modes.")
        ->default_val(50)
        ->check(CLI::NonNegativeNumber)
        ->group("Seeding");
    run->add_option("--n-larvae-per-detection", n_larvae_per_detection,
                    "Larvae per detection point. "
                    "RANDOM_VIABLE / EXPLICIT modes.")
        ->default_val(30)
        ->check(CLI::NonNegativeNumber)
        ->group("Seeding");
    run->add_option("--detection-points", detection_points_str,
                    "Explicit detection points: 'lat,lon;lat,lon;...'. "
                    "Example: '5.6,-0.2;9.4,-0.8'. EXPLICIT mode only.")
        ->group("Seeding");

    // ─── Output & Debug ──────────────────────────────────────────────────
    run->add_option("--snapshot-every", snapshot_every,
                    "Intermediate snapshot interval in days (0 = final "
                    "only). Intermediate files: <stem>_dayNNN.tif.")
        ->default_val(0)
        ->check(CLI::NonNegativeNumber)
        ->group("Output & Debug");
    run->add_option("--max-population", max_population,
                    "Operational population guard (0 = disabled). If the "
                    "total adult count exceeds this value the run aborts "
                    "with an error. Numerical sanity check, not a "
                    "biological capacity.")
        ->default_val(0)
        ->check(CLI::NonNegativeNumber)
        ->group("Output & Debug");
    run->add_flag("--debug-population", debug_population,
                  "Stderr diagnostics: daily n_alive, n_adults, n_larvae, "
                  "Lardeux p_d, births/deaths/maturation. "
                  "Rate-limited: daily for first 10 days, then every 5.")
        ->group("Output & Debug");
    run->add_option("--emit-cohort-log", cohort_log_path,
                    "Path for daily cohort log JSON. Fields: day, n_alive, "
                    "n_adults, n_larvae, n_births, n_deaths, n_maturation, "
                    "eip_frac.")
        ->default_val("")
        ->group("Output & Debug");
    run->add_option("--gif", gif_path,
                    "Render a native in-process GIF of the run to this path. "
                    "One frame per simulated day by default; the renderer "
                    "never aborts the simulation.")
        ->default_val("")
        ->group("Output & Debug");
    run->add_option("--gif-every", gif_every,
                    "Emit one GIF frame every N simulated days (default 1).")
        ->default_val(1)
        ->check(CLI::Range(1, 100000))
        ->group("Output & Debug");
    run->add_option("--gif-fps", gif_fps,
                    "GIF playback rate in frames per second (default 6).")
        ->default_val(6)
        ->check(CLI::Range(1, 120))
        ->group("Output & Debug");
    run->add_option("--gif-max-width", gif_max_width,
                    "GIF canvas width in pixels, clamped to [640, 2048] "
                    "(default 1280; height = 0.60 × width).")
        ->default_val(1280)
        ->check(CLI::Range(1, 8192))
        ->group("Output & Debug");

    // ─── Transmission (SEIR-SEI) ─────────────────────────────────────────
    run->add_option("--heuristic-mode", heuristic_mode_arg,
                    "Phase 1 of the non-human bites (plan "
                    "individualization-calibracion-picaduras): 'oracle' lets the "
                    "full perception cascade decide the human round and records the "
                    "reference truth (expensive: calibration only); 'approx' uses "
                    "the trained model q of the calibration package (needs "
                    "--round-model or --round-model-dir; refused without one). "
                    "Default: host_seeking.heuristic_mode of the YAML. The mode is "
                    "recorded in <stem>_run_manifest.json.")
        ->check(CLI::IsMember({"approx", "oracle"}))
        ->group("Output & Debug");
    run->add_option("--round-model", round_model_arg,
                    "Trained model q (JSON written by mal_core.abm.calibration.q_package). "
                    "Refused unless it was trained for this run's species and cascade.")
        ->group("Output & Debug");
    run->add_option("--round-model-dir", round_model_dir_arg,
                    "Directory holding one trained model per species, <dir>/<species>.json "
                    "(used when --round-model is not given). Env fallback: MAL_ROUND_MODEL_DIR.")
        ->group("Output & Debug");
    run->add_flag("--debug", debug_files,
                  "Write the per-day debug Parquet files next to the output "
                  "(<stem>_agents, _humans [E/I/R only], _bites, _mating). "
                  "Independent of --scenario and of the GIF; the size is yours.")
        ->group("Output & Debug");
    run->add_flag("--enable-transmission", enable_transmission,
                  "Enable spatial SEIR-SEI malaria transmission model.")
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--beta-hv", beta_hv,
                    "Human-to-vector transmission probability per bite "
                    "(default from model_constants.yaml).")
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--beta-vh", beta_vh,
                    "Vector-to-human transmission probability per bite "
                    "(default from model_constants.yaml).")
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--human-incubation-days", human_incubation_days,
                    "Human intrinsic incubation period E_H -> I_H in days "
                    "(default from model_constants.yaml).")
        ->check(CLI::PositiveNumber)
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--human-infectious-days", human_infectious_days,
                    "Human infectious duration I_H in days "
                    "(default from model_constants.yaml).")
        ->check(CLI::PositiveNumber)
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--immunity-duration-days", immunity_duration_days,
                    "Duration of temporary human immunity R_H in days "
                    "(default from model_constants.yaml).")
        ->check(CLI::PositiveNumber)
        ->group("Transmission (SEIR-SEI)");
    run->add_flag("--enable-immunity", enable_immunity,
                  "Enable temporary human immunity (R_H -> S_H waning). Default false (SIS-like).")
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--initial-human-prevalence", initial_human_prevalence,
                    "Initial infectious fraction of human population "
                    "(default from model_constants.yaml).")
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--human-seeding-mode", human_seeding_mode,
                    "Human infection seeding mode: 'random-viable' | 'explicit' | 'uniform-legacy' | 'none' (default 'random-viable').")
        ->default_val("random-viable")
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--human-outbreak-day", human_outbreak_day,
                    "Day of simulation to trigger human outbreak (default 0).")
        ->default_val(0)
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--human-outbreak-foci", human_outbreak_foci,
                    "Number of random foci for human outbreak (default 3).")
        ->default_val(3)
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--human-outbreak-cases", human_outbreak_cases,
                    "Infectious human cases seeded per focus (default 50.0).")
        ->default_val(50.0)
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--human-min-cell-pop", human_min_cell_pop,
                    "Minimum cell population to qualify as candidate focus (default 50.0).")
        ->default_val(50.0)
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--human-foci-coords", human_foci_coords,
                    "Explicit foci coordinates 'r1,c1:N1;r2,c2:N2' for explicit mode.")
        ->default_val("")
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--human-cluster-radius-km", human_cluster_radius_km,
                    "Concentrated-outbreak mode: ONE spatial cluster (core "
                    "= highest-population viable cell, or the explicit "
                    "coord) with cases split ~ cell population over "
                    "satellites within this radius. 0 = legacy independent "
                    "foci. --human-outbreak-cases is the TOTAL cluster "
                    "size in this mode.")
        ->default_val(0.0)
        ->check(CLI::NonNegativeNumber)
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--human-outbreak-min-density", human_outbreak_min_density,
                    "Adaptive trigger: outbreak waits until the best viable "
                    "cell reaches this many adult mosquitoes (individuals "
                    "per cell; the retired normalized value corresponds "
                    "to 500 adults under the old capacity normalization). "
                    "0 = trigger "
                    "exactly on --human-outbreak-day.")
        ->default_val(0.0f)
        ->check(CLI::NonNegativeNumber)
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--human-cluster-max-core-pop", human_cluster_max_core_pop,
                    "Cluster core population cap: cells denser than this "
                    "are not cores (vectors dilute across thousands of "
                    "humans, R<<1). 0 = no cap.")
        ->default_val(0.0)
        ->check(CLI::NonNegativeNumber)
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--initial-vector-infected-frac",
                    initial_vector_infected_frac,
                    "Initial infectious fraction of adult female mosquitoes "
                    "(default from model_constants.yaml).")
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--transmission-focus-threshold", transmission_focus_threshold,
                    "Prevalence threshold for active transmission focus band "
                    "(default from TransmissionParams).")
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--transmission-snapshot-every", transmission_snapshot_every,
                    "Intermediate transmission snapshot interval in days "
                    "(0 = final snapshot only; no per-day transmission COGs).")
        ->default_val(0)
        ->group("Transmission (SEIR-SEI)");
    run->add_option("--emit-transmission-log", transmission_log_path,
                    "Path for daily transmission log JSON.")
        ->default_val("")
        ->group("Transmission (SEIR-SEI)");

    try {
        app.parse(argc, argv);
    } catch (const CLI::ParseError& e) {
        exit_code = app.exit(e);
        return false;
    }

    // If no subcommand was given, print help and exit.
    if (!run->parsed()) {
        std::cout << app.help();
        exit_code = EXIT_SUCCESS;
        return false;
    }

    // -- Ensemble member under the state API: this run is rollout `rollout_index` of `n_rollouts`.
    // The hook's values replace the command line's --n-rollouts, which must stay at its default.
    const bool single_slot = hook != nullptr && hook->n_rollouts > 0;
    if (hook && n_rollouts != 1) {
        std::cerr << "abm_run: the state API takes the ensemble size as an argument, not --n-rollouts\n";
        exit_code = EXIT_FAILURE;
        return false;
    }
    if (single_slot) {
        if (hook->rollout_index < 0 || hook->rollout_index >= hook->n_rollouts) {
            std::cerr << "abm_run: rollout_index " << hook->rollout_index << " outside an ensemble of "
                      << hook->n_rollouts << "\n";
            exit_code = EXIT_FAILURE;
            return false;
        }
        run_index = hook->rollout_index;
        n_rollouts = hook->n_rollouts;
    }

    // -- Seeding config: parse --seeding-mode into a SeedingConfig ---
    if (seeding_mode == "uniform") {
        seeding_config.mode = mal_abm_fast::SeedingMode::UNIFORM;
    } else if (seeding_mode == "random-viable") {
        seeding_config.mode = mal_abm_fast::SeedingMode::RANDOM_VIABLE;
    } else if (seeding_mode == "explicit") {
        seeding_config.mode = mal_abm_fast::SeedingMode::EXPLICIT;
        try {
            seeding_config.detections =
                parse_detection_points(detection_points_str);
        } catch (const CLI::ValidationError& e) {
            std::cerr << "abm_run: " << e.what() << "\n";
            exit_code = EXIT_FAILURE;
            return false;
        }
        if (seeding_config.detections.empty()) {
            std::cerr << "abm_run: --seeding-mode=explicit requires "
                         "at least one point in --detection-points\n";
            exit_code = EXIT_FAILURE;
            return false;
        }
    } else if (seeding_mode == "host-weighted") {
        seeding_config.mode = mal_abm_fast::SeedingMode::HOST_WEIGHTED;
    } else {
        std::cerr << "abm_run: unknown --seeding-mode '" << seeding_mode
                  << "' (expected 'random-viable', 'uniform', "
                      "'explicit', or 'host-weighted')\n";
        exit_code = EXIT_FAILURE;
        return false;
    }
    seeding_config.detection_radius_km  = detection_radius_km;
    seeding_config.n_detections         = n_detections;
    seeding_config.n_adults_per_detection = n_adults_per_detection;
    seeding_config.n_larvae_per_detection = n_larvae_per_detection;
    seeding_config.n_adults_per_patch    = seed_adults_per_patch;
    seeding_config.n_immatures_per_patch = seed_immatures_per_patch;
    seeding_config.host_weight_radius_km = host_seeding_radius_km;

    // -- Scenario: the file fixes the population; the CLI must agree -------
    if (!scenario_path.empty()) {
        std::shared_ptr<const mal_abm_fast::ScenarioSpec> spec;
        try {
            spec = std::make_shared<const mal_abm_fast::ScenarioSpec>(
                mal_abm_fast::load_scenario_spec(scenario_path));
        } catch (const std::exception& e) {
            std::cerr << "abm_run: " << e.what() << "\n";
            exit_code = EXIT_FAILURE;
            return false;
        }
        if (spec->seed != static_cast<uint64_t>(seed)) {
            std::cerr << "abm_run: scenario seed " << spec->seed
                      << " differs from --seed " << seed
                      << " (the scenario file is the single source)\n";
            exit_code = EXIT_FAILURE;
            return false;
        }
        if (spec->days != days) {
            std::cerr << "abm_run: scenario days " << spec->days
                      << " differ from --days " << days << "\n";
            exit_code = EXIT_FAILURE;
            return false;
        }
        if (n_rollouts != 1) {
            std::cerr << "abm_run: --scenario requires --n-rollouts 1\n";
            exit_code = EXIT_FAILURE;
            return false;
        }
        seeding_config.mode = mal_abm_fast::SeedingMode::SCENARIO;
        seeding_config.scenario = spec;
        // The scenario is the whole population: no human seeding, no
        // prevalence seeded from the human grid.
        human_seeding_mode = "none";
        // Semantic zero (no seeded prevalence in a scenario run), not a model value.
        constexpr double kNoSeededPrevalence = 0.0;
        initial_human_prevalence = kNoSeededPrevalence;
    }

    // -- AOI resolution ------------------------------------------------
    try {
        aoi = resolve_aoi(aoi_slug, bbox_str, crs, resolution_m, scale_str);
    } catch (const CLI::ValidationError& e) {
        std::cerr << "abm_run: " << e.what() << "\n";
        exit_code = EXIT_FAILURE;
        return false;
    }

    // -- Swarm-site field (plan §8.2, Paso 8): one field per rollout. A file given with
    // --swarm-sites wins for every rollout; a scenario that declares its own sites
    // carries them; otherwise each rollout i generates its own field (hard-core Poisson
    // disk) from its own master seed (seed + i), exactly as a single run with that seed
    // would, and writes it beside the output (see rollout_swarm_sites_path).
    seeding_config.swarm_sites_path = swarm_sites_path;
    rollout_swarm_path.assign(n_rollouts, swarm_sites_path);
    rollout_swarm_recipe.assign(n_rollouts, seeding_config.swarm_recipe);
    if (swarm_sites_path.empty() &&
        !(seeding_config.scenario && !seeding_config.scenario->swarm_sites.empty())) {
        const auto& mating = mal_abm_fast::load_config().mating;
        // A scenario is the whole population: it gets a field only when it asks for one.
        const double density = seeding_config.scenario
            ? seeding_config.scenario->swarm_markers_per_km2.value_or(0.0)
            : mating.swarm_markers_per_km2;
        if (density > 0.0) {
            const double width_m  = static_cast<double>(aoi.cells_per_side()) * aoi.resolution_m;
            const double height_m = static_cast<double>(mal_abm_fast::cells_per_side_h(aoi)) * aoi.resolution_m;
            std::filesystem::path out_dir = std::filesystem::path(output_path).parent_path();
            if (out_dir.empty()) out_dir = ".";
            for (int i = 0; i < n_rollouts; ++i) {
                if (single_slot && i != run_index) continue;   // another process writes that rollout's field
                const uint64_t seed_i = static_cast<uint64_t>(seed) + static_cast<uint64_t>(i);
                const uint64_t field_seed = mal_abm_fast::derive_substream_seed(
                    seed_i, "swarm_sites");
                const auto gen = mal_abm_fast::generate_swarm_sites(
                    width_m, height_m, density, mating.swarm_min_separation_m, field_seed);
                const std::string file = rollout_swarm_sites_path(out_dir, i);
                try {
                    mal_abm_fast::write_swarm_sites_json(file, gen.sites);
                } catch (const std::exception& e) {
                    std::cerr << "abm_run: " << e.what() << "\n";
                    exit_code = EXIT_FAILURE;
                    return false;
                }
                rollout_swarm_path[i] = file;
                auto& recipe = rollout_swarm_recipe[i];
                recipe.generated = true;
                recipe.width_m = width_m;
                recipe.height_m = height_m;
                recipe.density_per_km2 = density;
                recipe.min_separation_m = mating.swarm_min_separation_m;
                recipe.seed = field_seed;
                recipe.path = file;
                std::cout << "abm_run: generated " << gen.sites.size() << " swarm sites ("
                          << density << " per km2, min separation "
                          << mating.swarm_min_separation_m << " m, source '"
                          << mating.swarm_markers_source << "') -> " << file << "\n";
                if (gen.saturated) {
                    std::cerr << "abm_run: WARNING the separation left no room for the "
                              << gen.target << " sites asked for; the field is saturated\n";
                }
            }
        }
    }

    // -- start_date: 1st of (year, month) ------------------------------
    // std::chrono::year/month/day are C++20. If a non-valid date is
    // given (e.g. month=13 from the caller side-stepping CLI11's
    // check), the sys_days construction throws.
    try {
        start_date = std::chrono::sys_days{
            std::chrono::year{year} /
            std::chrono::month{static_cast<unsigned>(month)} /
            std::chrono::day{1}
        };
    } catch (const std::exception& e) {
        std::cerr << "abm_run: invalid year/month: " << e.what() << "\n";
        exit_code = EXIT_FAILURE;
        return false;
    }

    // -- Shared ClimateEngine (memory optimization) ----------------------
    // Load climate data once and share across all rollouts.
    // This reduces memory from O(n_rollouts * n_days * grid_size) to O(n_days * grid_size).
    shared_climate = std::make_shared<mal_abm_fast::ClimateEngine>();
    try {
        const bool is_nc = env_path.size() >= 3
            && env_path.substr(env_path.size() - 3) == ".nc";
        if (is_nc) {
            shared_climate->load_from_env_nc(env_path, aoi,
                                             warmup_bands > 0
                                                 ? warmup_bands + days
                                                 : days);
            int32_t required =
                (warmup_bands > 0) ? (warmup_bands + days) : days;
            // A pool scenario with its own rain series may outlast the env NC:
            // only temperature comes from it, and the last band repeats.
            if (seeding_config.scenario &&
                !seeding_config.scenario->rain_series_mm.empty() && warmup_bands == 0) {
                required = std::min(required, shared_climate->n_days());
            }
            if (required > 0 && shared_climate->n_days() < required) {
                throw std::runtime_error(
                    "env NC file has " + std::to_string(shared_climate->n_days())
                    + " days but simulation requests " + std::to_string(required)
                    + " days (sim horizon"
                    + (warmup_bands > 0 ? " + warm-up)" : ")"));
            }
            shared_climate->set_base_day(warmup_bands);
        } else {
            throw std::runtime_error(
                "env must be a daily NetCDF (.nc); got '" + env_path
                + "'. The legacy COG/TIF env path was removed — rebuild with "
                "'malariasim ingest' (daily NC, contract v3.0).");
        }
        std::cout << "abm_run: loaded climate data (" << shared_climate->n_days() 
                  << " days, " << shared_climate->h() << "x" << shared_climate->w() 
                  << " grid)\n";
    } catch (const std::exception& e) {
        std::cerr << "abm_run: ClimateEngine load failed: " << e.what() << "\n";
        exit_code = EXIT_FAILURE;
        return false;
    }

    // -- Transmission config (M7.4/M7.4.1) ---------------------------
    transmission_params.enabled = enable_transmission;
    transmission_params.beta_hv = beta_hv;
    transmission_params.beta_vh = beta_vh;
    transmission_params.human_incubation_days = human_incubation_days;
    transmission_params.human_infectious_days = human_infectious_days;
    transmission_params.immunity_duration_days = immunity_duration_days;
    transmission_params.immunity_enabled = enable_immunity;
    if (!enable_immunity) {
        std::cerr << "abm_run: NOTE --enable-immunity not set: humans "
                     "recover I_H -> S_H directly (SIS); R_H stays 0 and "
                     "--immunity-duration-days is ignored.\n";
    }
    transmission_params.initial_human_prevalence = initial_human_prevalence;
    transmission_params.initial_vector_infected_frac = initial_vector_infected_frac;
    transmission_params.human_seeding_mode = human_seeding_mode;
    transmission_params.human_outbreak_day = human_outbreak_day;
    transmission_params.human_outbreak_foci = human_outbreak_foci;
    transmission_params.human_outbreak_cases = human_outbreak_cases;
    transmission_params.human_min_cell_pop = human_min_cell_pop;
    transmission_params.human_foci_coords = human_foci_coords;
    // Cluster radius in grid cells (km converted with the AOI resolution_m).
    if (human_cluster_radius_km > 0.0) {
        const float res_m = static_cast<float>(aoi.resolution_m);
        transmission_params.human_cluster_radius_cells =
            static_cast<int32_t>(std::llround(
                human_cluster_radius_km * 1000.0 / static_cast<double>(res_m)));
        std::cout << "abm_run: cluster mode ON — one concentrated outbreak, "
                  << "radius " << transmission_params.human_cluster_radius_cells
                  << " cells (" << human_cluster_radius_km << " km), total cases "
                  << human_outbreak_cases << "\n";
    }
    transmission_params.human_outbreak_min_density = human_outbreak_min_density;
    transmission_params.human_cluster_max_core_pop = human_cluster_max_core_pop;    transmission_params.focus_threshold = transmission_focus_threshold;

    // Reject an --emit-transmission-log path that the state sidecar would
    // overwrite (task-06 decision 5). Single-threaded, before the rollout
    // loop: a collision is a bad invocation, not a rollout failure.
    if (!transmission_log_path.empty()) {
        for (int i = 0; i < n_rollouts; ++i) {
            const std::string tx_path =
                rollout_transmission_log_path(transmission_log_path, i, n_rollouts);
            const std::filesystem::path tx_abs =
                std::filesystem::absolute(tx_path).lexically_normal();
            for (const std::string& sidecar :
                 mal_abm_fast::state_reserved_sidecars(
                     rollout_output_path(output_path, i, n_rollouts))) {
                const std::filesystem::path sidecar_abs =
                    std::filesystem::absolute(sidecar).lexically_normal();
                if (tx_abs == sidecar_abs) {
                    std::cerr
                        << "abm_run: --emit-transmission-log collides with "
                           "a reserved state sidecar ("
                        << tx_abs.string()
                        << "); choose a different log path or output stem\n";
                    exit_code = EXIT_FAILURE;
                    return false;
                }
            }
            if (enable_transmission) {
                const std::string tx_gif_path = rollout_transmission_gif_path(
                    gif_path, output_path, i, n_rollouts);
                const std::filesystem::path debug_abs =
                    std::filesystem::absolute(
                        rollout_transmission_debug_log_path(tx_gif_path))
                        .lexically_normal();
                if (tx_abs == debug_abs) {
                    std::cerr
                        << "abm_run: --emit-transmission-log collides with "
                           "the automatic transmission debug log ("
                        << tx_abs.string()
                        << "); choose a different log path or output stem\n";
                    exit_code = EXIT_FAILURE;
                    return false;
                }
            }
        }
    }

    // -- Rollouts loop (F1.c) -------------------------------------------
    // Each rollout gets a fresh `Prng` instance seeded at
    // `seed_rollout = seed + i`. A new `Engine` is built per rollout
    // (the Engine derives its own sub-stream seeds from the master
    // Prng, then discards it). The Engine and the master Prng go
    // out of scope at the end of each iteration, so no Prng state
    // leaks across rollouts.
    if (threads > 0) {
        omp_set_num_threads(threads);
    }
    // Threads are shared between the rollouts and the flight pass inside each
    // one (a second, nested level). With one rollout they all go to the flights.
    const int total_threads = omp_get_max_threads();
    rollout_threads = std::max(1, std::min(n_rollouts, total_threads));
    // An ensemble member gets its share of the threads: total / n_rollouts (the other members are other processes).
    flight_threads = std::max(1, total_threads / (single_slot ? n_rollouts : rollout_threads));
    omp_set_max_active_levels(2);
    return true;
}

int mal_abm_fast::run_cli(int argc, char** argv, mal_abm_fast::RunHook* hook) {
    using mal_abm_fast::RunFailed;
    RunConfig c;
    int exit_code = EXIT_SUCCESS;
    if (!build_config(argc, argv, hook, c, exit_code)) return exit_code;

    // (C): the rollouts read the state that build_config settled.
    auto& year = c.year;
    auto& month = c.month;
    auto& seed = c.seed;
    auto& days = c.days;
    auto& warmup_bands = c.warmup_bands;
    auto& n_rollouts = c.n_rollouts;
    auto& snapshot_every = c.snapshot_every;
    auto& max_population = c.max_population;
    auto& output_path = c.output_path;
    auto& lc_artifact_path = c.lc_artifact_path;
    auto& hosts_path = c.hosts_path;
    auto& wind_field_path = c.wind_field_path;
    auto& debug_population = c.debug_population;
    auto& cohort_log_path = c.cohort_log_path;
    auto& gif_path = c.gif_path;
    auto& gif_every = c.gif_every;
    auto& gif_fps = c.gif_fps;
    auto& gif_max_width = c.gif_max_width;
    auto& enable_transmission = c.enable_transmission;
    auto& debug_files = c.debug_files;
    auto& heuristic_mode_arg = c.heuristic_mode_arg;
    auto& round_model_arg = c.round_model_arg;
    auto& round_model_dir_arg = c.round_model_dir_arg;
    auto& human_cluster_radius_km = c.human_cluster_radius_km;
    auto& transmission_snapshot_every = c.transmission_snapshot_every;
    auto& transmission_log_path = c.transmission_log_path;
    auto& seeding_config = c.seeding_config;
    auto& aoi = c.aoi;
    auto& transmission_params = c.transmission_params;
    auto& rollout_swarm_path = c.rollout_swarm_path;
    auto& rollout_swarm_recipe = c.rollout_swarm_recipe;
    auto& start_date = c.start_date;
    auto& shared_climate = c.shared_climate;
    auto& run_index = c.run_index;
    auto& rollout_threads = c.rollout_threads;
    auto& flight_threads = c.flight_threads;

    auto run_rollout = [&](int i) {
        const uint64_t seed_rollout =
            static_cast<uint64_t>(seed) + static_cast<uint64_t>(i);
        mal_abm_fast::Prng rng(seed_rollout);
        // This rollout's own swarm-site field (see the field block above).
        mal_abm_fast::SeedingConfig rollout_seeding = seeding_config;
        rollout_seeding.swarm_sites_path = rollout_swarm_path[i];
        rollout_seeding.swarm_recipe = rollout_swarm_recipe[i];

        // Clone the shared climate engine for this thread (shares multi-day
        // buffers but has independent single-day accessor arrays)
        auto thread_climate = shared_climate->clone_for_thread();

        // -- Build the engine -----------------------------------------
        // The rollouts build their engines one at a time: the host landscape and
        // the pool artefact are read with netCDF, which is not thread-safe. The
        // daily loop of each rollout stays parallel.
        std::unique_ptr<mal_abm_fast::Engine> engine_ptr;
#pragma omp critical(mal_abm_engine_build)
        {
            try {
                engine_ptr = std::make_unique<mal_abm_fast::Engine>(
                    aoi, thread_climate, rng, start_date,
                    rollout_seeding, hosts_path,
                    wind_field_path, transmission_params, warmup_bands,
                    mal_abm_fast::PoolRunOptions{seed_rollout, lc_artifact_path});
            } catch (const std::exception& e) {
                std::cerr << "abm_run: rollout " << i
                          << " failed to build engine: " << e.what() << "\n";
                fail_run(hook);
            }
        }
        auto& engine = *engine_ptr;
        engine.set_max_population(max_population);
        engine.set_flight_threads(flight_threads);
        if (!heuristic_mode_arg.empty()) {
            engine.set_heuristic_mode(mal_abm_fast::parse_heuristic_mode(heuristic_mode_arg));
        }
        engine.set_record_reference(debug_files);
        try {
            // The model q is loaded whenever one is given (also in oracle mode: the reference
            // log then holds the pairs (q, truth) the package scores).
            if (!round_model_arg.empty()) {
                engine.load_round_model(round_model_arg);
            } else {
                std::string dir = round_model_dir_arg;
                if (dir.empty()) {
                    if (const char* env = std::getenv("MAL_ROUND_MODEL_DIR")) dir = env;
                }
                if (!dir.empty() && engine.heuristic_mode() == mal_abm_fast::HeuristicMode::APPROX) {
                    engine.load_round_model_dir(dir);
                }
            }
            engine.validate_heuristic();     // fail fast: approx needs the model q
        } catch (const std::exception& e) {
            std::cerr << "abm_run: " << e.what() << "\n";
            fail_run(hook);
        }

        // -- debug instrumentation (M7.0 population-crash investigation)
        // When the user passes --debug-population, the submodel emits
        // one stderr line per day with the population counts, the
        // daily survival probability at the seeding patch, and the per-day
        // births/deaths/maturation counts. Rate-limited: every day
        // for the first 10 days, then every 5 days.
        if (debug_population) {
            engine.set_debug_population(true);
        }

        // -- Rollout output path --------------------------------------
        const std::string rollout_path =
            rollout_output_path(output_path, i, n_rollouts);

        // -- Foci audit log sidecar (plan §5.2) ------------------------
        if (enable_transmission && !rollout_path.empty()) {
            std::string foci_path = rollout_path;
            const std::string suffix = ".tif";
            if (foci_path.size() > suffix.size() &&
                foci_path.compare(foci_path.size() - suffix.size(),
                                  suffix.size(), suffix) == 0) {
                foci_path.replace(foci_path.size() - suffix.size(),
                                  suffix.size(), "_foci.json");
            } else {
                foci_path += "_foci.json";
            }
            engine.set_foci_log_path(foci_path);
        }

        // -- Cohort log + GIF stats collection ------------------------
        // stats_history feeds both the cohort-log JSON and the native GIF
        // population panel, so it must be filled whenever either is active.
        const bool collect_stats = !cohort_log_path.empty() || !gif_path.empty();
        std::vector<mal_abm_fast::DailyStats> stats_history;
        if (collect_stats) {
            stats_history.reserve(static_cast<size_t>(days));
        }

        // -- Native GIF (plan 04) -------------------------------------
        std::unique_ptr<mal_abm_fast::GifViz> gif_viz;
        std::string rollout_gif;
        if (!gif_path.empty()) {
            rollout_gif = rollout_gif_path(gif_path, i, n_rollouts);
            mal_abm_fast::GifVizConfig gif_cfg;
            gif_cfg.path = rollout_gif;
            gif_cfg.width = gif_max_width;
            gif_cfg.fps = gif_fps;
            gif_cfg.every = gif_every;
            gif_cfg.transmission = enable_transmission;
            gif_viz = std::make_unique<mal_abm_fast::GifViz>(gif_cfg);
            if (!gif_viz->ok()) {
                std::cerr << "abm_run: rollout " << i
                          << " GIF disabled (renderer init failed); "
                             "simulation continues\n";
            }
        }

        // -- Transmission GIF (plan 05): automatic with transmission ----
        // No new flag: produced on every run with --enable-transmission,
        // sharing --gif-every/--gif-fps/--gif-max-width with map 1.
        std::unique_ptr<mal_abm_fast::GifVizTx> gif_tx;
        std::string rollout_tx_gif;
        if (enable_transmission) {
            rollout_tx_gif = rollout_transmission_gif_path(
                gif_path, output_path, i, n_rollouts);
            if (!rollout_tx_gif.empty()) {
                mal_abm_fast::GifVizTxConfig txcfg;
                txcfg.path = rollout_tx_gif;
                txcfg.width = gif_max_width;
                txcfg.fps = gif_fps;
                txcfg.every = gif_every;
                gif_tx = std::make_unique<mal_abm_fast::GifVizTx>(txcfg);
                if (!gif_tx->ok()) {
                    std::cerr << "abm_run: rollout " << i
                              << " transmission GIF disabled (renderer init "
                                 "failed); simulation continues\n";
                }
            }
        }

        // -- Structured per-run transmission debug log ----------------
        // The logger is intentionally outside Engine::step: after step()
        // records TransmissionDailyStats and before the next step resets the
        // BiteLedger. Logging is read-only and does not touch either RNG.
        std::unique_ptr<mal_abm_fast::TransmissionDebugLog> tx_debug_log;
        if (enable_transmission) {
            const std::string tx_debug_path =
                rollout_transmission_debug_log_path(rollout_tx_gif);
            if (!tx_debug_path.empty()) {
                const std::filesystem::path debug_out(tx_debug_path);
                if (debug_out.has_parent_path()) {
                    std::error_code ec;
                    std::filesystem::create_directories(debug_out.parent_path(), ec);
                    if (ec) {
                        std::cerr << "abm_run: rollout " << i
                                  << " transmission debug log directory warning: "
                                  << ec.message() << "; simulation continues\n";
                    }
                }
                mal_abm_fast::TransmissionDebugRunMetadata debug_meta;
                debug_meta.aoi = aoi.slug;
                debug_meta.year = year;
                debug_meta.month = month;
                debug_meta.seed = static_cast<int32_t>(seed_rollout);
                debug_meta.n_rollouts = n_rollouts;
                debug_meta.rollout_index = i;
                debug_meta.days = days;
                debug_meta.human_cluster_radius_km = human_cluster_radius_km;
                tx_debug_log = std::make_unique<mal_abm_fast::TransmissionDebugLog>(
                    tx_debug_path, debug_meta, transmission_params);
                std::cout << "abm_run: rollout " << i << "/" << n_rollouts
                          << " transmission debug log -> " << tx_debug_path
                          << std::endl;
            }
        }

        // -- Debug Parquet files (--debug, Paso 2b) --------------------
        std::unique_ptr<mal_abm_fast::DebugParquetWriter> debug_writer;
        if (debug_files) {
            std::filesystem::path stem_path(rollout_path);
            stem_path.replace_extension("");
            debug_writer = std::make_unique<mal_abm_fast::DebugParquetWriter>(stem_path.string());
        }

        // -- What the command line writes after each day, and at the end --------
        const auto after_day = [&](int d) {
                if (tx_debug_log && engine.transmission()) {
                    tx_debug_log->record_day(
                        d, start_date + std::chrono::days{d},
                        engine.transmission()->last_day_stats(),
                        engine.submodel().bite_ledger());
                }

                if (debug_writer) debug_writer->record_day(engine, d + 1);
                if (collect_stats) {
                    stats_history.push_back(engine.last_day_stats());
                }
                if (gif_viz && gif_viz->ok()) {
                    gif_viz->observe(engine, stats_history, d + 1, days);
                }
                if (gif_tx && gif_tx->ok()) {
                    gif_tx->observe(engine, stats_history, d + 1, days);
                }

                // Intermediate snapshot every N days
                if (snapshot_every > 0 && (d + 1) % snapshot_every == 0) {
                    const std::string day_path = rollout_day_path(rollout_path, d + 1);
                    // Ensure parent directory exists
                    const std::filesystem::path day_out(day_path);
                    if (day_out.has_parent_path()) {
                        std::error_code ec;
                        std::filesystem::create_directories(day_out.parent_path(), ec);
                    }
                    engine.snapshot(day_path, year, month,
                                    static_cast<int32_t>(seed_rollout),
                                    n_rollouts, i);
                    std::cout << "abm_run: rollout " << i << "/" << n_rollouts
                              << " day=" << (d + 1) << "/" << days
                              << " -> " << day_path << std::endl;
                }

                // Intermediate transmission snapshot (M7.4 / plan 04 §4).
                // transmission_snapshot_every == 0 now means "final snapshot
                // only": it no longer mirrors --snapshot-every, because the
                // per-day transmission COGs had a single consumer
                // (visualize_transmission.py) that the native GIF replaced.
                if (enable_transmission && transmission_snapshot_every > 0 &&
                    (d + 1) % transmission_snapshot_every == 0) {
                    const std::string trans_base =
                        rollout_transmission_output_path(output_path, i, n_rollouts);
                    const std::string trans_day_path =
                        rollout_transmission_day_path(trans_base, d + 1);
                    const std::filesystem::path trans_day_out(trans_day_path);
                    if (trans_day_out.has_parent_path()) {
                        std::error_code ec;
                        std::filesystem::create_directories(trans_day_out.parent_path(), ec);
                    }
                    engine.snapshot_transmission(trans_day_path, year, month, d + 1,
                                                 static_cast<int32_t>(seed_rollout),
                                                 n_rollouts, i);
                    std::cout << "abm_run: rollout " << i << "/" << n_rollouts
                              << " transmission day=" << (d + 1) << "/" << days
                              << " -> " << trans_day_path << std::endl;
                }
        };
        const auto finish_rollout = [&]() {
        // -- Close the native GIF -------------------------------------
        if (gif_viz) {
            gif_viz->finish();
            if (gif_viz->ok()) {
                std::cout << "abm_run: rollout " << i << "/" << n_rollouts
                          << " gif -> " << rollout_gif
                          << " (" << gif_viz->frame_count() << " frames)"
                          << std::endl;
            } else {
                std::cerr << "abm_run: rollout " << i
                          << " GIF render failed (simulation unaffected)\n";
            }
        }

        // -- Close the transmission GIF -------------------------------
        if (gif_tx) {
            gif_tx->finish();
            if (gif_tx->ok()) {
                std::cout << "abm_run: rollout " << i << "/" << n_rollouts
                          << " transmission gif -> " << rollout_tx_gif
                          << " (" << gif_tx->frame_count() << " frames)"
                          << std::endl;
            } else {
                std::cerr << "abm_run: rollout " << i
                          << " transmission GIF render failed (simulation "
                             "unaffected)\n";
            }
        }

        // -- Write cohort log JSON ----------------------------------
        if (!cohort_log_path.empty() && !stats_history.empty()) {
            std::string rollout_cohort_path;
            if (n_rollouts == 1) {
                rollout_cohort_path = cohort_log_path;
            } else {
                const std::filesystem::path cp(cohort_log_path);
                const std::filesystem::path cparent = cp.has_parent_path()
                    ? cp.parent_path() : std::filesystem::path{};
                const std::string cstem = cp.stem().string();
                const std::string cext  = cp.has_extension()
                    ? cp.extension().string() : ".json";
                std::ostringstream cname;
                cname << "cohort_seed"
                      << std::setw(4) << std::setfill('0') << i << cext;
                rollout_cohort_path = (cparent / cname.str()).string();
            }
            // Ensure parent directory exists
            {
                const std::filesystem::path cop(rollout_cohort_path);
                if (cop.has_parent_path()) {
                    std::error_code ec;
                    std::filesystem::create_directories(cop.parent_path(), ec);
                }
            }
            std::ofstream ofs(rollout_cohort_path);
            ofs << "{\n  \"n_days\": " << days << ",\n  \"daily\": [\n";
            for (size_t di = 0; di < stats_history.size(); ++di) {
                const auto& s = stats_history[di];
                ofs << "    {\"day\": " << s.day
                    << ", \"n_alive\": " << s.n_alive
                    << ", \"n_adults\": " << s.n_adults
                    << ", \"n_larvae\": " << s.n_larvae
                    << ", \"n_eggs\": " << s.n_eggs
                    << ", \"n_pupae\": " << s.n_pupae
                    << ", \"n_emerged\": " << s.n_emerged
                    << ", \"n_births\": " << s.n_births
                    << ", \"n_deaths\": " << s.n_deaths
                    << ", \"n_maturation\": " << s.n_maturation
                    << ", \"n_males_no_site\": " << s.n_males_no_site
                    << ", \"n_females_uninseminated\": " << s.n_females_uninseminated
                    << ", \"n_matings\": " << s.n_matings
                    << ", \"n_swarm_arrivals\": " << s.n_swarm_arrivals
                    << ", \"n_males_assigned\": " << s.n_males_assigned
                    << ", \"n_sites_occupied\": " << s.n_sites_occupied
                    << ", \"n_sites_above_reference\": " << s.n_sites_above_reference
                    << ", \"swarm_size_max\": " << s.swarm_size_max
                    << ", \"swarm_gini\": " << std::fixed << std::setprecision(4) << s.swarm_gini
                    << ", \"n_sites_turnover\": " << s.n_sites_turnover
                    << ", \"eip_frac\": " << std::fixed << std::setprecision(4) << s.eip_frac
                    << "}";
                if (di + 1 < stats_history.size()) ofs << ",";
                ofs << "\n";
            }
            ofs << "  ]\n}\n";
            ofs.close();
            std::cout << "abm_run: rollout " << i << "/" << n_rollouts
                      << " cohort log -> " << rollout_cohort_path << std::endl;
        }

        // -- Write transmission log JSON (M7.4) ----------------------
        if (!transmission_log_path.empty() && engine.transmission()) {
            const std::string rollout_trans_log =
                rollout_transmission_log_path(transmission_log_path, i, n_rollouts);
            mal_abm_fast::write_transmission_log(
                rollout_trans_log, engine.transmission()->history(), days);
            std::cout << "abm_run: rollout " << i << "/" << n_rollouts
                      << " transmission log -> " << rollout_trans_log << std::endl;
        }

        if (debug_writer) {
            try {
                for (const auto& path : debug_writer->finish()) {
                    std::cout << "abm_run: rollout " << i << "/" << n_rollouts
                              << " debug -> " << path << std::endl;
                }
            } catch (const std::exception& e) {
                std::cerr << "abm_run: rollout " << i
                          << " debug Parquet failed: " << e.what() << "\n";
                fail_run(hook);
            }
        }

        // -- Snapshot ------------------------------------------------
        try {
            // Ensure the output parent directory exists.
            const std::filesystem::path out_path(rollout_path);
            if (out_path.has_parent_path()) {
                std::error_code ec;
                std::filesystem::create_directories(
                    out_path.parent_path(), ec);
            }
            engine.snapshot(rollout_path, year, month,
                            static_cast<int32_t>(seed_rollout),
                            n_rollouts, i);
            if (engine.pools() != nullptr) {
                std::filesystem::path metrics(rollout_path);
                metrics.replace_extension("");
                engine.write_pool_metrics(metrics.string() + "_pool_metrics.json");
            }
            {
                // Run manifest of the non-human bites (mode, model, cascade
                // version, seeds, round counters); the reference log with --debug.
                std::filesystem::path stem(rollout_path);
                stem.replace_extension("");
                engine.write_run_manifest(stem.string() + "_run_manifest.json", seed_rollout);
                if (debug_files) {
                    engine.write_reference_log(stem.string() + "_rounds_reference.jsonl");
                }
            }

            // Final transmission snapshot (M7.4)
            if (enable_transmission) {
                const std::string trans_path =
                    rollout_transmission_output_path(output_path, i, n_rollouts);
                const std::filesystem::path tout_path(trans_path);
                if (tout_path.has_parent_path()) {
                    std::error_code ec;
                    std::filesystem::create_directories(tout_path.parent_path(), ec);
                }
                engine.snapshot_transmission(trans_path, year, month, days,
                                             static_cast<int32_t>(seed_rollout),
                                             n_rollouts, i);
                std::cout << "abm_run: rollout " << i << "/" << n_rollouts
                          << " transmission -> " << trans_path << std::endl;
            }
        } catch (const std::exception& e) {
            std::cerr << "abm_run: rollout " << i
                      << " snapshot failed: " << e.what() << "\n";
            fail_run(hook);
        }
        };

        if (hook) {
            hook->drive(engine, days, start_date, after_day, finish_rollout);
            return;
        }

        // -- Step ----------------------------------------------------
        try {
            for (int d = 0; d < days; ++d) {
                try {
                    engine.step();
                } catch (const std::exception& e) {
                    std::cerr << "abm_run: rollout " << i
                              << " diverged on day " << (d + 1)
                              << ": " << e.what() << "\n";
                    fail_run(hook);
                }
                after_day(d);
            }
        } catch (const std::exception& e) {
            std::cerr << "abm_run: rollout " << i
                      << " snapshot failed during stepping: "
                      << e.what() << "\n";
            fail_run(hook);
        }
        finish_rollout();

        std::cout << "abm_run: rollout " << i << "/" << n_rollouts
                  << " AOI=" << aoi.slug
                  << " year=" << year
                  << " month=" << month
                  << " seed=" << seed_rollout
                  << " days=" << days
                  << " -> " << rollout_path << std::endl;
    };
    if (hook) {
        run_rollout(run_index);     // the state API drives one rollout (the member's index)
    } else {
#pragma omp parallel for schedule(dynamic, 1) num_threads(rollout_threads)
        for (int i = 0; i < n_rollouts; ++i) run_rollout(i);
    }

    return EXIT_SUCCESS;
}
