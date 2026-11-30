"""100 m Dynamic World class counts and their artefact (package B, W1).

Pins the contract of ``<aoi>_lc_class_fractions_100m.nc`` (contract ``habitat``
5.0): per 100 m block of the fixed geographic grid, nine uint8 counts, a block
sums to <= 100, a completely covered block to exactly 100, and the sea never
produces water. Everything here is offline: the Earth Engine route
(``load_dw_class_counts_100m``) needs credentials and is not exercised; the
numpy aggregation it shares its semantics with, the sea mask, the writer and
the validator are.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import xarray as xr
from shapely.geometry import box

from mal_commonlib.data.loaders import dynamic_world as dw
from mal_core.ingest import daily_nc

B = 0.0009
SUB = B / 10
FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "src/mal_core/abm/tests/fixtures/tiny_lc_class_fractions_100m.nc"
)


def _raster(nbx: int, nby: int, fill: int, ix0: int = 0, iy0: int = 0):
    labels = np.full((nby * 10, nbx * 10), fill, dtype=np.uint8)
    return labels, ix0 * B, (iy0 + nby) * B


def _counts(labels, west, north, **kw):
    return dw.class_counts_from_label_raster(
        labels, west=west, north=north, pixel_deg_x=SUB, **kw
    )


def test_counts_sum_at_most_100_and_a_covered_block_sums_to_100() -> None:
    rng = np.random.default_rng(7)
    labels = rng.integers(0, 9, size=(60, 80)).astype(np.uint8)
    labels[5:9, :] = 255                                 # a no-data stripe
    counts, _, _ = _counts(labels, 10 * B, 6 * B)
    s = counts.sum(axis=2)
    assert counts.dtype == np.uint8
    assert (s <= 100).all()
    assert (s == 100).any()
    assert (s[-1, :] == 60).all()      # the stripe block row: 4 of 10 pixel rows dropped
    full, _, _ = _counts(*_raster(3, 2, dw.DW_CROPS))
    assert (full.sum(axis=2) == 100).all()


def test_sea_gives_no_water_even_though_dynamic_world_paints_it_as_water() -> None:
    labels, west, north = _raster(2, 1, dw.DW_WATER)
    sea = np.zeros(labels.shape, dtype=bool)
    sea[:, :10] = True                                   # left block: open sea
    sea[:6, 10:] = True                                  # right block: 60 sea pixels
    counts, _, _ = _counts(labels, west, north, sea_mask=sea)
    assert counts[0, 0].sum() == 0
    assert counts[0, 1, dw.DW_WATER] == 40               # only the 40 land-water pixels
    assert counts[0, 1].sum() == 40
    # every plane is masked, not only water
    labels[:] = dw.DW_TREES
    counts2, _, _ = _counts(labels, west, north, sea_mask=sea)
    assert counts2[0, 0].sum() == 0 and counts2[0, 1, dw.DW_TREES] == 40


def test_block_land_fraction_mask_removes_the_sea_before_the_engine_sees_it() -> None:
    # Earth Engine route post-processing: land polygon covers the right half
    # of a 1 x 2 block window; the painted-water sea on the left must vanish.
    b = B
    land = box(1 * b, 0, 2 * b, 1 * b)                    # block ix=1 is land
    lf = daily_nc.block_land_fraction_from_polygons([land], 0, 0, 2, 1, b)
    assert lf.shape == (1, 2)
    np.testing.assert_allclose(lf, [[0.0, 1.0]], atol=1e-6)
    counts = np.zeros((1, 2, 9), dtype=np.uint8)
    counts[0, :, dw.DW_WATER] = 100
    out = dw.apply_block_land_fraction(counts, lf)
    assert out[0, 0].sum() == 0 and out[0, 0, dw.DW_WATER] == 0
    assert out[0, 1, dw.DW_WATER] == 100


def test_block_land_fraction_is_south_up() -> None:
    b = B
    land = box(0, 0, 2 * b, 1 * b)                        # only the southern row
    lf = daily_nc.block_land_fraction_from_polygons([land], 0, 0, 2, 2, b)
    np.testing.assert_allclose(lf, [[1.0, 1.0], [0.0, 0.0]], atol=1e-6)


def test_writer_matches_the_frozen_fixture_layout(tmp_path) -> None:
    counts = np.zeros((2, 3, 9), dtype=np.uint8)
    counts[0, 0, dw.DW_GRASS] = 100
    counts[1, 2, dw.DW_GRASS] = 30
    out = daily_nc.write_lc_class_fractions_100m(
        counts, aoi="t", ix0=-223, iy0=6333, year=2024, output_dir=tmp_path
    )
    assert out.name == "t_lc_class_fractions_100m.nc"
    with xr.open_dataset(out) as ds, xr.open_dataset(FIXTURE) as ref:
        assert set(ds.attrs) == set(ref.attrs)
        assert ds["class_count"].dims == ref["class_count"].dims == ("block_y", "block_x", "class")
        assert ds["class_count"].dtype == np.uint8 == ref["class_count"].dtype
        assert ds.attrs["contract"] == "habitat" and ds.attrs["contract_version"] == "5.0"
        assert ds.attrs["block_degrees"] == pytest.approx(B)
        assert ds.attrs["origin_ix"] == -223 and ds.attrs["origin_iy"] == 6333
        assert ds.attrs["origin_lon"] == pytest.approx(-223 * B)
        assert ds.attrs["origin_lat"] == pytest.approx(6333 * B)
        assert ds.attrs["year"] == 2024
        assert ds.attrs["class_names"] == ref.attrs["class_names"]
        np.testing.assert_array_equal(ds["class_count"].values, counts)
        # same coordinate dtype as the fixture
        assert ds["class"].dtype == ref["class"].dtype


def test_writer_rejects_counts_over_100_and_bad_shape(tmp_path) -> None:
    bad = np.zeros((1, 1, 9), dtype=np.int16)
    bad[0, 0, 0] = 60
    bad[0, 0, 1] = 60
    with pytest.raises(ValueError, match="more than 100"):
        daily_nc.write_lc_class_fractions_100m(
            bad, aoi="t", ix0=0, iy0=0, year=2024, output_dir=tmp_path
        )
    with pytest.raises(ValueError, match="shape"):
        daily_nc.write_lc_class_fractions_100m(
            np.zeros((2, 2, 8), dtype=np.uint8), aoi="t", ix0=0, iy0=0,
            year=2024, output_dir=tmp_path,
        )


def test_validator_checks_existence_and_contract_version(tmp_path) -> None:
    info = daily_nc.validate_lc_class_fractions_100m(FIXTURE)
    assert info["contract_version"] == "5.0" and info["shape"] == (2, 3, 9)
    with pytest.raises(FileNotFoundError, match="not found"):
        daily_nc.validate_lc_class_fractions_100m(tmp_path / "nope.nc")
    old = tmp_path / "old.nc"
    with xr.open_dataset(FIXTURE) as ds:
        ds2 = ds.load()
    ds2.attrs["contract_version"] = "4.0"
    ds2.to_netcdf(old)
    with pytest.raises(ValueError, match="contract_version '4.0'"):
        daily_nc.validate_lc_class_fractions_100m(old)


def test_roundtrip_counts_to_artefact_to_validator(tmp_path) -> None:
    labels, west, north = _raster(2, 2, dw.DW_BUILT, ix0=-3, iy0=4)
    counts, ix0, iy0 = _counts(labels, west, north)
    out = daily_nc.write_lc_class_fractions_100m(
        counts, aoi="t", ix0=ix0, iy0=iy0, year=2025, output_dir=tmp_path
    )
    assert daily_nc.validate_lc_class_fractions_100m(out)["shape"] == (2, 2, 9)
    with xr.open_dataset(out) as ds:
        assert (ds["class_count"].values.sum(axis=2) == 100).all()
        assert (ds["class_count"].values[..., dw.DW_BUILT] == 100).all()
