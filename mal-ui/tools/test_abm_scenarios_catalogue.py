"""Tests of abm_scenarios_catalogue.py: the catalogue of the ABM scenarios, built without the engine.

Run on the host: python -m pytest mal-ui/tools/test_abm_scenarios_catalogue.py
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest
import yaml

TOOL = Path(__file__).resolve().parent / "abm_scenarios_catalogue.py"
_spec = importlib.util.spec_from_file_location("abm_scenarios_catalogue", TOOL)
tool = importlib.util.module_from_spec(_spec)
sys.modules["abm_scenarios_catalogue"] = tool
_spec.loader.exec_module(tool)

EXPECTED_IDS = (
    ["E00", "E01A", "E01B"]
    + [f"E{i:02d}" for i in range(2, 23) if i not in (8, 10, 12, 17)]    # E08, E10, E12 and E17 are retired
    + [f"E{i:02d}" for i in range(24, 29)]
    + ["E-DF"]
    + ["E40", "E41", "E42"]
)
ENTRY_KEYS = [
    "id", "title", "description", "setup", "implies", "expected", "closes", "executable_today", "today",
    "implemented", "mode", "seed", "days", "variant", "variants", "seeded", "paper_refs", "checks", "targets", "status", "reason",
    "has_recording",
]
TEXT_KEYS = ["title", "description", "setup", "implies", "expected"]


@pytest.fixture(scope="module")
def harness():
    return tool.load_harness()


@pytest.fixture(scope="module")
def catalogue():
    return tool.build_catalogue()


@pytest.fixture(scope="module")
def by_id(catalogue):
    return {entry["id"]: entry for entry in catalogue["scenarios"]}


def _write_synthetic_tree(root: Path, specs: dict[str, dict], catalog: dict[str, dict], tests: str) -> dict:
    """A scenarios directory, a catalog.yaml and one test module, all under root; returns build_catalogue kwargs."""
    scenarios = root / "scenarios"
    scenarios.mkdir()
    for sid, spec in specs.items():
        (scenarios / f"{sid}.json").write_text(json.dumps({"id": sid, **spec}), encoding="utf-8")
    catalog_path = scenarios / "catalog.yaml"
    catalog_path.write_text(yaml.safe_dump(catalog, sort_keys=False), encoding="utf-8")
    test_file = root / "test_synthetic.py"
    test_file.write_text(tests, encoding="utf-8")
    return {"scenarios_dir": scenarios, "catalog_path": catalog_path, "test_files": [test_file]}


def _catalog_entry(title: str) -> dict:
    return {
        "title": title, "purpose": f"{title} purpose.", "setup": f"{title} setup.",
        "implies": f"{title} implies.", "expected": f"{title} expected.", "closes": "none",
        "executable_today": "full", "today": "",
    }


SYNTH_SPEC = {"mode": "gate", "seed": 7, "days": 2, "agents": [{"x": 1, "y": 1, "sex": "FEMALE"}],
              "aquatic": [{"count": 3}, {"count": 4}], "humans": [], "expectations": []}

SYNTH_TESTS = '''
import pytest
import mal_core_placeholder as h


def test_e19_bites_twice():
    """Bites twice.

    A second paragraph that must not appear."""
    h.run_scenario("E19")


def test_e1_only():
    pass


def test_e1x_is_different():
    pass


@pytest.mark.parametrize("scenario_id", ["E1"])
def test_literal_list(scenario_id):
    pass


@pytest.mark.parametrize("scenario_id", h.ALL_IDS)
def test_over_all_ids(scenario_id):
    pass


def test_body_string_only():
    assert h.runs_of("E19")


def test_nothing_here():
    assert True
'''


# --- the catalogue itself -------------------------------------------------------------------------------------------

def test_catalogue_has_the_29_ids_in_the_expected_order(catalogue):
    assert [entry["id"] for entry in catalogue["scenarios"]] == EXPECTED_IDS
    assert len(catalogue["scenarios"]) == 29
    assert not {"E08", "E10", "E12", "E17", "E23"} & {entry["id"] for entry in catalogue["scenarios"]}
    assert catalogue["version"] == 3
    assert catalogue["source"] == "mal-core/src/mal_core/abm/tests/scenarios/catalog.yaml"


def test_entries_have_the_documented_keys_in_order(catalogue):
    for entry in catalogue["scenarios"]:
        assert list(entry.keys()) == ENTRY_KEYS, entry["id"]
        assert list(entry["seeded"].keys()) == ["mosquitoes", "people", "aquatic"]


@pytest.mark.parametrize("field", TEXT_KEYS)
def test_every_entry_has_non_empty_text(by_id, field):
    empty = [sid for sid, entry in by_id.items() if not entry[field].strip()]
    assert empty == []


UNIMPLEMENTED = ["E04", "E05", "E06", "E11", "E16"]


def test_the_five_unimplemented_scenarios_are_greyed_and_say_what_is_missing(catalogue, by_id):
    flags = {entry["id"]: entry["implemented"] for entry in catalogue["scenarios"]}
    assert [sid for sid, ok in flags.items() if ok is False] == UNIMPLEMENTED
    assert all(ok is True for sid, ok in flags.items() if sid not in UNIMPLEMENTED)
    for sid in UNIMPLEMENTED:
        assert re.match(r"^Not implemented: needs Step \d+ \(.+\)\.$", by_id[sid]["today"]), sid
    assert by_id["E16"]["today"].startswith("Not implemented: needs Step 8 (bed nets")


def test_e_df_sits_between_e28_and_e40(catalogue):
    ids = [entry["id"] for entry in catalogue["scenarios"]]
    assert ids.index("E28") < ids.index("E-DF") < ids.index("E40")


def test_e27_variant_and_seeded_counts_match_the_harness(by_id, harness):
    label, first = harness.expand_variants(harness.load_spec("E27"))[0]
    entry = by_id["E27"]
    assert entry["variant"] == label == "control"
    assert entry["variants"] == ["control", "treatment"]
    assert entry["seeded"]["mosquitoes"] == len(first["agents"]) + len(first.get("females", []))
    assert entry["seeded"]["people"] == len(first["humans"])
    assert entry["seeded"]["aquatic"] == sum(lot["count"] for lot in first["aquatic"])


def test_e07_has_the_emergence_expectation_and_its_test(by_id):
    checks = by_id["E07"]["checks"]
    expectations = [c for c in checks if c["source"] == "expectation"]
    assert [c["name"] for c in expectations] == ["emergence_at_pool:expectation"]
    assert "pool 0 within 1.0 m" in expectations[0]["asserts"]
    tests = {c["name"]: c for c in checks if c["source"] == "test"}
    assert "test_e07_female_lays_in_the_pool_and_later_her_adults_emerge_there" in tests
    assert tests["test_e07_female_lays_in_the_pool_and_later_her_adults_emerge_there"]["node_id"] == (
        "test_scenarios.py::test_e07_female_lays_in_the_pool_and_later_her_adults_emerge_there")


def test_test_parametrised_over_all_ids_is_associated_with_e05_by_node_id(by_id):
    checks = [c for c in by_id["E05"]["checks"] if c["name"] == "test_adult_conservation_identity"]
    assert len(checks) == 1
    assert checks[0]["node_id"].endswith("[E05]")
    assert checks[0]["file"] == "test_scenarios.py"
    assert checks[0]["variant"] is None


def test_every_expectation_becomes_one_check_and_an_empty_list_gives_none(by_id, harness):
    for sid in EXPECTED_IDS:
        raw = harness.load_spec(sid)["expectations"]
        expectation_checks = [c for c in by_id[sid]["checks"] if c["source"] == "expectation"]
        assert len(expectation_checks) == len(raw), sid
    assert [c for c in by_id["E00"]["checks"] if c["source"] == "expectation"] == []


def test_variant_fields_follow_the_expanded_variants(by_id):
    assert by_id["E20"]["variant"] == "n32"
    assert by_id["E20"]["variants"] == ["n32", "n64", "n128", "n256", "n512"]
    assert by_id["E-DF"]["variant"] is None
    assert by_id["E-DF"]["variants"] == []


def test_test_checks_point_at_the_three_scenario_modules(catalogue):
    allowed = {"test_scenarios.py", "test_bite_scenarios.py", "test_pool_scenarios.py"}
    for entry in catalogue["scenarios"]:
        for check in entry["checks"]:
            if check["source"] == "test":
                assert check["file"] in allowed
                assert check["node_id"].startswith(check["file"] + "::")


def test_no_entry_cites_an_acceptance_id(catalogue):
    # Acceptance ids of the plans look like "test_L35" or "L35[pausing]"; the limitation labels of the catalogue
    # (L1, L6, L11) are not acceptance ids and may stay.
    pattern = re.compile(r"test_L\d|\bL\d+\[")
    offenders = []
    for entry in catalogue["scenarios"]:
        for field in ("title", "description", "setup", "implies", "expected", "today"):
            if pattern.search(entry[field]):
                offenders.append((entry["id"], field))
    assert offenders == []


def test_muriu_reference_belongs_to_e20(by_id):
    assert "Muriu et al. 2013" in by_id["E20"]["paper_refs"]
    assert "Muriu" in by_id["E20"]["description"]


def test_committed_file_matches_what_the_tool_generates():
    assert tool.main(["--check"]) == 0


def test_implemented_defaults_to_true_and_must_be_a_boolean(tmp_path, harness):
    specs = {"E1": dict(SYNTH_SPEC), "E2": dict(SYNTH_SPEC)}
    catalog = {"E1": _catalog_entry("One"), "E2": {**_catalog_entry("Two"), "implemented": False}}
    kwargs = _write_synthetic_tree(tmp_path, specs, catalog, "def test_plain():\n    pass\n")
    built = tool.build_catalogue(ids=["E1", "E2"], harness=harness, **kwargs)
    assert [e["implemented"] for e in built["scenarios"]] == [True, False]
    catalog["E2"]["implemented"] = "no"
    (tmp_path / "scenarios" / "catalog.yaml").write_text(yaml.safe_dump(catalog, sort_keys=False), encoding="utf-8")
    with pytest.raises(ValueError, match="E2: catalog.yaml 'implemented' must be true or false"):
        tool.build_catalogue(ids=["E1", "E2"], harness=harness, **kwargs)


def test_check_mode_fails_on_a_stale_file_and_write_mode_repairs_it(tmp_path):
    stale = tmp_path / "catalogue.json"
    assert tool.main(["--check", "--out", str(stale)]) == 1      # missing counts as out of date
    stale.write_text("{}\n", encoding="utf-8")
    assert tool.main(["--check", "--out", str(stale)]) == 1
    assert tool.main(["--out", str(stale)]) == 0
    assert tool.main(["--check", "--out", str(stale)]) == 0
    assert stale.read_text(encoding="utf-8") == tool.render(tool.build_catalogue())


# --- the paper references ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "expected"), [
    ("the curve of Muriu et al. 2013 in the field", ["Muriu et al. 2013"]),
    ("Charlwood et al. 2003 (Sao Tome, Malaria J 2:9)", ["Charlwood et al. 2003"]),
    ("Bimbile Somda et al. 2018 (PLoS ONE)", ["Bimbile Somda et al. 2018"]),
    ("Stone and Smith et al., 2011 found", ["Stone and Smith et al. 2011"]),
    ("Dao 2008 estimates about 12 percent", ["Dao et al. 2008"]),
    ("Abdulai et al. 2026, sum of the cells", ["Abdulai et al. 2026"]),
    ("rain fell from March 1999 to February 2000", []),
    ("muriu et al. 2013 in lower case", []),
    ("Muriu et al. without a year", []),
])
def test_reference_regex(text, expected):
    assert tool.extract_refs([text]) == expected


def test_references_are_deduplicated_across_texts_in_first_seen_order():
    texts = ["Dao et al. 2008 and Muriu et al. 2013.", "Dao 2008 again; Stone et al. 2011", "Muriu et al. 2013"]
    assert tool.extract_refs(texts) == ["Dao et al. 2008", "Muriu et al. 2013", "Stone et al. 2011"]


# --- the associations and the checks, on a synthetic tree -------------------------------------------------------

@pytest.fixture
def synthetic(tmp_path, harness):
    specs = {
        "E1": {**SYNTH_SPEC, "expectations": [
            {"kind": "metric_target", "metric": "wet_fraction", "target": 0.2, "tol": 0.02, "variant": "v1"},
            {"metric": "unkinded"},
        ]},
        "E19": {**SYNTH_SPEC, "variants": [{"label": "a", "seed": 2}, {"label": "b"}], "expectations": []},
    }
    catalog = {"E1": _catalog_entry("One"), "E19": _catalog_entry("Ten")}
    kwargs = _write_synthetic_tree(tmp_path, specs, catalog, SYNTH_TESTS)
    return tool.build_catalogue(ids=["E1", "E19"], harness=harness, **kwargs)


def test_a_short_id_does_not_match_longer_ids(synthetic):
    by_id = {entry["id"]: entry for entry in synthetic["scenarios"]}
    e1 = {c["name"] for c in by_id["E1"]["checks"] if c["source"] == "test"}
    e19 = {c["name"] for c in by_id["E19"]["checks"] if c["source"] == "test"}
    assert e1 == {"test_e1_only", "test_literal_list"}      # not test_e1x_... (a letter follows), not test_e19_...
    assert e19 == {"test_e19_bites_twice", "test_over_all_ids", "test_body_string_only"}


def test_node_ids_carry_the_id_only_for_parametrised_association(synthetic):
    checks = {c["name"]: c for entry in synthetic["scenarios"] for c in entry["checks"]
              if c["source"] == "test" and entry["id"] == "E19"}
    assert checks["test_over_all_ids"]["node_id"] == "test_synthetic.py::test_over_all_ids[E19]"
    assert checks["test_e19_bites_twice"]["node_id"] == "test_synthetic.py::test_e19_bites_twice"
    assert checks["test_body_string_only"]["node_id"] == "test_synthetic.py::test_body_string_only"


def test_the_docstring_contributes_only_its_first_paragraph(synthetic):
    check = next(c for c in synthetic["scenarios"][1]["checks"] if c["name"] == "test_e19_bites_twice")
    assert check["asserts"] == "Bites twice."


def test_expectation_names_fall_back_and_unkinded_ones_are_pending(synthetic):
    e1 = synthetic["scenarios"][0]
    expectations = [c for c in e1["checks"] if c["source"] == "expectation"]
    assert [c["name"] for c in expectations] == ["metric_target:wet_fraction", "pending"]
    assert expectations[0]["variant"] == "v1"
    assert expectations[0]["file"] is None
    assert "0.2" in expectations[0]["asserts"] and "v1" in expectations[0]["asserts"]


def test_variants_and_seeded_counts_come_from_the_first_expanded_variant(synthetic):
    e19 = synthetic["scenarios"][1]
    assert e19["variant"] == "a"
    assert e19["variants"] == ["a", "b"]
    assert e19["seeded"] == {"mosquitoes": 1, "people": 0, "aquatic": 7}
    assert e19["status"] == "not run" and e19["reason"] is None and e19["has_recording"] is False


def test_a_missing_text_field_is_an_error(tmp_path, harness):
    specs = {"E1": dict(SYNTH_SPEC)}
    catalog = {"E1": {**_catalog_entry("One"), "implies": "   "}}
    kwargs = _write_synthetic_tree(tmp_path, specs, catalog, "def test_plain():\n    pass\n")
    with pytest.raises(ValueError, match="E1: catalog.yaml has no 'implies'"):
        tool.build_catalogue(ids=["E1"], harness=harness, **kwargs)


def test_targets_are_declared_for_e13_e24_e41_and_nowhere_else(by_id):
    withs = {sid for sid, e in by_id.items() if e["targets"]}
    assert withs == {"E13", "E24", "E41"}
    e24 = {t["id"]: t for t in by_id["E24"]["targets"]}
    assert e24["E24.days_with_water"]["expected"] == {
        "point": 61.8, "se": 10.5, "low": None, "high": None, "stated_as": "point_se"}
    assert e24["E24.days_with_water"]["unit"] == "days" and e24["E24.days_with_water"]["seeds"]["count"] == 10
    assert all(t["source"]["ref"] and t["source"]["locator"] for e in by_id.values() for t in e["targets"])
    assert "0.11" not in by_id["E24"]["expected"] and "0.22" not in by_id["E24"]["expected"]


def test_a_target_without_unit_or_source_is_rejected(harness):
    mismatch = tool.load_mismatch()
    good = {"id": "X.q", "metric": "q", "quantity": "a quantity", "unit": "days",
            "expected": {"point": 1.0, "stated_as": "point"}, "source": {"ref": "A et al. 2000", "locator": "Table 1"},
            "seeds": {"first": 1, "count": 10}}
    assert tool.build_targets("X", {"targets": [good]}, mismatch)[0]["id"] == "X.q"
    for bad in ({**good, "unit": ""}, {**good, "source": {"ref": "A"}}, {**good, "expected": {"point": 1.0}}):
        with pytest.raises(ValueError):
            tool.build_targets("X", {"targets": [bad]}, mismatch)
