"""Download stage: the 100 m habitat artefact (contract ``habitat`` 5.0) and its coastline mask.

Plan ``docs/plans/completed/lc_class_fractions_100m.md``, scenarios in
``mal-core/tests/acceptance/lc_class_fractions_100m.feature``.

* ``coastline_mask`` is the land-polygon mask of the AOI (GSHHG clipped to the
  AOI bounding box), written as a GeoPackage and registered in the inventory.
* ``lc_class_fractions_100m`` is the per-block class-count NetCDF built from the
  land-cover provider and the coastline mask. It is registered with
  ``contract_version`` so that ingest and the ABM can refuse another version.

The ingest stage and the ABM only *resolve* the artefact (``require_lc_artefact``);
they never contact a provider or the coastline source.
"""
from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path

import xarray as xr

log = logging.getLogger(__name__)

ARTEFACT_KEY = "lc_class_fractions_100m"
MASK_KEY = "coastline_mask"
LC_100M_MANIFEST_KEY = ARTEFACT_KEY
from ..ingest.daily_nc import HABITAT_CONTRACT_VERSION as HABITAT_VERSION  # contracts.habitat, 5.0

# the artefact's own report of a missing credential: a ``skipped`` entry whose reason names the cause; the summary of
# the download counts it as a failure (download/summary.py: any status that is not downloaded, present or not requested)
_AUTH_REASON = "auth missing: credenciales de Earth Engine ausentes (earthengine authenticate)"


def artefact_path(aoi: str, data_dir: Path) -> Path:
    """``<data_dir>/<aoi>_lc_class_fractions_100m.nc`` (static: no year in the name)."""
    return Path(data_dir) / f"{aoi}_{ARTEFACT_KEY}.nc"


def mask_path(aoi: str, data_dir: Path) -> Path:
    return Path(data_dir) / f"{aoi}_{MASK_KEY}.gpkg"


def _datasets(data_dir: Path) -> dict:
    from .catalog import load_local_manifest

    return load_local_manifest(data_dir)


def _earthengine_auth_ok() -> bool:
    return (Path.home() / ".config" / "earthengine" / "credentials").exists()


def _recorded_year(path: Path) -> int | None:
    with xr.open_dataset(path) as ds:
        value = ds.attrs.get("year")
    return None if value is None else int(value)


def _file_follows_contract(path: Path) -> bool:
    """True when the file follows ``habitat`` 5.0: contract, version, shape, integer counts 0-100, sums <= 100."""
    from ..ingest.daily_nc import validate_lc_class_fractions_100m

    try:
        validate_lc_class_fractions_100m(path, expected_version=HABITAT_VERSION)
        with xr.open_dataset(path) as ds:
            counts = ds["class_count"].values.astype("int64")
    except (OSError, ValueError, KeyError):
        return False
    return bool(counts.min() >= 0 and counts.max() <= 100 and counts.sum(axis=2).max() <= 100)


def _register_artefact(aoi: str, data_root: Path, filename: str) -> None:
    from ..download.manifest import update_dataset
    from mal_commonlib.data.loaders import dynamic_world as _dw

    update_dataset(
        aoi, ARTEFACT_KEY, None, filename,
        type="static", format="nc", variables=["class_count"],
        required_for_abm=True,
        license=_dw.DOWNLOADER.get("license"),
        attribution=_dw.DOWNLOADER.get("attribution"),
        contract_version=HABITAT_VERSION,
        data_root=data_root,
    )


def _build_mask(aoi: str, out_dir: Path, cache_dir: Path | None) -> None:
    """Clip the GSHHG land polygons to the AOI bbox and register them as ``coastline_mask``."""
    import geopandas as gpd
    from shapely.geometry import box

    from mal_commonlib.aoi import AOI
    from mal_commonlib.data.loaders import coastline as _coast
    from mal_commonlib.data.loaders import dynamic_world as _dw

    from ..download.manifest import update_dataset

    aoi_obj = AOI.from_slug(aoi)
    shp = _coast._ensure_gshhg_shapefile(
        _coast._ensure_cache_dir(cache_dir), _coast.default_resolution()
    )
    coast = gpd.read_file(shp)
    if coast.crs is None:
        coast = coast.set_crs("EPSG:4326")
    bbox = _dw._aoi_bbox_wgs84(aoi_obj)
    clipped = gpd.clip(coast, gpd.GeoDataFrame(geometry=[box(*bbox)], crs="EPSG:4326"))
    path = mask_path(aoi, out_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    clipped.to_file(partial, driver="GPKG")
    os.replace(partial, path)  # no half-written mask is ever left under the final name
    update_dataset(
        aoi, MASK_KEY, None, path.name,
        type="static", format="gpkg", required_for_abm=False,
        license=_coast.DOWNLOADER.get("license"),
        attribution=_coast.DOWNLOADER.get("attribution"),
        data_root=out_dir.parent,
    )


def require_lc_artefact(aoi: str, data_dir: Path) -> Path:
    """Resolve the artefact for ingest and the ABM. Never downloads anything.

    Raises ``FileNotFoundError`` when the inventory has no entry or the file is
    missing, and ``ValueError`` when the entry has no contract version or another
    one. Every message names the artefact and tells the user to run the download stage.
    """
    data_dir = Path(data_dir)
    entry = _datasets(data_dir).get(ARTEFACT_KEY)
    if entry is None:
        raise FileNotFoundError(
            f"'{ARTEFACT_KEY}' is not in the inventory of {data_dir}. Run the download stage "
            f"first, which produces it: `malariasim download --aoi {aoi} --years <y>`. "
            "Note: `download` needs Earth Engine credentials; without them it fails (exit 4) "
            "and names this artefact and the missing credentials."
        )
    version = entry.get("contract_version")
    if version is None:
        raise ValueError(
            f"'{ARTEFACT_KEY}' in {data_dir} has no contract version (written by an older "
            f"stage). Run the download stage to register the artefact again: "
            f"`malariasim download --aoi {aoi} --years <y>`."
        )
    if str(version) != HABITAT_VERSION:
        raise ValueError(
            f"'{ARTEFACT_KEY}' in {data_dir} has contract version '{version}' but "
            f"'{HABITAT_VERSION}' is expected. Run the download stage again: "
            f"`malariasim download --aoi {aoi} --years <y>`."
        )
    path = artefact_path(aoi, data_dir)
    if not path.exists():
        raise FileNotFoundError(
            f"the file of '{ARTEFACT_KEY}' is missing: {path}. Run the download stage again: "
            f"`malariasim download --aoi {aoi} --years <y>`."
        )
    return path


def run_lc_class_100m(
    aoi: str,
    *,
    out_dir: Path,
    years: list[int],
    cache_dir: Path | None = None,
) -> dict[str, dict]:
    """Download stage for the artefact. Returns the report entries per artefact.

    Statuses: ``downloaded``, ``up to date``, ``skipped`` (with ``reason``),
    ``error`` (with ``reason``). The coastline mask is reported before the artefact.
    """
    from mal_commonlib.aoi import AOI
    from mal_commonlib.data.loaders import dynamic_world as _dw

    from ..ingest.daily_nc import (
        block_land_fraction_from_polygons,
        write_lc_class_fractions_100m,
    )

    out_dir = Path(out_dir)
    data_root = out_dir.parent
    report: dict[str, dict] = {}
    if not years:
        report[ARTEFACT_KEY] = {"status": "error", "reason": "no years requested"}
        return report
    latest = max(years)
    path = artefact_path(aoi, out_dir)
    entry = _datasets(out_dir).get(ARTEFACT_KEY)

    # P6: a valid file for the latest year is up to date; a file without a contract version
    # is re-registered (P3/D3), not rebuilt, when it follows the contract.
    if entry is not None and path.exists() and _file_follows_contract(path) and _recorded_year(path) == latest:
        if str(entry.get("contract_version")) != HABITAT_VERSION:
            _register_artefact(aoi, data_root, path.name)
        report[ARTEFACT_KEY] = {"status": "up to date"}
        return report

    if not _earthengine_auth_ok():
        reason = _AUTH_REASON
        report[ARTEFACT_KEY] = {"status": "skipped", "reason": reason}
        log.warning("%s for %s: %s; required for ABM: skipped", ARTEFACT_KEY, aoi, reason)
        return report

    # Coastline mask first (D1): obtained by the download, registered, then used.
    mask_entry = _datasets(out_dir).get(MASK_KEY)
    if mask_entry is None or not mask_path(aoi, out_dir).exists():
        try:
            _build_mask(aoi, out_dir, cache_dir)
        except Exception as exc:  # the mask is needed: report, never half-build
            kind = "coastline source unreachable" if isinstance(exc, OSError) else "coastline mask failed"
            report[MASK_KEY] = {"status": "error", "reason": f"{kind}: {exc}"}
            report[ARTEFACT_KEY] = {"status": "error", "reason": f"coastline mask missing: {kind}"}
            return report
        report[MASK_KEY] = {"status": "downloaded"}
    else:
        report[MASK_KEY] = {"status": "up to date"}

    import geopandas as gpd

    mask = gpd.read_file(mask_path(aoi, out_dir))
    aoi_obj = AOI.from_slug(aoi)

    def _land_fraction(ix0, iy0, nx, ny, b):
        return block_land_fraction_from_polygons(mask.geometry, ix0, iy0, nx, ny, b)

    cache = Path(cache_dir) if cache_dir else None
    try:
        counts, meta = _dw.load_dw_class_counts_100m(
            aoi_obj, years=years, land_fraction_fn=_land_fraction, cache_dir=cache,
        )
    except OSError as exc:
        report[ARTEFACT_KEY] = {"status": "error", "reason": f"provider unreachable: {exc}"}
        return report
    except Exception as exc:  # any other failure is reported, never left half-written
        report[ARTEFACT_KEY] = {"status": "error", "reason": f"error: {exc}"}
        return report

    # Write into a scratch folder and move into place only when complete (S5: no partial file).
    scratch = out_dir / ".lc_class_100m_partial"
    if scratch.exists():
        shutil.rmtree(scratch)
    try:
        tmp = write_lc_class_fractions_100m(
            counts, aoi=aoi, ix0=meta["ix0"], iy0=meta["iy0"], year=latest,
            output_dir=scratch, block_degrees=meta["block_degrees"],
        )
        if not _file_follows_contract(tmp):
            raise ValueError("the built file does not follow the habitat contract")
        os.replace(tmp, path)
    except Exception as exc:  # e.g. a block summing to more than 100: reported, the old file stays
        report[ARTEFACT_KEY] = {"status": "error", "reason": f"error: {exc}"}
        return report
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    _register_artefact(aoi, data_root, path.name)
    report[ARTEFACT_KEY] = {"status": "downloaded"}
    return report
