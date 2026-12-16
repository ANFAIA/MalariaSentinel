"""Google Dynamic World V1 land-cover loader (contract v3.0 source).

Replaces the ESA WorldCover source (2020/2021 only, retired with commit
history) with Dynamic World V1 on Google Earth Engine:

    ImageCollection: GOOGLE/DYNAMICWORLD/V1  (Brown et al. 2022, Sci Data)
    Coverage:        global, 2015-06-27 → today, ~2-5 day cadence (Sentinel-2)
    License:         CC BY 4.0; contains modified Copernicus Sentinel data

Contract v3.0 consumes ONE static plane per feature column. The agreed
composition (user decision 2026-10-17, option A) is a per-YEAR modal label
composite:

    for each run year Y:
        label[i,j] = mode of DW "label" over all S2 passes in Y
        (cloudy passes contribute transient labels that lose the vote)
    then within each 1 km AOI cell, the AREAL FRACTION of pixels whose modal
    label belongs to each feature column — the exact same semantics the
    WorldCover loader had (areal fraction of a hard label), so the H mapping,
    the C++ mirror and every calibration constant keep their meaning.
    When the run spans several years, the per-year fraction planes are
    averaged (mean of fractions) into a single plane.

Dynamic World label codes (9 classes):
    0 water  1 trees  2 grass  3 flooded_vegetation  4 crops
    5 shrub_and_scrub  6 built  7 bare  8 snow_and_ice

Earth Engine auth: OAuth interactive (user decision 2026-10-17). The loader
calls ``ee.Initialize(project=EE_PROJECT_ID)``; without stored credentials
(~/.config/earthengine/credentials) it raises with the one-line fix:
``earthengine authenticate --project=EE_PROJECT_ID``.
"""
from __future__ import annotations

import io
import json
import logging
import math
from pathlib import Path
from typing import TYPE_CHECKING, Iterable, Sequence

import numpy as np
import rasterio
import rioxarray  # noqa: F401 — registers the .rio accessor
import xarray as xr
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject

from mal_commonlib.model_constants import model_constant
from mal_commonlib.data.download_files import ensure_product, is_valid_product

if TYPE_CHECKING:
    from mal_commonlib.aoi import AOI

log = logging.getLogger(__name__)

# Earth Engine project registered for Earth Engine access (user-provided).
EE_PROJECT_ID = "psyched-signal-437808-a7"

_EE_COLLECTION = "GOOGLE/DYNAMICWORLD/V1"

# Native request scale for the modal-label raster. Dynamic World is 10 m;
# 100 m sampling is 100x cheaper and the 1 km aggregation smooths it anyway.
_REQUEST_SCALE_M = 100.0

# Max pixels per getDownloadURL request side (EE caps GeoTIFF exports;
# stay well under). At 100 m, 2000 px = 200 km tiles.
_TILE_MAX_PX = 2000

# --- Dynamic World label codes -------------------------------------------
DW_WATER = 0
DW_TREES = 1
DW_GRASS = 2
DW_FLOODED_VEGETATION = 3
DW_CROPS = 4
DW_SHRUB_SCRUB = 5
DW_BUILT = 6
DW_BARE = 7
DW_SNOW_ICE = 8

DW_LABEL_NAMES: dict[int, str] = {
    DW_WATER: "water",
    DW_TREES: "trees",
    DW_GRASS: "grass",
    DW_FLOODED_VEGETATION: "flooded_vegetation",
    DW_CROPS: "crops",
    DW_SHRUB_SCRUB: "shrub_and_scrub",
    DW_BUILT: "built",
    DW_BARE: "bare",
    DW_SNOW_ICE: "snow_and_ice",
}

# Contract feature-class mapping (same areal-fraction semantics as the
# retired WorldCover FEATURE_CLASSES):
#   built   <- DW built (was WC 50)
#   wetland <- DW flooded_vegetation (was WC 90 + 95)
#   crop    <- DW crops (was WC 40)
#   open_plus_water <- grass + shrub + bare + water (was WC 20/30/60/100/80)
FEATURE_CLASSES: dict[str, tuple[int, ...]] = {
    "lc_built": (DW_BUILT,),
    "lc_wetland": (DW_FLOODED_VEGETATION,),
    "lc_crop": (DW_CROPS,),
    "lc_open_plus_water": (DW_GRASS, DW_SHRUB_SCRUB, DW_BARE, DW_WATER),
}
FEATURE_NAMES: tuple[str, ...] = tuple(FEATURE_CLASSES)

MIN_YEAR: int = 2015  # DW record starts 2015-06-27

# NoData sentinel shared with the engine: model_constants.yaml: ingest.*
# (read-only accessor; validation lives in mal-core, R2).
NODATA_OUT = float(model_constant("ingest", "nodata_sentinel"))
NODATA_OUT_INT = int(model_constant("ingest", "nodata_sentinel_int"))
VALID_COUNT_EPSILON = float(model_constant("ingest", "valid_count_epsilon"))

ATTRIBUTION = (
    "Dynamic World V1 (Brown et al. 2022, doi:10.1038/s41597-022-01307-4) "
    "© Google, CC BY 4.0; contains modified Copernicus Sentinel data [Year]."
)


def _ensure_ee():
    """Import and initialize Earth Engine (OAuth credentials on this machine).

    Raises a RuntimeError with the fix when no stored credentials exist —
    the loader never triggers the interactive browser flow silently.
    """
    import ee
    from ee import oauth as _ee_oauth

    # nono sandbox gotcha: ee/oauth.get_appdefault_project probes
    # ~/.config/gcloud/application_default_credentials.json for an optional
    # quota_project_id and only catches FileNotFoundError; under the sandbox
    # the open() raises PermissionError (the dir is in the required
    # deny_credentials group) and ee.Initialize hard-crashes even though the
    # earthengine credentials file is readable. Shim: treat any OSError as
    # "no quota project" — the EE refresh token carries no project anyway.
    if not getattr(_ee_oauth, "_nono_safe_appdefault", False):
        _orig = _ee_oauth.get_appdefault_project

        def _safe_appdefault_project() -> str | None:
            """Return the Google Cloud quota project for Earth Engine, or None when it cannot be read."""
            try:
                return _orig()
            except OSError:
                return None

        _safe_appdefault_project.__nono_patched__ = True  # type: ignore[attr-defined]
        _ee_oauth.get_appdefault_project = _safe_appdefault_project
        _ee_oauth._nono_safe_appdefault = True  # type: ignore[attr-defined]

    try:
        ee.Initialize(project=EE_PROJECT_ID)
    except Exception as exc:  # ee.EEException: not registered / no creds
        raise RuntimeError(
            "Earth Engine is not authenticated for project "
            f"{EE_PROJECT_ID!r}. Fix once in any terminal:\n"
            f"    earthengine authenticate\n"
            "(or: python -c \"import ee; ee.Authenticate()\") — the stored "
            "OAuth token is then reused non-interactively. "
            f"Original error: {exc}"
        ) from exc
    return ee


def _aoi_bbox_wgs84(aoi: "AOI") -> tuple[float, float, float, float]:
    """Return (W, S, E, N) in WGS-84 degrees. Reprojects if needed."""
    import pyproj

    if str(aoi.crs_obj).upper() in {"EPSG:4326", "WGS84", "4326"}:
        return aoi.bbox
    t = pyproj.Transformer.from_crs(aoi.crs, "EPSG:4326", always_xy=True)
    w, s, e, n = aoi.bbox
    w, s = t.transform(w, s)
    e, n = t.transform(e, n)
    return (float(w), float(s), float(e), float(n))


def _ensure_cache_dir(cache_dir: Path | None) -> Path:
    """Resolve and create the cache directory that holds the Dynamic World label tiles."""
    base = Path(cache_dir) if cache_dir is not None else (
        Path.home() / ".cache" / "mal_commonlib" / "dynamic_world"
    )
    base.mkdir(parents=True, exist_ok=True)
    return base


def _tile_bounds(
    bbox: tuple[float, float, float, float],
    scale_m: float,
    max_px: int = _TILE_MAX_PX,
) -> list[tuple[float, float, float, float]]:
    """Split a WGS-84 bbox into (w, s, e, n) tiles of <= max_px * scale m.

    Uses a degree approximation for the tile span (constant per latitude
    span is not needed for cache-keying or EE limits).
    """
    w, s, e, n = bbox
    span_deg = (scale_m * max_px) / 111_320.0
    nx = max(1, math.ceil((e - w) / span_deg))
    ny = max(1, math.ceil((n - s) / span_deg))
    dx = (e - w) / nx
    dy = (n - s) / ny
    tiles: list[tuple[float, float, float, float]] = []
    for j in range(ny):
        for i in range(nx):
            tiles.append(
                (w + i * dx, s + j * dy, w + (i + 1) * dx, s + (j + 1) * dy)
            )
    return tiles


def _year_mode_label_tifs(
    year: int,
    bbox: tuple[float, float, float, float],
    cache_dir: Path,
) -> list[Path]:
    """Download (and cache) the per-year modal-label GeoTIFF tiles.

    Returns the tile file paths in row-major order matching _tile_bounds.
    """
    import requests

    ee = _ensure_ee()
    region = ee.Geometry.Rectangle([bbox[0], bbox[1], bbox[2], bbox[3]])

    tiles = _tile_bounds(bbox, _REQUEST_SCALE_M)
    paths: list[Path] = []
    for idx, (tw, ts, te, tn) in enumerate(tiles):
        key = (
            f"dw_label_mode_{year}_"
            f"{tw:.3f}_{ts:.3f}_{te:.3f}_{tn:.3f}.tif"
        )
        path = cache_dir / key
        paths.append(path)
        if is_valid_product(path, "tif"):
            continue

        coll = (
            ee.ImageCollection(_EE_COLLECTION)
            .filterBounds(region)
            .filterDate(f"{year}-01-01", f"{year + 1}-01-01")
            .select("label")
        )
        n_img = coll.size().getInfo()
        if n_img == 0:
            raise FileNotFoundError(
                f"No Dynamic World images for year={year} bbox={bbox}"
            )
        mode_img = coll.mode()
        url = mode_img.getDownloadURL(
            {
                "scale": _REQUEST_SCALE_M,
                "crs": "EPSG:4326",
                "region": ee.Geometry.Rectangle([tw, ts, te, tn]),
                "format": "GEO_TIFF",
            }
        )
        resp = requests.get(url, timeout=600)
        resp.raise_for_status()
        ensure_product(path, "tif", lambda part, body=resp.content: part.write_bytes(body))
        log.info(
            "dynamic_world: cached %s (%d imgs, tile %d/%d)",
            path.name, n_img, idx + 1, len(tiles),
        )
    return paths


def _read_tile(path: Path) -> tuple[np.ndarray, rasterio.Affine, object]:
    """Read band 1 of a cached label GeoTIFF; returns (labels, affine transform, CRS), masked pixels filled with 0."""
    with rasterio.open(path) as src:
        arr = src.read(1)
        if hasattr(arr, "filled"):
            arr = np.ma.filled(arr, arr.dtype.type(0))
        return arr, src.transform, src.crs


def _year_fraction_planes(
    year: int,
    bbox: tuple[float, float, float, float],
    ref_transform: rasterio.Affine,
    dst_crs: object,
    shape: tuple[int, int],
    cache_dir: Path,
) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Per-year areal-fraction planes on the AOI grid from cached tiles."""
    H, W = shape
    feed_names = sorted(
        {c for classes in FEATURE_CLASSES.values() for c in classes}
    )
    class_sums: dict[int, np.ndarray] = {
        c: np.zeros((H, W), dtype=np.float32) for c in feed_names
    }
    valid_count = np.zeros((H, W), dtype=np.float32)

    for path in _year_mode_label_tifs(year, bbox, cache_dir):
        raw, win_transform, src_crs = _read_tile(path)
        h, w = raw.shape
        tile_valid = np.zeros((H, W), dtype=np.float32)
        reproject(
            source=np.ones((h, w), dtype=np.float32),
            destination=tile_valid,
            src_transform=win_transform,
            src_crs=src_crs,
            dst_transform=ref_transform,
            dst_crs=dst_crs,
            resampling=Resampling.average,
        )
        for class_code in feed_names:
            class_layer = (raw == class_code).astype(np.float32)
            tile_frac = np.zeros((H, W), dtype=np.float32)
            reproject(
                source=class_layer,
                destination=tile_frac,
                src_transform=win_transform,
                src_crs=src_crs,
                dst_transform=ref_transform,
                dst_crs=dst_crs,
                resampling=Resampling.average,
            )
            class_sums[class_code] += tile_frac
        valid_count += tile_valid

    data: dict[str, np.ndarray] = {}
    for feature in FEATURE_NAMES:
        acc = np.zeros((H, W), dtype=np.float32)
        for class_code in FEATURE_CLASSES[feature]:
            acc = acc + class_sums[class_code]
        frac = np.where(
            valid_count > 0,
            acc / np.maximum(valid_count, VALID_COUNT_EPSILON),
            NODATA_OUT,
        ).astype(np.float32)
        frac = np.clip(np.where(frac == NODATA_OUT, frac, frac.clip(0.0, 1.0)),
                       0.0, 1.0)
        frac[valid_count <= 0] = NODATA_OUT
        data[feature] = frac
    return data, valid_count


def load_dw_class_fractions(
    aoi: "AOI",
    *,
    years: Sequence[int],
    months: Sequence[int] | None = None,  # runner kwarg; ignored (annual mode)
    cache_dir: Path | None = None,
) -> xr.Dataset:
    """Per-year Dynamic World modal-label fractions on the AOI grid.

    Args:
        aoi: the AOI.
        years: run years to composite (one modal-label composite each).
            The returned dataset has a ``time`` dim with one frame per year
            (Jan 1 of that year); the ingest averages the frames into the
            single static plane of the contract.
        cache_dir: local cache root for the modal-label tiles (default
            ``~/.cache/mal_commonlib/dynamic_world``).

    Returns:
        ``xr.Dataset`` dims (time, y, x) with variables ``lc_built``,
        ``lc_wetland``, ``lc_crop``, ``lc_open_plus_water`` (float32,
        [0,1], ``ingest.nodata_sentinel`` NoData), CRS = aoi.crs.
    """
    if not years:
        raise ValueError("load_dw_class_fractions needs at least one year")
    if min(years) < MIN_YEAR:
        raise ValueError(
            f"Dynamic World record starts {MIN_YEAR}-06-27; got {min(years)}"
        )

    bbox = _aoi_bbox_wgs84(aoi)
    if not all(np.isfinite(b) for b in bbox):
        raise ValueError(f"AOI bbox has non-finite values: {bbox}")

    cache = _ensure_cache_dir(cache_dir)
    H, W = aoi.cells_per_side()
    ref_transform = from_bounds(*aoi.bbox, int(W), int(H))

    frames: list[xr.Dataset] = []
    for year in sorted(set(int(y) for y in years)):
        data, _ = _year_fraction_planes(
            year, bbox, ref_transform, aoi.crs_obj, (int(H), int(W)), cache
        )
        ds = xr.Dataset(
            {name: xr.DataArray(arr, dims=("y", "x"), name=name)
             for name, arr in data.items()},
            attrs={
                "contract": "habitat-v3.0-statics",
                "source": f"Dynamic World V1 modal label, year {year} (GEE)",
                "resolution_m": _REQUEST_SCALE_M,
                # netCDF attrs cannot hold dicts — serialize as JSON.
                "class_map": json.dumps(
                    {k: list(v) for k, v in FEATURE_CLASSES.items()}
                ),
                "attribution": ATTRIBUTION.replace("[Year]", str(year)),
                "nodata": NODATA_OUT,
            },
        )
        ds = ds.assign_coords(time=np.datetime64(f"{year}-01-01", "D"))
        ds.rio.write_crs(aoi.crs_obj, inplace=True)
        ds.rio.write_transform(
            from_bounds(*aoi.bbox, *aoi.cells_per_side()), inplace=True
        )
        for name in data:
            ds[name].rio.write_nodata(NODATA_OUT, inplace=True)
        frames.append(ds)

    out = xr.concat(frames, dim="time")
    out.attrs.update(frames[0].attrs)
    out.attrs["source"] = (
        "Dynamic World V1 modal label per year, averaged over "
        f"{[int(y) for y in sorted(set(int(y) for y in years))]} (GEE)"
    )
    return out


def load_dw_label_mode(
    aoi: "AOI",
    *,
    year: int,
    cache_dir: Path | None = None,
) -> xr.DataArray:
    """Dominant-class Dynamic World raster on the AOI grid (shared utility).

    Same role the retired ``load_worldcover_landcover`` had for independent
    consumers (the wildlife host proxy loader maps the label raster through
    a suitability table). NOT part of the habitat contract — the habitat
    ingest consumes ``load_dw_class_fractions`` only.

    Returns:
        xr.DataArray dims (y, x), dtype int32, CRS = aoi.crs, values are
        Dynamic World label codes 0-8. ``ingest.nodata_sentinel_int`` NoData.
    """
    bbox = _aoi_bbox_wgs84(aoi)
    if not all(np.isfinite(b) for b in bbox):
        raise ValueError(f"AOI bbox has non-finite values: {bbox}")

    cache = _ensure_cache_dir(cache_dir)
    H, W = aoi.cells_per_side()
    ref_transform = from_bounds(*aoi.bbox, int(W), int(H))

    vote = np.full((H, W), -1, dtype=np.int32)
    votes_acc = np.zeros((H, W, 9), dtype=np.float32)
    valid = np.zeros((H, W), dtype=np.float32)
    for path in _year_mode_label_tifs(year, bbox, cache):
        raw, win_transform, src_crs = _read_tile(path)
        h, w = raw.shape
        tile_valid = np.zeros((H, W), dtype=np.float32)
        reproject(
            source=np.ones((h, w), dtype=np.float32),
            destination=tile_valid,
            src_transform=win_transform,
            src_crs=src_crs,
            dst_transform=ref_transform,
            dst_crs=aoi.crs_obj,
            resampling=Resampling.nearest,
        )
        for code in range(9):
            layer = (raw == code).astype(np.float32)
            plane = np.zeros((H, W), dtype=np.float32)
            reproject(
                source=layer,
                destination=plane,
                src_transform=win_transform,
                src_crs=src_crs,
                dst_transform=ref_transform,
                dst_crs=aoi.crs_obj,
                resampling=Resampling.average,
            )
            votes_acc[:, :, code] = np.maximum(
                votes_acc[:, :, code], plane * (tile_valid > 0)
            )
        valid = np.maximum(valid, tile_valid)

    covered = valid > 0
    if covered.any():
        vote[covered] = np.argmax(votes_acc[covered], axis=-1).astype(np.int32)
    vote[~covered] = NODATA_OUT_INT

    da = xr.DataArray(vote, dims=("y", "x"), name="label")
    da.rio.write_crs(aoi.crs_obj, inplace=True)
    da.rio.write_transform(
        from_bounds(*aoi.bbox, *aoi.cells_per_side()), inplace=True
    )
    da.rio.write_nodata(NODATA_OUT_INT, inplace=True)
    da.attrs["source"] = f"Dynamic World V1 modal label {year} (GEE)"
    da.attrs["attribution"] = ATTRIBUTION.replace("[Year]", str(year))
    return da


# ---------------------------------------------------------------------------
# 100 m block counts (plan charcas-individuales, TP section 7, DIP section 2/4)
# ---------------------------------------------------------------------------
#
# Output contract: for each 100 m block of the FIXED geographic grid of step
# ``pools.block_degrees`` (0.0009 deg), anchored at 0 deg lon/lat (NOT at the
# AOI bbox),
#
#     ix = floor(lon / block_degrees)      iy = floor(lat / block_degrees)
#
# nine uint8 counts (0-100): how many of the 10 m pixels of the block carry
# each Dynamic World class (0 water, 1 trees, 2 grass, 3 flooded vegetation,
# 4 crops, 5 shrub and scrub, 6 built, 7 bare, 8 snow and ice). A block is
# ``SUB_PER_BLOCK x SUB_PER_BLOCK`` = 10 x 10 pixels of ``block_degrees/10``
# (0.00009 deg ~ 10 m), so a block that is completely covered by valid land
# sums to EXACTLY 100. Open-sea pixels (coast mask) and no-data pixels are
# excluded from all nine planes: the counts of a block sum to <= 100.
#
# Two routes produce the counts:
#
# * ``class_counts_from_label_raster`` (pure numpy, testable offline): takes a
#   10 m label raster (any geographic grid whose pixel is ~10 m), resamples it
#   by nearest neighbour onto the exact 10 x 10 sub-grid of every block and
#   counts. This is the reference semantics.
# * ``load_dw_class_counts_100m`` (Earth Engine): per-class area fractions with
#   ``reduceResolution`` from the 10 m label onto the 0.0009 deg grid, rounded
#   to integer counts by largest-remainder apportionment so that a fully
#   covered block sums to exactly 100. NOT TESTED HERE: it needs Earth Engine
#   credentials and quota; only its pure-numpy post-processing
#   (``apportion_counts``, ``apply_block_land_fraction``) is unit tested.
#
# PLAN B (documented, not implemented as a switch): if the Earth Engine quota
# or run time at 10 m is not enough, sample the modal label every 100 m
# (as ``load_dw_class_fractions`` does at ``_REQUEST_SCALE_M``) and aggregate
# the samples of each block (~1 sample per block) into pseudo-counts with a
# declared standard error (~0.046 for a fraction of 0.3 with ~100 samples).
# Every consumer reads the same artefact, so the switch only changes this
# loader.

DW_N_CLASSES = 9
SUB_PER_BLOCK = 10  # 10 m pixels per 100 m block side
BLOCK_PIXELS = SUB_PER_BLOCK * SUB_PER_BLOCK  # 100
DW_COUNT_CLASS_NAMES: tuple[str, ...] = (
    "water", "trees", "grass", "flooded_vegetation", "crops",
    "shrub", "built", "bare", "snow_ice",
)
_BLOCK_EDGE_EPS = 1e-9  # tolerance of lon/block_degrees against an exact integer


def default_block_degrees() -> float:
    """``pools.block_degrees`` from the model constants (0.0009)."""
    return float(model_constant("pools", "block_degrees"))


def block_index_range(
    bbox: tuple[float, float, float, float],
    block_degrees: float | None = None,
) -> tuple[int, int, int, int]:
    """Block indices ``(ix0, iy0, ix1, iy1)`` (inclusive) covering a WGS-84 bbox.

    ``ix = floor(lon / block_degrees)``; the east/north edge belongs to the
    next block, so the last index is ``ceil(e / b) - 1``.
    """
    b = default_block_degrees() if block_degrees is None else float(block_degrees)
    w, s, e, n = bbox
    ix0 = math.floor(w / b + _BLOCK_EDGE_EPS)
    iy0 = math.floor(s / b + _BLOCK_EDGE_EPS)
    ix1 = max(ix0, math.ceil(e / b - _BLOCK_EDGE_EPS) - 1)
    iy1 = max(iy0, math.ceil(n / b - _BLOCK_EDGE_EPS) - 1)
    return int(ix0), int(iy0), int(ix1), int(iy1)


def class_counts_from_label_raster(
    labels: np.ndarray,
    *,
    west: float,
    north: float,
    pixel_deg_x: float,
    pixel_deg_y: float | None = None,
    block_degrees: float | None = None,
    ix0: int | None = None,
    iy0: int | None = None,
    n_block_x: int | None = None,
    n_block_y: int | None = None,
    sea_mask: np.ndarray | None = None,
    nodata: int | None = None,
    row_chunk_blocks: int = 64,
) -> tuple[np.ndarray, int, int]:
    """Per-class pixel counts of a 10 m label raster on the fixed 100 m block grid.

    Args:
        labels: ``(H, W)`` integer raster of Dynamic World labels 0-8, row 0 =
            north, geographic CRS, pixel ~10 m. Values outside 0-8 and
            ``nodata`` are no-data.
        west, north: lon/lat of the raster's upper-left corner (degrees).
        pixel_deg_x, pixel_deg_y: pixel size in degrees (``pixel_deg_y``
            defaults to ``pixel_deg_x``).
        block_degrees: block step (default ``pools.block_degrees``).
        ix0, iy0, n_block_x, n_block_y: block window of the output; default =
            all blocks that intersect the raster (``block_index_range``).
        sea_mask: optional ``(H, W)`` boolean raster on the same grid, True =
            open sea (coast mask). Those pixels are excluded from all nine
            planes. Land water (lakes, rivers) is NOT masked.
        nodata: extra label value to treat as no data (besides values outside
            0-8).
        row_chunk_blocks: block rows processed per chunk (memory bound).

    Returns:
        ``(counts, ix0, iy0)``: ``counts`` is ``(block_y, block_x, 9)`` uint8
        with block row 0 the SOUTHERNMOST (``iy0``) and ``block_x`` growing
        east, exactly the artefact layout; each block sums to <= 100 and a
        block whose 100 sub-pixels are all valid land sums to exactly 100.

    Method: every block is split into 10 x 10 sub-pixels of
    ``block_degrees / 10``; each sub-pixel takes the label of the raster pixel
    that contains its centre (nearest neighbour; identity when the raster is
    already on that grid). Sub-pixels outside the raster, in the sea mask or
    with no-data labels are dropped.
    """
    labels = np.asarray(labels)
    if labels.ndim != 2:
        raise ValueError(f"labels must be 2-D (H, W); got shape {labels.shape}")
    H, W = labels.shape
    b = default_block_degrees() if block_degrees is None else float(block_degrees)
    dx = float(pixel_deg_x)
    dy = float(pixel_deg_x if pixel_deg_y is None else pixel_deg_y)
    if dx <= 0 or dy <= 0 or b <= 0:
        raise ValueError("pixel size and block_degrees must be positive")
    if sea_mask is not None and np.asarray(sea_mask).shape != labels.shape:
        raise ValueError("sea_mask must have the same shape as labels")

    east = west + W * dx
    south = north - H * dy
    if ix0 is None or iy0 is None or n_block_x is None or n_block_y is None:
        bx0, by0, bx1, by1 = block_index_range((west, south, east, north), b)
        ix0 = bx0 if ix0 is None else ix0
        iy0 = by0 if iy0 is None else iy0
        n_block_x = (bx1 - ix0 + 1) if n_block_x is None else n_block_x
        n_block_y = (by1 - iy0 + 1) if n_block_y is None else n_block_y

    sub = b / SUB_PER_BLOCK
    counts = np.zeros((n_block_y, n_block_x, DW_N_CLASSES), dtype=np.uint8)

    # Sub-pixel centres along x (shared by all chunks).
    sx = (ix0 * b) + (np.arange(n_block_x * SUB_PER_BLOCK) + 0.5) * sub
    col = np.floor((sx - west) / dx).astype(np.int64)
    col_ok = (col >= 0) & (col < W)
    col = np.clip(col, 0, W - 1)

    for by_start in range(0, n_block_y, row_chunk_blocks):
        by_stop = min(n_block_y, by_start + row_chunk_blocks)
        # sub-pixel centres along y, south -> north inside the chunk
        sy = ((iy0 + by_start) * b) + (
            np.arange((by_stop - by_start) * SUB_PER_BLOCK) + 0.5
        ) * sub
        row = np.floor((north - sy) / dy).astype(np.int64)
        row_ok = (row >= 0) & (row < H)
        row = np.clip(row, 0, H - 1)

        sampled = labels[np.ix_(row, col)]
        valid = row_ok[:, None] & col_ok[None, :]
        valid &= (sampled >= 0) & (sampled < DW_N_CLASSES)
        if nodata is not None:
            valid &= sampled != nodata
        if sea_mask is not None:
            valid &= ~np.asarray(sea_mask, dtype=bool)[np.ix_(row, col)]

        nby = by_stop - by_start
        for c in range(DW_N_CLASSES):
            hit = (valid & (sampled == c)).reshape(
                nby, SUB_PER_BLOCK, n_block_x, SUB_PER_BLOCK
            )
            counts[by_start:by_stop, :, c] = hit.sum(axis=(1, 3), dtype=np.int64)
    return counts, int(ix0), int(iy0)


def apportion_counts(fractions: np.ndarray, total: int = BLOCK_PIXELS) -> np.ndarray:
    """Integer counts from per-class area fractions, by largest remainder.

    ``fractions`` has shape ``(..., 9)`` with the AREA FRACTION of each class
    in the block (relative to the whole block, no-data counted as 0), as the
    Earth Engine ``reduceResolution`` mean gives. The number of valid pixels is
    ``T = round(total * sum(fractions))``; the nine counts are the floors of
    ``total * fraction`` plus one extra pixel to the classes with the largest
    remainders until they add up to ``T``. A fully covered block (sum of
    fractions 1) therefore sums to exactly ``total``; ``T`` never exceeds
    ``total``. Returns uint8.
    """
    f = np.clip(np.nan_to_num(np.asarray(fractions, dtype=np.float64)), 0.0, None)
    raw = f * total
    base = np.floor(raw + 1e-9)
    target = np.minimum(np.rint(raw.sum(axis=-1)), total).astype(np.int64)
    missing = target - base.sum(axis=-1).astype(np.int64)
    rem = raw - base
    # rank of each class by remainder, largest first (stable: lower class wins ties)
    order = np.argsort(-rem, axis=-1, kind="stable")
    rank = np.empty_like(order)
    np.put_along_axis(
        rank, order, np.broadcast_to(np.arange(f.shape[-1]), f.shape).copy(), axis=-1
    )
    extra = (rank < np.clip(missing, 0, None)[..., None]).astype(np.float64)
    out = base + extra
    # a negative ``missing`` (round-off) removes from the largest classes
    neg = missing < 0
    if neg.any():
        for idx in zip(*np.nonzero(neg)):
            k = int(-missing[idx])
            while k > 0:
                j = int(np.argmax(out[idx]))
                out[idx + (j,)] -= 1
                k -= 1
    return np.clip(out, 0, total).astype(np.uint8)


def apply_block_land_fraction(counts: np.ndarray, land_fraction: np.ndarray) -> np.ndarray:
    """Apply a block-level coast mask to the nine count planes.

    Used by the Earth Engine route, where the sea cannot be masked per 10 m
    pixel locally. ``land_fraction`` ``(block_y, block_x)`` in [0, 1] is the
    fraction of each block covered by land (GSHHG). The valid pixels of a block
    are limited to ``round(100 * land_fraction)``; the excess is removed from
    WATER first (Dynamic World paints the sea as class 0, so the sea must not
    produce water) and, if water is not enough, from the other classes in
    proportion to their counts. A block with ``land_fraction == 0`` ends all
    zeros. Returns uint8.
    """
    c = np.asarray(counts, dtype=np.int64).copy()
    lf = np.clip(np.asarray(land_fraction, dtype=np.float64), 0.0, 1.0)
    cap = np.rint(BLOCK_PIXELS * lf).astype(np.int64)
    excess = c.sum(axis=-1) - cap
    for idx in zip(*np.nonzero(excess > 0)):
        k = int(excess[idx])
        take = min(k, int(c[idx + (DW_WATER,)]))
        c[idx + (DW_WATER,)] -= take
        k -= take
        while k > 0:
            j = int(np.argmax(c[idx]))
            if c[idx + (j,)] <= 0:
                break
            c[idx + (j,)] -= 1
            k -= 1
    return c.astype(np.uint8)


def _year_block_fraction_tifs(
    year: int,
    block_window: tuple[int, int, int, int],
    block_degrees: float,
    cache_dir: Path,
) -> tuple[list[Path], list[tuple[int, int, int, int]]]:
    """Earth Engine route: download per-class block area fractions for ``year``.

    For every class ``c`` the 10 m modal label of the year is turned into the
    binary image ``label == c`` (no data -> 0) and reduced with
    ``reduceResolution(ee.Reducer.mean())`` onto the block grid, expressed as
    ``crsTransform = [b, 0, 0, 0, -b, 0]`` in EPSG:4326: pixel edges fall on
    multiples of ``block_degrees``, anchored at 0 deg. The nine bands are
    downloaded as one float32 GeoTIFF per tile. Returns the tile paths and
    each tile's ``(ix0, iy0, nx, ny)`` block window.

    Not covered by the offline tests (needs Earth Engine credentials).
    """
    import requests

    ee = _ensure_ee()
    ix0, iy0, ix1, iy1 = block_window
    b = block_degrees
    region_all = ee.Geometry.Rectangle([ix0 * b, iy0 * b, (ix1 + 1) * b, (iy1 + 1) * b])
    coll = (
        ee.ImageCollection(_EE_COLLECTION)
        .filterBounds(region_all)
        .filterDate(f"{year}-01-01", f"{year + 1}-01-01")
        .select("label")
    )
    if coll.size().getInfo() == 0:
        raise FileNotFoundError(f"No Dynamic World images for year={year}")
    label = coll.mode().setDefaultProjection(coll.first().projection())
    bands = [
        label.eq(c).unmask(0).rename(f"c{c}").toFloat() for c in range(DW_N_CLASSES)
    ]
    stack = ee.Image.cat(bands).reduceResolution(
        reducer=ee.Reducer.mean(), maxPixels=1024
    ).reproject(crs="EPSG:4326", crsTransform=[b, 0, 0, 0, -b, 0])

    tile_blocks = max(1, _TILE_MAX_PX // 4)  # blocks per tile side (bands x 9 stay small)
    paths: list[Path] = []
    windows: list[tuple[int, int, int, int]] = []
    for ty in range(iy0, iy1 + 1, tile_blocks):
        for tx in range(ix0, ix1 + 1, tile_blocks):
            nx = min(tile_blocks, ix1 + 1 - tx)
            ny = min(tile_blocks, iy1 + 1 - ty)
            path = cache_dir / f"dw_block_frac_{year}_{tx}_{ty}_{nx}_{ny}.tif"
            paths.append(path)
            windows.append((tx, ty, nx, ny))
            if is_valid_product(path, "tif"):
                continue
            # The window is fixed by crs_transform (north-west corner) plus
            # dimensions. Passing a region as well made Earth Engine add a
            # row or column when its edges fall on pixel boundaries.
            url = stack.getDownloadURL(
                {
                    "dimensions": f"{nx}x{ny}",
                    "crs": "EPSG:4326",
                    "crs_transform": [b, 0, tx * b, 0, -b, (ty + ny) * b],
                    "format": "GEO_TIFF",
                }
            )
            resp = requests.get(url, timeout=600)
            resp.raise_for_status()
            ensure_product(path, "tif", lambda part, body=resp.content: part.write_bytes(body))
    return paths, windows


def load_dw_class_counts_100m(
    aoi: "AOI",
    *,
    years: Sequence[int],
    block_degrees: float | None = None,
    land_fraction_fn=None,
    cache_dir: Path | None = None,
) -> tuple[np.ndarray, dict]:
    """Per-class counts of the 10 m pixels in each 100 m block (Earth Engine route).

    The result is the content of the artefact
    ``<aoi>_lc_class_fractions_100m.nc`` (written by
    ``mal_core.ingest.daily_nc.write_lc_class_fractions_100m``). Blocks are
    static per AOI and year (Dynamic World is annual); with several ``years``
    the per-year area fractions are AVERAGED before the integer apportionment.

    Args:
        aoi: the AOI (its WGS-84 bbox selects the blocks).
        years: run years (>= 2015).
        block_degrees: block step (default ``pools.block_degrees``).
        land_fraction_fn: optional callable ``(ix0, iy0, n_block_x, n_block_y,
            block_degrees) -> (block_y, block_x)`` array with the land
            fraction of each block (coast mask, e.g. from GSHHG); applied to
            the nine planes with ``apply_block_land_fraction``. ``None`` = no
            sea mask (the caller must then mask afterwards).
        cache_dir: cache for the downloaded fraction tiles.

    Returns:
        ``(counts, meta)``: ``counts`` ``(block_y, block_x, 9)`` uint8 (row 0 =
        southernmost block), ``meta`` with ``ix0``, ``iy0``, ``block_degrees``,
        ``years``.

    Not tested offline: requires Earth Engine credentials (see
    ``_ensure_ee``). If the quota/time at 10 m is not enough, use Plan B
    described in the module section header (sample every 100 m).
    """
    if not years:
        raise ValueError("load_dw_class_counts_100m needs at least one year")
    if min(years) < MIN_YEAR:
        raise ValueError(f"Dynamic World record starts {MIN_YEAR}-06-27; got {min(years)}")
    b = default_block_degrees() if block_degrees is None else float(block_degrees)
    bbox = _aoi_bbox_wgs84(aoi)
    if not all(np.isfinite(v) for v in bbox):
        raise ValueError(f"AOI bbox has non-finite values: {bbox}")
    ix0, iy0, ix1, iy1 = block_index_range(bbox, b)
    nx, ny = ix1 - ix0 + 1, iy1 - iy0 + 1
    cache = _ensure_cache_dir(cache_dir)

    acc = np.zeros((ny, nx, DW_N_CLASSES), dtype=np.float64)
    ys = sorted(set(int(y) for y in years))
    for year in ys:
        paths, windows = _year_block_fraction_tifs(year, (ix0, iy0, ix1, iy1), b, cache)
        for path, (tx, ty, tnx, tny) in zip(paths, windows):
            with rasterio.open(path) as src:
                arr = src.read().astype(np.float64)  # (9, tny, tnx), row 0 = north
            if arr.shape != (DW_N_CLASSES, tny, tnx):
                raise ValueError(
                    f"{path.name}: expected {(DW_N_CLASSES, tny, tnx)}, got {arr.shape}"
                )
            frac = np.moveaxis(arr[:, ::-1, :], 0, -1)  # south-up, (tny, tnx, 9)
            acc[ty - iy0: ty - iy0 + tny, tx - ix0: tx - ix0 + tnx, :] += frac
    counts = apportion_counts(acc / len(ys))
    if land_fraction_fn is not None:
        lf = np.asarray(land_fraction_fn(ix0, iy0, nx, ny, b), dtype=np.float64)
        if lf.shape != (ny, nx):
            raise ValueError(f"land_fraction_fn returned {lf.shape}; expected {(ny, nx)}")
        counts = apply_block_land_fraction(counts, lf)
    meta = {"ix0": ix0, "iy0": iy0, "block_degrees": b, "years": ys}
    return counts, meta


DOWNLOADER = {
    "name": "dynamic_world",
    "description": "Google Dynamic World V1: 10 m land cover (modal label per year, 2015→today, Earth Engine)",
    "requires_auth": ["earthengine"],
    "is_time_series": True,
    "formats": {"class_fractions": "daily"},  # "daily" = the runner's multi-year-NC writer path
    "license": "CC-BY-4.0",
    "attribution": ATTRIBUTION,
    "outputs": {
        "class_fractions": load_dw_class_fractions,
    },
    "manifest_keys": {
        "class_fractions": "dw_class_fractions",
    },
    "required_for_abm": {"class_fractions": True},
}


__all__ = [
    "load_dw_class_fractions",
    "load_dw_label_mode",
    "load_dw_class_counts_100m",
    "class_counts_from_label_raster",
    "apportion_counts",
    "apply_block_land_fraction",
    "block_index_range",
    "default_block_degrees",
    "DW_COUNT_CLASS_NAMES",
    "DW_N_CLASSES",
    "SUB_PER_BLOCK",
    "FEATURE_CLASSES",
    "FEATURE_NAMES",
    "DW_LABEL_NAMES",
    "EE_PROJECT_ID",
    "NODATA_OUT",
    "DOWNLOADER",
]