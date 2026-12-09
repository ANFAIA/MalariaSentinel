#!/usr/bin/env python3
"""Measurements C and F of the Paso 2d plan (section 7.4) from the Accra runs of ``run_accra.py``.

C: concentration ``s`` of the human bites and companions, per arm.
F: premise of D-4 (the females that start from one point block the nearest person) and the
   locks lost when the people move, from the lock trace that the engine wrote when
   ``MAL_ABM_LOCK_TRACE`` named a file. That hook was removed from the engine after the
   measurement; this script only reads traces already taken (the results are in results/).

Usage: analyze_accra.py --runs <dir with control/ treatment_oracle/ treatment/ treatment_trace/ lock.trace> --out <results dir>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

CELL_M, H, W = 1000.0, 56, 61            # Accra AOI (aois.yaml: resolution_m 1000; grid 61 x 56)
OLFACTORY_M = 50.0                        # cascade.olfactory_radius_m (the lock radius)


def stem(seed: int) -> str:
    """Stem of the output files of one seed: the file prefix of that run."""
    return f"accra-coastal-test_abm_seed{seed:04d}"


def bites_of(d: Path, seed: int) -> pd.DataFrame:
    """Bite table of one seed, read from the run directory."""
    return pd.read_parquet(d / f"{stem(seed)}_bites.parquet")


def cost_of(seed_dir: Path, arm: str) -> dict:
    """Wall time of the engine call (``<arm>.out``) and peak RSS (``/usr/bin/time -l`` in ``<arm>.time``)."""
    out: dict = {}
    o, t = seed_dir / f"{arm}.out", seed_dir / f"{arm}.time"
    if o.exists():
        out["wall_s"] = float(json.loads(o.read_text().strip().splitlines()[0])["wall_s"])
    if t.exists():
        for line in t.read_text().splitlines():
            if "maximum resident set size" in line:
                out["rss_mb"] = float(line.split()[0]) / 1e6
    return out


def concentration(bites: pd.DataFrame) -> dict:
    """Human and animal bites of one bite table, with the human count and the animal count."""
    h = bites[bites["host"] == "HUMAN"]
    n = len(h)
    out: dict = {"human_bites": n, "animal_bites": int(len(bites) - n)}
    if n == 0:
        return out
    per = h.groupby("human_id").size().sort_values(ascending=False)
    out |= {"people_bitten": int(len(per)), "s_top10": float(per.iloc[:10].sum() / n),
            "top1_bites": int(per.iloc[0]), "top1_share": float(per.iloc[0] / n)}
    col = np.clip(np.floor(h["x_m"].to_numpy() / CELL_M).astype(int), 0, W - 1)
    row = np.clip(H - 1 - np.floor(h["y_m"].to_numpy() / CELL_M).astype(int), 0, H - 1)
    away = (col != h["col"].to_numpy()) | (row != h["row"].to_numpy())
    out["bites_outside_home_cell_fraction"] = float(away.mean())
    cells = h.groupby(["row", "col"]).size().sort_values(ascending=False)
    out["cells_with_bites"] = int(len(cells))
    out["top_cell_bites"] = int(cells.iloc[0])
    out["bites_by_phase"] = {int(k): int(v) for k, v in h.groupby("phase").size().items()}
    # one bite per female-day at most: repeated persons of the same female (plan section 1)
    hs = h.sort_values(["mosquito_uid", "day"])
    same = (hs["mosquito_uid"].to_numpy()[1:] == hs["mosquito_uid"].to_numpy()[:-1])
    rep = (hs["human_id"].to_numpy()[1:] == hs["human_id"].to_numpy()[:-1]) & same
    out["consecutive_pairs"] = int(same.sum())
    out["consecutive_pairs_same_person"] = int(rep.sum())
    # distinct females on the most bitten person
    top = per.index[0]
    out["top1_distinct_females"] = int(h[h["human_id"] == top]["mosquito_uid"].nunique())
    return out


def lock_trace(path: Path) -> dict:
    """Read the lock trace of one run (events S, C and L: search, contact and lock) into one table per event."""
    cols = {"S": ["ev", "day", "phase", "uid", "d_nearest", "person"],
            "C": ["ev", "day", "phase", "uid", "d_prev", "d_now"],
            "L": ["ev", "day", "phase", "uid", "d_start", "person"]}
    rows: dict[str, list] = {"S": [], "C": [], "L": []}
    with open(path) as f:
        for line in f:
            p = line.rstrip("\n").split(",")
            rows[p[0]].append(p)
    S = pd.DataFrame(rows["S"], columns=cols["S"]).astype({"day": int, "uid": int, "d_nearest": float, "person": int})
    C = pd.DataFrame(rows["C"], columns=cols["C"]).astype({"day": int, "phase": int, "uid": int, "d_prev": float, "d_now": float})
    L = pd.DataFrame(rows["L"], columns=cols["L"]).astype({"day": int, "phase": int, "uid": int, "d_start": float, "person": int})
    out: dict = {"female_days": int(len(S))}
    has = S["d_nearest"] >= 0
    out["start_nearest_within_100m_fraction"] = float(has.mean())
    out["start_nearest_within_50m_fraction"] = float(((S["d_nearest"] >= 0) & (S["d_nearest"] <= OLFACTORY_M)).mean())
    out["start_nearest_distance_m_quantiles_of_those_within_100m"] = {
        q: float(S.loc[has, "d_nearest"].quantile(q)) for q in (0.1, 0.25, 0.5, 0.75, 0.9)}
    m = L.merge(S[["day", "uid", "d_nearest", "person"]].rename(columns={"person": "nearest_person"}), on=["day", "uid"])
    out["landings"] = int(len(L))
    out["landing_start_distance_m_quantiles"] = {q: float(L["d_start"].quantile(q)) for q in (0.1, 0.25, 0.5, 0.75, 0.9)}
    out["landings_with_person_within_50m_at_start"] = int(((m["d_nearest"] >= 0) & (m["d_nearest"] <= OLFACTORY_M)).sum())
    near = m[(m["d_nearest"] >= 0) & (m["d_nearest"] <= OLFACTORY_M)]
    out["landed_on_nearest_given_within_50m"] = float((near["person"] == near["nearest_person"]).mean()) if len(near) else None
    anyn = m[m["d_nearest"] >= 0]
    out["landed_on_nearest_given_within_100m"] = float((anyn["person"] == anyn["nearest_person"]).mean()) if len(anyn) else None
    out["landings_start_within_50m_of_landed_person_fraction"] = float((L["d_start"] <= OLFACTORY_M).mean())
    out["locks_carried_between_phases"] = int(len(C))
    rel = C["d_now"] > OLFACTORY_M
    out["locks_released_by_phase_change"] = int(rel.sum())
    out["locks_released_fraction"] = float(rel.mean()) if len(C) else None
    out["carried_d_prev_m_quantiles"] = {q: float(C["d_prev"].quantile(q)) for q in (0.25, 0.5, 0.75, 0.9)} if len(C) else {}
    out["carried_d_now_m_quantiles"] = {q: float(C["d_now"].quantile(q)) for q in (0.25, 0.5, 0.75, 0.9)} if len(C) else {}
    out["released_by_phase"] = {int(k): int(v) for k, v in C[rel].groupby("phase").size().items()}
    out["carried_by_phase"] = {int(k): int(v) for k, v in C.groupby("phase").size().items()}
    out["_frames"] = (S, C, L)
    return out


def main() -> int:
    """Compare the control and treatment arms of the Accra mobility run and write the summary JSON."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=Path, required=True, help="<runs>/<seed>/<arm>/ and <runs>/<seed>/<arm>.out|.time")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--trace-seed", type=int, default=42, help="the seed whose directory holds lock.trace")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    arms = ("control", "treatment_oracle", "treatment")
    res: dict = {"C": {}, "A": {}, "F": {}}
    seeds = sorted(int(d.name) for d in a.runs.iterdir() if d.is_dir() and d.name.isdigit())
    for seed in seeds:
        sd = a.runs / str(seed)
        res["C"][seed] = {arm: concentration(bites_of(sd / arm, seed)) for arm in arms if (sd / arm / f"{stem(seed)}_bites.parquet").exists()}
        res["A"][seed] = {arm: cost_of(sd, arm) for arm in arms}
    # summary over the seeds
    summ: dict = {}
    for arm in arms:
        rows = [res["C"][s][arm] for s in seeds if arm in res["C"][s]]
        summ[arm] = {k: {"mean": float(np.mean([r[k] for r in rows])), "sd": float(np.std([r[k] for r in rows], ddof=1)),
                         "values": [r[k] for r in rows]}
                     for k in ("s_top10", "human_bites", "people_bitten", "bites_outside_home_cell_fraction", "top1_share")}
    res["C_summary"] = summ
    d_t, d_r = [], []
    for s in seeds:
        c, t = res["A"][s]["control"], res["A"][s]["treatment_oracle"]
        d_t.append(t["wall_s"] - c["wall_s"]); d_r.append(t["rss_mb"] - c["rss_mb"])
    res["A_summary"] = {"delta_wall_s_treatment_oracle_minus_control": d_t, "delta_rss_mb_treatment_oracle_minus_control": d_r,
                        "delta_wall_s_mean": float(np.mean(d_t)), "delta_wall_s_max": float(np.max(d_t)),
                        "delta_rss_mb_mean": float(np.mean(d_r)), "delta_rss_mb_max": float(np.max(d_r))}
    tr = a.runs / str(a.trace_seed) / "lock.trace"
    if tr.exists():
        f = lock_trace(tr)
        S, C, L = f.pop("_frames")
        res["F"] = f
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(1, 3, figsize=(11, 3.2))
        ax[0].hist(S.loc[S.d_nearest >= 0, "d_nearest"], bins=40, color="#4477aa")
        ax[0].set(title="nearest person at the start (<=100 m)", xlabel="m", ylabel="female-days")
        ax[1].hist(L["d_start"].clip(upper=1500), bins=40, color="#cc6677")
        ax[1].set(title="start to person landed on", xlabel="m (clipped 1500)")
        if len(C):
            ax[2].hist(C["d_now"].clip(upper=1500), bins=40, color="#228833")
            ax[2].axvline(OLFACTORY_M, color="k", ls="--", lw=1)
            ax[2].set(title="locked person after the move", xlabel="m (clipped 1500)")
        fig.tight_layout()
        fig.savefig(a.out / "measurement_F.png", dpi=110)
    if len(seeds) > 1:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(4.6, 3.2))
        for i, arm in enumerate(arms):
            v = summ[arm]["s_top10"]["values"]
            ax.scatter([i] * len(v), v, color="#4477aa")
            ax.plot([i - .2, i + .2], [np.mean(v)] * 2, color="k")
        ax.set_xticks(range(3)); ax.set_xticklabels(["control\n(off, oracle)", "mobility\n(oracle)", "mobility\n(shipped, approx)"], fontsize=8)
        ax.set(ylabel="s (share of bites on the 10 most bitten)", title=f"C: Accra, 60 d, seeds {seeds[0]}-{seeds[-1]}")
        fig.tight_layout()
        fig.savefig(a.out / "measurement_C.png", dpi=110)
    (a.out / "accra_A_C_F.json").write_text(json.dumps(res, indent=2, sort_keys=True))
    print(json.dumps({k: res[k] for k in ("C_summary", "A_summary", "F")}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
