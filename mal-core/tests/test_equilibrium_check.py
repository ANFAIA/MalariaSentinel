"""Tests of tools/equilibrium_check.py (W0b): reproduces mal-core/config/calibration/equilibrium_table.csv."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
CALIB = ROOT / "mal-core" / "config" / "calibration"


def _load():
    spec = importlib.util.spec_from_file_location("equilibrium_check", ROOT / "tools" / "equilibrium_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _saved() -> dict[str, float]:
    rows = (CALIB / "equilibrium_table.csv").read_text().strip().splitlines()[1:]
    return {r.split(",")[0]: float(r.split(",")[1]) for r in rows}


def test_reproduces_saved_table():
    mod = _load()
    cfg = yaml.safe_load(mod.CONSTANTS.read_text())
    res = mod.compute(cfg, 0.17)
    saved = _saved()
    assert set(res) == set(saved)
    for key, value in saved.items():
        assert float(f"{res[key]:.6g}") == value, key


def test_truncated_lognormal_mean_and_regime():
    mod = _load()
    assert abs(mod.truncated_lognormal_mean(1.34, 1.5, 0.02, 100.0) - 8.96547) < 1e-4   # mean area in the plan: 8.9 m2
    res = mod.compute(yaml.safe_load(mod.CONSTANTS.read_text()), 0.17)
    assert res["R0_low_density"] > 1.0
    assert res["adults_equilibrium_per_km2"] > mod.COSTANTINI_MAX_PER_KM2      # adult side regulates (W0b result)
