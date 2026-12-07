"""Corre un conjunto de brazos (variantes de E27) con semillas comunes y guarda un resumen por corrida.

Uso: uv run python tools/eleccion/run_arms.py <suite> [--reps 20] [--workers 8]
Los resultados van a ``runs/eleccion/res/<suite>.jsonl`` (no versionado) y el resumen agregado a
``docs/plans/in-process/eleccion-persona/<suite>.csv``.
"""
from __future__ import annotations

import argparse
import copy
import json
import multiprocessing as mp
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analysis as an  # noqa: E402
import lib  # noqa: E402
import suites  # noqa: E402

SEEDS0 = 20261202
R_RISK = 1000.0   # at-risk set: people within 1 km of the nearest seeded female


def one_run(job):
    arm, seed, keep = job
    wid = (mp.current_process()._identity or [1])[0] % 64
    spec = lib.base_spec("E27", arm["base"])
    spec = suites.apply_arm(spec, arm)
    eid = arm.get("scenario_id")
    if eid:
        spec["id"] = eid
    t0 = time.time()
    try:
        bites, out_dir, dt, eng = lib.run_one(spec, arm["overrides"], seed, f"{arm['suite']}/{arm['name']}",
                                              worker=wid, days=arm.get("days"))
    except Exception as e:  # noqa: BLE001
        return {"arm": arm["name"], "seed": seed, "error": repr(e)[:400]}
    hx, hy, hid = an.people_arrays(eng)
    tree = cKDTree(np.c_[hx, hy])
    hb = an.enrich(bites, out_dir, seed, eng, tree, hx, hy, hid)
    starts = np.array([[a["x"], a["y"]] for a in eng["agents"] if a.get("sex", "FEMALE") == "FEMALE"])
    risk = np.zeros(len(hx), dtype=bool)
    if arm.get("risk_center"):
        cx, cy, rr = arm["risk_center"]
        risk = np.hypot(hx - cx, hy - cy) <= rr
    elif len(starts):
        dist, _ = cKDTree(starts).query(np.c_[hx, hy])
        risk = dist <= R_RISK
    counts_all = np.zeros(len(hx))
    if len(hb):
        np.add.at(counts_all, hb.pidx.values, 1)
    row = {"arm": arm["name"], "suite": arm["suite"], "seed": seed, "secs": round(dt, 2)}
    row.update(an.concentration(counts_all[counts_all > 0], counts_all[risk] if risk.any() else None))
    if len(hb):
        row["bites_in_risk"] = float(risk[hb.pidx.values].mean())
        row["bites_away_from_home_cell"] = float(
            (np.floor(hb.x_m / 1000).astype(int) != np.floor(hb.home_x / 1000).astype(int)).mean()
            + 0.0) if True else 0.0
        row["frac_rank1"] = float((hb["rank"] == 1).mean())
        row["frac_rank_le3"] = float((hb["rank"] <= 3).mean())
        row["median_rank"] = float(hb["rank"].median())
        row["median_d_start"] = float(hb.d_start_home.median())
        row["frac_day1"] = float((hb.day == 1).mean())
        row["frac_first_bite"] = float((hb.bite_order == 1).mean())
        first = hb[hb.bite_order == 1]
        pf = first.groupby("pidx").size().values
        m = an.concentration(pf)
        row["first_s_top10"] = m.get("s_top10", np.nan)
        row["first_gini_bitten"] = m.get("gini_bitten", np.nan)
        row["first_people"] = m.get("people_bitten", np.nan)
        row["first_bites"] = m.get("bites", np.nan)
        for nm, sub in (("seeded", hb[~hb.emerged]), ("emerged", hb[hb.emerged])):
            if len(sub):
                mm = an.concentration(sub.groupby("pidx").size().values)
                row[f"{nm}_bites"] = mm.get("bites")
                row[f"{nm}_people"] = mm.get("people_bitten")
                row[f"{nm}_s_top10"] = mm.get("s_top10")
                row[f"{nm}_gini"] = mm.get("gini_bitten")
                row[f"{nm}_collision"] = mm.get("collision")
                row[f"{nm}_rank1"] = float((sub["rank"] == 1).mean())
                row[f"{nm}_median_d"] = float(sub.d_start_home.median())
        e1 = hb[hb.emerged & (hb.pool_id >= 0)]
        if len(e1):    # bites of emerged females on their first day: natal pool -> bitten person
            row["pool_first_day_bites"] = float(len(e1))
            row["pool_first_day_rank1"] = float((e1["rank"] == 1).mean())
            row["pool_first_day_people"] = float(e1.pidx.nunique())
        cf = np.zeros(len(hx))
        np.add.at(cf, first.pidx.values, 1)
        if risk.any():
            mf = an.concentration(cf[cf > 0], cf[risk])
            row["first_mean_at_risk"] = mf.get("mean_bites_at_risk")
            row["first_disp_index"] = mf.get("disp_index")
            row["first_top20pct_at_risk"] = mf.get("top20pct_at_risk")
            row["first_gini_at_risk"] = mf.get("gini_at_risk")
            # day-1 bites only (every female starts from her origin point)
            cd = np.zeros(len(hx))
            np.add.at(cd, hb[hb.day == 1].pidx.values, 1)
            md = an.concentration(cd[cd > 0], cd[risk])
            row["d1_mean_at_risk"] = md.get("mean_bites_at_risk")
            row["d1_disp_index"] = md.get("disp_index")
            row["d1_top20pct_at_risk"] = md.get("top20pct_at_risk")
        d1 = hb[hb.day == 1]
        m1 = an.concentration(d1.groupby("pidx").size().values)
        row["day1_s_top10"] = m1.get("s_top10", np.nan)
        row["day1_bites"] = m1.get("bites", np.nan)
        row["day1_people"] = m1.get("people_bitten", np.nan)
        row["mean_n100_at_start"] = float(hb.n100.mean())
        # Lorenz of the at-risk set (compact: 21 points)
        if risk.any():
            px, py = an.lorenz(counts_all[risk])
            row["lorenz_at_risk"] = [float(np.interp(q, px, py)) for q in np.linspace(0, 1, 21)]
        px, py = an.lorenz(counts_all[counts_all > 0])
        row["lorenz_bitten"] = [float(np.interp(q, px, py)) for q in np.linspace(0, 1, 21)]
        if keep:
            hb.to_parquet(lib.SCRATCH / "out" / arm["suite"] / arm["name"] / f"seed{seed}" / "hb.parquet")
    # drop the heavy per-day files, keep the parquet and the manifest
    for f in out_dir.glob("*day*"):
        f.unlink()
    for f in out_dir.glob("*.tif"):
        f.unlink()
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("suite")
    ap.add_argument("--reps", type=int, default=20)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--only", default=None, help="comma list of arm names")
    ap.add_argument("--tag", default="", help="suffix of the results file (partial runs)")
    ap.add_argument("--keep", action="store_true", help="keep the enriched human bites per run")
    a = ap.parse_args()
    arms = suites.SUITES[a.suite]()
    if a.only:
        keep_names = set(a.only.split(","))
        arms = [x for x in arms if x["name"] in keep_names]
    for x in arms:
        x["suite"] = a.suite
    seeds = [SEEDS0 + i for i in range(a.reps)]
    jobs = [(arm, s, a.keep) for arm in arms for s in seeds]
    res_dir = lib.SCRATCH / "res"
    res_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with mp.Pool(a.workers) as pool, open(res_dir / f"{a.suite}{a.tag}.jsonl", "w") as fh:
        for i, r in enumerate(pool.imap_unordered(one_run, jobs, chunksize=1)):
            fh.write(json.dumps(r) + "\n")
            fh.flush()
            if "error" in r:
                print("ERROR", r, flush=True)
            if i % 20 == 0:
                print(f"{i}/{len(jobs)} {time.time()-t0:.0f}s", flush=True)
    print("done", len(jobs), f"{time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
