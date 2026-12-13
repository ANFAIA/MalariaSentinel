// SPDX-License-Identifier: MIT
// run_config.hpp — the one configuration of an engine run.
//
// `Config` is filled from a typed dict (`Config::from_json`) at ONE place, driven by ONE declarative table
// of options (`option_table()`): name, type, default, range, required. The reading, the validation and the
// messages all come from that table. There are two exclusive ways to define the world of a run:
//   (A) by catalogue and files: `aoi`/`bbox`, `hosts`, `scenario`, `seeding_mode`, ...
//   (B) an inline `world` (bbox, pools, aquatic, swarm_sites, adults, people, z_fixed, population_limit),
//       turned into the same `ScenarioSpec` that (A) loads from a scenario file.
// A key of (A) that describes the world, given together with `world`, is an error that names both keys.
#pragma once

#include <chrono>
#include <cstdint>
#include <memory>
#include <optional>
#include <string>
#include <vector>

#include <nlohmann/json_fwd.hpp>

#include "mal_abm_fast/aoi.hpp"
#include "mal_abm_fast/climate.hpp"
#include "mal_abm_fast/seeding.hpp"
#include "mal_abm_fast/swarm_site_field.hpp"
#include "mal_abm_fast/transmission.hpp"

namespace mal_abm_fast {

struct Config {
    // ---- Read from the dict (the option table) ---------------------------------------------------------
    std::string aoi_slug;
    std::vector<double> bbox;                // W,S,E,N (empty = not given)
    std::string crs;
    int         resolution_m = 0;
    std::string scale_str;
    int         year = 0;
    int         month = 0;
    int         seed = 1;
    std::string scenario_path;
    std::string swarm_sites_path;
    int         days = 30;
    int         warmup_bands = 0;
    int         n_rollouts = 1;              // not an option: the argument of the constructor
    int         snapshot_every = 0;
    int64_t     max_population = 0;
    int         threads = 0;
    std::string env_path;
    std::string output_path;
    std::string lc_artifact_path;

    std::string seeding_mode;
    double      detection_radius_km = 5.0;
    int         n_detections = 3;
    int         n_adults_per_detection = 50;
    int         n_larvae_per_detection = 30;
    std::vector<DetectionPoint> detection_points;
    int32_t     seed_adults_per_patch = 30;
    int32_t     seed_immatures_per_patch = 270;
    double      host_seeding_radius_km = 5.0;

    std::string hosts_path;
    std::string wind_field_path;

    bool debug_population = false;
    std::string cohort_log_path;

    std::string gif_path;
    int gif_every = 1;
    int gif_fps = 6;
    int gif_max_width = 1280;

    bool   enable_transmission = false;
    bool   debug_files = false;
    std::string heuristic_mode_arg;          // "" = the YAML's
    std::string round_model_arg;
    std::string round_model_dir_arg;
    std::optional<bool> mobility;            // unset = the YAML's; false = the daily mobility off
    // The model values below keep the model_constants.yaml value unless the dict gives one.
    float  beta_hv = 0.0f;
    float  beta_vh = 0.0f;
    int    human_incubation_days = 0;
    int    human_infectious_days = 0;
    int    immunity_duration_days = 0;
    bool   enable_immunity = false;
    double initial_human_prevalence = 0.0;
    double initial_vector_infected_frac = 0.0;
    std::string human_seeding_mode;
    int    human_outbreak_day = 0;
    int    human_outbreak_foci = 3;
    double human_outbreak_cases = 50.0;
    double human_min_cell_pop = 50.0;
    double human_cluster_radius_km = 0.0;
    float  human_outbreak_min_density = 0.0f;
    double human_cluster_max_core_pop = 0.0;
    std::string human_foci_coords;
    float  transmission_focus_threshold = 0.0f;
    int    transmission_snapshot_every = 0;
    std::string transmission_log_path;

    // ---- The inline world (form B) ---------------------------------------------------------------------
    bool has_world = false;
    std::shared_ptr<const ScenarioSpec> world_spec;   // built from `world`; the same type a scenario file gives

    // ---- Settled by build_config: the objects and values the rollouts share -----------------------------
    SeedingConfig seeding_config;
    AOI aoi;
    TransmissionParams transmission_params;
    std::vector<std::string> rollout_swarm_path;
    std::vector<SwarmFieldRecipe> rollout_swarm_recipe;
    std::chrono::sys_days start_date;
    std::shared_ptr<ClimateEngine> shared_climate;
    int run_index = 0;
    int flight_threads = 1;

    Config();

    /// Fills `out` from `dict`: rejects an unknown key, a wrong type, a value out of range, a missing
    /// required key, a missing file and an ambiguous world, each with a message that names the key.
    /// Throws std::runtime_error ("config: ...").
    static void from_json(const nlohmann::json& dict, Config& out);
};

/// The documentation of the options, one line each, generated from the table.
std::string describe_options();

}  // namespace mal_abm_fast
