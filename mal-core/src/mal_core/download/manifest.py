"""Auto-managed AOI manifest — updates data/<aoi>/manifest.json after downloads.

Single schema: the v3.1 datasets block (see the module docstring and
`mal-core/tests/test_manifest.py`).
Writes always produce v3.1. (The legacy v1 flat-files migration was removed
on 2026-09-27 — no v1 manifests exist on disk.)
"""

from __future__ import annotations
import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)


def _find_repo_root() -> Path:
    """Walk up from this file to find the repo root (has .git)."""
    p = Path(__file__).resolve().parent
    for _ in range(10):
        if (p / ".git").exists():
            return p
        p = p.parent
    return Path(__file__).resolve().parents[4]


_REPO_ROOT = _find_repo_root()
# MAL_DATA_ROOT names the data root of an installed bundle (no repository there); see mal_commonlib.config.
DATA_ROOT = Path(os.environ["MAL_DATA_ROOT"]).expanduser() if os.environ.get("MAL_DATA_ROOT", "").strip() else _REPO_ROOT / "data"


def read_manifest(aoi: str, data_root: Path | None = None) -> dict:
    """Read the v3.1 datasets-block manifest. Empty skeleton if file missing."""
    path = (data_root or DATA_ROOT) / aoi / "manifest.json"
    if not path.exists():
        return {"aoi": aoi, "datasets": {}, "expected_files": []}
    with open(path) as f:
        return json.load(f)


def resolve_dataset_file(
    aoi: str,
    dataset_name: str,
    *,
    year: int | str | None = None,
    data_dir: Path | None = None,
    data_root: Path | None = None,
    manifest: dict | None = None,
    strict: bool = True,
) -> Path | None:
    """Resolve a dataset's file path from the manifest — the single source of truth.

    Selection inside the entry's ``files`` dict:
      1. ``files[str(year)]`` when ``year`` is given and present (per-year
         datasets: era5_wind, seasonals...);
      2. ``files[dataset_name]`` (single-file datasets where the key repeats
         the dataset name: chirps_rainfall_daily, host_static...);
      3. first declared file, otherwise.

    Resolution semantics:

    * No manifest entry for ``dataset_name`` → ``None``. There is NO
      conventional-filename fallback here: the manifest is the single
      source of truth, and a dataset that was never registered does not
      exist as far as the pipeline is concerned. (The one-off migration of
      legacy directories is ``register_existing``.)
    * Entry exists but the declared file is missing on disk →
      ``FileNotFoundError`` (``strict=True``, default). A stale manifest is
      an error, never a silent fallback. ``strict=False`` returns the
      missing path instead (attempted writes / diagnostics).

    Args:
        aoi: AOI slug.
        dataset_name: manifest datasets key (e.g. ``"host_static"``).
        year: optional per-year file key.
        data_dir: directory holding the actual files. Defaults to
            ``(data_root or DATA_ROOT) / aoi``.
        data_root: parent of the AOI dir (default ``DATA_ROOT``); only used
            to locate the manifest and the default ``data_dir``.
        manifest: optional pre-loaded manifest dict (avoids re-reading; also
            lets tmp-dir tests resolve against a locally written manifest).
    """
    if manifest is None:
        manifest = read_manifest(aoi, data_root)
    entry = manifest.get("datasets", {}).get(dataset_name)
    if entry is None:
        return None
    files: dict = entry.get("files", {})
    fname: str | None = None
    if year is not None:
        if str(year) in files:
            fname = files[str(year)]
        elif any(str(k).isdigit() for k in files):
            # Per-year keyed entry without the requested year: selecting
            # another year's file silently would be a data-integrity bug.
            raise FileNotFoundError(
                f"Manifest entry '{dataset_name}' is per-year keyed "
                f"{sorted(files)} but declares nothing for {year}. "
                f"Download year {year} or fix the manifest."
            )
    if not fname:
        fname = files.get(dataset_name) or (
            next(iter(files.values()), None) if files else None
        )
    if not fname:
        return None
    if data_dir is None:
        data_dir = (data_root or DATA_ROOT) / aoi
    path = Path(data_dir) / fname
    if strict and not path.exists():
        raise FileNotFoundError(
            f"Manifest entry '{dataset_name}' exists but declares a file that "
            f"is missing on disk: {path}. Re-download it "
            f"(malariasim download --aoi {aoi} ...), or fix "
            f"{Path(data_dir) / 'manifest.json'}."
        )
    return path


def registered_years(entry: dict) -> dict[int, str]:
    """The years a time-series entry registers, as ``{year: file name}``.

    Year keys (``files["2024"]``) are read as they are. An entry written before
    the manifest registered every year (one file under the dataset's own key and
    its ``period``) is read tolerantly: the primary file is taken to hold every
    year of the ``period``, unless year keys already name it.
    """
    files = entry.get("files", {})
    out = {int(k): v for k, v in files.items() if str(k).isdigit()}
    primary = next((v for k, v in files.items() if not str(k).isdigit()), None)
    period = entry.get("period") or {}
    if primary and primary not in out.values() and period.get("start") and period.get("end"):
        for y in range(int(period["start"][:4]), int(period["end"][:4]) + 1):
            out.setdefault(y, primary)
    return out


def update_dataset(
    aoi: str,
    dataset_name: str,
    year: int | str | None,
    filename: str,
    *,
    type: str = "time-series",
    required_for_abm: bool = False,
    variables: list[str] | None = None,
    format: str | None = None,
    period: dict[str, str] | None = None,
    license: str | None = None,
    attribution: str | None = None,
    version: str | None = None,
    contract_version: str | None = None,
    covers: list[int] | None = None,
    data_root: Path | None = None,
) -> Path:
    """Update a specific dataset entry in the manifest.

    Args:
        aoi: AOI slug.
        dataset_name: dataset key (e.g. "chirps_rainfall_daily").
        year: year for per-year entries, or None for multi-year NC.
        filename: output filename.
        type: "static" | "time-series".
        required_for_abm: whether this dataset is required for ABM runs.
        variables: list of variable names in the file.
        format: file format ("tif" | "nc" | "gpkg" | "csr").
        period: for multi-year NC, {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"}.
        license: upstream license id(s) from
            ``mal_commonlib.data.licenses.KNOWN_LICENSES`` ('+'-joined for
            derived products). None leaves the existing value untouched.
        attribution: literal credit line (docs/licenses.md). None leaves
            the existing value untouched.
        version: upstream product version of the file (e.g. CHIRPS
            ``"v3.0"``); None leaves the existing value untouched.
        contract_version: contract version the file was written under
            (e.g. the 100 m artefact, ``contracts.habitat``); None leaves
            the existing value untouched.
        covers: for a multi-year NetCDF written without ``year``, the years
            whose data the file holds. Each year is registered under its own
            key (``files["2024"] = filename``), so an entry can hold several
            files, one or more per year range, and a re-run can tell which
            years are present. The key of the dataset itself keeps naming the
            *primary* file, the one single-file consumers read: the file that
            covers the most years (the latest registered one on a tie), and
            ``period`` describes that file.
    """
    root = data_root or DATA_ROOT
    path = root / aoi / "manifest.json"
    manifest = read_manifest(aoi, root)
    if dataset_name not in manifest.get("datasets", {}):
        manifest.setdefault("datasets", {})[dataset_name] = {
            "type": type,
            "format": format or filename.rsplit(".", 1)[-1],
            "required_for_abm": required_for_abm,
            "files": {},
        }
    ds = manifest["datasets"][dataset_name]
    # Update metadata fields
    ds["type"] = type
    if format:
        ds["format"] = format
    ds["required_for_abm"] = required_for_abm
    if variables:
        ds["variables"] = variables
    if license:
        ds["license"] = license
    if attribution:
        ds["attribution"] = attribution
    if version:
        ds["version"] = version
    if contract_version:
        ds["contract_version"] = contract_version

    files = ds.setdefault("files", {})
    if year:
        if period:
            ds["period"] = period
        files[str(year)] = filename
    elif covers:
        # A multi-year file: the primary keeps the widest coverage (the latest on a tie).
        legacy = registered_years(ds)  # an old single-file entry becomes year keys here
        for y, name in legacy.items():
            files.setdefault(str(y), name)
        old_primary = files.get(dataset_name)
        old_cover = sum(1 for name in legacy.values() if name == old_primary)
        if old_primary == filename or old_primary is None or len(set(covers)) >= old_cover:
            files.pop(dataset_name, None)
            ds["files"] = files = {dataset_name: filename, **files}
            if period:
                ds["period"] = period
        for y in covers:
            files[str(y)] = filename
    else:
        if period:
            ds["period"] = period
        files[dataset_name] = filename

    all_files = []
    for d in manifest.get("datasets", {}).values():
        all_files.extend(d.get("files", {}).values())
    manifest["expected_files"] = sorted(set(all_files))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(manifest, f, indent=2)
    log.info("Manifest updated: %s[%s] = %s", aoi, dataset_name, filename)
    return path


def validate_completeness(
    aoi: str, *, years: list[int] | None = None, data_root: Path | None = None
) -> list[str]:
    """Return list of missing expected files. Empty = complete.

    For daily NC entries with a ``period`` field, checks that the
    period covers the requested years rather than individual file existence.
    """
    root = data_root or DATA_ROOT
    manifest = read_manifest(aoi, root)
    data_dir = root / aoi
    missing = []

    for ds_name, ds in manifest.get("datasets", {}).items():
        period = ds.get("period")
        if period and years:
            # Daily NC entry: check period covers requested years
            period_start = period.get("start", "")
            period_end = period.get("end", "")
            if period_start and period_end:
                start_year = int(period_start[:4])
                end_year = int(period_end[:4])
                registered = registered_years(ds)
                for y in years:
                    if (y < start_year or y > end_year) and not (
                        y in registered and (data_dir / registered[y]).exists()
                    ):
                        missing.append(
                            f"{ds_name}: period {period_start}..{period_end} "
                            f"does not cover year {y}"
                        )
                # Also check that at least one file exists
                files = ds.get("files", {})
                if not any((data_dir / f).exists() for f in files.values()):
                    for f in files.values():
                        if not (data_dir / f).exists():
                            missing.append(f)
            else:
                # Incomplete period metadata
                for f in ds.get("files", {}).values():
                    if not (data_dir / f).exists():
                        missing.append(f)
        else:
            # Standard per-file check
            for f in ds.get("files", {}).values():
                if not (data_dir / f).exists():
                    missing.append(f)

    # Also check the top-level expected_files union
    for f in manifest.get("expected_files", []):
        if f not in missing and not (data_dir / f).exists():
            missing.append(f)

    return sorted(set(missing))


def get_dataset_files(
    aoi: str, dataset_name: str, year: int | str | None = None
) -> list[Path]:
    """Get file paths for a dataset, optionally filtered by year."""
    manifest = read_manifest(aoi)
    ds = manifest.get("datasets", {}).get(dataset_name)
    if not ds:
        return []
    data_dir = DATA_ROOT / aoi
    if year:
        fname = ds.get("files", {}).get(str(year))
        return [data_dir / fname] if fname else []
    return [data_dir / f for f in dict.fromkeys(ds.get("files", {}).values())]
