"""Equilibrium check of the individual-pool model (plan charcas-individuales, W0b).

Question: does the area-based larval capacity regulate the mosquito population
within a plausible range, or does the adult side regulate (so that absolute
abundance is not interpretable)?

Method (analytic, no engine): at low density a female leaves a net reproductive
number R0 = (lifetime eggs) x (egg->adult survival at low density) x (female
fraction). The whole-phase Beverton-Holt gives p = s0*K/(K+N); the population is
stationary when R0 * p/s0 = 1, i.e. N/K = R0 - 1. N converts to egg arrivals per
day with the mean larval survival profile of n(phi) = n0 * p^phi, and the arrivals
to adult density with the lifetime egg production per female.

Decision rule (DIP §3): A* <= 3e5 adults/km2 (upper end of the Costantini range)
-> capacity regulates in a plausible range; otherwise the adult side regulates
and absolute abundance is not interpretable (TP §11, row 17). Either way the plan
continues.

Usage::

    uv run --project mal-core python tools/equilibrium_check.py [--wet-fraction 0.17]
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONSTANTS = ROOT / "mal-core" / "config" / "model_constants.yaml"
COSTANTINI_MAX_PER_KM2 = 3.0e5
D_EGG_DAYS = 1.1      # ODD: egg stage at 25 C
D_PUPA_DAYS = 1.0     # ODD: pupa stage at 25 C
D_LARVA_DAYS = 17.8   # ODD: larval phase at 25 C (4 x 4.4 d)


def normal_cdf(x: float) -> float:
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def truncated_lognormal_mean(mu: float, sigma: float, lo: float, hi: float) -> float:
    """E[A] of ln A ~ N(mu, sigma) truncated to [lo, hi] (m2)."""
    a = (math.log(lo) - mu) / sigma
    b = (math.log(hi) - mu) / sigma
    num = normal_cdf(b - sigma) - normal_cdf(a - sigma)
    den = normal_cdf(b) - normal_cdf(a)
    return math.exp(mu + 0.5 * sigma ** 2) * num / den


def compute(cfg: dict, wet_fraction: float) -> dict[str, float]:
    pools, larva = cfg["pools"], cfg["larva"]
    adults, gono, stages = cfg["adults"], cfg["gonotrophic"], cfg["aquatic_stages"]
    mean_area = truncated_lognormal_mean(
        pools["area_ln_mu"], pools["area_ln_sigma"], pools["area_min_m2"], pools["area_max_m2"])
    wet_area_per_km2 = pools["n0_per_km2"] * mean_area * wet_fraction
    k_total = larva["capacity_per_m2"] * wet_area_per_km2          # larvae/km2

    s = adults["daily_mort_basal"]                                   # daily SURVIVAL probability
    cycles = s ** gono["first_cycle_days"] / (1.0 - s ** gono["cycle_duration_days"])
    eggs_per_cycle = gono["egg_batch_mean"] * gono["feeding_success_rate"]
    lifetime_eggs = cycles * eggs_per_cycle
    lifespan = 1.0 / (1.0 - s)
    eggs_per_female_day = lifetime_eggs / lifespan

    s_egg = (1.0 - stages["egg_daily_mort"]) ** D_EGG_DAYS
    s_pupa = (1.0 - stages["pupa_daily_mort"]) ** D_PUPA_DAYS
    female_fraction = 0.5
    r0 = lifetime_eggs * larva["survival_s0"] * s_egg * s_pupa * female_fraction

    n_over_k = r0 - 1.0
    n_eq = n_over_k * k_total                                        # larvae+arrivals per km2
    p_eq = larva["survival_s0"] / r0
    mean_profile = (1.0 - p_eq) / (-math.log(p_eq))                  # mean of p^phi over phi in [0,1]
    arrivals_per_day = n_eq / (D_LARVA_DAYS * mean_profile) / s_egg  # eggs/km2/day
    females = arrivals_per_day / eggs_per_female_day
    adults_total = females / female_fraction
    return {
        "mean_area_m2": mean_area, "wet_area_m2_per_km2": wet_area_per_km2,
        "K_total_larvae_per_km2": k_total, "lifetime_eggs_per_female": lifetime_eggs,
        "R0_low_density": r0, "N_over_K_equilibrium": n_over_k,
        "p_equilibrium": p_eq, "eggs_arriving_per_km2_day": arrivals_per_day,
        "adults_equilibrium_per_km2": adults_total,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wet-fraction", type=float, default=0.17)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    cfg = yaml.safe_load(CONSTANTS.read_text())
    res = compute(cfg, args.wet_fraction)
    for k, v in res.items():
        print(f"{k:32s} {v:.6g}")
    a_star = res["adults_equilibrium_per_km2"]
    if a_star <= COSTANTINI_MAX_PER_KM2:
        print("DECISION: capacity regulates in a plausible range (A* <= 3e5/km2)")
    else:
        print("DECISION: the adult side regulates; absolute abundance is not interpretable "
              f"(A* = {a_star:.3g}/km2 > 3e5/km2). The plan continues (TP section 11, row 17).")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text("quantity,value\n" + "".join(f"{k},{v:.6g}\n" for k, v in res.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
