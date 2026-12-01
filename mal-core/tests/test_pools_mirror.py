"""Tests of the Python pool mirror mal_core.habitat.pools (DIP section 2 / section 4 package A).

The C++/Python parity (10^4 pools against ``pools_dump``, W2 gate) needs the
built executable ``abm/build/src/pools_dump`` and is skipped without it.
"""
from __future__ import annotations

import io
import math
import subprocess
from pathlib import Path

import numpy as np
import pytest
from mal_core.habitat import pools as P
from scipy.special import ndtri
from scipy.stats import kstest, spearmanr

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "mal-core" / "src" / "mal_core" / "abm" / "tests" / "fixtures" / "tiny_lc_class_fractions_100m.nc"
M64 = (1 << 64) - 1
POOLS_DUMP = ROOT / "mal-core" / "src" / "mal_core" / "abm" / "build" / "src" / "pools_dump"


@pytest.fixture(scope="module")
def params() -> P.PoolParams:
    return P.PoolParams.from_yaml()


# ---- independent scalar reference (pure Python ints) ------------------------------------------


def _sm_next(state: int) -> tuple[int, int]:
    state = (state + 0x9E3779B97F4A7C15) & M64
    z = state
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & M64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & M64
    return z ^ (z >> 31), state


def _mix64(seed: int, ix: int, iy: int, t: int, j: int) -> int:
    st = seed
    for v in (ix & 0xFFFFFFFF, iy & 0xFFFFFFFF, t, j):
        out, _ = _sm_next(st ^ v)
        st = out
    return st


def _u(st: int) -> tuple[float, int]:
    out, st = _sm_next(st)
    return ((out >> 11) + 0.5) / 2 ** 53, st


def _poisson(lam: float, st: int) -> int:
    limit, p, k = math.exp(-lam), 1.0, 0
    while True:
        u, st = _u(st)
        p *= u
        if p <= limit:
            return k
        k += 1


# ---- PRNG vectors -------------------------------------------------------------------------------


def test_splitmix64_published_vectors():
    st = np.uint64(1234567)
    got = []
    for _ in range(5):
        out, st = P.splitmix64_stream(st)
        got.append(int(out[0]))
    assert got == [6457827717110365317, 3203168211198807973, 9817491932198370423,
                   4593380528125082431, 16408922859458223821]


def test_mix64_reference_vectors_corrected_definition():
    assert int(P.mix64(12345, 3, -4, 2, 7)[0]) == 14406282963011924096
    assert int(P.mix64(1, 0, 0, 0, 0xFFFFFFFF)[0]) == 3393717729554930782
    assert _mix64(12345, 3, -4, 2, 7) == 14406282963011924096


def test_open_unit_reference_and_open_interval():
    st = P.mix64(12345, 3, -4, 2, 7)
    expect = [0.4672991698465005, 0.86190066998094128, 0.92121882703098712, 0.72948871146951011]
    for e in expect:
        u, st = P.open_unit(st)
        assert abs(float(u[0]) - e) < 1e-15
        assert 0.0 < u[0] < 1.0


def test_mix64_distinct_streams():
    ix, iy = np.meshgrid(np.arange(-150, 150), np.arange(0, 300))
    seeds = P.mix64(7, ix.ravel(), iy.ravel(), 0, 3)
    assert np.unique(seeds).size == seeds.size                       # no collisions on 9e4 keys
    assert P.mix64(7, 1, 2, 0, 0)[0] != P.mix64(7, 2, 1, 0, 0)[0]


def test_ndtri_inverse_property():
    q = np.array([1e-12, 1e-6, 0.3, 0.5, 0.9, 1 - 1e-12])
    from scipy.special import ndtr
    assert np.abs(ndtr(ndtri(q)) - q).max() < 1e-12


def test_poisson_knuth_moments_and_scalar_agreement():
    for lam in (1.0, 8.0):
        st = P.mix64(99, np.arange(100_000), 0, 0, P.J_POISSON)
        n, _ = P.poisson_knuth(np.full(st.size, lam), st)
        se = math.sqrt(lam / n.size)
        assert abs(n.mean() - lam) < 3 * se
        assert abs(n.var(ddof=1) - lam) < 3 * lam * math.sqrt(2.0 / n.size) * 2
    for ix in range(5):
        st = int(P.mix64(5, ix, 1, 0, P.J_POISSON)[0])
        got, _ = P.poisson_knuth(np.array([6.5]), np.array([st], dtype=np.uint64))
        assert int(got[0]) == _poisson(6.5, st)


# ---- registry on the fixture ----------------------------------------------------------------------


def test_fixture_registry_matches_scalar_reference(params):
    counts, ix0, iy0, _ = P.load_artifact(FIXTURE)
    seed = 4242
    tab = P.generate_pools(counts, ix0, iy0, seed=seed, params=params)
    rows = []
    n_y, n_x, _ = counts.shape
    for by in range(n_y):
        for bx in range(n_x):
            ix, iy = ix0 + bx, iy0 + by
            c = counts[by, bx] / 100.0
            a_b = (params.block_degrees * 111.32 * math.cos(math.radians((iy + 0.5) * params.block_degrees))) \
                * (params.block_degrees * 110.574)
            fr = {0: c[2] + c[5] + c[7], 1: c[4], 2: c[6]}
            for t, f in fr.items():
                n = _poisson(params.n0_per_km2 * a_b * f, _mix64(seed, ix, iy, t, 0xFFFFFFFF))
                for j in range(n):
                    st = _mix64(seed, ix, iy, t, j)
                    u1, st = _u(st); u2, st = _u(st); u3, st = _u(st); u4, st = _u(st)
                    lo = 0.5 * math.erfc(-((math.log(params.area_min_m2) - params.area_ln_mu) / params.area_ln_sigma) / math.sqrt(2))
                    hi = 0.5 * math.erfc(-((math.log(params.area_max_m2) - params.area_ln_mu) / params.area_ln_sigma) / math.sqrt(2))
                    area = math.exp(params.area_ln_mu + params.area_ln_sigma * float(ndtri(lo + u3 * (hi - lo))))
                    y = 0.9 * float(ndtri(u3)) + math.sqrt(1 - 0.81) * float(ndtri(u4))
                    xi = 0.5 * math.erfc(y / math.sqrt(2))
                    rows.append((iy, ix, t, j, (ix + u1) * params.block_degrees, (iy + u2) * params.block_degrees, area, xi))
            n_wet = int(counts[by, bx, 0] + counts[by, bx, 3])
            dry = sum(
                1 for y2, x2 in ((by - 1, bx), (by + 1, bx), (by, bx - 1), (by, bx + 1))
                if 0 <= y2 < n_y and 0 <= x2 < n_x
                and counts[y2, x2].sum() > 0 and counts[y2, x2, 0] + counts[y2, x2, 3] == 0
            )
            side = math.sqrt(a_b * 1e6)
            if n_wet >= 100:
                shore = side * dry
            else:
                shore = min(side, 0.4 * side * math.sqrt(min(n_wet, 100 - n_wet)))
            for t, cls in ((3, 0), (4, 3)):
                if c[cls] >= 0.01 and shore > 0:
                    st = _mix64(seed, ix, iy, t, 0)
                    u1, st = _u(st); u2, st = _u(st)
                    rows.append((iy, ix, t, 0, (ix + u1) * params.block_degrees, (iy + u2) * params.block_degrees,
                                 shore * params.shoreline_width_m * c[cls] * 100.0 / n_wet, 0.0))
    rows.sort(key=lambda r: r[:4])
    assert len(tab) == len(rows)
    assert np.array_equal(tab.type, [r[2] for r in rows])
    assert np.array_equal(tab.iy, [r[0] for r in rows]) and np.array_equal(tab.ix, [r[1] for r in rows])
    np.testing.assert_allclose(tab.lon, [r[4] for r in rows], rtol=1e-12)
    np.testing.assert_allclose(tab.lat, [r[5] for r in rows], rtol=1e-12)
    np.testing.assert_allclose(tab.area_m2, [r[6] for r in rows], rtol=1e-10)
    np.testing.assert_allclose(tab.xi, [r[7] for r in rows], rtol=1e-9, atol=1e-12)


def test_fixture_structural_counts(params):
    """Blocks with known class counts: pure trees give no pools, water/wetland give permanent pools."""
    counts, ix0, iy0, _ = P.load_artifact(FIXTURE)
    tab = P.generate_pools(counts, ix0, iy0, seed=1, params=params)
    in_block = lambda bx, by: (tab.ix == ix0 + bx) & (tab.iy == iy0 + by)
    assert not in_block(0, 1).any()                                        # 100 trees
    water = in_block(1, 0) & (tab.type == P.PoolType.SURFACE)
    assert water.sum() == 1 and tab.xi[water][0] == 0.0
    a_b = float(P.block_area_km2(iy0, params.block_degrees))
    # Full water block: the habitat is one shore strip per dry-land neighbour.
    dry = sum(1 for bx, by in ((0, 0), (2, 0), (1, 1))
              if counts[by, bx].sum() > 0 and counts[by, bx, 0] + counts[by, bx, 3] == 0)
    assert abs(tab.area_m2[water][0] - dry * math.sqrt(a_b * 1e6) * params.shoreline_width_m) < 1e-6
    assert (in_block(0, 0) & (tab.type != P.PoolType.OPEN)).sum() == 0     # pure grass: open only
    wet = in_block(1, 1) & (tab.type == P.PoolType.WETLAND)
    # One wet pixel: the perimeter of a 10 m square (0.4 block sides).
    side = math.sqrt(float(P.block_area_km2(iy0 + 1, params.block_degrees)) * 1e6)
    assert wet.sum() == 1 and abs(tab.area_m2[wet][0] - 0.4 * side * params.shoreline_width_m) < 1e-6
    assert np.array_equal(tab.id, np.arange(len(tab)))
    order = np.lexsort((tab.j, tab.type, tab.ix, tab.iy))
    assert np.array_equal(order, np.arange(len(tab)))                      # ids ascend by (iy, ix, type, j)


def test_registry_is_invariant_to_grid_extent(params):
    full = np.zeros((6, 6, 9), dtype=np.int64)
    full[..., 2] = 100
    a = P.generate_pools(full, 100, -50, seed=3, params=params)
    sub = P.generate_pools(full[2:5, 1:4], 101, -48, seed=3, params=params)     # overlapping window
    key = lambda t: sorted(zip(t.iy.tolist(), t.ix.tolist(), t.j.tolist(), np.round(t.area_m2, 9).tolist()))
    in_sub = (a.ix >= 101) & (a.ix < 104) & (a.iy >= -48) & (a.iy < -45)
    expect = sorted(zip(a.iy[in_sub].tolist(), a.ix[in_sub].tolist(), a.j[in_sub].tolist(), np.round(a.area_m2[in_sub], 9).tolist()))
    assert key(sub) == expect


# ---- distributions ----------------------------------------------------------------------------------


def test_area_truncated_and_median(params):
    c = np.zeros((120, 120, 9), dtype=np.int64)
    c[..., 2] = 100
    t = P.generate_pools(c, 0, 0, seed=11, params=params)
    assert len(t) > 1e5
    assert t.area_m2.min() >= params.area_min_m2 and t.area_m2.max() <= params.area_max_m2
    from scipy.special import ndtr
    lo = ndtr((math.log(params.area_min_m2) - params.area_ln_mu) / params.area_ln_sigma)
    hi = ndtr((math.log(params.area_max_m2) - params.area_ln_mu) / params.area_ln_sigma)
    median = math.exp(params.area_ln_mu + params.area_ln_sigma * float(ndtri(lo + 0.5 * (hi - lo))))
    assert abs(np.median(t.area_m2) / median - 1.0) < 0.05
    assert kstest(t.xi, "uniform").pvalue > 0.01


@pytest.mark.parametrize("rho_c", [0.0, 0.9, 1.0])
def test_rank_correlation_area_xi(params, rho_c):
    c = np.zeros((90, 90, 9), dtype=np.int64)
    c[..., 2] = 100
    t = P.generate_pools(c, 0, 0, seed=5, params=params, rho_c=rho_c)
    expect = -(6.0 / math.pi) * math.asin(rho_c / 2.0)
    if rho_c == 1.0:
        expect = -1.0
    got = spearmanr(t.area_m2, t.xi).statistic
    assert abs(got - expect) < (1e-6 if rho_c == 1.0 else 0.02)


def test_100k_pools_are_fast(params):
    import time
    c = np.zeros((130, 130, 9), dtype=np.int64)
    c[..., 7] = 100
    t0 = time.time()
    t = P.generate_pools(c, 0, 0, seed=2, params=params)
    assert len(t) > 1e5 and time.time() - t0 < 10.0


# ---- water state ------------------------------------------------------------------------------------


def test_z_recursion_and_fraction_wet_equals_z(params):
    z = P.update_z(0.0, 10.0, params)                                # 10 mm on a dry cell, rho 2.5
    assert abs(float(z) - (1 - math.exp(-4.0))) < 1e-12
    series = P.simulate_z(np.array([10.0, 0, 0, 0]), params)
    assert abs(series[1] - series[0] * math.exp(-1 / params.dry_memory_days)) < 1e-12
    c = np.zeros((90, 90, 9), dtype=np.int64)
    c[..., 2] = 100
    t = P.generate_pools(c, 0, 0, seed=6, params=params)
    for zval in (0.2, 0.5, 0.8):
        assert abs(P.wet_state(t.xi, zval).mean() - zval) < 0.02


def test_wet_days_matches_brute_force(params):
    rng = np.random.default_rng(0)
    zs = P.simulate_z(rng.exponential(3.0, 200) * (rng.random(200) < 0.3), params)
    xi = rng.random(50)
    brute = (zs[None, :] >= xi[:, None]).sum(axis=1)
    assert np.array_equal(P.wet_days(xi, zs), brute)


def test_compare_pool_tables(params):
    counts, ix0, iy0, _ = P.load_artifact(FIXTURE)
    a = P.generate_pools(counts, ix0, iy0, seed=9, params=params)
    b = P.generate_pools(counts, ix0, iy0, seed=9, params=params)
    assert P.compare_pool_tables(a, b)["ok"]
    b.xi = b.xi * (1 + 1e-3)
    assert not P.compare_pool_tables(a, b)["ok"]


# ---- C++ / Python parity (W2 gate) ------------------------------------------------------------


@pytest.mark.skipif(not POOLS_DUMP.exists(), reason="pools_dump is not built (abm/build/src)")
def test_cpp_python_parity_on_more_than_ten_thousand_pools(tmp_path, params):
    from mal_core.ingest.daily_nc import write_lc_class_fractions_100m

    # 56 x 56 blocks near Accra with every class that creates pools.
    rng = np.random.default_rng(20261130)
    n = 56
    counts = np.zeros((n, n, 9), dtype=np.int64)
    counts[..., 1] = 20                                   # trees: no pools
    counts[..., 2] = rng.integers(0, 30, (n, n))          # grass
    counts[..., 4] = rng.integers(0, 15, (n, n))          # crops
    counts[..., 6] = rng.integers(0, 15, (n, n))          # built
    counts[..., 7] = rng.integers(0, 15, (n, n))          # bare
    counts[..., 0] = rng.integers(0, 3, (n, n))           # water: some blocks permanent
    counts[..., 3] = rng.integers(0, 2, (n, n))           # flooded vegetation
    b = params.block_degrees
    ix0, iy0 = int(math.floor(-0.2 / b)), int(math.floor(5.7 / b))
    art = write_lc_class_fractions_100m(counts, aoi="parity", ix0=ix0, iy0=iy0, year=2024,
                                        output_dir=tmp_path)
    seed, lon0, lat0 = 987654321987, -0.2, 5.7
    out = subprocess.run(
        [str(POOLS_DUMP), "--artifact", str(art), "--seed", str(seed),
         "--lon0", str(lon0), "--lat0", str(lat0)],
        capture_output=True, text=True, check=True,
    ).stdout
    rows = np.loadtxt(io.StringIO(out), delimiter=",", skiprows=1)

    mirror = P.generate_from_artifact(art, seed=seed, params=params, origin=(lon0, lat0))
    assert len(mirror) >= 10_000
    assert len(rows) == len(mirror)
    empty = np.zeros(len(rows))
    cpp = P.PoolTable(id=rows[:, 0].astype(np.int64), ix=empty, iy=empty,
                      type=rows[:, 1].astype(np.int64), j=empty, lon=empty, lat=empty,
                      x=rows[:, 2], y=rows[:, 3], area_m2=rows[:, 4], xi=rows[:, 5])
    result = P.compare_pool_tables(mirror, cpp, rtol=1e-6)
    assert result["ok"], result
    assert set(np.unique(cpp.type)) == {0, 1, 2, 3, 4}
