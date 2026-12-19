# SPDX-License-Identifier: MIT
"""Scenarios DA14-DA16 of the plan mal-ui-datos (docs/plans/in-process/mal-ui-datos.md, section 2, addition of
2026-12-18): the application runs its embedded Python and keeps its data in a folder of the user.

The scenario IDs are in the test names; the scenario texts (layer 1) are in the docstrings. All are [UI]: they run
against the installed application in the Linux container (tauri-driver). NOT EXECUTED YET: the container needs the
embedded Python staged for Linux arm64 (mal-ui/README.md, section Release) and Docker was closed when they were written.
The region data are present and valid (as DA13), so no test needs the network.
"""
import pytest

from dsl_embedded import *  # noqa: F401,F403

REGION = "accra-coastal-test"


@pytest.mark.ui
def test_DA14_with_the_application_freshly_installed_and_no_workspace_preparing_the_data_works(w):
    """DA14: with the application freshly installed and no workspace, preparing the data works
    Given the application as installed, with no saved workspace
    And the region accra-coastal-test whose data are present and valid in the data folder of the user
    When I press "Prepare data" without touching any option
    Then the data screen does not ask for any folder
    And the download runs first and the ingest runs after it
    And the job ends as finished
    And the region is ready in the data folder of the user
    """
    given_installed_application_without_workspace(w)
    root = given_user_data_root(w)
    given_region_present_in(w, root, REGION)
    then_data_screen_asks_for_no_folder(w)
    when_prepare_data(w, given_data_options(w, data_root=root))
    then_steps_ran(w, ["download", "ingest"])
    then_job_state_is(w, "finished", within=120)
    then_region_is_ready_in(w, root, REGION)


@pytest.mark.ui
def test_DA15_the_application_shows_the_configuration_of_the_simulation_without_any_workspace(w):
    """DA15: the application shows the configuration of the simulation without any workspace
    Given the application as installed, with no saved workspace
    When I open the simulation of the region accra-coastal-test
    Then the simulation is created at day 0
    And no message says that malariasim or a workspace is missing
    """
    given_installed_application_without_workspace(w)
    when_open_simulation_of(w, REGION)
    then_day_is(w, 0)
    then_no_error_shown(w)


@pytest.mark.ui
def test_DA16_with_a_user_data_root_what_is_downloaded_stays_there_and_the_simulation_finds_it(w):
    """DA16: with a user data root, what is downloaded stays there and the simulation finds it
    Given the application as installed, with no saved workspace
    And a data root of the user
    When I prepare the data of the region accra-coastal-test with that data root, its data present and valid
    Then the region is ready in that data root
    When I launch the live simulation of that region
    Then the simulation is created at day 0
    And it does not say that the download has to be run first
    """
    given_installed_application_without_workspace(w)
    root = given_user_data_root(w)
    given_region_present_in(w, root, REGION)
    when_prepare_data(w, given_data_options(w, data_root=root))
    then_job_state_is(w, "finished", within=120)
    then_region_is_ready_in(w, root, REGION)
    when_open_simulation_of(w, REGION)
    then_day_is(w, 0)
    then_simulation_does_not_say(w, "download")
