# SPDX-License-Identifier: MIT
"""Vocabulary of the scenarios DA14-DA16 (plan mal-ui-datos, section 2, addition of 2026-12-18). Built on the
vocabulary of dsl.py (the same world `w`); the driver helpers are in real_ui_embedded.py.
"""
import time

import real_ui_embedded as embedded
from dsl import *  # noqa: F401,F403

DATA_START_S = 60   # the job of a data preparation starts within this time after the press


def given_installed_application_without_workspace(w):
    """The application as installed: no saved workspace, the embedded Python of the bundle is the one that runs."""
    w.ui.use_embedded_python(True)   # before the first start of the application: the resource is placed then
    given_no_workspace(w)
    w.ui.open_data_screen()


def then_data_screen_asks_for_no_folder(w):
    """The data screen shows no request for a workspace folder (the embedded Python needs none)."""
    assert not w.ui.workspace_asked(), "the data screen asks for a workspace folder although the embedded Python runs"


def given_user_data_root(w):
    """A data root of the user, empty; the data of the scenario go there."""
    root = embedded.user_data_root(w.ui)
    w.memo["data_root"] = root
    return root


def given_region_present_in(w, root, region):
    """The region's data already present and valid in the data root of the user."""
    embedded.seed_present_region_in(root, region)


def then_region_is_ready_in(w, root, region):
    """The region is ready for a simulation in `root`: its manifest and the files it registers are on disk."""
    assert embedded.region_ready_in(root, region), f"{region} is not ready in {root}"


def when_open_simulation_of(w, region):
    """The live simulation of the region is launched with the defaults of the form (the scenario checks its day 0)."""
    embedded.ensure_region_for_default_root(region)   # the region's data, where the application looks by default
    w.ui.open_simulation_screen()   # the launch form is on the simulation screen (the application starts on the data one)
    when_launch(w, given_options(w, region=region))


def then_steps_ran(w, order):
    """The job's steps, in order. Overrides dsl.then_steps_ran for these scenarios: the job starts after the press, so
    the steps are read once it has started (not at once, while the screen is still idle)."""
    end = time.monotonic() + DATA_START_S
    while w.ui.data_job_state() is None or w.ui.data_job_state()["state"] == "idle":
        if time.monotonic() >= end:
            raise AssertionError(f"the data job did not start within {DATA_START_S} s")
        time.sleep(0.05)
    got = [c[0] for c in w.ui.commands_received()]
    assert got == order, f"steps ran {got}, expected {order}: {w.ui.log_lines_with_arrival(timeout=0)}"


def then_job_state_is(w, state, within=60):
    """The job reaches `state` within `within` s; on a timeout the message carries the screen's log (what the job did)."""
    try:
        w.ui.wait_data_job_state(state, within)
    except TimeoutError as exc:
        lines = [t for t, _ in w.ui.log_lines_with_arrival(timeout=0)]
        raise TimeoutError(f"{exc}; log: {lines[-12:]}") from None


def then_no_error_shown(w):
    """No error on the page; a shown error names its reason (for the report of the scenario)."""
    assert not w.ui.error_shown(), f"the page shows an error: {w.ui.reason()!r}"
