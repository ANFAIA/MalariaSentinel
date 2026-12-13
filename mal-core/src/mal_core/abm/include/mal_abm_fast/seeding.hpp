// SPDX-License-Identifier: MIT
// seeding.hpp — detection-based initial seeding for the ABM.
//
// The default constructor of `MosquitoSubmodel` (uniform seeding)
// distributes larvae evenly across every patch. That is convenient
// for warm starts but unrealistic: mosquitoes are first detected at
// specific surveillance points (a village, a trap, a sentinel site)
// and spread from there. This header introduces a small "build a
// list of per-patch seeding instructions" facility with three modes:
//
//   * `UNIFORM`        — legacy path. No instructions are emitted;
//                        the submodel seeds the SeedingConfig explicit
//                        per-patch counts (`build_uniform_seed_instructions`).
//                        patch (backward compatible).
//   * `RANDOM_VIABLE`  — pick N random patch_ids from the
//                        "viable" set (water_frac > min_water_frac AND
//                        twi > min_twi). Each chosen patch gets a
//                        configurable mix of adults and larvae.
//   * `EXPLICIT`       — user provides lat/lon points. For each
//                        point, find the nearest patch within
//                        `detection_radius_km` (Euclidean metric on
//                        the lon/lat grid; a proper geodesic metric
//                        is a future improvement).
//
// Each emitted `SeedInstruction` carries a (patch_id, row, col,
// lon, lat, n_adults, n_larvae) tuple. The adult count is placed
// with `eip_progress = EIP_THRESHOLD_GD()` so the new agents are
// ready to disperse on day 1. Larvae start at `eip_progress = 0`
// and must accumulate growing-degree-days before promotion.
#pragma once
#include <nlohmann/json_fwd.hpp>

#include <array>
#include <cstdint>
#include <map>
#include <memory>
#include <optional>
#include <string>
#include <vector>

#include "aquatic_stages.hpp"
#include "gonotrophic_cycle.hpp"
#include "pool_interfaces.hpp"
#include "prng.hpp"
#include "swarm_site_field.hpp"

namespace mal_abm_fast {

enum class SeedingMode {
    UNIFORM,        // explicit per-patch adult/immature counts (SeedingConfig)
    RANDOM_VIABLE,  // N random points from viable patches
    EXPLICIT,       // user-provided lat/lon
    HOST_WEIGHTED,  // N viable patches sampled ∝ nearby host abundance
                    // weighted by species host preferences (mirrors
                    // the cell attraction of the coordinator, no decay cap).
                    // Places the initial population where blood meals
                    // actually are; subsequent dispersal/oviposition
                    // behaviour is the model's own (M7.4.1 iteration).
    SCENARIO        // individuals with metric positions, read from a
                    // scenario JSON (plan 13.3). Requires `scenario`.
};

// ---------------------------------------------------------------------------
// Scenario specification (plan 13.2 / 13.3.1). One JSON file per scenario,
// loaded by `load_scenario_spec`. Every position is in metres of the AOI,
// origin = south-west corner of the bbox (plan 1). Strict parsing: unknown
// keys are an error, so a misspelt key cannot silently seed nothing.
// ---------------------------------------------------------------------------

// Mosquito individual. `x`/`y` are required; the rest default.
struct ScenarioAgent {
    double x = 0.0;
    double y = 0.0;
    AdultSex sex = AdultSex::FEMALE;
    GonotrophicState state = GonotrophicState::TENERAL;
    int32_t age_days = 0;
    bool infective = false;
    // Male layer (plan §8, Paso 8). `swarm_site_id`: a site id of `$.swarm_sites`
    // (or of the generated field), -1 = no site, kSwarmSitePending (default) =
    // the assignment rule of §8.2 draws it on day 1. `inseminated`: 1 = already
    // inseminated (a seeded individual; default 0).
    int32_t swarm_site_id = kSwarmSitePending;
    bool inseminated = false;
};

// Aquatic cohort of a scenario pool. `stage` is EGG, L1..L4 or PUPA.
struct ScenarioAquatic {
    AquaticStage stage = AquaticStage::EGG;
    uint8_t instar = 0;
    float development = 0.0f;
    int64_t count = 0;
    // The cohort is declared by the id of a scenario pool (the only form).
    int64_t pool_id = -1;
};

// Explicit breeding pool of a scenario (pool route only).
struct ScenarioPool {
    uint32_t id = 0;
    double x = 0.0;
    double y = 0.0;
    double area_m2 = 0.0;
    double xi = 0.0;
    PoolType type = PoolType::Open;
};

// Human individual. Declared and validated here; seeded by Paso 2.
struct ScenarioHuman {
    double x = 0.0;
    double y = 0.0;
    std::string state = "SUSCEPTIBLE";
    double timer_days = 0.0;
};

// Livestock individual. Declared and validated here; seeded by a later step.
struct ScenarioLivestock {
    double x = 0.0;
    double y = 0.0;
    std::string species = "cattle";
};

struct ScenarioSpec {
    std::string id;
    std::string mode = "report";      // "gate" | "report"
    uint64_t seed = 0;                // master seed; must equal --seed
    int32_t days = 0;
    std::vector<ScenarioAgent> agents;
    std::vector<ScenarioAquatic> aquatic;
    std::vector<ScenarioHuman> humans;
    std::vector<ScenarioLivestock> livestock;
    std::map<std::string, double> overrides;   // cascade keys, applied by the engine (Paso 5)

    // -- Male layer (plan §8, Paso 8). `swarm_sites`: the explicit swarm sites of
    // the scenario (they replace any generated field). `swarm_markers_per_km2`:
    // density of a field generated for the scenario (seed derived from the
    // scenario seed); absent = no field (the scenarios are the whole population).
    std::vector<SwarmSite> swarm_sites;
    std::optional<double> swarm_markers_per_km2;

    // -- Pool route (plan charcas-individuales, DIP section 2). All optional;
    // any of them requires the pool route. `females` are appended to
    // `agents` (the last `n_females` entries).
    std::vector<ScenarioPool> pools;           // explicit pools (no artefact is read)
    std::optional<double> z_fixed;             // constant moisture index of every cell
    std::vector<double> rain_series_mm;        // daily rain of every cell (length = days)
    std::vector<double> rain_sample_nights;    // rain_sample: the nightly depths to draw from
    std::optional<double> salinity_psu;        // salinity of every cell
    int32_t n_females = 0;
    int32_t observe_from_day = 0;              // first day of the pool water metrics

    bool has_pool_keys() const {
        bool pool_aquatic = false;
        for (const auto& a : aquatic) pool_aquatic = pool_aquatic || a.pool_id >= 0;
        return !pools.empty() || z_fixed.has_value() || !rain_series_mm.empty() ||
               !rain_sample_nights.empty() || salinity_psu.has_value() || n_females > 0 ||
               observe_from_day > 0 || pool_aquatic;
    }
};

// Parse and validate one scenario JSON. Throws std::runtime_error with the
// offending key path on any violation.
ScenarioSpec load_scenario_spec(const std::string& path);
// The same parse and validation on a JSON value already in memory; `source` names it in the messages.
// `load_scenario_spec` reads a file and calls this; the `world` of the engine config calls it too.
ScenarioSpec parse_scenario_spec(const nlohmann::json& root, const std::string& source);

// A scenario position resolved against the grid: the candidate-cell patch
// id (registered by the coordinator), the grid cell, and the EPSG:4326
// coordinates stored in the SoA (interim until Paso 5 moves the SoA to
// metric positions).
struct ScenarioCell {
    int32_t row = 0;
    int32_t col = 0;
    double  lon = 0.0;
    double  lat = 0.0;
};

// A user-supplied detection point. In EXPLICIT mode the (lat, lon)
// fields are required; in RANDOM_VIABLE / UNIFORM they are ignored.
// Per-point counts default to the global SeedingConfig defaults.
struct DetectionPoint {
    double  lat       = 0.0;
    double  lon       = 0.0;
    int32_t n_adults  = 500;
    int32_t n_larvae  = 200;
};

// Species host preference weights used by HOST_WEIGHTED seeding.
// Mirror of the SpeciesParams pref_* model attraction weights (plan §5.3).
// Defaults are ZERO on purpose: the canonical values live in the C++
// registry `species_params_for()` (species_params.cpp, literature-sourced)
// and the Engine always stamps them in from `species_params_` — the same
// object that drives runtime host-seeking. Zero defaults make an
// unfilled config fail loudly (nothing seeded) instead of silently
// seeding with stale copies of species constants.
struct HostPrefWeights {
    float human    = 0.0f;
    float cattle   = 0.0f;
    float goat     = 0.0f;
    float sheep    = 0.0f;
    float wildlife = 0.0f;
};

// Configuration for the detection-based seeding subsystem.
struct SeedingConfig {
    SeedingMode mode = SeedingMode::UNIFORM;

    // Paso 8: swarm_sites.json of the run (empty = no field unless the scenario
    // declares its own sites). The CLI generates and writes it when absent.
    std::string swarm_sites_path;
    // How the field was generated when the command line generated it (empty recipe otherwise).
    SwarmFieldRecipe swarm_recipe;

    // For RANDOM_VIABLE:
    int32_t n_detections         = 1;
    double  detection_radius_km  = 5.0;   // also used as max snap distance for EXPLICIT

    // For EXPLICIT:
    std::vector<DetectionPoint> detections;

    // For UNIFORM: explicit per-patch initial counts (contract 4.0 —
    // the retired init_frac × K_MAX product is replaced by direct
    // counts).
    int32_t n_adults_per_patch    = 30;
    int32_t n_immatures_per_patch = 270;

    // Per-detection defaults (apply to RANDOM_VIABLE; EXPLICIT can
    // override per-point via DetectionPoint).
    int32_t n_adults_per_detection = 500;
    int32_t n_larvae_per_detection = 200;

    // Viability filter (applies to RANDOM_VIABLE).
    float min_water_frac = 0.05f;
    float min_twi        = 8.0f;

    // For HOST_WEIGHTED:
    double host_weight_radius_km = 5.0;  // search radius around each patch
    // Review-a3 P1-4: the seeding-local scale mirror is GONE. This is an
    // engine-injected slot: engine.cpp always overwrites it with
    // the species daily_move_capacity_m (model_constants.yaml
    // species.<name>.daily_move_capacity_m) before the coordinator builds
    // instructions. No compiled default is allowed here.
    float host_weighting_scale_m = -1.0f;
    HostPrefWeights host_prefs;          // species host preferences

    // For SCENARIO: the parsed scenario; the engine rejects a mode of
    // SCENARIO without it. Shared so the config stays copyable.
    std::shared_ptr<const ScenarioSpec> scenario;
};

// Per-patch seeding instruction. Built by the coordinator and
// consumed by the submodel constructor. No adult cap: the requested
// counts are seeded verbatim (the M17.4 urban_capacity_factor and the
// K_MAX cap retired with plan 03-retirada-k-max).
struct SeedInstruction {
    int32_t row      = 0;
    int32_t col      = 0;
    double  lon      = 0.0;
    double  lat      = 0.0;
    int32_t n_adults = 0;
    int32_t n_larvae = 0;
    // NOTE: `n_larvae` is distributed across eggs + L1..L4 + pupae by
    // the submodel (age-structured seeding), so the field is really
    // "immatures"; the historical name is kept for continuity.
};

// Build a list of SeedInstructions from a SeedingConfig + habitat info.
//
//   (the candidate cells are the cells that hold a breeding pool; the
//   planners work on their arrays and emit no ids)
//   `patch_lonlat`     — per-candidate-cell [lon, lat].
//   `patch_rowcol`     — per-candidate-cell [row, col] (same order).
//   `rng`              — used for random selection in RANDOM_VIABLE mode.
//
// Returns an empty vector for UNIFORM mode (the submodel uses the
// SeedingConfig per-patch counts for every candidate patch).
//
// NOTE: the function is named `build_seed_instructions_for_patches`
// to avoid clashing with `CoordinatorModel::build_seed_instructions`,
// which is a higher-level wrapper that filters the habitat patches
// first and then calls this free function.
std::vector<SeedInstruction> build_seed_instructions_for_patches(
    const SeedingConfig& config,
    const std::vector<std::array<double, 2>>& patch_lonlat,
    const std::vector<std::array<int32_t, 2>>& patch_rowcol,
    Prng& rng);

// HOST_WEIGHTED mode builder.
//
// `cell_host_score` — flat (h × w) per-cell host attractiveness:
//   Σ_k hosts_k(x) · pref_k · indoor_mod · urban_mod   (no decay yet;
//   decay is applied per-patch below). Computed by the coordinator
//   from the HostLandscape using config.host_prefs.
//
// Patch weight W_p = Σ_{c within radius} score(c) · exp(-dist(p,c)/scale).
// Patches are sampled without replacement ∝ W_p (roulette with removal),
// up to config.n_detections; each chosen patch receives
// n_adults_per_detection adults + n_larvae_per_detection larvae.
// Patches with zero weight (no hosts within radius) are never sampled.
std::vector<SeedInstruction> build_seed_instructions_host_weighted(
    const SeedingConfig& config,
    const std::vector<std::array<double, 2>>& patch_lonlat,
    const std::vector<std::array<int32_t, 2>>& patch_rowcol,
    const std::vector<float>& cell_host_score,
    int32_t grid_h,
    int32_t grid_w,
    float cell_size_m,
    Prng& rng);

}  // namespace mal_abm_fast
