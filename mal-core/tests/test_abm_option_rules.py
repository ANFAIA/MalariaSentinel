"""The value rules of the options of ``malariasim abm`` (``mal_core.abm.option_rules``): one test per rule.

The refusal comes before any file is read and before any engine exists, so these tests need neither the data nor the
C++ module: the batch run, ``--print-engine-config`` and the live app must refuse the same value with the same
message (``test_the_three_routes_refuse_the_same_value``). The form side (``mal-ui/frontend/src/options.ts``) is
compared with the JSON of ``--print-option-rules`` by the test at the end of this file and by the frontend tests.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mal_core.abm import option_rules, wrapper
from mal_core.abm.option_rules import OptionError, check_option_values, parse_bbox, parse_detection_points

DATA_ROOT = Path(os.environ.get("MAL_UI_DATA_ROOT", Path.home() / ".cache" / "malariasentinel" / "data"))
HAS_DATA = (DATA_ROOT / "accra-coastal-test").is_dir()
RULES_JSON = Path(__file__).resolve().parents[2] / "mal-ui" / "frontend" / "src" / "option-rules.json"
runner = CliRunner()

# (option key, a value the rule refuses, the option's label): one row per rule of option_rules.RULES
BAD_VALUES = [
    ("year", 1899, "year"), ("year", 2101, "year"),
    ("month", 0, "month"), ("month", 13, "month"),
    ("seed", -1, "seed"), ("seed", 2147483648, "seed"),
    ("days", 0, "days"), ("days", 732, "days"),
    ("n_rollouts", 0, "rollouts"),
    ("threads", -1, "threads"), ("threads", 4097, "threads"),
    ("population_limit", -1, "population limit"),
    ("snapshot_every", -5, "snapshot every"),
    ("gif_every", 0, "gif every"), ("gif_fps", 0, "gif fps"), ("gif_max_width", 0, "gif max width"),
    ("bbox", "1,2,3", "bbox"), ("bbox", "1,2,0,0", "bbox"), ("bbox", "a,b,c,d", "bbox"),
    ("seeding_mode", "banana", "seeding mode"),
    ("seed_adults_per_patch", -1, "seed adults per patch"), ("seed_immatures_per_patch", -1, "seed immatures per patch"),
    ("host_seeding_radius_km", 0.0, "host seeding radius km"), ("host_seeding_radius_km", -1.0, "host seeding radius km"),
    ("n_detections", -1, "n detections"), ("n_adults_per_detection", -1, "n adults per detection"),
    ("n_larvae_per_detection", -1, "n larvae per detection"),
    ("detection_points", "banana", "detection points"),
    ("detection_radius_km", 0.0, "detection radius km"),
    ("transmission_snapshot_every", -1, "transmission snapshot every"),
    ("human_seeding_mode", "banana", "human seeding mode"),
    ("human_outbreak_day", -3, "human outbreak day"), ("human_outbreak_foci", -1, "human outbreak foci"),
    ("human_outbreak_cases", -4.0, "human outbreak cases"), ("human_min_cell_pop", -1.0, "human min cell pop"),
    ("human_foci_coords", "xx", "human foci coords"),
    ("human_cluster_radius_km", -1.0, "human cluster radius km"),
    ("human_outbreak_min_density", -1.0, "human outbreak min density"),
    ("human_cluster_max_core_pop", -1.0, "human cluster max core pop"),
    ("initial_human_prevalence", -2.0, "initial human prevalence"),
    ("initial_human_prevalence", float("nan"), "initial human prevalence"),
    ("initial_vector_infected_frac", 1.7, "initial vector infected frac"),
    ("beta_hv", 1.5, "beta hv"), ("beta_hv", -0.3, "beta hv"), ("beta_hv", float("nan"), "beta hv"),
    ("beta_hv", float("inf"), "beta hv"), ("beta_vh", 2, "beta vh"),
    ("human_incubation_days", 0, "human incubation days"),
    ("human_infectious_days", -2, "human infectious days"),
    ("immunity_duration_days", 0, "immunity duration days"),
]


@pytest.mark.parametrize("key, value, label", BAD_VALUES, ids=[f"{k}={v}" for k, v, _ in BAD_VALUES])
def test_each_rule_refuses_its_bad_value_and_names_the_option(key, value, label):
    with pytest.raises(OptionError) as refused:
        check_option_values({key: value})
    assert refused.value.option == label
    assert str(refused.value).startswith(f"{label} must be ")


@pytest.mark.parametrize("key, value", [
    ("year", 2024), ("month", 12), ("seed", 0), ("seed", 2147483647), ("days", 731), ("n_rollouts", 3),
    ("threads", 0), ("population_limit", 0), ("snapshot_every", 0), ("gif_every", 1), ("gif_max_width", 8192),
    ("bbox", "-0.45,5.5,0.1,6.0"), ("seeding_mode", "host-weighted"), ("host_seeding_radius_km", 5.0),
    ("detection_points", "5.6,-0.2;5.7,-0.1"), ("transmission_snapshot_every", 0),
    ("human_seeding_mode", "uniform-legacy"), ("human_foci_coords", "10,12:50;20,30"),
    ("beta_hv", 0.0), ("beta_hv", 1.0), ("beta_vh", 1e-7), ("human_incubation_days", 1),
])
def test_a_value_inside_its_rule_is_accepted(key, value):
    check_option_values({key: value})


@pytest.mark.parametrize("values", [
    {}, {"threads": None}, {"bbox": ""}, {"detection_points": ""}, {"human_foci_coords": "  "}, {"beta_hv": None},
])
def test_a_missing_none_or_blank_value_is_not_given(values):
    check_option_values(values)


def test_explicit_seeding_needs_its_detection_points():
    with pytest.raises(OptionError) as refused:
        check_option_values({"seeding_mode": "explicit"})
    assert refused.value.option == "detection points"
    check_option_values({"seeding_mode": "explicit", "detection_points": "5.6,-0.2"})


def test_explicit_human_seeding_needs_its_foci():
    with pytest.raises(OptionError) as refused:
        check_option_values({"human_seeding_mode": "explicit"})
    assert refused.value.option == "human foci coords"
    check_option_values({"human_seeding_mode": "explicit", "human_foci_coords": "10,12:50"})


@pytest.mark.parametrize("text", ["5.6,-0.2", "5.6037,-0.187;5.65,-0.2"])
def test_detection_points_become_pairs_of_floats(text):
    points = parse_detection_points(text)
    assert points and all(len(p) == 2 and all(isinstance(x, float) for x in p) for p in points)


@pytest.mark.parametrize("text", ["banana", "5.6", "5.6,-0.2;", "91,0", "0,181", "nan,0", "1,2,3"])
def test_malformed_detection_points_are_none(text):
    assert parse_detection_points(text) is None


def test_bbox_is_four_numbers_west_before_east_and_south_before_north():
    assert parse_bbox("-0.45,5.5,0.1,6.0") == [-0.45, 5.5, 0.1, 6.0]
    assert parse_bbox([-0.45, 5.5, 0.1, 6.0]) == [-0.45, 5.5, 0.1, 6.0]
    assert parse_bbox("0,0,0,1") is None and parse_bbox("1,2,3") is None and parse_bbox("x,0,1,1") is None


@pytest.mark.parametrize("text", ["10,12:50;20,30", "3,4", "0,0:0.5"])
def test_foci_grammar_of_the_engine(text):
    check_option_values({"human_foci_coords": text})


@pytest.mark.parametrize("rule, text", [
    (option_rules.Rule("a", "a", "float", 1e-12), "a number at least 1e-12"),
    (option_rules.Rule("a", "a", "int", 0, 1e9), "a whole number from 0 to 1000000000"),
    (option_rules.Rule("a", "a", "int", 0, 9e18), "a whole number from 0 to 9000000000000000000"),
    (option_rules.Rule("a", "a", "float", 0, 1), "a number from 0 to 1"),
    (option_rules.Rule("a", "a", "int", 1), "a whole number at least 1"),
])
def test_the_phrase_of_a_rule_is_the_form_s_text(rule, text):
    assert option_rules.phrase(rule) == text


def _refusal(call):
    try:
        call()
    except OptionError as exc:
        return exc.option, str(exc)
    raise AssertionError("no refusal")


@pytest.mark.parametrize("key, value", [
    ("beta_hv", 1.5), ("human_outbreak_cases", -4.0), ("n_rollouts", 0), ("seed", -1), ("days", 0),
    ("human_seeding_mode", "banana"), ("transmission_snapshot_every", -1),
])
def test_the_three_routes_refuse_the_same_value_with_the_same_message(key, value, monkeypatch):
    """The batch run, ``--print-engine-config`` and the live app's config bridge: same option, same message."""
    def no_engine(*args, **kwargs):
        raise AssertionError("the engine must not run when an option is refused")

    monkeypatch.setattr(wrapper, "run_in_process", no_engine)
    base = {"aoi": "accra-coastal-test"}
    batch = _refusal(lambda: wrapper.run_abm_from_manifest(**base, **{key: value}))
    printed = _refusal(lambda: wrapper.engine_config_from_manifest(**base, **{key: value}))
    assert batch == printed

    from mal_core.cli import app

    flag = "--" + key.replace("_", "-")
    result = runner.invoke(app, ["abm", "--print-engine-config", "--aoi", "accra-coastal-test", flag, str(value)])
    assert result.exit_code == 1, result.output
    error = json.loads(result.stdout)["error"]
    assert (error["option"], error["message"]) == batch

    result = runner.invoke(app, ["abm", "--aoi", "accra-coastal-test", flag, str(value)])
    assert result.exit_code == 1
    assert batch[1] in result.output


def test_the_live_app_refuses_several_rollouts_and_a_gif_with_their_names():
    with pytest.raises(OptionError) as refused:
        wrapper.check_live_options(1, None, 2, None)
    assert refused.value.option == "rollouts"
    with pytest.raises(OptionError) as refused:
        wrapper.check_live_options(1, None, 1, "x.gif")
    assert refused.value.option == "gif"


def test_zero_rollouts_is_refused_by_name():
    """n-rollouts 0 used to run as one rollout in silence; it is now refused by name (the rule is ``at least 1``)."""
    with pytest.raises(OptionError) as refused:
        check_option_values({"n_rollouts": 0})
    assert refused.value.option == "rollouts"


@pytest.mark.skipif(not HAS_DATA, reason="needs accra-coastal-test data")
def test_the_year_without_data_is_named_as_the_year(tmp_path):
    with pytest.raises(OptionError) as refused:
        wrapper.engine_config_from_manifest(aoi="accra-coastal-test", data_root=DATA_ROOT, year=1950)
    assert refused.value.option == "year"


@pytest.mark.skipif(not HAS_DATA, reason="needs accra-coastal-test data")
def test_an_undeclared_scenario_is_named_as_the_scenario():
    with pytest.raises(OptionError) as refused:
        wrapper.engine_config_from_manifest(aoi="accra-coastal-test", data_root=DATA_ROOT, scenario="E99")
    assert refused.value.option == "scenario"


@pytest.mark.skipif(not HAS_DATA, reason="needs accra-coastal-test data")
def test_threads_population_limit_and_explicit_points_reach_the_engine_config(tmp_path):
    config = wrapper.engine_config_from_manifest(
        aoi="accra-coastal-test", data_root=DATA_ROOT, seeding_mode="explicit", detection_points="5.6,-0.2;5.7,-0.1",
        threads=3, population_limit=50, output_dir=tmp_path)
    assert config["threads"] == 3 and config["max_population"] == 50
    assert config["detection_points"] == [[5.6, -0.2], [5.7, -0.1]]
    assert "population_limit" not in config


def test_print_option_rules_is_the_rules_as_json():
    from mal_core.cli import app

    result = runner.invoke(app, ["abm", "--print-option-rules"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == json.loads(json.dumps(option_rules.option_rules(), sort_keys=True))


def test_the_form_s_rules_file_is_the_one_the_command_prints():
    """``mal-ui/frontend/src/option-rules.json`` is read by the frontend tests: regenerate it when a rule changes with
    ``malariasim abm --print-option-rules > mal-ui/frontend/src/option-rules.json``."""
    assert json.loads(RULES_JSON.read_text(encoding="utf-8")) == json.loads(json.dumps(option_rules.option_rules()))


@pytest.mark.skipif(not HAS_DATA, reason="needs accra-coastal-test data (the folder is made after the data is checked)")
def test_an_output_dir_that_cannot_be_created_is_named_as_the_output_dir(tmp_path):
    not_a_folder = tmp_path / "file"
    not_a_folder.write_text("x", encoding="utf-8")
    with pytest.raises(OptionError) as refused:
        wrapper.build_engine_flags("accra-coastal-test", data_root=DATA_ROOT, output_dir=not_a_folder / "sub")
    assert refused.value.option == "output dir"
