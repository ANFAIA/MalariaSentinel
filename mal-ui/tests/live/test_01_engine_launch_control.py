# SPDX-License-Identifier: MIT
"""Scenarios L1-L13 and L45 of the plan abm-en-directo (docs/plans/in-process/abm-en-directo.md).

The scenario ID is in the test name; the scenario text (layer 1, frozen) is in the docstring.
"""
import pytest

from dsl import *  # noqa: F401,F403


@pytest.mark.host
def test_L1_embedded_engine_gives_same_answers(w):
    """L1: the embedded engine gives the same answers as the previous route
    Given the region accra-coastal-test, seed 20261117, 30 days, 1 thread
    When I run it to the end with the engine as used before this change
    And I run it to the end with the engine embedded in the application
    Then the daily adults, eggs, larvae and pupae are equal on all 30 days
    And the final people by state are equal
    """
    o = given_options(w, days=30)
    before, after = host_run_previous_route(w, o), host_run_embedded(w, o)
    then_equal_series(w, before, after, ("adults", "eggs", "larvae", "pupae"), days=30)
    assert before[-1]["people_by_state"] == after[-1]["people_by_state"]


@pytest.mark.host
@pytest.mark.parametrize("situation", ["running", "idle", "paused"])
def test_L2_closing_ends_cleanly(w, situation):
    """L2: closing with the simulation running, idle or paused ends it cleanly
    Given a simulation that is <situation> (running between day 3 and 4 | at day 0, idle | paused at day 10)
    When the application is asked to close
    Then it ends within 10 seconds
    And no process of the application is left alive
    """
    handle = given_simulation_in_situation(w, situation)
    seconds = when_close_application(w, handle)
    assert seconds <= 10
    then_no_process_alive(w)


@pytest.mark.ui
def test_L3_launch_leaves_simulation_ready_at_day_0(w):
    """L3: launching with valid options leaves the simulation ready at day 0
    Given the options: region, seed 20261117, 30 days, transmission enabled
    When I launch the live simulation
    Then it is at day 0 of 30
    And it is not running
    And the options shown are the ones I gave
    And I can read and edit the state
    """
    o = given_options(w, days=30, enable_transmission=True)
    when_launch(w, o)
    then_day_is(w, 0)
    then_total_days_is(w, 30)
    then_state_is(w, "idle")
    then_options_shown_are(w, o)
    then_state_can_be_read_and_edited(w)


@pytest.mark.ui
def test_L4_live_equals_batch(w):
    """L4: live with the same options and seed gives the same as the batch run
    Given the options: region, seed 20261117, 30 days, 1 thread, transmission enabled
    When I run the batch simulation with these options
    And I launch the live simulation with these options and continue it until day 30
    Then the adults per day of the live run equal those of the batch run on all 30 days
    """
    o = given_options(w, days=30, enable_transmission=True)
    batch = when_batch_run(w, o)
    given_live_simulation(w, o, state="idle")
    when_continue(w, until=30)
    when_wait_until_state(w, "finished")
    then_equal_series(w, batch, read_series(w, "population"), ("adults",), days=30)


@pytest.mark.ui
@pytest.mark.parametrize("fault,option", [
    ({"seeding_mode": "banana"}, "seeding mode"),
    ({"days": 0}, "days"),
    ({"region": "atlantis"}, "region"),
    ({"n_rollouts": 3}, "rollouts"),
    ({"gif": True}, "gif"),
])
def test_L5_invalid_option_launches_nothing_and_names_it(w, fault, option):
    """L5: an invalid or unavailable option launches nothing and says which
    Given the options with <fault>
    When I launch the live simulation
    Then no simulation is created
    And the message names <option>
    """
    when_launch(w, given_options(w, **fault))
    then_no_simulation_created(w)
    then_message_names(w, option)


@pytest.mark.ui
def test_L6_second_launch_refused(w):
    """L6: with an active simulation no other is launched
    Given a live simulation at day 5, paused
    When I try to launch a second live simulation
    Then I am told one is already active
    And the first one is still at day 5
    """
    given_live_simulation(w, at_day=5, state="paused")
    when_launch(w, given_options(w, seed=SEED + 1))
    then_rejected(w, "a simulation is already active")
    then_day_is(w, 5)


@pytest.mark.ui
def test_L7_continue_advances_days_and_series_follow(w):
    """L7: continuing advances the days and the series keeps pace
    Given a live simulation at day 0
    When I continue it
    And the day shown has gone past 2
    Then the simulation is running
    And when I pause it, the daily series has one point per completed day
    """
    given_live_simulation(w, state="idle")
    when_continue(w)
    when_wait_until_day_beyond(w, 2)
    then_state_is(w, "running")
    when_pause(w)
    when_wait_until_paused(w)
    then_series_one_per_completed_day(w)


@pytest.mark.ui
def test_L8_pause_stops_at_a_day_boundary(w):
    """L8: pausing stops the simulation at a day boundary
    Given a live simulation that is running
    When I pause it
    Then it ends up paused at a whole day D
    And while paused the day stays D, checked until 3 seconds after pausing
    And the state at day D can be read
    """
    given_live_simulation(w, at_day=1, state="running")
    when_pause(w)
    when_wait_until_paused(w)          # A3: the pause takes effect at the next day boundary
    d = read_day(w)
    then_state_is(w, "paused")
    then_day_stays_for(w, 3)
    then_state_can_be_read(w, day=d)


@pytest.mark.ui
def test_L9_continue_after_pause_no_repeat_no_skip(w):
    """L9: continuing after pausing goes on from the same day, without repeating or skipping
    Given a live simulation paused at day D
    When I continue it until day D+5
    Then the daily series has exactly one point for each day from 1 to D+5
    """
    given_live_simulation(w, at_day=3, state="paused")
    when_continue(w, until=8)
    when_wait_until_paused(w)
    then_series_days_are(w, "population", 1, 8)


@pytest.mark.ui
def test_L10_pause_and_continue_do_not_change_the_result(w):
    """L10: pausing and continuing does not change the result
    Given the options: region, seed 20261117, 30 days, 1 thread
    When I run live to day 30 without pausing
    And in another live run I go to day 10, then day 20, then day 30, pausing at each
    Then the adults per day of both runs are equal on all 30 days
    """
    o = given_options(w, days=30)
    given_live_simulation(w, o)
    when_continue(w, until=30)
    when_wait_until_state(w, "finished")
    straight = read_series(w, "population")
    when_restart_application(w)
    given_live_simulation(w, o)
    for d in (10, 20, 30):
        when_continue(w, until=d)
        when_wait_until_state(w, "paused" if d < 30 else "finished")   # "until N" ends paused (A2)
    then_equal_series(w, straight, read_series(w, "population"), ("adults",), days=30)


@pytest.mark.ui
def test_L11_reaching_the_last_day_leaves_it_finished(w):
    """L11: reaching the last day leaves it finished
    Given a live simulation of 30 days
    When I continue it until day 30
    Then it reports it is finished
    And continuing is not offered
    And the state at day 30 can still be read
    """
    given_live_simulation(w, given_options(w, days=30))
    when_continue(w, until=30)
    when_wait_until_state(w, "finished")
    then_state_is(w, "finished")
    then_tools_not_offered(w, ["continue"])
    then_state_can_be_read(w, day=30)


@pytest.mark.ui
@pytest.mark.parametrize("n", [10, 4])
def test_L12_continue_until_a_passed_day_is_rejected(w, n):
    """L12: continuing until a day that has passed is rejected
    Given a live simulation paused at day 10
    When I ask to continue until day <n>  (10 | 4)
    Then it is rejected saying the day has passed
    And it is still paused at day 10
    """
    given_live_simulation(w, at_day=10, state="paused")
    when_continue(w, until=n)
    then_rejected(w, "the day has passed")
    then_state_is(w, "paused")
    then_day_is(w, 10)


@pytest.mark.ui
@pytest.mark.parametrize("state,at_day", [("paused", 10), ("finished", 30)])
def test_L13_pausing_twice_does_no_harm(w, state, at_day):
    """L13: pausing when already paused or finished does no harm
    Given a live simulation <state> (paused at day 10 | finished at day 30)
    When I pause it
    Then it stays <state> with no error shown
    """
    given_live_simulation(w, given_options(w, days=30), at_day=at_day, state=state)
    when_pause(w)
    then_state_is(w, state)
    then_no_error_shown(w)


@pytest.mark.ui
def test_L45_engine_failure_by_population_limit_is_reported(w):
    """L45: if the engine fails by the population limit, the interface says so and keeps what was simulated
    Given options with uniform seeding whose population limit equals the largest mosquito population of days 1 to 3
          in a reference run with the same seed, and that run has more mosquitoes after day 4
    When I launch the live simulation and continue it until day 10
    Then it shows it failed during day 4, with the reason "population limit exceeded"
    And 3 days are shown as completed
    And continuing is not offered, and launching a new simulation is
    And the daily series of days 1 to 3 can still be read, equal to the reference run
    """
    base = given_options(w, days=30, seeding_mode="uniform")
    limit = given_limit_that_breaks_on_day(w, base, 4)
    o = given_options(w, days=30, population_limit=limit, seeding_mode="uniform")
    given_live_simulation(w, o)
    when_continue(w, until=10)
    when_wait_until_state(w, "failed")
    then_failed_during_day(w, 4, "population limit exceeded")
    assert read_completed_days(w) == 3
    then_tools_not_offered(w, ["continue"])
    then_tools_offered(w, ["launch"])
    then_daily_series_equal_reference(w, days=3)
