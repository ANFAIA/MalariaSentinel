"""Tests of tools/calibrate_competition.py (plan charcas-individuales, DIP section 4 package A)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
CALIB = ROOT / "mal-core" / "config" / "calibration"


def _load():
    spec = importlib.util.spec_from_file_location("calibrate_competition", ROOT / "tools" / "calibrate_competition.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_fit_meets_plan_criterion():
    mod = _load()
    res = mod.fit(pd.read_csv(mod.INPUT))
    assert abs(res["s0"] - 0.532) <= 0.005
    assert abs(res["kappa_per_m2"] - 1605.0) <= 20.0
    assert res["sse"] <= 0.003
    fitted = [round(v, 2) for v in res["fitted"]]
    assert fitted == [0.44, 0.29, 0.12]
    resid = [round(v, 2) for v in res["residual_fitted_minus_observed"]]
    assert resid == [0.01, -0.03, 0.03]


def test_saved_output_reproduced_to_4_decimals():
    mod = _load()
    res = mod.fit(pd.read_csv(mod.INPUT))
    saved = json.loads((CALIB / "competition_fit.json").read_text())
    for key in ("s0", "K_per_pot", "kappa_per_m2", "sse"):
        assert round(res[key], 4) == round(saved[key], 4)
    assert [round(v, 4) for v in res["fitted"]] == [round(v, 4) for v in saved["fitted"]]
    assert mod.criterion_met(res)
