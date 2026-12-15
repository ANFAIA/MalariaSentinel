"""The ABM reads its inputs from the repository data root, whatever the working directory.

A run from ``mal-core/`` used to resolve ``Path("data") / aoi`` against the working directory,
found no manifest there, and refused with "No env data found" although the completeness check
(which reads the repository data root) had passed.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from mal_core.abm import wrapper
from mal_core.download import manifest as manifest_mod

AOI = "accra-coastal-test"


def _repo_data_root(root: Path) -> Path:
    aoi_dir = root / AOI
    aoi_dir.mkdir(parents=True)
    (aoi_dir / "env_2024.nc").write_bytes(b"not read: the path is what is resolved")
    (aoi_dir / "host_static.nc").write_bytes(b"not read: the path is what is resolved")
    (aoi_dir / "manifest.json").write_text(json.dumps({
        "aoi": AOI,
        "datasets": {
            "env": {
                "type": "time-series", "format": "nc", "required_for_abm": True,
                "files": {"2024": "env_2024.nc"},
            },
            "host_static": {
                "type": "static", "format": "nc", "required_for_abm": True,
                "files": {"host_static": "host_static.nc"},
            },
        },
        "expected_files": [],
    }))
    return aoi_dir


def test_env_is_resolved_from_the_repository_data_root_when_run_elsewhere(tmp_path, monkeypatch):
    root = tmp_path / "data"
    aoi_dir = _repo_data_root(root)
    monkeypatch.setattr(manifest_mod, "DATA_ROOT", root)
    elsewhere = tmp_path / "mal-core"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    flags, _ = wrapper.build_engine_flags(
        AOI, year=2024, use_lc_artifact=False, create_output_dir=False, output_dir=tmp_path / "out",
    )

    assert Path(flags["env"]) == aoi_dir / "env_2024.nc"


def test_without_the_artefact_the_declared_run_names_the_download_stage(tmp_path, monkeypatch):
    root = tmp_path / "data"
    _repo_data_root(root)
    monkeypatch.setattr(manifest_mod, "DATA_ROOT", root)
    elsewhere = tmp_path / "mal-core"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    with pytest.raises(FileNotFoundError, match=r"lc_class_fractions_100m.*download"):
        wrapper.build_engine_flags(AOI, year=2024, create_output_dir=False, output_dir=tmp_path / "out")
