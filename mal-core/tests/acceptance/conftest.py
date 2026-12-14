"""Fixtures of the lc_class_fractions_100m acceptance suite (layer 3 wiring)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from drivers import Area  # noqa: E402


@pytest.fixture
def area(tmp_path, monkeypatch, offline_guard):
    """A fresh AOI data root with the fakes installed; the network guard is active."""
    return Area(tmp_path, monkeypatch, guard=offline_guard)
