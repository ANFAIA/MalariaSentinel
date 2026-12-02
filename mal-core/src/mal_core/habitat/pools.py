"""Python mirror of the individual-pool registry (plan charcas-individuales, DIP section 2).

Reference implementation of the numeric conventions the C++ engine follows
(``ABM/src/pool_registry.cpp``, ``ABM/include/mal_abm_fast/prng.hpp``), used by the
calibration scripts (E22, E24) and, in W2, by the C++/Python parity test:

* ``mix64(seed, ix, iy, type, j)``: ``st = seed``; for ``v`` in
  ``(uint32)ix, (uint32)iy, type, j``: ``st ^= v; st = splitmix64(st)`` (advance by
  the golden gamma and RETURN the mixed output, which becomes the new ``st``).
  (Corrected definition: the W0 text discarded the output.)
* uniforms: ``u = ((splitmix64(st) >> 11) + 0.5) / 2**53``, open in (0, 1).
* ``n ~ Poisson(N0 * a_b * f)`` by Knuth's multiplicative method with the reserved
  index ``j = 0xFFFFFFFF`` (``L = exp(-lambda)``, ``p *= u`` until ``p <= L``).
* pool ``j`` of a block takes ``u1..u4``: position ``(u1, u2)`` inside the block,
  ``q = u3``, ``eps = Phi^-1(u4)``.
* area: truncated lognormal by inverse CDF of ``q``; ``Z_A = Phi^-1(q)``;
  ``Y = rho_c Z_A + sqrt(1 - rho_c^2) eps``; ``xi = 1 - Phi(Y)``.
* permanent pools (``Surface`` from class 0, ``Wetland`` from class 3): one pool
  with ``j = 0``, position from ``u1, u2``, area ``f * a_b`` and ``xi = 0``.
* ids: ascending ``(iy, ix, type, j)``.

Everything is vectorised with numpy (uint64 wrap-around arithmetic). ``Phi^-1`` is
``scipy.special.ndtri`` (the engine uses Acklam + Halley, abs. error <= 1e-12).

No model constant is defined here: :meth:`PoolParams.from_yaml` reads them from
``mal-core/config/model_constants.yaml``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml
from scipy.special import ndtr, ndtri

__all__ = [
    "PoolParams",
    "PoolTable",
    "PoolType",
    "block_area_km2",
    "compare_pool_tables",
    "dry_streaks",
    "generate_from_artifact",
    "generate_pools",
    "load_artifact",
    "mix64",
    "open_unit",
    "poisson_knuth",
    "simulate_z",
    "splitmix64_stream",
    "to_local_m",
    "update_z",
    "wet_days",
    "wet_state",
]

_GOLDEN = np.uint64(0x9E3779B97F4A7C15)
_M1 = np.uint64(0xBF58476D1CE4E5B9)
_M2 = np.uint64(0x94D049BB133111EB)
_TWO53 = float(1 << 53)
J_POISSON = 0xFFFFFFFF
DEFAULT_YAML = Path(__file__).resolve().parents[3] / "config" / "model_constants.yaml"

# Dynamic World class indices (TP section 3).
_C_WATER, _C_GRASS, _C_FLOODED, _C_CROPS, _C_SHRUB, _C_BUILT, _C_BARE = 0, 2, 3, 4, 5, 6, 7
M_PER_DEG_LON_EQ = 111_320.0
M_PER_DEG_LAT = 110_574.0
KM_PER_DEG_LON_EQ = 111.32
KM_PER_DEG_LAT = 110.574


class PoolType:
    """Integer codes of ``PoolType`` (``pool_interfaces.hpp``)."""

    OPEN, CROP, URBAN, SURFACE, WETLAND = 0, 1, 2, 3, 4
    NAMES = ("Open", "Crop", "Urban", "Surface", "Wetland")


@dataclass(frozen=True)
class PoolParams:
    """The ``pools`` and ``pluvial`` keys of ``model_constants.yaml`` used by the registry."""

    n0_per_km2: float
    area_ln_mu: float
    area_ln_sigma: float
    area_min_m2: float
    area_max_m2: float
    area_xi_correlation: float
    block_degrees: float
    water_block_min_fraction: float
    shoreline_width_m: float
    rain_scale_mm: float
    dry_memory_days: float
    delta_days: float
    cold_start_z: float

    @classmethod
    def from_yaml(cls, path: Path | str | None = None) -> PoolParams:
        """Read the `pools` and `pluvial` sections of the model constants (default file if no path)."""
        cfg = yaml.safe_load(Path(path or DEFAULT_YAML).read_text())
        pools, pluvial = cfg["pools"], cfg["pluvial"]
        return cls(
            n0_per_km2=float(pools["n0_per_km2"]), area_ln_mu=float(pools["area_ln_mu"]),
            area_ln_sigma=float(pools["area_ln_sigma"]), area_min_m2=float(pools["area_min_m2"]),
            area_max_m2=float(pools["area_max_m2"]), area_xi_correlation=float(pools["area_xi_correlation"]),
            block_degrees=float(pools["block_degrees"]),
            water_block_min_fraction=float(pools["water_block_min_fraction"]),
            shoreline_width_m=float(pools["shoreline_width_m"]),
            rain_scale_mm=float(pluvial["rain_scale_mm"]), dry_memory_days=float(pluvial["dry_memory_days"]),
            delta_days=float(pluvial["delta_days"]), cold_start_z=float(pluvial["cold_start_z"]),
        )


# --------------------------------------------------------------------------- PRNG


def _u64(x) -> np.ndarray:
    return np.atleast_1d(np.asarray(x)).astype(np.uint64, copy=True)


def _mix_output(state: np.ndarray) -> np.ndarray:
    z = state.copy()
    z = (z ^ (z >> np.uint64(30))) * _M1
    z = (z ^ (z >> np.uint64(27))) * _M2
    return z ^ (z >> np.uint64(31))


def splitmix64_stream(state) -> tuple[np.ndarray, np.ndarray]:
    """One ``splitmix64`` step: returns ``(output, new_state)`` (arrays of uint64)."""
    with np.errstate(over="ignore"):
        st = _u64(state) + _GOLDEN
        return _mix_output(st), st


def mix64(seed, ix, iy, ptype, j) -> np.ndarray:
    """Per-pool seed (DIP section 2); broadcasts over its arguments. Returns uint64 array."""
    seed_a = _u64(seed)
    ix_a = np.atleast_1d(np.asarray(ix, dtype=np.int64)).astype(np.int32).view(np.uint32).astype(np.uint64)
    iy_a = np.atleast_1d(np.asarray(iy, dtype=np.int64)).astype(np.int32).view(np.uint32).astype(np.uint64)
    t_a = _u64(ptype)
    j_a = _u64(j)
    st = np.broadcast_arrays(seed_a, ix_a, iy_a, t_a, j_a)[0].copy()
    with np.errstate(over="ignore"):
        for v in (ix_a, iy_a, t_a, j_a):
            st = _mix_output((st ^ v) + _GOLDEN)     # splitmix64 returns the mixed output: it becomes the new st
    return st


def open_unit(state) -> tuple[np.ndarray, np.ndarray]:
    """Uniform in (0, 1) open from the state; returns ``(u, new_state)``."""
    out, st = splitmix64_stream(state)
    return ((out >> np.uint64(11)).astype(np.float64) + 0.5) / _TWO53, st


def poisson_knuth(lam: np.ndarray, state: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Knuth's multiplicative Poisson sampler, one stream (``state``) per element."""
    lam = np.atleast_1d(np.asarray(lam, dtype=np.float64))
    state = _u64(state).copy()
    limit = np.exp(-lam)
    p = np.ones_like(lam)
    k = np.zeros(lam.shape, dtype=np.int64)
    active = np.ones(lam.shape, dtype=bool)
    while active.any():
        u, st = open_unit(state[active])
        state[active] = st
        p[active] *= u
        done = p[active] <= limit[active]
        idx = np.flatnonzero(active)
        k[idx[~done]] += 1
        active[idx[done]] = False
    return k, state


# --------------------------------------------------------------------------- geometry


def block_area_km2(iy, block_degrees: float) -> np.ndarray:
    """Area of the block with latitude index ``iy`` (km2), at the latitude of its centre."""
    lat_c = (np.asarray(iy, dtype=np.float64) + 0.5) * block_degrees
    return (block_degrees * KM_PER_DEG_LON_EQ * np.cos(np.radians(lat_c))) * (block_degrees * KM_PER_DEG_LAT)


def to_local_m(lon, lat, lon0: float, lat0: float) -> tuple[np.ndarray, np.ndarray]:
    """Local metres relative to the AOI origin (DIP section 2)."""
    x = (np.asarray(lon) - lon0) * M_PER_DEG_LON_EQ * math.cos(math.radians(lat0))
    y = (np.asarray(lat) - lat0) * M_PER_DEG_LAT
    return x, y


# --------------------------------------------------------------------------- registry


@dataclass
class PoolTable:
    """Flat arrays of the pools of one registry, ordered by ``(iy, ix, type, j)``."""

    id: np.ndarray
    ix: np.ndarray
    iy: np.ndarray
    type: np.ndarray
    j: np.ndarray
    lon: np.ndarray
    lat: np.ndarray
    x: np.ndarray
    y: np.ndarray
    area_m2: np.ndarray
    xi: np.ndarray

    def __len__(self) -> int:
        return int(self.id.size)


def _truncated_area(q: np.ndarray, p: PoolParams) -> np.ndarray:
    lo = ndtr((math.log(p.area_min_m2) - p.area_ln_mu) / p.area_ln_sigma)
    hi = ndtr((math.log(p.area_max_m2) - p.area_ln_mu) / p.area_ln_sigma)
    return np.exp(p.area_ln_mu + p.area_ln_sigma * ndtri(lo + q * (hi - lo)))


def shoreline_m(n_wet: np.ndarray, dry_neighbours: np.ndarray, side_m: np.ndarray) -> np.ndarray:
    """Estimated shore length (m) per block; mirrors ``pool_math::shoreline_m``."""
    n_wet = np.asarray(n_wet)
    mixed = np.minimum(side_m, 4.0 * (side_m / 10.0) * np.sqrt(np.maximum(np.minimum(n_wet, 100 - n_wet), 0)))
    return np.where(n_wet <= 0, 0.0, np.where(n_wet >= 100, side_m * dry_neighbours, mixed))


def _dry_land_neighbours(counts: np.ndarray) -> np.ndarray:
    """Number of 4-neighbours that are land without water (all-zero blocks and the outside do not count)."""
    dry = (counts.sum(axis=2) > 0) & (counts[:, :, _C_WATER] + counts[:, :, _C_FLOODED] == 0)
    pad = np.pad(dry.astype(np.int64), 1)
    return pad[:-2, 1:-1] + pad[2:, 1:-1] + pad[1:-1, :-2] + pad[1:-1, 2:]


def xi_from_q(q: np.ndarray, eps: np.ndarray, rho_c: float) -> np.ndarray:
    """Threshold ``xi = 1 - Phi(rho_c * Phi^-1(q) + sqrt(1 - rho_c^2) * eps)`` (computed as ``Phi(-Y)``)."""
    y = rho_c * ndtri(q) + math.sqrt(max(0.0, 1.0 - rho_c * rho_c)) * eps
    return ndtr(-y)


def generate_pools(counts: np.ndarray, ix0: int, iy0: int, *, seed: int, params: PoolParams,
                   origin: tuple[float, float] = (0.0, 0.0), rho_c: float | None = None) -> PoolTable:
    """Generate the pools of a grid of 100 m blocks.

    ``counts`` is ``(n_y, n_x, 9)`` Dynamic World pixel counts (0-100) per block;
    block ``(by, bx)`` has geographic index ``(ix0 + bx, iy0 + by)``. ``origin`` is the
    ``(lon0, lat0)`` of the local metric frame. ``rho_c`` overrides the configured
    size-threshold correlation (E24 step 2).
    """
    counts = np.asarray(counts)
    n_y, n_x, n_cls = counts.shape
    if n_cls != 9:
        raise ValueError("counts must have 9 class planes")
    if (counts.sum(axis=2) > 100).any():
        raise ValueError("class counts of a block sum to more than 100")
    rho = params.area_xi_correlation if rho_c is None else float(rho_c)
    by, bx = np.divmod(np.arange(n_y * n_x), n_x)
    ix_b = (ix0 + bx).astype(np.int64)
    iy_b = (iy0 + by).astype(np.int64)
    c = counts.reshape(-1, 9).astype(np.float64) / 100.0
    a_b = block_area_km2(iy_b, params.block_degrees)
    frac = {PoolType.OPEN: c[:, _C_GRASS] + c[:, _C_SHRUB] + c[:, _C_BARE],
            PoolType.CROP: c[:, _C_CROPS], PoolType.URBAN: c[:, _C_BUILT]}

    parts: list[dict[str, np.ndarray]] = []
    for ptype, f in frac.items():
        lam = params.n0_per_km2 * a_b * f
        n, _ = poisson_knuth(lam, mix64(seed, ix_b, iy_b, ptype, J_POISSON))
        total = int(n.sum())
        if total == 0:
            continue
        blk = np.repeat(np.arange(n.size), n)
        j = np.arange(total) - np.repeat(np.cumsum(n) - n, n)
        st = mix64(seed, ix_b[blk], iy_b[blk], ptype, j)
        u1, st = open_unit(st)
        u2, st = open_unit(st)
        u3, st = open_unit(st)
        u4, st = open_unit(st)
        parts.append({
            "ix": ix_b[blk], "iy": iy_b[blk], "type": np.full(total, ptype, dtype=np.int64), "j": j,
            "lon": (ix_b[blk] + u1) * params.block_degrees, "lat": (iy_b[blk] + u2) * params.block_degrees,
            "area_m2": _truncated_area(u3, params), "xi": xi_from_q(u3, ndtri(u4), rho),
        })
    # Permanent water: habitat is the shore strip, shared between the two classes by pixel count.
    n_wet = (counts[:, :, _C_WATER] + counts[:, :, _C_FLOODED]).reshape(-1)
    strip = shoreline_m(n_wet, _dry_land_neighbours(counts).reshape(-1),
                        np.sqrt(a_b * 1.0e6)) * params.shoreline_width_m
    for ptype, cls in ((PoolType.SURFACE, _C_WATER), (PoolType.WETLAND, _C_FLOODED)):
        sel = np.flatnonzero((c[:, cls] >= params.water_block_min_fraction - 1e-12) & (strip > 0))
        if sel.size == 0:
            continue
        st = mix64(seed, ix_b[sel], iy_b[sel], ptype, 0)
        u1, st = open_unit(st)
        u2, st = open_unit(st)
        parts.append({
            "ix": ix_b[sel], "iy": iy_b[sel], "type": np.full(sel.size, ptype, dtype=np.int64),
            "j": np.zeros(sel.size, dtype=np.int64),
            "lon": (ix_b[sel] + u1) * params.block_degrees, "lat": (iy_b[sel] + u2) * params.block_degrees,
            "area_m2": strip[sel] * c[sel, cls] * 100.0 / n_wet[sel], "xi": np.zeros(sel.size),
        })
    if not parts:
        empty = np.empty(0)
        return PoolTable(*(empty.astype(np.int64) for _ in range(5)), *(empty for _ in range(6)))
    cat = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}
    order = np.lexsort((cat["j"], cat["type"], cat["ix"], cat["iy"]))     # last key is primary: iy, ix, type, j
    cat = {k: v[order] for k, v in cat.items()}
    x, y = to_local_m(cat["lon"], cat["lat"], *origin)
    return PoolTable(id=np.arange(order.size, dtype=np.int64), ix=cat["ix"], iy=cat["iy"], type=cat["type"],
                     j=cat["j"], lon=cat["lon"], lat=cat["lat"], x=x, y=y, area_m2=cat["area_m2"], xi=cat["xi"])


def load_artifact(path: Path | str) -> tuple[np.ndarray, int, int, dict]:
    """Read a ``<aoi>_lc_class_fractions_100m.nc``: ``(counts, origin_ix, origin_iy, attrs)``."""
    import xarray as xr

    with xr.open_dataset(path) as ds:
        counts = ds["class_count"].values.astype(np.int64)
        attrs = dict(ds.attrs)
    return counts, int(attrs["origin_ix"]), int(attrs["origin_iy"]), attrs


def generate_from_artifact(path: Path | str, *, seed: int, params: PoolParams,
                           origin: tuple[float, float] | None = None, rho_c: float | None = None) -> PoolTable:
    """Pools of an artifact; the metric origin defaults to the artifact's ``origin_lon/lat``."""
    counts, ix0, iy0, attrs = load_artifact(path)
    if origin is None:
        origin = (float(attrs.get("origin_lon", 0.0)), float(attrs.get("origin_lat", 0.0)))
    return generate_pools(counts, ix0, iy0, seed=seed, params=params, origin=origin, rho_c=rho_c)


def compare_pool_tables(a: PoolTable, b: PoolTable, rtol: float = 1e-6, n: int | None = None) -> dict:
    """C++/Python parity comparison (W2 gate): ids and type equal; x, y, area, xi within ``rtol``.

    ``a`` is the mirror, ``b`` the table read from ``pools_dump`` (same fields). With ``n`` only
    the first ``n`` pools are compared. Returns ``{"ok", "n", "id_type_equal", "max_rel_diff"}``.
    """
    na = len(a) if n is None else min(n, len(a))
    nb = len(b) if n is None else min(n, len(b))
    if na != nb:
        return {"ok": False, "n": min(na, nb), "id_type_equal": False, "max_rel_diff": math.inf}
    sl = slice(0, na)
    same = bool(np.array_equal(a.id[sl], b.id[sl]) and np.array_equal(a.type[sl], b.type[sl]))
    worst = 0.0
    for name in ("x", "y", "area_m2", "xi"):
        va, vb = getattr(a, name)[sl], getattr(b, name)[sl]
        denom = np.maximum(np.abs(va), np.abs(vb))
        rel = np.where(denom > 0, np.abs(va - vb) / np.where(denom > 0, denom, 1.0), 0.0)
        worst = max(worst, float(rel.max()) if rel.size else 0.0)
    return {"ok": same and worst <= rtol, "n": na, "id_type_equal": same, "max_rel_diff": worst}


# --------------------------------------------------------------------------- water state


def update_z(z_prev, rain_mm, params: PoolParams, rain_scale_mm: float | None = None,
             dry_memory_days: float | None = None):
    """One step of the cell moisture index ``z`` (same recursion as ``habitat_availability.hpp``)."""
    rho = params.rain_scale_mm if rain_scale_mm is None else rain_scale_mm
    tau = params.dry_memory_days if dry_memory_days is None else dry_memory_days
    z_dry = np.asarray(z_prev, dtype=np.float64) * math.exp(-params.delta_days / tau)
    return np.clip(z_dry + (1.0 - z_dry) * (1.0 - np.exp(-np.asarray(rain_mm, dtype=np.float64) / rho)), 0.0, 1.0)


def simulate_z(rain_mm: np.ndarray, params: PoolParams, rain_scale_mm: float | None = None,
               dry_memory_days: float | None = None, z0: float | None = None) -> np.ndarray:
    """``z`` after each day of a rain series, starting from ``z0`` (default ``cold_start_z``)."""
    z = params.cold_start_z if z0 is None else z0
    rain = np.asarray(rain_mm, dtype=np.float64)
    out = np.empty(rain.size)
    for t in range(rain.size):
        z = float(update_z(z, rain[t], params, rain_scale_mm, dry_memory_days))
        out[t] = z
    return out


def wet_state(xi: np.ndarray, z: float | np.ndarray) -> np.ndarray:
    """A pool has water when ``z >= xi`` (permanent pools, ``xi = 0``, always)."""
    return np.asarray(z) >= np.asarray(xi)


def wet_days(xi: np.ndarray, z_series: np.ndarray) -> np.ndarray:
    """Number of days of ``z_series`` with ``z >= xi`` for each pool (exact, sort-based)."""
    zs = np.sort(np.asarray(z_series, dtype=np.float64))
    return zs.size - np.searchsorted(zs, np.asarray(xi, dtype=np.float64), side="left")


def dry_streaks(wet: np.ndarray) -> np.ndarray:
    """Dry-day run length at the end of each day, ``wet`` is ``(n_pools, n_days)`` boolean."""
    streak = np.zeros(wet.shape, dtype=np.int64)
    run = np.zeros(wet.shape[0], dtype=np.int64)
    for t in range(wet.shape[1]):
        run = np.where(wet[:, t], 0, run + 1)
        streak[:, t] = run
    return streak
