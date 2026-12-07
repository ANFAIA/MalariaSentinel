"""Arrangements of people and positions of the female (the inputs of one oracle run)."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .design import (AOI_SIDE_M, CLUSTER_MEAN_SIZE, CLUSTER_SIGMA_M, FEMALE_DISTANCE_MAX_M, WINDOW_M,
                     LayoutSpec, expected_people)

MARGIN_M = 150.0


def synthetic_people(spec: LayoutSpec) -> np.ndarray:
    """People of a synthetic layout: a Thomas-like cluster process plus uniform rest, inside a
    WINDOW_M square placed inside the AOI. Returns an (n, 2) array of metric positions."""
    rng = np.random.default_rng(spec.layout_seed)
    n = expected_people(spec.density_per_km2)
    x0 = rng.uniform(MARGIN_M, AOI_SIDE_M - WINDOW_M - MARGIN_M)
    y0 = rng.uniform(MARGIN_M, AOI_SIDE_M - WINDOW_M - MARGIN_M)
    n_cl = int(round(spec.clustering * n))
    pts = []
    if n_cl > 0:
        n_par = max(1, n_cl // CLUSTER_MEAN_SIZE)
        parents = np.column_stack([rng.uniform(x0, x0 + WINDOW_M, n_par), rng.uniform(y0, y0 + WINDOW_M, n_par)])
        which = rng.integers(0, n_par, n_cl)
        pts.append(parents[which] + rng.normal(0.0, CLUSTER_SIGMA_M, (n_cl, 2)))
    n_un = n - n_cl
    if n_un > 0:
        pts.append(np.column_stack([rng.uniform(x0, x0 + WINDOW_M, n_un), rng.uniform(y0, y0 + WINDOW_M, n_un)]))
    p = np.vstack(pts)
    return np.clip(p, MARGIN_M, AOI_SIDE_M - MARGIN_M)


def accra_people(host_static_nc: str | Path, seed: int) -> np.ndarray:
    """The Accra disposition: the people of ``host_static.nc`` (one count per 1 km cell of the
    synthetic AOI), placed uniformly inside their cell. Read-only on the file."""
    import xarray as xr

    with xr.open_dataset(host_static_nc) as ds:
        counts = np.asarray(ds["human"].values, dtype=float)
    rng = np.random.default_rng(seed)
    h, w = counts.shape
    pts = []
    for r in range(h):
        for c in range(w):
            n = int(round(counts[r, c]))
            if n <= 0:
                continue
            # row 0 is the NORTH row of the file; the engine's y grows with the row index
            # (cells_per_side_h); the arrangement is a disposition, not a map, so the
            # orientation only has to be the same for every Accra run.
            pts.append(np.column_stack([c * 1000.0 + rng.uniform(0, 1000.0, n),
                                        r * 1000.0 + rng.uniform(0, 1000.0, n)]))
    return np.clip(np.vstack(pts), MARGIN_M, AOI_SIDE_M - MARGIN_M)


def female_positions(people: np.ndarray, spec: LayoutSpec) -> np.ndarray:
    """``spec.positions`` positions of the female relative to the arrangement: a random person
    and an offset whose DISTANCE is stratified over [0, FEMALE_DISTANCE_MAX_M] (one stratum per
    position), at a uniform angle. Inside the AOI."""
    rng = np.random.default_rng(spec.layout_seed + 7919)
    m = spec.positions
    d = (rng.permutation(m) + rng.random(m)) / m * FEMALE_DISTANCE_MAX_M
    ang = rng.uniform(0.0, 2.0 * np.pi, m)
    anchor = people[rng.integers(0, len(people), m)]
    pos = anchor + np.column_stack([d * np.cos(ang), d * np.sin(ang)])
    return np.clip(pos, MARGIN_M, AOI_SIDE_M - MARGIN_M)
