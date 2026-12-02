"""ABC calibration of the larval rain-loss curve (l_max, Q_ref) against Paaijmans et al. (2007).

Model (TP section 6): a larva in a pool with water loses, on a night with rain R,
an excess probability ``l(R) * r_stage`` over the dry control, with
``l(R) = l_max * (1 - exp(-R / Q_ref))``. Paaijmans measured the additional
nightly loss on the 26 rainy nights of Figure 1: 17.5 % for L1 and 4.8 % for L4
(``r_L1 = 1``, ``r_L4 = 0.27``).

Algorithm (DIP section 4, package A):

* priors ``l_max ~ U(0.05, 1)``, ``Q_ref ~ logU(1, 100) mm``;
* for each draw, the 26 rainy nights are simulated with 8 containers of 20 larvae
  per night; each larva is lost with probability ``p_dry + l(R_i) * r_stage``
  (``p_dry`` = 5.5 % L1 and 4.2 % L4, the dry-night background loss); the
  statistic is the mean over nights of the loss fraction minus ``p_dry`` (the
  excess), for L1 and L4, and the Spearman correlation of the nightly loss with R;
* distance ``|mean_L1 - 17.5| / SE1 + |mean_L4 - 4.8| / SE4`` with SE1 = 1.2 and
  SE4 = 0.5 percentage points (standard errors read from the bars of Figure 2);
* acceptance: each term <= 1 (each mean within one standard error, the criterion
  of E21); 2e5 draws; fixed seed;
* best fit = draw with the smallest distance; the 5 sweep pairs are the accepted
  draws whose ``l_max`` is closest to the 10, 30, 50, 70 and 90 % quantiles of the
  accepted ``l_max``.

Input:  mal-core/config/calibration/paaijmans2007_fig1_nightly_rain.csv
Output: mal-core/config/calibration/rain_loss_region.json

Usage::

    uv run --project mal-core python tools/calibrate_rain_loss.py [--n-sim 200000] [--seed N]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

ROOT = Path(__file__).resolve().parents[1]
CALIB = ROOT / "mal-core" / "config" / "calibration"
INPUT = CALIB / "paaijmans2007_fig1_nightly_rain.csv"
OUTPUT = CALIB / "rain_loss_region.json"

SEED = 20071107                  # fixed (date of publication of Paaijmans 2007)
N_SIM = 200_000
CHUNK = 50_000
L_MAX_PRIOR = (0.05, 1.0)
Q_REF_PRIOR = (1.0, 100.0)       # mm, log-uniform
N_CONTAINERS = 8
LARVAE_PER_CONTAINER = 20
N_LARVAE = N_CONTAINERS * LARVAE_PER_CONTAINER
STAGES = {
    # dry-night loss, excess target (fraction), standard error (fraction), r_stage
    "L1": {"p_dry": 0.055, "target": 0.175, "se": 0.012, "ratio": 1.0},
    "L4": {"p_dry": 0.042, "target": 0.048, "se": 0.005, "ratio": 0.27},
}
SWEEP_QUANTILES = (0.10, 0.30, 0.50, 0.70, 0.90)


def load_nights(path: Path = INPUT) -> np.ndarray:
    rain = pd.read_csv(path, comment="#")["rain_mm"].to_numpy(float)
    return rain


def simulate(rain: np.ndarray, n_sim: int, seed: int) -> dict[str, np.ndarray]:
    """Run the ABC simulation; returns arrays over the ``n_sim`` draws."""
    rng = np.random.default_rng(seed)
    out: dict[str, list[np.ndarray]] = {k: [] for k in
                                        ("l_max", "q_ref", "mean_L1", "mean_L4", "rho_L1", "rho_L4")}
    rank_rain = rankdata(rain)
    done = 0
    while done < n_sim:
        n = min(CHUNK, n_sim - done)
        l_max = rng.uniform(*L_MAX_PRIOR, size=n)
        q_ref = np.exp(rng.uniform(np.log(Q_REF_PRIOR[0]), np.log(Q_REF_PRIOR[1]), size=n))
        loss_curve = l_max[:, None] * (1.0 - np.exp(-rain[None, :] / q_ref[:, None]))
        out["l_max"].append(l_max)
        out["q_ref"].append(q_ref)
        for stage, spec in STAGES.items():
            prob = np.clip(spec["p_dry"] + loss_curve * spec["ratio"], 0.0, 1.0)
            lost = rng.binomial(N_LARVAE, prob) / N_LARVAE            # (n, nights) loss fraction
            out[f"mean_{stage}"].append(lost.mean(axis=1) - spec["p_dry"])
            ranks = rankdata(lost, axis=1)
            rc = ranks - ranks.mean(axis=1, keepdims=True)
            rr = rank_rain - rank_rain.mean()
            denom = np.sqrt((rc ** 2).sum(axis=1) * (rr ** 2).sum())
            out[f"rho_{stage}"].append((rc * rr).sum(axis=1) / denom)
        done += n
    return {k: np.concatenate(v) for k, v in out.items()}


def summarise(sim: dict[str, np.ndarray], rain: np.ndarray, seed: int) -> dict:
    term1 = np.abs(sim["mean_L1"] - STAGES["L1"]["target"]) / STAGES["L1"]["se"]
    term4 = np.abs(sim["mean_L4"] - STAGES["L4"]["target"]) / STAGES["L4"]["se"]
    dist = term1 + term4
    accept = (term1 <= 1.0) & (term4 <= 1.0)
    idx = np.flatnonzero(accept)
    if idx.size == 0:
        raise RuntimeError("no draw accepted: the region is empty")
    best = int(np.argmin(dist))
    l_acc, q_acc = sim["l_max"][idx], sim["q_ref"][idx]
    pairs = []
    for q in SWEEP_QUANTILES:
        target = np.quantile(l_acc, q)
        j = idx[int(np.argmin(np.abs(l_acc - target)))]
        pairs.append({"quantile": q, "l_max": float(sim["l_max"][j]), "q_ref_mm": float(sim["q_ref"][j]),
                      "distance": float(dist[j])})

    def pct(a: np.ndarray) -> dict[str, float]:
        return {"min": float(a.min()), "p05": float(np.quantile(a, 0.05)), "median": float(np.median(a)),
                "p95": float(np.quantile(a, 0.95)), "max": float(a.max())}

    return {
        "seed": seed,
        "n_sim": int(dist.size),
        "n_nights": int(rain.size),
        "rain_range_mm": [float(rain.min()), float(rain.max())],
        "priors": {"l_max": list(L_MAX_PRIOR), "q_ref_mm_loguniform": list(Q_REF_PRIOR)},
        "containers_per_night": N_CONTAINERS,
        "larvae_per_container": LARVAE_PER_CONTAINER,
        "stages": STAGES,
        "n_accepted": int(idx.size),
        "acceptance_rate": float(idx.size / dist.size),
        "region": {
            "l_max": pct(l_acc),
            "q_ref_mm": pct(q_acc),
            "l_max_over_q_ref_per_mm": pct(l_acc / q_acc),
            "spearman_L1_accepted_median": float(np.median(sim["rho_L1"][idx])),
            "spearman_L4_accepted_median": float(np.median(sim["rho_L4"][idx])),
        },
        "best_fit": {
            "l_max": float(sim["l_max"][best]),
            "q_ref_mm": float(sim["q_ref"][best]),
            "distance": float(dist[best]),
            "mean_excess_L1": float(sim["mean_L1"][best]),
            "mean_excess_L4": float(sim["mean_L4"][best]),
            "spearman_L1": float(sim["rho_L1"][best]),
            "spearman_L4": float(sim["rho_L4"][best]),
        },
        "sweep_pairs": pairs,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=Path, default=INPUT)
    ap.add_argument("--out", type=Path, default=OUTPUT)
    ap.add_argument("--n-sim", type=int, default=N_SIM)
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    rain = load_nights(args.input)
    res = summarise(simulate(rain, args.n_sim, args.seed), rain, args.seed)
    args.out.write_text(json.dumps(res, indent=2) + "\n")
    b = res["best_fit"]
    print(f"accepted {res['n_accepted']} of {res['n_sim']} ({100 * res['acceptance_rate']:.2f} %)")
    print(f"best fit: l_max = {b['l_max']:.4f}, Q_ref = {b['q_ref_mm']:.3f} mm, distance {b['distance']:.3f}, "
          f"excess L1 {100 * b['mean_excess_L1']:.2f} %, L4 {100 * b['mean_excess_L4']:.2f} %")
    for p in res["sweep_pairs"]:
        print(f"  q{int(100 * p['quantile']):02d}: l_max = {p['l_max']:.4f}, Q_ref = {p['q_ref_mm']:.3f} mm")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
