"""Temporary copies of the synthetic AOI, for tests that run the ABM on it.

The real AOI under ``runs/synthetic/`` is never written: every run works on a copy made here.
Imported by module name from the tests (``conftest.py`` puts ``tests/`` on ``sys.path``).
"""
from __future__ import annotations

import shutil
from pathlib import Path

from mal_core.abm.tests.scenarios import harness

REPO = Path(__file__).resolve().parents[2]      # tests -> mal-core -> raíz del repositorio


def aoi_source(aoi: str) -> Path:
    """The synthetic AOI directory under ``runs/synthetic/``."""
    return REPO / "runs" / "synthetic" / aoi


def copy_aoi(tmp_path: Path) -> Path:
    """A temporary data root holding a copy of the synthetic AOI (``harness.AOI_SLUG``)."""
    data_root = tmp_path / "data"
    shutil.copytree(aoi_source(harness.AOI_SLUG), data_root / harness.AOI_SLUG)
    return data_root
