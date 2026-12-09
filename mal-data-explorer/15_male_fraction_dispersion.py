"""Measurement S of the Paso 2d plan (section 7.4): dispersion of ``human_male_fraction`` between
the cells of Accra, the check of D-13 (sex by cell).

The fraction of men of each 1 km cell comes from the WorldPop R2024B age-and-sex structure
(``mal_commonlib.data.loaders.worldpop_agesex``; 40 rasters of ~33 MB, downloaded once into
``--cache-dir`` and left there). Reported: the quartiles, the interquartile range (IQR) between
cells with people, and the same weighted by the population of the cell (``host_static.nc:human``).
Criterion of the plan [EP]: IQR < 2 points means the value per cell adds little over the national one.

Usage: uv run python mal-data-explorer/15_male_fraction_dispersion.py \
           --cache-dir <dir for the rasters> --host-static <accra-coastal-test_host_static.nc> --out <results dir>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import xarray as xr
from mal_commonlib.data.loaders.worldpop_agesex import load_worldpop_male_fraction

IQR_CRITERION_POINTS = 2.0   # [EP], plan section 7.4 S


def wquantile(v: np.ndarray, w: np.ndarray, q: float) -> float:
    o = np.argsort(v)
    v, w = v[o], w[o]
    c = np.cumsum(w) / w.sum()
    return float(v[np.searchsorted(c, q)])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache-dir", type=Path, required=True)
    ap.add_argument("--host-static", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--aoi", default="accra-coastal-test")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    da = load_worldpop_male_fraction(a.aoi, cache_dir=a.cache_dir, delete_sources=False)
    frac = da.values.astype(np.float64)
    nodata = float(da.attrs.get("nodata", -9999.0))
    with xr.open_dataset(a.host_static) as hs:
        pop = hs["human"].values.astype(np.float64)
    ok = (frac != nodata) & np.isfinite(frac) & (pop > 0)
    f, p = frac[ok], pop[ok]
    q = {k: float(np.quantile(f, k)) for k in (0.05, 0.25, 0.5, 0.75, 0.95)}
    wq = {k: wquantile(f, p, k) for k in (0.05, 0.25, 0.5, 0.75, 0.95)}
    national = float((f * p).sum() / p.sum())
    res = {
        "aoi": a.aoi, "source": "WorldPop R2024B age-sex 2020, 100 m constrained, Ghana",
        "grid": list(frac.shape), "cells_total": int(frac.size),
        "cells_with_people_and_fraction": int(ok.sum()),
        "cells_without_data_or_people": int((~ok).sum()),
        "population_weighted_mean_fraction": national,
        "quantiles_unweighted": q, "iqr_points_unweighted": 100 * (q[0.75] - q[0.25]),
        "quantiles_population_weighted": wq, "iqr_points_population_weighted": 100 * (wq[0.75] - wq[0.25]),
        "min": float(f.min()), "max": float(f.max()),
        "criterion_iqr_points_lt": IQR_CRITERION_POINTS,
        "verdict": ("per-cell value adds little over the national one (IQR < 2 points)"
                    if 100 * (q[0.75] - q[0.25]) < IQR_CRITERION_POINTS else
                    "per-cell value is not constant between cells (IQR >= 2 points)"),
    }
    (a.out / "S_male_fraction_dispersion.json").write_text(json.dumps(res, indent=2, sort_keys=True))
    da.to_netcdf(a.out / "accra_human_male_fraction.nc")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 2, figsize=(9, 3.4))
    ax[0].hist(f, bins=40, color="#4477aa")
    ax[0].axvline(national, color="k", ls="--", lw=1)
    ax[0].set(title="fraction of men per 1 km cell", xlabel="fraction", ylabel="cells")
    m = np.where(ok, frac, np.nan)
    im = ax[1].imshow(m, cmap="viridis")
    ax[1].set(title="map (north up)"); fig.colorbar(im, ax=ax[1], shrink=0.8)
    fig.tight_layout()
    fig.savefig(a.out / "S_male_fraction_dispersion.png", dpi=110)
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
