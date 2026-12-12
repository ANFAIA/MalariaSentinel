"""Shared test fixtures for mal-core tests."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

# Two OpenMP runtimes in one process: torch ships its own libomp and the engine module links the
# Homebrew one. Since the engine runs in-process (plan abm-handle-unico) a test session that imports
# torch (training tests) and then builds an engine aborts ("Fatal Python error: Aborted"). This is
# the usual workaround; it is NOT a fix (see the plan, "Hallazgo de la fase 6"). Tests only.
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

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
