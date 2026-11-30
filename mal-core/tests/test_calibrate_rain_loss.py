"""Tests of tools/calibrate_rain_loss.py (plan charcas-individuales, DIP section 4 package A)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
CALIB = ROOT / "mal-core" / "config" / "calibration"


def _load():
    spec = importlib.util.spec_from_file_location("calibrate_rain_loss", ROOT / "tools" / "calibrate_rain_loss.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_digitised_nights_range_and_count():
    rain = _load().load_nights()
    assert rain.size == 26
    # paper: 0.2 to 39.8 mm per night; digitisation error about 0.08 mm
    assert abs(rain.min() - 0.2) <= 0.05
    assert abs(rain.max() - 39.8) <= 0.1


def test_reproduces_saved_region():
    mod = _load()
    rain = mod.load_nights()
    res = mod.summarise(mod.simulate(rain, mod.N_SIM, mod.SEED), rain, mod.SEED)
    saved = json.loads((CALIB / "rain_loss_region.json").read_text())
    assert res["n_accepted"] == saved["n_accepted"]
    for key in ("l_max", "q_ref_mm", "distance"):
        assert round(res["best_fit"][key], 4) == round(saved["best_fit"][key], 4)
    for a, b in zip(res["sweep_pairs"], saved["sweep_pairs"]):
        assert round(a["l_max"], 4) == round(b["l_max"], 4)
        assert round(a["q_ref_mm"], 4) == round(b["q_ref_mm"], 4)


def test_region_properties():
    saved = json.loads((CALIB / "rain_loss_region.json").read_text())
    assert saved["n_sim"] == 200_000 and saved["n_nights"] == 26
    assert len(saved["sweep_pairs"]) == 5
    best = saved["best_fit"]
    assert abs(best["mean_excess_L1"] - 0.175) <= 0.012
    assert abs(best["mean_excess_L4"] - 0.048) <= 0.005
    assert best["spearman_L1"] > 0 and best["spearman_L4"] > 0
    ls = [p["l_max"] for p in saved["sweep_pairs"]]
    assert ls == sorted(ls)


def test_excess_curve_matches_targets_for_sweep_pairs():
    rain = _load().load_nights()
    saved = json.loads((CALIB / "rain_loss_region.json").read_text())
    for p in saved["sweep_pairs"]:
        mean_l = np.mean(p["l_max"] * (1.0 - np.exp(-rain / p["q_ref_mm"])))
        assert abs(mean_l - 0.175) <= 0.02          # expected excess (noise-free) near the target
        assert abs(0.27 * mean_l - 0.048) <= 0.012
