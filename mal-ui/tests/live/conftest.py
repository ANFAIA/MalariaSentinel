# SPDX-License-Identifier: MIT
"""Fixtures of the live-simulation scenarios. The red harness wires the empty SUT."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from drivers import empty_sut  # noqa: E402
from dsl import World  # noqa: E402
from real_host import wire_real_host  # noqa: E402


def pytest_configure(config):
    for m in ("host", "ui", "view"):
        config.addinivalue_line("markers", f"{m}: scenario level [{m}] of the plan abm-en-directo")


@pytest.fixture
def w():
    """The world of one scenario. Replaced by the real drivers in the green loop (one at a time)."""
    return World(sut=wire_real_host(empty_sut()))
