# SPDX-License-Identifier: MIT
"""Workspaces of the data acceptance tests (plan mal-ui-datos, section 4): a folder with `.venv/bin/malariasim`, which is the
fake of `fake_malariasim.py`, and the catalogue of regions the application checks the region against.

Used by the `[UI]` driver inside the container (the application reads the folders there) and by the host checks. Pure
standard library: importing it never needs Selenium.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
FAKE = HERE / "fake_malariasim.py"
MODES = ("ok", "lines", "hang", "credentials", "ingest-fails")

# The regions the catalogue of the fixture knows (the application checks `region` against this list).
CATALOGUE = (
    "ghana:\n  name: Ghana NMCP AOI\n  bbox: [-3.5, 4.5, 1.5, 11.5]\n"
    "accra-coastal-test:\n  name: Accra test AOI\n  bbox: [-0.3, 5.5, 0.0, 5.8]\n"
)


def make_workspace(root: Path, mode: str = "ok") -> Path:
    """A fake workspace at `root`: the executable, the catalogue, the mode. The folder is replaced if it exists."""
    if mode not in MODES:
        raise ValueError(f"unknown fake mode {mode!r}")
    if root.exists():
        shutil.rmtree(root)
    bin_dir = root / ".venv" / "bin"
    bin_dir.mkdir(parents=True)
    exe = bin_dir / "malariasim"
    exe.write_text("#!/usr/bin/env python3\n" + FAKE.read_text())
    exe.chmod(0o755)
    catalogue = root / "mal-commonlib" / "src" / "mal_commonlib"
    catalogue.mkdir(parents=True)
    (catalogue / "aois.yaml").write_text(CATALOGUE)
    set_mode(root, mode)
    return root


def set_mode(workspace: Path, mode: str) -> None:
    if mode not in MODES:
        raise ValueError(f"unknown fake mode {mode!r}")
    (workspace / "fake.mode").write_text(mode + "\n")


def calls(workspace: Path) -> list[list[str]]:
    """Every argument list the fake received, in order."""
    f = workspace / "calls.jsonl"
    if not f.exists():
        return []
    return [json.loads(line) for line in f.read_text().splitlines() if line.strip()]


def job_pids(workspace: Path) -> list[int]:
    """The pids the `hang` mode wrote (the process and its child)."""
    f = workspace / "job.pids"
    return [int(p) for p in f.read_text().split()] if f.exists() else []


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def product_files(workspace: Path, aoi: str) -> list[str]:
    """The files of a region under the workspace data folder (what `download` wrote)."""
    d = workspace / "data" / aoi
    return sorted(p.name for p in d.iterdir()) if d.is_dir() else []


def seed_present_region(workspace: Path, aoi: str) -> None:
    """The product of `aoi` already on disk and registered in its manifest, as an earlier download leaves it (DA1): the
    fake reports it `present` and writes nothing."""
    d = workspace / "data" / aoi
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{aoi}_population.tif").write_text("fake product\n")
    (d / "manifest.json").write_text(json.dumps({
        "aoi": aoi,
        "datasets": {"worldpop_population": {"type": "static", "format": "tif",
                                             "files": {"worldpop_population": f"{aoi}_population.tif"}}},
        "expected_files": [f"{aoi}_population.tif"],
    }, indent=2) + "\n")


def make_real_workspace(root: Path, venv: Path, data_src: Path) -> Path:
    """The real malariasim as a workspace: `.venv` is the environment, `data` a WRITABLE copy of the data (the mount of
    the container is read-only and a download writes its manifest into it). An existing `data` folder is kept."""
    root.mkdir(parents=True, exist_ok=True)
    dot_venv = root / ".venv"
    if not dot_venv.exists():
        dot_venv.symlink_to(venv)
    data = root / "data"
    if not data.exists() and data_src.is_dir():
        shutil.copytree(data_src, data, symlinks=False)
    data.mkdir(exist_ok=True)
    return root
