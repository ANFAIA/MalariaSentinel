#!/usr/bin/env python3
"""Working data root of the full Accra AOI (61 x 56 km) for the Paso 2d measurements.

The manifest of ``data/accra-coastal-test`` cannot be run today: it requires the
retired mobility artefacts (``mobility_day``, ``mobility_night``, ``livestock_mobility``,
CSR files that nothing reads any more) and it lacks the 100 m land-cover artefact
``lc_class_fractions_100m`` (Earth Engine; the pool route of the engine needs it).

This script builds, OUTSIDE ``data/``, a data root with:

* symbolic links to the existing env, host and wind files (read only; ``data/`` is not touched);
* ``<aoi>_lc_class_fractions_100m.nc`` DERIVED from the five 1 km habitat statics of the env
  file with the rule of ``mal-execution/scripts/make_synthetic_aoi.py`` (``round(100 f)``
  pixels of the class of each feature in every 100 m block of the 1 km cell, scaled down if
  the cell adds up to more than 100). It is NOT Dynamic World at 100 m: the pools are
  placed with the 1 km composition of the cell, uniform inside it;
* a manifest with only what the engine reads.

Usage: make_accra_root.py --src <data/accra-coastal-test> --out <data root>
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

import numpy as np
import xarray as xr
from mal_commonlib.aoi import AOI
from mal_core.download.manifest import update_dataset
from mal_core.habitat.config import CONFIG
from mal_core.ingest.daily_nc import (
    BLOCK_DEGREES, HABITAT_CONTRACT_VERSION, LC_100M_CLASS_NAMES, LC_100M_MANIFEST_KEY,
    write_lc_class_fractions_100m,
)

SLUG = "accra-coastal-test"
YEAR = 2024
LC_FEATURE_CLASS = {          # same rule as make_synthetic_aoi.py
    "jrc_persistent": "water", "lc_open_plus_water": "grass", "lc_wetland": "flooded_vegetation",
    "lc_crop": "crops", "lc_built": "built",
}


def build_lc(env: xr.Dataset, bbox: tuple[float, float, float, float], out: Path) -> Path:
    """Derive the 100 m land-cover fractions of the Accra box from the 1 km env file and write them to out."""
    w, s, e, n = bbox
    h, wd = env.sizes["y"], env.sizes["x"]
    b = BLOCK_DEGREES
    ix0, ix1 = int(np.floor(w / b)), int(np.ceil(e / b))
    iy0, iy1 = int(np.floor(s / b)), int(np.ceil(n / b))
    lon_c = (np.arange(ix0, ix1) + 0.5) * b
    lat_c = (np.arange(iy0, iy1) + 0.5) * b
    cell_w, cell_h = (e - w) / wd, (n - s) / h
    cols = np.clip(np.floor((lon_c - w) / cell_w).astype(int), 0, wd - 1)
    rows = np.clip(np.floor((n - lat_c) / cell_h).astype(int), 0, h - 1)   # row 0 = north
    names = list(LC_100M_CLASS_NAMES)
    cell = np.zeros((h, wd, len(names)), dtype=np.int64)
    for feat, cls in LC_FEATURE_CLASS.items():
        frac = np.clip(np.nan_to_num(env[feat].values.astype(np.float64)), 0.0, 1.0)
        cell[:, :, names.index(cls)] += np.round(100.0 * frac).astype(np.int64)
    tot = cell.sum(axis=2, keepdims=True)
    cell = np.floor(cell * np.where(tot > 100, 100.0 / np.maximum(tot, 1), 1.0)).astype(np.int64)
    counts = cell[np.ix_(rows, cols)]
    inside = ((lat_c >= s) & (lat_c <= n))[:, None] & ((lon_c >= w) & (lon_c <= e))[None, :]
    counts[~inside] = 0
    write_lc_class_fractions_100m(counts, aoi=SLUG, ix0=ix0, iy0=iy0, year=YEAR,
                                  output_dir=out, block_degrees=b)
    return out / f"{SLUG}_lc_class_fractions_100m.nc"


def main() -> int:
    """Build the Accra data root from the coastal test data: the manifest and the linked inputs."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True, help="data root (the AOI goes in <out>/accra-coastal-test)")
    a = ap.parse_args()
    aoi_dir = a.out / SLUG
    aoi_dir.mkdir(parents=True, exist_ok=True)
    names = {
        "env": f"{SLUG}_regional_{YEAR}_{YEAR}_env.nc",
        "host_static": f"{SLUG}_host_static.nc",
        "wind": f"{SLUG}_wind_6hourly_{YEAR}_{YEAR}_daily.nc",
    }
    for f in names.values():
        dst = aoi_dir / f
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        os.symlink((a.src / f).resolve(), dst)
    with xr.open_dataset(aoi_dir / names["env"]) as env:
        lc = build_lc(env.load(), AOI.from_slug(SLUG).bbox, aoi_dir)
    mf = aoi_dir / "manifest.json"
    if mf.exists():
        mf.unlink()
    update_dataset(SLUG, "env", YEAR, names["env"], type="time-series", format="nc", required_for_abm=True,
                   period={"start": f"{YEAR}-01-01", "end": f"{YEAR}-12-31"}, data_root=a.out)
    update_dataset(SLUG, "host_static", None, names["host_static"], type="static", format="nc",
                   required_for_abm=True, data_root=a.out)
    update_dataset(SLUG, "wind", None, names["wind"], type="time-series", format="nc", required_for_abm=False,
                   period={"start": f"{YEAR}-01-01", "end": f"{YEAR}-12-31"}, data_root=a.out)
    update_dataset(SLUG, LC_100M_MANIFEST_KEY, None, lc.name, type="static", format="nc", required_for_abm=True,
                   contract_version=HABITAT_CONTRACT_VERSION, data_root=a.out)
    print("wrote", lc, "contract", CONFIG["contracts"].get("habitat"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
