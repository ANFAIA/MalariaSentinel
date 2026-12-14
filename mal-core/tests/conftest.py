"""Shared test fixtures for mal-core tests."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from _network_guard import NetworkGuard

# Modules that run ingest or download code get the network guard (see _network_guard.py).
_OFFLINE_SOURCE_MARKERS = ("mal_core.ingest", "mal_core.download", "run_download", "build_env_tensor")
_source_cache: dict[str, bool] = {}


def pytest_configure(config):
    config.addinivalue_line("markers", "offline: no non-loopback network access is allowed (network guard)")


def pytest_collection_modifyitems(config, items):
    for item in items:
        path = str(item.path)
        if path not in _source_cache:
            try:
                text = item.path.read_text(encoding="utf-8")
            except OSError:
                text = ""
            _source_cache[path] = any(m in text for m in _OFFLINE_SOURCE_MARKERS)
        if _source_cache[path]:
            item.add_marker(pytest.mark.offline)


@pytest.fixture(autouse=True)
def offline_guard(request, monkeypatch):
    """Offline tests: any non-loopback connection fails. Yields the guard (its ``attempts``)."""
    if request.node.get_closest_marker("offline") is None:
        yield None
        return
    guard = NetworkGuard()
    guard.install(monkeypatch)
    yield guard

# Helper modules such as `_habitat_fixtures` live next to the tests and are
# imported by module name. pytest's default "prepend" import mode adds this
# directory to sys.path; `--import-mode=importlib` does not, so make it
# explicit and keep both invocations working.
_TESTS_DIR = str(Path(__file__).resolve().parent)
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)


@pytest.fixture
def write_manifest():
    """Write a manifest.json (v3.1 datasets block) into a tmp data dir.

    Since the catalog went manifest-only (2026-10-04), tests must register
    the files they write — which also proves resolution honours the
    manifest regardless of the filenames used.
    """
    def _write(data_dir, datasets: dict, period: dict | None = None) -> None:
        """datasets: {manifest_key: filename | {year: filename}}."""
        block = {}
        for key, val in datasets.items():
            files = val if isinstance(val, dict) else {key: val}
            entry = {"files": files}
            if period is not None:
                entry["period"] = period
            block[key] = entry
        (data_dir / "manifest.json").write_text(
            json.dumps({"datasets": block})
        )
    return _write
