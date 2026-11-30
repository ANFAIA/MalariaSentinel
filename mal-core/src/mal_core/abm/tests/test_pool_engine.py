"""End-to-end runs of the binary on the pool route (``pools.enabled = true``),
plan charcas-individuales, wave W2: the production route reads the 100 m
class-count artefact (``--lc-class-fractions``), writes the additive outputs and
is byte-identical for the same seed.

Uses the tiny fixtures of the engine golden; skipped when the binary is not
built under ``abm/build``.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
from pathlib import Path

import numpy as np
import pytest

from scenarios import harness as h

TESTS = Path(__file__).resolve().parent
BINARY = TESTS.parent / "build" / "src" / "mal_abm_fast"
FIXTURES = TESTS / "fixtures"
BBOX = "0.0,5.7,0.07223082372340844,5.771873683468865"

pytestmark = pytest.mark.skipif(not BINARY.exists(), reason="the ABM binary is not built")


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


def _run(out_dir: Path, constants: Path, artifact: Path | None, seed: int = 42):
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BINARY), "run", "--bbox", BBOX, "--crs", "EPSG:4326", "--resolution-m", "1000",
        "--year", "2024", "--month", "1", "--seed", str(seed), "--days", "30",
        "--n-adults-per-detection", "300", "--n-larvae-per-detection", "600",
        "--env", str(FIXTURES / "tiny_env.nc"),
        "--habitat", str(FIXTURES / "tiny_habitat.gpkg"),
        "--emit-cohort-log", str(out_dir / "cohort.json"),
        "--debug",
        "--output", str(out_dir / "state.tif"),
    ]
    if artifact is not None:
        cmd += ["--lc-class-fractions", str(artifact)]
    env = {**os.environ, "MAL_MODEL_CONSTANTS": str(constants)}
    return subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)


def _digests(out_dir: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(out_dir.iterdir()) if p.suffix in (".tif", ".json", ".parquet")}


def test_artifact_route_is_deterministic_and_writes_the_additive_outputs(tmp_path):
    import pyarrow.parquet as pq

    art = _artifact(tmp_path)
    constants = h.write_pool_constants(tmp_path / "mc.yaml")
    for name in ("a", "b"):
        res = _run(tmp_path / name, constants, art)
        assert res.returncode == 0, res.stderr[-1500:]
    assert "individual breeding pools on" in res.stdout
    assert _digests(tmp_path / "a") == _digests(tmp_path / "b")

    out = tmp_path / "a"
    metrics = json.loads((out / "state_pool_metrics.json").read_text())
    assert 0.0 < metrics["wet_fraction"] <= 1.0
    assert metrics["n_formed_pools"] > 0
    aquatic = json.loads((out / "state_aquatic.json").read_text())
    assert aquatic["top_pools"] and set(aquatic["top_pools"][0]) == {"pool_id", "count"}
    agents = pq.read_table(out / "state_agents.parquet")
    assert "pool_id" in agents.column_names
    assert max(agents.column("pool_id").to_pylist()) >= 0          # some pool events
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
    assert "--lc-class-fractions" in res.stderr


def test_patch_route_ignores_the_artifact_option_and_writes_no_pool_output(tmp_path):
    # LEGACY route, pinned by a constants copy with pools.enabled = false
    # (the default is now true); removed with the legacy code.
    legacy = h.write_legacy_constants(tmp_path / "legacy.yaml")
    res = _run(tmp_path / "p", legacy, _artifact(tmp_path))
    assert res.returncode == 0, res.stderr[-1500:]
    assert not (tmp_path / "p" / "state_pool_metrics.json").exists()
    assert "top_pools" not in (tmp_path / "p" / "state_aquatic.json").read_text()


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
        res = subprocess.run(
            [str(BINARY), "run", "--bbox", BBOX, "--year", "2024", "--month", "1",
             "--seed", "7", "--days", "12", "--scenario", str(scenario),
             "--env", str(FIXTURES / "tiny_env.nc"),
             "--habitat", str(FIXTURES / "tiny_habitat.gpkg"),
             "--debug", "--output", str(out / "state.tif")],
            capture_output=True, text=True, check=False,
            env={**os.environ, "MAL_MODEL_CONSTANTS": str(constants)})
        assert res.returncode == 0, res.stderr[-1500:]
    assert _digests(tmp_path / "a") == _digests(tmp_path / "b")
    metrics = json.loads((tmp_path / "a" / "state_pool_metrics.json").read_text())
    assert metrics["oviposited_fraction_7d"] > 0.0
