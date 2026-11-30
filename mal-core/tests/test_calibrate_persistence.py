"""Tests of tools/calibrate_persistence.py (plan charcas-individuales, DIP section 4 package A)."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
CALIB = ROOT / "mal-core" / "config" / "calibration"


def _load():
    spec = importlib.util.spec_from_file_location("calibrate_persistence", ROOT / "tools" / "calibrate_persistence.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_rain_series_files():
    mod = _load()
    rain, warm, source = mod.load_rain()
    assert source in ("chirps_v2", "chirps_v3_rnl")     # v2.0 until CHC v3.0 can be read again
    assert warm.sum() == 60 and (~warm).sum() == 366
    assert np.isfinite(rain).all() and (rain >= 0).all()
    assert mod.RAIN_CSV.read_text().split("date,rain_mm\n")[1].startswith("1999-03-01,")
    assert mod.WARMUP_CSV.read_text().rstrip().splitlines()[-1].startswith("1999-02-28,")


def test_minakawa_table_values():
    table = yaml.safe_load((CALIB / "minakawa2005_table1.yaml").read_text())["table1"]
    assert table["days_water_present"] == {"mean": 61.8, "se": 10.5, "range": [1, 258], "n": 32}
    assert table["occurrences_water_6d"]["mean"] == 8.0
    assert abs(table["days_water_present"]["mean"] / 365 - _load().TARGET_FRACTION) < 5e-4


@pytest.fixture(scope="module")
def result():
    return _load().run()


@pytest.fixture(scope="module")
def saved():
    return json.loads((CALIB / "persistence_region.json").read_text())


def test_reproduces_saved_output(result, saved):
    assert result["status"] == saved["status"]
    for key in ("fraction_at_rho_min", "fraction_at_rho_max", "residual"):
        assert round(result["step1"][key], 4) == round(saved["step1"][key], 4)
    for a, b in zip(result["tau_profile"], saved["tau_profile"]):
        assert a["tau_days"] == b["tau_days"] and a["reached"] == b["reached"]
        if a["reached"]:
            assert round(a["rho_mm"], 4) == round(b["rho_mm"], 4)
    for name in ("provisional_yaml", "at_rho_max_tau_fixed"):
        for key, value in saved["diagnostics"][name].items():
            assert round(result["diagnostics"][name][key], 4) == round(value, 4), (name, key)


def test_step1_outcome_with_the_current_series(saved):
    """With CHIRPS v2.0 the target is NOT reachable at tau = 5 d: the script fails and says so.

    If a new series (CHIRPS v3.0) makes it reachable, the saved output changes and this test
    must be rewritten to assert the fitted rho (0.169 inside 0.11-0.22).
    """
    s = saved["step1"]
    assert saved["status"] == "failed" and not s["reached"] and s["rho_mm"] is None
    assert s["fraction_at_rho_max"] > 0.22                  # still above the interval at rho = 200 mm
    assert s["residual"] == pytest.approx(s["fraction_at_rho_max"] - 0.169)
    limit = saved["diagnostics"]["large_rho_limit_fraction"]["tau_5"]
    assert 0.22 < limit < s["fraction_at_rho_max"]          # no rho can reach the interval
    assert saved["step2"]["run"] is False


def test_fraction_matches_closed_form_and_exit_status(tmp_path, monkeypatch):
    mod = _load()
    rain, warm, _ = mod.load_rain()
    monkeypatch.setattr(mod, "N_REPLICATES", 5)
    sim = mod.Persistence(rain, warm, mod.P.PoolParams.from_yaml())
    for rho in (2.5, 50.0):
        assert abs(sim.fraction(rho, 5.0) - sim.fraction_closed_form(rho, 5.0)) < 0.005
    monkeypatch.setattr(sys, "argv", ["calibrate_persistence.py", "--out", str(tmp_path / "o.json")])
    assert mod.main() == 2
