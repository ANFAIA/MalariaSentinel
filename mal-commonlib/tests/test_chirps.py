"""Tests for CHIRPS loaders — unit tests with synthetic data, no network."""
from __future__ import annotations

import inspect

import numpy as np
import pytest
import xarray as xr
import rioxarray  # noqa: F401

from mal_commonlib.aoi import AOI
from mal_commonlib.data.loaders.chirps import (
    load_chirps_rainfall_daily,
    DOWNLOADER,
)


def _small_aoi() -> AOI:
    """10x10 cell AOI for fast unit tests."""
    return AOI.from_bbox(-1.0, 6.0, 0.0, 7.0, "EPSG:4326", "test-chirps", 1000)


def _mock_fetch_daily(aoi: AOI):
    """Return a _fetch_daily hook that generates synthetic daily rasters."""
    h, w = aoi.cells_per_side()
    counter = [0]

    def _fetch(year: int, month: int, day: int) -> xr.DataArray:
        counter[0] += 1
        arr = np.full((h, w), float(counter[0] % 10), dtype=np.float32)
        da = xr.DataArray(arr, dims=("y", "x"), coords={
            "y": np.linspace(aoi.bbox[3], aoi.bbox[1], h),
            "x": np.linspace(aoi.bbox[0], aoi.bbox[2], w),
        })
        da.rio.write_crs(aoi.crs_obj, inplace=True)
        return da

    return _fetch


class TestChirpsDailySignature:
    """load_chirps_rainfall_daily matches canonical M11 §2.2 pattern."""

    def test_has_years_param(self):
        sig = inspect.signature(load_chirps_rainfall_daily)
        assert "years" in sig.parameters

    def test_has_months_param(self):
        sig = inspect.signature(load_chirps_rainfall_daily)
        assert "months" in sig.parameters

    def test_no_year_param(self):
        sig = inspect.signature(load_chirps_rainfall_daily)
        assert "year" not in sig.parameters

    def test_no_month_param(self):
        sig = inspect.signature(load_chirps_rainfall_daily)
        assert "month" not in sig.parameters

    def test_cache_dir_is_keyword_only(self):
        sig = inspect.signature(load_chirps_rainfall_daily)
        assert sig.parameters["cache_dir"].kind == inspect.Parameter.KEYWORD_ONLY

    def test_months_defaults_to_none(self):
        sig = inspect.signature(load_chirps_rainfall_daily)
        assert sig.parameters["months"].default is None


class TestChirpsDailySingleMonth:
    """load_chirps_rainfall_daily with years=[2024], months=[6] returns 3D (30, h, w)."""

    def test_shape(self):
        aoi = _small_aoi()
        fetch = _mock_fetch_daily(aoi)
        result = load_chirps_rainfall_daily(aoi, years=[2024], months=[6], _fetch_daily=fetch)
        assert result.ndim == 3
        h, w = aoi.cells_per_side()
        assert result.shape == (30, h, w)  # June has 30 days

    def test_time_coords(self):
        aoi = _small_aoi()
        fetch = _mock_fetch_daily(aoi)
        result = load_chirps_rainfall_daily(aoi, years=[2024], months=[6], _fetch_daily=fetch)
        # Time coordinate should span June 1-30
        assert len(result.time) == 30

    def test_dims(self):
        aoi = _small_aoi()
        fetch = _mock_fetch_daily(aoi)
        result = load_chirps_rainfall_daily(aoi, years=[2024], months=[6], _fetch_daily=fetch)
        assert set(result.dims) == {"time", "y", "x"}


class TestChirpsDailyMultiMonth:
    """load_chirps_rainfall_daily with months=[6,7] returns correct shape."""

    def test_shape_june_july(self):
        aoi = _small_aoi()
        fetch = _mock_fetch_daily(aoi)
        result = load_chirps_rainfall_daily(aoi, years=[2024], months=[6, 7], _fetch_daily=fetch)
        assert result.ndim == 3
        h, w = aoi.cells_per_side()
        assert result.shape == (61, h, w)  # June 30 + July 31 = 61 days


class TestChirpsDailyDownloaderFormats:
    """DOWNLOADER dict has formats field with monthly/daily per output."""

    def test_formats_key_exists(self):
        assert "formats" in DOWNLOADER

    def test_rainfall_monthly_output_removed(self):
        """The historical load_chirps_rainfall monthly interface was deleted (2026-09-29)."""
        assert "rainfall" not in DOWNLOADER["outputs"]
        assert "rainfall" not in DOWNLOADER["manifest_keys"]

    def test_rainfall_daily_is_daily(self):
        assert DOWNLOADER["formats"]["rainfall_daily"] == "daily"

    def test_formats_matches_outputs(self):
        assert set(DOWNLOADER["formats"].keys()) == set(DOWNLOADER["outputs"].keys())


class TestCoastalWindowRegression:
    """Regression of the 2026-10 coastal-window bug (state-report AGENTE 1
    GAP #1): a tight (8x11 px, 0.05 deg) windowed CHIRPS clip — like
    accra-coastal-test — used to reproject to 100% NaN because the source
    DataArray had NO explicit transform/nodata attached and nearest
    inference from 1-D coords failed. The read path must attach the
    window transform + nodata explicitly, and the reprojected field must
    keep the valid land pixels (all-nodata-not-all-9)."""

    def test_coastal_window_keeps_valid_cells(self, tmp_path):
        import rasterio
        from rasterio.transform import from_bounds

        from mal_commonlib.data.loaders.chirps import (
            _read_chirps_tif_gz,
            _reproject_to_aoi_grid,
            CHIRPS_NODATA,
        )

        # Synthetic daily GeoTIFF covering the accra-coastal-test window:
        # 0.05-deg pixel, 8 rows x 11 cols, ocean nodata + land values.
        h, w = 8, 11
        west, south, east, north = 0.05, 5.35, 0.60, 5.75
        arr = np.full((h, w), CHIRPS_NODATA, dtype=np.float32)
        arr[:4, :] = 12.5  # land band (northern rows): NOT all-nodata
        transform = from_bounds(west, south, east, north, w, h)
        path = tmp_path / "chirps_day.tif"
        profile = {
            "driver": "GTiff", "height": h, "width": w, "count": 1,
            "dtype": "float32", "nodata": CHIRPS_NODATA,
            "crs": "EPSG:4326", "transform": transform,
        }
        with rasterio.open(path, "w", **profile) as dst:
            dst.write(arr, 1)

        aoi = AOI.from_bbox(west, south, east, north, "EPSG:4326",
                            "accra-coastal-test", 1000)
        da = _read_chirps_tif_gz(path, aoi)

        # The fix guards: explicit transform + nodata on the DataArray.
        assert da.shape == (h, w)
        assert da.rio.nodata is not None
        assert da.rio.crs is not None
        assert float(da.rio.transform().a) == pytest.approx(0.05)

        out = _reproject_to_aoi_grid(da, aoi)
        assert out.shape == aoi.cells_per_side()
        # Not all -9999/NaN: the land pixels survive the reproject.
        valid = out[np.isfinite(out)]
        assert valid.size > 0, "all-nodata window regression"
        assert not np.allclose(valid, 0.0)


# -- CHIRPS v3.0 (DIP section 4, package B) ----------------------------------


class TestChirpsV3:
    """v3.0 origin: verified URL template, version parameter, size check,
    reading and mm/day, all offline."""

    def test_signature_defaults(self):
        sig = inspect.signature(load_chirps_rainfall_daily)
        assert sig.parameters["version"].default == "v3.0"
        assert sig.parameters["flavor"].default == "rnl"

    def test_v3_url_template(self):
        from mal_commonlib.data.loaders.chirps import _daily_url_for

        assert _daily_url_for(2000, 1, 4, "v3.0", "rnl") == (
            "https://data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/final/rnl/2000/"
            "chirps-v3.0.rnl.2000.01.04.tif"
        )
        assert _daily_url_for(2024, 12, 31, "v3.0", "sat").endswith(
            "/final/sat/2024/chirps-v3.0.sat.2024.12.31.tif"
        )

    def test_v2_url_unchanged(self):
        from mal_commonlib.data.loaders.chirps import _daily_url_for

        assert _daily_url_for(2024, 6, 1) == (
            "https://data.chc.ucsb.edu/products/CHIRPS-2.0/global_daily/tifs/p05/2024/"
            "chirps-v2.0.2024.06.01.tif.gz"
        )

    def test_cache_path_v2_unchanged_and_v3(self, tmp_path):
        from mal_commonlib.data.loaders.chirps import _cache_path_aoi

        assert _cache_path_aoi(tmp_path, "a", 2024, 6, 1).name == "chirps-v2.0.2024.06.01.tif"
        assert (
            _cache_path_aoi(tmp_path, "a", 2024, 6, 1, "v3.0", "rnl").name
            == "chirps-v3.0.rnl.2024.06.01.tif"
        )

    def test_bad_version_and_flavor(self):
        aoi = _small_aoi()
        fetch = _mock_fetch_daily(aoi)
        with pytest.raises(ValueError, match="version"):
            load_chirps_rainfall_daily(aoi, years=[2024], months=[6], version="v9", _fetch_daily=fetch)
        with pytest.raises(ValueError, match="flavor"):
            load_chirps_rainfall_daily(aoi, years=[2024], months=[6], flavor="xyz", _fetch_daily=fetch)

    def test_sat_starts_1998_rnl_1981(self):
        aoi = _small_aoi()
        fetch = _mock_fetch_daily(aoi)
        with pytest.raises(ValueError, match="1998"):
            load_chirps_rainfall_daily(aoi, years=[1990], months=[1], flavor="sat", _fetch_daily=fetch)
        out = load_chirps_rainfall_daily(aoi, years=[1981], months=[1], _fetch_daily=fetch)
        assert out.shape[0] == 31

    def test_attrs_record_version(self):
        aoi = _small_aoi()
        fetch = _mock_fetch_daily(aoi)
        out = load_chirps_rainfall_daily(aoi, years=[2024], months=[2], _fetch_daily=fetch)
        assert out.attrs["chirps_version"] == "v3.0"
        assert out.attrs["units"] == "mm/day"
        assert "rnl" in out.attrs["source"]
        out2 = load_chirps_rainfall_daily(
            aoi, years=[2024], months=[2], version="v2.0", _fetch_daily=fetch
        )
        assert out2.attrs["chirps_version"] == "v2.0"
        assert out2.shape[0] == 29

    def test_downloader_outputs_unchanged(self):
        assert DOWNLOADER["outputs"]["rainfall_daily"] is load_chirps_rainfall_daily
        assert DOWNLOADER["manifest_keys"]["rainfall_daily"] == "chirps_rainfall_daily"

    def _write_fixture(self, path):
        """Small daily GeoTIFF as published by CHC v3.0: plain float32, WGS84
        0.05 deg, NO nodata tag, -9999 over the ocean."""
        import rasterio
        from rasterio.transform import from_origin

        h, w = 40, 40  # 2 deg x 2 deg, 0.05 deg pixels
        arr = np.full((h, w), 3.25, dtype=np.float32)  # mm/day
        arr[:, :10] = -9999.0  # ocean column band (lon -1.0 .. -0.5)
        transform = from_origin(-1.0, 7.0, 0.05, 0.05)
        profile = {
            "driver": "GTiff", "height": h, "width": w, "count": 1,
            "dtype": "float32", "crs": "EPSG:4326", "transform": transform,
            "compress": "lzw",
        }
        with rasterio.open(path, "w", **profile) as dst:
            dst.write(arr, 1)

    def test_read_clip_and_mm_per_day(self, tmp_path):
        from mal_commonlib.data.loaders.chirps import _read_chirps_tif_gz

        path = tmp_path / "chirps-v3.0.rnl.2000.01.04.tif"
        self._write_fixture(path)
        aoi = AOI.from_bbox(-0.5, 5.5, 0.5, 6.5, "EPSG:4326", "t-v3", 1000)
        da = _read_chirps_tif_gz(path, aoi)
        assert da.shape == (20, 20)
        vals = da.values[np.isfinite(da.values)]
        assert vals.size == 400  # the AOI lies east of the ocean band
        np.testing.assert_allclose(vals, 3.25)  # raw mm/day, not rescaled

        west = AOI.from_bbox(-1.0, 5.5, -0.5, 6.5, "EPSG:4326", "t-v3w", 1000)
        da2 = _read_chirps_tif_gz(path, west)
        assert np.isnan(da2.values).any()  # -9999 masked without a nodata tag

    def test_size_check(self, tmp_path):
        from mal_commonlib.data.loaders.chirps import (
            CHIRPS_MIN_FILE_BYTES,
            _verify_download_size,
        )

        small = tmp_path / "small.tif"
        small.write_bytes(b"x" * 100)
        with pytest.raises(OSError, match="minimum"):
            _verify_download_size(small, None)
        big = tmp_path / "big.tif"
        big.write_bytes(b"x" * (CHIRPS_MIN_FILE_BYTES + 5))
        _verify_download_size(big, CHIRPS_MIN_FILE_BYTES + 5)
        with pytest.raises(OSError, match="announced"):
            _verify_download_size(big, CHIRPS_MIN_FILE_BYTES + 99)
