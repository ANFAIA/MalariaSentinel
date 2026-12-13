# SPDX-License-Identifier: MIT
"""Fixtures of the live-simulation scenarios. The red harness wires the empty SUT."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from real_drivers import close_sut, composite_sut  # noqa: E402
from dsl import World  # noqa: E402
from real_host import wire_real_host  # noqa: E402


# driver_checks verify the real UI driver against a fixture page, in the container (see its README): not scenarios
collect_ignore = ["driver_checks", "fixtures"]


def pytest_configure(config):
    for m in ("host", "ui", "view"):
        config.addinivalue_line("markers", f"{m}: scenario level [{m}] of the plan abm-en-directo")


@pytest.fixture
def w():
    """The world of one scenario. Real operations where they exist, the empty SUT for the rest."""
    sut = wire_real_host(composite_sut())
    yield World(sut=sut)
    close_sut(sut)
