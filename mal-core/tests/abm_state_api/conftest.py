"""Fixtures of the ABM state API ATDD harness (layer 3 wiring)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from abm_state_drivers import make_sut  # noqa: E402
from abm_state_dsl import World  # noqa: E402


@pytest.fixture
def w() -> World:
    """A fresh world over the driver returned by `make_sut()`."""
    return World(sut=make_sut())
