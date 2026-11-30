"""Daily env NC builder — produces the (time, y, x) NetCDF the C++ ABM reads.

Contract v3.0 of the proxy-habitat redesign
(docs/plans/in-process/redesign/02-oferta-criaderos-proxies-download-ingest-abm.md
§8-§9). The NC carries:

DAILY variables (dims: time, y, x)
  - ``rainfall``    CHIRPS v2.0 daily precipitation (mm/day)
  - ``air_temp_c``  ERA5-Land 2 m daily mean temperature (°C — the channel
                    is named for what it actually measures; the retired
                    annual ``water_temp_c`` TIF stack is NOT read)
  - ``salinity_ppt`` SMAP monthly sea-surface salinity broadcast to days
                    (optional, M7.8)

STATIC variables (dims: y, x) — the six-habitat feature contract; nothing
here is recomputed per year and nothing is broadcast into daily bands:
  - ``jrc_persistent``      JRC GSW fraction of >=80 %-occurrence water
  - ``lc_built``            Dynamic World built fraction (label 6, mode-of-year)
  - ``lc_wetland``          Dynamic World flooded_vegetation fraction (label 3)
  - ``lc_open_plus_water``  DW grass+shrub+bare+water fraction (labels 2/5/7/0)
  - ``lc_crop``             Dynamic World crops fraction (label 4)

Habitat statics are zeroed on **open sea** (the `sea_mask` rule above): open
ocean is not larval habitat for these species, and Dynamic World reports its
"water" class at 1.0 there, which would otherwise make every ocean cell a
breeding candidate. The coastal band keeps its statics (lagoons, estuaries,
the shallow plume).

Retention: the full daily rainfall/temperature series available at build
time is written WHOLE — days before the simulation start are the causal
warm-up window the C++ coordinator integrates the pluvial state (z) over
(never per-species, never re-derived from annual data).

Removed with the v2 contract: ``water_frac`` daily band, ``ndvi`` daily
band, ``twi``/``catchment_ratio`` statics, ``k_capacity_mult`` element
(already moved to Python ``mal_core.habitat``), ``permanent_water_mask``
/ ``wetland_mask``/ m12 component masks and the OpenM12 enrichment path.
"""
from __future__ import annotations

import os
import pathlib
from typing import Tuple

import numpy as np
import rasterio
import xarray as xr

from ..habitat.config import CONFIG as _MODEL_CONSTANTS

_INGEST = _MODEL_CONSTANTS["ingest"]

_ENV_NC = str(_MODEL_CONSTANTS["contracts"]["env_nc"])

NODATA_SENTINEL = float(_INGEST["nodata_sentinel"])

# Open-sea rule (2026-10 coastline fix). The coastline artifact is a per-cell
# LAND FRACTION from GSHHG full resolution; "open sea" is derived from it:
#
#     sea  <=>  land_frac < sea_water_floor  AND  dist_to_land > coast_band_m
#
# Only open-sea cells lose rainfall/temperature and JRC permanent water. The
# coastal band (ingest.coastline_buffer_m, historical name) keeps lagoons,
# estuaries and the shallow plume visible in satellite imagery. There is no
# blind dilation anywhere: it moved the coast kilometres inland (542 "land"
# cells vs 78 real ones on accra-coastal-test). Set ``COASTLINE_BUFFER_M=0``
# to shrink the band to zero, a negative value to disable the filter.
COASTLINE_BUFFER_M_DEFAULT = float(_INGEST["coastline_buffer_m"])
SEA_WATER_FLOOR = float(_INGEST["sea_water_floor"])

# Candidate-cell floor: cells whose total potential (sum of the six H
# features, computed by mal_core.habitat.potential) is below this are
# outside the ABM patch union. Values live in model_constants.yaml
# (ingest.candidate_min_ingest); the engine's patch floor is a separate
# key (habitat.candidate_min_engine) with a different role.
HABITAT_CANDIDATE_MIN = float(_INGEST["candidate_min_ingest"])

# --- consumer dependency table (the ONLY dataset knowledge in this file) ------
#
# Identity of every input is its manifest key; resolution happens entirely
# through mal_core.download.catalog (manifest.json = single source of truth).
# Legacy conventional-name fallbacks do NOT live here — dirs that predate
# manifests are migrated once with catalog.register_existing().

from ..download import catalog as _cat

ENV_INPUT_SLOTS: dict[str, _cat.Slot] = {
    # Required by the builder — absent from the manifest = hard error.
    "rainfall": _cat.Slot("chirps_rainfall_daily"),
    "air_temp": _cat.Slot("era5_air_temp_daily"),
    "jrc_features": _cat.Slot("jrc_habitat_features"),
    "wc_fractions": _cat.Slot("dw_class_fractions"),
    # Optional — absent entry emits a warning and the corresponding
    # variable/behaviour is skipped (backward-compatible).
    "land_mask": _cat.Slot("coastline_land_mask", required=False),
    "host_static": _cat.Slot("host_static", required=False),
    "salinity": _cat.Slot("smap_salinity", required=False),
}


def resolve_daily_env_inputs(
    aoi: str,
    data_dir: pathlib.Path,
    *,
    explicit: dict | None = None,
) -> dict[str, dict]:
    """Resolve (only) every input ``build_daily_env_nc`` consumes — no build.

    The build-free counterpart used to verify manifest wiring: required
    slots must resolve to an existing file or the call raises; optional
    slots with no manifest entry are simply absent.
    """
    resolved = _cat.resolve_inputs(
        aoi, ENV_INPUT_SLOTS, data_dir=pathlib.Path(data_dir),
        explicit=explicit,
    )
    out: dict[str, dict] = {}
    for slot_name, value in resolved.items():
        if value is None:
            continue
        out[slot_name] = {"path": value, "source": "manifest"}
    return out



def read_static_tif(
    path: pathlib.Path, target_shape: Tuple[int, int]
) -> np.ndarray:
    """Read a single-band TIF and return (H, W) float32, nodata -> NaN.

    Resamples bilinearly to ``target_shape`` if the source grid differs.
    """
    with rasterio.open(path) as src:
        nodata = src.nodata
        if (src.height, src.width) == target_shape:
            data = src.read(1).astype(np.float32)
        else:
            from rasterio.enums import Resampling
            data = src.read(
                1,
                out_shape=target_shape,
                resampling=Resampling.bilinear,
            ).astype(np.float32)
        if nodata is not None:
            mask = np.isclose(data, nodata, atol=1.0) | (data == NODATA_SENTINEL)
            data[mask] = np.nan
        return data


def build_daily_env_nc(
    aoi: str,
    data_dir: pathlib.Path,
    output_dir: pathlib.Path | None = None,
    rainfall_file: pathlib.Path | None = None,
    air_temp_file: pathlib.Path | None = None,
    jrc_features_file: pathlib.Path | None = None,
    wc_fractions_file: pathlib.Path | None = None,
    salinity_file: pathlib.Path | None = None,
) -> dict:
    """Build the daily env NC for an AOI. Returns manifest-ready dict.

    Args:
        aoi: AOI slug (used for output filename and manifest registration).
        data_dir: directory containing the raw input files.
        output_dir: where to write the NC (default: data_dir).
        All other args: explicit input overrides. By default every input
            resolves from the manifest via ``ENV_INPUT_SLOTS`` — required
            slots hard-error when missing.

    Returns:
        dict with 'env_path' (str), 'format' ('nc'), 'aoi_slug', 'n_days',
        'n_candidate_cells' and 'grid'.
    """
    data_dir = pathlib.Path(data_dir)
    output_dir = pathlib.Path(output_dir) if output_dir else data_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    explicit = {
        name: p for name, p in (
            ("rainfall", rainfall_file),
            ("air_temp", air_temp_file),
            ("jrc_features", jrc_features_file),
            ("wc_fractions", wc_fractions_file),
            ("salinity", salinity_file),
        ) if p is not None
    }
    resolved = _cat.resolve_inputs(
        aoi, ENV_INPUT_SLOTS, data_dir=data_dir, explicit=explicit
    )
    rain_file = resolved["rainfall"]
    air_temp_path = resolved["air_temp"]
    jrc_features_path = resolved["jrc_features"]
    wc_fractions_path = resolved["wc_fractions"]
    coastline_file = resolved["land_mask"]

    # --- daily rainfall (CHIRPS) -----------------------------------------
    print(f"Reading rainfall: {rain_file}")
    rain_ds = xr.open_dataset(rain_file)
    rainfall_raw = rain_ds.rainfall.values
    times = rain_ds.time.values
    y = rain_ds.y.values
    x = rain_ds.x.values
    n_days, h, w = rainfall_raw.shape
    target_shape = (h, w)

    # Mask rainfall NoData (ingest.nodata_sentinel) with the NEAREST VALID CELL's value for
    # that day (M7.4.1-fix preserved).  Open ocean (land_mask == 0) gets 0.0.
    rainfall = rainfall_raw.astype(np.float32)
    nodata_mask = rainfall_raw == NODATA_SENTINEL
    nodata_count = int(nodata_mask.sum())
    fill_frac = nodata_mask.mean(axis=0)
    valid_cells = fill_frac < float(_INGEST["fill_frac_valid_max"])
    if valid_cells.any() and not valid_cells.all():
        from scipy.ndimage import distance_transform_edt
        _, (donor_i, donor_j) = distance_transform_edt(
            ~valid_cells, return_indices=True)
        for d in range(n_days):
            nm = nodata_mask[d]
            if nm.any():
                rainfall[d][nm] = rainfall[d][donor_i[nm], donor_j[nm]]
    elif not valid_cells.any():
        rainfall[nodata_mask] = 0.0
    rainfall[rainfall < 0] = 0.0

    # --- coastline: land fraction -> open-sea mask ------------------------
    from mal_commonlib.data.loaders.coastline import (
        distance_to_land_m as _dist_to_land,
        sea_mask as _sea_mask,
    )

    land_frac = None
    ocean_mask = None          # open sea (the only masked-out class)
    coastal_water_mask = None  # water inside the coastal band (keeps JRC)
    coast_band_m = COASTLINE_BUFFER_M_DEFAULT
    if coastline_file is not None:
        try:
            lf = read_static_tif(coastline_file, target_shape)
            lf = np.clip(np.nan_to_num(lf, nan=0.0), 0.0, 1.0).astype(np.float32)
            land_frac = lf
            band_env = os.environ.get("COASTLINE_BUFFER_M")
            if band_env is not None:
                coast_band_m = float(band_env)
            try:
                res_m = float(rain_ds.attrs.get(
                    "resolution_m", float(_INGEST["cell_size_hint_m"])))
            except Exception:
                res_m = float(_INGEST["cell_size_hint_m"])
            dist_m = _dist_to_land(lf, res_m, SEA_WATER_FLOOR)
            if coast_band_m >= 0:
                ocean_mask = _sea_mask(lf, dist_m, coast_band_m, SEA_WATER_FLOOR)
                coastal_water_mask = (lf < SEA_WATER_FLOOR) & ~ocean_mask
                for d in range(n_days):
                    rainfall[d][ocean_mask] = 0.0
        except Exception as e:
            print(f"warning: could not read {coastline_file}: {e}")

    # --- daily air temperature (ERA5-Land) --------------------------------
    # Contract v3.0: real daily series with its own time axis. The NC's
    # timeframe must CONTAIN the rainfall timeframe (the download contract
    # guarantees years alignment); otherwise the build fails loudly — the
    # retired annual-TIF→daily-broadcast path is gone.
    print(f"Reading air temperature: {air_temp_path}")
    at_ds = xr.open_dataset(air_temp_path)
    if "air_temp_c" not in at_ds:
        raise ValueError(
            f"era5_air_temp_daily NC {air_temp_path} has no 'air_temp_c' "
            f"variable; vars={sorted(at_ds.data_vars)}"
        )
    air_temp_c = at_ds["air_temp_c"].values.astype(np.float32)
    at_times = at_ds.time.values.astype("datetime64[D]")
    env_days = times.astype("datetime64[D]")
    missing = [str(d) for d in env_days if d not in set(at_times)]
    if missing:
        raise ValueError(
            f"era5_air_temp_daily NC does not cover {len(missing)} env days, "
            f"first absent: {missing[0]}. "
            f"Re-run: malariasim download --datasets era5 --outputs air_temp_daily"
        )
    at_index = {str(t): i for i, t in enumerate(at_times)}
    # NOTE: re-index via lookup for robustness against non-contiguous axes.
    air_temp_c = np.stack(
        [air_temp_c[at_index[str(d)]]
         for d in env_days], axis=0
    ).astype(np.float32)
    # Sea temperature keeps the 0.0 sentinel (not NaN). Rationale: the 0.0
    # block is the convention the C++ ClimateEngine and the renderer's
    # land/habitat display mask already understand, and NaN would be imputed
    # from neighbouring land cells by climate.cpp (impute_temp_nans) -- i.e.
    # it would quietly turn sea pixels into plausible land temperatures and
    # hide the very signal the basemap needs to show.
    if ocean_mask is not None:
        for d in range(n_days):
            air_temp_c[d][ocean_mask] = 0.0

    # --- static habitat features ------------------------------------------
    def _static_from_ds(path, var_names: tuple[str, ...]) -> dict[str, np.ndarray]:
        """Read the requested static planes from a NetCDF file.

        A variable stored as a per-year stack (3-D) is averaged over the
        year axis to obtain the single static plane; every plane must have
        the shape of the env grid. NaN cells become 0.0.

        Raises:
            ValueError: a variable is missing or its shape does not match
                the env grid.
        """
        with xr.open_dataset(path) as ds_ref:
            out = {}
            for v in var_names:
                if v not in ds_ref:
                    raise ValueError(
                        f"{path} has no '{v}' variable; "
                        f"vars={sorted(ds_ref.data_vars)}"
                    )
                arr = ds_ref[v].values.astype(np.float32)
                if arr.ndim == 3:
                    # Dynamic World per-year stack (option A): mean of the
                    # per-year areal fractions = the single static plane.
                    arr = arr.mean(axis=0, dtype=np.float32)
                if arr.ndim != 2 or arr.shape != (h, w):
                    raise ValueError(
                        f"{path}.{v} shape {arr.shape} != env grid {(h, w)}"
                    )
                out[v] = np.nan_to_num(arr, nan=0.0)
        return out

    print(f"Reading JRC habitat features: {jrc_features_path}")
    jrc = _static_from_ds(
        jrc_features_path, ("jrc_persistent",)
    )
    print(f"Reading Dynamic World class fractions: {wc_fractions_path}")
    wc = _static_from_ds(
        wc_fractions_path,
        ("lc_built", "lc_wetland", "lc_open_plus_water", "lc_crop"),
    )

    # --- open ocean carries no larval habitat ------------------------------
    # Open ocean is not larval habitat for these species: An. coluzzii /
    # gambiae breed in standing fresh water on land (pools, puddles, drains,
    # lagoons), not in the sea. coastal water INSIDE the band keeps its
    # statics — lagoons, estuaries and river mouths are real habitat and the
    # 2 km band is where the satellite shows the shallow plume.
    #
    # So ALL FIVE habitat statics are zeroed on open sea, not just JRC.
    # Without this, Dynamic World's `lc_open_plus_water` is 1.0 on every ocean
    # cell (the "water" class), h_total > 0, the gpkg keeps 2745 candidates
    # and the engine can seed aquatic cohorts on open sea where S = 0 —
    # cohorts drawn as habitat in mid-ocean. See the round-2 AOI review.
    # No dilation: the band is a distance query, not a mask mutation.
    if land_frac is not None and ocean_mask is not None:
        print(f"Reading coastline land fraction: {coastline_file}")
        keep = (~ocean_mask).astype(np.float32)
        jrc_before = float(jrc["jrc_persistent"].sum())
        jrc["jrc_persistent"] *= keep
        wc_before = {k: float(v.sum()) for k, v in wc.items()}
        for k in wc:
            wc[k] = wc[k] * keep
        after = float(jrc["jrc_persistent"].sum())
        print(
            f"Saltwater filter: JRC persistent sum {jrc_before:.1f} -> "
            f"{after:.1f}; lc_open_plus_water {wc_before['lc_open_plus_water']:.1f}"
            f" -> {float(wc['lc_open_plus_water'].sum()):.1f} "
            f"(cells kept: {int(keep.sum())} of {keep.size}: "
            f"land {int((land_frac > 0.5).sum())}, "
            f"coastal water {int(coastal_water_mask.sum())})"
        )
    else:
        warning = (
            "no coastline artifact found — saltwater filter skipped; JRC GSW "
            "may include open-ocean cells."
        )
        print(("WARNING: " if coastline_file is None else "note: ") + warning)

    # --- coastline census (auditable one-liner) ---------------------------
    if land_frac is not None and ocean_mask is not None:
        n_land = int((land_frac > 0.5).sum())
        n_mixed = int(((land_frac > SEA_WATER_FLOOR) & (land_frac <= 0.5)).sum())
        n_coast = int(coastal_water_mask.sum())
        n_sea = int(ocean_mask.sum())
        print(
            f"coast: land {n_land} cells (>50% land), mixed {n_mixed}, "
            f"coastal water {n_coast}, open sea {n_sea} "
            f"(band {coast_band_m:.0f} m, floor {SEA_WATER_FLOOR:g})"
        )

    # --- candidate-cell census (pure statics, no DEM, no NDVI thresholds) --
    from mal_core.habitat import potential as _pot
    h_static = _pot.static_potential({**jrc, **wc})
    h_total = np.asarray(_pot.total_potential(h_static), dtype=np.float32)
    candidate = h_total > HABITAT_CANDIDATE_MIN
    n_candidates = int(candidate.sum())
    if n_candidates == 0:
        raise RuntimeError(
            f"CRITICAL: 0 candidate habitat cells for AOI '{aoi}' — the "
            "static habitat potential is empty. Check the "
            "jrc_habitat_features / dw_class_fractions files."
        )

    # --- optional SMAP monthly salinity (M7.8) -----------------------------
    salinity_monthly = None
    salinity_ppt = None
    if resolved["salinity"] is not None:
        salinity_monthly = _read_salinity_monthly(
            resolved["salinity"], y, x, _env_crs(rain_ds))
    if salinity_monthly is not None:
        salinity_ppt = np.zeros((n_days, h, w), dtype=np.float32)
        for index, timestamp in enumerate(times):
            month_key = timestamp.astype("datetime64[M]").astype("datetime64[D]")
            arr = salinity_monthly.get(month_key)
            if arr is not None:
                salinity_ppt[index] = np.nan_to_num(arr, nan=0.0)

    # --- assemble -----------------------------------------------------------
    ds = xr.Dataset(
        {
            "rainfall": (["time", "y", "x"], rainfall,
                         {"long_name": "CHIRPS v2.0 daily precipitation",
                          "units": "mm/day"}),
            "air_temp_c": (["time", "y", "x"], air_temp_c,
                           {"long_name": "ERA5-Land 2m temperature (daily mean)",
                            "units": "degC"}),
            "jrc_persistent": (["y", "x"], jrc["jrc_persistent"],
                               {"long_name": "JRC GSW fraction of >=80%-occurrence "
                                             "water pixels (static)",
                                "units": "1"}),
            "lc_built": (["y", "x"], wc["lc_built"],
                         {"long_name": "Dynamic World built fraction "
                                       "(class 50, static)", "units": "1"}),
            "lc_wetland": (["y", "x"], wc["lc_wetland"],
                           {"long_name": "Dynamic World flooded-vegetation fraction "
                                         "fraction (classes 90,95, static)",
                            "units": "1"}),
            "lc_open_plus_water": (
                ["y", "x"], wc["lc_open_plus_water"],
                {"long_name": "Dynamic World open+water fraction "
                              "fraction (classes 30,20,60,100,80, static)",
                 "units": "1"}),
            "lc_crop": (["y", "x"], wc["lc_crop"],
                        {"long_name": "Dynamic World crops fraction "
                                      "(class 40, static)", "units": "1"}),
        },
        coords={"time": times, "y": y, "x": x},
        attrs={
            "Conventions": "CF-1.8",
            "title": f"MalariaSentinel daily env tensor — {aoi}",
            "aoi_slug": aoi,
            "scale": "regional",
            "contract_version": _ENV_NC,
            "generator_version": "proxy-habitat-v1-0.1.0",
            "n_candidate_cells": int(n_candidates),
        },
    )
    if land_frac is not None:
        # Additive static plane: the truthful basemap the renderer draws.
        # Same grid, values 0..1 (fraction of the cell covered by land).
        ds["land_frac"] = (
            ["y", "x"], land_frac.astype(np.float32),
            {"long_name": "GSHHG land fraction per AOI cell "
                          "(0 = open water, 1 = fully land)",
             "units": "1"},
        )
    if salinity_ppt is not None:
        ds["salinity_ppt"] = (
            ["time", "y", "x"], salinity_ppt,
            {"long_name": "SMAP RSS L3 monthly sea surface salinity (broadcast)",
             "units": "psu"},
        )

    encoding = {
        v: {"dtype": "float32", "zlib": True,
            "complevel": int(_INGEST["nc_compression_level"])}
        for v in ds.data_vars
    }

    years_in_data = np.unique(times.astype("datetime64[Y]")).astype(int) + 1970
    output_path = output_dir / f"{aoi}_regional_{years_in_data.min()}_{years_in_data.max()}_env.nc"
    # CF-compliant georeferencing (preserved from v2): explicit lat/lon
    # coordinate variables + grid_mapping (crs) so older GDAL netCDF
    # drivers expose the 2-D static variables as SUBDATASETS.
    y_m = float(np.median(np.abs(np.diff(y)))) if len(y) > 1 else 0.0
    x_m = float(np.median(np.abs(np.diff(x)))) if len(x) > 1 else 0.0
    step_max = int(_INGEST["grid_degrees_step_max"])
    if y_m > 0 and x_m > 0 and y_m < step_max and x_m < step_max:  # degree grids
        lat_2d, lon_2d = np.meshgrid(y, x, indexing="ij")
        ds = ds.assign_coords(
            lat=(("y", "x"), lat_2d.astype(np.float64)),
            lon=(("y", "x"), lon_2d.astype(np.float64)),
        )
        ds["lat"].attrs = {"standard_name": "latitude", "units": "degrees_north"}
        ds["lon"].attrs = {"standard_name": "longitude", "units": "degrees_east"}
        ds["crs"] = int(0)
        ds["crs"].attrs = {
            "grid_mapping_name": "latitude_longitude",
            "longitude_of_prime_meridian": 0.0,
            "semi_major_axis": 6378137.0,
            "inverse_flattening": 298.257223563,
            "spatial_ref": 'GEOGCS["WGS 84",DATUM["WGS_1984",'
                           'SPHEROID["WGS 84",6378137,298.257223563]],'
                           'PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]]',
        }
        for var in ds.data_vars:
            if "y" in ds[var].dims and "x" in ds[var].dims:
                ds[var].attrs["grid_mapping"] = "crs"
                ds[var].attrs["coordinates"] = "lat lon"
    print(f"Writing: {output_path}")
    ds.to_netcdf(output_path, encoding=encoding)

    variables = ["rainfall", "air_temp_c"] + [v for v in jrc] + [v for v in wc]
    if land_frac is not None:
        variables.append("land_frac")
    if salinity_ppt is not None:
        variables.append("salinity_ppt")

    print(
        f"\n=== SUMMARY ===\n"
        f"  rainfall: [{rainfall.min():.1f}, {rainfall.max():.1f}], "
        f"nodata replaced: {nodata_count}\n"
        f"  air_temp_c: [{air_temp_c.min():.1f}, {air_temp_c.max():.1f}]\n"
        f"  jrc_persistent: [{jrc['jrc_persistent'].min():.3f}, "
        f"{jrc['jrc_persistent'].max():.3f}]\n"
        f"  candidate habitat cells (> "
        f"{HABITAT_CANDIDATE_MIN}): {n_candidates} of {h * w}"
        f"\n  contract_version: {_ENV_NC}"
    )

    return {
        "env_path": str(output_path),
        "format": "nc",
        "aoi_slug": aoi,
        "n_days": n_days,
        "n_candidate_cells": n_candidates,
        "grid": f"{h}x{w}",
        "variables": variables,
        "contract_version": _ENV_NC,
    }


def _env_crs(rain_ds: xr.Dataset) -> str:
    """CRS of the env grid, read from the rainfall NC (fallback EPSG:4326)."""
    try:
        crs = rain_ds.rio.crs
        if crs is not None:
            return str(crs)
    except Exception:  # noqa: BLE001 — no rioxarray CRS attached
        pass
    return "EPSG:4326"


def _reference_grid(y: np.ndarray, x: np.ndarray, crs: str) -> xr.DataArray:
    """1-pixel reference DataArray covering the env (y, x) grid in ``crs``."""
    h, w = len(y), len(x)
    transform = rasterio.transform.from_bounds(x.min(), y.min(), x.max(), y.max(), w, h)
    arr = np.zeros((h, w), dtype=np.float32)
    ref = xr.DataArray(arr, dims=("y", "x"), coords={"y": y, "x": x})
    ref.rio.write_crs(crs, inplace=True)
    ref.rio.write_transform(transform, inplace=True)
    return ref


def _read_salinity_monthly(
    path: pathlib.Path, y: np.ndarray, x: np.ndarray, crs: str
) -> dict[np.datetime64, np.ndarray]:
    """Read a SMAP monthly salinity NC, reproject each month to the env grid.

    Returns ``{month_start_day_precision: (H, W) float32}`` mapping, one entry
    per month in the file. Land / no-data cells are left as NaN so the caller
    can decide the freshwater (0.0) replacement.
    """
    resampling = rasterio.enums.Resampling.bilinear
    ref = _reference_grid(y, x, crs)
    out: dict[np.datetime64, np.ndarray] = {}
    with xr.open_dataset(path) as ds:
        if "salinity" not in ds:
            raise ValueError(
                f"salinity NC {path} has no 'salinity' variable; "
                f"vars={sorted(ds.data_vars)}"
            )
        sss = ds["salinity"]
        if sss.rio.crs is None:
            sss.rio.write_crs("EPSG:4326", inplace=True)
        times = ds.time.values
        for i in range(int(sss.sizes["time"])):
            month_da = sss.isel(time=i, drop=True)
            rep = month_da.rio.reproject_match(ref, resampling=resampling)
            arr = np.asarray(rep.values, dtype=np.float32)
            key = np.datetime64(str(times[i])[:10], "D")
            out[key] = arr
    return out



# ---------------------------------------------------------------------------
# 100 m land-cover class-count artefact (contract ``habitat`` 5.0)
# ---------------------------------------------------------------------------
#
# Plan charcas-individuales, TP section 7 / DIP section 2: a NetCDF4 file
# ``<aoi>_lc_class_fractions_100m.nc`` with ONE variable
#
#     class_count  uint8  (block_y, block_x, class)   class = 9
#
# the number (0-100) of 10 m Dynamic World pixels of each class in each 100 m
# block of the FIXED geographic grid of step ``pools.block_degrees`` anchored
# at 0 deg (``ix = floor(lon / b)``, ``iy = floor(lat / b)``). ``block_y``
# grows NORTH (row 0 = southernmost block ``origin_iy``). Sea and no-data
# pixels are excluded, so a block sums to <= 100 and a fully covered block to
# exactly 100. The writer lives here (not in ``env.py``) so the env NC
# (``env_nc`` 3.0) and its builder stay untouched in W1; the GeoPackage is
# still written by ``env.py`` until W3.

LC_100M_PRODUCT = "lc_class_fractions_100m"
LC_100M_MANIFEST_KEY = "lc_class_fractions_100m"
LC_100M_CLASS_NAMES: tuple[str, ...] = (
    "water", "trees", "grass", "flooded_vegetation", "crops",
    "shrub", "built", "bare", "snow_ice",
)
HABITAT_CONTRACT_VERSION = str(_MODEL_CONSTANTS["contracts"]["habitat"])
BLOCK_DEGREES = float(_MODEL_CONSTANTS["pools"]["block_degrees"])


def lc_class_fractions_100m_path(aoi: str, output_dir: pathlib.Path) -> pathlib.Path:
    """Standard file name ``<aoi>_lc_class_fractions_100m.nc`` (static: no year)."""
    return pathlib.Path(output_dir) / f"{aoi}_{LC_100M_PRODUCT}.nc"


def write_lc_class_fractions_100m(
    counts: np.ndarray,
    *,
    aoi: str,
    ix0: int,
    iy0: int,
    year: int,
    output_dir: pathlib.Path,
    block_degrees: float | None = None,
) -> pathlib.Path:
    """Write the 100 m class-count artefact; returns its path.

    Layout and attributes are exactly those of
    ``abm/tests/fixtures/make_pool_fixtures.py`` (the frozen contract):
    variable ``class_count`` uint8 ``(block_y, block_x, class)`` and global
    attributes ``contract=habitat``, ``contract_version`` (from
    ``contracts.habitat``), ``block_degrees``, ``origin_lon``,
    ``origin_lat`` (the south-west corner of block (0, 0)), ``origin_ix``,
    ``origin_iy``, ``year`` and ``class_names``.

    Args:
        counts: ``(block_y, block_x, 9)`` integer counts, each in 0-100 and
            each block summing to <= 100 (else ``ValueError``).
        ix0, iy0: geographic block index of block column 0 / row 0.
        year: Dynamic World year (with several run years pass the last one;
            the counts are the multi-year average of the fractions).
        block_degrees: block step (default ``pools.block_degrees``).
    """
    b = BLOCK_DEGREES if block_degrees is None else float(block_degrees)
    arr = np.asarray(counts)
    if arr.ndim != 3 or arr.shape[2] != len(LC_100M_CLASS_NAMES):
        raise ValueError(
            f"counts must have shape (block_y, block_x, {len(LC_100M_CLASS_NAMES)}); "
            f"got {arr.shape}"
        )
    if arr.min() < 0 or arr.max() > 100:
        raise ValueError("class counts must be in 0..100")
    if int(arr.astype(np.int64).sum(axis=2).max(initial=0)) > 100:
        raise ValueError("a block has class counts summing to more than 100")
    arr = arr.astype(np.uint8)

    ds = xr.Dataset(
        {"class_count": (("block_y", "block_x", "class"), arr)},
        coords={"class": np.arange(len(LC_100M_CLASS_NAMES), dtype=np.int8)},
        attrs={
            "contract": "habitat",
            "contract_version": HABITAT_CONTRACT_VERSION,
            "block_degrees": b,
            "origin_lon": int(ix0) * b,
            "origin_lat": int(iy0) * b,
            "origin_ix": int(ix0),
            "origin_iy": int(iy0),
            "year": int(year),
            "class_names": ",".join(LC_100M_CLASS_NAMES),
        },
    )
    output_dir = pathlib.Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    out = lc_class_fractions_100m_path(aoi, output_dir)
    ds.to_netcdf(
        out, format="NETCDF4",
        encoding={"class_count": {"dtype": "uint8", "zlib": True}},
    )
    return out


def validate_lc_class_fractions_100m(
    path: pathlib.Path, *, expected_version: str | None = None
) -> dict:
    """Check that the artefact exists and carries the expected contract version.

    The engine refuses an artefact whose version differs (without it the
    pools cannot be generated), so the Python side fails early with the same
    message. Returns ``{"path", "contract_version", "block_degrees", "shape"}``.
    Raises ``FileNotFoundError`` when missing and ``ValueError`` on a wrong
    contract, version, variable, dtype or shape.
    """
    path = pathlib.Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"100 m land-cover artefact not found: {path}. Build it with "
            f"mal_core.ingest.daily_nc.build_lc_class_fractions_100m."
        )
    want = HABITAT_CONTRACT_VERSION if expected_version is None else str(expected_version)
    with xr.open_dataset(path) as ds:
        attrs = dict(ds.attrs)
        if str(attrs.get("contract")) != "habitat":
            raise ValueError(f"{path.name}: contract is {attrs.get('contract')!r}, expected 'habitat'")
        got = str(attrs.get("contract_version"))
        if got != want:
            raise ValueError(
                f"{path.name}: contract_version {got!r} but this build needs "
                f"{want!r}; rebuild the artefact (malariasim ingest)."
            )
        if "class_count" not in ds:
            raise ValueError(f"{path.name}: missing variable 'class_count'")
        var = ds["class_count"]
        if var.dims != ("block_y", "block_x", "class") or var.sizes["class"] != 9:
            raise ValueError(f"{path.name}: class_count dims are {var.dims}, expected (block_y, block_x, class=9)")
        if var.dtype != np.uint8:
            raise ValueError(f"{path.name}: class_count is {var.dtype}, expected uint8")
        shape = tuple(int(v) for v in var.shape)
    return {
        "path": str(path),
        "contract_version": got,
        "block_degrees": float(attrs.get("block_degrees", float("nan"))),
        "shape": shape,
    }


def block_land_fraction_from_polygons(
    land_geometries,
    ix0: int,
    iy0: int,
    n_block_x: int,
    n_block_y: int,
    block_degrees: float | None = None,
    sub: int = 10,
) -> np.ndarray:
    """Land fraction of each 100 m block from land polygons (the coast mask).

    Rasterises the polygons on a ``sub x sub`` sub-grid per block (10 x 10 =
    the 10 m pixels) and averages. Returns ``(block_y, block_x)`` float32 in
    [0, 1], row 0 = southernmost block (the artefact layout). Used as the
    ``land_fraction_fn`` of ``load_dw_class_counts_100m``.
    """
    from rasterio.features import rasterize
    from rasterio.transform import from_origin

    b = BLOCK_DEGREES if block_degrees is None else float(block_degrees)
    shapes = [(g, 1) for g in land_geometries if g is not None and not g.is_empty]
    if not shapes:
        return np.zeros((n_block_y, n_block_x), dtype=np.float32)
    step = b / sub
    transform = from_origin(ix0 * b, (iy0 + n_block_y) * b, step, step)
    big = rasterize(
        shapes, out_shape=(n_block_y * sub, n_block_x * sub),
        transform=transform, fill=0, dtype=np.uint8,
    )
    frac = big.reshape(n_block_y, sub, n_block_x, sub).mean(axis=(1, 3), dtype=np.float32)
    return frac[::-1].astype(np.float32)  # raster row 0 = north -> artefact row 0 = south


def build_lc_class_fractions_100m(
    aoi: str,
    data_dir: pathlib.Path,
    *,
    years: list[int],
    output_dir: pathlib.Path | None = None,
    cache_dir: pathlib.Path | None = None,
    register: bool = True,
) -> dict:
    """Build the 100 m class-count artefact for an AOI (Earth Engine + GSHHG).

    Runs ``load_dw_class_counts_100m`` with the GSHHG land polygons as coast
    mask, writes ``<aoi>_lc_class_fractions_100m.nc`` and registers it in the
    manifest under ``lc_class_fractions_100m``. NOT exercised by the offline
    tests: it needs Earth Engine credentials and the GSHHG archive (the pieces
    it composes are tested separately).
    """
    import geopandas as gpd
    from shapely.geometry import box

    from mal_commonlib.aoi import AOI
    from mal_commonlib.data.loaders import coastline as _coast
    from mal_commonlib.data.loaders import dynamic_world as _dw

    from ..download.manifest import update_dataset

    data_dir = pathlib.Path(data_dir)
    output_dir = pathlib.Path(output_dir) if output_dir else data_dir
    aoi_obj = AOI.from_slug(aoi)

    shp = _coast._ensure_gshhg_shapefile(
        _coast._ensure_cache_dir(None), _coast.default_resolution()
    )
    coast = gpd.read_file(shp)
    if coast.crs is None:
        coast = coast.set_crs("EPSG:4326")
    bbox = _dw._aoi_bbox_wgs84(aoi_obj)
    clipped = gpd.clip(coast, gpd.GeoDataFrame(geometry=[box(*bbox)], crs="EPSG:4326"))

    def _land_fraction(ix0, iy0, nx, ny, b):
        return block_land_fraction_from_polygons(clipped.geometry, ix0, iy0, nx, ny, b)

    counts, meta = _dw.load_dw_class_counts_100m(
        aoi_obj, years=years, land_fraction_fn=_land_fraction, cache_dir=cache_dir,
    )
    out = write_lc_class_fractions_100m(
        counts, aoi=aoi, ix0=meta["ix0"], iy0=meta["iy0"],
        year=max(meta["years"]), output_dir=output_dir,
        block_degrees=meta["block_degrees"],
    )
    if register:
        update_dataset(
            aoi, LC_100M_MANIFEST_KEY, None, out.name,
            type="static", format="nc", variables=["class_count"],
            required_for_abm=False,  # becomes required in W3 (DIP section 6)
            license=_dw.DOWNLOADER.get("license"),
            attribution=_dw.DOWNLOADER.get("attribution"),
            data_root=output_dir.parent,
        )
    return {
        "lc_100m_path": str(out),
        "format": "nc",
        "aoi_slug": aoi,
        "grid": f"{counts.shape[0]}x{counts.shape[1]} blocks",
        "contract_version": HABITAT_CONTRACT_VERSION,
    }
