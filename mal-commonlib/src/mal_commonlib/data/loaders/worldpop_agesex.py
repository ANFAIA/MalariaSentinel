"""WorldPop age-and-sex structure loader: fraction of men per cell (Paso 2d).

Public surface
--------------
``load_worldpop_male_fraction(aoi, *, year=2020, cache_dir=None) -> xr.DataArray``

The ABM gives every person a sex (``HumanSoA.male``) drawn with the fraction
of men of the person's cell (plan ``individualization-paso-2d``, D-10 and
D-13 A, section 4.6). This loader produces that fraction, one ``float32`` per
AOI cell in ``[0, 1]``::

    human_male_fraction[c] = sum_ages M[c] / (sum_ages M[c] + sum_ages F[c])

Source
~~~~~~
WorldPop age and sex structures, Global 2015-2030, release **R2024B v1**,
100 m, constrained (CC BY 4.0; the WorldPop responsible-use disclaimer
applies). One raster per sex and age group per country:
``{iso3}_{f|m}_{00,01,05,10,...,90}_{year}_CN_100m_R2024B_v1.tif`` under
``https://data.worldpop.org/GIS/AgeSex_structures/Global_2015_2030/R2024B/``
``{year}/{ISO3}/v1/100m/constrained/`` (40 files of ~33 MB for Ghana; checked
2026-12-06). It is a *different path* from the Global1 population product of
``worldpop.py`` (whose R2025A template is not served per country): do not
reuse that template.

Notes
~~~~~
* Only the **fraction** is kept, never the totals: the total population of
  the run keeps coming from the Global1 product of ``worldpop.py``, so the
  totals of two releases are never mixed.
* Every raster is aggregated onto the AOI grid with the same sum-preserving
  routine as the population loader (``worldpop._read_clip``); the ~1.3 GB of
  source rasters are processed once and can be deleted afterwards
  (``delete_sources=True``): they never enter the ABM.
* Cells where the rasters hold no people (sum of both sexes == 0, or no
  coverage) are NoData (``ingest.nodata_sentinel``); the ingest stage fills
  them with ``mobility.male_fraction_default`` and the engine does the same
  for a ``host_static.nc`` without the variable.
* Literature for the use of the fraction: sex differences in time spent away
  from home are in Odero 2024 (Malar J 23:66) and Hast 2019 (Int J Health
  Geogr 18:19), see ``mobility:`` in ``model_constants.yaml``.
"""
from __future__ import annotations

import os
import pathlib
from typing import TYPE_CHECKING

import numpy as np
import xarray as xr

from mal_commonlib.data.loaders.worldpop import _OUT_NODATA, _download_to, _read_clip

if TYPE_CHECKING:
    from mal_commonlib.aoi import AOI

# R2024B age-and-sex structure of one country, one raster per (sex, age group).
_R2024B_URL_TEMPLATE = (
    "https://data.worldpop.org/GIS/AgeSex_structures/Global_2015_2030/R2024B/"
    "{year}/{iso3}/v1/100m/constrained/"
    "{iso3_lower}_{sex}_{age:02d}_{year}_CN_100m_R2024B_v1.tif"
)

# Lower bound (years) of the 20 age groups of WorldPop: 0 (under 1), 1 (1-4),
# then 5-year groups up to 90 (90 and over).
AGE_GROUPS: tuple[int, ...] = (0, 1) + tuple(range(5, 95, 5))
SEXES: tuple[str, ...] = ("f", "m")
_YEAR_RANGE = (2015, 2030)

__all__ = [
    "load_worldpop_male_fraction",
    "male_fraction_from_sums",
    "DOWNLOADER",
    "AGE_GROUPS",
    "SEXES",
]


def _default_cache_dir() -> pathlib.Path:
    """Cache directory for the age-and-sex rasters, under the XDG cache home."""
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return pathlib.Path(base) / "mal_commonlib" / "worldpop_agesex"


def _resolve_url(year: int, iso3: str, sex: str, age: int) -> str:
    """URL of the R2024B raster of one country, sex (``f``/``m``) and age group."""
    lo, hi = _YEAR_RANGE
    if not (lo <= year <= hi):
        raise ValueError(f"WorldPop R2024B supports {lo}-{hi}; got {year}.")
    if sex not in SEXES:
        raise ValueError(f"sex must be one of {SEXES}, got {sex!r}")
    if age not in AGE_GROUPS:
        raise ValueError(f"age group must be one of {AGE_GROUPS}, got {age!r}")
    return _R2024B_URL_TEMPLATE.format(
        year=year, iso3=iso3.upper(), iso3_lower=iso3.lower(), sex=sex, age=age)


def _cache_filename(iso3: str, year: int, sex: str, age: int) -> str:
    """File name the provider uses; it is also the cache key."""
    return f"{iso3.lower()}_{sex}_{age:02d}_{year}_CN_100m_R2024B_v1.tif"


def male_fraction_from_sums(
    male: np.ndarray, female: np.ndarray, *, nodata: float = _OUT_NODATA
) -> np.ndarray:
    """Fraction of men ``M / (M + F)`` per cell, float32 in ``[0, 1]``.

    ``male`` and ``female`` are the per-cell totals over all age groups. Cells
    whose total is not positive are set to ``nodata``.
    """
    male = np.asarray(male, dtype=np.float64)
    female = np.asarray(female, dtype=np.float64)
    total = male + female
    out = np.full(total.shape, nodata, dtype=np.float32)
    ok = total > 0.0
    out[ok] = np.clip(male[ok] / total[ok], 0.0, 1.0).astype(np.float32)
    return out


def load_worldpop_male_fraction(
    aoi: "AOI | str",
    *,
    year: int = 2020,
    cache_dir: pathlib.Path | None = None,
    delete_sources: bool = False,
) -> xr.DataArray:
    """Fraction of men per AOI cell from the WorldPop R2024B age-sex structure.

    Args:
        aoi: the AOI (``aoi.iso3`` is required) or a slug string.
        year: product year, 2015-2030 (default 2020, the one checked).
        cache_dir: local cache of the 40 source rasters.
        delete_sources: remove each source raster once it is aggregated (they
            are 33 MB each and the ABM never reads them).

    Returns:
        ``xr.DataArray`` ``(y, x)``, float32, on the AOI grid: men / people in
        ``[0, 1]``, ``ingest.nodata_sentinel`` where the rasters hold nobody.

    Raises:
        ValueError: ``aoi.iso3`` missing or ``year`` out of range.
        requests.HTTPError: on a download failure.
    """
    if isinstance(aoi, str):
        from mal_commonlib.aoi import AOI

        aoi = AOI.from_slug(aoi)

    iso3 = aoi.require_iso3()
    cache = pathlib.Path(cache_dir) if cache_dir is not None else _default_cache_dir()
    cache.mkdir(parents=True, exist_ok=True)

    totals: dict[str, np.ndarray | None] = {"f": None, "m": None}
    template: xr.DataArray | None = None
    for sex in SEXES:
        for age in AGE_GROUPS:
            url = _resolve_url(year, iso3, sex, age)
            path = cache / _cache_filename(iso3, year, sex, age)
            _download_to(url, path)
            da = _read_clip(aoi, path, year)
            if template is None:
                template = da
            values = np.where(da.values == _OUT_NODATA, 0.0, da.values).astype(np.float64)
            totals[sex] = values if totals[sex] is None else totals[sex] + values
            if delete_sources:
                path.unlink(missing_ok=True)

    assert template is not None and totals["f"] is not None and totals["m"] is not None
    fraction = male_fraction_from_sums(totals["m"], totals["f"])
    out = template.copy(data=fraction)
    out.name = "worldpop_male_fraction"
    out.attrs = {
        "long_name": "Fraction of men per AOI cell (WorldPop age-sex structure)",
        "units": "fraction [0,1]",
        "source": f"WorldPop age and sex structures R2024B v1, 100 m, year={year}",
        "year": year,
        "nodata": _OUT_NODATA,
    }
    out.rio.write_nodata(_OUT_NODATA, inplace=True)
    return out


DOWNLOADER = {
    "name": "worldpop_agesex",
    "description": "WorldPop age and sex structure: fraction of men per cell",
    "requires_auth": ["none"],
    "license": "CC-BY-4.0+WorldPop-harm",
    "attribution": (
        "WorldPop age and sex structures, Global 2015-2030, R2024B v1, "
        "100 m constrained, www.worldpop.org (CC BY 4.0)."),
    "is_time_series": False,
    "outputs": {
        "male_fraction": load_worldpop_male_fraction,
    },
    "manifest_keys": {
        "male_fraction": "worldpop_male_fraction",
    },
    # The ABM does not need it: without it every person gets the default
    # fraction of mobility.male_fraction_default (plan section 4.6).
    "required_for_abm": {"male_fraction": False},
}
