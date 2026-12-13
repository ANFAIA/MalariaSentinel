# SPDX-License-Identifier: MIT
"""Fixtures of the UI-driver checks: the real `UiDriver` against the contract fixture page, loaded in the minimal
spike app (the page is navigated to by file:// after the app starts). Container only (see README.md)."""
import os
import sys
from pathlib import Path

import pytest

LIVE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIVE))

PAGE = LIVE / "fixtures" / "contract_page" / "index.html"
TICK_MS = 250   # one simulated day per 250 ms on the fixture page


@pytest.fixture(scope="module")
def driver_module():
    from real_ui import UiDriver
    d = UiDriver(app=os.environ["MINIMAL_APP_BIN"], start_url=f"{PAGE.as_uri()}?tick={TICK_MS}")
    yield d
    d.close()


@pytest.fixture
def ui(driver_module):
    """A fresh application (and so a fresh page: state `none`) for every check."""
    driver_module.restart_application()
    return driver_module


def options(**over):
    base = {"region": "accra-coastal-test", "year": 2024, "month": 1, "seed": 7, "days": 30, "threads": 1,
            "population_limit": 0, "enable_transmission": True}
    return {**base, **over}
