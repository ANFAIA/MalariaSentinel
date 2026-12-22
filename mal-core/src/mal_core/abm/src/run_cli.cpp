// SPDX-License-Identifier: MIT
// run_cli.cpp — the command-line run of mal_abm_fast (M-perf / F1.b / F1.c / F1.d thin-slice ABM):
// RunSession builds one rollout; the state API drives its days and writes its outputs.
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

#include <omp.h>

#include "engine.hpp"
#include "env_reader.hpp"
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
#include "mal_abm_fast/run_config.hpp"
#include <nlohmann/json.hpp>

namespace {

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

}  // namespace

// A failure of the run is thrown as RunFailed: the state API receives its code.
[[noreturn]] static void fail_run() {
    throw mal_abm_fast::RunFailed{EXIT_FAILURE};
}

namespace {
using RunConfig = mal_abm_fast::Config;
}  // namespace

// (A) + (B) of the command line: parse and validate the options, then load the data and build the
// objects the rollouts share. Fills `c`. Throws RunFailed when the run ends here (help, or a failure).
static void build_config(const nlohmann::json& dict, int rollout_index, int ensemble, RunConfig& c) {
    auto& aoi_slug = c.aoi_slug;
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
    auto& flight_threads = c.flight_threads;

    // The configuration: read, typed and validated at one place (run_config.cpp).
    mal_abm_fast::Config::from_json(dict, c);

    // -- One process is one rollout of an ensemble: `rollout_index` of `ensemble`. The ensemble size is an
    // argument (the state API's rollout_index / n_rollouts); --n-rollouts stays at 1.
    if (rollout_index < 0 || rollout_index >= ensemble) {
        std::cerr << "abm_run: rollout_index " << rollout_index << " outside an ensemble of "
                  << ensemble << "\n";
        fail_run();
    }
    run_index = rollout_index;
    n_rollouts = ensemble;

    // -- Seeding config: parse --seeding-mode into a SeedingConfig ---
    if (seeding_mode == "uniform") {
        seeding_config.mode = mal_abm_fast::SeedingMode::UNIFORM;
    } else if (seeding_mode == "random-viable") {
        seeding_config.mode = mal_abm_fast::SeedingMode::RANDOM_VIABLE;
    } else if (seeding_mode == "explicit") {
        seeding_config.mode = mal_abm_fast::SeedingMode::EXPLICIT;
        seeding_config.detections = c.detection_points;
    } else if (seeding_mode == "host-weighted") {
        seeding_config.mode = mal_abm_fast::SeedingMode::HOST_WEIGHTED;
    } else {
        std::cerr << "abm_run: unknown --seeding-mode '" << seeding_mode
                  << "' (expected 'random-viable', 'uniform', "
                      "'explicit', or 'host-weighted')\n";
        fail_run();
    }
    seeding_config.detection_radius_km  = detection_radius_km;
    seeding_config.n_detections         = n_detections;
    seeding_config.n_adults_per_detection = n_adults_per_detection;
    seeding_config.n_larvae_per_detection = n_larvae_per_detection;
    seeding_config.n_adults_per_patch    = seed_adults_per_patch;
    seeding_config.n_immatures_per_patch = seed_immatures_per_patch;
    seeding_config.host_weight_radius_km = host_seeding_radius_km;

    // -- Scenario: one type, two origins. The file fixes the population and the CLI must agree; the
    // inline `world` is built from the same fields (its seed and days ARE the config's: nothing to agree).
    if (!scenario_path.empty() || c.has_world) {
        std::shared_ptr<const mal_abm_fast::ScenarioSpec> spec = c.world_spec;
        if (!c.has_world) {
            spec = std::make_shared<const mal_abm_fast::ScenarioSpec>(
                mal_abm_fast::load_scenario_spec(scenario_path));
            if (spec->seed != static_cast<uint64_t>(seed))
                throw std::runtime_error("config: scenario seed " + std::to_string(spec->seed) +
                    " differs from 'seed' " + std::to_string(seed) + " (the scenario file is the single source)");
            if (spec->days != days)
                throw std::runtime_error("config: scenario days " + std::to_string(spec->days) +
                    " differ from 'days' " + std::to_string(days));
            if (n_rollouts != 1)
                throw std::runtime_error("config: 'scenario' requires a single rollout");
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

    // -- AOI: the caller resolves the catalogue and sends the bbox; the engine knows no slug.
    aoi.west = c.bbox[0]; aoi.south = c.bbox[1]; aoi.east = c.bbox[2]; aoi.north = c.bbox[3];
    aoi.slug = aoi_slug.empty() ? "custom" : aoi_slug;
    aoi.crs = crs;
    aoi.resolution_m = resolution_m;
    aoi.scale = scale_str;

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
                if (i != run_index) continue;   // another process writes that rollout's field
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
                    fail_run();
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
        fail_run();
    }

    // -- Shared ClimateEngine (memory optimization) ----------------------
    // Load climate data once and share across all rollouts.
    // This reduces memory from O(n_rollouts * n_days * grid_size) to O(n_days * grid_size).
    shared_climate = std::make_shared<mal_abm_fast::ClimateEngine>();
    try {
        const bool is_nc = env_path.size() >= 3
            && env_path.substr(env_path.size() - 3) == ".nc";
        if (is_nc) {
            // The band of day 1 is the env band dated start_date (--month selects it).
            // Warm-up bands precede that band, as before.
            const mal_abm_fast::env_reader::EnvTime env_time =
                mal_abm_fast::env_reader::read_env_time(env_path);
            int32_t required =
                (warmup_bands > 0) ? (warmup_bands + days) : days;
            // A pool scenario with its own rain series may outlast the env NC:
            // only temperature comes from it, and the last band repeats.
            if (seeding_config.scenario &&
                !seeding_config.scenario->rain_series_mm.empty() && warmup_bands == 0) {
                required = std::min(required, env_time.n_days);
            }
            const int32_t offset = mal_abm_fast::env_reader::start_band_offset(
                env_time, start_date, required, env_path);
            shared_climate->load_from_env_nc(env_path, aoi, offset + required);
            if (required > 0 && shared_climate->n_days() < offset + required) {
                throw std::runtime_error(
                    "env NC file has " + std::to_string(shared_climate->n_days())
                    + " days but simulation requests " + std::to_string(offset + required)
                    + " days from band " + std::to_string(offset) + " (sim horizon"
                    + (warmup_bands > 0 ? " + warm-up)" : ")"));
            }
            shared_climate->set_base_day(offset + warmup_bands);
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
        fail_run();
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
                    fail_run();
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
                    fail_run();
                }
            }
        }
    }

    // -- Threads. One process is one rollout: its flights share the threads with the other members of the
    // ensemble, which are other processes (total / n_rollouts each).
    if (threads > 0) {
        omp_set_num_threads(threads);
    }
    const int total_threads = omp_get_max_threads();
    flight_threads = std::max(1, total_threads / n_rollouts);
    // MSVC ships the OpenMP 2.0 runtime, which has no nested-level control: there the default (one active level)
    // stays, and the flights run on one level of threads.
#if !defined(_MSC_VER)
    omp_set_max_active_levels(2);
#endif
}

namespace mal_abm_fast {

// The rollout of this process (stage 5.2 of the state-API plan): the state that the day loop and the
// outputs use, held by the session instead of by a function. Members are destroyed in reverse order:
// the writers, the engine, the climate clone, the Prng and, last, the configuration.
struct RunSession::Impl {
    RunConfig c;                                  // settled by build_config; never copied
    int index = 0;                                // this process's rollout: rollout_index
    uint64_t seed_rollout = 0;                    // --seed + index
    std::string rollout_path;                     // this rollout's state COG path
    std::unique_ptr<Prng> rng;
    std::shared_ptr<ClimateEngine> thread_climate;
    std::unique_ptr<Engine> engine;
    std::vector<DailyStats> stats_history;
    bool collect_stats = false;
    std::unique_ptr<GifViz> gif_viz;
    std::string rollout_gif;
    std::unique_ptr<GifVizTx> gif_tx;
    std::string rollout_tx_gif;
    std::unique_ptr<TransmissionDebugLog> tx_debug_log;
    std::unique_ptr<DebugParquetWriter> debug_writer;

    // The part of the rollout that ran before the day loop: the engine and what the days write.
    void start() {
        auto& seed = c.seed;
        auto& days = c.days;
        auto& year = c.year;
        auto& month = c.month;
        auto& warmup_bands = c.warmup_bands;
        auto& n_rollouts = c.n_rollouts;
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
        auto& aoi = c.aoi;
        auto& seeding_config = c.seeding_config;
        auto& transmission_params = c.transmission_params;
        auto& rollout_swarm_path = c.rollout_swarm_path;
        auto& rollout_swarm_recipe = c.rollout_swarm_recipe;
        auto& start_date = c.start_date;
        auto& shared_climate = c.shared_climate;
        auto& flight_threads = c.flight_threads;
        const int i = index;

        // -- The rollout's seed, PRNG, swarm-site field and climate clone -------------
        seed_rollout = static_cast<uint64_t>(seed) + static_cast<uint64_t>(i);
        rng = std::make_unique<mal_abm_fast::Prng>(seed_rollout);
        // This rollout's own swarm-site field (see build_config).
        mal_abm_fast::SeedingConfig rollout_seeding = seeding_config;
        rollout_seeding.swarm_sites_path = rollout_swarm_path[i];
        rollout_seeding.swarm_recipe = rollout_swarm_recipe[i];
        // Clone the shared climate engine (shares multi-day buffers, independent single-day arrays).
        thread_climate = shared_climate->clone_for_thread();

        // -- Build the engine (one engine per process: nothing else reads netCDF here) ---
        try {
            engine = std::make_unique<mal_abm_fast::Engine>(
                aoi, thread_climate, *rng, start_date,
                rollout_seeding, hosts_path,
                wind_field_path, transmission_params, warmup_bands,
                mal_abm_fast::PoolRunOptions{seed_rollout, lc_artifact_path});
        } catch (const std::exception& e) {
            throw std::runtime_error("rollout " + std::to_string(i) + " failed to build engine: " + e.what());
        }
        {   // swarm capacities of the scenario's sites (the file may give them, the inline world does)
            const auto* sc = seeding_config.scenario.get();
            bool any = false, all = true;
            if (sc) for (const auto& st : sc->swarm_sites) { any = any || st.capacity > 0; all = all && st.capacity > 0; }
            if (any && !all) throw std::runtime_error("config: swarm_sites: give 'capacity' to all the sites or to none");
            if (any) {
                std::vector<int64_t> caps;
                for (const auto& st : sc->swarm_sites) caps.push_back(st.capacity);
                engine->submodel_mutable().set_swarm_capacities(caps);
            }
        }
        // An inline world is readable before the first day: its pool cohorts are seeded now.
        if (c.has_world) {
            if (auto* pr = engine->pools_mutable()) pr->api_seed_now();
        }
        engine->set_max_population(max_population);
        engine->set_flight_threads(flight_threads);
        if (!heuristic_mode_arg.empty()) {
            engine->set_heuristic_mode(mal_abm_fast::parse_heuristic_mode(heuristic_mode_arg));
        }
        engine->set_record_reference(debug_files);
        try {
            // The model q is loaded whenever one is given (also in oracle mode: the reference
            // log then holds the pairs (q, truth) the package scores).
            if (!round_model_arg.empty()) {
                engine->load_round_model(round_model_arg);
            } else {
                std::string dir = round_model_dir_arg;
                if (dir.empty()) {
                    if (const char* env = std::getenv("MAL_ROUND_MODEL_DIR")) dir = env;
                }
                if (!dir.empty() && engine->heuristic_mode() == mal_abm_fast::HeuristicMode::APPROX) {
                    engine->load_round_model_dir(dir);
                }
            }
            engine->validate_heuristic();     // fail fast: approx needs the model q
        } catch (const std::exception& e) {
            throw std::runtime_error(e.what());
        }

        // -- debug instrumentation (M7.0 population-crash investigation)
        if (debug_population) {
            engine->set_debug_population(true);
        }

        // -- Rollout output path --------------------------------------
        // A world given inline may run without outputs (no `output`): nothing is written then.
        if (!output_path.empty()) rollout_path = rollout_output_path(output_path, i, n_rollouts);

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
            engine->set_foci_log_path(foci_path);
        }

        // -- Cohort log + GIF stats collection ------------------------
        // stats_history feeds both the cohort-log JSON and the native GIF
        // population panel, so it must be filled whenever either is active.
        collect_stats = !cohort_log_path.empty() || !gif_path.empty();
        if (collect_stats) {
            stats_history.reserve(static_cast<size_t>(days));
        }

        // -- Native GIF (plan 04) -------------------------------------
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
        if (debug_files) {
            std::filesystem::path stem_path(rollout_path);
            stem_path.replace_extension("");
            debug_writer = std::make_unique<mal_abm_fast::DebugParquetWriter>(stem_path.string());
        }
    }

    // What the command line writes after day d (0-based): the transmission log, the debug Parquet,
    // the cohort statistics, the GIFs, and the snapshots due that day.
    void after_day(int d) {
        auto& days = c.days;
        auto& year = c.year;
        auto& month = c.month;
        auto& snapshot_every = c.snapshot_every;
        auto& output_path = c.output_path;
        auto& enable_transmission = c.enable_transmission;
        auto& transmission_snapshot_every = c.transmission_snapshot_every;
        auto& start_date = c.start_date;
        auto& n_rollouts = c.n_rollouts;
        const int i = index;
        mal_abm_fast::Engine& eng = *engine;

        if (tx_debug_log && eng.transmission()) {
            tx_debug_log->record_day(
                d, start_date + std::chrono::days{d},
                eng.transmission()->last_day_stats(),
                eng.submodel().bite_ledger());
        }

        if (debug_writer) debug_writer->record_day(eng, d + 1);
        if (collect_stats) {
            stats_history.push_back(eng.last_day_stats());
        }
        if (gif_viz && gif_viz->ok()) {
            gif_viz->observe(eng, stats_history, d + 1, days);
        }
        if (gif_tx && gif_tx->ok()) {
            gif_tx->observe(eng, stats_history, d + 1, days);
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
            eng.snapshot(day_path, year, month,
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
            eng.snapshot_transmission(trans_day_path, year, month, d + 1,
                                      static_cast<int32_t>(seed_rollout),
                                      n_rollouts, i);
            std::cout << "abm_run: rollout " << i << "/" << n_rollouts
                      << " transmission day=" << (d + 1) << "/" << days
                      << " -> " << trans_day_path << std::endl;
        }
    }

    // What the command line writes at the end of the rollout: the GIFs, the cohort and transmission
    // logs, the debug Parquet, and the final snapshots.
    void finish() {
        if (c.output_path.empty())
            throw std::runtime_error("config: this run has no 'output': there is nothing to write");
        auto& days = c.days;
        auto& year = c.year;
        auto& month = c.month;
        auto& output_path = c.output_path;
        auto& enable_transmission = c.enable_transmission;
        auto& debug_files = c.debug_files;
        auto& cohort_log_path = c.cohort_log_path;
        auto& transmission_log_path = c.transmission_log_path;
        auto& n_rollouts = c.n_rollouts;
        const int i = index;
        mal_abm_fast::Engine& eng = *engine;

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
        if (!transmission_log_path.empty() && eng.transmission()) {
            const std::string rollout_trans_log =
                rollout_transmission_log_path(transmission_log_path, i, n_rollouts);
            mal_abm_fast::write_transmission_log(
                rollout_trans_log, eng.transmission()->history(), days);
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
                fail_run();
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
            eng.snapshot(rollout_path, year, month,
                         static_cast<int32_t>(seed_rollout),
                         n_rollouts, i);
            if (eng.pools() != nullptr) {
                std::filesystem::path metrics(rollout_path);
                metrics.replace_extension("");
                eng.write_pool_metrics(metrics.string() + "_pool_metrics.json");
            }
            {
                // Run manifest of the non-human bites (mode, model, cascade
                // version, seeds, round counters); the reference log with --debug.
                std::filesystem::path stem(rollout_path);
                stem.replace_extension("");
                eng.write_run_manifest(stem.string() + "_run_manifest.json", seed_rollout);
                if (debug_files) {
                    eng.write_reference_log(stem.string() + "_rounds_reference.jsonl");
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
                eng.snapshot_transmission(trans_path, year, month, days,
                                          static_cast<int32_t>(seed_rollout),
                                          n_rollouts, i);
                std::cout << "abm_run: rollout " << i << "/" << n_rollouts
                          << " transmission -> " << trans_path << std::endl;
            }
        } catch (const std::exception& e) {
            std::cerr << "abm_run: rollout " << i
                      << " snapshot failed: " << e.what() << "\n";
            fail_run();
        }
    }

};

RunSession::RunSession() : p_(std::make_unique<Impl>()) {}

RunSession::~RunSession() = default;

std::unique_ptr<RunSession> RunSession::create(const nlohmann::json& dict, int rollout_index, int n_rollouts) {
    std::unique_ptr<RunSession> session(new RunSession());
    build_config(dict, rollout_index, n_rollouts, session->p_->c);
    session->p_->index = rollout_index;
    session->p_->start();
    return session;
}

Engine& RunSession::engine() { return *p_->engine; }

int RunSession::days() const { return p_->c.days; }

const Config& RunSession::config() const { return p_->c; }

std::chrono::sys_days RunSession::start() const { return p_->c.start_date; }

void RunSession::after_day(int d) { p_->after_day(d); }

void RunSession::finish() { p_->finish(); }

}  // namespace mal_abm_fast
