"""Download runner — orchestrates downloads for an AOI via the plugin registry.

Every requested output ends as one entry of the run's result (see ``summary.py`` for the vocabulary). Before a loader is
called, the output's files are checked: a file under its final name that is valid (it opens and reads) and registered
in the manifest is ``present`` and is not downloaded again, so an interrupted run resumes by being run again. Writes go
through ``.part`` files (``writer.save_product``), and an output that does not validate after writing is ``failed``.
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any

import xarray as xr

from mal_commonlib.data.download_files import is_valid_product, remove_orphan_partials

from .catalog import load_local_manifest
from .registry import DownloaderSpec, discover_downloaders
from .manifest import registered_years, update_dataset
from .writer import save_product

log = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[4]

# the artefacts built by the 100 m stage (lc_class_100m), named like datasets on the command line
_ARTEFACT_NAMES = ("lc_class_fractions_100m",)

# What is missing when a credential is absent: the cause a failed output carries (summary.py).
_AUTH_MISSING = {
    "cds": "credenciales de CDS ausentes (~/.cdsapirc o CDSAPI_RC)",
    "earthdata": "credenciales de Earthdata ausentes (EARTHDATA_TOKEN)",
    "earthengine": "credenciales de Earth Engine ausentes (earthengine authenticate)",
}


def _auth_problem(spec: DownloaderSpec) -> str | None:
    """The first credential the spec needs and the environment lacks (its cause), or None when all of them are there."""
    for auth in spec.requires_auth:
        if auth == "cds":
            # CDSAPI_RC overrides the rc location (cdsapi honours it too);
            # Path.exists() raises OSError (EPERM) under sandboxes that deny
            # the home dotfile — treat any probe error as "no auth".
            cdsapirc = Path(os.environ.get("CDSAPI_RC") or (Path.home() / ".cdsapirc"))
            try:
                have_rc = cdsapirc.exists()
            except OSError:
                have_rc = False
            if not have_rc:
                return _AUTH_MISSING[auth]
        elif auth == "earthdata":
            if not os.environ.get("EARTHDATA_TOKEN"):
                return _AUTH_MISSING[auth]
        elif auth == "earthengine":
            if not (Path.home() / ".config" / "earthengine" / "credentials").exists():
                return _AUTH_MISSING[auth]
    return None


def _missing_credentials(spec: DownloaderSpec) -> dict[str, Any] | None:
    """The ``failed`` entry of an output whose credentials are missing, or None when they are all there.

    A missing credential is a failure of the output, with its cause: the download is not complete without it
    (the exit code of ``malariasim download`` is 4, docs/concepts/download).
    """
    problem = _auth_problem(spec)
    if problem is None:
        return None
    log.error("Downloader '%s' no obtiene sus datos: %s", spec.name, problem)
    return {"status": "failed", "reason": problem}


def _standard_path(aoi: str, product: str, year: int | None, ext: str, data_dir: Path | None = None) -> Path:
    """Conventional file path of a product: ``<aoi>_<product>[_<year>].<ext>``."""
    data_dir = data_dir or (_REPO_ROOT / "data" / aoi)
    if year:
        return data_dir / f"{aoi}_{product}_{year}.{ext}"
    return data_dir / f"{aoi}_{product}.{ext}"


def _standard_path_daily(aoi: str, product: str, year_start: int, year_end: int, data_dir: Path | None = None) -> Path:
    """Path for multi-year daily NC output: data/<aoi>/<aoi>_<product>_<start>_<end>_daily.nc"""
    data_dir = data_dir or (_REPO_ROOT / "data" / aoi)
    return data_dir / f"{aoi}_{product}_{year_start}_{year_end}_daily.nc"


def _standard_path_monthly_nc(aoi: str, product: str, year_start: int, year_end: int, data_dir: Path | None = None) -> Path:
    """Path for multi-year monthly NC output: data/<aoi>/<aoi>_<product>_<start>_<end>_monthly.nc"""
    data_dir = data_dir or (_REPO_ROOT / "data" / aoi)
    return data_dir / f"{aoi}_{product}_{year_start}_{year_end}_monthly.nc"


def _present(out_dir: Path, path: Path, kind: str, manifest_key: str, file_key: str) -> bool:
    """True when ``path`` is valid and the manifest registers it under ``manifest_key`` / ``file_key``."""
    entry = load_local_manifest(out_dir).get(manifest_key, {})
    registered = entry.get("files", {}).get(file_key) == path.name
    return registered and is_valid_product(path, kind)


def _nc_years(path: Path) -> list[int]:
    """The years of a NetCDF's time axis (``time`` or ``valid_time``); the years of its name when it has none."""
    try:
        with xr.open_dataset(path) as ds:
            for dim in ("time", "valid_time"):
                if dim in ds.coords:
                    return sorted({int(y) for y in ds[dim].dt.year.values})
    except Exception:  # unreadable: the name is all that is left
        pass
    m = re.search(r"_(\d{4})_(\d{4})_(?:daily|monthly)\.nc$", path.name)
    return list(range(int(m.group(1)), int(m.group(2)) + 1)) if m else []


def _nc_months(path: Path, year: int) -> set[int]:
    """The months of ``year`` that the time axis of a NetCDF holds (empty when it cannot be read)."""
    try:
        with xr.open_dataset(path) as ds:
            for dim in ("time", "valid_time"):
                if dim in ds.coords:
                    t = ds[dim]
                    return {int(m) for m in t.dt.month.values[t.dt.year.values == year]}
    except Exception:
        pass
    return set()


def _years_covering_months(out_dir: Path, entry: dict, years: set[int], months: list[int] | None) -> set[int]:
    """Of the years on disk, those whose file holds every requested month.

    A file is registered by year, so a year whose file stops at March counted as present for a request of the whole
    year and the missing months were never fetched. Without ``months`` the request is the year as the file has it.
    """
    if not months:
        return years
    names = registered_years(entry)
    wanted = set(months)
    return {y for y in years if y in names and wanted <= _nc_months(out_dir / names[y], y)}


def _years_on_disk(aoi: str, spec: DownloaderSpec, output_name: str, out_dir: Path, fmt: str) -> set[int]:
    """The requested-years bookkeeping of a multi-year NetCDF output: the years whose file is registered and valid.

    A file that follows the naming convention (``<aoi>_<product>_<start>_<end>_<daily|monthly>.nc``), is valid and
    is not registered yet (a manifest written when only the last run's file was kept) is adopted: its years are
    read from its time axis and registered, so what is on disk and complete is not downloaded again.
    """
    key = spec.manifest_keys[output_name]
    suffix = "daily" if fmt == "daily" else "monthly"
    entry = load_local_manifest(out_dir).get(key, {})
    registered = registered_years(entry)
    valid: dict[str, bool] = {}

    def ok(name: str) -> bool:
        if name not in valid:
            valid[name] = is_valid_product(out_dir / name, "nc")
        return valid[name]

    have = {y for y, name in registered.items() if ok(name)}
    known = set(registered.values())
    pattern = re.compile(rf"^{re.escape(aoi)}_{re.escape(output_name)}_\d{{4}}_\d{{4}}_{suffix}\.nc$")
    for path in sorted(out_dir.glob(f"{aoi}_{output_name}_*_{suffix}.nc")):
        if path.name in known or not pattern.match(path.name) or not ok(path.name):
            continue
        years = _nc_years(path)
        if years:
            _register(aoi, spec, output_name, None, path, out_dir, type="time-series", format="nc", covers=years,
                      required_for_abm=bool(entry.get("required_for_abm", False)))
            have.update(years)
    return have


def _register(aoi: str, spec: DownloaderSpec, output_name: str, file_key: str | None, path: Path, out_dir: Path, **meta) -> None:
    update_dataset(
        aoi,
        spec.manifest_keys[output_name],
        file_key,
        path.name,
        license=spec.license,
        attribution=spec.attribution,
        data_root=out_dir.parent,
        **meta,
    )


def _empty_product_reason(spec: DownloaderSpec, name: str, detail: str) -> str:
    """Why a written product is not valid: the missing credential when there is one, else the validation's own words.

    A product that comes out empty (the source gave no values) when a credential the spec needs is absent is the
    credential's failure; the summary must say so, not only that the validation failed.
    """
    problem = _auth_problem(spec)
    if problem is not None:
        return f"{name} salió vacío: {problem}"
    return f"{name} {detail}"


class YearsRequired(ValueError):
    """A request that includes a time series and names no year: refused before anything is downloaded.

    The CLI reports it as a usage error (exit code 2, docs/concepts/download). Library callers get the same refusal.
    """


def years_required_message(aoi: str, names: list[str]) -> str:
    """The message of :class:`YearsRequired`: it names the option and an example that runs."""
    return (
        f"--years is required: the request includes time series ({', '.join(names)}), which are downloaded "
        f"for the years named. Example: malariasim download --aoi {aoi} --years 2024"
    )


def _artefact_requested(datasets: list[str] | None, outputs: list[str] | None) -> bool:
    """The 100 m artefact is requested by the ABM profile (no --datasets and no --outputs) or named by --datasets."""
    return (datasets is None and outputs is None) or bool(datasets and "lc_class_fractions_100m" in datasets)


def time_series_requested(
    registry: dict[str, DownloaderSpec], datasets: list[str] | None, outputs: list[str] | None,
) -> list[str]:
    """The time-series outputs a request asks for, as ``dataset.output`` (the 100 m artefact by its own name).

    Follows the selection of :func:`run_download`: the --datasets filter, the --outputs filter and the ABM profile.
    An empty list means the request is static and needs no --years.
    """
    use_abm_profile = datasets is None and outputs is None
    names: list[str] = []
    for name, spec in registry.items():
        if (datasets and name not in datasets) or not spec.is_time_series:
            continue
        for output_name in spec.outputs:
            if outputs and output_name not in outputs:
                continue
            if use_abm_profile and spec.abm_default_outputs is not None and output_name not in spec.abm_default_outputs:
                continue
            names.append(f"{name}.{output_name}")
    if _artefact_requested(datasets, outputs):
        names.append("lc_class_fractions_100m")
    return names


def _run_daily_or_monthly(aoi, aoi_obj, out_dir, cache, years, months, spec, output_name, func, fmt, required) -> dict:
    key = spec.manifest_keys[output_name]
    # Present is decided per year: every requested year must be registered and its file valid. Only the years that
    # are not are downloaded, so repeating a run, or asking for a range of years already fetched one by one,
    # fetches nothing.
    have = _years_on_disk(aoi, spec, output_name, out_dir, fmt)
    years = sorted(set(years))
    # A year is present only when its file holds the months asked for (all of them, when --months names some).
    have = _years_covering_months(out_dir, load_local_manifest(out_dir).get(key, {}), have, months) | (have - set(years))
    todo = [y for y in years if y not in have]
    if not todo:
        entry = load_local_manifest(out_dir).get(key, {})
        names = registered_years(entry)
        return {"status": "present", "files": list(dict.fromkeys(names[y] for y in years))}
    years = todo
    if fmt == "daily":
        path = _standard_path_daily(aoi, output_name, min(years), max(years), data_dir=out_dir)
    else:
        path = _standard_path_monthly_nc(aoi, output_name, min(years), max(years), data_dir=out_dir)
    if (missing := _missing_credentials(spec)) is not None:
        return missing

    result = func(aoi=aoi_obj, years=years, months=months, cache_dir=cache)
    if result is None:
        return {"status": "failed", "reason": "the source returned no data"}
    # daily: the loader's DataArray name is the contract channel; monthly_nc strips "_salinity" (ABM/ingest names)
    if fmt == "daily":
        nc_var_name = (
            output_name.removesuffix("_daily") if getattr(result, "name", None) is None else result.name
        )
    else:
        nc_var_name = output_name.removesuffix("_salinity")
    save_product(result, path, format="nc", var_name=nc_var_name)
    # A DataArray is written under ``nc_var_name`` and must hold it. A Dataset keeps its own variables (the land-cover
    # fractions of dynamic_world are one per class): it must hold at least one readable data variable, whatever its name.
    expected_var = nc_var_name if isinstance(result, xr.DataArray) else None
    if not is_valid_product(path, "nc", var=expected_var):
        path.unlink(missing_ok=True)
        what = f"the variable {nc_var_name!r}" if expected_var is not None else "a data variable"
        raise ValueError(_empty_product_reason(spec, path.name, f"does not hold {what} after writing"))
    time_dim = "time" if "time" in result.dims else "valid_time"
    t0 = str(result[time_dim].values[0])[:10]
    t1 = str(result[time_dim].values[-1])[:10]
    covers = sorted({int(y) for y in result[time_dim].dt.year.values}) or years
    _register(aoi, spec, output_name, None, path, out_dir,
              type="time-series", required_for_abm=required, format="nc", covers=covers,
              period={"start": t0, "end": t1}, version=(spec.versions or {}).get(output_name))
    log.info("    %s NC → %s (period %s to %s)", fmt, path.name, t0, t1)
    return {"status": "downloaded", "files": [path.name]}


def _run_time_series_tif(aoi, aoi_obj, out_dir, cache, years, months, spec, output_name, func, required) -> dict:
    key = spec.manifest_keys[output_name]
    targets = {yr: _standard_path(aoi, output_name, yr, "tif", data_dir=out_dir) for yr in years}
    present = {yr: _present(out_dir, p, "tif", key, str(yr)) for yr, p in targets.items()}
    if all(present.values()):
        return {"status": "present", "files": [p.name for p in targets.values()]}
    if (missing := _missing_credentials(spec)) is not None:
        return missing

    result = func(aoi=aoi_obj, years=years, months=months, cache_dir=cache)
    if result is None:
        return {"status": "failed", "reason": "the source returned no data"}

    written: list[str] = []
    has_time = "time" in result.dims or "valid_time" in result.dims
    if has_time:
        time_dim = "valid_time" if "valid_time" in result.dims else "time"
        for yr in years:
            if present[yr]:
                continue  # a valid year already on disk is not written again
            sel = result.sel({time_dim: result[time_dim].dt.year == yr})
            reduction = (spec.reductions or {}).get(output_name, "mean")
            if reduction == "sum":
                slc = sel.sum(time_dim, keep_attrs=True)
            elif reduction == "first":
                slc = sel.isel({time_dim: 0}, drop=True)
            else:
                slc = sel.mean(time_dim, keep_attrs=True)
            written.append(_write_tif(aoi, spec, output_name, out_dir, yr, slc, required, reduction))
    else:
        # Single (year, month) — 2D result, no time dim
        yr = years[0]
        if not present[yr]:
            written.append(_write_tif(aoi, spec, output_name, out_dir, yr, result, required, None))
    return {"status": "downloaded" if written else "present", "files": [p.name for p in targets.values()]}


def _write_tif(aoi, spec, output_name, out_dir, yr, data, required, reduction) -> str:
    path = _standard_path(aoi, output_name, yr, "tif", data_dir=out_dir)
    save_product(data, path, format="tif")
    if not is_valid_product(path, "tif"):
        path.unlink(missing_ok=True)
        raise ValueError(f"{path.name} is not a valid GeoTIFF after writing")
    _register(aoi, spec, output_name, str(yr), path, out_dir,
              type="time-series", required_for_abm=required, format="tif")
    if reduction is None:
        log.info("    %s → %s", yr, path.name)
    else:
        log.info("    %s aggregate (%s) → %s", yr, reduction, path.name)
    return path.name


def _run_static(aoi, aoi_obj, out_dir, cache, spec, output_name, func, required) -> dict:
    key = spec.manifest_keys[output_name]
    candidates = {ext: _standard_path(aoi, output_name, None, ext, data_dir=out_dir) for ext in ("nc", "tif")}
    for ext, path in candidates.items():
        if _present(out_dir, path, ext, key, key):
            return {"status": "present", "files": [path.name]}
    if (missing := _missing_credentials(spec)) is not None:
        return missing

    result = func(aoi=aoi_obj, cache_dir=cache)
    if result is None:
        return {"status": "failed", "reason": "the source returned no data"}
    ext = "nc" if isinstance(result, xr.Dataset) else "tif"
    path = candidates[ext]
    save_product(result, path)
    if not is_valid_product(path, ext):
        path.unlink(missing_ok=True)
        raise ValueError(_empty_product_reason(spec, path.name, f"is not a valid {ext} file after writing"))
    _register(aoi, spec, output_name, None, path, out_dir,
              type="static", required_for_abm=required, format=ext)
    log.info("    → %s", path.name)
    return {"status": "downloaded", "files": [path.name]}


def _run_output(aoi, aoi_obj, out_dir, cache, years, months, spec, output_name, func) -> dict:
    """One output of one dataset, as an entry of the run's result. A failure of the output is its ``failed`` entry."""
    required = bool(spec.required_for_abm and spec.required_for_abm.get(output_name, False))
    log.info("  %s.%s", spec.name, output_name)
    try:
        if not spec.is_time_series:
            return _run_static(aoi, aoi_obj, out_dir, cache, spec, output_name, func, required)
        fmt = (spec.formats or {}).get(output_name, "monthly")
        if fmt in ("daily", "monthly_nc"):
            return _run_daily_or_monthly(aoi, aoi_obj, out_dir, cache, years, months, spec, output_name, func, fmt, required)
        return _run_time_series_tif(aoi, aoi_obj, out_dir, cache, years, months, spec, output_name, func, required)
    except Exception as e:
        log.error("Download failed for %s.%s: %s", spec.name, output_name, e)
        return {"status": "failed", "reason": str(e)}


def _dataset_entry(outputs: dict[str, dict]) -> dict[str, Any]:
    """The dataset-level entry: ``error`` when an output failed (the cause of each one), else ``ok``."""
    failed = [o for o, i in outputs.items() if i["status"] == "failed"]
    if failed:
        return {"status": "error", "outputs": outputs,
                "reason": "; ".join(f"{o}: {outputs[o].get('reason', '')}" for o in failed)}
    return {"status": "ok", "outputs": outputs}





def run_download(
    aoi: str,
    datasets: list[str] | None = None,
    outputs: list[str] | None = None,
    years: list[int] | None = None,
    months: list[int] | None = None,
    output_dir: str | Path | None = None,
    cache_dir: str | Path | None = None,
    **kwargs,
) -> dict[str, Any]:
    """Download datasets for an AOI, using standard naming + manifest registration.

    Returns one entry per dataset (``status``: ``ok`` | ``error``, with ``outputs``: one entry per requested output,
    see ``summary.py``), one entry per artefact of the 100 m habitat stage, and an ``error`` entry for each requested
    name that does not exist. A missing credential is an output that failed, with its cause. ``summary.summarise``
    turns it into the command's summary and its exit code.

    Raises :class:`YearsRequired` before anything is downloaded when the request includes a time series and names no
    year: a time series cannot be left out silently, so it is refused rather than reported.
    """
    from mal_commonlib.aoi import AOI

    aoi_obj = AOI.from_slug(aoi)
    registry = discover_downloaders()
    if not registry:
        return {"downloaders": {"status": "error", "reason": "No downloaders registered"}}
    if not years and (names := time_series_requested(registry, datasets, outputs)):
        raise YearsRequired(years_required_message(aoi, names))

    selected = {k: v for k, v in registry.items() if not datasets or k in datasets}
    out_dir = Path(output_dir) if output_dir else (_REPO_ROOT / "data" / aoi)
    out_dir.mkdir(parents=True, exist_ok=True)
    cache = Path(cache_dir) if cache_dir else None
    # the unfinished files of an interrupted run are not data: they go before anything is written
    remove_orphan_partials(out_dir, cache)

    results: dict[str, Any] = {}
    for name in datasets or []:
        if name not in registry and name not in _ARTEFACT_NAMES:
            results[name] = {"status": "error", "reason": "unknown dataset"}
    known_outputs = {o for spec in registry.values() for o in spec.outputs}
    if outputs:
        unknown = sorted(set(outputs) - known_outputs)
        if unknown:
            results["outputs"] = {"status": "error", "reason": f"unknown output(s): {', '.join(unknown)}"}

    use_abm_profile = datasets is None and outputs is None
    for name, spec in selected.items():
        per_output: dict[str, dict] = {}
        for output_name, func in spec.outputs.items():
            if outputs and output_name not in outputs:
                continue
            if use_abm_profile and spec.abm_default_outputs is not None and output_name not in spec.abm_default_outputs:
                continue
            per_output[output_name] = _run_output(
                aoi, aoi_obj, out_dir, cache, years, months, spec, output_name, func,
            )
        results[name] = _dataset_entry(per_output)

    # The 100 m habitat artefact and its coastline mask (plan lc_class_fractions_100m).
    # The artefact is built for the latest requested year: the guard above has made sure years are given.
    if _artefact_requested(datasets, outputs):
        from .lc_class_100m import run_lc_class_100m

        try:
            results.update(run_lc_class_100m(aoi, out_dir=out_dir, years=years, cache_dir=cache))
        except Exception as e:  # reported as a failure of the artefact; the other datasets are kept
            log.error("100 m artefact failed: %s", e)
            results["lc_class_fractions_100m"] = {"status": "error", "reason": str(e)}

    # One aggregated usage-limit warning per run (docs/licenses.md)
    try:
        from mal_commonlib.data.licenses import warn_manifest_limits

        warn_manifest_limits(aoi)
    except Exception as e:  # never break a download over a warning
        log.debug("license warning skipped: %s", e)

    return results
