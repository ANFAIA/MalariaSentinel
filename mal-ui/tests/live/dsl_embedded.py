# SPDX-License-Identifier: MIT
"""Vocabulary of the scenarios DA14-DA16 (plan mal-ui-datos, section 2, addition of 2026-12-18). Built on the
vocabulary of dsl.py (the same world `w`); the driver helpers are in real_ui_embedded.py.
"""
import real_ui_embedded as embedded
from dsl import *  # noqa: F401,F403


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
    when_launch(w, given_options(w, region=region))
