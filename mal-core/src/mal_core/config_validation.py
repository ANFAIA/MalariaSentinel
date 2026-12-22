"""Single validator of ``mal-core/config/model_constants.yaml`` (R2).

``model_constants.yaml`` is the ONLY source of shared model parameters
(py ⇄ C++).  This module is the ONLY place where its content is checked:
every consumer (CLI, thin loader, ingest scripts) delegates here.

Contract of the validator:

* **No defaults.**  Every key is required; a missing key is an error.
* **``extra="forbid"`` at every level.**  A typo or an unmodelled key is an
  error, never silently ignored.
* **Strict types.**  ``2`` is accepted where a float is expected, but
  ``"2"``/``true`` are not.
* **All problems at once.**  Missing keys are collected and reported
  together, then unknown keys, wrong types and broken invariants.
* **Frozen-friendly.**  Models are immutable; derived values (e.g.
  ``num_persistent``) are computed, never stored in the YAML.

Invariants implemented (plan constants-yaml v1 §3/§6 plus the existing
loader tests):

* ``Σ species.<row>.weights == 1`` (±1e-9) for the six named rows and
  ``neutral``; weight keys are exactly ``habitat_types.types``.
* ``Σ species.<row>.pref == 1`` (±1e-9); keys are exactly the host types.
* ``Σ species.<row>.activity_weights == 1`` (±1e-9); exactly 4 phases.
* ``habitat_types.types`` equals the frozen habitat order; ``dynamics``
  covers exactly those keys; ``count(dynamics == persistent) >= 1``.
* ``species.default_species`` is one of the named species rows.
* ``geodesy.metres_per_deg_lat == π · earth_radius_m / 180`` (±1e-9).
* ``contracts.*`` match ``mayor.menor``; ``ingest.nodata_*`` are negative;
  ``version > 0``.
* ``transmission.*`` probabilities/fractions in ``[0, 1]`` and durations
  positive; ``thermal.*`` thresholds ordered (tmin < topt < tmax) with
  positive scales; ``gonotrophic`` egg batch ``0 < min <= mean <= max <= n``;
  and ``dispersal.night_*_hour`` in ``[0, 24)`` with a non-empty window.
* ``wildlife.class_suitability`` keys are exactly the nine Dynamic World
  classes with values in ``[0, 1]``; ``Σ wildlife.weights == 1`` (±1e-9)
  with every component weight in ``[0, 1]``.

Growing the schema (R2): add the field to the matching ``BaseModel``
below.  Unknown keys fail loudly, so a YAML edit without a matching model
edit can never pass validation.

Path resolution is explicit > ``MAL_MODEL_CONSTANTS`` > repo default, and
the resolved path is ALWAYS logged as ``model_constants: <path>``.
"""
from __future__ import annotations

import logging
import math
import os
import pathlib
import re
import types
from typing import Any, Literal

import pydantic
import yaml
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

logger = logging.getLogger(__name__)

REPO_MAL_CORE_DIR = pathlib.Path(__file__).resolve().parents[2]
DEFAULT_PATH = REPO_MAL_CORE_DIR / "config" / "model_constants.yaml"
ENV_VAR = "MAL_MODEL_CONSTANTS"

# Frozen habitat order (contract: changing it requires a version bump).
HABITAT_TYPES_V1: tuple[str, ...] = (
    "surface_persistent",
    "wetland_persistent",
    "urban_persistent",
    "wetland_pluvial",
    "open_pluvial",
    "crop_pluvial",
)

# Host types in ``species.<row>.pref`` (HostType order, never positional).
HOST_PREF_KEYS: tuple[str, ...] = (
    "human", "cattle", "goat", "sheep", "wildlife")

# Species rows with a full parameter set (v2).
NAMED_SPECIES: tuple[str, ...] = (
    "coluzzii", "gambiae_ss", "funestus", "arabiensis", "melas",
    "stephensi")

# Dynamic World class names consumed by the wildlife loader (task-08). The
# code→name identity lives in ``dynamic_world.DW_LABEL_NAMES``; this tuple is
# the anti-drift contract between the YAML table and that loader identity.
WILDLIFE_CLASSES: tuple[str, ...] = (
    "water", "trees", "grass", "flooded_vegetation", "crops",
    "shrub_and_scrub", "built", "bare", "snow_and_ice")

ACTIVITY_PHASES = 4
_CONTRACT_RE = re.compile(r"^\d+\.\d+$")
_TOL = 1e-9


class ConfigError(Exception):
    """Base class of model-constants failures."""


class SchemaError(ConfigError):
    """The YAML does not satisfy the declared schema/invariants."""


class _StrictModel(BaseModel):
    """Base: no extra keys, immutable, strict scalar types."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


# ---------------------------------------------------------------------------
# One model per YAML section.  Adding a YAML key means adding a field here.
# ---------------------------------------------------------------------------

class Contracts(_StrictModel):
    """The version strings of the data contracts: the environment NetCDF, the state COG and the per-cell habitat registry."""
    env_nc: str
    cogs_state: str
    habitat: str


class HabitatTypes(_StrictModel):
    """The habitat taxonomy: the ordered habitat type names and each one's dynamic class, persistent or pluvial."""
    types: list[str]
    dynamics: dict[str, Literal["persistent", "pluvial"]]


class Pluvial(_StrictModel):
    """The parameters of the pluvial, rain-fed habitat response: rainfall scaling, dry memory and cold start."""
    rain_scale_mm: float
    dry_memory_days: float
    delta_days: float
    cold_start_z: float


class AquaticStress(_StrictModel):
    """The desiccation stress applied to the aquatic stages."""
    desicc_grace_days: float
    desicc_base_daily: float
    desicc_ramp_decay: float
    vulnerable_instar_max: int
    desicc_late_grace_days: float
    desicc_late_daily: float


class Urban(_StrictModel):
    """The parameters of the urban habitat class."""
    beta_urban: float
    rain_pools_built_damage: float


class SpeciesRow(_StrictModel):
    """Full parameter row for one of the six named species."""

    weights: dict[str, float]
    activity_weights: list[float] = Field(
        min_length=ACTIVITY_PHASES, max_length=ACTIVITY_PHASES)
    pref: dict[str, float]
    p_animal: float
    salinity_opt_ppt: float
    salinity_hi_tol_ppt: float
    salinity_slope: float
    co2_activation_radius_m: float
    olfactory_radius_m: float
    visual_radius_m: float
    terminal_radius_m: float
    flight_speed_ms: float
    exploration_range_m: float
    exploration_step_m: float
    exploration_step_correlation: float
    casting_probability: float
    casting_angle_deg: float
    plume_memory_s: float
    anemotaxis_rule: str
    anemotaxis_deviation_deg: float
    wind_reference: str
    wind_block_threshold_ms: float
    daily_move_capacity_m: float
    directed_flight_budget_h: float
    blood_meal_target_ul: float
    first_cycle_target_ul: float
    blood_meal_size_ul: float
    meal_size_min_ul: float
    blood_meal_refractory_days: float
    eggs_per_ul: float
    arrested_daily_survival: float
    aestivation_supported: bool
    male_ratio: float
    male_daily_survival: float


class NeutralRow(_StrictModel):
    """Species-neutral row: the engine only consumes its habitat weights."""

    weights: dict[str, float]


class Species(_StrictModel):
    """The species section: the default species and one parameter row per species."""
    default_species: str
    coluzzii: SpeciesRow
    gambiae_ss: SpeciesRow
    funestus: SpeciesRow
    arabiensis: SpeciesRow
    melas: SpeciesRow
    stephensi: SpeciesRow
    neutral: NeutralRow

    def named_rows(self) -> dict[str, SpeciesRow]:
        """The six named species parameter rows, keyed by species name."""
        return {name: getattr(self, name) for name in NAMED_SPECIES}


class Geodesy(_StrictModel):
    """The earth geometry used to convert between degrees and metres."""
    earth_radius_m: float
    metres_per_deg_lat: float


class Ingest(_StrictModel):
    """The parameters and sentinels of the ingest stage that turns raw data into the environment grid."""
    nodata_sentinel: float
    nodata_sentinel_int: int
    residential_from_indoor_frac: float
    # Width of the shallow coastal band that keeps its JRC water (the name is
    # historical: it no longer dilates the land mask).
    coastline_buffer_m: float
    coastline_resolution: str
    sea_water_floor: float
    cell_size_hint_m: float
    min_dilation_radius_cells: int
    fill_frac_valid_max: float
    ocean_mask_threshold: float
    land_mask_threshold: float
    valid_count_epsilon: float
    grid_degrees_step_max: int
    nc_compression_level: int


class WildlifeWeights(_StrictModel):
    """The weights of the three components of the wildlife habitat suitability."""
    habitat: float
    water: float
    remoteness: float


class Wildlife(_StrictModel):
    """The wildlife suitability of each Dynamic World class and the weights of its components."""
    class_suitability: dict[str, float]
    weights: WildlifeWeights


class Adults(_StrictModel):
    """The adult mosquito mortality: the basal daily rate and the thermal mortality curve."""
    daily_mort_basal: float
    opt_c: float
    sigma_c: float
    mort_cap: float
    mort_floor: float


class Eip(_StrictModel):
    """The exogenous incubation period of the parasite: its base temperature and its growth threshold."""
    base_c: float
    threshold_gd: float


class Transmission(_StrictModel):
    """The human-vector transmission parameters: the biting rates, the human infection periods and the initial infection fractions."""
    beta_hv: float
    beta_vh: float
    human_incubation_days: int
    human_infectious_days: int
    human_immunity_days: int
    initial_human_prevalence: float
    initial_vector_infected_frac: float


class Thermal(_StrictModel):
    """The temperature-dependent development and fecundity parameters of the aquatic stages."""
    efd_max_eggs_per_day: float
    efd_tmin_c: float
    efd_tmax_c: float
    efd_topt_c: float
    egg_development_tmin_c: float
    egg_development_tmax_c: float
    egg_development_scale: float
    larva_development_tmin_c: float
    larva_development_tmax_c: float
    larva_development_scale: float
    pupa_development_tmin_c: float
    pupa_development_tmax_c: float
    pupa_development_scale: float


class Gonotrophic(_StrictModel):
    """The gonotrophic cycle: its duration, the feeding success rate and the egg batch size."""
    cycle_duration_days: float
    first_cycle_days: float
    feeding_success_rate: float
    egg_batch_mean: int
    egg_batch_n: int
    egg_batch_min: int
    egg_batch_max: int
    resting_duration_days: float
    require_insemination: bool


class Dispersal(_StrictModel):
    """The dispersal and migration parameters: daily adult movement, wind-driven migration and the night flight window."""
    wind_migration_prob: float
    wind_flight_hours: float
    wind_survival: float
    wind_self_speed_ms: float
    flight_hour: int
    night_start_hour: int
    night_end_hour: int


class HostSeeking(_StrictModel):
    """The host-seeking parameters: starvation, indoor attraction and the detection and approach geometry."""
    starvation_days: int
    indoor_attraction_add: float
    urbanicity_add: float
    indoor_fraction_urban: float
    indoor_fraction_rural: float
    heuristic_mode: str           # "approx" (default, trained q) | "oracle" (full cascade)
    animal_search_radius_m: float
    animal_jump_radius_m: float
    animal_ratio_reference: float


class Oviposition(_StrictModel):
    """The oviposition site-search parameters: the search timeout and the perception geometry."""
    timeout_days: int
    perception_radius_m: float
    edge_weight: float
    none_weight: float


class Integration(_StrictModel):
    """The time integration of the movement cascade: phase durations and the two micro-integrator steps."""
    phase_duration_hours: list[float] = Field(
        min_length=ACTIVITY_PHASES, max_length=ACTIVITY_PHASES)
    directed_flight_budget_h: float
    dt_terminal_s: float
    dt_olfactory_s: float
    plume_memory_s: float
    landing_speed_mm_s: float
    landing_speed_hold_s: float


class Mating(_StrictModel):
    """The male layer: swarm offer, swarm-site field and the swarm stimulus of the cascade."""
    p_mate_male_fraction: float
    p_mate_pairs_per_individual: float
    p_mate_size_exponent: float
    male_swarm_reference_size: float
    male_detection_q: float
    swarm_min_separation_m: float
    swarm_capture_radius_m: float
    swarm_olfactory_radius_m: float
    swarm_visual_radius_m: float
    swarm_attraction_weight: float
    swarm_attraction_size_exponent: float
    local_swarm_male_offer_factor: float
    male_females_per_night_max: int
    swarm_markers_per_km2: float
    swarm_markers_source: str
    swarm_size_peak_mean: float
    swarm_size_peak_sd: float
    swarm_size_peak_max_observed: float
    pairs_per_male_slope: float
    pairs_intercept: float
    swarm_radius_m: float
    male_female_detection_distance_m: float


class AquaticStages(_StrictModel):
    """The mortality and density-dependence parameters of the aquatic stages: eggs, larvae and pupae."""
    egg_daily_mort: float
    pupa_daily_mort: float
    last_larval_instar: int
    salinity_missing_psu: float


class Pools(_StrictModel):
    """The individual breeding-pool registry: site density, area law, threshold correlation and block geometry."""
    n0_per_km2: float
    area_ln_mu: float
    area_ln_sigma: float
    area_min_m2: float
    area_max_m2: float
    area_xi_correlation: float
    block_degrees: float
    water_block_min_fraction: float
    shoreline_width_m: float


class Larva(_StrictModel):
    """The whole-phase Beverton-Holt larval competition: basal survival and capacity per square metre."""
    survival_s0: float
    capacity_per_m2: float


class RainLoss(_StrictModel):
    """The rainfall larval loss: saturating excess loss and the per-stage relative loss."""
    l_max: float
    q_ref: float
    stage_ratio_l1: float
    stage_ratio_l2: float
    stage_ratio_l3: float
    stage_ratio_l4: float
    egg_ratio: float
    pupa_ratio: float


class Cohort(_StrictModel):
    """The merge tolerances of the per-pool, per-arrival-day sub-cohorts."""
    merge_tolerance: float
    merge_lnp_tolerance: float


class MobilityPhases(_StrictModel):
    """One float per phase of the day: DAY, EVENING, NIGHT, DAWN."""
    DAY: float
    EVENING: float
    NIGHT: float
    DAWN: float


class MobilitySexes(_StrictModel):
    """One float per sex: female and male."""
    female: float
    male: float


class MobilityOutFraction(_StrictModel):
    """The fraction of people away from home, per phase of the day and per sex."""
    DAY: MobilitySexes
    EVENING: MobilitySexes
    NIGHT: MobilitySexes
    DAWN: MobilitySexes


class Mobility(_StrictModel):
    """The daily mobility of people: displacement radius, away fractions per phase and sex, indoor fractions per phase and the fallback male fraction."""
    out_radius_person_m: float
    male_fraction_default: float
    out_fraction: MobilityOutFraction
    indoor_fraction: MobilityPhases


class ModelConfig(_StrictModel):
    """Whole-file schema + cross-section invariants."""

    version: int
    contracts: Contracts
    habitat_types: HabitatTypes
    pluvial: Pluvial
    aquatic_stress: AquaticStress
    urban: Urban
    species: Species
    geodesy: Geodesy
    ingest: Ingest
    wildlife: Wildlife
    adults: Adults
    eip: Eip
    transmission: Transmission
    dispersal: Dispersal
    host_seeking: HostSeeking
    integration: Integration
    mating: Mating
    oviposition: Oviposition
    aquatic_stages: AquaticStages
    pools: Pools
    larva: Larva
    rain_loss: RainLoss
    cohort: Cohort
    thermal: Thermal
    gonotrophic: Gonotrophic
    mobility: Mobility

    _source_path: pathlib.Path | None = PrivateAttr(default=None)

    @property
    def source_path(self) -> pathlib.Path | None:
        """Path the config was loaded from (set by ``validate_model_config``)."""
        return self._source_path

    def _check_mobility(self, errors: list[str]) -> None:
        """Ranges of the `mobility` keys (plan individualization-paso-2d, section 4.4)."""
        mob = self.mobility
        if mob.out_radius_person_m < 0:
            errors.append(
                f"mobility.out_radius_person_m must be >= 0, got {mob.out_radius_person_m!r}")
        if not (0.0 <= mob.male_fraction_default <= 1.0):
            errors.append(
                "mobility.male_fraction_default must be in [0, 1], "
                f"got {mob.male_fraction_default!r}")
        for phase in ("DAY", "EVENING", "NIGHT", "DAWN"):
            value = getattr(mob.indoor_fraction, phase)
            if not (0.0 <= value <= 1.0):
                errors.append(
                    f"mobility.indoor_fraction.{phase} must be in [0, 1], got {value!r}")
            for sex in ("female", "male"):
                value = getattr(getattr(mob.out_fraction, phase), sex)
                if not (0.0 <= value <= 1.0):
                    errors.append(
                        f"mobility.out_fraction.{phase}.{sex} must be in [0, 1], "
                        f"got {value!r}")

    def _check_movement_blood_male_keys(self, errors: list[str]) -> None:
        """Invariants of the keys of the movement cascade, blood, dry season, males and mating."""
        for name, row in self.species.named_rows().items():
            pre = f"species.{name}"
            positive = (
                "co2_activation_radius_m", "olfactory_radius_m",
                "visual_radius_m", "terminal_radius_m", "flight_speed_ms",
                "exploration_range_m", "exploration_step_m",
                "wind_block_threshold_ms", "daily_move_capacity_m",
                "directed_flight_budget_h", "blood_meal_target_ul",
                "first_cycle_target_ul", "blood_meal_size_ul",
                "meal_size_min_ul", "blood_meal_refractory_days",
                "eggs_per_ul", "plume_memory_s")
            for key in positive:
                if getattr(row, key) <= 0:
                    errors.append(f"{pre}.{key} must be > 0, got {getattr(row, key)!r}")
            fractions = (
                "casting_probability", "male_ratio",
                "male_daily_survival", "arrested_daily_survival", "p_animal")
            for key in fractions:
                if not (0.0 <= getattr(row, key) <= 1.0):
                    errors.append(
                        f"{pre}.{key} must be in [0, 1], got {getattr(row, key)!r}")
            if not (0.0 <= row.exploration_step_correlation < 1.0):
                errors.append(
                    f"{pre}.exploration_step_correlation must be in [0, 1), got "
                    f"{row.exploration_step_correlation!r}")
            if not (0.0 <= row.casting_angle_deg <= 180.0):
                errors.append(
                    f"{pre}.casting_angle_deg must be in [0, 180], got "
                    f"{row.casting_angle_deg!r}")
            if not (0.0 <= row.anemotaxis_deviation_deg <= 90.0):
                errors.append(
                    f"{pre}.anemotaxis_deviation_deg must be in [0, 90], got "
                    f"{row.anemotaxis_deviation_deg!r}")
            if row.anemotaxis_rule != "upwind":
                errors.append(
                    f"{pre}.anemotaxis_rule must be 'upwind', got "
                    f"{row.anemotaxis_rule!r}")
            if row.wind_reference != "u100/v100":
                errors.append(
                    f"{pre}.wind_reference must be 'u100/v100' (the only wind "
                    f"level available), got {row.wind_reference!r}")
            # Cascade radii nest: terminal < visual < olfactory < CO2 activation.
            if not (row.terminal_radius_m < row.visual_radius_m
                    < row.olfactory_radius_m < row.co2_activation_radius_m):
                errors.append(
                    f"{pre}: radii must satisfy terminal < visual < olfactory "
                    "< co2_activation")
            if row.exploration_range_m < row.co2_activation_radius_m:
                errors.append(
                    f"{pre}.exploration_range_m must be >= "
                    "co2_activation_radius_m (the activation stage must be "
                    "reachable)")
            derived_h = row.daily_move_capacity_m / row.flight_speed_ms / 3600.0
            if not math.isclose(row.directed_flight_budget_h, derived_h,
                                rel_tol=0.0, abs_tol=1e-3):
                errors.append(
                    f"{pre}.directed_flight_budget_h is derived: "
                    "daily_move_capacity_m / flight_speed_ms / 3600 = "
                    f"{derived_h!r}, got {row.directed_flight_budget_h!r}")
            if row.first_cycle_target_ul <= row.blood_meal_target_ul:
                errors.append(
                    f"{pre}.first_cycle_target_ul must be > blood_meal_target_ul")
            if row.meal_size_min_ul > row.blood_meal_size_ul:
                errors.append(
                    f"{pre}.meal_size_min_ul must be <= blood_meal_size_ul")

        hs = self.host_seeking
        if hs.heuristic_mode not in ("approx", "oracle"):
            errors.append(
                "host_seeking.heuristic_mode must be 'approx' or 'oracle', got "
                f"{hs.heuristic_mode!r}")
        for key in ("animal_search_radius_m", "animal_jump_radius_m",
                    "animal_ratio_reference"):
            if getattr(hs, key) <= 0:
                errors.append(
                    f"host_seeking.{key} must be > 0, got {getattr(hs, key)!r}")

        integ = self.integration
        if any(d <= 0 for d in integ.phase_duration_hours):
            errors.append("integration.phase_duration_hours must all be > 0")
        if not math.isclose(sum(integ.phase_duration_hours), 24.0,
                            rel_tol=0.0, abs_tol=_TOL):
            errors.append(
                "integration.phase_duration_hours must add up to 24 h, got "
                f"{sum(integ.phase_duration_hours)!r}")
        for key in ("directed_flight_budget_h", "dt_terminal_s",
                    "dt_olfactory_s", "plume_memory_s", "landing_speed_mm_s",
                    "landing_speed_hold_s"):
            if getattr(integ, key) <= 0:
                errors.append(
                    f"integration.{key} must be > 0, got {getattr(integ, key)!r}")
        if integ.dt_terminal_s >= integ.dt_olfactory_s:
            errors.append(
                "integration.dt_terminal_s must be < dt_olfactory_s (the "
                "terminal band is the finer one)")

        mating = self.mating
        if not (0.0 <= mating.male_detection_q <= 1.0):
            errors.append(
                f"mating.male_detection_q must be in [0, 1], got {mating.male_detection_q!r}")
        for key in ("p_mate_male_fraction", "p_mate_pairs_per_individual",
                    "local_swarm_male_offer_factor"):
            if not (0.0 <= getattr(mating, key) <= 1.0):
                errors.append(
                    f"mating.{key} must be in [0, 1], got {getattr(mating, key)!r}")
        for key in ("male_swarm_reference_size",
                    "swarm_radius_m", "male_female_detection_distance_m",
                    "swarm_capture_radius_m", "swarm_olfactory_radius_m",
                    "swarm_visual_radius_m"):
            if getattr(mating, key) <= 0:
                errors.append(
                    f"mating.{key} must be > 0, got {getattr(mating, key)!r}")
        for key in ("p_mate_size_exponent",
                    "swarm_markers_per_km2", "swarm_attraction_weight",
                    "swarm_size_peak_mean", "swarm_size_peak_sd",
                    "swarm_size_peak_max_observed", "pairs_per_male_slope",
                    "pairs_intercept",
                    "swarm_attraction_size_exponent", "swarm_min_separation_m"):
            if getattr(mating, key) < 0:
                errors.append(
                    f"mating.{key} must be >= 0, got {getattr(mating, key)!r}")
        if mating.male_females_per_night_max < 1:
            errors.append("mating.male_females_per_night_max must be >= 1")
        # The pairing zone is Z = swarm_radius_m + male_female_detection_distance_m (decision of
        # the swarm design, Feugère 2021 + Iacomelli 2026): the capture radius is that zone.
        z = mating.swarm_radius_m + mating.male_female_detection_distance_m
        if abs(mating.swarm_capture_radius_m - z) > 1e-9:
            errors.append(
                f"mating.swarm_capture_radius_m must equal swarm_radius_m + "
                f"male_female_detection_distance_m ({z}), got {mating.swarm_capture_radius_m!r}")
        if mating.swarm_visual_radius_m >= mating.swarm_olfactory_radius_m:
            errors.append(
                "mating.swarm_visual_radius_m must be < swarm_olfactory_radius_m "
                "(the visual leg is the inner one)")

    @pydantic.model_validator(mode="after")
    def _check_invariants(self) -> "ModelConfig":
        """Check every cross-section invariant, reporting all violations together."""
        errors: list[str] = []
        types_list = self.habitat_types.types
        dynamics = self.habitat_types.dynamics

        if self.version <= 0:
            errors.append("version must be positive")

        for name, value in (
                ("contracts.env_nc", self.contracts.env_nc),
                ("contracts.cogs_state", self.contracts.cogs_state),
                ("contracts.habitat", self.contracts.habitat)):
            if not _CONTRACT_RE.match(value):
                errors.append(
                    f"{name}: expected 'mayor.menor' string, got {value!r}")

        if tuple(types_list) != HABITAT_TYPES_V1:
            errors.append(
                "habitat_types.types (frozen contract): expected "
                f"{list(HABITAT_TYPES_V1)}, got {types_list}")
        if set(dynamics) != set(types_list):
            errors.append(
                "habitat_types.dynamics keys must be exactly "
                "habitat_types.types")
        n_persistent = sum(1 for kind in dynamics.values()
                           if kind == "persistent")
        if not (1 <= n_persistent <= len(types_list)):
            errors.append(
                f"habitat_types.num_persistent (derived) = {n_persistent}, "
                f"out of range [1, {len(types_list)}]")

        if self.species.default_species not in NAMED_SPECIES:
            errors.append(
                "species.default_species "
                f"{self.species.default_species!r} is not a named species row")

        rows: list[tuple[str, dict[str, float]]] = [
            (name, row.weights) for name, row in self.species.named_rows().items()]
        rows.append(("neutral", self.species.neutral.weights))
        expected_weights = set(types_list)
        for name, weights in rows:
            got = set(weights)
            if got != expected_weights:
                missing = sorted(expected_weights - got)
                extra = sorted(got - expected_weights)
                detail = []
                if missing:
                    detail.append(f"missing {missing}")
                if extra:
                    detail.append(f"unknown {extra}")
                errors.append(
                    f"species.{name}.weights keys != habitat_types.types "
                    f"({'; '.join(detail)})")
                continue
            total = sum(weights.values())
            if not math.isclose(total, 1.0, rel_tol=0.0, abs_tol=_TOL):
                errors.append(
                    f"species.{name}.weights sum {total!r} != 1.0 (±1e-9)")
            # The engine has no ZoneId for wetland_pluvial: a non-zero
            # weight would be silently dropped on the C++ side (plan §2).
            if weights.get("wetland_pluvial", 0.0) != 0.0:
                errors.append(
                    f"species.{name}.weights.wetland_pluvial must be 0.00 "
                    "(no C++ ZoneId), got "
                    f"{weights['wetland_pluvial']!r}")

        for name, row in self.species.named_rows().items():
            pref_keys = set(row.pref)
            if pref_keys != set(HOST_PREF_KEYS):
                errors.append(
                    f"species.{name}.pref keys {sorted(pref_keys)} != "
                    f"host keys {list(HOST_PREF_KEYS)}")
            else:
                pref_total = sum(row.pref.values())
                if not math.isclose(pref_total, 1.0, rel_tol=0.0,
                                    abs_tol=_TOL):
                    errors.append(
                        f"species.{name}.pref sum {pref_total!r} != 1.0 "
                        "(±1e-9)")
            if len(row.activity_weights) != ACTIVITY_PHASES:
                # Enforced by the field constraints; kept for one message.
                errors.append(
                    f"species.{name}.activity_weights: expected "
                    f"{ACTIVITY_PHASES} phases, got "
                    f"{len(row.activity_weights)}")
            else:
                act_total = sum(row.activity_weights)
                if not math.isclose(act_total, 1.0, rel_tol=0.0,
                                    abs_tol=_TOL):
                    errors.append(
                        f"species.{name}.activity_weights sum {act_total!r} "
                        "!= 1.0 (±1e-9)")

        self._check_movement_blood_male_keys(errors)
        self._check_mobility(errors)

        expected_mpd = math.pi * self.geodesy.earth_radius_m / 180.0
        if not math.isclose(
                self.geodesy.metres_per_deg_lat, expected_mpd,
                rel_tol=0.0, abs_tol=_TOL):
            errors.append(
                "geodesy.metres_per_deg_lat must equal "
                f"π·earth_radius_m/180 = {expected_mpd!r} (±1e-9), got "
                f"{self.geodesy.metres_per_deg_lat!r}")

        if self.ingest.nodata_sentinel >= 0:
            errors.append(
                "ingest.nodata_sentinel must be negative, got "
                f"{self.ingest.nodata_sentinel!r}")
        if self.ingest.nodata_sentinel_int >= 0:
            errors.append(
                "ingest.nodata_sentinel_int must be negative, got "
                f"{self.ingest.nodata_sentinel_int!r}")
        if self.ingest.coastline_resolution not in {"c", "l", "i", "h", "f"}:
            errors.append(
                "ingest.coastline_resolution must be one of c/l/i/h/f, got "
                f"{self.ingest.coastline_resolution!r}")
        if self.ingest.coastline_buffer_m < 0:
            errors.append(
                "ingest.coastline_buffer_m (coastal band width) must be >= 0, "
                f"got {self.ingest.coastline_buffer_m!r}")
        if not (0.0 < self.ingest.sea_water_floor < 1.0):
            errors.append(
                "ingest.sea_water_floor must be in (0, 1), got "
                f"{self.ingest.sea_water_floor!r}")

        wildlife = self.wildlife
        expected_classes = set(WILDLIFE_CLASSES)
        got_classes = set(wildlife.class_suitability)
        if got_classes != expected_classes:
            missing = sorted(expected_classes - got_classes)
            unknown = sorted(got_classes - expected_classes)
            detail = []
            if missing:
                detail.append(f"missing {missing}")
            if unknown:
                detail.append(f"unknown {unknown}")
            errors.append(
                "wildlife.class_suitability keys != Dynamic World classes "
                f"({'; '.join(detail)})")
        for name, value in wildlife.class_suitability.items():
            if not (0.0 <= value <= 1.0):
                errors.append(
                    f"wildlife.class_suitability.{name} must be in [0, 1], "
                    f"got {value!r}")
        weight_total = (wildlife.weights.habitat + wildlife.weights.water
                        + wildlife.weights.remoteness)
        if not math.isclose(weight_total, 1.0, rel_tol=0.0, abs_tol=_TOL):
            errors.append(
                f"wildlife.weights sum {weight_total!r} != 1.0 (±1e-9)")
        for name, value in (
                ("habitat", wildlife.weights.habitat),
                ("water", wildlife.weights.water),
                ("remoteness", wildlife.weights.remoteness)):
            if not (0.0 <= value <= 1.0):
                errors.append(
                    f"wildlife.weights.{name} must be in [0, 1], got "
                    f"{value!r}")

        # [0, 1] fractions/probabilities (task-07 sections).
        for name, value in (
                ("transmission.beta_hv", self.transmission.beta_hv),
                ("transmission.beta_vh", self.transmission.beta_vh),
                ("transmission.initial_human_prevalence",
                 self.transmission.initial_human_prevalence),
                ("transmission.initial_vector_infected_frac",
                 self.transmission.initial_vector_infected_frac),
                ("gonotrophic.feeding_success_rate",
                 self.gonotrophic.feeding_success_rate),
                ("ingest.residential_from_indoor_frac",
                 self.ingest.residential_from_indoor_frac)):
            if not (0.0 <= value <= 1.0):
                errors.append(f"{name} must be in [0, 1], got {value!r}")

        for name, value in (
                ("transmission.human_incubation_days",
                 self.transmission.human_incubation_days),
                ("transmission.human_infectious_days",
                 self.transmission.human_infectious_days),
                ("transmission.human_immunity_days",
                 self.transmission.human_immunity_days),
                ("gonotrophic.cycle_duration_days",
                 self.gonotrophic.cycle_duration_days),
                ("gonotrophic.first_cycle_days",
                 self.gonotrophic.first_cycle_days),
                ("gonotrophic.resting_duration_days",
                 self.gonotrophic.resting_duration_days)):
            if value <= 0:
                errors.append(f"{name} must be > 0, got {value!r}")

        thermal = self.thermal
        if not (thermal.efd_tmin_c < thermal.efd_topt_c < thermal.efd_tmax_c):
            errors.append(
                "thermal.efd_* must satisfy tmin < topt < tmax, got "
                f"{thermal.efd_tmin_c!r}/{thermal.efd_topt_c!r}/"
                f"{thermal.efd_tmax_c!r}")
        if thermal.efd_max_eggs_per_day <= 0:
            errors.append(
                "thermal.efd_max_eggs_per_day must be > 0, got "
                f"{thermal.efd_max_eggs_per_day!r}")
        for stage in ("egg", "larva", "pupa"):
            tmin = getattr(thermal, f"{stage}_development_tmin_c")
            tmax = getattr(thermal, f"{stage}_development_tmax_c")
            scale = getattr(thermal, f"{stage}_development_scale")
            if not tmin < tmax:
                errors.append(
                    f"thermal.{stage}_development_tmin_c must be < "
                    f"{stage}_development_tmax_c, got {tmin!r}/{tmax!r}")
            if scale <= 0:
                errors.append(
                    f"thermal.{stage}_development_scale must be > 0, got "
                    f"{scale!r}")

        gono = self.gonotrophic
        if gono.egg_batch_n <= 0:
            errors.append(
                f"gonotrophic.egg_batch_n must be > 0, got {gono.egg_batch_n!r}")
        if not (0 < gono.egg_batch_min <= gono.egg_batch_mean
                <= gono.egg_batch_max <= gono.egg_batch_n):
            errors.append(
                "gonotrophic egg batch must satisfy 0 < min <= mean <= max "
                f"<= n, got {gono.egg_batch_min!r}/{gono.egg_batch_mean!r}/"
                f"{gono.egg_batch_max!r}/{gono.egg_batch_n!r}")

        for name, hour in (("dispersal.night_start_hour",
                            self.dispersal.night_start_hour),
                           ("dispersal.night_end_hour",
                            self.dispersal.night_end_hour)):
            if not (0 <= hour < 24):
                errors.append(f"{name} must be in [0, 24), got {hour!r}")
        if self.dispersal.night_start_hour == self.dispersal.night_end_hour:
            errors.append(
                "dispersal.night_start_hour must differ from night_end_hour")

        pools = self.pools
        if not (0.0 <= pools.area_xi_correlation <= 1.0):
            errors.append("pools.area_xi_correlation must be in [0, 1]")
        if not (0.0 < pools.area_min_m2 < pools.area_max_m2):
            errors.append("pools: require 0 < area_min_m2 < area_max_m2")
        for key in ("n0_per_km2", "area_ln_sigma", "block_degrees"):
            if getattr(pools, key) <= 0:
                errors.append(f"pools.{key} must be > 0")
        if not (0.0 < pools.water_block_min_fraction <= 1.0):
            errors.append("pools.water_block_min_fraction must be in (0, 1]")
        if pools.shoreline_width_m <= 0:
            errors.append("pools.shoreline_width_m must be > 0")
        ovi = self.oviposition
        if ovi.perception_radius_m <= 0:
            errors.append("oviposition.perception_radius_m must be > 0")
        for key in ("edge_weight", "none_weight"):
            if not (0.0 < getattr(ovi, key) <= 1.0):
                errors.append(f"oviposition.{key} must be in (0, 1]")
        if self.larva.survival_s0 <= 0 or self.larva.survival_s0 > 1:
            errors.append("larva.survival_s0 must be in (0, 1]")
        if self.larva.capacity_per_m2 <= 0:
            errors.append("larva.capacity_per_m2 must be > 0")
        rl = self.rain_loss
        if not (0.0 < rl.l_max <= 1.0):
            errors.append("rain_loss.l_max must be in (0, 1]")
        if rl.q_ref <= 0:
            errors.append("rain_loss.q_ref must be > 0")
        for key in ("stage_ratio_l1", "stage_ratio_l2", "stage_ratio_l3",
                    "stage_ratio_l4", "egg_ratio", "pupa_ratio"):
            if not (0.0 <= getattr(rl, key) <= 1.0):
                errors.append(f"rain_loss.{key} must be in [0, 1]")
        for key in ("merge_tolerance", "merge_lnp_tolerance"):
            if getattr(self.cohort, key) <= 0:
                errors.append(f"cohort.{key} must be > 0")
        for key in ("desicc_late_grace_days", "desicc_late_daily"):
            if getattr(self.aquatic_stress, key) < 0:
                errors.append(f"aquatic_stress.{key} must be >= 0")

        if errors:
            raise ValueError(
                "invariants:\n      " + "\n      ".join(errors))
        return self

    # Derived API (never stored in the YAML; plan v1 §9.5).
    @property
    def num_persistent(self) -> int:
        """The number of habitat types whose dynamic class is persistent."""
        return sum(1 for kind in self.habitat_types.dynamics.values()
                   if kind == "persistent")

    @property
    def persistent_names(self) -> frozenset[str]:
        """The names of the persistent habitat types."""
        return frozenset(
            name for name, kind in self.habitat_types.dynamics.items()
            if kind == "persistent")

    @property
    def pluvial_names(self) -> frozenset[str]:
        """The names of the pluvial, rain-fed habitat types."""
        return frozenset(
            name for name, kind in self.habitat_types.dynamics.items()
            if kind == "pluvial")


# ---------------------------------------------------------------------------
# YAML parsing with duplicate-key detection
# ---------------------------------------------------------------------------

class _StrictLoader(yaml.SafeLoader):
    """SafeLoader that rejects a key re-declared in the same mapping."""

    def construct_mapping(self, node, deep=False):
        """Build a mapping, rejecting a key that is declared twice in the same block."""
        seen = set()
        for key_node, _value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in seen:
                raise yaml.YAMLError(
                    f"duplicate key '{key}' in model_constants YAML")
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def resolve_path(path: str | os.PathLike[str] | None = None) -> pathlib.Path:
    """Resolve the constants path (explicit > env var > repo default)."""
    if path is not None:
        return pathlib.Path(path)
    env = os.environ.get(ENV_VAR)
    if env:
        return pathlib.Path(env)
    return DEFAULT_PATH


def _expected_text(error: dict[str, Any]) -> str:
    """Human wording for a pydantic type error."""
    kind = error["type"]
    labels = {
        "float_type": "float",
        "int_type": "int",
        "string_type": "str",
        "bool_type": "bool",
        "list_type": "list",
        "dict_type": "map",
        "model_type": "map",
    }
    if kind in labels:
        return labels[kind]
    if kind == "too_short":
        return f"at least {error['ctx']['min_length']} items"
    if kind == "too_long":
        return f"at most {error['ctx']['max_length']} items"
    if kind == "string_pattern_mismatch":
        return f"pattern {error['ctx']['pattern']!r}"
    return error["msg"].lower()


def _format_errors(exc: pydantic.ValidationError, path: pathlib.Path) -> str:
    """Group a pydantic validation failure into missing keys, unknown keys, wrong types and broken invariants."""
    missing: list[str] = []
    unknown: list[str] = []
    wrong_type: list[str] = []
    invariants: list[str] = []

    for error in exc.errors():
        loc = ".".join(str(part) for part in error["loc"])
        if not loc:
            loc = "(root)"
        kind = error["type"]
        if kind == "missing":
            missing.append(loc)
        elif kind == "extra_forbidden":
            unknown.append(loc)
        elif kind == "value_error":
            message = error["msg"]
            prefix = "Value error, "
            if message.startswith(prefix):
                message = message[len(prefix):]
            invariants.append(message)
        else:
            got = error.get("input")
            wrong_type.append(
                f"{loc} (expected {_expected_text(error)}, got "
                f"{type(got).__name__} {got!r})")

    blocks: list[str] = []
    if missing:
        blocks.append("missing keys:\n      " + "\n      ".join(missing))
    if unknown:
        blocks.append("unrecognized keys:\n      " + "\n      ".join(unknown))
    if wrong_type:
        blocks.append("wrong types:\n      " + "\n      ".join(wrong_type))
    if invariants:
        blocks.append("invariants:\n      " + "\n      ".join(invariants))

    n = len(missing) + len(unknown) + len(wrong_type) + len(invariants)
    detail = "\n  ".join(blocks) if blocks else "unknown validation error"
    return (f"model_constants: {n} problem{'s' if n != 1 else ''} in {path}:\n"
            f"  {detail}")


def validate_model_config(
        path: str | os.PathLike[str] | None = None) -> ModelConfig:
    """Load, validate and return the typed model constants.

    Raises ``SchemaError`` listing ALL problems found (missing keys,
    unknown keys, wrong types, broken invariants) and naming the file.
    """
    resolved = resolve_path(path)
    try:
        raw_text = resolved.read_text(encoding="utf-8")
    except OSError as exc:
        raise SchemaError(
            "model constants file not readable "
            f"({ENV_VAR} or default): {resolved} ({exc})") from exc

    try:
        data = yaml.load(raw_text, Loader=_StrictLoader)
    except yaml.YAMLError as exc:
        raise SchemaError(
            f"model_constants YAML parse error in {resolved}: {exc}") from exc

    try:
        cfg = ModelConfig.model_validate(data)
    except pydantic.ValidationError as exc:
        raise SchemaError(_format_errors(exc, resolved)) from exc

    object.__setattr__(cfg, "_source_path", resolved)
    # DEBUG, not INFO: the CLI already echoes the resolved path once for the
    # user (task-06 decision 6). INFO here duplicated that line whenever the
    # embedding app configured logging at INFO.
    logger.debug("model_constants: %s", resolved)
    return cfg


def ensure_valid(
        path: str | os.PathLike[str] | None = None) -> ModelConfig:
    """CLI-facing wrapper: validate or exit with the full message."""
    try:
        return validate_model_config(path)
    except SchemaError as exc:
        raise SystemExit(str(exc)) from None


def freeze(obj: Any) -> Any:
    """Expose a loaded tree as immutable mapping proxies."""
    if isinstance(obj, dict):
        return types.MappingProxyType(
            {key: freeze(value) for key, value in obj.items()})
    return obj


def _schema_tree(model: type[BaseModel]) -> dict[str, Any]:
    """Declarative view of the schema, derived from the pydantic models."""
    tree: dict[str, Any] = {}
    for name, field in model.model_fields.items():
        annotation = field.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            tree[name] = _schema_tree(annotation)
        else:
            tree[name] = annotation
    return tree


#: Declarative schema tree (derived from the models, never from the YAML).
SCHEMA: dict[str, Any] = _schema_tree(ModelConfig)

__all__ = [
    "ACTIVITY_PHASES",
    "ConfigError",
    "DEFAULT_PATH",
    "ENV_VAR",
    "HABITAT_TYPES_V1",
    "HOST_PREF_KEYS",
    "ModelConfig",
    "NAMED_SPECIES",
    "SCHEMA",
    "SchemaError",
    "WILDLIFE_CLASSES",
    "ensure_valid",
    "freeze",
    "resolve_path",
    "validate_model_config",
]
