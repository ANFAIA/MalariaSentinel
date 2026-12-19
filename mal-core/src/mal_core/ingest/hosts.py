"""Ingest stage — build static host density NetCDF for the ABM engine.

Extracted from mal-execution/scripts/build_hosts.py.
Core logic preserved; CLI layer removed.
"""
from __future__ import annotations

from mal_core.habitat.config import CONFIG


def _ingest_nodata() -> float:
    """Return the nodata sentinel used by the host grids, read from the configuration."""
    return float(CONFIG["ingest"]["nodata_sentinel"])

import logging
import pathlib
import sys

import numpy as np
from rasterio.transform import from_bounds

from mal_commonlib.aoi import AOI
from mal_commonlib.data.host_utils import (
    aggregate_to_grid,
    build_host_static_nc,
    write_manifest,
)
import rioxarray  # noqa: F401 — registers the .rio accessor

from ._shared import register_dataset

#: Manifest keys of the downloaded rasters this stage consumes (written by
#: ``malariasim download``). The ingest never fetches from a provider: a key
#: missing from the manifest is "not downloaded".
HOST_INPUT_KEYS: dict[str, str] = {
    "human": "worldpop",
    "urban_class": "ghsl_urban",
    "building_fraction": "buildings",
    "wildlife_host_proxy": "wildlife_proxy",
    "male_fraction": "worldpop_male_fraction",
    **{f"glw_{sp}": f"glw_{sp}" for sp in ("cattle", "goats", "sheep", "pigs", "chickens")},
}


def _downloaded_raster(aoi_slug: str, key: str, data_dir: pathlib.Path, *, required: bool):
    """Open the raster the download stage registered under ``key``.

    The manifest of ``data_dir`` is the only source: no provider call, no
    conventional-name fallback. ``required`` inputs missing from the manifest
    raise; optional ones return ``None`` and the caller applies its documented
    fallback.
    """
    from ..download.catalog import resolve

    path = resolve(aoi_slug, key, data_dir=data_dir)
    if path is None:
        if required:
            raise FileNotFoundError(
                f"host ingest: '{key}' is not in the manifest of {data_dir}. "
                f"Run: malariasim download --aoi {aoi_slug} --years <y>"
            )
        return None
    return rioxarray.open_rasterio(path, masked=False).squeeze("band", drop=True)

LIVESTOCK_SPECIES: list[str] = ["cattle", "goats", "sheep", "pigs", "chickens"]


def build_host_dataset(
    aoi: AOI,
    *,
    output_dir: pathlib.Path,
    data_dir: pathlib.Path | None = None,
    skip_buildings: bool = False,
    skip_wildlife: bool = False,
    skip_sex: bool = False,
    data_root: pathlib.Path | None = None,
) -> dict:
    """Build static host density NetCDF for the ABM engine.

    Args:
        aoi: the AOI object.
        output_dir: directory for host_static.nc + manifest.
        data_dir: AOI directory whose manifest lists the downloaded rasters
            (default: ``output_dir``). The rasters are read from there; this
            stage does not call any provider.
        skip_buildings: skip Overture buildings (use urban_class heuristic).
        skip_wildlife: skip wildlife host proxy (use the neutral constant
            applied in this module).
        skip_sex: skip the WorldPop age-sex structure (~1.3 GB of source
            rasters); ``host_static.nc`` then has no ``human_male_fraction``
            and the engine uses ``mobility.male_fraction_default``.

    Returns:
        dict with 'nc_path', 'manifest_path', and stats.
    """
    data_dir = pathlib.Path(data_dir) if data_dir else pathlib.Path(output_dir)
    h, w = aoi.cells_per_side()
    target_transform = from_bounds(*aoi.bbox, w, h)
    grid_spec = {
        "crs": aoi.crs,
        "transform": target_transform,
        "height": h,
        "width": w,
    }

    results: dict = {
        "aoi_slug": aoi.slug,
        "grid": f"{h}x{w}",
    }

    # 1. Human population (WorldPop, ~100m) — sum-preserving aggregation
    pop_da = _downloaded_raster(aoi.slug, HOST_INPUT_KEYS["human"], data_dir, required=True)
    human = aggregate_to_grid(
        pop_da.values,
        pop_da.rio.transform(),
        pop_da.rio.crs,
        target_transform,
        aoi.crs_obj,
        (h, w),
        method="sum",
    )
    _NODATA = _ingest_nodata()
    human_total = float(human[human != _NODATA].sum()) if (human == _NODATA).any() else float(human.sum())
    results["human_total"] = human_total

    # 2. Livestock (GLW4, ~10km) — sum-preserving aggregation
    livestock_totals: dict[str, np.ndarray] = {}

    for species in LIVESTOCK_SPECIES:
        livestock_da = _downloaded_raster(
            aoi.slug, HOST_INPUT_KEYS[f"glw_{species}"], data_dir, required=True)
        livestock_arr = aggregate_to_grid(
            livestock_da.values,
            livestock_da.rio.transform(),
            livestock_da.rio.crs,
            target_transform,
            aoi.crs_obj,
            (h, w),
            method="sum",
        )
        livestock_totals[species] = livestock_arr

    livestock_total = sum(
        float(arr[arr != _NODATA].sum()) for arr in livestock_totals.values()
    )
    results["livestock_total"] = livestock_total

    # 3. Urban/rural classification (GHSL, 250m) — nearest-neighbour
    try:
        smod_da = _downloaded_raster(aoi.slug, HOST_INPUT_KEYS["urban_class"], data_dir, required=True)
        urban_class = aggregate_to_grid(
            smod_da.values.astype(np.float32),
            smod_da.rio.transform(),
            smod_da.rio.crs,
            target_transform,
            aoi.crs_obj,
            (h, w),
            method="nearest",
        )
        urban_class = urban_class.astype(np.int32)
        # Reclassify GHSL SMOD R2023A classes:
        #   30 → 30 (urban), 20-29 → 50 (rural), 0-19 → 20 (water)
        reclassified = np.where(urban_class == 30, 30, np.where(
            (urban_class >= 20) & (urban_class < 30), 50,
            np.where((urban_class >= 0) & (urban_class < 20), 20, 50)
        )).astype(np.int32)
        urban_class = reclassified
        n_urban = int((urban_class == 30).sum())
        n_rural = int((urban_class == 50).sum())
        results["urban_cells"] = n_urban
        results["rural_cells"] = n_rural
    except Exception as exc:
        print(f"  WARNING: GHSL load failed: {exc}", file=sys.stderr)
        print("  Filling urban_class with rural default (50).", file=sys.stderr)
        urban_class = np.full((h, w), 50, dtype=np.int32)

    # 4. Building fraction (Overture Maps, ~1m) — conservative aggregation
    building_frac = None
    if skip_buildings:
        building_frac = np.where(urban_class == 30, 0.6, 0.1).astype(np.float32)
    else:
        try:
            bld_da = _downloaded_raster(
                aoi.slug, HOST_INPUT_KEYS["building_fraction"], data_dir, required=True)
            building_frac = aggregate_to_grid(
                bld_da.values,
                bld_da.rio.transform(),
                bld_da.rio.crs,
                target_transform,
                aoi.crs_obj,
                (h, w),
                method="sum",
            )
        except Exception as exc:
            print(f"  WARNING: Building loader failed: {exc}", file=sys.stderr)
            print("  Falling back to urban_class heuristic.", file=sys.stderr)
            building_frac = np.where(urban_class == 30, 0.6, 0.1).astype(np.float32)

    # 5. Wildlife host proxy (WorldCover + JRC GSW + buildings)
    wildlife_proxy = None
    if skip_wildlife:
        wildlife_proxy = np.full((h, w), 0.3, dtype=np.float32)
    else:
        try:
            wl_da = _downloaded_raster(
                aoi.slug, HOST_INPUT_KEYS["wildlife_host_proxy"], data_dir, required=True)
            wildlife_proxy = aggregate_to_grid(
                wl_da.values,
                wl_da.rio.transform(),
                wl_da.rio.crs,
                target_transform,
                aoi.crs_obj,
                (h, w),
                method="nearest",
            )
        except Exception as exc:
            print(f"  WARNING: Wildlife loader failed: {exc}", file=sys.stderr)
            print("  Using constant 0.3.", file=sys.stderr)
            wildlife_proxy = np.full((h, w), 0.3, dtype=np.float32)

    # 5b. Fraction of men per cell (WorldPop age-sex structure, R2024B). Optional:
    # a failure leaves the variable out and the engine fills the default
    # (mobility.male_fraction_default), as for a host_static.nc that predates it.
    male_fraction = None
    if not skip_sex:
        try:
            sex_da = _downloaded_raster(
                aoi.slug, HOST_INPUT_KEYS["male_fraction"], data_dir, required=True)
            male_fraction = sex_da.values.astype(np.float32)
            default = float(CONFIG["mobility"]["male_fraction_default"])
            no_data = (male_fraction == _NODATA) | ~np.isfinite(male_fraction)
            results["male_fraction_filled_cells"] = int(no_data.sum())
            male_fraction = np.where(no_data, np.float32(default), male_fraction)
            valid = ~no_data
            if valid.any():
                results["male_fraction_mean"] = float(male_fraction[valid].mean())
                q1, q3 = np.percentile(male_fraction[valid], [25, 75])
                # Measurement S of the plan: dispersion between cells.
                results["male_fraction_iqr"] = float(q3 - q1)
        except Exception as exc:
            print(f"  WARNING: WorldPop age-sex loader failed: {exc}", file=sys.stderr)
            print("  Omitting human_male_fraction (default fraction applies).", file=sys.stderr)
            male_fraction = None

    # 6. Write NetCDF + manifest
    output_dir.mkdir(parents=True, exist_ok=True)
    nc_path = output_dir / f"{aoi.slug}_host_static.nc"
    build_host_static_nc(
        human=human,
        cattle=livestock_totals["cattle"],
        goats=livestock_totals["goats"],
        sheep=livestock_totals["sheep"],
        urban_class=urban_class,
        output_path=nc_path,
        grid_spec=grid_spec,
        pigs=livestock_totals.get("pigs"),
        chickens=livestock_totals.get("chickens"),
        building_fraction=building_frac,
        wildlife_host_proxy=wildlife_proxy,
        human_male_fraction=male_fraction,
    )
    manifest_path = write_manifest(
        output_path=nc_path,
        human=human,
        cattle=livestock_totals["cattle"],
        goats=livestock_totals["goats"],
        sheep=livestock_totals["sheep"],
        urban_class=urban_class,
        grid_spec=grid_spec,
        pigs=livestock_totals.get("pigs"),
        chickens=livestock_totals.get("chickens"),
        building_fraction=building_frac,
        wildlife_host_proxy=wildlife_proxy,
        human_male_fraction=male_fraction,
    )

    results["nc_path"] = str(nc_path)
    results["manifest_path"] = str(manifest_path)

    # Register in manifest
    from ..download.catalog import INGEST_ARTIFACTS
    register_dataset(
        aoi.slug, INGEST_ARTIFACTS["host_static"].key, None,
        str(nc_path.name),
        data_root=data_root,
        required_for_abm=True,
        variables=["human", "cattle", "goats", "sheep", "pigs",
                    "chickens", "urban_class", "building_fraction",
                    "wildlife_host_proxy"]
                  + (["human_male_fraction"] if male_fraction is not None else []),
        format="nc",
        license="CC-BY-4.0+ODbL-1.0+NASA-Cite",
        attribution=(
            "Derived from WorldPop (CC BY 4.0; population and, for the "
            "fraction of men, the R2024B age and sex structures), FAO GLW4 (CC BY 4.0), "
            "GHS-SMOD (© EU/JRC, CC BY 4.0), Overture buildings "
            "(© OpenStreetMap contributors, Overture Maps Foundation, "
            "ODbL 1.0) and ESA WorldCover (© ESA WorldCover project [2021] "
            "/ Contains modified Copernicus Sentinel data (2021) processed "
            "by ESA WorldCover consortium)."
        ),
    )
    register_dataset(
        aoi.slug, INGEST_ARTIFACTS["host_manifest"].key, None,
        str(manifest_path.name),
        data_root=data_root,
    )
    try:
        from mal_commonlib.data.licenses import warn_manifest_limits

        warn_manifest_limits(aoi.slug)
    except Exception as e:  # never break ingest over a warning
        logging.getLogger(__name__).debug("license warning skipped: %s", e)

    return results
