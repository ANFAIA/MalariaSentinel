"""Shared helpers for the ingest stage."""
from __future__ import annotations

from pathlib import Path


def register_dataset(
    aoi_slug: str,
    dataset_name: str,
    year: int | str | None,
    filename: str,
    *,
    type: str = "static",
    required_for_abm: bool = False,
    variables: list[str] | None = None,
    format: str | None = None,
    license: str | None = None,
    attribution: str | None = None,
    data_root: Path | None = None,
) -> None:
    """Register a build output in the central manifest.

    ``license``/``attribution`` follow the same convention as the download
    stage (``mal_commonlib.data.licenses.KNOWN_LICENSES``; '+'-joined ids
    for derived products). See docs/licenses.md for the decision log.

    ``update_dataset`` honours every kwarg (type / required_for_abm /
    variables / format / license / attribution); legacy callers that
    pass only a filename keep working because the extra kwargs default
    to None.
    """
    from mal_core.download.manifest import update_dataset

    update_dataset(aoi_slug, dataset_name, year, filename, type=type, required_for_abm=required_for_abm, variables=variables, format=format, license=license, attribution=attribution, data_root=data_root)


#: Manifest key whose ``period`` fixes the days the downloaded environment covers.
PERIOD_KEY = "era5_air_temp_daily"


def downloaded_years(aoi_slug: str, data_dir: Path) -> list[int]:
    """Years covered by the downloaded daily environment (manifest ``period``).

    The ingest takes its time window from what the download stage wrote, not
    from arguments of its own: the span of ``era5_air_temp_daily`` in the
    manifest of ``data_dir``.

    Raises:
        FileNotFoundError: the manifest has no such entry or no period.
    """
    from ..download.catalog import load_local_manifest

    entry = load_local_manifest(data_dir).get(PERIOD_KEY)
    period = (entry or {}).get("period")
    if not period:
        raise FileNotFoundError(
            f"ingest: '{PERIOD_KEY}' (with its period) is not in the manifest of "
            f"{data_dir}. Run: malariasim download --aoi {aoi_slug} --years <y> --months <m,...>"
        )
    return list(range(int(period["start"][:4]), int(period["end"][:4]) + 1))
