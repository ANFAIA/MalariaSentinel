"""Single-validator contract (Task 03).

These tests protect the one thing future YAML edits must not break: the
schema in :mod:`mal_core.config_validation` covers EVERY key of
``model_constants.yaml``, rejects unknown keys/types, enforces the plan v1
invariants, and gates the CLI before any command runs.
"""
from __future__ import annotations

import logging
import pathlib

import pydantic
import pytest
import yaml as _yaml
from mal_core import config_validation as cv
from mal_core.config_validation import (
    DEFAULT_PATH,
    HABITAT_TYPES_V1,
    ModelConfig,
    SchemaError,
    ensure_valid,
    validate_model_config,
)
from typer.testing import CliRunner

_DEFAULT_TEXT = DEFAULT_PATH.read_text(encoding="utf-8")


def _tmp_yaml(tmp_path: pathlib.Path, mutate) -> pathlib.Path:
    data = _yaml.safe_load(_DEFAULT_TEXT)
    mutate(data)
    path = tmp_path / "model_constants.yaml"
    path.write_text(_yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def _message(path: pathlib.Path) -> str:
    with pytest.raises(SchemaError) as exc:
        validate_model_config(path)
    return str(exc.value)


# -- valid file + typed exposure --------------------------------------------

def test_canonical_yaml_validates_and_is_typed():
    cfg = validate_model_config()
    assert isinstance(cfg, ModelConfig)
    assert cfg.version == 7
    assert isinstance(cfg.pluvial.rain_scale_mm, float)
    assert cfg.pluvial.rain_scale_mm == 2.5
    assert cfg.num_persistent == 3
    assert cfg.persistent_names == frozenset(
        {"surface_persistent", "wetland_persistent", "urban_persistent"})
    assert cfg.pluvial_names == frozenset(
        {"wetland_pluvial", "open_pluvial", "crop_pluvial"})
    assert cfg.species.coluzzii.weights["open_pluvial"] == 0.25
    assert cfg.species.default_species == "coluzzii"


def test_logs_resolved_path(tmp_path, caplog):
    path = _tmp_yaml(tmp_path, lambda data: None)
    with caplog.at_level(logging.DEBUG, logger="mal_core.config_validation"):
        validate_model_config(path)
    assert f"model_constants: {path}" in caplog.text


def test_ensure_valid_raises_system_exit(tmp_path, capsys):
    path = _tmp_yaml(
        tmp_path, lambda data: data["pluvial"].pop("rain_scale_mm"))
    with pytest.raises(SystemExit) as exc:
        ensure_valid(path)
    assert "pluvial.rain_scale_mm" in str(exc.value)
    assert str(path) in str(exc.value)


# -- no defaults, extra=forbid, immutability --------------------------------

def _all_models() -> list[type[pydantic.BaseModel]]:
    found = []
    for value in vars(cv).values():
        if (isinstance(value, type) and issubclass(value, pydantic.BaseModel)
                and value is not pydantic.BaseModel):
            found.append(value)
    return found


def test_no_model_has_defaults():
    for model in _all_models():
        for name, field in model.model_fields.items():
            assert field.is_required(), f"{model.__name__}.{name} has a default"


def test_every_model_forbids_extra_and_is_frozen():
    for model in _all_models():
        assert model.model_config.get("extra") == "forbid", model.__name__
        assert model.model_config.get("frozen") is True, model.__name__


# -- one missing key per section (parametrised) -----------------------------

_MISSING_CASES = [
    ("version",),
    ("contracts", "env_nc"),
    ("contracts", "habitat"),
    ("habitat_types", "types"),
    ("pluvial", "rain_scale_mm"),
    ("aquatic_stress", "desicc_grace_days"),
    ("urban", "beta_urban"),
    ("species", "default_species"),
    ("species", "coluzzii", "weights"),
    ("species", "funestus", "pref"),
    ("species", "neutral", "weights"),
    ("geodesy", "earth_radius_m"),
    ("ingest", "nodata_sentinel"),
    ("adults", "daily_mort_basal"),
    ("eip", "base_c"),
    ("transmission", "beta_hv"),
    ("thermal", "efd_topt_c"),
    ("gonotrophic", "egg_batch_n"),
    ("dispersal", "wind_migration_prob"),
    ("host_seeking", "starvation_days"),
    ("oviposition", "timeout_days"),
    ("aquatic_stages", "egg_daily_mort"),
    ("integration", "phase_duration_hours"),
    ("integration", "dt_terminal_s"),
    ("mating", "p_mate_male_fraction"),
    ("mating", "rain_suppresses_swarming"),
    ("species", "coluzzii", "olfactory_radius_m"),
    ("species", "arabiensis", "aestivation_supported"),
    ("wildlife", "class_suitability"),
    ("wildlife", "weights", "habitat"),
    ("mobility", "out_radius_person_m"),
    ("mobility", "out_fraction", "EVENING", "male"),
    ("mobility", "indoor_fraction", "NIGHT"),
]


@pytest.mark.parametrize("path", _MISSING_CASES)
def test_missing_key_is_named(tmp_path, path):
    def mutate(data):
        node = data
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]

    broken = _tmp_yaml(tmp_path, mutate)
    message = _message(broken)
    assert ".".join(path) in message
    assert str(broken) in message
    assert "missing keys" in message


def test_all_missing_keys_listed_together(tmp_path):
    def mutate(data):
        del data["pluvial"]["rain_scale_mm"]
        del data["pools"]["n0_per_km2"]
        del data["adults"]["opt_c"]

    message = _message(_tmp_yaml(tmp_path, mutate))
    for dotted in ("pluvial.rain_scale_mm", "pools.n0_per_km2",
                   "adults.opt_c"):
        assert dotted in message


def test_missing_whole_section_is_named(tmp_path):
    message = _message(
        _tmp_yaml(tmp_path, lambda data: data.pop("eip")))
    assert "eip" in message


# -- unknown keys / wrong types ---------------------------------------------

@pytest.mark.parametrize("where", [
    ("root",),
    ("section",),
    ("species_row",),
    ("weights",),
    ("pref",),
])
def test_unknown_key_rejected_everywhere(tmp_path, where):
    def mutate(data):
        kind = where[0]
        if kind == "root":
            data["foo"] = 1
        elif kind == "section":
            data["pluvial"]["foo"] = 1
        elif kind == "species_row":
            data["species"]["coluzzii"]["foo"] = 1
        elif kind == "weights":
            data["species"]["coluzzii"]["weights"]["forest"] = 0.0
        else:
            data["species"]["coluzzii"]["pref"]["dog"] = 0.0

    message = _message(_tmp_yaml(tmp_path, mutate))
    kind = where[0]
    key = {"root": "foo", "section": "foo", "species_row": "foo",
           "weights": "forest", "pref": "dog"}[kind]
    assert key in message
    if kind in ("root", "section", "species_row"):
        assert "unrecognized keys" in message
    else:
        assert "weights keys" in message or "pref keys" in message


def test_string_where_number_expected(tmp_path):
    def mutate(data):
        data["pluvial"]["rain_scale_mm"] = "dos"

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "pluvial.rain_scale_mm" in message
    assert "wrong types" in message
    assert "str" in message


@pytest.mark.parametrize("bad", ["1", 1.5, True])
def test_version_must_be_int(tmp_path, bad):
    message = _message(
        _tmp_yaml(tmp_path, lambda data: data.__setitem__("version", bad)))
    assert "version" in message


def test_bool_rejected_for_number(tmp_path):
    def mutate(data):
        data["pluvial"]["rain_scale_mm"] = True

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "pluvial.rain_scale_mm" in message


def test_duplicate_key_rejected(tmp_path):
    path = tmp_path / "dup.yaml"
    path.write_text(
        _DEFAULT_TEXT + "\npluvial:\n  rain_scale_mm: 9.9\n",
        encoding="utf-8")
    message = _message(path)
    assert "duplicate" in message.lower()


# -- invariants --------------------------------------------------------------

def test_weight_sum_must_be_one(tmp_path):
    def mutate(data):
        data["species"]["funestus"]["weights"]["crop_pluvial"] = 0.5

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "species.funestus.weights" in message
    assert "1.0" in message


def test_weight_keys_must_match_habitat_types(tmp_path):
    def mutate(data):
        del data["species"]["funestus"]["weights"]["crop_pluvial"]

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "species.funestus.weights" in message
    assert "crop_pluvial" in message


def test_wetland_pluvial_weight_must_be_zero(tmp_path):
    """No C++ ZoneId exists for it: non-zero would be dropped silently."""

    def mutate(data):
        data["species"]["coluzzii"]["weights"]["wetland_pluvial"] = 0.10
        data["species"]["coluzzii"]["weights"]["crop_pluvial"] = -0.05

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "species.coluzzii.weights.wetland_pluvial" in message


def test_types_row_width_must_match(tmp_path):
    def mutate(data):
        data["habitat_types"]["types"].pop()
        data["habitat_types"]["dynamics"].pop("crop_pluvial")

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "habitat_types.types" in message
    assert "crop_pluvial" in message


def test_pref_sum_must_be_one(tmp_path):
    def mutate(data):
        data["species"]["coluzzii"]["pref"]["human"] = 0.5

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "species.coluzzii.pref" in message
    assert "1.0" in message


def test_activity_sum_must_be_one(tmp_path):
    def mutate(data):
        data["species"]["coluzzii"]["activity_weights"][0] = 0.5

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "species.coluzzii.activity_weights" in message
    assert "1.0" in message


def test_activity_phases_must_be_four(tmp_path):
    def mutate(data):
        data["species"]["coluzzii"]["activity_weights"].pop()

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "activity_weights" in message


def test_num_persistent_at_least_one(tmp_path):
    def mutate(data):
        data["habitat_types"]["dynamics"] = {
            key: "pluvial" for key in data["habitat_types"]["dynamics"]}

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "num_persistent" in message


def test_default_species_must_be_a_row(tmp_path):
    def mutate(data):
        data["species"]["default_species"] = "aegypti"

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "aegypti" in message


def test_geodesy_relation(tmp_path):
    def mutate(data):
        data["geodesy"]["metres_per_deg_lat"] = 111194.9

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "metres_per_deg_lat" in message


@pytest.mark.parametrize("contract", ["3", "v3.0", "3.0.1", ""])
def test_contract_format(tmp_path, contract):
    def mutate(data):
        data["contracts"]["env_nc"] = contract

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "contracts.env_nc" in message


@pytest.mark.parametrize("key", ["nodata_sentinel", "nodata_sentinel_int"])
def test_nodata_must_be_negative(tmp_path, key):
    def mutate(data):
        data["ingest"][key] = 0 if key.endswith("_int") else 0.0

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert f"ingest.{key}" in message


# -- full YAML coverage (key-by-key) ---------------------------------------

def _yaml_section_keys(data):
    return {name: set(value) for name, value in data.items()
            if isinstance(value, dict)}


def test_every_yaml_section_key_is_modelled():
    data = _yaml.safe_load(_DEFAULT_TEXT)
    root_fields = set(ModelConfig.model_fields)
    assert set(data) == root_fields, (
        f"YAML-only: {set(data) - root_fields}; "
        f"model-only: {root_fields - set(data)}")

    for section, yaml_keys in _yaml_section_keys(data).items():
        if section == "habitat_types":
            # dynamics maps habitat names, checked by the invariants.
            assert set(ModelConfig.model_fields[section].annotation.model_fields) \
                == yaml_keys
            continue
        model = ModelConfig.model_fields[section].annotation
        assert yaml_keys == set(model.model_fields), section

    species = data["species"]
    species_model = ModelConfig.model_fields["species"].annotation
    for name, row in species.items():
        if not isinstance(row, dict):
            continue
        model = species_model.model_fields[name].annotation
        assert set(row) == set(model.model_fields), f"species.{name}"


def test_habitat_types_are_the_frozen_contract():
    cfg = validate_model_config()
    assert tuple(cfg.habitat_types.types) == HABITAT_TYPES_V1
    assert set(cfg.habitat_types.dynamics) == set(HABITAT_TYPES_V1)


# -- CLI gate ---------------------------------------------------------------

runner = CliRunner()


def _cli_text(result) -> str:
    parts = [result.output]
    stderr = getattr(result, "stderr", "")
    if stderr:
        parts.append(stderr)
    if result.exception is not None:
        parts.append(str(result.exception))
    return "".join(parts)


def test_cli_rejects_broken_yaml_before_running(tmp_path, monkeypatch):
    from mal_core.cli import app

    broken = _tmp_yaml(
        tmp_path, lambda data: data["pluvial"].pop("rain_scale_mm"))
    monkeypatch.setenv(cv.ENV_VAR, str(broken))
    result = runner.invoke(app, ["datasets", "--missing"])
    assert result.exit_code != 0
    text = _cli_text(result)
    assert "pluvial.rain_scale_mm" in text
    assert str(broken) in text


def test_abm_cli_defers_transmission_defaults_to_yaml(monkeypatch):
    """C1: no transmission model value may be pinned by the Python CLI.

    With no flag, the wrapper receives ``None`` and omits the argv entry,
    so the C++ engine reads model_constants.yaml itself.
    """
    import mal_core.abm as abm_pkg

    captured: dict = {}

    def fake(**kwargs):
        captured.update(kwargs)
        return {"returncode": 0, "stdout": "", "stderr": ""}

    monkeypatch.setattr(abm_pkg, "run_abm_from_manifest", fake)
    from mal_core.cli import app

    result = runner.invoke(app, ["abm", "--aoi", "ghana"])
    assert result.exit_code == 0, _cli_text(result)
    for key in (
        "initial_human_prevalence",
        "initial_vector_infected_frac",
        "beta_hv",
        "beta_vh",
        "human_incubation_days",
        "human_infectious_days",
        "immunity_duration_days",
    ):
        assert captured[key] is None, f"{key} must defer to the YAML"

    result = runner.invoke(app, ["abm", "--aoi", "ghana", "--beta-hv", "0.42"])
    assert result.exit_code == 0, _cli_text(result)
    assert captured["beta_hv"] == pytest.approx(0.42)


def test_cli_help_does_not_validate(tmp_path, monkeypatch):
    from mal_core.cli import app

    broken = _tmp_yaml(
        tmp_path, lambda data: data["pluvial"].pop("rain_scale_mm"))
    monkeypatch.setenv(cv.ENV_VAR, str(broken))
    result = runner.invoke(app, ["score", "--help"])
    assert result.exit_code == 0
    assert "Score a completed ABM run" in result.output


def test_cli_announces_constants_path(tmp_path, monkeypatch, caplog):
    from mal_core.cli import app

    good = _tmp_yaml(tmp_path, lambda data: None)
    monkeypatch.setenv(cv.ENV_VAR, str(good))
    # Even with library logging at INFO, the user sees exactly one line:
    # the CLI echo. The library announcement is DEBUG-only (decision 6).
    with caplog.at_level(logging.INFO):
        result = runner.invoke(app, ["datasets", "--missing"])
    assert result.exit_code == 0
    # result.output is the mixed stream the user sees; _cli_text also
    # appends result.stderr, which would count the same line twice.
    assert f"model_constants: {good}" in result.output
    assert result.output.count(f"model_constants: {good}") == 1


# -- no duplicated validation logic -----------------------------------------

def test_no_duplicate_validation_in_cpp_or_thin_loader():
    repo = pathlib.Path(__file__).resolve().parents[1]
    cc = (repo / "src/mal_core/abm/src/config.cc").read_text(encoding="utf-8")
    assert "config invariant" not in cc
    assert "check_unknown" not in cc
    assert "1e-9" not in cc
    assert "!= 1.0" not in cc

    loader = (repo / "src/mal_core/habitat/config.py").read_text(
        encoding="utf-8")
    assert "def _check_invariants" not in loader
    assert "def _check_tree" not in loader
    assert "validate_model_config" in loader


# -- task-07 sections: probabilities, thresholds and kernels ---------------

@pytest.mark.parametrize("path,value", [
    (("transmission", "beta_hv"), 1.5),
    (("transmission", "beta_vh"), -0.1),
    (("transmission", "initial_human_prevalence"), 2.0),
    (("gonotrophic", "feeding_success_rate"), 1.2),
    (("ingest", "residential_from_indoor_frac"), 1.5),
])
def test_probability_must_be_a_fraction(tmp_path, path, value):
    def mutate(data):
        node = data
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert ".".join(path) in message
    assert "[0, 1]" in message


@pytest.mark.parametrize("path", [
    ("transmission", "human_incubation_days"),
    ("transmission", "human_infectious_days"),
    ("transmission", "human_immunity_days"),
    ("gonotrophic", "cycle_duration_days"),
    ("gonotrophic", "first_cycle_days"),
    ("gonotrophic", "resting_duration_days"),
])
def test_duration_must_be_positive(tmp_path, path):
    def mutate(data):
        data[path[0]][path[1]] = 0

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert ".".join(path) in message
    assert "> 0" in message


def test_thermal_thresholds_must_be_ordered(tmp_path):
    def mutate(data):
        data["thermal"]["efd_topt_c"] = 40.0

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "thermal.efd_*" in message
    assert "tmin < topt < tmax" in message


@pytest.mark.parametrize("stage", ["egg", "larva", "pupa"])
def test_stage_thresholds_must_be_ordered(tmp_path, stage):
    def mutate(data):
        data["thermal"][f"{stage}_development_tmin_c"] = 50.0

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert f"thermal.{stage}_development_tmin_c" in message


def test_egg_batch_ordering_invariant(tmp_path):
    def mutate(data):
        data["gonotrophic"]["egg_batch_min"] = 200

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "gonotrophic egg batch" in message
    assert "min <= mean <= max" in message


# -- Paso 4: movement / blood / dry season / male / mating keys ------------------

def test_paso4_keys_validate_with_plan_values():
    cfg = validate_model_config()
    row = cfg.species.coluzzii
    assert row.co2_activation_radius_m == 100.0
    assert row.daily_move_capacity_m == 590.0
    assert row.eggs_per_ul == 223.0
    assert row.aestivation_supported is True
    assert cfg.species.funestus.aestivation_supported is False
    assert cfg.integration.phase_duration_hours == [12.0, 4.0, 6.0, 2.0]
    assert cfg.mating.p_mate_male_fraction == 0.072
    assert cfg.mating.male_females_per_night_max == 3
    assert cfg.mating.rain_suppresses_swarming is True
    # Paso 8a: the swarm-site field and the swarm stimulus keys (plan §12 mating block)
    assert cfg.mating.swarm_min_separation_m == 11.0
    assert cfg.mating.swarm_capture_radius_m == 5.0
    assert cfg.mating.swarm_olfactory_radius_m == 30.0
    assert cfg.mating.swarm_visual_radius_m == 10.0
    assert cfg.mating.swarm_attraction_weight == 1.0
    assert cfg.mating.swarm_attraction_size_exponent == 0.0
    assert cfg.mating.swarm_loose_weight == 1.0
    assert not hasattr(cfg.mating, "female_attendance_rate")   # retired 2026-12-06 (decision F revised)
    assert row.male_daily_survival == 0.773
    assert cfg.contracts.habitat == "5.0"
    assert cfg.contracts.cogs_state == "5.0"   # one band (adult_cell_count), W3 step 2


def test_directed_flight_budget_is_derived(tmp_path):
    def mutate(data):
        data["species"]["coluzzii"]["directed_flight_budget_h"] = 1.0

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "species.coluzzii.directed_flight_budget_h is derived" in message


def test_cascade_radii_must_nest(tmp_path):
    def mutate(data):
        data["species"]["coluzzii"]["visual_radius_m"] = 60.0   # > olfactory

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "terminal < visual < olfactory < co2_activation" in message


def test_exploration_range_must_reach_activation_radius(tmp_path):
    def mutate(data):
        data["species"]["coluzzii"]["exploration_range_m"] = 50.0

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "exploration_range_m must be >= co2_activation_radius_m" in message


def test_first_cycle_target_must_exceed_meal_target(tmp_path):
    def mutate(data):
        data["species"]["coluzzii"]["first_cycle_target_ul"] = 0.4

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "first_cycle_target_ul must be > blood_meal_target_ul" in message


@pytest.mark.parametrize("key", ["probing_success_rate", "gonotrophic_arrest_prob_dry"])
def test_retired_species_keys_are_rejected(tmp_path, key):
    # poblacion-y-charcas §7: no reader in the engine, so the keys are retired
    # and the strict schema names them as unrecognized.
    def mutate(data):
        data["species"]["funestus"][key] = 0.3

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert key in message
    assert "unrecognized keys" in message


def test_phase_durations_must_add_up_to_24_hours(tmp_path):
    def mutate(data):
        data["integration"]["phase_duration_hours"] = [12.0, 4.0, 6.0, 3.0]

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "integration.phase_duration_hours must add up to 24 h" in message


def test_terminal_step_is_finer_than_olfactory(tmp_path):
    def mutate(data):
        data["integration"]["dt_terminal_s"] = 0.5

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "dt_terminal_s must be < dt_olfactory_s" in message


@pytest.mark.parametrize("key", ["p_mate_male_fraction", "p_mate_pairs_per_individual"])
def test_mating_fractions_in_unit_interval(tmp_path, key):
    def mutate(data):
        data["mating"][key] = 1.5

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert f"mating.{key} must be in [0, 1]" in message


def test_pairing_rule_is_quota_or_male_detection(tmp_path):
    def mutate(data):
        data["mating"]["pairing_rule"] = "tournament"

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "mating.pairing_rule must be 'quota' or 'male_detection'" in message


def test_male_detection_q_is_a_probability(tmp_path):
    def mutate(data):
        data["mating"]["male_detection_q"] = 1.2

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "mating.male_detection_q must be in [0, 1]" in message


def test_pairing_rule_default_keeps_the_quota():
    cfg = validate_model_config()
    assert cfg.mating.pairing_rule == "quota"
    assert 0.0 < cfg.mating.male_detection_q < 1.0


def test_swarm_capture_discs_cannot_overlap(tmp_path):
    def mutate(data):
        data["mating"]["swarm_capture_radius_m"] = 6.0   # > 11 / 2

    assert "swarm_capture_radius_m must be <= swarm_min_separation_m / 2" in _message(
        _tmp_yaml(tmp_path, mutate))


def test_swarm_visual_leg_is_inside_the_olfactory_leg(tmp_path):
    def mutate(data):
        data["mating"]["swarm_visual_radius_m"] = 40.0

    assert "swarm_visual_radius_m must be < swarm_olfactory_radius_m" in _message(
        _tmp_yaml(tmp_path, mutate))


def test_retired_female_attendance_rate_is_rejected(tmp_path):
    def mutate(data):
        data["mating"]["female_attendance_rate"] = 0.1033

    assert "female_attendance_rate" in _message(_tmp_yaml(tmp_path, mutate))


def test_habitat_contract_format(tmp_path):
    def mutate(data):
        data["contracts"]["habitat"] = "four"

    assert "contracts.habitat" in _message(_tmp_yaml(tmp_path, mutate))


@pytest.mark.parametrize("hour", [-1, 24])
def test_night_hours_must_be_in_day(tmp_path, hour):
    def mutate(data):
        data["dispersal"]["night_start_hour"] = hour

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "dispersal.night_start_hour" in message
    assert "[0, 24)" in message


def test_night_window_must_not_be_empty(tmp_path):
    def mutate(data):
        data["dispersal"]["night_end_hour"] = data["dispersal"]["night_start_hour"]

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "night_start_hour" in message


# -- task-08: wildlife class table and component weights --------------------

def test_wildlife_class_set_is_exact(tmp_path):
    def mutate(data):
        data["wildlife"]["class_suitability"].pop("snow_and_ice")

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "wildlife.class_suitability" in message
    assert "snow_and_ice" in message


def test_wildlife_extra_class_rejected(tmp_path):
    def mutate(data):
        data["wildlife"]["class_suitability"]["forest"] = 0.1

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "wildlife.class_suitability" in message
    assert "forest" in message


@pytest.mark.parametrize("value", [-0.1, 1.1])
@pytest.mark.parametrize("cls", ["water", "trees"])
def test_wildlife_suitability_must_be_a_fraction(tmp_path, cls, value):
    def mutate(data):
        data["wildlife"]["class_suitability"][cls] = value

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert f"wildlife.class_suitability.{cls}" in message
    assert "[0, 1]" in message


def test_wildlife_weights_must_sum_to_one(tmp_path):
    def mutate(data):
        data["wildlife"]["weights"]["habitat"] = 0.6

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "wildlife.weights sum" in message
    assert "1.0" in message


def test_wildlife_weight_must_be_a_fraction(tmp_path):
    def mutate(data):
        data["wildlife"]["weights"]["water"] = 1.5
        data["wildlife"]["weights"]["remoteness"] = -0.1

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "wildlife.weights.water" in message
    assert "wildlife.weights.remoteness" in message
    assert "[0, 1]" in message


def test_wildlife_unknown_weight_key_rejected(tmp_path):
    def mutate(data):
        data["wildlife"]["weights"]["built"] = 0.0

    message = _message(_tmp_yaml(tmp_path, mutate))
    assert "wildlife.weights.built" in message
    assert "unrecognized keys" in message


# -- Paso 2d: mobility keys (case L of plan individualization-paso-2d) -------

def test_mobility_values_are_the_published_table():
    cfg = validate_model_config()
    mob = cfg.mobility
    assert mob.out_radius_person_m == 1000.0
    assert mob.male_fraction_default == 0.5
    assert (mob.out_fraction.DAY.female, mob.out_fraction.DAY.male) == (0.17, 0.23)
    assert (mob.out_fraction.EVENING.female, mob.out_fraction.EVENING.male) == (0.23, 0.31)
    assert (mob.out_fraction.NIGHT.female, mob.out_fraction.NIGHT.male) == (0.06, 0.06)
    assert (mob.out_fraction.DAWN.female, mob.out_fraction.DAWN.male) == (0.07, 0.07)
    assert (mob.indoor_fraction.DAY, mob.indoor_fraction.EVENING,
            mob.indoor_fraction.NIGHT, mob.indoor_fraction.DAWN) == (
                0.53, 0.76, 0.99, 0.97)


@pytest.mark.parametrize("path,value,fragment", [
    (("mobility", "out_radius_person_m"), -1.0, "mobility.out_radius_person_m must be >= 0"),
    (("mobility", "male_fraction_default"), 1.2, "mobility.male_fraction_default must be in [0, 1]"),
    (("mobility", "male_fraction_default"), -0.1, "mobility.male_fraction_default must be in [0, 1]"),
    (("mobility", "out_fraction", "DAY", "female"), 1.5, "mobility.out_fraction.DAY.female must be in [0, 1]"),
    (("mobility", "out_fraction", "DAWN", "male"), -0.01, "mobility.out_fraction.DAWN.male must be in [0, 1]"),
    (("mobility", "indoor_fraction", "EVENING"), 1.01, "mobility.indoor_fraction.EVENING must be in [0, 1]"),
    (("mobility", "indoor_fraction", "DAY"), -0.5, "mobility.indoor_fraction.DAY must be in [0, 1]"),
])
def test_mobility_ranges_are_rejected(tmp_path, path, value, fragment):
    def mutate(data):
        node = data
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value

    assert fragment in _message(_tmp_yaml(tmp_path, mutate))


def test_mobility_can_be_switched_off(tmp_path):
    def mutate(data):
        data["mobility"]["out_radius_person_m"] = 0.0

    cfg = validate_model_config(_tmp_yaml(tmp_path, mutate))
    assert cfg.mobility.out_radius_person_m == 0.0


def test_mobility_dump_raw_is_flat_and_complete():
    from mal_core.habitat.config import dump_raw

    raw = dump_raw()
    keys = {k for k in raw if k.startswith("mobility.")}
    assert keys == {
        "mobility.out_radius_person_m", "mobility.male_fraction_default",
        *{f"mobility.out_fraction.{p}.{s}"
          for p in ("DAY", "EVENING", "NIGHT", "DAWN")
          for s in ("female", "male")},
        *{f"mobility.indoor_fraction.{p}"
          for p in ("DAY", "EVENING", "NIGHT", "DAWN")},
    }
    assert raw["mobility.out_fraction.EVENING.male"] == 0.31
