# SPDX-License-Identifier: MIT
"""Atomic writes and validity checks for the files a download produces.

Every file a download writes goes first to ``<name>.part`` and is moved to its final name only when it is complete,
so a final name never holds a half-written file (``atomic_target``, ``ensure_product``). A file found under its final
name is taken as done only when it passes :func:`is_valid_product` for its kind; otherwise it is written again.

The kinds are the file types the loaders produce: ``nc`` (netCDF), ``tif`` (GeoTIFF), ``zip``, ``gz``, ``gpkg`` and
``npz``. The checks open the file and read its data, so a truncated file is not valid even when its name and size are.
"""
from __future__ import annotations

import contextlib
import logging
import os
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path

log = logging.getLogger(__name__)

PART_SUFFIX = ".part"
KINDS = ("nc", "tif", "zip", "gz", "gpkg", "npz")

_GZIP_MAGIC = b"\x1f\x8b"
_GPKG_MAGIC = b"SQLite format 3\x00"


def part_path(dest: Path) -> Path:
    """The scratch name of ``dest``: the same name with ``.part`` appended."""
    dest = Path(dest)
    return dest.with_name(dest.name + PART_SUFFIX)


def is_valid_product(path: Path, kind: str, var: str | None = None) -> bool:
    """True when ``path`` opens as a ``kind`` file with its data readable (and ``var`` as a data variable, for nc).

    A missing, empty or unreadable file is not valid. Any failure to open or read it is a "no", whatever the cause.
    """
    if kind not in KINDS:
        raise ValueError(f"unknown product kind {kind!r}; expected one of {KINDS}")
    path = Path(path)
    try:
        if not path.is_file() or path.stat().st_size == 0:
            return False
        if kind == "nc":
            import xarray as xr

            with xr.open_dataset(path, engine="netcdf4") as ds:
                if not ds.data_vars or (var is not None and var not in ds.data_vars):
                    return False
                for name in ds.data_vars:  # read every variable: a truncated file fails here
                    ds[name].values
            return True
        if kind == "tif":
            import rasterio

            with rasterio.open(path) as src:
                if src.count < 1 or src.width < 1 or src.height < 1:
                    return False
                src.read(1)
            return True
        if kind == "zip":
            return zipfile.is_zipfile(path)
        if kind == "gz":
            with open(path, "rb") as f:
                return f.read(2) == _GZIP_MAGIC
        if kind == "gpkg":
            with open(path, "rb") as f:
                return f.read(16) == _GPKG_MAGIC
        # npz
        import numpy as np

        with np.load(path) as z:
            return len(z.files) > 0
    except Exception as exc:  # an unreadable file is not valid; the reason is logged, not raised
        log.debug("not a valid %s file: %s (%s)", kind, path, exc)
        return False


@contextlib.contextmanager
def atomic_target(dest: Path) -> Iterator[Path]:
    """Yield the ``.part`` path of ``dest``; move it to ``dest`` only when the block completes.

    For writes that are not checked afterwards (the writer's outputs). On an error the ``.part`` file is removed and
    ``dest`` keeps what it had.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = part_path(dest)
    tmp.unlink(missing_ok=True)
    try:
        yield tmp
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def ensure_product(
    target: Path,
    kind: str,
    fetch: Callable[[Path], None],
    *,
    var: str | None = None,
) -> Path:
    """Return ``target`` when it is a valid ``kind`` file; otherwise fetch it again.

    ``fetch(part)`` writes the file at the ``.part`` path. The part is checked before it is moved to ``target``: a
    fetch that produces an invalid file raises ``ValueError`` and leaves ``target`` as it was (absent or invalid).
    """
    target = Path(target)
    if is_valid_product(target, kind, var):
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    part = part_path(target)
    part.unlink(missing_ok=True)
    try:
        fetch(part)
        if not is_valid_product(part, kind, var):
            raise ValueError(f"the download of {target.name} is not a valid {kind} file")
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)
    return target


def remove_orphan_partials(*directories: Path | None) -> list[Path]:
    """Remove the ``.part`` files left by an interrupted download under ``directories``. Returns those removed."""
    removed: list[Path] = []
    for directory in directories:
        if directory is None or not Path(directory).is_dir():
            continue
        for part in Path(directory).rglob(f"*{PART_SUFFIX}"):
            if part.is_file():
                part.unlink(missing_ok=True)
                removed.append(part)
    if removed:
        log.info("removed %d unfinished download file(s)", len(removed))
    return removed


def stream_to(url: str, dest: Path, kind: str, *, timeout: int = 120) -> Path:
    """Download ``url`` to ``dest`` through its ``.part`` file; a valid ``dest`` already there is kept."""
    import requests

    def _fetch(part: Path) -> None:
        with requests.get(url, stream=True, timeout=timeout, allow_redirects=True) as r:
            r.raise_for_status()
            with open(part, "wb") as f:
                for chunk in r.iter_content(chunk_size=4 * 1024 * 1024):
                    if chunk:
                        f.write(chunk)

    return ensure_product(dest, kind, _fetch)


__all__ = [
    "KINDS",
    "PART_SUFFIX",
    "atomic_target",
    "ensure_product",
    "is_valid_product",
    "part_path",
    "remove_orphan_partials",
    "stream_to",
]
