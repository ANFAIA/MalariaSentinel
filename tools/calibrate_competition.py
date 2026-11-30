"""Fit the whole-phase Beverton-Holt of the larval competition to Muriu et al. (2013).

Model (TP section 5): survival to pupa of a batch is ``p = s0 * K / (K + N)`` with
``N`` the number of larvae in the pool and ``K = kappa * A``. Muriu 2013
(Experiment 2) seeded clay pots of 0.096 m2 with 32, 128 and 512 first-instar
larvae and measured survival to pupa 0.43 / 0.32 / 0.09. Two parameters, three
points: no degree of freedom is left to validate.

Input:  mal-core/config/calibration/muriu2013_density_survival.csv
Output: printed table and ``competition_fit.json`` (same directory).

Usage::

    uv run --project mal-core python tools/calibrate_competition.py [--out PATH]

Exit status is non-zero if the plan criterion fails (s0 = 0.532 +- 0.005,
kappa = 1605 +- 20 larvae/m2, SSE <= 0.003).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import least_squares

ROOT = Path(__file__).resolve().parents[1]
CALIB = ROOT / "mal-core" / "config" / "calibration"
INPUT = CALIB / "muriu2013_density_survival.csv"
OUTPUT = CALIB / "competition_fit.json"

START = (0.5, 100.0)        # fixed starting point (s0, K per pot)
TARGET_S0, TOL_S0 = 0.532, 0.005
TARGET_KAPPA, TOL_KAPPA = 1605.0, 20.0
MAX_SSE = 0.003


def bh_survival(n: np.ndarray, s0: float, k: float) -> np.ndarray:
    return s0 * k / (k + n)


def fit(df: pd.DataFrame) -> dict:
    n = df["density_per_pot"].to_numpy(float)
    obs = df["survival"].to_numpy(float)
    area = float(df["pot_area_m2"].iloc[0])

    def resid(theta: np.ndarray) -> np.ndarray:
        return bh_survival(n, theta[0], theta[1]) - obs

    sol = least_squares(resid, START, bounds=([0.0, 1e-6], [1.0, 1e6]),
                        xtol=1e-14, ftol=1e-14, gtol=1e-14)
    s0, k_pot = (float(v) for v in sol.x)
    fitted = bh_survival(n, s0, k_pot)
    return {
        "start": list(START),
        "pot_area_m2": area,
        "s0": s0,
        "K_per_pot": k_pot,
        "kappa_per_m2": k_pot / area,
        "sse": float(np.sum((fitted - obs) ** 2)),
        "density_per_pot": n.tolist(),
        "observed": obs.tolist(),
        "fitted": fitted.tolist(),
        "residual_fitted_minus_observed": (fitted - obs).tolist(),
    }


def criterion_met(res: dict) -> bool:
    return (abs(res["s0"] - TARGET_S0) <= TOL_S0
            and abs(res["kappa_per_m2"] - TARGET_KAPPA) <= TOL_KAPPA
            and res["sse"] <= MAX_SSE)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=Path, default=INPUT)
    ap.add_argument("--out", type=Path, default=OUTPUT)
    args = ap.parse_args()
    res = fit(pd.read_csv(args.input))
    print(f"s0 = {res['s0']:.4f}   K = {res['K_per_pot']:.2f} larvae/pot = "
          f"{res['kappa_per_m2']:.1f} larvae/m2   SSE = {res['sse']:.5f}")
    print("density  observed  fitted  residual(fitted-observed)")
    for d, o, f, r in zip(res["density_per_pot"], res["observed"], res["fitted"],
                          res["residual_fitted_minus_observed"]):
        print(f"{d:7.0f}  {o:8.3f}  {f:6.3f}  {r:+.3f}")
    ok = criterion_met(res)
    res["criterion_met"] = ok
    args.out.write_text(json.dumps(res, indent=2) + "\n")
    print("criterion (s0 0.532+-0.005, kappa 1605+-20, SSE<=0.003):", "met" if ok else "NOT MET")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
