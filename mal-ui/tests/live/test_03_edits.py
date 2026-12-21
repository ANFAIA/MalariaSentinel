# SPDX-License-Identifier: MIT
"""Scenarios L34-L44 and L46 of the plan abm-en-directo (docs/plans/completed/abm-en-directo.md).

The scenario ID is in the test name; the scenario text (layer 1, frozen) is in the docstring.
"""
import pytest

from dsl import *  # noqa: F401,F403

SEEDS = (20261117, 20261118, 20261119)
MALE_SURVIVAL = "male_daily_survival"


def _males_at_day_20(w, seed, survival=None):
    when_restart_application(w)
    given_live_simulation(w, given_options(w, seed=seed), at_day=10, state="paused")
    if survival is not None:
        when_set_constant(w, MALE_SURVIVAL, survival)
    when_continue(w, until=20)
    when_wait_until_paused(w)
    return read_summary(w)["males"], read_series(w, "population")[:10]


@pytest.mark.ui
def test_L34_lower_male_survival_reduces_males(w):
    """L34: lowering the male daily survival reduces the males (statistical, sequential)
    Given the seeds 20261117, 20261118 and 20261119
    When for each seed I run live to day 10 and then to day 20 with the male daily survival unchanged
    And for each seed I run live to day 10, set the male daily survival to 0.30, and go to day 20
    Then for each seed the days up to day 10 are equal in both runs
    And the mean of the males at day 20 with 0.30 is lower than the mean with the default
    """
    default, edited = [], []
    for seed in SEEDS:
        m0, head0 = _males_at_day_20(w, seed)
        m1, head1 = _males_at_day_20(w, seed, survival=0.30)
        assert head0 == head1
        default.append(m0)
        edited.append(m1)
    then_mean_lower(w, edited, default)


@pytest.mark.ui
@pytest.mark.parametrize("state", ["running", "pausing"])
def test_L35_edits_not_offered_while_running_or_pausing(w, state):
    """L35: while running or pausing the edit tools are not offered
    Given a live simulation that is <state> (running | pausing, with the pause not yet taken)
    Then the tools to change constants and to add, edit and remove individuals are not offered
    And once it is paused they are offered
    """
    given_live_simulation(w, at_day=1, state="running")
    if state == "pausing":
        when_pause(w)
        then_no_tools_while_pausing(w, ["set_constant", "add", "edit", "remove"])   # one reading: state and tools together
    else:
        then_tools_not_offered(w, ["set_constant", "add", "edit", "remove"])
    if state == "running":
        when_pause(w)
    when_wait_until_paused(w)
    then_tools_offered(w, ["set_constant", "add", "edit", "remove"])


@pytest.mark.ui
def test_L36_invalid_value_rejected_state_unchanged(w):
    """L36: an invalid value is rejected and the state does not change
    Given a live simulation paused at day 10
    When I set the male daily survival to 1.7
    Then the change is rejected with the reason
    And the males, females, people and pools are equal to what they were
    And the change is not in the list of changes
    """
    given_live_simulation(w, at_day=10, state="paused")
    before = read_population_snapshot(w)
    when_set_constant(w, MALE_SURVIVAL, 1.7)
    then_rejected_with_a_reason(w)
    then_population_unchanged(w, before)
    assert read_changes(w) == []


@pytest.mark.ui
def test_L37_adding_mosquitoes_to_a_cell_adds_them(w):
    """L37: adding mosquitoes to a cell adds them
    Given a live simulation paused at day 10 and the cell (4, 6) holding N adult mosquitoes
    When I add 5 female mosquitoes in one action in the cell (4, 6), choosing for each a position inside the cell
    Then the cell holds N+5 adult mosquitoes
    And the total adults grow by 5
    """
    given_live_simulation(w, at_day=10, state="paused")
    cell = given_cell_with_mosquitoes(w, minimum=1)
    n_cell = read_adults_by_cell(w)[cell]
    total = read_summary(w)["females"] + read_summary(w)["males"]
    when_add(w, "mosquito", cell, position=[(0.2 + 0.15 * k, 0.5) for k in range(5)], spec={"sex": "female"})
    then_accepted(w)
    assert read_adults_by_cell(w)[cell] == n_cell + 5
    assert read_summary(w)["females"] + read_summary(w)["males"] == total + 5


@pytest.mark.ui
def test_L38_removing_a_mosquito_removes_it_for_good(w):
    """L38: removing a mosquito removes it and it does not come back
    Given only the cell (4, 6) in view at day 10, listing a mosquito M
    When I remove M
    Then M is not listed
    And after continuing until day 12, M is not listed
    """
    given_live_simulation(w, at_day=10, state="paused")
    cell = given_cell_with_mosquitoes(w, minimum=1)
    when_zoom_on(w, (cell[0], cell[0]), (cell[1], cell[1]))
    m = read_listed(w, "mosquito")[0]["id"]
    when_remove(w, "mosquito", m)
    then_not_listed(w, "mosquito", m)
    when_continue(w, until=12)
    when_wait_until_paused(w)
    then_not_listed(w, "mosquito", m)


@pytest.mark.ui
def test_L39_editing_a_person_changes_the_state(w):
    """L39: editing a person changes the state
    Given only the cell (4, 6) in view, listing a susceptible person P
    When I set P to infectious
    Then P is listed as infectious
    """
    given_live_simulation(w, at_day=10, state="paused")
    cell = given_cell_with_person(w)
    when_zoom_on(w, (cell[0], cell[0]), (cell[1], cell[1]))
    p = next(x for x in read_listed(w, "person") if x["state"] == "susceptible")["id"]
    when_edit(w, "person", p, {"state": "infectious"})
    assert next(x for x in read_listed(w, "person") if x["id"] == p)["state"] == "infectious"


@pytest.mark.ui
def test_L40_removing_a_person_removes_it_for_good(w):
    """L40: removing a person removes it for good
    Given only the cell (4, 6) in view at day 10, listing a person P
    When I remove P
    Then P is not listed
    And the other people of the cell are listed with the same identifiers as before
    And after continuing until day 12, P is not listed
    """
    given_live_simulation(w, at_day=10, state="paused")
    cell = given_cell_with_person(w)
    when_zoom_on(w, (cell[0], cell[0]), (cell[1], cell[1]))
    people = read_listed(w, "person")
    assert len(people) >= 2
    p = people[0]["id"]
    others = {x["id"] for x in people[1:]}
    when_remove(w, "person", p)
    then_accepted(w)
    then_not_listed(w, "person", p)
    assert {x["id"] for x in read_listed(w, "person")} == others
    when_continue(w, until=12)
    when_wait_until_paused(w)
    then_not_listed(w, "person", p)


@pytest.mark.ui
def test_L41_a_breeding_pool_can_be_added(w):
    """L41: a breeding pool can be added
    Given a live simulation paused at day 10 and the cell (4, 6) with K breeding pools
    When I add a breeding pool in the cell (4, 6), choosing its position inside the cell
    Then the cell lists K+1 breeding pools
    """
    given_live_simulation(w, at_day=10, state="paused")
    cell = given_cell_with_mosquitoes(w, minimum=1)
    when_zoom_on(w, (cell[0], cell[0]), (cell[1], cell[1]))
    k = len(read_listed(w, "pool"))
    when_add(w, "pool", cell, position=(0.5, 0.5))
    then_listed(w, "pool", n=k + 1)


@pytest.mark.ui
def test_L42_the_change_list_has_the_accepted_ones_in_order(w):
    """L42: the change list holds the accepted changes, in order, with their day
    Given a live simulation paused at day 10
    When I add 5 mosquitoes in one action, continue until day 12, set the male daily survival to 0.50
    And I try to set the male daily survival to 1.7
    Then the list of changes has 2 entries (the addition of the 5 mosquitoes is one entry), in that order, each with its day, kind and value
    And the rejected change is not in it
    """
    given_live_simulation(w, at_day=10, state="paused")
    cell = given_cell_with_mosquitoes(w, minimum=1)
    # "add 5 mosquitoes" is ONE change of the list: a position per mosquito, chosen in the same action
    when_add(w, "mosquito", cell, position=[(0.2 + 0.15 * k, 0.5) for k in range(5)], spec={"sex": "female"})
    when_continue(w, until=12)
    when_wait_until_paused(w)
    when_set_constant(w, MALE_SURVIVAL, 0.50)
    when_set_constant(w, MALE_SURVIVAL, 1.7)
    ch = read_changes(w)
    assert len(ch) == 2
    assert ch[0]["kind"] == "mosquito" and ch[0]["day"] == 10
    assert ch[-1]["kind"] == "constant" and ch[-1]["value"] == 0.50 and ch[-1]["day"] == 12
    assert all(c["day"] in (10, 12) for c in ch)
    assert all(c["value"] != 1.7 for c in ch if c["kind"] == "constant")


@pytest.mark.ui
def test_L43_a_rejection_does_not_block_later_valid_initial_edits(w):
    """L43: a rejection does not stop later valid edits of the initial state
    Given a live simulation at day 0 with transmission enabled and a population limit of 1
    When I try to add 1 female mosquito in the cell (4, 6), which is rejected for the population limit
    And I then set the initial infectious fraction of the mosquitoes to 0.05
    Then that change is accepted
    """
    given_live_simulation(w, given_options(w, enable_transmission=True, population_limit=1), state="idle")
    when_add(w, "mosquito", (4, 6), position=(0.5, 0.5), spec={"sex": "female"})
    then_rejected(w, "population limit exceeded")
    when_set_constant(w, "initial_vector_infected_frac", 0.05)
    then_accepted(w)


@pytest.mark.ui
def test_L44_adding_centres_the_view_and_limits_the_position(w):
    """L44: adding an individual centres the view on the cell and the position is chosen inside it
    Given a live simulation paused at day 10 with the whole territory in view
    When I start adding a mosquito to the cell (4, 6)
    Then the view holds only the cell (4, 6)
    And I can place the mosquito only inside that cell
    And a position outside the cell is not accepted
    """
    given_live_simulation(w, at_day=10, state="paused")
    cell = given_cell_with_mosquitoes(w, minimum=1)
    when_begin_add(w, "mosquito", cell)
    then_view_holds(w, (cell[0], cell[0]), (cell[1], cell[1]))
    then_placement_limited_to(w, cell)
    when_add(w, "mosquito", cell, position=(1.5, 0.5), spec={"sex": "female"})
    then_rejected(w, "position outside the cell")


@pytest.mark.ui
def test_L46_adding_above_the_population_limit_is_rejected(w):
    """L46: adding above the population limit is rejected
    Given a live simulation with uniform seeding paused at day 4 with a population limit equal to the current mosquito population
    When I add 1 female mosquito in the cell (4, 6)
    Then the change is rejected with the reason "population limit exceeded"
    And the mosquito population is equal to what it was
    """
    base = given_options(w, days=30, seeding_mode="uniform")
    limit = host_population_at(w, base, 4)
    given_live_simulation(w, given_options(w, days=30, population_limit=limit, seeding_mode="uniform"),
                          at_day=4, state="paused")
    cell = (4, 6)
    before = read_population_snapshot(w)
    when_add(w, "mosquito", cell, position=(0.5, 0.5), spec={"sex": "female"})
    then_rejected(w, "population limit exceeded")
    then_population_unchanged(w, before)
