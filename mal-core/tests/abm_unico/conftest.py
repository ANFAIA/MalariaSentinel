"""Fixtures of the ATDD harness for plan abm-handle-unico (layers 2-3 wiring)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from unico_drivers import make_sut  # noqa: E402
from unico_dsl import World  # noqa: E402


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "migration: TRANSITORIO. Checks that the move to the single access kept the behaviour; "
                   "deleted when the plan is closed (phase 6).")


@pytest.fixture
def w():
    world = World(sut=make_sut())
    yield world
    world.sut.release_all()
