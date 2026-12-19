# SPDX-License-Identifier: MIT
"""Scenarios DA1-DA12 of the plan mal-ui-datos (docs/plans/in-process/mal-ui-datos.md): the application prepares the data.

The scenario ID is in the test name; the scenario text (layer 1, frozen) is in the docstring. All scenarios are [UI]:
they run against the application (Linux container, tauri-driver). DA2-DA11 use the test double of malariasim
(fake_malariasim.py); DA1 and DA12 use the real malariasim on accra-coastal-test.
"""
import pytest

from dsl import *  # noqa: F401,F403


@pytest.mark.ui
def test_DA1_preparing_the_data_runs_the_download_then_the_ingest(w):
    """DA1: preparing the data runs the download and then the ingest
    Given a valid workspace and the region accra-coastal-test
    When I press "Prepare data" without touching any option
    Then the download runs first and the ingest runs after it
    And the job ends as finished
    And the region is ready for a simulation
    """
    given_workspace(w)
    when_prepare_data(w, given_data_options(w))
    then_steps_ran(w, ["download", "ingest"])
    then_job_state_is(w, "finished", within=60)
    then_region_ready(w, REGION)


@pytest.mark.ui
def test_DA2_without_options_the_defaults_of_the_command_line_are_used(w):
    """DA2: without options the defaults of the command line are used
    Given a valid workspace and the region accra-coastal-test
    When I prepare the data without touching any option
    Then the download asks for all datasets, all outputs and the data root of the workspace
    And the ingest covers every year that was downloaded
    """
    given_workspace(w)
    when_prepare_data(w, given_data_options(w))
    then_command_received(w, "download", flags={"--aoi": REGION, "--output-dir": workspace_data_root(w)},
                          absent=["--datasets", "--outputs", "--months"])   # --years is prefilled by the screen (plan §8), whatever its value
    then_command_received(w, "ingest", flags={"--aoi": REGION, "--data-root": workspace_data_root(w)},
                          absent=["--year"])


@pytest.mark.ui
def test_DA3_every_advanced_option_reaches_the_command(w):
    """DA3: every advanced option reaches the command
    Given a valid workspace
    When I fill datasets "era5", outputs "wind_6hourly", years "2024,2025", months "1,2", a data root,
         an ingest year 2024 and an ingest scope "env"
    And I prepare the data
    Then the download receives exactly those datasets, outputs, years, months and data root
    And the ingest receives exactly that year, that data root and that scope
    """
    given_workspace(w)
    root = given_data_root(w)
    when_prepare_data(w, given_data_options(w, datasets="era5", outputs="wind_6hourly", years="2024,2025",
                                            months="1,2", data_root=root, ingest_year="2024", ingest_scope="env"))
    then_command_received(w, "download", flags={"--datasets": "era5", "--outputs": "wind_6hourly",
                                                "--years": "2024,2025", "--months": "1,2", "--output-dir": root})
    then_command_received(w, "ingest", flags={"--year": "2024", "--data-root": root, "--what": "env"})


@pytest.mark.ui
@pytest.mark.parametrize("fault, option", [
    ({"years": "twenty"}, "years"),
    ({"region": "atlantis"}, "region"),
    ({"ingest_scope": "everything"}, "ingest scope"),
], ids=["years", "region", "ingest-scope"])
def test_DA4_an_invalid_option_runs_nothing_and_names_the_option(w, fault, option):
    """DA4: an invalid option runs nothing and names the option
    Given a valid workspace
    When I give <fault>  (years "twenty" | region "atlantis" | ingest scope "everything")
    And I prepare the data
    Then no job is started
    And the message names <option>
    """
    given_workspace(w)
    when_prepare_data(w, given_data_options(w, **fault))
    then_no_command_received(w)
    then_job_state_is(w, "idle")
    then_data_message_names(w, option)


@pytest.mark.ui
def test_DA5_the_output_of_the_process_is_shown_as_it_is_produced(w):
    """DA5: the log shows the output of the process as it is produced
    Given a job whose process prints a line every second
    When the job is running
    Then each line shows in the log within 3 seconds of being printed
    And the lines keep their order
    """
    given_workspace(w, mode="lines")
    when_download(w, given_data_options(w))
    then_job_state_is(w, "running")
    then_log_shows(w, [f"download: line {i}" for i in range(1, 11)], within=3)


@pytest.mark.ui
def test_DA6_stopping_a_job_ends_it_cleanly(w):
    """DA6: stopping a job ends it cleanly
    Given a job that is running
    When I stop it
    Then it ends within 10 seconds as stopped
    And no process of the job is left alive
    """
    given_workspace(w, mode="hang")
    when_download(w, given_data_options(w))
    then_job_state_is(w, "running")
    when_stop_job(w)
    then_job_state_is(w, "stopped", within=10)
    then_no_job_process_alive(w)


@pytest.mark.ui
def test_DA7_missing_earth_engine_credentials_fail_with_a_message_not_a_hang(w):
    """DA7: missing Earth Engine credentials fail with a message, not a hang
    (the layer-1 text, not amended: plan section 8; the rule "always fails in the download" is DA17)
    Given a workspace without Earth Engine credentials
    When I prepare the data of a region that needs them
    Then the job ends as failed within 60 seconds
    And the message says the credentials are missing
    """
    given_workspace(w, mode="credentials")
    when_prepare_data(w, given_data_options(w))
    then_job_state_is(w, "failed", within=60)
    then_job_says(w, "credenciales de Earth Engine ausentes")


@pytest.mark.ui
def test_DA17_missing_earth_engine_credentials_fail_in_the_download_and_the_ingest_does_not_run(w):
    """DA17: a download that cannot obtain an item fails in the download; the ingest does not run
    (added 2026-12-19 at the author's request, plan section 2)
    Given a region whose data need Earth Engine credentials that the workspace does not have
    When I prepare the data
    Then the job ends as failed in the step download, naming lc_class_fractions_100m and saying the credentials are missing
    And the ingest did not run
    """
    given_workspace(w, mode="credentials")
    when_prepare_data(w, given_data_options(w))
    then_job_state_is(w, "failed", within=60)
    then_failed_step_is(w, "download")
    then_job_says(w, "lc_class_fractions_100m", "credenciales de Earth Engine ausentes")
    then_steps_ran(w, ["download"])


@pytest.mark.ui
def test_DA8_only_one_data_job_runs_at_a_time(w):
    """DA8: only one data job runs at a time
    Given a data job that is running
    When I try to start a second data job
    Then I am told a data job is already active
    And the first one keeps running
    """
    given_workspace(w, mode="hang")
    when_download(w, given_data_options(w))
    then_job_state_is(w, "running")
    when_ingest(w, given_data_options(w))
    then_data_alert_says(w, "a data job is already active")
    then_job_state_is(w, "running")
    when_stop_job(w)
    then_job_state_is(w, "stopped", within=10)


@pytest.mark.ui
def test_DA9_a_failed_ingest_says_in_which_step_it_failed_and_keeps_the_download(w):
    """DA9: a failed ingest says in which step it failed and keeps the download
    Given a download that finishes and an ingest that fails
    When I prepare the data
    Then the job ends as failed in the step "ingest"
    And the downloaded files are still there
    And running only the ingest is offered
    """
    given_workspace(w, mode="ingest-fails")
    when_prepare_data(w, given_data_options(w))
    then_job_state_is(w, "failed")
    then_failed_step_is(w, "ingest")
    then_downloaded_files_kept(w, REGION)
    then_actions_offered(w, ["ingest"])


@pytest.mark.ui
def test_DA10_without_a_valid_workspace_the_screen_asks_for_one(w):
    """DA10: without a valid workspace the screen asks for one
    Given no saved workspace and no candidate found
    When I open the data screen
    Then it says a workspace is needed and asks for its path
    And giving a path that has no malariasim is rejected, saying what is missing
    And giving a valid path is accepted
    """
    given_no_workspace(w)
    when_open_data_screen(w)
    then_workspace_asked(w)
    when_set_workspace(w, given_folder_without_malariasim(w))
    then_data_alert_says(w, "malariasim")
    valid = given_folder_with_malariasim(w)
    when_set_workspace(w, valid)
    then_workspace_is(w, valid)


@pytest.mark.ui
def test_DA11_the_chosen_workspace_is_kept(w):
    """DA11: the chosen workspace is kept
    Given I gave a valid workspace
    When I close the application and open it again
    Then the workspace is still the one I gave
    """
    path = given_workspace(w)
    when_restart_application(w)
    then_workspace_is(w, path)


@pytest.mark.ui
def test_DA12_after_preparing_the_data_the_simulation_can_be_launched(w):
    """DA12: after preparing the data the simulation can be launched
    Given a region whose data were prepared from the data screen
    When I launch the live simulation of that region
    Then the simulation is created at day 0
    And it does not say that the download has to be run first
    """
    given_region_prepared_from_data_screen(w, REGION)
    when_launch_live_simulation(w, given_options(w, region=REGION))
    then_day_is(w, 0)
    then_simulation_does_not_say(w, "download")


@pytest.mark.ui
def test_DA13_with_the_data_already_present_preparing_them_skips_the_download(w):
    """DA13: with the data already present and valid, preparing them skips the download
    (added 2026-12-16 at the author's request: a new scenario of plan section 2)
    Given a valid workspace and the region accra-coastal-test whose data are present and valid
    When I press "Prepare data" without touching any option
    Then the download runs first, downloads nothing, and the ingest runs after it
    And the job ends as finished
    """
    given_workspace(w)
    given_present_region(w, REGION)
    when_prepare_data(w, given_data_options(w))
    then_steps_ran(w, ["download", "ingest"])
    then_data_resumed(w, "worldpop.population")
    then_job_state_is(w, "finished", within=60)


@pytest.mark.ui
def test_DA18_with_the_years_field_emptied_no_job_is_started_and_the_message_names_years(w):
    """DA18: with the years field emptied, preparing the data starts no job and the message names years
    (added 2026-12-19 at the author's request, plan section 2)
    Given a valid workspace and the region accra-coastal-test
    When I prepare the data of a region with the years field emptied
    Then no job is started
    And the message names years
    """
    given_workspace(w)
    when_prepare_data(w, given_data_options(w, years=""))
    then_no_command_received(w)
    then_job_state_is(w, "idle")
    then_data_message_names(w, "years")
