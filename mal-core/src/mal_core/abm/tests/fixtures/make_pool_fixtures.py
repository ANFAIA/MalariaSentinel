"""Fixtures of the individual-pool model (plan charcas-individuales, W0, DIP §2).

Writes into this directory:

* ``tiny_lc_class_fractions_100m.nc``: a 2x3 grid of 100 m blocks with known
  Dynamic World class counts (contract ``habitat`` 5.0).
* ``pool_scenario_example.json``: one example of every key of the frozen
  scenario schema (explicit pools, fixed z, rain series, salinity, females,
  aquatic lots).

Run from the repo root::

    uv run --project mal-core python mal-core/src/mal_core/abm/tests/fixtures/make_pool_fixtures.py
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import xarray as xr

HERE = Path(__file__).resolve().parent
BLOCK_DEG = 0.0009
# Dynamic World class indices (TP §3): 0 water, 1 trees, 2 grass, 3 flooded
# vegetation, 4 crops, 5 shrub, 6 built, 7 bare, 8 snow/ice.
CLASS_NAMES = ["water", "trees", "grass", "flooded_vegetation", "crops",
               "shrub", "built", "bare", "snow_ice"]


def block_counts() -> np.ndarray:
    """(block_y, block_x, 9) uint8 counts; each block sums to <= 100."""
    arr = np.zeros((2, 3, 9), dtype=np.uint8)
    arr[0, 0, 2] = 100                      # pure grass (open)
    arr[0, 1, 0] = 100                      # pure water (permanent pool, f0 = 1)
    arr[0, 2, 4] = 60                       # crops 60 + built 40 (two random types)
    arr[0, 2, 6] = 40
    arr[1, 0, 1] = 100                      # pure trees: no pools
    arr[1, 1, 3] = 1                        # one flooded-vegetation pixel: f3 = 0.01
    arr[1, 1, 2] = 50                       # + grass 50, the rest is sea / no data
    arr[1, 2, 2] = 30                       # coastal block: 30 grass pixels, 70 sea
    assert (arr.sum(axis=2) <= 100).all()
    return arr


def write_artifact() -> Path:
    ix0 = math.floor(-0.2 / BLOCK_DEG)      # block index of the south-west corner
    iy0 = math.floor(5.7 / BLOCK_DEG)
    counts = block_counts()
    ds = xr.Dataset(
        {"class_count": (("block_y", "block_x", "class"), counts)},
        coords={"class": np.arange(9, dtype=np.int8)},
        attrs={
            "contract": "habitat",
            "contract_version": "5.0",
            "block_degrees": BLOCK_DEG,
            "origin_lon": ix0 * BLOCK_DEG,
            "origin_lat": iy0 * BLOCK_DEG,
            "origin_ix": ix0,
            "origin_iy": iy0,
            "year": 2024,
            "class_names": ",".join(CLASS_NAMES),
        },
    )
    out = HERE / "tiny_lc_class_fractions_100m.nc"
    ds.to_netcdf(out, format="NETCDF4", encoding={"class_count": {"dtype": "uint8", "zlib": True}})
    return out


def write_scenario_example() -> Path:
    spec = {
        "days": 10,
        "seed": 42,
        "replicas": 1,
        "seeds": [42],
        "pools": [
            {"id": 0, "x": 100.0, "y": 100.0, "area_m2": 3.8, "xi": 0.49, "type": "Open"},
            {"id": 1, "x": 160.0, "y": 100.0, "area_m2": 0.096, "xi": 0.0, "type": "Urban"},
        ],
        "z_fixed": 0.5,
        "rain_series_mm": [0.0, 10.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        "rain_sample": {"source": "paaijmans_nights", "n": 26},
        "salinity_psu": 0.0,
        "females": [{"x": 120.0, "y": 100.0, "state": "gravid"}],
        "aquatic": [{"pool_id": 1, "stage": "larva", "instar": 1, "count": 32}],
        "tolerances": {"survival_abs": 0.02},
        "_comment": "Example of the frozen scenario schema (DIP §2); every key is optional except those a case uses.",
    }
    out = HERE / "pool_scenario_example.json"
    out.write_text(json.dumps(spec, indent=2) + "\n")
    return out


if __name__ == "__main__":
    print(write_artifact())
    print(write_scenario_example())
