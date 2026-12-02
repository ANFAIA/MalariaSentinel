"""Earth Engine backend for the ERA5 loaders in ``era5.py``.

Serves the same two products as the CDS path, from the Google Earth Engine
catalogue, and writes NetCDF files with the same variables, dimensions and
units that the CDS downloads produce, so everything downstream of the cache
(reprojection to the AOI grid, NoData handling, the wind merge) is unchanged.

    * Daily 2 m air temperature: ``ECMWF/ERA5_LAND/DAILY_AGGR`` band
      ``temperature_2m`` (K, 0.1 deg) — the same ERA5-Land daily statistics
      as the CDS ``derived-era5-land-daily-statistics`` request.
    * 100 m wind: ``ECMWF/ERA5/HOURLY`` bands ``u/v_component_of_wind_100m``
      (m/s, 0.25 deg), kept at 00/06/12/18 UTC — the same ERA5 single-levels
      product as the CDS ``reanalysis-era5-single-levels`` request.

Validation against CDS downloads already in the cache (see the ERA5 notes in
``docs/concepts/download``): wind matches to float rounding; daily air
temperature matches to float rounding for 2022-01 and 2025-12, on the same
land/sea cells.

Auth: the Earth Engine OAuth credentials used by the Dynamic World loader
(``earthengine authenticate`` once). No CDS account is needed.

Grids are requested with an explicit affine transform so that every cell
centre coincides with a native ERA5 point. Earth Engine's default reprojection
shifts the cell centres by half a cell, which would silently resample the
data; the explicit grid avoids that.
"""
from __future__ import annotations

import pathlib
from collections.abc import Sequence

import numpy as np
import xarray as xr

ERA5_LAND_DAILY_COLLECTION: str = "ECMWF/ERA5_LAND/DAILY_AGGR"
ERA5_HOURLY_COLLECTION: str = "ECMWF/ERA5/HOURLY"
ERA5_LAND_T2M_BAND: str = "temperature_2m"
ERA5_WIND_EE_BANDS: tuple[str, str] = ("u_component_of_wind_100m", "v_component_of_wind_100m")
ERA5_WIND_HOURS_UTC: tuple[int, ...] = (0, 6, 12, 18)
ERA5_LAND_RES_DEG: float = 0.1
ERA5_WIND_RES_DEG: float = 0.25
EE_NODATA: float = -9999.0  # value used to unmask sea cells before the export


# -- pure helpers (no Earth Engine) ----------------------------------------


def grid_centres(
    north: float, west: float, south: float, east: float, res: float
) -> tuple[np.ndarray, np.ndarray]:
    """Cell-centre latitudes (north -> south) and longitudes (west -> east).

    Centres snap to the ``res`` lattice, which is where ERA5 places its points.
    """
    def snap(x: float) -> float:
        """Round a coordinate to the nearest point of the ``res`` lattice."""
        return float(np.round(x / res) * res)

    lat0, lat1 = snap(north), snap(south)
    lon0, lon1 = snap(west), snap(east)
    n_lat = int(round((lat0 - lat1) / res)) + 1
    n_lon = int(round((lon1 - lon0) / res)) + 1
    lat = np.round(lat0 - res * np.arange(n_lat), 6)
    lon = np.round(lon0 + res * np.arange(n_lon), 6)
    return lat, lon


def assemble_air_temp(days: np.ndarray, arr: np.ndarray, lat: np.ndarray, lon: np.ndarray) -> xr.Dataset:
    """Daily 2 m temperature (K) as the CDS file lays it out; sea cells NaN."""
    data = np.asarray(arr, dtype=np.float32).copy()
    data[data == np.float32(EE_NODATA)] = np.nan
    return xr.Dataset(
        {"t2m": (("valid_time", "latitude", "longitude"), data)},
        coords={"valid_time": days.astype("datetime64[ns]"), "latitude": lat, "longitude": lon},
    )


def assemble_wind(times: np.ndarray, arr: np.ndarray, lat: np.ndarray, lon: np.ndarray) -> xr.Dataset:
    """6-hourly 100 m wind; ``arr`` holds (u, v) per time step, in that order."""
    arr = np.asarray(arr, dtype=np.float32)
    u, v = arr[0::2], arr[1::2]
    return xr.Dataset(
        {
            "u100": (("valid_time", "latitude", "longitude"), u),
            "v100": (("valid_time", "latitude", "longitude"), v),
        },
        coords={"valid_time": times.astype("datetime64[ns]"), "latitude": lat, "longitude": lon},
    )


def _month_bounds(year: int, month: int) -> tuple[str, str]:
    nxt = f"{year + 1}-01-01" if month == 12 else f"{year}-{month + 1:02d}-01"
    return f"{year}-{month:02d}-01", nxt


# -- Earth Engine calls ------------------------------------------------------


def _export(image, lat: np.ndarray, lon: np.ndarray, res: float) -> np.ndarray:
    """Pixel values of ``image`` on the explicit grid; array shape (bands, lat, lon)."""
    import ee
    from rasterio.io import MemoryFile

    from mal_commonlib.data.loaders.dynamic_world import _ensure_ee

    _ensure_ee()
    grid = {
        "dimensions": {"width": int(len(lon)), "height": int(len(lat))},
        "affineTransform": {
            "scaleX": res, "shearX": 0, "translateX": float(lon[0]) - res / 2,
            "shearY": 0, "scaleY": -res, "translateY": float(lat[0]) + res / 2,
        },
        "crsCode": "EPSG:4326",
    }
    raw = ee.data.computePixels({"expression": image, "fileFormat": "GEO_TIFF", "grid": grid})
    with MemoryFile(raw) as mf, mf.open() as r:
        return r.read().astype(np.float64)


def export_air_temp_month(
    target: pathlib.Path, *, north: float, west: float, south: float, east: float, year: int, month: int
) -> None:
    """Write one month of daily ERA5-Land 2 m temperature (K) to ``target``."""
    import ee

    from mal_commonlib.data.loaders.dynamic_world import _ensure_ee

    _ensure_ee()
    start, end = _month_bounds(year, month)
    ic = ee.ImageCollection(ERA5_LAND_DAILY_COLLECTION).filterDate(start, end).select(ERA5_LAND_T2M_BAND)
    days = np.array(ic.aggregate_array("system:time_start").getInfo(), dtype="datetime64[ms]")
    lat, lon = grid_centres(north, west, south, east, ERA5_LAND_RES_DEG)
    arr = _export(ic.toBands().unmask(EE_NODATA), lat, lon, ERA5_LAND_RES_DEG)
    assemble_air_temp(days, arr, lat, lon).to_netcdf(target)


def export_wind_month(
    target: pathlib.Path,
    *,
    north: float,
    west: float,
    south: float,
    east: float,
    year: int,
    month: int,
    hours: Sequence[int] = ERA5_WIND_HOURS_UTC,
) -> None:
    """Write one month of 6-hourly ERA5 100 m wind to ``target``."""
    import ee

    from mal_commonlib.data.loaders.dynamic_world import _ensure_ee

    _ensure_ee()
    start, end = _month_bounds(year, month)
    ic = ee.ImageCollection(ERA5_HOURLY_COLLECTION).filterDate(start, end).select(list(ERA5_WIND_EE_BANDS))
    ic6 = ic.filter(ee.Filter.Or(*[ee.Filter.calendarRange(h, h, "hour") for h in hours]))
    times = np.array(ic6.aggregate_array("system:time_start").getInfo(), dtype="datetime64[ms]")
    lat, lon = grid_centres(north, west, south, east, ERA5_WIND_RES_DEG)
    arr = _export(ic6.toBands(), lat, lon, ERA5_WIND_RES_DEG)
    if arr.shape[0] != 2 * len(times):
        raise RuntimeError(
            f"Earth Engine returned {arr.shape[0]} bands for {len(times)} time steps "
            f"(expected {2 * len(times)}); refusing to write a misaligned wind file."
        )
    assemble_wind(times, arr, lat, lon).to_netcdf(target)
