# SPDX-License-Identifier: MIT
"""Scenarios L47 and L49-L55 of the plan abm-en-directo, Grupo I (extension approved by the author on 2026-12-14:
completeness of the editing). L48 (the filter of the panel) is a unit test of the frontend, in
`frontend/src/constants-panel.test.ts`.

The scenario ID is in the test name; the scenario text is in the docstring. Scenarios L1-L46 are in the other files,
and nothing in those files changed for this extension.
"""
import pytest

from dsl import *  # noqa: F401,F403

SEED = 20261117


def _paused_at_10(w, options=None):
    when_restart_application(w)
    given_live_simulation(w, options or given_options(w), at_day=10, state="paused")


@pytest.mark.host
def test_L47_the_engine_lists_every_constant_and_its_refusals_are_its_own(w):
    """L47: the engine exposes every constant, and the reason of not editing it is the one a change gives
    Given the region accra-coastal-test, seed 20261117, 30 days, 1 thread, and an engine at day 0
    When I read every constant of the engine
    Then every value of model_constants.yaml is listed, as itself or as the table it belongs to (the weights and the preferences of a species),
       except the aliases species.active.* and the values that do not reach the engine (habitat_types.types, wildlife.class_suitability.*, wildlife.weights.*)
    And each constant with no refusal reason accepts its own current value as a change
    And each constant with a refusal reason refuses that change with that same reason
    """
    report = when_read_every_constant(w, given_options(w, seed=SEED))
    then_every_configured_constant_is_listed(w, report)
    then_refusals_are_the_engines_refusals(w, report)


@pytest.mark.ui
def test_L49_an_edit_from_the_panel_is_applied_when_paused_and_listed_as_a_change(w):
    """L49: editing a constant of the panel applies it in pause and it is in the list of changes
    Given a live simulation paused at day 10
    When I set species.coluzzii.male_daily_survival to 0.65 in the constants panel
    Then the panel shows 0.65 for species.coluzzii.male_daily_survival
    And the list of changes has one constant entry for it, at day 10, with value 0.65
    """
    _paused_at_10(w)
    when_panel_set(w, PANEL_CONSTANT, 0.65)
    then_panel_shows(w, PANEL_CONSTANT, "0.65")
    then_change_entry(w, "constant", PANEL_CONSTANT, 0.65, day=10)


@pytest.mark.ui
def test_L50_a_value_the_engine_refuses_is_explained_and_the_panel_keeps_the_value(w):
    """L50: a value the engine refuses is explained in domain words, and the panel keeps the value
    Given a live simulation paused at day 10 whose panel shows species.coluzzii.male_daily_survival as 0.773
    When I set species.coluzzii.male_daily_survival to 1.7 in the constants panel
    Then an alert says the value is not valid and that a daily survival is a probability between 0 and 1
    And the panel still shows 0.773
    And the list of changes has no entry for species.coluzzii.male_daily_survival
    """
    _paused_at_10(w)
    then_panel_shows(w, PANEL_CONSTANT, "0.773")
    when_panel_set(w, PANEL_CONSTANT, 1.7)
    then_alert_says(w, "a daily survival is a probability, between 0 and 1")
    then_panel_shows(w, PANEL_CONSTANT, "0.773")
    then_no_change_entry_for(w, "constant", PANEL_CONSTANT)


@pytest.mark.ui
def test_L51_a_constant_no_reader_uses_is_read_only_and_says_why(w):
    """L51: a constant that no reader uses is shown read-only, with its reason
    Given a live simulation at day 0
    When I look at geodesy.metres_per_deg_lat in the constants panel
    Then it has no field to type a value in and no apply button
    And it shows the reason "no reader of it reaches the state or an output"
    """
    given_live_simulation(w, given_options(w), at_day=0, state="idle")
    then_panel_has_no_edit(w, "geodesy.metres_per_deg_lat")
    then_panel_reason_is(w, "geodesy.metres_per_deg_lat", "no reader of it reaches the state or an output")


@pytest.mark.ui
def test_L52_a_mosquito_changes_its_gonotrophic_state_from_its_detail(w):
    """L52: a mosquito changes its gonotrophic state from its detail
    Given only the cell (4, 6) in view at day 10, listing a mosquito M
    When I set the gonotrophic state of M to gravid
    Then M is listed with the gonotrophic state gravid
    And the list of changes has a mosquito entry with target gonotrophic_state=gravid and value M
    """
    _paused_at_10(w)
    w.ui.find_cell_with_mosquitoes()           # a cell of the map that lists mosquitoes (the cell (4, 6) of the example)
    m = int(w.ui.listed("mosquito")[0]["id"])
    when_edit_mosquito_state(w, m, "gravid")
    then_listed_with_state(w, "mosquito", m, "gravid")
    then_change_entry(w, "mosquito", "gonotrophic_state=gravid", m)


@pytest.mark.ui
def test_L53_a_breeding_pool_changes_its_area_and_the_change_is_listed(w):
    """L53: a breeding pool changes its area, and the list of changes records it
    Given only the cell (4, 6) in view at day 10, listing a breeding pool P
    When I set the area of P to 40 square metres
    Then no error is shown
    And the list of changes has a pool entry with target area_m2=40 and value P
    """
    _paused_at_10(w)
    w.ui.find_cell_with_pool()                 # a cell that lists breeding pools (the cell (4, 6) of the example)
    p = int(w.ui.listed("pool")[0]["id"])
    when_set_pool_area(w, p, 40)
    then_no_error_shown(w)
    then_change_entry(w, "pool", "area_m2=40", p)


@pytest.mark.ui
def test_L54_a_person_moves_to_another_cell_and_the_cell_it_leaves_lists_one_fewer(w):
    """L54: a person moves to another cell; the cell it leaves lists one person fewer
    Given only the cell (4, 6) in view at day 10, listing a person P
    When I move P to the cell (4, 7)   # the cell next to the one in view (see the conventions of section 2)
    Then no error is shown
    And the cell (4, 6) lists one person fewer
    And the list of changes has a person entry with target home_cell=4,7 and value P
    """
    _paused_at_10(w)
    cell = w.ui.find_cell_with_person()        # a cell that lists people (the cell (4, 6) of the example)
    p = int(w.ui.listed("person")[0]["id"])
    before = read_listed_count(w, "person")
    when_move_person(w, p, (cell[0], cell[1] + 1))
    then_no_error_shown(w)
    then_listed_count(w, "person", before - 1)  # the cell it leaves lists one person fewer
    then_change_entry(w, "person", f"home_cell={cell[0]},{cell[1] + 1}", p)


@pytest.mark.ui
def test_L55_while_running_the_panel_offers_no_edit_and_says_why(w):
    """L55: with the simulation running, the panel offers no edit and says why
    Given a live simulation that is running
    Then the constants panel shows, for each constant, the reason "the simulation is running" and no apply button
    And once the simulation is paused, the apply buttons are offered
    """
    given_live_simulation(w, given_options(w, days=91), at_day=0, state="idle")
    when_continue(w)
    when_wait_until_day_beyond(w, 2)
    then_panel_has_no_edit(w, PANEL_CONSTANT)
    then_panel_reason_is(w, PANEL_CONSTANT, "the simulation is running")
    when_pause(w)
    when_wait_until_paused(w)
    then_panel_offers_edit(w, PANEL_CONSTANT)
