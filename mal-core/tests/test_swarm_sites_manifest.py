"""The swarm-site field travels in the manifest as the ``swarm_sites`` key (plan §8.2).

Paso 8a plumbing: the key is declared in the catalog next to ``SCENARIO_ARTIFACT``,
it is validated like any other dataset, optional (absence = the binary generates
the field), and the declared file reaches the engine config as the ``swarm_sites`` key (the Handle's config dict).
The engine itself is never executed.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from mal_core.download.catalog import (
    SWARM_SITES_ARTIFACT,
    catalog_status,
    register_swarm_sites,
    resolve_swarm_sites,
)
from mal_core.download.manifest import validate_completeness

from test_scenario_manifest import AOI, _base_datasets, _populate, _run_from_manifest, _write_manifest

SITES = [{"id": 0, "x_m": 12.5, "y_m": 40.0, "marker_type": "well"}]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    r = tmp_path / "data"
    d = _write_manifest(r, _base_datasets(("E01",)))
    _populate(d, ("E01",))
    return r


def test_the_artifact_is_declared_optional_with_the_plan_key():
    assert SWARM_SITES_ARTIFACT.key == "swarm_sites"
    assert SWARM_SITES_ARTIFACT.required_for_abm is False


def test_undeclared_key_resolves_to_none_and_no_flag(root, monkeypatch):
    assert resolve_swarm_sites(AOI, data_root=root) is None
    cfg = _run_from_manifest(root, monkeypatch, scenario=None)
    assert "swarm_sites" not in cfg


def test_register_declares_the_key_and_the_flag_reaches_the_binary(root, monkeypatch, tmp_path):
    src = tmp_path / "run" / "swarm_sites.json"
    src.parent.mkdir()
    src.write_text(json.dumps(SITES), encoding="utf-8")
    dest = register_swarm_sites(AOI, src, data_root=root)
    assert dest == root / AOI / "swarm_sites.json"
    assert resolve_swarm_sites(AOI, data_root=root) == dest
    assert validate_completeness(AOI, data_root=root) == []   # validated like any dataset
    rows = [r for r in catalog_status(AOI, data_root=root) if r["key"] == "swarm_sites"]
    assert len(rows) == 1 and rows[0]["in_manifest"] and rows[0]["on_disk"]
    cfg = _run_from_manifest(root, monkeypatch, scenario=None)
    assert cfg["swarm_sites"] == str(dest)


def test_declared_but_missing_file_is_reported_as_incomplete(root, tmp_path):
    src = tmp_path / "swarm_sites.json"
    src.write_text(json.dumps(SITES), encoding="utf-8")
    dest = register_swarm_sites(AOI, src, data_root=root)
    dest.unlink()
    assert "swarm_sites.json" in validate_completeness(AOI, data_root=root)
    with pytest.raises(FileNotFoundError):
        resolve_swarm_sites(AOI, data_root=root)


def test_register_rejects_a_missing_source(root, tmp_path):
    with pytest.raises(FileNotFoundError):
        register_swarm_sites(AOI, tmp_path / "nope.json", data_root=root)
