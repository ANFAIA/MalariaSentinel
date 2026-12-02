"""Calibrate the rain scale rho of the cell moisture index to Minakawa et al. (2005) (E24, step 1).

Scenario (DIP section 4, package A): one open-terrain cell at Mbita Point, 1 March 1999 to
29 February 2000, with real CHIRPS rainfall (``mbita_chirps3_1999-03_2000-02.csv``); the 60 days
before March (``mbita_chirps3_warmup_1999-01_1999-02.csv``) are integrated first, from
``cold_start_z``.
Pools come from the Python mirror ``mal_core.habitat.pools`` (the same registry the engine
builds); a pool has water on a day when ``z >= xi``. A pool is *formed* when it has water at
least one day of the window.

Step 1: with ``rho_c = 0.9`` and ``tau = 5 d`` fixed, ``rho`` in [1, 200] mm is fitted by
bisection so that the fraction of the window with water of the formed pools equals 0.169
(= 61.8 d / 365 d, Minakawa Table 1; acceptance interval 0.11-0.22, about +-2 standard
errors of 61.8 +- 10.5 d). The fraction decreases with ``rho``. Reported: the fitted ``rho``,
how many of the ~32 expected pools form, the profile for ``tau`` in {2.5, 5, 10} d (each with
its own ``rho``), and the number of runs of >= 6 consecutive wet days per pool (Minakawa:
8.0 +- 1.7, reported only).

Because ``xi`` is uniform (0, 1) for any ``rho_c``, the fraction does not depend on ``rho_c``:
in expectation it is ``mean(z) / max(z)`` over the window. The Monte Carlo value computed with
the pool registry is checked against this closed form.

Step 2 (fit ``rho_c`` to the rank correlation of size and days with water) is not run:
Minakawa's Table 2 reports partial Mantel correlations of distance matrices between habitat
*volume* (m3) and stability, not a rank correlation of area and days with water, and the
model has no depth, so the numbers are not comparable. The model-implied rank correlation is
reported for information; the ``rho_c`` search task (DIP section 8) applies.

If step 1 cannot reach the interval, the script exits with status 2 and reports the residual.

Usage::

    uv run --project mal-core python tools/calibrate_persistence.py [--out PATH]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from mal_core.habitat import pools as P
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[1]
CALIB = ROOT / "mal-core" / "config" / "calibration"
RAIN_CSV = CALIB / "mbita_chirps3_1999-03_2000-02.csv"
WARMUP_CSV = CALIB / "mbita_chirps3_warmup_1999-01_1999-02.csv"
TABLE_YAML = CALIB / "minakawa2005_table1.yaml"
OUTPUT = CALIB / "persistence_region.json"

LAT, LON = -0.43, 34.21
SEED = 19990301
TARGET_FRACTION = 0.169
INTERVAL = (0.11, 0.22)
RHO_BOUNDS = (1.0, 200.0)
TAU_PROFILE = (2.5, 5.0, 10.0)
TAU_FIXED = 5.0
SITE_AREA_KM2 = 0.04
RUN_DAYS = 6
N_ENSEMBLE_BLOCKS = 70          # 70 x 70 blocks of open terrain: ~4e4 pools for the expectation
N_REPLICATES = 300              # 2 x 2 blocks (0.04 km2) landscapes for the "how many of the 32 form" count
BISECT_ITER = 60


def load_rain(path: Path = RAIN_CSV, warmup_path: Path = WARMUP_CSV) -> tuple[np.ndarray, np.ndarray, str]:
    """Rain series (warm-up days first), warm-up flags and the ``source`` header of the main CSV."""
    source = "unknown"
    with Path(path).open() as fh:
        for line in fh:
            if line.startswith("# source:"):
                source = line.split(":", 1)[1].strip()
    warm_rain = pd.read_csv(warmup_path, comment="#")["rain_mm"].to_numpy(float)
    main_rain = pd.read_csv(path, comment="#")["rain_mm"].to_numpy(float)
    rain = np.concatenate([warm_rain, main_rain])
    warm = np.arange(rain.size) < warm_rain.size
    return rain, warm, source


def open_terrain_blocks(n: int) -> np.ndarray:
    """``n x n`` blocks of pure bare soil (class 7; only the open-type fraction matters)."""
    counts = np.zeros((n, n, 9), dtype=np.int64)
    counts[..., 7] = 100
    return counts


class Persistence:
    """Water state of one pool ensemble under a rain series (all fixed except rho, tau)."""

    def __init__(self, rain: np.ndarray, warm: np.ndarray, params: P.PoolParams):
        self.rain, self.warm, self.params = rain, warm, params
        ix0, iy0 = int(np.floor(LON / params.block_degrees)), int(np.floor(LAT / params.block_degrees))
        self.ensemble = P.generate_pools(open_terrain_blocks(N_ENSEMBLE_BLOCKS), ix0, iy0, seed=SEED, params=params)
        self.replicates = [
            P.generate_pools(open_terrain_blocks(2), ix0, iy0, seed=SEED + 1 + r, params=params)
            for r in range(N_REPLICATES)
        ]

    def z_window(self, rho: float, tau: float) -> np.ndarray:
        z = P.simulate_z(self.rain, self.params, rain_scale_mm=rho, dry_memory_days=tau)
        return z[~self.warm]

    def fraction(self, rho: float, tau: float, xi: np.ndarray | None = None) -> float:
        """Fraction of the window with water of the formed pools (>= 1 wet day)."""
        z = self.z_window(rho, tau)
        xi = self.ensemble.xi if xi is None else xi
        wd = P.wet_days(xi, z)
        formed = wd >= 1
        return float(wd[formed].sum() / (formed.sum() * z.size)) if formed.any() else float("nan")

    def fraction_closed_form(self, rho: float, tau: float) -> float:
        z = self.z_window(rho, tau)
        return float(z.mean() / z.max())

    def fraction_large_rho_limit(self, tau: float) -> float:
        """Limit of the fraction as ``rho`` grows: ``z`` becomes proportional to the exponentially
        weighted antecedent rain ``S_t = S_(t-1) exp(-1/tau) + R_t``, so the fraction tends to
        ``mean(S) / max(S)``, which no ``rho`` can lower."""
        decay = np.exp(-self.params.delta_days / tau)
        s, out = 0.0, np.empty(self.rain.size)
        for t, r in enumerate(self.rain):
            s = s * decay + r
            out[t] = s
        w = out[~self.warm]
        return float(w.mean() / w.max())

    def fit_rho(self, tau: float) -> dict:
        lo, hi = RHO_BOUNDS
        f_lo, f_hi = self.fraction(lo, tau), self.fraction(hi, tau)
        out = {"tau_days": tau, "fraction_at_rho_min": f_lo, "fraction_at_rho_max": f_hi}
        if not (f_hi <= TARGET_FRACTION <= f_lo):
            nearest = f_lo if abs(f_lo - TARGET_FRACTION) < abs(f_hi - TARGET_FRACTION) else f_hi
            out.update(reached=False, residual=float(nearest - TARGET_FRACTION), rho_mm=None)
            return out
        for _ in range(BISECT_ITER):
            mid = 0.5 * (lo + hi)
            if self.fraction(mid, tau) > TARGET_FRACTION:
                lo = mid
            else:
                hi = mid
        rho = 0.5 * (lo + hi)
        frac = self.fraction(rho, tau)
        out.update(reached=True, rho_mm=rho, fraction=frac, residual=frac - TARGET_FRACTION,
                   in_interval=bool(INTERVAL[0] <= frac <= INTERVAL[1]))
        return out

    def interval_rho(self, tau: float) -> tuple[float, float] | None:
        """``rho`` range whose fraction lies in the acceptance interval (bisection on both ends)."""
        ends = []
        for target in (INTERVAL[1], INTERVAL[0]):      # larger fraction -> smaller rho
            lo, hi = RHO_BOUNDS
            if not (self.fraction(hi, tau) <= target <= self.fraction(lo, tau)):
                return None
            for _ in range(BISECT_ITER):
                mid = 0.5 * (lo + hi)
                if self.fraction(mid, tau) > target:
                    lo = mid
                else:
                    hi = mid
            ends.append(0.5 * (lo + hi))
        return ends[0], ends[1]

    def formed_and_runs(self, rho: float, tau: float) -> dict:
        """How many of the ~32 pools form, and the runs of >= 6 wet days per formed pool."""
        z = self.z_window(rho, tau)
        counts, runs, wet_days_all, areas = [], [], [], []
        for tab in self.replicates:
            wet = z[None, :] >= tab.xi[:, None]
            formed = wet.any(axis=1)
            counts.append(int(formed.sum()))
            if formed.any():
                w = wet[formed]
                padded = np.pad(w, ((0, 0), (1, 1)), constant_values=False).astype(np.int8)
                d = np.diff(padded, axis=1)
                for row in range(w.shape[0]):
                    starts, ends = np.flatnonzero(d[row] == 1), np.flatnonzero(d[row] == -1)
                    runs.append(int(((ends - starts) >= RUN_DAYS).sum()))
                wet_days_all.extend(w.sum(axis=1).tolist())
                areas.extend(tab.area_m2[formed].tolist())
        runs_a = np.asarray(runs, float)
        wd = np.asarray(wet_days_all, float)
        rho_s = float(spearmanr(areas, wd).statistic) if len(areas) > 2 else float("nan")
        n_expected = SITE_AREA_KM2 * self.params.n0_per_km2
        return {
            "expected_sites": n_expected,
            "formed_mean": float(np.mean(counts)),
            "formed_sd_between_landscapes": float(np.std(counts, ddof=1)),
            "formed_fraction": float(np.mean(counts) / n_expected),
            "runs_ge_6d_per_formed_pool_mean": float(runs_a.mean()),
            "runs_ge_6d_per_formed_pool_sd": float(runs_a.std(ddof=1)),
            "runs_ge_6d_se_for_32_pools": float(runs_a.std(ddof=1) / np.sqrt(32.0)),
            "days_with_water_per_formed_pool_mean": float(wd.mean()),
            "days_with_water_per_formed_pool_sd": float(wd.std(ddof=1)),
            "implied_spearman_area_vs_days_with_water": rho_s,
        }


def run(rain_csv: Path = RAIN_CSV, warmup_csv: Path = WARMUP_CSV, table_yaml: Path = TABLE_YAML) -> dict:
    params = P.PoolParams.from_yaml()
    rain, warm, source = load_rain(rain_csv, warmup_csv)
    table = yaml.safe_load(Path(table_yaml).read_text())["table1"]
    sim = Persistence(rain, warm, params)
    n_days = int((~warm).sum())

    main = sim.fit_rho(TAU_FIXED)
    profile = [main if tau == TAU_FIXED else sim.fit_rho(tau) for tau in TAU_PROFILE]
    res: dict = {
        "source": source,
        "seed": SEED,
        "site": {"lat": LAT, "lon": LON},
        "window_days": n_days,
        "warmup_days": int(warm.sum()),
        "rain_window_total_mm": float(rain[~warm].sum()),
        "pool_params": {"rho_c": params.area_xi_correlation, "n0_per_km2": params.n0_per_km2,
                        "cold_start_z": params.cold_start_z},
        "target": {"fraction": TARGET_FRACTION, "interval": list(INTERVAL),
                   "minakawa_days_water_mean": table["days_water_present"]["mean"],
                   "minakawa_days_water_se": table["days_water_present"]["se"],
                   "minakawa_occurrences_6d": [table["occurrences_water_6d"]["mean"],
                                               table["occurrences_water_6d"]["se"]]},
        "ensemble_pools": len(sim.ensemble),
        "step1": main,
        "tau_profile": profile,
    }
    if main["reached"]:
        rho = main["rho_mm"]
        res["step1"]["fraction_closed_form_mean_z_over_max_z"] = sim.fraction_closed_form(rho, TAU_FIXED)
        res["step1"]["rho_interval_mm"] = sim.interval_rho(TAU_FIXED)
        res["step1"]["z_max"] = float(sim.z_window(rho, TAU_FIXED).max())
        res["pools_formed_and_runs"] = sim.formed_and_runs(rho, TAU_FIXED)
        for entry in profile:
            if entry["reached"]:
                entry["pools_formed_and_runs"] = sim.formed_and_runs(entry["rho_mm"], entry["tau_days"])
    # Diagnostics that do not depend on reaching the target (no extra parameter is fitted).
    res["diagnostics"] = {
        "large_rho_limit_fraction": {f"tau_{tau:g}": sim.fraction_large_rho_limit(tau) for tau in TAU_PROFILE},
        "provisional_yaml": {
            "rho_mm": params.rain_scale_mm, "tau_days": params.dry_memory_days,
            "fraction": sim.fraction(params.rain_scale_mm, params.dry_memory_days),
            **sim.formed_and_runs(params.rain_scale_mm, params.dry_memory_days),
        },
        "at_rho_max_tau_fixed": {
            "rho_mm": RHO_BOUNDS[1], "tau_days": TAU_FIXED,
            "fraction": sim.fraction(RHO_BOUNDS[1], TAU_FIXED),
            **sim.formed_and_runs(RHO_BOUNDS[1], TAU_FIXED),
        },
    }
    res["step2"] = {
        "run": False,
        "reason": ("Minakawa Table 2 gives partial Mantel r between distance matrices of habitat volume (m3) and "
                   "stability (6-d occurrences) or pupal occurrence, not a rank correlation of area and days with "
                   "water; the model has no depth, so the two are not comparable. Search task for rho_c (DIP "
                   "section 8) applies; the value stays [EP] at 0.9."),
    }
    res["status"] = "ok" if main["reached"] and main.get("in_interval") else "failed"
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rain", type=Path, default=RAIN_CSV)
    ap.add_argument("--warmup", type=Path, default=WARMUP_CSV)
    ap.add_argument("--out", type=Path, default=OUTPUT)
    args = ap.parse_args()
    res = run(args.rain, args.warmup)
    args.out.write_text(json.dumps(res, indent=2) + "\n")
    s = res["step1"]
    print(f"source {res['source']}; window {res['window_days']} d, rain {res['rain_window_total_mm']:.0f} mm")
    if not s["reached"]:
        d = res["diagnostics"]
        print("large-rho limit of the fraction: " + ", ".join(
            f"{k} {v:.3f}" for k, v in d["large_rho_limit_fraction"].items()))
        for name in ("provisional_yaml", "at_rho_max_tau_fixed"):
            e = d[name]
            print(f"{name}: rho {e['rho_mm']:g}, tau {e['tau_days']:g}: fraction {e['fraction']:.3f}, formed "
                  f"{e['formed_mean']:.1f} of {e['expected_sites']:.0f}, runs>=6d "
                  f"{e['runs_ge_6d_per_formed_pool_mean']:.2f}")
        print(f"STEP 1 FAILED: fraction at rho in {RHO_BOUNDS} mm is {s['fraction_at_rho_min']:.3f} .. "
              f"{s['fraction_at_rho_max']:.3f}; target {TARGET_FRACTION}; residual {s['residual']:+.3f}")
        return 2
    print(f"tau=5 d: rho = {s['rho_mm']:.3f} mm, fraction {s['fraction']:.4f} (closed form "
          f"{s['fraction_closed_form_mean_z_over_max_z']:.4f}), interval rho {s['rho_interval_mm']}")
    f = res["pools_formed_and_runs"]
    print(f"formed {f['formed_mean']:.1f} of {f['expected_sites']:.0f} expected sites; "
          f"runs>=6d {f['runs_ge_6d_per_formed_pool_mean']:.2f} (Minakawa 8.0 +- 1.7)")
    for e in res["tau_profile"]:
        print(f"  tau {e['tau_days']:>4}: rho = {e['rho_mm']}")
    return 0 if res["status"] == "ok" else 2


if __name__ == "__main__":
    raise SystemExit(main())
