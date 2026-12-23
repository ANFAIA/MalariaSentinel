"""Engine-free tests of the pool scenarios E20-E26 and of the harness pool route
(plan charcas-individuales, package F, wave W1).

Nothing here runs the binary. These tests pin the six scenario files and the
example fixture respect the frozen schema (DIP section 2), load and expand, the harness
prepares the engine file and the constants copy correctly, and the expectation
checks behave. They run on any platform.
"""

from __future__ import annotations

import json
import statistics

import pytest
import yaml
from scenarios import harness as h

FIXTURE = h.SCENARIOS_DIR.parent / "fixtures" / "pool_scenario_example.json"

# Engine-side keys of the frozen schema (what the engine parser reads in W2)
# plus the base keys every scenario already has.
ENGINE_KEYS = {
    "id", "mode", "seed", "days", "agents", "aquatic", "humans",
    "overrides", "variants", "expectations",
    "pools", "z_fixed", "rain_series_mm", "rain_sample", "salinity_psu", "females",
    "observe_from_day",
}
SCHEMA_KEYS = ENGINE_KEYS | set(h.HARNESS_KEYS) | {"_comment"}
POOL_TYPES = {"Open", "Crop", "Urban", "Surface", "Wetland"}
EXPECTATION_KINDS = {
    "metric_target", "metric_bound", "excess_vs_control", "ratio_to_control",
    "spearman_positive", "report_only", "emergence_at_pool",
}
FEMALE_STATES = {"gravid", "host_seeking"}


def _validate_pools(pools: list[dict]) -> None:
    ids = [p["id"] for p in pools]
    assert len(set(ids)) == len(ids)
    for p in pools:
        assert set(p) == {"id", "x", "y", "area_m2", "xi", "type"}
        assert p["area_m2"] > 0.0
        assert 0.0 <= p["xi"] <= 1.0
        assert p["type"] in POOL_TYPES


def _validate_pool_spec(spec: dict) -> None:
    """The frozen scenario schema, applied to a spec or an expanded variant."""
    assert set(spec) <= SCHEMA_KEYS, set(spec) - SCHEMA_KEYS
    if "pools" in spec:
        _validate_pools(spec["pools"])
    pool_ids = {p["id"] for p in spec.get("pools", [])}
    for lot in spec.get("aquatic", []):
        assert set(lot) <= {"pool_id", "stage", "instar", "count", "development"}
        assert lot["pool_id"] in pool_ids
        assert lot["count"] > 0
    for f in spec.get("females", []):
        assert set(f) == {"x", "y", "state"} and f["state"] in FEMALE_STATES
    if "rain_series_mm" in spec:
        assert len(spec["rain_series_mm"]) == spec["days"]
        assert all(r >= 0.0 for r in spec["rain_series_mm"])
    if "rain_sample" in spec:
        assert spec["rain_sample"] == {"source": "paaijmans_nights", "n": 26}
    if "z_fixed" in spec:
        assert 0.0 <= spec["z_fixed"] <= 1.0
    assert spec.get("salinity_psu", 0.0) >= 0.0
    if "seeds" in spec or "replicas" in spec:
        assert len(spec["seeds"]) == spec["replicas"]
        assert len(set(spec["seeds"])) == spec["replicas"]
    for e in spec.get("expectations", []):
        assert e["kind"] in EXPECTATION_KINDS
        assert e["applies_when"] == "pools_enabled"


# --- the schema --------------------------------------------------------------

def test_example_fixture_respects_the_schema():
    spec = json.loads(FIXTURE.read_text())
    # the fixture is the schema example, not a runnable scenario: it has no id
    assert set(spec) <= SCHEMA_KEYS | {"id"}
    _validate_pools(spec["pools"])
    assert spec["aquatic"][0]["pool_id"] in {p["id"] for p in spec["pools"]}
    assert set(spec["females"][0]) == {"x", "y", "state"}


def test_pool_ids_are_the_plan_numbers_and_ids_stay_legacy():
    assert h.POOL_IDS == ["E20", "E21", "E22", "E24", "E25", "E26"]    # E23 is retired
    assert h.ALL_IDS == ["E00", "E01A", "E01B"] + [f"E{i:02d}" for i in range(2, 20) if i not in (8, 10, 12, 17)]   # E01 split into E01A/E01B; E08, E10, E12, E17 retired
    for sid in h.POOL_IDS:
        assert (h.SCENARIOS_DIR / f"{sid}.json").exists()


@pytest.mark.parametrize("scenario_id", h.POOL_IDS)
def test_pool_scenario_loads_expands_and_respects_the_schema(scenario_id):
    spec = h.load_spec(scenario_id)
    assert spec["mode"] in {"gate", "report"}
    assert spec["agents"] == [] and spec["humans"] == []
    expanded = h.expand_variants(spec)
    labels = [lab for lab, _ in expanded]
    assert len(set(labels)) == len(labels)
    for _label, v in expanded:
        assert v["id"] == scenario_id
        _validate_pool_spec({k: val for k, val in v.items() if k != "variants"} | {"variants": []})
        # every expectation names a variant that exists
        for e in v.get("expectations", []):
            assert e.get("variant") in (None, *labels)
            for key in ("control",):
                assert e.get(key) in (None, *labels)


@pytest.mark.parametrize("scenario_id", h.POOL_IDS)
def test_pool_scenario_prepares_an_engine_file_with_no_harness_keys(scenario_id):
    spec = h.load_spec(scenario_id)
    for _, v in h.expand_variants(spec):
        if "rain_series_source" in v:      # needs the calibration CSVs of package A
            continue
        eng = h.prepare_pool_spec(v)
        assert not (set(eng) & h.HARNESS_KEYS)
        assert set(eng) <= ENGINE_KEYS
        assert eng["variants"] == []
        assert eng.get("pools")
        _validate_pools(eng["pools"])


def test_numbers_of_the_cases_match_the_plan():
    e20 = h.load_spec("E20")
    assert e20["replicas"] == 200 and e20["pools"][0]["area_m2"] == 0.096
    assert [v["aquatic"][0]["count"] for v in e20["variants"]] == [32, 64, 128, 256, 512]
    targets = {e["variant"]: (e["target"], e["tol"], e["reported_vs"], e["reported_dev_max"])
               for e in e20["expectations"] if e["kind"] == "metric_target"}
    assert targets == {"n32": (0.44, 0.02, 0.43, 0.035), "n128": (0.29, 0.02, 0.32, 0.035),
                       "n512": (0.12, 0.02, 0.09, 0.035)}
    assert all(r == 0.0 for r in e20["rain_series_mm"])      # no rain, no desiccation

    e21 = h.load_spec("E21")
    assert e21["replicas"] == 200
    kinds = {e["variant"]: e for e in e21["expectations"] if e["kind"] == "excess_vs_control"}
    assert (kinds["l1"]["target"], kinds["l1"]["se"]) == (0.175, 0.012)
    assert (kinds["l4"]["target"], kinds["l4"]["se"]) == (0.048, 0.005)
    wet = {v["label"]: v for v in e21["variants"]}
    assert wet["l1"]["rain_sample"]["n"] == 26 and wet["l1"]["aquatic"][0]["instar"] == 1
    assert wet["l4"]["aquatic"][0]["instar"] == 4 and wet["l4"]["aquatic"][0]["count"] == 160

    e22 = h.load_spec("E22")
    assert e22["pools_generate"]["count"] == 10_000
    assert [e["target"] for e in e22["expectations"]] == [0.2, 0.5, 0.8]
    assert {e["tol"] for e in e22["expectations"]} == {0.02}

    e24 = h.load_spec("E24")
    assert e24["mode"] == "report" and e24["pools_generate"]["count"] == 32
    assert e24["days"] == 366 and e24["rain_series_source"]["warmup_days"] == 60
    assert "tolerances" not in e24                         # the band 0.11-0.22 is not in the paper
    assert [t["id"] for t in e24["targets"]] == ["E24.days_with_water", "E24.six_day_occasions"]
    assert e24["seeds"] == list(range(20262024, 20262034)) and e24["variants"][0]["label"] == "tau5"

    e25 = h.load_spec("E25")
    assert e25["mode"] == "report" and len(e25["variants"]) == 18
    grid = {(v["config_overrides"]["oviposition.perception_radius_m"],
             v["config_overrides"]["oviposition.none_weight"],
             v["config_overrides"]["species.coluzzii.exploration_range_m"])
            for v in e25["variants"]}
    assert grid == {(rp, w0, r) for rp in (30.0, 70.0) for w0 in (0.1, 0.3, 1.0)
                    for r in (50.0, 100.0, 200.0)}
    assert all(e["kind"] == "report_only" for e in e25["expectations"])   # no threshold

    e26 = h.load_spec("E26")
    assert {v["label"] for v in e26["variants"]} == {
        "salinity_above", "salinity_below", "larvae_fresh", "larvae_below_cap",
        "dry_late_larvae"}


def test_e22_generated_pools_are_deterministic_and_fill_to_z():
    gen = h.load_spec("E22")["pools_generate"]
    pools = h.generate_pools(gen, 20262022)
    assert pools == h.generate_pools(gen, 20262022)
    _validate_pools(pools)
    for z in (0.2, 0.5, 0.8):
        wet = sum(1 for p in pools if p["xi"] < z) / len(pools)
        assert abs(wet - z) <= 0.02


# --- the master seed is the only seed: no generator declares its own ----------------------

def test_no_generator_of_a_scenario_declares_a_seed():
    """Every random draw of a run derives from the master seed the user sets; a ``seed`` inside
    ``pools_generate`` or ``humans_generate`` would be a hidden fixed seed (every replica the same layout)."""
    for path in sorted(h.SCENARIOS_DIR.glob("*.json")):
        sid = path.stem
        spec = json.loads(path.read_text())
        for key in ("pools_generate", "humans_generate"):
            assert "seed" not in spec.get(key, {}), f"{sid}.{key} declares a seed"


def test_a_declared_generator_seed_is_rejected_with_a_message():
    gen = {**h.load_spec("E24")["pools_generate"], "seed": 5}
    with pytest.raises(ValueError, match=r"pools_generate\.seed: removed key"):
        h.generate_pools(gen, 1)


def test_the_python_substream_derivation_is_the_engines():
    from mal_core.abm.state_module import import_state_module

    if not h.engine_available():
        pytest.skip("the engine module is not built")
    eng = import_state_module()
    for master, label in [(20262024, "pools_generate"), (7, "humans_generate"), (0, "swarm_sites"),
                          (2**63 + 5, "pool_bank")]:
        assert h.derive_substream_seed(master, label) == eng.derive_substream_seed(master, label)


def test_same_master_seed_same_pool_layout_and_two_masters_two_layouts():
    gen = h.load_spec("E24")["pools_generate"]
    a = h.generate_pools(gen, 20262024)
    assert a == h.generate_pools(gen, 20262024)               # byte-identical
    b = h.generate_pools(gen, 20262025)
    assert a != b
    assert [(p["x"], p["y"]) for p in a] != [(p["x"], p["y"]) for p in b]
    assert [p["area_m2"] for p in a] != [p["area_m2"] for p in b]


def test_prepare_pool_spec_draws_the_layout_from_the_given_master_seed():
    spec = h.load_spec("E24")
    (_, v), = [(l, x) for l, x in h.expand_variants(spec)][:1]
    p1, p1b = h.prepare_pool_spec(v, seed=11), h.prepare_pool_spec(v, seed=11)
    p2 = h.prepare_pool_spec(v, seed=12)
    assert p1["pools"] == p1b["pools"] and p1["pools"] != p2["pools"]
    assert h.prepare_pool_spec(v)["pools"] == h.prepare_pool_spec(v, seed=int(v["seed"]))["pools"]


def test_generated_areas_are_truncated_and_correlated_with_xi():
    from mal_core.habitat.config import CONFIG
    from scipy.stats import spearmanr

    gen = h.load_spec("E25")["pools_generate"]
    pools = h.generate_pools(gen, 20262025)
    areas = [p["area_m2"] for p in pools]
    assert min(areas) >= CONFIG["pools"]["area_min_m2"] - 1e-6
    assert max(areas) <= CONFIG["pools"]["area_max_m2"] + 1e-6
    assert spearmanr(areas, [p["xi"] for p in pools]).statistic < -0.8   # more area, lower xi


# --- E07: default route (pools on): the pool is within reach of the one gravid female ----
# (the legacy route is gone: the harness raises for legacy=True, so no file is kept for it)

def test_e07_pool_route_puts_the_pool_within_reach_of_the_female():
    spec = h.load_spec("E07")
    eng = h._engine_spec(spec, legacy=False)
    (pool,) = eng["pools"]
    (female,) = eng["agents"]
    assert (female["state"], female["inseminated"]) == ("GRAVID", True)
    assert "humans" not in eng and eng["aquatic"] == []
    dist = ((pool["x"] - female["x"]) ** 2 + (pool["y"] - female["y"]) ** 2) ** 0.5
    assert 0.0 < dist <= 70.0
    (exp,) = spec["expectations"]
    assert exp["kind"] == "emergence_at_pool" and exp["applies_when"] == "pools_enabled"


def test_constants_copy_sets_the_pools_flag_and_overrides(tmp_path):
    from mal_core.config_validation import validate_model_config

    ov = h.load_spec("E25")["variants"][0]["config_overrides"]
    path = h.write_pool_constants(tmp_path / "mc.yaml", ov)
    cfg = yaml.safe_load(path.read_text())
    assert "enabled" not in cfg["pools"]                         # the switch is gone: the pool route is the only route
    assert cfg["oviposition"]["perception_radius_m"] == ov["oviposition.perception_radius_m"]
    base = yaml.safe_load(h.CONSTANTS_YAML.read_text())
    assert "enabled" not in base["pools"]                        # no switch in the canonical constants either
    for dotted, value in ov.items():
        *parents, leaf = dotted.split(".")
        node = base
        for p in parents:
            node = node[p]
        node[leaf] = value
    assert cfg == base                                           # only those keys changed
    validate_model_config(path)


@pytest.mark.parametrize("scenario_id", ["E24", "E25"])
def test_every_config_override_is_a_valid_configuration(tmp_path, scenario_id):
    from mal_core.config_validation import validate_model_config

    for _, v in h.expand_variants(h.load_spec(scenario_id)):
        path = h.write_pool_constants(tmp_path / "mc.yaml", v["config_overrides"])
        validate_model_config(path)


def test_unknown_constants_key_is_an_error():
    with pytest.raises(KeyError):
        h.set_constants_keys("a:\n  b: 1\n", {"a.c": 2})
    assert h.set_constants_keys("a:\n  b: 1   # note\n", {"a.b": 2.5}) == "a:\n  b: 2.5   # note\n"


def test_rain_series_source_prepends_the_warmup(tmp_path):
    (tmp_path / "w.csv").write_text("# warmup\ndoy,rain_mm\n1,1.0\n2,2.0\n3,3.0\n")
    (tmp_path / "y.csv").write_text("doy,rain_mm\n1,0.5\n2,0.0\n")
    src = {"file": "y.csv", "warmup_file": "w.csv", "warmup_days": 2, "column": "rain_mm"}
    assert h.resolve_rain_series(src, tmp_path) == [2.0, 3.0, 0.5, 0.0]
    with pytest.raises(FileNotFoundError):
        h.resolve_rain_series({"file": "missing.csv"}, tmp_path)


def test_salinity_twin_matches_the_engine_formula():
    row = {"salinity_hi_tol_ppt": 30.0, "salinity_opt_ppt": 0.0, "salinity_slope": 0.08}
    assert h.salinity_suitability(35.0, row) == 0.0
    assert h.salinity_suitability(0.0, row) == 1.0
    assert h.salinity_suitability(5.0, row) == pytest.approx((1 - 5 / 30) * 2.718281828 ** -0.4, rel=1e-6)


# --- the expectation checks --------------------------------------------------

def _agg(**by_variant):
    return {v: {m: {"mean": x, "se": 0.0, "n": 200, "values": [x]} for m, x in ms.items()}
            for v, ms in by_variant.items()}


def _report(scenario_id, aggregates, variant):
    spec = h.prepare_pool_spec(h.load_spec(scenario_id)) | {"id": scenario_id}
    return h.evaluate(spec, {}, variant=variant, pools_enabled=True, aggregates=aggregates)


def test_e20_target_and_deviation_checks():
    ok = _report("E20", _agg(n32={"survival_to_pupa": 0.44}), "n32")
    assert ok["passed"] and ok["expectations"][0]["status"] == "pass"
    off = _report("E20", _agg(n32={"survival_to_pupa": 0.47}), "n32")      # |0.47-0.44| > 0.02
    assert not off["passed"]
    deviates = _report("E20", _agg(n512={"survival_to_pupa": 0.13}), "n512")  # 0.13 vs 0.09 > 0.035
    assert not deviates["passed"]
    missing = _report("E20", {}, "n32")
    assert missing["passed"] and missing["expectations"][0]["status"] == "pending"
    unlisted = _report("E20", _agg(n64={"survival_to_pupa": 0.1}), "n64")
    assert unlisted["passed"] and unlisted["expectations"][0]["status"] == "reported"


def test_e21_excess_is_taken_against_the_dry_control():
    good = _report("E21", _agg(l1={"rain_loss_fraction": 0.23}, l1_dry={"rain_loss_fraction": 0.055}), "l1")
    assert good["expectations"][0]["status"] == "pass"            # excess 0.175
    bad = _report("E21", _agg(l1={"rain_loss_fraction": 0.30}, l1_dry={"rain_loss_fraction": 0.055}), "l1")
    assert bad["expectations"][0]["status"] == "fail"
    rho = {"l1": {"rain_mm": {"mean": 5.0, "se": 0.0, "n": 4, "values": [1.0, 2.0, 3.0, 4.0]},
                  "rain_loss_fraction": {"mean": 0.2, "se": 0.0, "n": 4, "values": [0.1, 0.2, 0.3, 0.4]}}}
    sp = _report("E21", rho, "l1")
    assert [r["status"] for r in sp["expectations"]][-1] == "pass"


def test_e26_checks():
    zero = _report("E26", _agg(salinity_above={"oviposited_fraction_7d": 0.0}), "salinity_above")
    assert zero["passed"]
    leaks = _report("E26", _agg(salinity_above={"oviposited_fraction_7d": 0.01}), "salinity_above")
    assert not leaks["passed"]
    factor = h.salinity_suitability(5.0, {"salinity_hi_tol_ppt": 30.0, "salinity_opt_ppt": 0.0,
                                          "salinity_slope": 0.08})
    ratio = _report("E26", _agg(larvae_below_cap={"survival_to_pupa": 0.4 * factor},
                                larvae_fresh={"survival_to_pupa": 0.4}), "larvae_below_cap")
    assert ratio["expectations"][0]["status"] == "pass"
    dry = _report("E26", _agg(dry_late_larvae={"larvae_alive_fraction": 0.125}), "dry_late_larvae")
    assert dry["passed"] and dry["expectations"][0]["status"] == "pass"


def test_aggregate_replicas_mean_and_standard_error():
    agg = h.aggregate_replicas([{"m": 1.0, "k": "x"}, {"m": 3.0, "k": "y"}])
    assert agg["m"]["mean"] == 2.0 and agg["m"]["n"] == 2
    assert agg["m"]["se"] == pytest.approx(1.0)
    assert "k" not in agg and h.aggregate_replicas([]) == {}


needs_binary = pytest.mark.skipif(
    not h.engine_available(), reason="the engine module mal_abm_state is not available")


@pytest.fixture(scope="module")
def synthetic_aoi():
    import os
    import subprocess
    import sys

    script = h.REPO_ROOT / "mal-execution" / "scripts" / "make_synthetic_aoi.py"
    cmd = [sys.executable, str(script), "--out", str(h.DATA_ROOT / h.AOI_SLUG), "--scenario", "E00"]
    if os.environ.get("MAL_SYNTHETIC_SRC"):
        cmd += ["--src", os.environ["MAL_SYNTHETIC_SRC"]]
    subprocess.run(cmd, check=True, cwd=h.REPO_ROOT, capture_output=True)


@needs_binary
def test_e24_reports_the_mismatch_with_minakawa_2005(synthetic_aoi, tmp_path):
    """REPORT (E24). Over the ten declared seeds, the days with water per formed pool and the occasions of six
    wet days in a row are reported against Minakawa et al. 2005 (Table 1: 61.8 days, standard error 10.5;
    8.0 occasions, standard error 1.7) in ``E24.mismatch.json``. Nothing is compared with a band."""
    pvs, entries = h.run_targets("E24", out_root=tmp_path, report_root=tmp_path)
    assert [e["target"] for e in entries] == ["E24.days_with_water", "E24.six_day_occasions"]
    days = entries[0]
    assert days["simulated"]["n"] == 10 and days["mismatch"]["z"] is not None
    assert 0.0 < days["simulated"]["mean"] <= 366
    # the pool layout is drawn from each seed's own master seed: the ten seeds no longer share one water history
    per_seed = days["simulated"]["values"]
    assert len(set(per_seed)) > 1 and statistics.pvariance(per_seed) > 0.0
    assert (tmp_path / "E24.mismatch.json").exists()
    h.write_mismatch("E24", entries)
