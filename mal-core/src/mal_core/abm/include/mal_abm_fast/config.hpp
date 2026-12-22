/**
 * SPDX-License-Identifier: MIT
 * config.hpp — single model-constants source for the C++ engine
 * (plan constants-yaml §4). mal-core/config/model_constants.yaml is the
 * ONLY source of shared py⇄C++ parameters. The loader:
 *
 *   * parses a PLAIN YAML SUBSET with a hand-written micro-parser
 *     (no yaml-cpp dependency; see config.cc SupportedSubsetData rules);
 *   * fails LOUDLY: missing keys are reported as a COMPLETE list,
 *     unknown keys (typos) are an error, wrong types are an error,
 *     duplicate keys inside the file are an error;
 *   * embeds NO default for any model key — the YAML is the source;
 *   * pre-transforms species weight rows by habitat NAME → ZoneId once
 *     at load time (the day-loop consumes a plain std::array);
 *   * derives num_persistent from habitat_types.dynamics (no
 *     "the first three are persistent" positional rule).
 *
 * singleton: load_config() reads once per process (env
 * MAL_MODEL_CONSTANTS overrides the default search).
 */
#pragma once

#include <array>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

#include "zone_id.hpp"

namespace mal_abm_fast {

/// Error raised by the configuration loader: model_constants.yaml is
/// missing keys, contains unknown keys, duplicates a key or gives a key
/// the wrong type.
struct ConfigError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

/// Frozen input/output contract versions, mirroring the `contracts:`
/// section of model_constants.yaml.
struct ContractsCfg {
    /// Version string of the environment NetCDF input contract; the value
    /// the ingest writer stamps on the file it produces
    /// (`contracts.env_nc`). Declared only: no code compares the file's
    /// attribute against it.
    std::string env_nc;
    /// Version string of the state COG + sidecar output contract; read at
    /// runtime by wire.hpp CONTRACT_VERSION() and written into the state
    /// sidecar (`contracts.cogs_state`).
    std::string cogs_state;
    /// Version string of the per-cell habitat registry contract; declared
    /// by Paso 4 and consumed from Paso 7 (`contracts.habitat`).
    std::string habitat;
};

/// Habitat configuration. The loader fills two instances of it: the
/// `habitat_types:` section (the habitat taxonomy and the persistent vs.
/// pluvial dynamics of each type) and the `habitat:` section (the
/// engine-side activation and candidate thresholds).
struct HabitatCfg {
    std::vector<std::string> types;                 ///< frozen order (py API)
    std::map<std::string, std::string> dynamics;    ///< persistent | pluvial
    size_t num_persistent = 0;                      ///< DERIVED at load
    std::array<bool, kNumZoneId> persistent_zone{}; ///< ZoneId→dynamics==persistent
};

/// Rain-driven state of the pluvial (seasonal) habitats: the shared
/// wetness factor z, in [0,1], that scales their availability
/// (`pluvial:` section of model_constants.yaml).
struct PluvialCfg {
    /// Rainfall depth (mm) that sets the scale of the wetness response
    /// z = z_dry + (1 - z_dry) * (1 - exp(-rain_mm / rain_scale_mm))
    /// (`pluvial.rain_scale_mm`).
    double rain_scale_mm = 0.0;
    /// Memory constant (days) of the dry decay of the wetness state,
    /// z_dry = z * exp(-delta_days / dry_memory_days)
    /// (`pluvial.dry_memory_days`).
    double dry_memory_days = 0.0;
    /// Length (days) of the model time step used when decaying the wetness
    /// state (`pluvial.delta_days`).
    double delta_days = 0.0;
    /// Initial value of the wetness state z at the start of a run (cold
    /// start), dimensionless in [0,1] (`pluvial.cold_start_z`).
    double cold_start_z = 0.0;
};

/// Stressors applied to the aquatic cohorts of a patch: desiccation driven
/// by the habitat-dry streak and washout driven by heavy rain
/// (`aquatic_stress:` section of model_constants.yaml).
struct AquaticStressCfg {
    /// Number of consecutive habitat-dry days tolerated before the
    /// desiccation stressor starts killing aquatic stages
    /// (`aquatic_stress.desicc_grace_days`).
    double desicc_grace_days = 0.0;
    /// Ceiling (1/day) of the daily desiccation mortality; the realised
    /// rate is this value times the exponential ramp in the dry-day streak
    /// (`aquatic_stress.desicc_base_daily`).
    double desicc_base_daily = 0.0;
    /// Rate (1/day) at which the desiccation ramp grows with each day past
    /// the grace period (`aquatic_stress.desicc_ramp_decay`).
    double desicc_ramp_decay = 0.0;
    /// Highest larval instar (index) still vulnerable to desiccation;
    /// instars above it are not affected by the desiccation stressor
    /// (`aquatic_stress.vulnerable_instar_max`).
    int vulnerable_instar_max = 0;
    /// Dry days of grace (d) before L3-L4 and pupae start to die in a dry pool
    /// (`aquatic_stress.desicc_late_grace_days`).
    double desicc_late_grace_days = 0.0;
    /// Daily mortality (1/d) of L3-L4 and pupae in a dry pool after the grace
    /// (`aquatic_stress.desicc_late_daily`).
    double desicc_late_daily = 0.0;
};

/// Corrections the built surface applies to the habitat potential
/// (`urban:` section of model_constants.yaml).
struct UrbanCfg {
    /// Dimensionless coefficient converting the built-surface fraction of a
    /// cell into the urban persistent habitat potential
    /// (H_urban = beta_urban * lc_built) (`urban.beta_urban`).
    double beta_urban = 0.0;
    /// Dimensionless coefficient by which the built-surface fraction
    /// reduces the rain-driven potential of the open pluvial habitat
    /// (`urban.rain_pools_built_damage`).
    double rain_pools_built_damage = 0.0;
};

/// One species' row of the `species:` section: habitat affinities, daily
/// activity, host preference and the tolerances that shape its range.
struct SpeciesRow {
    /// Species key as written in the YAML (the map key under `species:`);
    /// the canonical display name is resolved elsewhere.
    std::string name;
    std::array<double, kNumZoneId> weights{};   ///< name→ZoneId pre-transform
    /// v2 extension (plan v2 §1): behavioural physiological block.
    std::array<double, 4> activity_weights{};   ///< [DAY, EVENING, NIGHT, DAWN] Σ=1
    std::array<double, 5> pref{};               ///< HostType order (human, cattle,
                                                //  goat, sheep, wildlife→OTHER)
    /// [fracción] P_animal: probability that a human round is split to an
    /// animal in phase 2 of the two-phase mechanism (plan
    /// individualization-calibracion-picaduras §3); h = 1 − P_animal. It is
    /// ADJUSTED in E28 against the field h, not validated (`species.<name>.p_animal`).
    double p_animal = 0.0;
    /// Salinity (psu) at which the species' breeding-suitability multiplier
    /// equals 1 (`species.<name>.salinity_opt_ppt`).
    double salinity_opt_ppt = 0.0;
    /// Salinity (psu) above which the species cannot breed at all — the
    /// suitability multiplier is hard-capped to 0 there
    /// (`species.<name>.salinity_hi_tol_ppt`).
    double salinity_hi_tol_ppt = 0.0;
    /// Rate (1/psu) at which the breeding-suitability multiplier decays as
    /// the salinity rises above the optimum
    /// (`species.<name>.salinity_slope`).
    double salinity_slope = 0.0;
    /// [m] radio de activación por CO₂ (tramo ACTIVACIÓN de la cascada) [P] (`species.<name>.co2_activation_radius_m`).
    double co2_activation_radius_m = 0.0;
    /// [m] radio de rastreo olfativo de la pluma; banda 30–70 m, punto medio [P] (`species.<name>.olfactory_radius_m`).
    double olfactory_radius_m = 0.0;
    /// [m] radio de la banda de aproximación visual; banda 0,25–0,72 m, punto medio [P] (`species.<name>.visual_radius_m`).
    double visual_radius_m = 0.0;
    /// [m] radio terminal (contacto); banda 0,10–0,20 m, punto medio [P] (`species.<name>.terminal_radius_m`).
    double terminal_radius_m = 0.0;
    /// [m/s] velocidad propia de vuelo en busca; banda 0,225–0,45 m/s, punto medio [P] (`species.<name>.flight_speed_ms`).
    double flight_speed_ms = 0.0;
    /// [m] radio del disco de exploración (>= co2_activation_radius_m); banda 100–200 m [EP] (`species.<name>.exploration_range_m`).
    double exploration_range_m = 0.0;
    /// [m] longitud nominal del paso del paseo de exploración [EP] (`species.<name>.exploration_step_m`).
    double exploration_step_m = 0.0;
    /// [adimensional] correlación paso–paso del paseo de exploración [EP] (`species.<name>.exploration_step_correlation`).
    double exploration_step_correlation = 0.0;
    /// [1/paso de rastreo] probabilidad de perder la pluma y pasar a casting [EP] (`species.<name>.casting_probability`).
    double casting_probability = 0.0;
    /// [°] transversalidad del casting respecto al viento (90 ± 30) [EP] (`species.<name>.casting_angle_deg`).
    double casting_angle_deg = 0.0;
    /// [s] memoria de la pluma (segmentos de cast, Cummins 2012); banda 0,5–0,9 s, punto medio; la fila manda sobre integration.plume_memory_s [P] (`species.<name>.plume_memory_s`).
    double plume_memory_s = 0.0;
    /// [categórico] regla de orientación respecto al viento (contra el viento) [EP] (`species.<name>.anemotaxis_rule`).
    std::string anemotaxis_rule;
    /// [°] desviación máxima respecto a la dirección contra el viento (± grados) [EP] (`species.<name>.anemotaxis_deviation_deg`).
    double anemotaxis_deviation_deg = 0.0;
    /// [string] variables del campo de viento (100 m AGL, ERA5 6-horario); único nivel disponible [M] (`species.<name>.wind_reference`).
    std::string wind_reference;
    /// [m/s] umbral de bloqueo del avance contra el viento; por defecto = flight_speed_ms [EP] (`species.<name>.wind_block_threshold_ms`).
    double wind_block_threshold_ms = 0.0;
    /// [m] longitud máxima de trayectoria diaria (MDTpD), no desplazamiento neto; media de 486–695 m/día [P] (`species.<name>.daily_move_capacity_m`).
    double daily_move_capacity_m = 0.0;
    /// [h] DERIVADO: daily_move_capacity_m / flight_speed_ms / 3600; consumible por día; la fila manda sobre integration.directed_flight_budget_h [EP] (`species.<name>.directed_flight_budget_h`).
    double directed_flight_budget_h = 0.0;
    /// [µL] objetivo de una comida completa [EP] (`species.<name>.blood_meal_target_ul`).
    double blood_meal_target_ul = 0.0;
    /// [µL] objetivo de la primera comida (> blood_meal_target_ul: hacen falta dos comidas) [EP] (`species.<name>.first_cycle_target_ul`).
    double first_cycle_target_ul = 0.0;
    /// [µL] media del volumen tomado por comida [EP] (`species.<name>.blood_meal_size_ul`).
    double blood_meal_size_ul = 0.0;
    /// [µL] volumen mínimo de una comida válida [EP] (`species.<name>.meal_size_min_ul`).
    double meal_size_min_ul = 0.0;
    /// [días] ventana postprandial tras alcanzar el objetivo [EP] (`species.<name>.blood_meal_refractory_days`).
    double blood_meal_refractory_days = 0.0;
    /// [huevos/µL] huevos por µL de sangre acumulada; 0,5 µL dan ≈112 huevos (puesta medida 111,67 ± 5,36) [EP] (`species.<name>.eggs_per_ul`).
    double eggs_per_ul = 0.0;
    /// [1/día] supervivencia diaria en arresto ovárico; 212·ln(0,986) ⇒ 0,05 a los 212 días de estivación [EP] (`species.<name>.arrested_daily_survival`).
    double arrested_daily_survival = 0.0;
    /// [booleano] la especie estiva (arresto ovárico); sin evidencia en funestus, melas y stephensi [EP] (`species.<name>.aestivation_supported`).
    bool aestivation_supported = false;
    /// [fracción] fracción de machos al emerger; neutral por defecto (la evidencia apunta a sesgo macho, Vielma et al. 2026) [EP] (`species.<name>.male_ratio`).
    double male_ratio = 0.0;
    /// [1/día] supervivencia diaria del macho (0,773 ± 0,094, Epopa et al. 2017); separada de la hembra [M] (`species.<name>.male_daily_survival`).
    double male_daily_survival = 0.0;
};

/// Species section of the configuration: the active species, the single
/// Beverton-Holt capacity constant, and the per-species rows keyed by name.
struct SpeciesCfg {
    /// Key of the species row used as the engine's default parameter set
    /// (species_params.hpp, coordinator) and as the fallback of the species
    /// registry (`species.default_species`).
    std::string default_species;
    std::map<std::string, SpeciesRow> rows;     ///< named rows, by NAME
    /// Habitat affinities (fraction per habitat type, Σ=1) of the
    /// species-neutral row, used by runs that select no explicit species
    /// (`species.neutral.weights`).
    std::array<double, kNumZoneId> neutral_weights{};
};

/// Geodesic constants used to convert between metric distances and
/// degrees (`geodesy:` section of model_constants.yaml).
struct GeodesyCfg {
    /// Mean Earth radius (m) used by the AOI and the geodesic conversions
    /// of the dispersal kernel (`geodesy.earth_radius_m`).
    double earth_radius_m = 0.0;
    /// Metres per degree of latitude (m/°). Derived: the engine computes it as
    /// pi * earth_radius_m / 180 (kMetresPerDegLat); the value is only checked
    /// against that formula (`geodesy.metres_per_deg_lat`).
    double metres_per_deg_lat = 0.0;
};

/// Input-side constants of the ingest stage: the NoData sentinel, the
/// coastal band and the masking/threshold rules applied while the
/// environment NetCDF is written. Several of them are consumed by the
/// Python writer, not by the engine (`ingest:` section of
/// model_constants.yaml).
struct IngestCfg {
    /// Float NoData sentinel written into the environment NetCDF and the
    /// COGs, and recognised when they are read back
    /// (`ingest.nodata_sentinel`).
    double nodata_sentinel = 0.0;
    /// Integer mirror of the NoData sentinel, used by the label-mode
    /// (categorical) writers (`ingest.nodata_sentinel_int`).
    int nodata_sentinel_int = 0;
    /// Fraction of the indoor host fraction attributed to residential cells
    /// when the building fraction is unavailable
    /// (`ingest.residential_from_indoor_frac`).
    double residential_from_indoor_frac = 0.0;
    /// Width of the coastal band that keeps its JRC water (historical name:
    /// it no longer dilates the land mask; see coastline.py sea_mask()).
    double coastline_buffer_m = 0.0;
    /// GSHHG resolution code for the coastline artifact: c/l/i/h/f.
    std::string coastline_resolution = "f";
    /// Land fraction below which an AOI cell counts as water.
    double sea_water_floor = 0.05;
    /// Default cell size (m) of the simulation grid when the run does not
    /// override the AOI resolution (`ingest.cell_size_hint_m`).
    double cell_size_hint_m = 0.0;
    /// Minimum radius (in cells) of the morphological dilation applied to
    /// the land/ocean masks (`ingest.min_dilation_radius_cells`). Loaded
    /// into this struct but read by no engine code.
    int min_dilation_radius_cells = 0;
    /// Maximum NoData fraction of a cell for it to count as valid
    /// (`ingest.fill_frac_valid_max`).
    double fill_frac_valid_max = 0.0;
    /// Land-fraction threshold of the ocean mask
    /// (`ingest.ocean_mask_threshold`). Loaded into this struct but read by
    /// no engine code.
    double ocean_mask_threshold = 0.0;
    /// Land-fraction threshold of the land mask (`ingest.land_mask_threshold`).
    /// Loaded into this struct but read by no engine code.
    double land_mask_threshold = 0.0;
    /// Tolerance (counts) below which a valid-pixel count is treated as zero
    /// (`ingest.valid_count_epsilon`).
    double valid_count_epsilon = 0.0;
    /// Maximum implicit step (degrees) allowed when reconstructing a grid
    /// expressed in degrees (`ingest.grid_degrees_step_max`).
    int grid_degrees_step_max = 0;
    /// zlib compression level used when writing the environment NetCDF — a
    /// file-format setting, not a model parameter
    /// (`ingest.nc_compression_level`).
    int nc_compression_level = 0;
};

/// Adult survival model: the Lardeux thermal Gaussian evaluated for every
/// adult on every day (`adults:` section of model_constants.yaml).
struct AdultsCfg {
    /// Basal daily survival probability of an adult female, used as the
    /// constant factor of the thermal Gaussian and as the survival when no
    /// temperature is available. The name is historical: the value is a
    /// survival probability per day, not a mortality rate
    /// (`adults.daily_mort_basal`).
    double daily_mort_basal = 0.0;
    /// Temperature (°C) at which the survival Gaussian peaks
    /// (`adults.opt_c`).
    double opt_c = 0.0;
    /// Standard deviation (°C) of the survival Gaussian (`adults.sigma_c`).
    double sigma_c = 0.0;
    /// Upper clamp (fraction in [0,1]) applied to the daily survival
    /// probability p_d (`adults.mort_cap`).
    double mort_cap = 0.0;
    /// Lower clamp (fraction in [0,1]) applied to the daily survival
    /// probability p_d (`adults.mort_floor`).
    double mort_floor = 0.0;
};

/// Degree-day model of the extrinsic incubation period of the parasite
/// (`eip:` section of model_constants.yaml).
struct EipCfg {
    /// Thermal base temperature (°C) of the degree-day accumulation: the
    /// daily increment is max(0, T - base_c) (`eip.base_c`).
    double base_c = 0.0;
    /// Accumulated degree-days (°C·days) the parasite must reach before
    /// the vector becomes infectious (`eip.threshold_gd`).
    double threshold_gd = 0.0;
};

/// Ross–Macdonald transmission parameters: the human SEI compartments and
/// the two bite-rate terms (`transmission:` section of
/// model_constants.yaml).
struct TransmissionCfg {
    /// Probability that an infectious human infects a vector per blood
    /// meal (`transmission.beta_hv`).
    double beta_hv = 0.0;
    /// Probability that an infectious vector infects a human per blood meal
    /// (`transmission.beta_vh`).
    double beta_vh = 0.0;
    /// Length (days) of the human incubation period, from infection to
    /// infectiousness (`transmission.human_incubation_days`).
    int human_incubation_days = 0;
    /// Length (days) a human remains infectious before recovering or
    /// entering the immune state (`transmission.human_infectious_days`).
    int human_infectious_days = 0;
    /// Length (days) of immunity after recovery; consulted only when
    /// immunity is enabled for the run
    /// (`transmission.human_immunity_days`).
    int human_immunity_days = 0;
    /// Initial fraction of the human population placed in the infectious
    /// state by the legacy uniform-initialisation mode
    /// (`transmission.initial_human_prevalence`).
    double initial_human_prevalence = 0.0;
    /// Initial fraction of adult females placed in the infectious state
    /// (`transmission.initial_vector_infected_frac`).
    double initial_vector_infected_frac = 0.0;
};

/// Thermal response curves: the aquatic development rates and the
/// temperature-dependent egg production rate (`thermal:` section of
/// model_constants.yaml).
struct ThermalCfg {
    /// Peak of the egg-production-rate curve (eggs per female per day),
    /// reached at efd_topt_c (`thermal.efd_max_eggs_per_day`).
    double efd_max_eggs_per_day = 0.0;
    /// Lower temperature threshold (°C) of the egg-production curve, where
    /// the rate falls to zero (`thermal.efd_tmin_c`).
    double efd_tmin_c = 0.0;
    /// Upper temperature threshold (°C) of the egg-production curve, where
    /// the rate falls to zero (`thermal.efd_tmax_c`).
    double efd_tmax_c = 0.0;
    /// Temperature (°C) at which the egg-production curve is maximal; used
    /// to normalise the birth-rate modifier to 1 (`thermal.efd_topt_c`).
    double efd_topt_c = 0.0;
    /// Lower threshold (°C) of the Brière-1 egg-development curve, below
    /// which eggs do not develop (`thermal.egg_development_tmin_c`).
    double egg_development_tmin_c = 0.0;
    /// Upper threshold (°C) of the Brière-1 egg-development curve, above
    /// which eggs do not develop (`thermal.egg_development_tmax_c`).
    double egg_development_tmax_c = 0.0;
    /// Scale coefficient a of the Brière-1 egg-development rate
    /// a * T * (T - T_L) * sqrt(T_H - T) (`thermal.egg_development_scale`).
    double egg_development_scale = 0.0;
    /// Lower threshold (°C) of the quadratic larval-development curve,
    /// below which larvae do not develop
    /// (`thermal.larva_development_tmin_c`).
    double larva_development_tmin_c = 0.0;
    /// Upper threshold (°C) of the quadratic larval-development curve,
    /// above which larvae do not develop
    /// (`thermal.larva_development_tmax_c`).
    double larva_development_tmax_c = 0.0;
    /// Scale coefficient a of the quadratic larval-development rate
    /// a * (T - T_L) * (T_H - T) (`thermal.larva_development_scale`).
    double larva_development_scale = 0.0;
    /// Lower threshold (°C) of the Brière-1 pupal-development curve, below
    /// which pupae do not develop (`thermal.pupa_development_tmin_c`).
    double pupa_development_tmin_c = 0.0;
    /// Upper threshold (°C) of the Brière-1 pupal-development curve, above
    /// which pupae do not develop (`thermal.pupa_development_tmax_c`).
    double pupa_development_tmax_c = 0.0;
    /// Scale coefficient a of the Brière-1 pupal-development rate
    /// a * T * (T - T_L) * sqrt(T_H - T) (`thermal.pupa_development_scale`).
    double pupa_development_scale = 0.0;
};

/// Gonotrophic cycle parameters: blood-feeding success, the egg-batch draw
/// and the post-feed resting time (`gonotrophic:` section of
/// model_constants.yaml).
struct GonotrophicCfg {
    /// Days (rounded up) a female needs to mature her eggs once the first
    /// gonotrophic cycle is over (`gonotrophic.cycle_duration_days`).
    double cycle_duration_days = 0.0;
    /// Days (rounded up) a female needs to mature the eggs of her first
    /// gonotrophic cycle (`gonotrophic.first_cycle_days`).
    double first_cycle_days = 0.0;
    /// Probability (fraction in [0,1]) that a probing female obtains a
    /// blood meal and enters the BLOOD_FED state
    /// (`gonotrophic.feeding_success_rate`).
    double feeding_success_rate = 0.0;
    /// Mean number of eggs of the binomial batch drawn at each oviposition
    /// (`gonotrophic.egg_batch_mean`).
    int egg_batch_mean = 0;
    /// Number of trials of the binomial egg-batch draw; the per-trial
    /// probability is egg_batch_mean / egg_batch_n
    /// (`gonotrophic.egg_batch_n`).
    int egg_batch_n = 0;
    /// Lower clamp (eggs) applied to the drawn egg batch
    /// (`gonotrophic.egg_batch_min`).
    int egg_batch_min = 0;
    /// Upper clamp (eggs) applied to the drawn egg batch
    /// (`gonotrophic.egg_batch_max`).
    int egg_batch_max = 0;
    /// Resting time (days, rounded to whole days) between blood feeding and
    /// the start of egg maturation (`gonotrophic.resting_duration_days`).
    double resting_duration_days = 0.0;
    /// When true (default), a female that takes a blood meal without being
    /// inseminated stays HOST_SEEKING: no digestion, no egg maturation, no
    /// oviposition, so she keeps seeking hosts (`gonotrophic.require_insemination`).
    bool require_insemination = true;
};

/// Movement of the adult stage: local diffusion, wind-driven migration and
/// the night window during which they occur (`dispersal:` section of
/// model_constants.yaml).
struct DispersalCfg {
    /// Probability (per day) that an adult migrates with the wind
    /// (`dispersal.wind_migration_prob`).
    double wind_migration_prob = 0.0;
    /// Duration (h) of the wind-driven flight (`dispersal.wind_flight_hours`).
    double wind_flight_hours = 0.0;
    /// Probability (fraction in [0,1]) that an adult survives the
    /// wind-driven flight (`dispersal.wind_survival`).
    double wind_survival = 0.0;
    /// Self-propelled flight speed (m/s) added to the wind speed during
    /// migration (`dispersal.wind_self_speed_ms`).
    double wind_self_speed_ms = 0.0;
    /// Hour of the day (0-23) at which the wind flight is triggered
    /// (`dispersal.flight_hour`).
    int flight_hour = 0;
    /// First hour (0-23) of the night window in which wind migration and
    /// the multirate schedule apply (`dispersal.night_start_hour`).
    int night_start_hour = 0;
    /// Exclusive last hour (0-23) of the night window; when it is not
    /// greater than night_start_hour the window wraps around midnight
    /// (`dispersal.night_end_hour`).
    int night_end_hour = 0;
};

/// Host-seeking behaviour: the engine-level attraction terms and the
/// detection geometry (`host_seeking:` section of model_constants.yaml).
/// The per-species plume scale and radius live in the species rows.
struct HostSeekingCfg {
    /// Maximum number of days a female can go without feeding before she
    /// dies of starvation (`host_seeking.starvation_days`).
    int starvation_days = 0;
    /// Additive term (dimensionless) added to a host cell's attraction in
    /// proportion to its indoor fraction
    /// (`host_seeking.indoor_attraction_add`).
    double indoor_attraction_add = 0.0;
    /// Additive term (dimensionless) scaling the attraction by the
    /// urbanicity of the cell (`host_seeking.urbanicity_add`).
    double urbanicity_add = 0.0;
    /// Indoor fraction (in [0,1]) assigned to urban cells of the host
    /// landscape (`host_seeking.indoor_fraction_urban`).
    double indoor_fraction_urban = 0.0;
    /// Indoor fraction (in [0,1]) assigned to rural cells of the host
    /// landscape (`host_seeking.indoor_fraction_rural`).
    double indoor_fraction_rural = 0.0;
    /// Phase-1 heuristic of the two-phase non-human biting mechanism:
    /// "approx" (the default, decision 19: the trained model q of the calibration
    /// package, stage C2; refused without a model) or "oracle" (the full cascade
    /// decides the human round; calibration and mobility-off runs). Recorded in
    /// the run manifest (`host_seeking.heuristic_mode`).
    std::string heuristic_mode;
    /// [m] R_a, search radius of a female without people (D-F:
    /// lambda = rho_cell * pi * R_a^2; assumption S2) (`host_seeking.animal_search_radius_m`).
    double animal_search_radius_m = 0.0;
    /// [m] Radius of the uniform-disc jump towards the animal in phase 2
    /// (`host_seeking.animal_jump_radius_m`).
    double animal_jump_radius_m = 0.0;
    /// [dimensionless] r-bar, reference animals/people ratio of the density
    /// multiplier m = r_c / r-bar (`host_seeking.animal_ratio_reference`).
    double animal_ratio_reference = 0.0;
};

/// Search for a breeding site: the attraction plume and the geometry of
/// the search (`oviposition:` section of model_constants.yaml).
struct OvipositionCfg {
    /// Maximum number of days a female keeps searching for a breeding site
    /// before giving up (`oviposition.timeout_days`).
    int timeout_days = 0;
    /// Perception radius r_p (m) of a gravid female for breeding pools
    /// (`oviposition.perception_radius_m`).
    double perception_radius_m = 0.0;
    /// Weight (in (0,1]) of a pool at distance r_p relative to one at distance 0;
    /// fixes the decay scale s = r_p/ln(1/edge_weight) (`oviposition.edge_weight`).
    double edge_weight = 0.0;
    /// Weight W_0 of the "none" option in the choice (`oviposition.none_weight`).
    double none_weight = 0.0;
};

/// Mortality and density dependence of the aquatic stages
/// (`aquatic_stages:` section of model_constants.yaml).
struct AquaticStagesCfg {
    /// Daily mortality rate (1/day) applied to the eggs of every patch
    /// (`aquatic_stages.egg_daily_mort`).
    double egg_daily_mort = 0.0;
    /// Daily mortality rate (1/day) applied to the pupae of every patch
    /// (`aquatic_stages.pupa_daily_mort`).
    double pupa_daily_mort = 0.0;
    /// Index of the last (most advanced) larval instar the engine tracks,
    /// e.g. L4 (`aquatic_stages.last_larval_instar`).
    int last_larval_instar = 0;
    /// Salinity (psu) assumed for a water body whose salinity measurement
    /// is missing — the freshwater anchor, which yields a suitability of 1
    /// (`aquatic_stages.salinity_missing_psu`).
    double salinity_missing_psu = 0.0;
};

/// Individual breeding-pool registry (`pools:` section).
struct PoolsCfg {
    /// Candidate-site density (sites/km2) (`pools.n0_per_km2`).
    double n0_per_km2 = 0.0;
    /// Mean of ln(area in m2) (`pools.area_ln_mu`).
    double area_ln_mu = 0.0;
    /// Standard deviation of ln(area) (`pools.area_ln_sigma`).
    double area_ln_sigma = 0.0;
    /// Lower truncation of the area (m2) (`pools.area_min_m2`).
    double area_min_m2 = 0.0;
    /// Upper truncation of the area (m2) (`pools.area_max_m2`).
    double area_max_m2 = 0.0;
    /// Gaussian correlation rho_c between the area percentile and the
    /// persistence threshold (`pools.area_xi_correlation`).
    double area_xi_correlation = 0.0;
    /// Side of the generation block in degrees (`pools.block_degrees`).
    double block_degrees = 0.0;
    /// Minimum water or wetland fraction of a block to create its permanent
    /// pool (`pools.water_block_min_fraction`).
    double water_block_min_fraction = 0.0;
    /// Width of the shoreline strip that is breeding habitat in permanent water
    /// (`pools.shoreline_width_m`).
    double shoreline_width_m = 0.0;
};

/// Whole-phase Beverton-Holt larval competition (`larva:` section).
struct LarvaCfg {
    /// Basal survival to pupation s0 (`larva.survival_s0`).
    double survival_s0 = 0.0;
    /// Capacity per square metre kappa (larvae/m2) (`larva.capacity_per_m2`).
    double capacity_per_m2 = 0.0;
};

/// Larval loss by rainfall (`rain_loss:` section).
struct RainLossCfg {
    /// Maximum excess loss l_max (`rain_loss.l_max`).
    double l_max = 0.0;
    /// Rain scale Q_ref (mm) (`rain_loss.q_ref`).
    double q_ref = 0.0;
    /// Relative loss of L1 (`rain_loss.stage_ratio_l1`).
    double stage_ratio_l1 = 0.0;
    /// Relative loss of L2 (`rain_loss.stage_ratio_l2`).
    double stage_ratio_l2 = 0.0;
    /// Relative loss of L3 (`rain_loss.stage_ratio_l3`).
    double stage_ratio_l3 = 0.0;
    /// Relative loss of L4 (`rain_loss.stage_ratio_l4`).
    double stage_ratio_l4 = 0.0;
    /// Relative loss of eggs (`rain_loss.egg_ratio`).
    double egg_ratio = 0.0;
    /// Relative loss of pupae (`rain_loss.pupa_ratio`).
    double pupa_ratio = 0.0;
};

/// Merge tolerances of the per-pool sub-cohorts (`cohort:` section).
struct CohortCfg {
    /// Maximum difference of development fraction to merge (`cohort.merge_tolerance`).
    double merge_tolerance = 0.0;
    /// Maximum difference of ln p to merge (`cohort.merge_lnp_tolerance`).
    double merge_lnp_tolerance = 0.0;
};

/// Time integration of the movement cascade (`integration:` section).
struct IntegrationCfg {
    /// [h] Duration of the phases [DAY, EVENING, NIGHT, DAWN]; they add up
    /// to 24 h (`integration.phase_duration_hours`).
    std::array<double, 4> phase_duration_hours{};
    /// [h] DERIVADO: 590 m / flight_speed_ms / 3600; valor por defecto, la fila de especie manda [EP] (`integration.directed_flight_budget_h`).
    double directed_flight_budget_h = 0.0;
    /// [s] paso del micro-integrador terminal (25 Hz, Nyquist sobre el giro de 0,08 s) [EP] (`integration.dt_terminal_s`).
    double dt_terminal_s = 0.0;
    /// [s] paso del micro-integrador en la banda olfativa [EP] (`integration.dt_olfactory_s`).
    double dt_olfactory_s = 0.0;
    /// [s] memoria de la pluma por defecto (Cummins 2012); la fila de especie manda [P] (`integration.plume_memory_s`).
    double plume_memory_s = 0.0;
    /// [mm/s] velocidad máxima del gate de aterrizaje (Hinze 2021) [P] (`integration.landing_speed_mm_s`).
    double landing_speed_mm_s = 0.0;
    /// [s] tiempo que se mantiene el gate de aterrizaje (Hinze 2021) [P] (`integration.landing_speed_hold_s`).
    double landing_speed_hold_s = 0.0;
};

/// Male layer and mating (`mating:` section).
struct MatingCfg {
    /// [fracción] fracción de machos del enjambre que se aparean por noche (0,072 ± 0,0095, Diabaté 2011) [P] (`mating.p_mate_male_fraction`).
    double p_mate_male_fraction = 0.0;
    /// [pares/individuo] pares por individuo de ambos sexos y enjambre; cota de sensibilidad 0,084–0,25 (Ouédraogo 2025), no comparable con p_mate_male_fraction [M] (`mating.p_mate_pairs_per_individual`).
    double p_mate_pairs_per_individual = 0.0;
    /// [adimensional] exponente de la ley de eficiencia por tamaño de enjambre; banda 0–1 [EP] (`mating.p_mate_size_exponent`).
    double p_mate_size_exponent = 0.0;
    /// [machos/enjambre] tamaño de referencia de la ley de eficiencia [EP] (`mating.male_swarm_reference_size`).
    double male_swarm_reference_size = 0.0;
    /// [probabilidad por macho y hembra] capacidad de detección del macho sobre una hembra que llega al enjambre; calibrada con Diabaté 2009 [EP] (`mating.male_detection_q`).
    double male_detection_q = 0.0;
    /// [m] separación mínima entre marcadores del campo de sitios (disco de Poisson); 11,32 m del mismo compuesto (Ouédraogo 2025) [M] (`mating.swarm_min_separation_m`).
    double swarm_min_separation_m = 0.0;
    /// [m] zona de presencia y de aterrizaje (Z = radio del enjambre + distancia de detección; Feugère 2021, Iacomelli 2026) (`mating.swarm_capture_radius_m`).
    double swarm_capture_radius_m = 0.0;
    /// [m] tramo olfativo del enjambre en la cascada (§4.1, etapa 8c); banda 10–70 [EP] (`mating.swarm_olfactory_radius_m`).
    double swarm_olfactory_radius_m = 0.0;
    /// [m] tramo visual del enjambre en la cascada (§4.1, etapa 8c); banda 1–20 [EP] (`mating.swarm_visual_radius_m`).
    double swarm_visual_radius_m = 0.0;
    /// [adimensional] w_enjambre de la ruleta frente a pref.human en empate (etapa 8c); banda 0,1–3 [EP] (`mating.swarm_attraction_weight`).
    double swarm_attraction_weight = 0.0;
    /// [adimensional] β de (M/male_swarm_reference_size)^β sobre w_enjambre (etapa 8c); banda 0–1 [EP] (`mating.swarm_attraction_size_exponent`).
    double swarm_attraction_size_exponent = 0.0;
    /// [fracción] factor de oferta masculina de un enjambre local sin marcador (Kaiser 2021) [EP] (`mating.local_swarm_male_offer_factor`).
    double local_swarm_male_offer_factor = 0.0;
    /// [hembras/macho/noche] máximo de hembras por macho y noche: 3 (Ekechukwu & Tripet 2019, citando a Ekechukwu et al. 2015 G3, laboratorio); en tesis 3, 5 y 10 en laboratorio; sin medida de campo [M] (`mating.male_females_per_night_max`).
    int male_females_per_night_max = 0;
    /// [enjambres/km²] densidad general del campo de sitios, uniforme en el AOI. [P] Diabaté et al. 2011, BMC Evol Biol 11:184 (doi:10.1186/1471-2148-11-184), fig. 1: 190 enjambres en 760 × 340 m (la figura da 736/km²; 775 implica 0,245 km², pendiente de verificar). [EP] la generalización del núcleo de aldea a todo el AOI es decisión del autor (`mating.swarm_markers_per_km2`).
    double swarm_markers_per_km2 = 0.0;
    /// [string] procedencia del campo de sitios; la fija el escenario [EP] (`mating.swarm_markers_source`).
    std::string swarm_markers_source;
    /// [machos] media del tamaño pico de enjambre. [P] Diabaté et al. 2011, BMC Evol Biol 11:184 (doi:10.1186/1471-2148-11-184), fig. 3A (μ = 240). No normal (KS D = 0,15): resumen y diagnóstico, no muestreo normal (`mating.swarm_size_peak_mean`).
    double swarm_size_peak_mean = 0.0;
    /// [machos] desviación típica del tamaño pico. [P] Diabaté et al. 2011, fig. 3A (σ = 188) (`mating.swarm_size_peak_sd`).
    double swarm_size_peak_sd = 0.0;
    /// [machos] máximo observado del tamaño pico. [P] Diabaté et al. 2011, fig. 3A (±20 por lectura visual). Máximo observado, no tope biológico (`mating.swarm_size_peak_max_observed`).
    double swarm_size_peak_max_observed = 0.0;
    /// [cópulas/macho/noche] pendiente cópulas-machos. [P] Diabaté et al. 2011, Table 3 (0,072, SE 0,0095) (`mating.pairs_per_male_slope`).
    double pairs_per_male_slope = 0.0;
    /// [cópulas/enjambre] intercepto de cópulas = 4,1 + 0,072·machos. [P] Diabaté et al. 2011, fig. 5A (`mating.pairs_intercept`).
    double pairs_intercept = 0.0;
    /// [m] radio del enjambre (95 % de los machos). [P] Feugère et al. 2021, doi:10.1098/rsif.2021.0121, sección 3.5 (0,5 m para 1 000 machos); corroborado por Iacomelli et al. 2026, doi:10.1038/s41598-026-59111-8 (0,19–0,45 m) (`mating.swarm_radius_m`).
    double swarm_radius_m = 0.0;
    /// [m] distancia a la que un macho detecta a una hembra en vuelo. [P] Iacomelli et al. 2026 (10–20 cm, citando a Göpfert & Robert 2000); Feugère et al. 2021 (pocos cm a ~0,1 m) (`mating.male_female_detection_distance_m`).
    double male_female_detection_distance_m = 0.0;
};
/// Daily mobility of people by phase and sex (`mobility:` section; plan
/// individualization-paso-2d, section 4.4). Phase order DAY, EVENING, NIGHT,
/// DAWN (the order of `activity_weights`); sex order 0 = female, 1 = male.
/// Ranges are validated in Python only (config_validation.py).
struct MobilityCfg {
    /// [m] radius R of the uniform-disc displacement (`mobility.out_radius_person_m`).
    double out_radius_person_m = 0.0;
    /// [fraction] male fraction when a cell has no WorldPop value (`mobility.male_fraction_default`).
    double male_fraction_default = 0.0;
    /// [fraction] people away from home, `[phase][sex]` (`mobility.out_fraction.<PHASE>.<sex>`).
    std::array<std::array<double, 2>, 4> out_fraction{};
    /// [fraction] people at home that are inside the dwelling, per phase (`mobility.indoor_fraction.<PHASE>`).
    std::array<double, 4> indoor_fraction{};
};

/// The whole parsed and validated model configuration: one member per
/// top-level section of model_constants.yaml.
struct ModelConfig {
    /// Schema version of model_constants.yaml; changing a frozen contract
    /// requires bumping it (`version`).
    int version = 0;
    /// The `contracts:` section — the frozen input/output contract versions.
    ContractsCfg contracts;
    /// The `habitat_types:` section — the habitat taxonomy, the
    /// persistent/pluvial dynamics of each type and the zone masks derived
    /// from them.
    HabitatCfg habitat_types;
    /// The `pluvial:` section — the rain-driven wetness state of the
    /// seasonal habitats.
    PluvialCfg pluvial;
    /// The `aquatic_stress:` section — desiccation and rain washout.
    AquaticStressCfg aquatic_stress;
    /// The `urban:` section — built-surface corrections to the habitat
    /// potential.
    UrbanCfg urban;
    /// The `species:` section — the species rows, the active species and
    /// the capacity constant.
    SpeciesCfg species;
    /// The `geodesy:` section — Earth radius and the degrees-to-metres
    /// conversion.
    GeodesyCfg geodesy;
    /// The `ingest:` section — input-side constants and thresholds.
    IngestCfg ingest;
    /// The `adults:` section — the adult survival model.
    AdultsCfg adults;
    /// The `eip:` section — the degree-day incubation model.
    EipCfg eip;
    /// The `transmission:` section — human–vector transmission parameters.
    TransmissionCfg transmission;
    /// The `dispersal:` section — adult movement and the night window.
    DispersalCfg dispersal;
    /// The `host_seeking:` section — host-seeking behaviour.
    HostSeekingCfg host_seeking;
    /// The `integration:` section — phase clock and micro-integrator steps.
    IntegrationCfg integration;
    /// The `mating:` section — the male layer.
    MatingCfg mating;
    /// The `oviposition:` section — the breeding-site search.
    OvipositionCfg oviposition;
    /// The `aquatic_stages:` section — aquatic mortality and density
    /// dependence.
    AquaticStagesCfg aquatic_stages;
    /// The `pools:` section — the individual breeding-pool registry.
    PoolsCfg pools;
    /// The `larva:` section — whole-phase larval competition.
    LarvaCfg larva;
    /// The `rain_loss:` section — larval loss by rainfall.
    RainLossCfg rain_loss;
    /// The `cohort:` section — sub-cohort merge tolerances.
    CohortCfg cohort;
    /// The `thermal:` section — thermal development and egg-production
    /// curves.
    ThermalCfg thermal;
    /// The `gonotrophic:` section — blood-feeding and egg-batch
    /// parameters.
    GonotrophicCfg gonotrophic;
    /// The `mobility:` section — daily mobility of people by phase and sex.
    MobilityCfg mobility;
};

/// Parse + validate the model constants YAML (singleton; loads once).
/// Throws ConfigError with the full missing/unknown/type lists.
const ModelConfig& load_config();

/// Explicit parse of a given path (tests / config_dump tool).
ModelConfig parse_config_file(const std::string& path);

/// The process-wide configuration, writable. The state API gives each engine its own copy and
/// installs it here before every day it computes (plan abm-state-api D1, interim: one engine
/// computes at a time). Nothing else may write through it.
ModelConfig& mutable_config_for_state_api();

/// Resolve the constants path: MAL_MODEL_CONSTANTS env override, else a
/// search upward from the executable directory (bin/config/model_constants.yaml,
/// ../config/, ../../config/, mal-core/config/). Throws when nothing found.
std::string resolve_config_path();

/// Directory of the running executable ("." when it cannot be determined).
std::string executable_dir();

/// Habitat-type name → ZoneId (static mapping table; throws ConfigError
/// on an unknown name). wetland_pluvial has NO ZoneId — nullopt.
std::optional<ZoneId> zone_id_of_habitat(const std::string& name);

}  // namespace mal_abm_fast
