# SPDX-License-Identifier: MIT
"""Scenarios V1-V18 of the plan mal-ui-escenarios (the Scenarios tab). The text is in each docstring.

Each test goes only through the steps of dsl_scenarios.py, on the world ``sv`` (drivers_scenarios.ScenariosWorld).
The levels are: V1-V3 catalog, V4-V8 and V14-V16 screen, V9-V13 replay, V17-V18 record. On the host, against the
empty SUT, every test is red for ``NotImplementedError: empty SUT ...`` raised by its first driver operation.
"""
import pytest

import test_08_escala as t8
from dsl_scenarios import (
    given_catalogue, given_recording, given_scenario_that_launches, given_scenario_with_fixed_seed,
    given_scenarios_tab, given_test_files, given_test_run_record, given_viewer_at_last_step,
    given_viewer_paused_at, given_viewer_played_forward_to, given_playback_running, then_catalogue_has_ids,
    then_control_offered, then_each_entry_shows_its_fields, then_entry_is_the_text_of_test,
    then_entry_result, then_every_entry_status_is, then_list_filter_kept, then_list_holds_no_simulation_control,
    then_listed, then_nothing_listed, then_no_duplicates, then_no_playback_control, then_no_recording_notice,
    then_only_matching_listed, then_page_says_no_match, then_playback_stopped_at_end, then_recorded_steps_playable,
    then_recording_matches_published_states, then_recordings_same, then_sidebar_result,
    then_sidebar_shows_only_test_info, then_step_holds_for_ticks, then_step_is, then_steps_shown_in_order,
    then_view_equals_first_time, then_viewer_is_read_only, then_viewer_shows_live_parts, then_viewer_shows_step,
    when_back_to_list, when_catalogue_is_built, when_choose, when_pause, when_play, when_run_scenario, when_search,
    when_step_back, when_step_forward,
)
from drivers_scenarios import empty_world

LIVE_TESTS = "mal-ui/tests/live"

# every L scenario that has a test (L48 has none in the repository) and every DA scenario
ALL_SCENARIO_IDS = [f"L{n}" for n in range(1, 62) if n != 48] + [f"DA{n}" for n in range(1, 19)]

REASON_L57 = "the zoom window was 500 m, not the whole cell"


LEVELS = ("catalog", "replay", "screen", "record")


def level(name):
    """Marks a scenario with its plan level ([catalog], [replay], [screen], [record]). A plain attribute, not a
    pytest mark: the root pyproject runs with --strict-markers and does not register these four names."""
    assert name in LEVELS, name

    def mark(fn):
        fn.scenario_level = name
        return fn

    return mark


@pytest.fixture
def sv():
    """The world of one scenario: empty drivers until the SUT is wired (see drivers_scenarios.py)."""
    yield empty_world()


# --- catalog ---------------------------------------------------------------------------------------------------------

@level("catalog")
def test_V1_catalogue_lists_every_acceptance_scenario(sv):
    """V1: the catalogue lists every acceptance scenario of both plans
    Given the tests of the live-simulation plan and of the data plan
    When the catalogue is built
    Then it holds one entry for each scenario id from L1 to L61 and from DA1 to DA18 that has a test
    And no id appears twice
    And a scenario that is run with several cases is one entry, not several
    """
    given_test_files(sv, [LIVE_TESTS])
    when_catalogue_is_built(sv)
    then_catalogue_has_ids(sv, ALL_SCENARIO_IDS)
    then_no_duplicates(sv)


@level("catalog")
def test_V2_each_entry_carries_what_the_test_says_about_itself(sv):
    """V2: each entry carries what the test says about itself
    Given the test of scenario L56
    When the catalogue is built
    Then its entry has the id "L56", the title written in its test and the text of its scenario
    And its steps are the lines of the text, in order, each tagged Given, When, Then or And
    And the text of the entry is exactly the text written in the test
    """
    given_test_files(sv, [LIVE_TESTS])
    when_catalogue_is_built(sv)
    then_entry_is_the_text_of_test(sv, "L56", t8.test_L56_view_shows_the_cell_size_and_a_scale_bar)


@level("catalog")
def test_V3_each_entry_says_whether_its_test_passes(sv):
    """V3: each entry says whether its test passes
    Given a record of the last test run in which L56 passed, L57 failed and L58 was not run
    When the catalogue is built with that record
    Then the entry of L56 says passed, the entry of L57 says failed with the reason, and the entry of L58 says not run
    And a catalogue built without any record says not run for every entry
    """
    given_test_run_record(sv, passed=["L56"], failed={"L57": REASON_L57}, not_run=["L58"])
    when_catalogue_is_built(sv)
    then_entry_result(sv, "L56", "passed")
    then_entry_result(sv, "L57", "failed", reason=REASON_L57)
    then_entry_result(sv, "L58", "not run")
    when_catalogue_is_built(sv, with_record=False)
    then_every_entry_status_is(sv, "not run")


# --- screen: search and list -----------------------------------------------------------------------------------------

@level("screen")
def test_V4_search_filters_by_id_title_and_description(sv):
    """V4: the search filters by id, title and description
    Given the catalogue
    When I type "swarm" in the search
    Then only the scenarios whose id, title or description contain "swarm" are listed, whatever the letter case
    And typing an exact id such as "L12" lists that scenario and no other
    And with several words every word must appear
    """
    given_catalogue(sv)
    given_scenarios_tab(sv)
    when_search(sv, "swarm")
    then_only_matching_listed(sv, "swarm")
    when_search(sv, "Swarm")
    then_only_matching_listed(sv, "Swarm")
    when_search(sv, "L12")
    then_listed(sv, ["L12"])
    when_search(sv, "swarm radius")
    then_only_matching_listed(sv, "swarm radius")


@level("screen")
def test_V5_search_that_matches_nothing_says_so(sv):
    """V5: a search that matches nothing says so
    Given the catalogue
    When I type a text that no scenario contains
    Then no entry is listed
    And the page says that no scenario matches
    """
    given_catalogue(sv)
    when_search(sv, "zz-no-scenario-contains-this")
    then_nothing_listed(sv)
    then_page_says_no_match(sv)


@level("screen")
def test_V6_list_reads_like_a_blog(sv):
    """V6: the list reads like a blog
    Given the Scenarios tab with no search typed
    When I look at the list
    Then each entry shows its title and its description, and its id and its result
    And the list holds no control of the simulation
    """
    given_catalogue(sv)
    given_scenarios_tab(sv)
    then_each_entry_shows_its_fields(sv)
    then_list_holds_no_simulation_control(sv)


# --- screen: the viewer ----------------------------------------------------------------------------------------------

@level("screen")
def test_V7_choosing_a_scenario_opens_the_viewer_at_its_first_step_read_only(sv):
    """V7: choosing a scenario opens the viewer at its first step, read only
    Given the list of scenarios
    When I choose a scenario that has a recording
    Then the viewer shows the same map, summary and series that the live simulation shows
    And it shows the first recorded step
    And there is no launch form, no left sidebar, no edit tools and no continue or pause of the engine
    """
    given_catalogue(sv)
    given_scenarios_tab(sv)
    when_choose(sv, "L56")
    then_viewer_shows_live_parts(sv)
    then_viewer_shows_step(sv, 1)
    then_viewer_is_read_only(sv)


@level("screen")
def test_V8_right_sidebar_shows_only_the_information_of_the_test(sv):
    """V8: the right sidebar shows only the information of the test
    Given the viewer open on scenario L56
    When I look at the right sidebar
    Then it shows the id, the title, the text of the scenario, its steps and whether its test passes
    And it shows nothing else
    """
    given_catalogue(sv)
    given_scenarios_tab(sv)
    when_choose(sv, "L56")
    then_sidebar_shows_only_test_info(sv, "L56")


@level("screen")
def test_V14_scenario_without_recording_still_shows_its_information(sv):
    """V14: a scenario without a recording still shows its information
    Given a scenario that has no simulation to show, such as a data-screen scenario
    When I choose it
    Then the sidebar shows its information
    And the viewer says that this scenario has no recording
    And no playback control is offered
    """
    given_catalogue(sv)
    given_scenarios_tab(sv)
    when_choose(sv, "DA1")
    then_sidebar_shows_only_test_info(sv, "DA1")
    then_no_recording_notice(sv)
    then_no_playback_control(sv)


@level("screen")
def test_V15_failing_test_is_shown_as_failed_with_its_reason(sv):
    """V15: a failing test is shown as failed with its reason
    Given a scenario whose test failed in its last run
    When I choose it
    Then the sidebar says failed and gives the reason
    And the steps recorded before the failure can be played
    """
    given_test_run_record(sv, passed=[], failed={"L57": REASON_L57}, not_run=[])
    given_catalogue(sv)
    given_scenarios_tab(sv)
    when_choose(sv, "L57")
    then_sidebar_result(sv, "failed", reason=REASON_L57)
    then_recorded_steps_playable(sv)


@level("screen")
def test_V16_going_back_to_the_list_keeps_the_search(sv):
    """V16: going back to the list keeps the search
    Given the viewer opened from a list filtered by "swarm"
    When I go back to the list
    Then the list is filtered by "swarm" as before
    """
    given_catalogue(sv)
    given_scenarios_tab(sv)
    when_search(sv, "swarm")
    when_choose(sv, "L58")
    when_back_to_list(sv)
    then_list_filter_kept(sv, "swarm")


# --- replay: playback of a recording ---------------------------------------------------------------------------------

@level("replay")
def test_V9_play_advances_through_the_recorded_steps(sv):
    """V9: play advances through the recorded steps
    Given the viewer open on a recording of 30 steps at its first step
    When I press play
    Then the steps are shown in order, one after the other, up to the last one
    And at the last step the playback stops by itself
    """
    given_recording(sv, 30)
    then_step_is(sv, 1)
    when_play(sv)
    then_steps_shown_in_order(sv, 30)
    then_playback_stopped_at_end(sv)


@level("replay")
def test_V10_pause_holds_the_step(sv):
    """V10: pause holds the step
    Given a playback that is running
    When I press pause
    Then the step shown stays the same for as long as I do not act
    """
    given_recording(sv, 30)
    given_playback_running(sv)
    when_pause(sv)
    then_step_holds_for_ticks(sv, 5)


@level("replay")
def test_V11_stepping_forward_and_back_moves_one_step_at_a_time(sv):
    """V11: stepping forward and back moves one step at a time
    Given the viewer paused at step 10 of a recording
    When I step forward
    Then step 11 is shown
    When I step back twice
    Then step 9 is shown
    """
    given_recording(sv, 30)
    given_viewer_paused_at(sv, 10)
    when_step_forward(sv)
    then_step_is(sv, 11)
    when_step_back(sv)
    when_step_back(sv)
    then_step_is(sv, 9)


@level("replay")
def test_V12_going_back_shows_exactly_what_was_shown_before(sv):
    """V12: going back shows exactly what was shown before
    Given the viewer that showed step 10 while playing forward
    When I step back from step 11 to step 10
    Then the map, the summary and the series equal those shown the first time at step 10
    """
    given_recording(sv, 30)
    given_viewer_played_forward_to(sv, 10)
    when_step_forward(sv)
    when_step_back(sv)
    then_view_equals_first_time(sv, 10)


@level("replay")
def test_V13_first_and_last_step_are_the_limits(sv):
    """V13: the first and the last step are the limits
    Given the viewer at the first step
    Then stepping back is not offered
    Given the viewer at the last step
    Then stepping forward is not offered and play is not offered
    """
    given_recording(sv, 30)
    then_control_offered(sv, "back", False)
    given_viewer_at_last_step(sv)
    then_control_offered(sv, "forward", False)
    then_control_offered(sv, "play", False)


# --- record: running a scenario and recording it ---------------------------------------------------------------------

@level("record")
def test_V17_running_a_scenario_records_the_steps_the_application_showed(sv):
    """V17: running a scenario records the steps the application showed
    Given a scenario that launches a simulation
    When the scenario is run
    Then a recording is made holding one step for each state the application published, in order
    And replaying it shows the same day, summary and map as the application showed at each step
    """
    given_scenario_that_launches(sv, "L56")
    run = when_run_scenario(sv, "L56")
    then_recording_matches_published_states(sv, run)


@level("record")
def test_V18_the_recording_of_the_same_scenario_run_twice_is_the_same(sv):
    """V18: the recording of the same scenario run twice is the same
    Given a scenario with a fixed seed
    When it is run twice
    Then both recordings hold the same steps
    """
    given_scenario_with_fixed_seed(sv, "L56")
    first = when_run_scenario(sv, "L56")
    second = when_run_scenario(sv, "L56")
    then_recordings_same(sv, first, second)
