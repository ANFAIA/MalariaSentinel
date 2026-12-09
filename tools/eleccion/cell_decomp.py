"""Descomposicion de la sobredispersion de picaduras por persona en componente entre celdas de 1 km
(cociente animales/personas de la celda: p_animal) y componente dentro de la celda (geometria + azar)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np, pandas as pd, lib
import analysis as an

RUN = lib.SCRATCH / "out" / "vdiag"


def decomp(arm, seed, day1=True):
    f = RUN / arm / f"seed{seed}" / "hb.parquet"
    hb = pd.read_parquet(f)
    if day1:
        hb = hb[hb.day == 1]
    g = lib.h.generate_humans({"count": 100000, "seed": seed, "width_m": 10000., "height_m": 10000., "state": "S"})
    hx = np.array([p["x"] for p in g]); hy = np.array([p["y"] for p in g])
    inside = np.hypot(hx - 5000, hy - 5000) <= 1500
    cell = (np.floor(hx / 1000) + 10 * np.floor(hy / 1000)).astype(int)
    cnt = np.bincount(hb.pidx.values, minlength=len(hx)).astype(float)
    c = cnt[inside]; cl = cell[inside]
    df = pd.DataFrame({"c": c, "cell": cl})
    ncell = df.groupby("cell").c.transform("size")
    ok = (ncell >= 20).values
    d = df[ok]
    cellstat = d.groupby("cell").c.agg(["mean", "var", "size"])
    within_var = float((cellstat["var"] * (cellstat["size"] - 1)).sum() / (cellstat["size"] - 1).sum())
    tot_mean = float(d.c.mean())
    tot_var = float(d.c.var())
    between_var = tot_var - within_var
    cells = cellstat["mean"]
    d_tot = tot_var / tot_mean
    d_within = within_var / tot_mean
    c2 = d.c.values
    return {"arm": arm, "seed": seed, "mean": tot_mean, "disp_total": d_tot, "disp_within_cell": d_within,
            "cell_mean_cv": cells.std() / cells.mean(), "n_cells": len(cells),
            "between_share_of_variance": between_var / tot_var, "top20_total": an.top_share(c2, 0.2)}


if __name__ == "__main__":
    rows = [decomp(a, s) for a in ("vd_ref", "vd_no_animal") for s in range(20261202, 20261222)]
    d = pd.DataFrame(rows)
    print(d.groupby("arm").mean(numeric_only=True).round(3).T)
    d.groupby("arm").mean(numeric_only=True).round(4).to_csv(
        lib.REPO / "docs/plans/in-process/eleccion-persona/t8_celdas.csv")
