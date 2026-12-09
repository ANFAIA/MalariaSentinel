"""Sampling design of the q package (plan individualization-calibracion-picaduras, section 6).

Two levels, both with registered, fixed seeds:

* the LAYOUT (a disposition of people): Latin hypercube over the log density of people
  (1 to ~25 000 per km^2, the maximum of the test AOI), the spatial clustering and the
  wind. One species per row of ``species`` (an independent hypercube per species);
* the POSITION of the female inside a layout: stratified over her distance to the
  arrangement (distance to a random person), K females per position.

PLAN-DEVIATION (minor): the plan asks for ONE hypercube over density, clustering,
position and wind. The position is stratified inside each layout instead, because one
engine run costs ~1.3 s of start-up and reads thousands of females at once; a position
per layout would make the sample ~20x more expensive for the same number of positions.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

import numpy as np

# -- registered seeds -----------------------------------------------------------------
# Disjoint blocks: the test partition uses a RESERVED block (decision 20) that no
# training or pilot run touches. A run seed is `block + index`.
SEED_TRAIN = 71_000_000
SEED_TEST_LHS = 72_000_000       # reserved: held-out LHS layouts
SEED_TEST_ACCRA = 73_000_000     # reserved: the Accra disposition
SEED_PILOT = 74_000_000          # pilot of the deviation between seeds (full model only)
SEED_AGGREGATE = 75_000_000      # approx-vs-oracle aggregate check
DESIGN_SEED = 20261207           # RNG of the hypercube and of the layouts

DENSITY_MAX_PER_KM2 = 25_000.0   # [M] maximum of the test AOI (plan section 6, point 4)
WINDOW_M = 1500.0                # side of the square holding a synthetic layout (2.25 km^2)
AOI_SIDE_M = 10_000.0
WIND_MAX_MS = 6.0                # largest wind scale: the AOI's own field peaks at ~6.3 m/s [M]
WIND_OFF_BELOW = 0.25            # u3 below this means no wind field at all
FEMALE_DISTANCE_MAX_M = 500.0    # distance from the female to the arrangement (m) [A]
CLUSTER_SIGMA_M = 50.0           # spread of a cluster of houses (m) [A]
CLUSTER_MEAN_SIZE = 8            # people per cluster [A]

SPECIES_ROWS = ("coluzzii", "gambiae_ss", "funestus", "arabiensis", "melas", "stephensi")


def latin_hypercube(n: int, d: int, rng: np.random.Generator) -> np.ndarray:
    """n points in [0, 1)^d, one per stratum of every axis, jittered inside the stratum."""
    out = np.empty((n, d))
    for j in range(d):
        out[:, j] = (rng.permutation(n) + rng.random(n)) / n
    return out


@dataclass(frozen=True)
class LayoutSpec:
    """One layout of the calibration design: partition, species, density, clustering and wind."""
    layout_id: str
    partition: str                 # train | test_lhs | test_accra
    species: str
    density_per_km2: float
    clustering: float              # fraction of the people living in clusters
    wind_max_ms: float             # 0 = no wind field
    layout_seed: int               # RNG of the people and of the positions
    run_seed: int                  # engine seed of the run (reserved block for test)
    kind: str = "synthetic"        # synthetic | accra
    positions: int = 24
    k: int = 30                    # females per position (K of the soft label)

    def to_dict(self) -> dict:
        """The layout as a plain dict, for the JSON design files."""
        return asdict(self)


def wind_from_unit(u: float) -> float:
    """Map a unit draw to a wind speed in m/s: zero below WIND_OFF_BELOW, linear up to WIND_MAX_MS."""
    return 0.0 if u < WIND_OFF_BELOW else WIND_MAX_MS * (u - WIND_OFF_BELOW) / (1.0 - WIND_OFF_BELOW)


def layouts_for(partition: str, n_per_group: int, groups: dict[str, tuple[str, ...]], seed_block: int,
                *, positions: int = 24, k: int = 30, design_seed: int = DESIGN_SEED) -> list[LayoutSpec]:
    """A hypercube of ``n_per_group`` layouts for each group of species rows. A group is a set of rows
    whose cascade has the SAME parameters (same ``cascade_params_hash``): the cascade does not read the
    host preference of a person-only arrangement, so its q is the same; the rows of a group take the
    layouts in turn ("una especie por fila")."""
    out: list[LayoutSpec] = []
    for gi, (gname, rows) in enumerate(sorted(groups.items())):
        rng = np.random.default_rng([design_seed, hash_name(partition), gi])
        pts = latin_hypercube(n_per_group, 3, rng)
        for i, (u_den, u_clu, u_win) in enumerate(pts):
            idx = gi * n_per_group + i
            sp = rows[i % len(rows)]
            out.append(LayoutSpec(
                layout_id=f"{partition}-{gname}-{i:04d}", partition=partition, species=sp,
                density_per_km2=float(DENSITY_MAX_PER_KM2 ** u_den),
                clustering=float(u_clu), wind_max_ms=float(wind_from_unit(u_win)),
                layout_seed=int(rng.integers(1, 2**31 - 1)), run_seed=seed_block + idx,
                positions=positions, k=k))
    return out


def accra_layouts(groups: dict[str, tuple[str, ...]], wind_levels_ms: tuple[float, ...], seeds_per_level: int,
                  *, positions: int = 40, k: int = 30) -> list[LayoutSpec]:
    """The Accra disposition (people of ``host_static`` of the AOI), reserved seeds."""
    out: list[LayoutSpec] = []
    idx = 0
    for gname, rows in sorted(groups.items()):
        for wi, wind in enumerate(wind_levels_ms):
            for s in range(seeds_per_level):
                out.append(LayoutSpec(
                    layout_id=f"test_accra-{gname}-w{wi}-s{s}", partition="test_accra",
                    species=rows[(wi * seeds_per_level + s) % len(rows)],
                    density_per_km2=float("nan"), clustering=float("nan"), wind_max_ms=float(wind),
                    layout_seed=DESIGN_SEED + 17 + s, run_seed=SEED_TEST_ACCRA + idx, kind="accra",
                    positions=positions, k=k))
                idx += 1
    return out


def hash_name(name: str) -> int:
    """Stable small integer of a string (Python's hash() is salted)."""
    h = 0
    for ch in name:
        h = (h * 131 + ord(ch)) % (2**31 - 1)
    return h


def expected_people(density_per_km2: float, window_m: float = WINDOW_M) -> int:
    """Expected number of people in a square window of side window_m at the given density (at least 2)."""
    return max(2, int(round(density_per_km2 * (window_m / 1000.0) ** 2)))


def km2(window_m: float = WINDOW_M) -> float:
    """Area in km2 of a square window of side window_m."""
    return (window_m / 1000.0) ** 2


def log10_density(d: float) -> float:
    """Base-10 logarithm of a density, floored at 1e-9 to avoid the logarithm of zero."""
    return math.log10(max(d, 1e-9))
