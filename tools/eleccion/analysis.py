"""Metricas de concentracion y diagnostico por picadura (rama sim/eleccion).

Todo se calcula a posteriori sobre ``bites.parquet`` y ``agents.parquet`` de una corrida; nada de
esto entra en el motor. La capa de personas se reconstruye con ``generate_humans`` (la misma
semilla que uso el arnes): ``human_id = (cell_id << 32) | slot`` con ``slot`` el orden de la
persona dentro de su celda en la lista de entrada.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

import lib

CELL_M = 1000.0
GRID = 10


def people_arrays(eng: dict):
    hs = eng["humans"]
    hx = np.array([p["x"] for p in hs], dtype=float)
    hy = np.array([p["y"] for p in hs], dtype=float)
    col = np.floor(hx / CELL_M).astype(np.int64)
    row = GRID - 1 - np.floor(hy / CELL_M).astype(np.int64)
    cell = row * GRID + col
    slot = np.zeros(len(hx), dtype=np.int64)
    cnt: dict[int, int] = {}
    for i, c in enumerate(cell.tolist()):
        slot[i] = cnt.get(c, 0)
        cnt[c] = slot[i] + 1
    hid = (cell << 32) | slot
    return hx, hy, hid


def gini(counts: np.ndarray) -> float:
    """Gini of non-negative counts (0 = equal, ->1 = one person has everything)."""
    x = np.sort(np.asarray(counts, dtype=float))
    n = len(x)
    if n == 0 or x.sum() == 0:
        return float("nan")
    cum = np.cumsum(x)
    return float((n + 1 - 2 * (cum / cum[-1]).sum()) / n)


def lorenz(counts: np.ndarray):
    """(population fraction, bite fraction) of the people sorted from least to most bitten."""
    x = np.sort(np.asarray(counts, dtype=float))
    cum = np.concatenate([[0.0], np.cumsum(x)])
    return np.linspace(0, 1, len(x) + 1), cum / cum[-1]


def top_share(counts: np.ndarray, frac: float) -> float:
    """Share of the bites on the top ``frac`` of the people (at least one person)."""
    x = np.sort(np.asarray(counts, dtype=float))[::-1]
    k = max(1, int(np.ceil(frac * len(x))))
    return float(x[:k].sum() / x.sum())


def concentration(per_person_bitten: np.ndarray, counts_at_risk: np.ndarray | None = None) -> dict:
    """Concentration metrics of one run. ``per_person_bitten``: bites of each bitten person;
    ``counts_at_risk``: bites of EVERY person of the at-risk set (zeros included)."""
    n = float(per_person_bitten.sum())
    out = {"bites": n, "people_bitten": float(len(per_person_bitten))}
    if n == 0:
        return out
    srt = np.sort(per_person_bitten)[::-1]
    out["s_top10"] = float(srt[:10].sum() / n)
    out["top1pct_bitten"] = top_share(per_person_bitten, 0.01)
    out["top5pct_bitten"] = top_share(per_person_bitten, 0.05)
    out["top20pct_bitten"] = top_share(per_person_bitten, 0.20)
    out["gini_bitten"] = gini(per_person_bitten)
    out["bites_per_bitten"] = n / len(per_person_bitten)
    out["max_person"] = float(srt[0])
    if n > 1:
        d = float((per_person_bitten * (per_person_bitten - 1)).sum() / (n * (n - 1)))
        out["collision"] = d                         # P(two bites fall on the same person)
        out["n_eff"] = 1.0 / d if d > 0 else float("inf")
    if counts_at_risk is not None and counts_at_risk.sum() > 0:
        c = counts_at_risk
        out["at_risk_people"] = float(len(c))
        out["mean_bites_at_risk"] = float(c.mean())
        out["disp_index"] = float(c.var() / c.mean())     # Poisson = 1
        out["gini_at_risk"] = gini(c)
        for f, k in ((0.01, "1"), (0.05, "5"), (0.20, "20")):
            out[f"top{k}pct_at_risk"] = top_share(c, f)
        out["fano_excess"] = out["disp_index"] - 1.0
        if out["disp_index"] > 1:
            out["nb_k"] = float(c.mean() / (out["disp_index"] - 1.0))   # negative-binomial k (moment)
        if len(c) > 0:
            # collision probability relative to the uniform random null over the at-risk set
            out["collision_fold"] = out.get("collision", float("nan")) * len(c)
    return out


def null_metrics(n_bites: int, n_at_risk: int, rng: np.random.Generator, reps: int = 200) -> dict:
    """Uniform random assignment of ``n_bites`` bites among ``n_at_risk`` people (a statistical null,
    never an engine rule): expected value of the same metrics."""
    acc: dict[str, list[float]] = {}
    for _ in range(reps):
        c = np.bincount(rng.integers(0, n_at_risk, n_bites), minlength=n_at_risk)
        m = concentration(c[c > 0], c)
        for k, v in m.items():
            acc.setdefault(k, []).append(v)
    return {k: float(np.nanmean(v)) for k, v in acc.items()}


def start_positions(out_dir, seed: int, spec: dict) -> pd.DataFrame:
    """uid x day -> position at the START of the day: the snapshot of the previous day (the
    ``agents.parquet`` row of day d is taken after the flight of day d); day 1 = the seeded point."""
    stem = f"{lib.h.AOI_SLUG}_abm_seed{seed:04d}"
    a = pd.read_parquet(out_dir / f"{stem}_agents.parquet", columns=["day", "uid", "sex", "x_m", "y_m", "pool_id"])
    a = a[a.sex == 1]
    seeded = spec.get("agents", [])
    first = pd.DataFrame({"uid": np.arange(len(seeded)), "day": 1,
                          "x0": [s["x"] for s in seeded], "y0": [s["y"] for s in seeded], "pool_id": -1})
    prev = a.assign(day=a.day + 1).rename(columns={"x_m": "x0", "y_m": "y0"})[["uid", "day", "x0", "y0"]]
    # emerged females: their first day starts at the natal pool (the first snapshot is after the flight)
    pools = {p["id"]: (p["x"], p["y"]) for p in spec.get("pools", [])}
    fa = a[a.uid >= len(seeded)].sort_values("day").groupby("uid").first().reset_index()
    fa = fa[fa.pool_id >= 0]
    em = pd.DataFrame({"uid": fa.uid, "day": fa.day,
                       "x0": [pools[int(p)][0] for p in fa.pool_id], "y0": [pools[int(p)][1] for p in fa.pool_id],
                       "pool_id": fa.pool_id})
    allp = pd.concat([first, em, prev[prev.day > 1].assign(pool_id=-1)], ignore_index=True)
    return allp.drop_duplicates(["uid", "day"], keep="first")


def enrich(bites: pd.DataFrame, out_dir, seed: int, eng: dict, tree: cKDTree, hx, hy, hid) -> pd.DataFrame:
    """Human bites with: person index, home, distance start->person, rank of that person by
    distance from the start of the day, number of people within 50/100 m of the start, bite order of
    the female (1 = first bite of her life)."""
    hb = bites[bites.host == "HUMAN"].copy()
    if hb.empty:
        return hb
    idx = pd.Series(np.arange(len(hid)), index=hid).reindex(hb.human_id.values).values.astype(int)
    hb["pidx"] = idx
    hb["home_x"], hb["home_y"] = hx[idx], hy[idx]
    sp = start_positions(out_dir, seed, eng)
    hb = hb.merge(sp, left_on=["mosquito_uid", "day"], right_on=["uid", "day"], how="left")
    ok = hb.x0.notna()
    d = np.full(len(hb), np.nan)
    d[ok] = np.hypot(hb.home_x[ok] - hb.x0[ok], hb.home_y[ok] - hb.y0[ok])
    hb["d_start_home"] = d
    # rank of the bitten person (by home position) among all people ordered by distance from the start
    rank = np.full(len(hb), np.nan)
    n50 = np.full(len(hb), np.nan)
    n100 = np.full(len(hb), np.nan)
    pts = np.c_[hb.x0[ok], hb.y0[ok]]
    cnt = tree.query_ball_point(pts, r=d[ok] - 1e-6, return_length=True)
    rank[ok] = cnt + 1
    n50[ok] = tree.query_ball_point(pts, r=50.0, return_length=True)
    n100[ok] = tree.query_ball_point(pts, r=100.0, return_length=True)
    hb["rank"], hb["n50"], hb["n100"] = rank, n50, n100
    hb = hb.sort_values(["mosquito_uid", "day"])
    hb["bite_order"] = hb.groupby("mosquito_uid").cumcount() + 1
    hb["emerged"] = hb.mosquito_uid >= len(eng.get("agents", []))
    return hb
