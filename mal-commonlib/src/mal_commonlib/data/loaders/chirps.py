"""CHIRPS v3.0 daily precipitation loader (M1.3a, channel: rainfall).

Daily GeoTIFFs at 0.05° (~5 km) resolution.

Public surface:
    load_chirps_rainfall_daily(aoi, *, years, months=None, cache_dir=None,
                               version="v3.0", flavor="rnl") -> xr.DataArray

Source: UCSB Climate Hazards Center CHIRPS (public, no auth). Two versions:

* ``version="v3.0"`` (default). Verified against the real directory listing
  of ``https://data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/`` (2026-11):
  the root holds ``final/`` and ``prelim/``; ``final/`` holds two flavours,
  ``rnl`` (daily timing from ERA5, 1981 to present) and ``sat`` (timing from
  IMERG, 1998 to present); ``prelim/`` holds ``sat`` only. Each flavour has
  one folder per year with one *uncompressed* GeoTIFF per day, 0.05° global
  (7200 x 2400, 60S-60N, float32, LZW, ~12-16 MiB, NO nodata tag: the
  ocean/missing value is -9999).
  URL pattern: ``.../v3.0/daily/final/<flavor>/<YYYY>/chirps-v3.0.<flavor>.<YYYY>.<MM>.<DD>.tif``
  The default flavour is ``rnl`` because it is the only one that covers
  1981-1997 (the Mbita 1999-2000 series needs it).
* ``version="v2.0"``: the previous behaviour, unchanged. Daily gzipped
  GeoTIFFs: ``.../CHIRPS-2.0/global_daily/tifs/p05/<YYYY>/chirps-v2.0.<YYYY>.<MM>.<DD>.tif.gz``
  (CHC retires v2.0 after December 2026; kept for the TP section 11 comparison).

Notes:
    * CHIRPS also publishes per-month NetCDF-4 files at
      https://data.chc.ucsb.edu/products/CHIRPS-2.0/global_daily/netcdf/p05/by_month/...
      but reading those requires ``netCDF4`` or ``h5netcdf``, neither of which
      is a project dependency. v1 therefore uses the daily GeoTIFFs, which
      are readable with the already-installed ``rasterio`` / ``rioxarray``.
    * Returns raw mm per day. The ABM consumes the band in mm: the
      pluvial availability response uses ``pluvial.rain_scale_mm`` and the
      rain-loss response uses ``rain_loss.q_ref`` (both in
      model_constants.yaml), so the band must stay in mm. The suitability
      overlay applies its own min-max normalization at consumption time.
      A previous version of the (now deleted) monthly loader normalized
      the band in [0, 1], which broke the ABM's rain semantics; that
      normalization no longer exists anywhere in the codebase.
    * This loader only emits a single channel (``rainfall``); the M1.3b CLI
      assembles it into the (C_env=4, H, W) env tensor.
"""
from __future__ import annotations

import calendar
import gzip
import os
import pathlib
import shutil
from collections.abc import Sequence
from typing import Callable

import numpy as np
import rasterio
import rioxarray  # noqa: F401 — registers the .rio accessor
import xarray as xr

from mal_commonlib.aoi import AOI
from mal_commonlib.model_constants import model_constant
from mal_commonlib.data.download_files import atomic_target, is_valid_product


CHIRPS_NODATA: float = float(model_constant("ingest", "nodata_sentinel"))
CHIRPS_DAILY_TIF_GZ_TEMPLATE = (
    "https://data.chc.ucsb.edu/products/CHIRPS-2.0/global_daily/tifs/p05/{year}/"
    "chirps-v2.0.{year:04d}.{month:02d}.{day:02d}.tif.gz"
)
# v3.0: uncompressed daily GeoTIFF, folder per flavour and year (verified by
# listing the real directory, see the module docstring).
CHIRPS_V3_DAILY_TIF_TEMPLATE = (
    "https://data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/final/{flavor}/{year:04d}/"
    "chirps-v3.0.{flavor}.{year:04d}.{month:02d}.{day:02d}.tif"
)
CHIRPS_VERSIONS: tuple[str, ...] = ("v2.0", "v3.0")
CHIRPS_V3_FLAVORS: tuple[str, ...] = ("rnl", "sat")
CHIRPS_DEFAULT_VERSION = "v3.0"
CHIRPS_DEFAULT_FLAVOR = "rnl"
# First year of each series: CHIRPS starts in 1981 (rnl, v2.0); sat in 1998 (IMERG).
_CHIRPS_FIRST_YEAR = {("v2.0", None): 1981, ("v3.0", "rnl"): 1981, ("v3.0", "sat"): 1998}
# A global CHIRPS daily file is several MiB; anything below this is an error
# page or a truncated body.
CHIRPS_MIN_FILE_BYTES = 1_000_000


# -- helpers ----------------------------------------------------------------


def _default_cache_dir() -> pathlib.Path:
    """XDG cache dir for CHIRPS downloads: ``$XDG_CACHE_HOME/mal_commonlib/chirps``
    or ``~/.cache/mal_commonlib/chirps`` if the env var is unset."""
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return pathlib.Path(base) / "mal_commonlib" / "chirps"


def _check_version(version: str, flavor: str | None) -> str | None:
    """Validate ``version``/``flavor``; return the flavour that applies (None for v2.0)."""
    if version not in CHIRPS_VERSIONS:
        raise ValueError(f"CHIRPS version must be one of {CHIRPS_VERSIONS}; got {version!r}")
    if version == "v2.0":
        return None
    if flavor not in CHIRPS_V3_FLAVORS:
        raise ValueError(f"CHIRPS v3.0 flavor must be one of {CHIRPS_V3_FLAVORS}; got {flavor!r}")
    return flavor


def _cache_path_aoi(
    cdir: pathlib.Path,
    aoi_slug: str,
    year: int,
    month: int,
    day: int,
    version: str = "v2.0",
    flavor: str | None = None,
) -> pathlib.Path:
    """Cache path for AOI-clipped CHIRPS daily TIF.

    v2.0: ``<cdir>/<aoi_slug>/chirps-v2.0.YYYY.MM.DD.tif`` (unchanged).
    v3.0: ``<cdir>/<aoi_slug>/chirps-v3.0.<flavor>.YYYY.MM.DD.tif``.
    """
    if version == "v3.0":
        name = f"chirps-v3.0.{flavor}.{year:04d}.{month:02d}.{day:02d}.tif"
    else:
        name = f"chirps-v2.0.{year:04d}.{month:02d}.{day:02d}.tif"
    return cdir / aoi_slug / name


def _download_and_clip_to_aoi(
    url: str,
    aoi: AOI,
    dest: pathlib.Path,
    *,
    timeout: int = 120,
    gzipped: bool = True,
    check_size: bool = False,
) -> xr.DataArray:
    """Download a global CHIRPS daily file (.tif.gz for v2.0, plain .tif for
    v3.0), clip to AOI, cache the clipped TIF, clean up the global file."""
    import tempfile

    dest.parent.mkdir(parents=True, exist_ok=True)

    # If already cached (AOI-clipped and valid), just read it
    if is_valid_product(dest, "tif"):
        return _read_chirps_tif_gz(dest, aoi)

    # Download global .gz to temp
    with tempfile.TemporaryDirectory(prefix="chirps_dl_") as tmpdir:
        gz_path = pathlib.Path(tmpdir) / "global.tif.gz"
        tif_path = pathlib.Path(tmpdir) / "global.tif"

        if gzipped:
            _download_to(url, gz_path, check_size=check_size)
            with gzip.open(gz_path, "rb") as f_in, open(tif_path, "wb") as f_out:
                shutil.copyfileobj(f_in, f_out)
            # .gz no longer needed
            gz_path.unlink(missing_ok=True)
        else:
            _download_to(url, tif_path, check_size=check_size)

        # Read global, clip to AOI, write clipped to cache
        da = _read_chirps_tif_gz(tif_path, aoi)
        # Write clipped AOI TIF to cache (float32, with CRS)
        _write_aoi_tif(dest, da, aoi)
        return da


def _write_aoi_tif(path: pathlib.Path, da: xr.DataArray, aoi: AOI) -> None:
    """Write an AOI-clipped DataArray as a GeoTIFF for caching."""
    path.parent.mkdir(parents=True, exist_ok=True)
    h, w = da.shape
    transform = rasterio.transform.from_bounds(*aoi.bbox, w, h)
    profile = {
        "driver": "GTiff",
        "dtype": "float32",
        "count": 1,
        "height": h,
        "width": w,
        "crs": aoi.crs,
        "transform": transform,
        "nodata": CHIRPS_NODATA,
        "tiled": True,
        "compress": "deflate",
    }
    arr = np.asarray(da.values, dtype=np.float32)
    # Replace NaN with nodata sentinel for writing
    arr = np.where(~np.isfinite(arr), np.float32(CHIRPS_NODATA), arr)
    with atomic_target(path) as part, rasterio.open(part, "w", **profile) as dst:
        dst.write(arr, 1)


def _days_in_month(year: int, month: int) -> list[int]:
    """Day-of-month numbers (1..N) of the given calendar month."""
    n = calendar.monthrange(year, month)[1]
    return list(range(1, n + 1))


def _daily_url_for(
    year: int,
    month: int,
    day: int,
    version: str = "v2.0",
    flavor: str | None = None,
) -> str:
    """URL of the CHIRPS daily GeoTIFF for one calendar day.

    v2.0 (default here, as before): the gzipped file. v3.0: the plain file of
    the given ``flavor`` (``rnl`` or ``sat``) in ``final/``.
    """
    flavor = _check_version(version, flavor)
    if version == "v3.0":
        return CHIRPS_V3_DAILY_TIF_TEMPLATE.format(
            flavor=flavor, year=year, month=month, day=day
        )
    return CHIRPS_DAILY_TIF_GZ_TEMPLATE.format(year=year, month=month, day=day)


def _verify_download_size(path: pathlib.Path, expected: int | None) -> None:
    """Raise if ``path`` is smaller than the plausible minimum or differs from
    the server's Content-Length (truncated or error-page body)."""
    size = path.stat().st_size
    if size < CHIRPS_MIN_FILE_BYTES:
        raise OSError(
            f"CHIRPS download {path.name} has {size} bytes, below the "
            f"{CHIRPS_MIN_FILE_BYTES}-byte minimum: truncated or not a raster"
        )
    if expected is not None and size != expected:
        raise OSError(
            f"CHIRPS download {path.name} has {size} bytes; the server "
            f"announced {expected}: truncated transfer"
        )


def _download_to(
    url: str,
    dest: pathlib.Path,
    *,
    timeout: int = 120,
    check_size: bool = False,
) -> pathlib.Path:
    """Stream ``url`` to ``dest`` (skip if already cached).

    ``check_size`` (used for v3.0) verifies the byte count against the
    Content-Length header and a minimum size before the file is accepted.
    """
    import requests

    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    with requests.get(url, stream=True, timeout=timeout, allow_redirects=True) as r:
        r.raise_for_status()
        announced = r.headers.get("Content-Length")
        tmp = dest.with_suffix(dest.suffix + ".part")
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=4 * 1024 * 1024):
                if chunk:
                    f.write(chunk)
        if check_size:
            try:
                _verify_download_size(tmp, int(announced) if announced else None)
            except OSError:
                tmp.unlink(missing_ok=True)
                raise
        shutil.move(str(tmp), str(dest))
    return dest


def _read_chirps_tif_gz(path: pathlib.Path, aoi: AOI) -> xr.DataArray:
    """Open a CHIRPS daily gzipped GeoTIFF, clip to the AOI bbox, return a
    single-band (y, x) DataArray in EPSG:4326 with CHIRPS nodata -> NaN."""
    import rasterio.windows

    with rasterio.open(str(path)) as src:
        if src.count != 1:
            raise ValueError(
                f"CHIRPS daily GeoTIFF {path} has {src.count} bands; expected 1"
            )
        w, s, e, n = aoi.bbox
        # rasterio windows.from_bounds needs the source bounds in source CRS;
        # CHIRPS is in EPSG:4326 and the AOI is EPSG:4326 in the typical v1 case.
        src_crs = src.crs
        aoi_crs = aoi.crs_obj
        if not aoi_crs.equals(src_crs):
            from pyproj import Transformer

            t = Transformer.from_crs(aoi_crs, src_crs, always_xy=True)
            xs = [w, e, e, w]
            ys = [s, s, n, n]
            xs, ys = t.transform(xs, ys)
            w_, s_ = min(xs), min(ys)
            e_, n_ = max(xs), max(ys)
        else:
            w_, s_, e_, n_ = w, s, e, n
        win = rasterio.windows.from_bounds(w_, s_, e_, n_, src.transform)
        win = win.intersection(rasterio.windows.Window(0, 0, src.width, src.height))
        if win.width <= 0 or win.height <= 0:
            raise ValueError(
                f"AOI bbox {aoi.bbox} does not overlap CHIRPS raster bounds "
                f"({src.bounds})"
            )
        arr = src.read(1, window=win)
        transform = src.window_transform(win)
        nodata = src.nodata
    da = xr.DataArray(
        np.asarray(arr, dtype=np.float32),
        dims=("y", "x"),
        coords={
            "y": np.arange(arr.shape[0]) * transform.e + transform.f,
            "x": np.arange(arr.shape[1]) * transform.a + transform.c,
        },
    )
    # CHIRPS masks with the shared NoData sentinel; if the file has no
    # nodata tag, mask the
    # same sentinel value to NaN. Land/ocean mask handled by the loader.
    sentinel = nodata if nodata is not None else CHIRPS_NODATA
    da = da.where(da != sentinel)
    # Attach transform + nodata EXPLICITLY: rioxarray's reproject_match
    # infers them from the 1-D corner coords when absent, and for tight
    # windows (e.g. an 8x11-pixel coastal clip like accra-coastal-test)
    # that inference produced a transform rioxarray treats as misaligned,
    # reprojecting the whole day to 100% NaN (all layers → the NoData sentinel in the
    # runner NC). window_transform(win) is exactly the affine of this read.
    da.rio.write_crs(src_crs, inplace=True)
    da.rio.write_transform(transform, inplace=True)
    da.rio.write_nodata(CHIRPS_NODATA, inplace=True)
    return da


def _ref_grid_for_aoi(aoi: AOI) -> xr.DataArray:
    """Build a 1-pixel reference DataArray in ``aoi.crs`` covering the AOI bbox
    with the shape needed to reproject into. The actual values are unused; only
    the shape/transform/CRS are used by ``rioxarray.reproject_match``."""
    import rasterio.transform

    h, w = aoi.cells_per_side()
    w_, s_, e_, n_ = aoi.bbox
    transform = rasterio.transform.from_bounds(w_, s_, e_, n_, w, h)
    arr = np.zeros((h, w), dtype=np.float32)
    da = xr.DataArray(arr, dims=("y", "x"))
    da.rio.write_crs(aoi.crs_obj, inplace=True)
    da.rio.write_transform(transform, inplace=True)
    return da


def _reproject_to_aoi_grid(
    rain_field: xr.DataArray,
    aoi: AOI,
) -> np.ndarray:
    """Reproject a rain field (EPSG:4326) to the AOI's target grid."""
    ref = _ref_grid_for_aoi(aoi)
    # NOTE: nearest-neighbour, not bilinear. For small coastal AOIs the source
    # windows are tiny (e.g. 8x11 px at 0.05 deg) and mostly ocean nodata; a
    # bilinear blend propagates that nodata (NaN) into every destination cell,
    # producing an all-nodata field. Nearest neighbour keeps the valid land
    # pixels intact and never blends across the nodata boundary.
    rep = rain_field.rio.reproject_match(ref, resampling=rasterio.enums.Resampling.nearest)
    return np.asarray(rep.values, dtype=np.float32)


# -- public API -------------------------------------------------------------


def load_chirps_rainfall_daily(
    aoi: AOI,
    *,
    years: Sequence[int],
    months: Sequence[int] | None = None,
    cache_dir: pathlib.Path | None = None,
    version: str = CHIRPS_DEFAULT_VERSION,
    flavor: str = CHIRPS_DEFAULT_FLAVOR,
    _fetch_daily: Callable[[int, int, int], xr.DataArray] | None = None,
) -> xr.DataArray:
    """Load CHIRPS daily precipitation as a 3-D (time, y, x) array.

    This is the canonical CHIRPS interface: per-day values written into a
    daily NetCDF env file. The historical monthly-total loader
    (``load_chirps_rainfall``) has been deleted; daily rainfall is what the
    ABM's pluvial availability response needs. Each day's values are
    reprojected to the AOI's grid independently.

    Args:
        aoi: the AOI (bbox, CRS, resolution_m, slug).
        years: sequence of years to load.
        months: sequence of 1-indexed months. None = all 12.
        cache_dir: optional local cache for downloaded GeoTIFFs.
        version: "v3.0" (default) or "v2.0" (the previous source, unchanged).
        flavor: v3.0 only: "rnl" (default, 1981 onward) or "sat" (1998 onward).
            Ignored for v2.0.
        _fetch_daily: testing hook (kw-only).

    Returns:
        xr.DataArray with dims (time, y, x), dtype float32, CRS = aoi.crs.
        Values in mm/day. Time coordinate uses ``np.datetime64`` for each
        day across all requested year x month combinations.
    """
    if months is None:
        months = list(range(1, 13))
    flavor_used = _check_version(version, flavor)
    first_year = _CHIRPS_FIRST_YEAR[(version, flavor_used)]

    if _fetch_daily is None:
        cdir = cache_dir if cache_dir is not None else _default_cache_dir()

        def _default_fetch(y: int, m: int, d: int) -> xr.DataArray:
            """Download one CHIRPS day and clip it to the AOI, caching the clipped GeoTIFF."""
            url = _daily_url_for(y, m, d, version, flavor_used)
            dest = _cache_path_aoi(cdir, aoi.slug, y, m, d, version, flavor_used)
            return _download_and_clip_to_aoi(
                url, aoi, dest, gzipped=(version == "v2.0"), check_size=(version == "v3.0")
            )

        fetch = _default_fetch
    else:
        fetch = _fetch_daily

    daily_arrays: list[xr.DataArray] = []
    time_coords: list[np.datetime64] = []

    for year in sorted(years):
        for month in sorted(months):
            if not (1 <= month <= 12):
                raise ValueError(f"month must be in 1..12; got {month}")
            if year < first_year:
                raise ValueError(
                    f"CHIRPS {version}{'.' + flavor_used if flavor_used else ''} "
                    f"starts in {first_year}; got year={year}"
                )

            days = _days_in_month(year, month)
            for d in days:
                raw = fetch(year, month, d)
                reproj = _reproject_to_aoi_grid(raw, aoi)
                nodata_mask = (~np.isfinite(reproj)) | (reproj == CHIRPS_NODATA)
                reproj = np.where(
                    nodata_mask, np.float32(CHIRPS_NODATA), reproj.astype(np.float32)
                )
                da = xr.DataArray(
                    reproj.astype(np.float32)[np.newaxis, :, :],  # (1, y, x)
                    dims=("time", "y", "x"),
                )
                daily_arrays.append(da)
                time_coords.append(
                    np.datetime64(f"{year:04d}-{month:02d}-{d:02d}")
                )

    stacked = xr.concat(daily_arrays, dim="time")
    stacked = stacked.assign_coords(time=time_coords)
    stacked.attrs.update({
        "long_name": f"CHIRPS {version} daily precipitation",
        "units": "mm/day",
        "source": (
            f"CHIRPS {version} daily 0.05°"
            + (f" ({flavor_used})" if flavor_used else "")
        ),
        "chirps_version": version,
        "aoi_slug": aoi.slug,
        "nodata": CHIRPS_NODATA,
    })
    stacked.rio.write_crs(aoi.crs_obj, inplace=True)
    return stacked


def load_chirps_rainfall_daily_v2(
    aoi: AOI,
    *,
    years: Sequence[int],
    months: Sequence[int] | None = None,
    cache_dir: pathlib.Path | None = None,
) -> xr.DataArray:
    """CHIRPS v2.0 daily precipitation (the retired source), for the TP section
    11 comparison against v3.0. Same shape and units as
    ``load_chirps_rainfall_daily``; the result is named ``rainfall`` so the
    runner writes the same NC variable as the default output."""
    out = load_chirps_rainfall_daily(
        aoi, years=years, months=months, cache_dir=cache_dir, version="v2.0"
    )
    return out.rename("rainfall")


DOWNLOADER = {
    "name": "chirps",
    "description": "CHIRPS rainfall: daily precipitation",
    "requires_auth": ["none"],
    "license": "CHIRPS-Cite",
    "attribution": (
        "Funk, C.C., Peterson, P.J., Landsfeld, M.F., et al., 2014, "
        "A quasi-global precipitation time series for drought monitoring: "
        "U.S. Geological Survey Data Series 832, 4 p. Data: UCSB Climate "
        "Hazards Center (CHIRPS v3.0 by default; v2.0 selectable)."
    ),
    "is_time_series": True,
    "outputs": {
        # Default (v3.0, flavor rnl). ``v2_rainfall_daily`` is NOT in the ABM
        # download profile (registry.abm_default_outputs); request it with
        # ``--outputs v2_rainfall_daily``. Its name does not start with
        # ``rainfall_daily`` so the conventional-name globs of
        # ``register_existing`` never confuse the two files.
        "rainfall_daily": load_chirps_rainfall_daily,
        "v2_rainfall_daily": load_chirps_rainfall_daily_v2,
    },
    "formats": {
        "rainfall_daily": "daily",
        "v2_rainfall_daily": "daily",
    },
    "manifest_keys": {
        "rainfall_daily": "chirps_rainfall_daily",
        "v2_rainfall_daily": "chirps_rainfall_daily_v2",
    },
    "versions": {
        "rainfall_daily": "v3.0",
        "v2_rainfall_daily": "v2.0",
    },
}


__all__ = [
    "load_chirps_rainfall_daily",
    "load_chirps_rainfall_daily_v2",
    "CHIRPS_NODATA",
    "CHIRPS_VERSIONS",
    "CHIRPS_V3_FLAVORS",
    "DOWNLOADER",
]
