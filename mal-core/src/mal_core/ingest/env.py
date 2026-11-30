"""Ingest stage - build the daily env NetCDF and the 100 m land-cover artefact.

Contract ``env_nc`` 3.0 (the daily env NetCDF, one NC per AOI) and contract
``habitat`` 5.0 (``<aoi>_lc_class_fractions_100m.nc``: per-block class counts
of the 10 m Dynamic World pixels). The habitat patch GeoPackage was retired
with the individual breeding pools (docs/plans/in-process/charcas-individuales.md):
the engine reads the 100 m artefact instead, and the 1 km land-cover planes
are aggregated from it (one source of land-cover).
"""
from __future__ import annotations

import logging
import pathlib

from mal_commonlib.aoi import AOI

from ._shared import register_dataset

_LOG = logging.getLogger(__name__)


# -- public API -------------------------------------------------------------


def _earth_engine_unavailable_reason() -> str | None:
    """Return why Earth Engine cannot be used here, or None when it can."""
    try:
        from mal_commonlib.data.loaders import dynamic_world as _dw

        _dw._ensure_ee()
    except ImportError as exc:
        return f"the earthengine-api package is not installed ({exc})"
    except RuntimeError as exc:
        return str(exc).splitlines()[0]
    return None


def build_env_tensor(
    aoi,
    year: int,
    month: int,
    output_dir: pathlib.Path,
    *,
    data_root: pathlib.Path | None = None,
) -> dict:
    """Build the daily env NC and the 100 m land-cover artefact for an AOI.

    The NC build is delegated to the canonical builder in daily_nc.py. The
    100 m artefact (``lc_class_fractions_100m``, required for ABM runs) is
    built from Earth Engine (Dynamic World) with the GSHHG coast mask. When
    Earth Engine is unavailable the artefact is skipped with a warning; the
    ABM wrapper then refuses to run until it is built.

    Args:
        aoi: the AOI object or a string slug.
        year: year (metadata; the NC is multi-year daily; also the Dynamic
            World year of the 100 m artefact).
        month: month 1-12 (metadata only).
        output_dir: directory containing the downloaded raw inputs; the NC
            and the 100 m artefact are written here too.
        data_root: optional root for manifest registration (default: the
            conventional ``data/`` layout).

    Returns:
        dict with 'env_path', 'lc_100m_path' (None when skipped), and other
        metadata.
    """
    if isinstance(aoi, str):
        aoi = AOI.from_slug(aoi)

    from .daily_nc import build_daily_env_nc, build_lc_class_fractions_100m
    from ..download.catalog import INGEST_ARTIFACTS

    nc_result = build_daily_env_nc(
        aoi=aoi.slug,
        data_dir=output_dir,
    )
    register_dataset(
        aoi.slug, INGEST_ARTIFACTS["env"].key, year,
        pathlib.Path(nc_result["env_path"]).name,
        type="time-series",
        variables=nc_result["variables"],
        format="nc",
        license="CHIRPS-Cite+Copernicus-Cite+CC-BY-4.0",
        attribution=(
            "Derived from CHIRPS v2 (Funk et al. 2014), JRC GSW v1.4 "
            "(© EU/JRC, CC BY 4.0), ERA5-Land (Contains modified Copernicus "
            "Climate Change Service information [Year]) and Google Dynamic "
            "World V1 (© Google, CC BY 4.0; contains modified Copernicus "
            "Sentinel data [Year])."
        ),
        data_root=data_root,
    )

    nc_result["lc_100m_path"] = None
    reason = _earth_engine_unavailable_reason()
    if reason is None:
        lc_result = build_lc_class_fractions_100m(
            aoi.slug,
            data_dir=output_dir,
            years=[year],
            output_dir=output_dir,
        )
        nc_result["lc_100m_path"] = lc_result["lc_100m_path"]
    else:
        _LOG.warning(
            "Skipping %s for AOI '%s': %s. Build it once Earth Engine works "
            "(mal_core.ingest.daily_nc.build_lc_class_fractions_100m); "
            "the ABM run needs it.",
            INGEST_ARTIFACTS["lc_class_fractions_100m"].key, aoi.slug, reason,
        )

    try:
        from mal_commonlib.data.licenses import warn_manifest_limits

        warn_manifest_limits(aoi.slug, data_root)
    except Exception as e:  # never break ingest over a warning
        logging.getLogger(__name__).debug("license warning skipped: %s", e)
    return nc_result
