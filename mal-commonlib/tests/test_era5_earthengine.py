"""Tests for the Earth Engine ERA5 backend (``era5_earthengine``) and the
backend switch in ``era5``. No network and no Earth Engine credentials: the
export calls are replaced by functions that write the same NetCDF layout.
"""
from __future__ import annotations

import numpy as np
import pytest
import xarray as xr

from mal_commonlib.aoi import AOI
from mal_commonlib.data.loaders import era5 as era5_mod
from mal_commonlib.data import era5_earthengine as ee_mod
from mal_commonlib.data.loaders.era5 import era5_backend, load_era5_air_temp_daily, load_era5_wind_6hourly


# Ghana box in CDS order (N, W, S, E) used by the wind request.
GHANA_N, GHANA_W, GHANA_S, GHANA_E = 11.5, -3.5, 4.5, 1.5


def test_wind_grid_matches_cache_layout():
    lat, lon = ee_mod.grid_centres(GHANA_N, GHANA_W, GHANA_S, GHANA_E, 0.25)
    assert len(lat) == 29 and len(lon) == 21
    assert lat[0] == pytest.approx(11.5) and lat[-1] == pytest.approx(4.5)
    assert lon[0] == pytest.approx(-3.5) and lon[-1] == pytest.approx(1.5)


def test_temperature_grid_matches_cache_layout():
    lat, lon = ee_mod.grid_centres(GHANA_N, GHANA_W, GHANA_S, GHANA_E, 0.1)
    assert len(lat) == 71 and len(lon) == 51
    assert lat[0] == pytest.approx(11.5) and lat[-1] == pytest.approx(4.5)


def test_assemble_air_temp_keeps_kelvin_and_masks_sea():
    days = np.array(["2024-06-01T00:00", "2024-06-02T00:00"], dtype="datetime64[ms]")
    lat = np.array([11.5, 11.4])
    lon = np.array([-3.5, -3.4])
    arr = np.full((2, 2, 2), 300.0)
    arr[:, 0, 0] = ee_mod.EE_NODATA  # sea cell in the export
    ds = ee_mod.assemble_air_temp(days, arr, lat, lon)
    assert ds.t2m.dims == ("valid_time", "latitude", "longitude")
    assert ds.t2m.dtype == np.float32
    assert np.isnan(ds.t2m.values[:, 0, 0]).all()
    assert np.allclose(ds.t2m.values[:, 1, 1], 300.0)


def test_assemble_wind_splits_interleaved_u_v():
    times = np.array(["2024-01-01T00:00", "2024-01-01T06:00"], dtype="datetime64[ms]")
    lat, lon = np.array([11.5]), np.array([-3.5])
    # toBands order per time step: (u, v)
    arr = np.array([[[1.0]], [[2.0]], [[3.0]], [[4.0]]])
    ds = ee_mod.assemble_wind(times, arr, lat, lon)
    assert ds.u100.values[:, 0, 0].tolist() == [1.0, 3.0]
    assert ds.v100.values[:, 0, 0].tolist() == [2.0, 4.0]


def test_backend_defaults_to_earthengine(monkeypatch):
    monkeypatch.delenv("MAL_ERA5_BACKEND", raising=False)
    assert era5_backend() == "earthengine"


def test_backend_cds_and_invalid(monkeypatch):
    monkeypatch.setenv("MAL_ERA5_BACKEND", "CDS")
    assert era5_backend() == "cds"
    monkeypatch.setenv("MAL_ERA5_BACKEND", "gcs")
    with pytest.raises(ValueError, match="MAL_ERA5_BACKEND"):
        era5_backend()


@pytest.fixture
def ghana_aoi() -> AOI:
    return AOI.from_bbox(-1.0, 6.0, 0.0, 7.0, "EPSG:4326", "ghana", 1000)


def test_air_temp_loader_uses_earthengine_and_returns_celsius(monkeypatch, tmp_path, ghana_aoi):
    monkeypatch.setenv("MAL_ERA5_BACKEND", "earthengine")

    def fake_export(target, *, north, west, south, east, year, month):
        # 2-day month, 300 K everywhere except one sea cell
        lat, lon = ee_mod.grid_centres(north, west, south, east, 0.1)
        days = np.array(["2024-06-01T00:00", "2024-06-02T00:00"], dtype="datetime64[ms]")
        arr = np.full((2, len(lat), len(lon)), 300.0)
        arr[:, 0, 0] = ee_mod.EE_NODATA
        ee_mod.assemble_air_temp(days, arr, lat, lon).to_netcdf(target)

    monkeypatch.setattr(ee_mod, "export_air_temp_month", fake_export)
    # The CDS client must not be touched on the Earth Engine path.
    import cdsapi
    monkeypatch.setattr(cdsapi, "Client", lambda *a, **k: (_ for _ in ()).throw(AssertionError("CDS used")))

    out = load_era5_air_temp_daily(ghana_aoi, years=[2024], months=[6], cache_dir=tmp_path)
    assert out.dims[0] == "time" and out.sizes["time"] == 2
    finite = np.isfinite(out.values)
    assert finite.mean() > 0.5
    assert np.nanmean(out.values) == pytest.approx(300.0 - 273.15, abs=0.05)


def test_wind_loader_uses_earthengine(monkeypatch, tmp_path, ghana_aoi):
    monkeypatch.setenv("MAL_ERA5_BACKEND", "earthengine")

    def fake_export(target, *, north, west, south, east, year, month, hours=None):
        lat, lon = ee_mod.grid_centres(north, west, south, east, 0.25)
        times = np.array(["2024-01-01T00:00", "2024-01-01T06:00"], dtype="datetime64[ms]")
        arr = np.zeros((4, len(lat), len(lon)))
        arr[0] = 5.0  # u at t0
        arr[2] = 7.0  # u at t1
        ee_mod.assemble_wind(times, arr, lat, lon).to_netcdf(target)

    monkeypatch.setattr(ee_mod, "export_wind_month", fake_export)
    out = load_era5_wind_6hourly(ghana_aoi, years=[2024], months=[1], cache_dir=tmp_path)
    assert {"u100", "v100"} <= set(out.data_vars)
    assert out.sizes["valid_time"] == 2
    assert float(out.u100.isel(valid_time=0).mean()) == pytest.approx(5.0)
    assert float(out.u100.isel(valid_time=1).mean()) == pytest.approx(7.0)


def test_merged_wind_cache_covering_only_some_months_is_rebuilt(monkeypatch, tmp_path, ghana_aoi):
    """A merged file written for June alone must not be served for a June+July request."""
    monkeypatch.setenv("MAL_ERA5_BACKEND", "earthengine")
    # stale merged file: June 2024 only, named by year as the loader does
    stale = np.array(["2024-06-01T00:00", "2024-06-01T06:00"], dtype="datetime64[ms]")
    lat, lon = ee_mod.grid_centres(GHANA_N, GHANA_W, GHANA_S, GHANA_E, 0.25)
    ee_mod.assemble_wind(stale, np.zeros((4, len(lat), len(lon))), lat, lon).to_netcdf(
        tmp_path / "wind_6hourly_2024.nc"
    )

    def fake_export(target, *, north, west, south, east, year, month, hours=None):
        lat, lon = ee_mod.grid_centres(north, west, south, east, 0.25)
        times = np.array([f"{year}-{month:02d}-01T00:00", f"{year}-{month:02d}-01T06:00"], dtype="datetime64[ms]")
        ee_mod.assemble_wind(times, np.zeros((4, len(lat), len(lon))), lat, lon).to_netcdf(target)

    monkeypatch.setattr(ee_mod, "export_wind_month", fake_export)
    out = load_era5_wind_6hourly(ghana_aoi, years=[2024], months=[6, 7], cache_dir=tmp_path)
    months_present = sorted({int(str(t)[5:7]) for t in out.valid_time.values.astype("datetime64[M]")})
    assert months_present == [6, 7]
