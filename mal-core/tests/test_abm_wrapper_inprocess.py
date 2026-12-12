"""The default ABM route runs in this process through the ``mal_abm_state`` Handle.

The three reference entries (standard, pools, transmission) run through ``run_abm_from_manifest``
with the default ``via_api`` and must give the same files, byte for byte (SHA-256), as the
frozen reference made with the old command-line binary (``tests/abm_unico/reference_hashes.json``).
The binary is patched to fail: the default route must not run it.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

MAL_CORE = Path(__file__).resolve().parents[1]
ABM_UNICO = MAL_CORE / "tests" / "abm_unico"
HASHES = ABM_UNICO / "reference_hashes.json"


def _load_gen_reference():
    spec = importlib.util.spec_from_file_location("gen_reference", ABM_UNICO / "gen_reference.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("name", ["standard", "pools", "transmission"])
def test_in_process_route_matches_frozen_reference(name, tmp_path, monkeypatch):
    from mal_core.abm import wrapper
    from mal_core.abm.tests.scenarios import harness

    def _no_binary(self, *args, **kwargs):
        raise AssertionError("the default route ran the compiled binary")

    monkeypatch.setattr(wrapper.CppAbmWrapper, "run", _no_binary)
    monkeypatch.setattr(harness, "ROUTE", "api")          # via_api=True in the harness: the default route

    gen = _load_gen_reference()
    cfg = gen.ENTRIES[name]
    expected = json.loads(HASHES.read_text())["runs"][name]["files"]

    data_root = tmp_path / "data"
    shutil.copytree(gen._aoi_source(cfg), data_root / cfg["aoi"])   # the real AOI is never written
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    gen._run_scenario(cfg, data_root, out_dir, tmp_path / "consts")

    got = {p.name: _sha256(p) for p in sorted(out_dir.iterdir()) if p.is_file()}
    assert sorted(got) == sorted(expected), (
        f"files differ: only here {sorted(set(got) - set(expected))}, "
        f"missing {sorted(set(expected) - set(got))}")
    mismatched = sorted(n for n in expected if got[n] != expected[n])
    assert not mismatched, f"content differs: {mismatched}"
