# SPDX-License-Identifier: MIT
"""Acceptance tests V1-V23 of the Scenarios tab (plan mal-ui-escenarios, section 2). The text is in each docstring.

These tests are the acceptance tests OF THE TAB. What the tab lists, searches, runs and replays are the 29 ABM scenarios
(E00-E42, with E01A and E01B in place of E01, and without the retired E08, E10, E12 and E17), and each of those has checks; a test is a pytest function and the tab never lists it.

Each test goes only through the steps of dsl_scenarios.py, on the world ``sv`` (drivers_scenarios.ScenariosWorld). The
levels are: V1-V3, V19 catalog; V4-V8, V14-V16 screen; V9-V13 replay; V17, V18, V22 run; V20, V21, V23 app. On the host,
a test whose driver is not wired is red for ``NotImplementedError: empty SUT ...``, raised by its first driver operation.
"""
import pytest

from dsl_scenarios import (
    given_app_last_run, given_app_with_workspace, given_app_without_workspace, given_catalogue,
    given_catalogue_sources, given_next_run_fails, given_playback_running, given_recording, given_run_fails_on_day,
    given_run_in_progress, given_run_record, given_scenario_with_fixed_seed, given_scenarios_tab,
    given_viewer_at_last_frame, given_viewer_paused_at, given_viewer_played_forward_to,
    snapshot_results, then_catalogue_has_ids, then_control_offered, then_each_entry_shows_its_fields,
    then_entry_has_catalog_text, then_entry_hides, then_entry_result, then_every_entry_status_is,
    then_failed_checks_shown, then_frame_holds_for_ticks, then_frame_is, then_frames_shown_in_order,
    then_ids_are_catalog_keys, then_list_filter_kept, then_list_holds_no_simulation_control, then_listed,
    then_no_duplicates, then_no_frames_notice, then_no_playback_offered, then_no_test_listed, then_nothing_listed,
    then_not_run_notice, then_other_results_unchanged, then_only_matching_listed, then_page_says_no_match,
    then_page_says_workspace_needed, then_playback_stopped_at_end, then_recorded_frames_playable,
    then_recording_matches_published_frames, then_recordings_same, then_result_replaced, then_run_control_disabled,
    then_run_control_enabled, then_run_control_in_viewer, then_run_failed_with,
    then_run_in_progress, then_sidebar_result, then_sidebar_shows_only_scenario_info,
    then_stored_recording_playable, then_tab_lists_no_test, then_view_equals_first_time, then_viewer_is_read_only,
    then_viewer_shows_frame, then_viewer_shows_live_parts, then_zoom_is_wheel_and_drag, when_back_to_list,
    when_catalogue_is_built, when_choose, when_choose_first_listed, when_pause, when_play, when_press_run,
    when_run_ends, when_run_scenario, when_search, when_step_back, when_step_forward,
)
from drivers_scenarios import close_apps, empty_world

# the 29 ABM scenarios: E00, E01A, E01B, E02 to E22, E24 to E28, E-DF and E40 to E42 (E08, E10, E12, E17 and E23 are retired; E01
# is replaced by E01A and E01B, two gates with their own pinned seeds)
ABM_IDS = (["E00", "E01A", "E01B"]
           + [f"E{n:02d}" for n in list(range(2, 23)) + list(range(24, 29)) + list(range(40, 43)) if n not in (12, 17)]
           + ["E-DF"])

PASSED = {"status": "passed", "reason": None, "failed": []}
EGG_REASON = "the egg batch does not follow the blood volume"
EGG_CHECK = {"source": "expectation", "name": "gate:egg_batch", "assertion": "the egg count is 112 +- 5",
             "observed": 131, "expected": 112, "message": None}
FAILED_E06 = {"status": "failed", "reason": EGG_REASON, "failed": [EGG_CHECK]}

LEVELS = ("catalog", "replay", "screen", "run", "app")


def level(name):
    """Marks a test with its plan level ([catalog], [replay], [screen], [run], [app]). A plain attribute, not a pytest
    mark: the root pyproject runs with --strict-markers and does not register these names."""
    assert name in LEVELS, name

    def mark(fn):
        fn.scenario_level = name
        return fn

    return mark


@pytest.fixture
def sv():
    """The world of one acceptance test: the real drivers that can run here, the empty SUT elsewhere."""
    yield empty_world()
    close_apps()          # the window of this test's world must be gone before the next test opens its own (one driver port)


# --- catalog ---------------------------------------------------------------------------------------------------------

@level("catalog")
def test_V1_catalogue_holds_the_29_abm_scenarios(sv):
    """V1: the catalogue holds the 29 ABM scenarios
    Given the catalogue sources: catalog.yaml, the 29 scenario specifications and the three scenario test files
    When the catalogue is built
    Then it holds one entry for each of the 29 scenario ids: E00, E01A, E01B, E02 to E22 without E08, E10, E12 and E17, E24 to E28, E-DF and E40 to E42
    And no id appears twice
    And the entries are the ids of catalog.yaml, never the names of the test functions
    """
    given_catalogue_sources(sv)
    when_catalogue_is_built(sv)
    then_catalogue_has_ids(sv, ABM_IDS)
    then_no_duplicates(sv)
    then_ids_are_catalog_keys(sv)


@level("catalog")
def test_V2_each_entry_carries_what_the_catalogue_says_about_itself(sv):
    """V2: each entry carries what the catalogue says about itself
    Given the catalogue
    When I open the entry of E07
    Then it shows the id "E07", its title, its description, its setup, implies, expected, closes and today
    And each of those texts is exactly the text written in catalog.yaml
    And the fields verified_now, executable_today and gif are not shown
    """
    given_catalogue(sv)
    then_entry_has_catalog_text(sv, "E07", ("title", "description", "setup", "implies", "expected", "closes", "today"))
    then_entry_hides(sv, "E07", ("verified_now", "executable_today", "gif"))


@level("catalog")
def test_V3_each_entry_shows_the_result_of_its_last_run(sv):
    """V3: each entry shows the result of its last run
    Given a record of the last runs in which E07 passed, E09 failed and E13 has never run
    When the catalogue is shown with that record
    Then the entry of E07 says passed, the entry of E09 says failed, and the entry of E13 says not run
    And a catalogue shown without any record says not run for every entry
    """
    given_run_record(sv, {"E07": PASSED, "E09": FAILED_E06})
    when_catalogue_is_built(sv)
    then_entry_result(sv, "E07", "passed")
    then_entry_result(sv, "E09", "failed", reason=EGG_REASON)
    then_entry_result(sv, "E13", "not run")
    when_catalogue_is_built(sv, with_record=False)
    then_every_entry_status_is(sv, "not run")


@level("catalog")
def test_V19_the_tests_are_never_listed(sv):
    """V19: the tests are never listed
    Given the test files of mal-ui/tests/live and the three scenario test files
    When the catalogue is built and the tab is shown with every scenario
    Then no entry, search result or sidebar shows a test name or a test file of mal-ui/tests/live
    And the tests of the scenario files appear only as checks inside an entry, never as an entry
    """
    given_catalogue_sources(sv)
    when_catalogue_is_built(sv)
    then_no_test_listed(sv)
    given_scenarios_tab(sv)
    then_tab_lists_no_test(sv)


# --- screen: search and list -----------------------------------------------------------------------------------------

@level("screen")
def test_V4_search_filters_by_id_title_and_description(sv):
    """V4: the search filters by id, title and description
    Given the catalogue
    When I type "swarm" in the search
    Then only the scenarios whose id, title or description contain "swarm" are listed, whatever the letter case
    And typing an exact id such as "E07" lists that scenario and no other
    And with several words every word must appear
    """
    given_catalogue(sv)
    given_scenarios_tab(sv)
    when_search(sv, "swarm")
    then_only_matching_listed(sv, "swarm")
    when_search(sv, "Swarm")
    then_only_matching_listed(sv, "Swarm")
    when_search(sv, "E07")
    then_listed(sv, ["E07"])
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
    given_scenarios_tab(sv)
    when_search(sv, "zz-no-scenario-contains-this")
    then_nothing_listed(sv)
    then_page_says_no_match(sv)


@level("screen")
def test_V6_the_list_reads_like_a_blog(sv):
    """V6: the list reads like a blog
    Given the Scenarios tab with no search typed
    When I look at the list
    Then each entry shows its title, its description, its id and its result
    And the list holds no control of the simulation
    """
    given_catalogue(sv)
    given_scenarios_tab(sv)
    then_each_entry_shows_its_fields(sv)
    then_list_holds_no_simulation_control(sv)


# --- screen: the viewer ----------------------------------------------------------------------------------------------

@level("screen")
def test_V7_choosing_a_scenario_opens_the_viewer_at_its_first_frame_read_only(sv):
    """V7: choosing a scenario opens the viewer at its first frame, read only
    Given the list of scenarios
    When I choose a scenario that has a recorded run
    Then the viewer shows the same map, summary and series that the live simulation shows
    And it shows the first frame of the recording
    And there is no launch form, no left sidebar, no edit tools, no continue or pause of the engine, no precise zoom and no zoom buttons
    And the only zoom is the wheel and the drag
    """
    given_run_record(sv, {"E07": PASSED}, recorded={"E07": 30})
    given_catalogue(sv)
    given_scenarios_tab(sv)
    when_choose(sv, "E07")
    then_viewer_shows_live_parts(sv)
    then_viewer_shows_frame(sv, 1)
    then_viewer_is_read_only(sv)
    then_zoom_is_wheel_and_drag(sv)


@level("screen")
def test_V8_the_right_sidebar_shows_the_information_of_the_scenario_and_its_result(sv):
    """V8: the right sidebar shows the information of the scenario and its result
    Given the viewer open on E07
    When I look at the right sidebar
    Then it shows the id, title, description, setup, implies, expected, today, closes, paper references, seeded counts,
    declared checks, the result of its last run and the failed checks when there are any, as in V15
    And the Run scenario control is in the viewer column, not in the sidebar
    """
    given_catalogue(sv)
    given_scenarios_tab(sv)
    when_choose(sv, "E07")
    then_sidebar_shows_only_scenario_info(sv, "E07")
    then_run_control_in_viewer(sv)


@level("screen")
def test_V14_scenario_that_has_not_run_shows_its_information_and_no_playback(sv):
    """V14: a scenario that has not run yet shows its information and no playback
    Given a scenario that has no recorded run yet
    When I choose it
    Then the sidebar shows its information and the result not run
    And the viewer says This scenario has no recording yet and Press Run scenario to run it
    And no playback control is offered
    """
    given_catalogue(sv)
    given_scenarios_tab(sv)
    when_choose(sv, "E09")
    then_sidebar_shows_only_scenario_info(sv, "E09")
    then_not_run_notice(sv)
    then_no_playback_offered(sv)


@level("screen")
def test_V15_failed_scenario_shows_the_exact_check_that_failed(sv):
    """V15: a failed scenario shows the exact check that failed
    Given a scenario whose last run has a failed check
    When I choose it
    Then the sidebar says failed
    And for each failed check it shows the check name, its assertion, the observed value and the expected value
    And the frames recorded before the end of the run can be played
    """
    given_run_record(sv, {"E09": FAILED_E06}, recorded={"E09": 12})
    given_catalogue(sv)
    given_scenarios_tab(sv)
    when_choose(sv, "E09")
    then_sidebar_result(sv, "failed", reason=EGG_REASON)
    then_failed_checks_shown(sv, "E09", [EGG_CHECK])
    then_recorded_frames_playable(sv)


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
    when_choose_first_listed(sv)
    when_back_to_list(sv)
    then_list_filter_kept(sv, "swarm")


# --- replay: playback of a recording ---------------------------------------------------------------------------------

@level("replay")
def test_V9_play_advances_through_the_recorded_frames(sv):
    """V9: play advances through the recorded frames
    Given the viewer open on a recording of 30 frames at its first frame
    When I press play
    Then the frames are shown in order, one after the other, up to the last one
    And at the last frame the playback stops by itself
    """
    given_recording(sv, 30)
    then_frame_is(sv, 1)
    when_play(sv)
    then_frames_shown_in_order(sv, 30)
    then_playback_stopped_at_end(sv)


@level("replay")
def test_V10_pause_holds_the_frame(sv):
    """V10: pause holds the frame
    Given a playback that is running
    When I press pause
    Then the frame shown stays the same for as long as I do not act
    """
    given_recording(sv, 30)
    given_playback_running(sv)
    when_pause(sv)
    then_frame_holds_for_ticks(sv, 5)


@level("replay")
def test_V11_stepping_forward_and_back_moves_one_frame_at_a_time(sv):
    """V11: stepping forward and back moves one frame at a time
    Given the viewer paused at frame 10 of a recording
    When I step forward
    Then frame 11 is shown
    When I step back twice
    Then frame 9 is shown
    """
    given_recording(sv, 30)
    given_viewer_paused_at(sv, 10)
    when_step_forward(sv)
    then_frame_is(sv, 11)
    when_step_back(sv)
    when_step_back(sv)
    then_frame_is(sv, 9)


@level("replay")
def test_V12_going_back_shows_exactly_what_was_shown_before(sv):
    """V12: going back shows exactly what was shown before
    Given the viewer that showed frame 10 while playing forward
    When I step back from frame 11 to frame 10
    Then the map, the summary and the series equal those shown the first time at frame 10
    """
    given_recording(sv, 30)
    given_viewer_played_forward_to(sv, 10)
    when_step_forward(sv)
    when_step_back(sv)
    then_view_equals_first_time(sv, 10)


@level("replay")
def test_V13_the_first_and_the_last_frame_are_the_limits(sv):
    """V13: the first and the last frame are the limits
    Given the viewer at the first frame
    Then stepping back is not offered
    Given the viewer at the last frame
    Then stepping forward is not offered and play is not offered
    """
    given_recording(sv, 30)
    then_control_offered(sv, "back", False)
    given_viewer_at_last_frame(sv)
    then_control_offered(sv, "forward", False)
    then_control_offered(sv, "play", False)


# --- run: running a scenario and recording it -------------------------------------------------------------------------

@level("run")
def test_V17_running_a_scenario_records_the_frames_the_engine_published(sv):
    """V17: running a scenario records the frames the engine published
    Given a scenario with a fixed seed
    When I press Run scenario
    Then the recording holds one frame for each day the engine published, in order
    And each frame has the shape of the update the viewer receives from the live simulation
    And replaying it shows, at each frame, the same day, summary and map that the live simulation builds for that day
    """
    given_scenario_with_fixed_seed(sv, "E07")
    run = when_run_scenario(sv, "E07")
    then_recording_matches_published_frames(sv, run)


@level("run")
def test_V18_the_recording_of_the_same_scenario_run_twice_is_the_same(sv):
    """V18: the recording of the same scenario run twice is the same
    Given a scenario with a fixed seed
    When it is run twice
    Then both recordings hold the same frames, in the same order
    And the summary and the map are the same at each frame
    """
    given_scenario_with_fixed_seed(sv, "E07")
    first = when_run_scenario(sv, "E07")
    second = when_run_scenario(sv, "E07")
    then_recordings_same(sv, first, second)


@level("run")
def test_V22_a_run_that_ends_with_an_error_still_gives_a_result(sv):
    """V22: a run that ends with an error still gives a result
    Given a scenario whose run stops with an error on day 3, before the end of its checks
    When the run ends
    Then the result says failed and gives the error message
    And the frames recorded before the error can be played as in V15
    And when no frame was recorded the viewer says that the run recorded no frames
    """
    given_run_fails_on_day(sv, "E07", 3)
    run = when_run_scenario(sv, "E07")
    then_run_failed_with(sv, run, "day 3")
    then_recorded_frames_playable(sv, run)
    given_run_fails_on_day(sv, "E09", 1)
    empty_run = when_run_scenario(sv, "E09")
    then_no_frames_notice(sv, empty_run)


# --- app: the Run scenario control, the stored results and the workspace ----------------------------------------------

@level("app")
def test_V20_a_new_run_replaces_the_latest_result(sv):
    """V20: a new run replaces the latest result
    Given E07 whose last run passed and whose recording is shown
    When I press Run scenario on E07 and the new run fails
    Then the result and the recording of E07 are the ones of the new run
    And the previous result and recording are no longer kept
    And the results of the other scenarios do not change
    """
    given_app_with_workspace(sv)
    given_app_last_run(sv, "E07", "passed")
    before = snapshot_results(sv)
    given_next_run_fails(sv, "E07")
    run = when_press_run(sv, "E07")
    then_result_replaced(sv, "E07", run)
    then_other_results_unchanged(sv, before, "E07")


@level("app")
def test_V21_only_one_run_at_a_time(sv):
    """V21: only one run at a time
    Given a run of E07 in progress
    When I look at the list
    Then the progress of E07 is shown in its entry
    And the list holds no Run scenario control
    When I open E07
    Then its progress is shown and the Run scenario control of the viewer is disabled, whatever scenario it shows
    And when the run ends the Run scenario control is enabled again
    """
    given_app_with_workspace(sv)
    given_catalogue(sv)
    given_run_in_progress(sv, "E07")
    then_run_in_progress(sv, "E07")
    then_list_holds_no_simulation_control(sv)
    when_choose(sv, "E07")
    then_run_control_disabled(sv)
    when_run_ends(sv)
    then_run_control_enabled(sv)


@level("app")
def test_V23_running_a_scenario_needs_the_development_workspace(sv):
    """V23: running a scenario needs the development workspace
    Given the application opened without a development workspace
    When I look at the Run scenario control
    Then the control is shown but disabled
    And the page says that running a scenario needs the development workspace
    And the recordings already stored can still be played
    """
    given_app_without_workspace(sv)
    then_run_control_disabled(sv)
    then_page_says_workspace_needed(sv)
    then_stored_recording_playable(sv, "E07")
