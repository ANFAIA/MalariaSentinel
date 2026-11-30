"""Tests for the Dynamic World V1 loader (Earth Engine, contract v3.0).

The EE surface is fully mocked: these tests pin the *contract* (feature
mapping, mode-of-year composition, areal-fraction aggregation, NoData
handling, attribution) without touching the network or credentials.
"""
import io
from unittest import mock

import numpy as np
import pytest
import xarray as xr
from rasterio.transform import from_bounds

from mal_commonlib.aoi import AOI
from mal_commonlib.data.loaders import dynamic_world as dw


@pytest.fixture
def accra_aoi() -> AOI:
    # 'ghana' is the registered slug; the fraction math is AOI-agnostic.
    return AOI.from_slug("ghana")


# ---------------------------------------------------------------- mapping


def test_feature_mapping_is_the_contract_swap() -> None:
    assert dw.FEATURE_CLASSES["lc_built"] == (dw.DW_BUILT,)
    assert dw.FEATURE_CLASSES["lc_wetland"] == (dw.DW_FLOODED_VEGETATION,)
    assert dw.FEATURE_CLASSES["lc_crop"] == (dw.DW_CROPS,)
    assert dw.FEATURE_CLASSES["lc_open_plus_water"] == (
        dw.DW_GRASS, dw.DW_SHRUB_SCRUB, dw.DW_BARE, dw.DW_WATER,
    )


def test_downloader_contract() -> None:
    assert dw.DOWNLOADER["name"] == "dynamic_world"
    assert dw.DOWNLOADER["manifest_keys"]["class_fractions"] == (
        "dw_class_fractions"
    )
    assert dw.DOWNLOADER["required_for_abm"]["class_fractions"] is True
    assert dw.DOWNLOADER["license"] == "CC-BY-4.0"
    assert "Copernicus Sentinel" in dw.DOWNLOADER["attribution"]


# ------------------------------------------------------- ee surface mocked


class _FakeCollection:
    """Mimics the subset of the EE ImageCollection API the loader uses."""

    def __init__(self, size: int = 30) -> None:
        self._size = size

    def filterBounds(self, _region):  # noqa: N802 (EE naming)
        return self

    def filterDate(self, _start, _end):
        return self

    def select(self, _band):
        return self

    def size(self):
        return self

    def getInfo(self) -> int:
        return self._size

    def mode(self):
        return _FakeModeImage()


class _FakeModeImage:
    def getDownloadURL(self, params) -> str:
        from types import SimpleNamespace

        scale = params["scale"]
        region = (
            params["region"].getInfo()
            if hasattr(params["region"], "getInfo")
            else params["region"]
        )
        coords = region["coordinates"][0]
        w = min(c[0] for c in coords)
        e = max(c[0] for c in coords)
        s = min(c[1] for c in coords)
        n = max(c[1] for c in coords)

        nx = int(round((e - w) * 111_320.0 / scale))
        ny = int(round((n - s) * 111_320.0 / scale))
        nx = max(2, min(nx, dw._TILE_MAX_PX))
        ny = max(2, min(ny, dw._TILE_MAX_PX))
        # Built label fills the lower half, water the upper half.
        arr = np.where(
            (np.arange(ny)[:, None] / ny) < 0.5,
            dw.DW_BUILT, dw.DW_WATER,
        ).astype(np.int32)
        tif = _write_geotiff_bytes(arr, (w, s, e, n))
        url = f"http://ee-fake/{w:.3f}-{s:.3f}-{e:.3f}-{n:.3f}.tif"

        def _fake_get(u, timeout=None):
            return SimpleNamespace(
                content=tif, raise_for_status=lambda: None
            )

        self._patcher = mock.patch("requests.get", side_effect=_fake_get)
        self._patcher.start()
        return url


def _fake_rectangle(xs):
    """GeoJSON-polygon shaped stand-in for ee.Geometry.Rectangle()."""
    w, s, e, n = xs
    return {"coordinates": [[[w, s], [w, n], [e, n], [e, s]]]}


def _write_geotiff_bytes(arr: np.ndarray, bbox) -> bytes:
    """Encode arr as an EPSG:4326 GeoTIFF (in-memory)."""
    import rasterio.io

    w, s, e, n = bbox
    buf = io.BytesIO()
    with rasterio.io.MemoryFile() as mem:
        with mem.open(
            driver="GTiff", height=arr.shape[0], width=arr.shape[1],
            count=1, dtype="int32", crs="EPSG:4326",
            transform=from_bounds(w, s, e, n, arr.shape[1], arr.shape[0]),
        ) as dst:
            dst.write(arr, 1)
        buf.write(mem.read())
    return buf.getvalue()


def test_class_fractions_mode_of_year(
    accra_aoi: AOI, tmp_path
) -> None:
    fake_ee = mock.MagicMock()
    fake_ee.Geometry.Rectangle = _fake_rectangle
    fake_ee.ImageCollection = lambda _c: _FakeCollection()
    with mock.patch.object(dw, "_ensure_ee", return_value=fake_ee):
        ds = dw.load_dw_class_fractions(accra_aoi, years=[2024],
                                        cache_dir=tmp_path)

    assert set(ds.data_vars) >= {"lc_built", "lc_wetland", "lc_crop",
                                 "lc_open_plus_water"}
    assert ds.sizes["time"] == 1
    built = ds["lc_built"].isel(time=0).values
    water_open = ds["lc_open_plus_water"].isel(time=0).values
    # The synthetic scene: top half water, bottom half built → the two
    # planes are complementary per cell and each averages ~0.5 overall.
    assert np.allclose(built + water_open, 1.0, atol=0.05)
    assert 0.35 < float(built.mean()) < 0.65
    valid_built = built[built != dw.NODATA_OUT]
    assert float(valid_built.min()) >= 0.0 and float(valid_built.max()) <= 1.0
    assert np.all((ds["lc_wetland"].values == 0.0) | (
        ds["lc_wetland"].values == dw.NODATA_OUT))
    assert ds.attrs["contract"] == "habitat-v3.0-statics"
    assert "Copernicus Sentinel" in ds.attrs["attribution"]
    assert ds["lc_built"].rio.nodata == dw.NODATA_OUT


def test_class_fractions_averages_years(
    accra_aoi: AOI, tmp_path
) -> None:
    fake_ee = mock.MagicMock()
    fake_ee.Geometry.Rectangle = _fake_rectangle
    fake_ee.ImageCollection = lambda _c: _FakeCollection()
    with mock.patch.object(dw, "_ensure_ee", return_value=fake_ee):
        ds = dw.load_dw_class_fractions(accra_aoi, years=[2024, 2025],
                                        cache_dir=tmp_path)
    assert ds.sizes["time"] == 2
    assert ds["time"].values[0] == np.datetime64("2024-01-01", "D")
    assert ds["time"].values[1] == np.datetime64("2025-01-01", "D")


def test_year_before_record_raises(accra_aoi: AOI, tmp_path) -> None:
    with pytest.raises(ValueError, match="starts 2015"):
        dw.load_dw_class_fractions(accra_aoi, years=[2014],
                                   cache_dir=tmp_path)


def test_missing_years_raises(accra_aoi: AOI) -> None:
    with pytest.raises(ValueError, match="at least one year"):
        dw.load_dw_class_fractions(accra_aoi, years=[])


def test_not_authenticated_error_is_actionable(accra_aoi: AOI) -> None:
    with mock.patch.object(
        dw, "_ensure_ee",
        side_effect=RuntimeError("earthengine authenticate"),
    ), pytest.raises(RuntimeError, match="earthengine authenticate"):
        dw.load_dw_class_fractions(accra_aoi, years=[2024])


# ------------------------------------------------------------- label mode


def test_label_mode_single_year(accra_aoi: AOI, tmp_path) -> None:
    fake_ee = mock.MagicMock()
    fake_ee.Geometry.Rectangle = _fake_rectangle
    fake_ee.ImageCollection = lambda _c: _FakeCollection()
    with mock.patch.object(dw, "_ensure_ee", return_value=fake_ee):
        lc = dw.load_dw_label_mode(accra_aoi, year=2024, cache_dir=tmp_path)
    vals = lc.values
    assert lc.dtype == np.int32
    assert set(np.unique(vals[vals != -9999])) <= {dw.DW_BUILT, dw.DW_WATER}
    assert lc.attrs["source"].startswith("Dynamic World V1")


# ------------------------------------------- 100 m block counts (package B)
#
# The Earth Engine route (load_dw_class_counts_100m / reduceResolution) needs
# credentials and is NOT exercised here; the offline reference semantics and
# the post-processing the EE route shares are.

BLOCK = 0.0009
SUB = BLOCK / 10  # 0.00009 deg, the 10 m pixel of the block grid


def _grid_raster(ix0: int, iy0: int, nbx: int, nby: int, fill: int = 2):
    """10 m raster exactly on the block sub-grid covering nbx x nby blocks."""
    h, w = nby * 10, nbx * 10
    labels = np.full((h, w), fill, dtype=np.uint8)
    west = ix0 * BLOCK
    north = (iy0 + nby) * BLOCK
    return labels, west, north


def test_block_index_range_is_anchored_at_zero() -> None:
    assert dw.default_block_degrees() == pytest.approx(BLOCK)
    assert dw.block_index_range((-0.2, 5.7, -0.1, 5.8)) == (
        int(np.floor(-0.2 / BLOCK)), int(np.floor(5.7 / BLOCK)),
        int(np.ceil(-0.1 / BLOCK)) - 1, int(np.ceil(5.8 / BLOCK)) - 1,
    )
    # an edge exactly on a multiple of the step does not open an extra block
    assert dw.block_index_range((BLOCK * 3, BLOCK * 4, BLOCK * 5, BLOCK * 6)) == (3, 4, 4, 5)


def test_covered_block_sums_to_exactly_100() -> None:
    labels, west, north = _grid_raster(-223, 6333, 2, 2, fill=dw.DW_GRASS)
    counts, ix0, iy0 = dw.class_counts_from_label_raster(
        labels, west=west, north=north, pixel_deg_x=SUB
    )
    assert (ix0, iy0) == (-223, 6333)
    assert counts.shape == (2, 2, 9) and counts.dtype == np.uint8
    assert (counts.sum(axis=2) == 100).all()
    assert (counts[..., dw.DW_GRASS] == 100).all()


def test_counts_per_class_and_row_order_south_up() -> None:
    labels, west, north = _grid_raster(10, 20, 1, 2, fill=dw.DW_TREES)
    labels[:10, :] = dw.DW_BUILT          # northern block (top rows) = built
    labels[10:, :5] = dw.DW_CROPS         # southern block: left half crops
    counts, _, _ = dw.class_counts_from_label_raster(
        labels, west=west, north=north, pixel_deg_x=SUB
    )
    assert counts[1, 0, dw.DW_BUILT] == 100          # block row 1 = north
    assert counts[0, 0, dw.DW_CROPS] == 50
    assert counts[0, 0, dw.DW_TREES] == 50
    assert (counts.sum(axis=2) <= 100).all()


def test_sea_mask_excludes_pixels_from_all_planes_and_water() -> None:
    labels, west, north = _grid_raster(0, 0, 1, 1, fill=dw.DW_WATER)  # DW paints sea as water
    labels[:3, :] = dw.DW_GRASS  # 30 land pixels
    sea = np.ones_like(labels, dtype=bool)
    sea[:3, :] = False
    counts, _, _ = dw.class_counts_from_label_raster(
        labels, west=west, north=north, pixel_deg_x=SUB, sea_mask=sea
    )
    assert counts[0, 0, dw.DW_GRASS] == 30
    assert counts[0, 0, dw.DW_WATER] == 0          # the sea does not generate water
    assert counts[0, 0].sum() == 30
    # lake water (not in the sea mask) is kept
    sea2 = np.zeros_like(labels, dtype=bool)
    counts2, _, _ = dw.class_counts_from_label_raster(
        labels, west=west, north=north, pixel_deg_x=SUB, sea_mask=sea2
    )
    assert counts2[0, 0, dw.DW_WATER] == 70


def test_nodata_and_outside_raster_are_excluded() -> None:
    labels, west, north = _grid_raster(0, 0, 1, 1, fill=dw.DW_CROPS)
    labels[:2, :] = 255                    # no data
    counts, _, _ = dw.class_counts_from_label_raster(
        labels, west=west, north=north, pixel_deg_x=SUB
    )
    assert counts[0, 0].sum() == 80
    # a raster that covers half of a block: the other half is outside
    labels2 = np.full((10, 5), dw.DW_BARE, dtype=np.uint8)
    counts2, _, _ = dw.class_counts_from_label_raster(
        labels2, west=0.0, north=BLOCK, pixel_deg_x=SUB,
        ix0=0, iy0=0, n_block_x=1, n_block_y=1,
    )
    assert counts2[0, 0, dw.DW_BARE] == 50 and counts2[0, 0].sum() == 50


def test_real_10m_pixel_size_still_gives_100_on_a_covered_block() -> None:
    # EE's native 10 m in degrees is 10/111319.49 = 8.983e-5, not 9e-5.
    px = 10.0 / 111319.49
    n = 400
    labels = np.full((n, n), dw.DW_SHRUB_SCRUB, dtype=np.uint8)
    west, north = 0.1234, 5.4321
    counts, ix0, iy0 = dw.class_counts_from_label_raster(
        labels, west=west, north=north, pixel_deg_x=px
    )
    s = counts.sum(axis=2)
    assert s.max() == 100 and (s <= 100).all()
    inner = s[1:-1, 1:-1]
    assert (inner == 100).all()                       # fully covered interior
    assert (s[0, :] < 100).any() or (s[:, 0] < 100).any()  # partly covered edge
    assert ix0 == int(np.floor(west / BLOCK))


def test_grid_is_independent_of_the_raster_window() -> None:
    # The same land seen through two different windows gives the same counts
    # for the blocks both cover (the grid is anchored at 0, not at the bbox).
    big, west, north = _grid_raster(-5, -5, 6, 6, fill=dw.DW_GRASS)
    rng = np.random.default_rng(0)
    big = rng.integers(0, 9, size=big.shape).astype(np.uint8)
    c_big, ix0, iy0 = dw.class_counts_from_label_raster(
        big, west=west, north=north, pixel_deg_x=SUB
    )
    sub = big[10 * 2:10 * 5, 10 * 1:10 * 4]  # rows 2..4 from the north, cols 1..3
    c_sub, jx0, jy0 = dw.class_counts_from_label_raster(
        sub, west=west + 10 * 1 * SUB, north=north - 10 * 2 * SUB, pixel_deg_x=SUB
    )
    assert (jx0, jy0) == (ix0 + 1, iy0 + 1)  # 6 block rows: north rows 2..4 -> south idx 1..3
    np.testing.assert_array_equal(c_sub, c_big[1:4, 1:4])


def test_row_chunking_does_not_change_counts() -> None:
    rng = np.random.default_rng(1)
    labels = rng.integers(0, 9, size=(70, 50)).astype(np.uint8)
    a, _, _ = dw.class_counts_from_label_raster(
        labels, west=0.0, north=7 * BLOCK, pixel_deg_x=SUB, row_chunk_blocks=64
    )
    b, _, _ = dw.class_counts_from_label_raster(
        labels, west=0.0, north=7 * BLOCK, pixel_deg_x=SUB, row_chunk_blocks=2
    )
    np.testing.assert_array_equal(a, b)


def test_apportion_counts_full_block_is_exactly_100() -> None:
    f = np.array([[1 / 3, 1 / 3, 1 / 3, 0, 0, 0, 0, 0, 0]])
    out = dw.apportion_counts(f)
    assert out.dtype == np.uint8 and out.sum() == 100
    assert sorted(out[0, :3].tolist()) == [33, 33, 34]
    # partial coverage: total = round(100 * sum f), never above 100
    g = np.array([[0.2, 0.1, 0, 0, 0, 0, 0, 0, 0]])
    assert dw.apportion_counts(g).sum() == 30
    assert dw.apportion_counts(np.full((1, 9), 0.2)).sum() == 100


def test_apply_block_land_fraction_sea_gives_no_water() -> None:
    counts = np.zeros((1, 3, 9), dtype=np.uint8)
    counts[0, :, dw.DW_WATER] = 100                   # all painted as water
    counts[0, 2, dw.DW_WATER] = 40
    counts[0, 2, dw.DW_GRASS] = 60
    land = np.array([[0.0, 0.3, 1.0]])
    out = dw.apply_block_land_fraction(counts, land)
    assert out[0, 0].sum() == 0                       # open sea: nothing
    assert out[0, 0, dw.DW_WATER] == 0
    assert out[0, 1].sum() == 30                      # 30 valid pixels left
    assert out[0, 2].sum() == 100 and out[0, 2, dw.DW_WATER] == 40  # inland untouched
