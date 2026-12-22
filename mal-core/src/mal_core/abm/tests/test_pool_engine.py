"""End-to-end runs of the engine (the Handle, in this process) on the pool route,
plan charcas-individuales, wave W2: the production route reads the 100 m
class-count artefact (``--lc-class-fractions``), writes the additive outputs and
is byte-identical for the same seed.

Uses the tiny fixtures of the engine golden and the ``mal_abm_state`` module.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from types import SimpleNamespace
from pathlib import Path

import numpy as np
from scenarios import harness as h

TESTS = Path(__file__).resolve().parent
FIXTURES = TESTS / "fixtures"
BBOX = "0.0,5.7,0.07223082372340844,5.771873683468865"
BBOX_LIST = [float(v) for v in BBOX.split(",")]

def _artifact(tmp_path: Path) -> Path:
    from mal_core.habitat.config import CONFIG
    from mal_core.ingest.daily_nc import write_lc_class_fractions_100m

    b = float(CONFIG["pools"]["block_degrees"])
    w, s, e, n = (float(v) for v in BBOX.split(","))
    ix0, iy0 = math.ceil(w / b), math.ceil(s / b)
    nx, ny = math.floor(e / b) - ix0, math.floor(n / b) - iy0
    counts = np.zeros((ny, nx, 9), dtype=np.int64)
    counts[..., 1] = 90
    counts[..., 7] = 9           # bare soil: random pools
    counts[..., 0] = 1           # water: one permanent pool per block
    return write_lc_class_fractions_100m(
        counts, aoi="tiny", ix0=ix0, iy0=iy0, year=2024, output_dir=tmp_path)


def _handle_run(config: dict, constants: Path) -> SimpleNamespace:
    """One rollout through the Handle (`wrapper.run_rollout`) with these constants: returncode, stderr."""
    from mal_core.abm.wrapper import run_rollout

    old = os.environ.get("MAL_MODEL_CONSTANTS")
    os.environ["MAL_MODEL_CONSTANTS"] = str(constants)
    try:
        res = run_rollout(config)
    finally:
        if old is None:
            os.environ.pop("MAL_MODEL_CONSTANTS", None)
        else:
            os.environ["MAL_MODEL_CONSTANTS"] = old
    return SimpleNamespace(returncode=res["returncode"], stderr=res["stderr"], stdout=res["stdout"])


def _run(out_dir: Path, constants: Path, artifact: Path | None, seed: int = 42):
    out_dir.mkdir(parents=True, exist_ok=True)
    config = {
        "bbox": BBOX_LIST, "crs": "EPSG:4326", "resolution_m": 1000,
        "year": 2024, "month": 1, "seed": seed, "days": 30,
        "n_adults_per_detection": 300, "n_larvae_per_detection": 600,
        "env": str(FIXTURES / "tiny_env.nc"),
        "emit_cohort_log": str(out_dir / "cohort.json"),
        "debug": True, "heuristic_mode": "oracle",    # no trained q for these fixtures (stage C2)
        "output": str(out_dir / "state.tif"),
    }
    if artifact is not None:        # no artifact at all: the engine must refuse
        config["lc_class_fractions"] = str(artifact)
    return _handle_run(config, constants)


def _digests(out_dir: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(out_dir.iterdir()) if p.suffix in (".tif", ".json", ".parquet")}


def test_artifact_route_is_deterministic_and_writes_the_additive_outputs(tmp_path):
    from mal_core.abm.clean_parquet import read_parquet_clean_frame

    art = _artifact(tmp_path)
    constants = h.write_pool_constants(tmp_path / "mc.yaml")
    for name in ("a", "b"):
        res = _run(tmp_path / name, constants, art)
        assert res.returncode == 0, res.stderr[-1500:]
    assert _digests(tmp_path / "a") == _digests(tmp_path / "b")

    out = tmp_path / "a"
    metrics = json.loads((out / "state_pool_metrics.json").read_text())
    assert 0.0 < metrics["wet_fraction"] <= 1.0
    assert metrics["n_formed_pools"] > 0
    aquatic = json.loads((out / "state_aquatic.json").read_text())
    assert aquatic["top_pools"] and set(aquatic["top_pools"][0]) == {"pool_id", "count"}
    agents = read_parquet_clean_frame(out / "state_agents.parquet")   # Parquet is read in a clean process
    assert "pool_id" in agents.columns
    assert agents["pool_id"].max() >= 0                              # some pool events
    cohort = json.loads((out / "cohort.json").read_text())["daily"]
    assert sum(d["n_emerged"] for d in cohort) > 0
    assert max(d["n_eggs"] + d["n_larvae"] for d in cohort) > 0

    other = _run(tmp_path / "c", constants, art, seed=43)
    assert other.returncode == 0
    assert _digests(tmp_path / "c") != _digests(tmp_path / "a")


def test_pool_route_without_artifact_fails_with_a_clear_message(tmp_path):
    constants = h.write_pool_constants(tmp_path / "mc.yaml")
    res = _run(tmp_path / "x", constants, None)
    assert res.returncode != 0
    assert "pool" in res.stderr.lower()


def test_scenario_route_with_explicit_pools_is_deterministic(tmp_path):
    spec = {
        "id": "det", "mode": "report", "seed": 7, "days": 12, "agents": [],
        "pools": [{"id": 0, "x": 540.0, "y": 500.0, "area_m2": 3.8, "xi": 0.0, "type": "Open"},
                  {"id": 1, "x": 480.0, "y": 520.0, "area_m2": 1.0, "xi": 0.4, "type": "Crop"}],
        "rain_sample": {"source": "paaijmans_nights", "n": 26}, "salinity_psu": 0.0,
        "females": [{"x": 500.0, "y": 500.0, "state": "gravid"}] * 20,
        "aquatic": [{"pool_id": 0, "stage": "larva", "instar": 1, "count": 50},
                    {"pool_id": 1, "stage": "pupa", "instar": 0, "count": 30, "development": 0.5}],
    }
    scenario = tmp_path / "det.json"
    scenario.write_text(json.dumps(spec))
    constants = h.write_pool_constants(tmp_path / "mc.yaml")
    for name in ("a", "b"):
        out = tmp_path / name
        out.mkdir()
        res = _handle_run({
            "bbox": BBOX_LIST, "year": 2024, "month": 1, "seed": 7, "days": 12, "scenario": str(scenario),
            "env": str(FIXTURES / "tiny_env.nc"),
            "lc_class_fractions": str(FIXTURES / "tiny_lc_class_fractions_100m.nc"),
            "debug": True, "heuristic_mode": "oracle",        # no trained q for these fixtures (stage C2)
            "output": str(out / "state.tif")}, constants)
        assert res.returncode == 0, res.stderr[-1500:]
    assert _digests(tmp_path / "a") == _digests(tmp_path / "b")
    metrics = json.loads((tmp_path / "a" / "state_pool_metrics.json").read_text())
    assert metrics["oviposited_fraction_7d"] > 0.0


def test_engine_applies_each_cascade_override_of_the_scenario_file(tmp_path, capfd):
    """Interface test (the override plumbing that the retired scenario E10 checked). Every cascade
    override in a scenario file is applied by the engine before the run: the engine reports each one
    with its value, and a run that sets two of them reports both and completes."""
    spec = {
        "id": "overrides", "mode": "report", "seed": 20261117, "days": 3,
        "agents": [{"x": 5200, "y": 5200, "sex": "FEMALE", "state": "HOST_SEEKING", "age_days": 0}],
        "aquatic": [],
        "humans": [{"x": 5350, "y": 5200, "state": "SUSCEPTIBLE", "timer": 0}],
        "overrides": {"co2_activation_radius_m": 200, "olfactory_radius_m": 10},
        "expectations": [],
    }
    scenario = tmp_path / "overrides.json"
    scenario.write_text(json.dumps(spec))
    constants = h.write_pool_constants(tmp_path / "mc.yaml")
    out = tmp_path / "out"
    out.mkdir()
    res = _handle_run({
        "bbox": BBOX_LIST, "year": 2024, "month": 1, "seed": 20261117, "days": 3, "scenario": str(scenario),
        "env": str(FIXTURES / "tiny_env.nc"),
        "lc_class_fractions": str(FIXTURES / "tiny_lc_class_fractions_100m.nc"),
        "debug": True, "heuristic_mode": "oracle",        # no trained q for these fixtures (stage C2)
        "output": str(out / "state.tif")}, constants)
    assert res.returncode == 0, res.stderr[-1500:]
    captured = capfd.readouterr()
    text = captured.out + captured.err + (res.stdout or "")
    assert "override co2_activation_radius_m = 200" in text
    assert "override olfactory_radius_m = 10" in text
