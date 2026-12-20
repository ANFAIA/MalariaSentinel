# SPDX-License-Identifier: MIT
"""Scenarios L14-L33 of the plan abm-en-directo (docs/plans/in-process/abm-en-directo.md).

The scenario ID is in the test name; the scenario text (layer 1, frozen) is in the docstring.
Level [vista] scenarios run against the view logic alone (``w.view``) in the green loop.
"""
import pytest

from dsl import *  # noqa: F401,F403

AREA = ((2, 4), (5, 7))     # rows 2 to 4, columns 5 to 7


# ---------------------------------------------------------------- C: map ---
@pytest.mark.ui
def test_L14_map_has_a_value_per_cell_and_sums_to_adults(w):
    """L14: the map has a value per cell and its sum is the adults total
    Given a live simulation paused at day 10
    When I look at the whole territory
    Then the map has all the cells of the region
    And the sum of the adults of the cells equals females plus males of the "Now" summary
    And the scale is labelled as adults per cell, logarithmic
    """
    given_live_simulation(w, at_day=10, state="paused")
    then_map_has_all_region_cells(w)
    then_map_sum_equals_summary_adults(w)
    then_scale_is_log(w, "adults per cell")


@pytest.mark.ui
def test_L15_map_changes_with_the_days(w):
    """L15: the map changes with the days
    Given a live simulation paused at day 10
    When I continue it until day 20
    Then the map is labelled day 20
    And at least one cell shows a different number of adults than at day 10
    """
    given_live_simulation(w, at_day=10, state="paused")
    before = read_adults_by_cell(w)
    when_continue(w, until=20)
    when_wait_until_paused(w)
    then_map_labelled_day(w, 20)
    assert read_adults_by_cell(w) != before


@pytest.mark.ui
def test_L16_map_updates_while_running(w):
    """L16: the map updates while the simulation runs
    Given a live simulation that is running
    When I observe the map on three consecutive updates
    Then the day it is labelled with grows each time
    And on each update the sum of the adults of the cells equals the adults of the summary of that same day
    """
    given_live_simulation(w, at_day=1, state="running")
    updates = when_observe_updates(w, 3)
    days = [u["day"] for u in updates]
    assert days == sorted(set(days)) and len(days) == 3
    assert all(u["map_sum"] == u["females"] + u["males"] for u in updates)


# --------------------------------------------------------------- D: zoom ---
@pytest.mark.view
def test_L17_zoom_on_3x3_holds_only_those_cells(w):
    """L17: zooming on 3x3 cells, the view holds only those 9
    Given a live simulation paused at day 10
    When I zoom on the cells from row 2 to 4 and column 5 to 7
    Then the view holds exactly those 9 cells
    """
    given_view_logic(w)
    view_zoom_on(w, *AREA)
    then_view_logic_holds(w, *AREA)

@pytest.mark.ui
def test_L18_with_zoom_the_simulation_goes_on_everywhere(w):
    """L18: with zoom the simulation goes on over the whole territory
    Given a live simulation paused at day 10, and the adults of every cell at day 20 known from a
          reference run with the same options
    And I have zoomed on the cells from row 2 to 4 and column 5 to 7
    When I continue it until day 20
    Then the "Now" summary counts the whole territory
    And after zooming out, every cell shows its adults of day 20
    """
    o = given_options(w)
    reference = host_adults_by_cell_at(w, o, 20)
    given_live_simulation(w, o, at_day=10, state="paused")
    given_view(w, *AREA)
    when_continue(w, until=20)
    when_wait_until_paused(w)
    s = read_summary(w)
    assert s["females"] + s["males"] == sum(reference.values())
    when_zoom_out(w)
    then_equal_cells(w, reference)


@pytest.mark.view
def test_L19_moving_the_view_replaces_the_loaded_cells(w):
    """L19: moving the view replaces the loaded cells
    Given I have zoomed on the cells from row 2 to 4 and column 5 to 7
    When I move the view one column to the right
    Then the view holds the cells from row 2 to 4 and column 6 to 8
    And no cell of column 5 is held
    """
    given_view_logic(w)
    view_zoom_on(w, *AREA)
    view_move(w, d_col=1)
    then_view_logic_holds(w, (2, 4), (6, 8))
    then_view_logic_has_no_cell_of_column(w, 5)

@pytest.mark.view
def test_L20_zooming_out_returns_to_the_whole_territory(w):
    """L20: zooming out returns to the whole territory
    Given I have zoomed on the cells from row 2 to 4 and column 5 to 7
    When I zoom out fully
    Then the view holds all the cells of the region
    """
    r, c = given_view_logic(w)
    view_zoom_on(w, *AREA)
    view_zoom_out(w)
    then_view_logic_holds_all(w, r, c)

@pytest.mark.view
def test_L21_zoom_at_the_edge_of_the_map_stays_inside_it(w):
    """L21: a zoom at the edge of the map leaves the view inside the map, it does not fail
    Given a live simulation paused at day 10 on a map of R rows and C columns
    When I zoom on the last two rows and the last two columns
    Then the view holds the 4 cells of rows R-2 to R-1 and columns C-2 to C-1
    And no error is shown
    """
    r, c = given_view_logic(w)
    view_zoom_on(w, (r - 2, r - 1), (c - 2, c - 1))
    then_view_logic_holds(w, (r - 2, r - 1), (c - 2, c - 1))

@pytest.mark.ui
def test_L22_with_zoom_and_running_the_view_keeps_updating(w):
    """L22: with zoom and the simulation running, the view keeps updating
    Given a live simulation that is running, zoomed on the cells from row 2 to 4 and column 5 to 7
    When I observe the view on three consecutive updates
    Then it holds exactly those 9 cells each time
    And the day it is labelled with grows each time
    """
    given_live_simulation(w, at_day=1, state="running")
    given_view(w, *AREA)
    updates = when_observe_updates(w, 3)
    nine = {(r, c) for r in range(2, 5) for c in range(5, 8)}
    assert all(set(u["view_cells"]) == nine for u in updates)
    days = [u["day"] for u in updates]
    assert days == sorted(set(days)) and len(days) == 3


# ------------------------------------------------------ E: cell, individuals ---
@pytest.mark.ui
def test_L23_one_cell_shows_individuals_not_aggregates(w):
    """L23: with one cell in view, individuals are shown, not aggregates
    Given a live simulation paused at day 10
    And the map shows N adult mosquitoes in the cell (4, 6), with N greater than 0
    When I zoom on only the cell (4, 6)
    Then the view lists N mosquitoes, one entry each
    And each entry shows its sex, age, gonotrophic state and infection state
    And the people and the breeding pools of the cell are listed one entry each
    And no aggregated count replaces them
    """
    given_live_simulation(w, at_day=10, state="paused")
    cell = given_cell_with_mosquitoes(w, minimum=1)
    n = read_adults_by_cell(w)[cell]
    when_zoom_on(w, (cell[0], cell[0]), (cell[1], cell[1]))
    then_view_shows_individuals(w)
    then_listed(w, "mosquito", n=n)
    then_entries_show(w, "mosquito", ["sex", "age", "gonotrophic_state", "infection_state"])
    then_listed(w, "person")
    then_listed(w, "pool", at_least=0)


@pytest.mark.ui
def test_L24_a_cell_without_mosquitoes_says_so(w):
    """L24: a cell without mosquitoes says so, without error
    Given a live simulation at day 0 and a cell with no mosquitoes
    When I zoom on only that cell
    Then the view says there are no mosquitoes
    And the people and pools of the cell are still listed
    And no error is shown
    """
    given_live_simulation(w, state="idle")
    cell = given_cell_without_mosquitoes(w)
    when_zoom_on(w, (cell[0], cell[0]), (cell[1], cell[1]))
    then_says_no_mosquitoes(w)
    then_listed(w, "person")
    then_no_error_shown(w)


@pytest.mark.ui
def test_L25_individuals_update_with_the_days(w):
    """L25: individuals update with the days
    Given only the cell (4, 6) in view at day 10
    When I continue until day 12
    Then at least one mosquito listed on day 10 is still listed
    And each mosquito listed on both days is 2 days older on day 12
    """
    given_live_simulation(w, at_day=10, state="paused")
    cell = given_cell_with_mosquitoes(w, minimum=1)
    when_zoom_on(w, (cell[0], cell[0]), (cell[1], cell[1]))
    day10 = {m["id"]: m["age"] for m in read_listed(w, "mosquito")}
    when_continue(w, until=12)
    when_wait_until_paused(w)
    day12 = {m["id"]: m["age"] for m in read_listed(w, "mosquito")}
    both = day10.keys() & day12.keys()
    assert both
    assert all(day12[i] == day10[i] + 2 for i in both)


@pytest.mark.ui
def test_L26_an_individual_can_be_opened(w):
    """L26: the detail of an individual can be opened
    Given only the cell (4, 6) in view at day 10, listing a mosquito M
    When I open M
    Then I see its identifier, sex, age, gonotrophic state, infection state, position and cell
    """
    given_live_simulation(w, at_day=10, state="paused")
    cell = given_cell_with_mosquitoes(w, minimum=1)
    when_zoom_on(w, (cell[0], cell[0]), (cell[1], cell[1]))
    m = read_listed(w, "mosquito")[0]
    detail = when_open(w, "mosquito", m["id"])
    then_individual_detail_shows(
        w, detail, ["id", "sex", "age", "gonotrophic_state", "infection_state", "position", "cell"], id=m["id"])


@pytest.mark.view
def test_L27_leaving_the_cell_returns_to_aggregates(w):
    """L27: leaving the cell returns to aggregates
    Given only the cell (4, 6) is in view
    When I zoom on rows 3 to 5 and columns 5 to 7
    Then the view shows the aggregated adults per cell, not individuals
    """
    given_view_logic(w)
    view_zoom_on(w, (4, 4), (6, 6))
    then_view_logic_mode(w, "individuals")
    view_zoom_on(w, (3, 5), (5, 7))
    then_view_logic_mode(w, "aggregates")

# ------------------------------------------------------------- F: metrics ---
@pytest.mark.ui
def test_L28_now_summary_is_coherent_with_the_map(w):
    """L28: the "Now" summary is coherent with the map
    Given a live simulation paused at day 10
    Then the "Now" summary shows females, males, infectious adults, eggs, larvae, pupae, wet pools, pools and pools with immatures
    And females plus males equal the sum of the adults of the map
    And infectious adults are not more than females plus males
    And wet pools and pools with immatures are not more than pools
    """
    given_live_simulation(w, at_day=10, state="paused")
    then_summary_has(w, ["females", "males", "infectious_adults", "eggs", "larvae", "pupae",
                         "wet_pools", "pools", "pools_with_immatures"])
    then_map_sum_equals_summary_adults(w)
    then_summary_coherent(w)


@pytest.mark.ui
def test_L29_population_series_has_a_point_per_day(w):
    """L29: the population series has a point per day
    Given a live simulation paused at day 10
    Then the population series has 10 points, on a logarithmic scale
    And each point has adults, eggs, larvae and pupae
    """
    given_live_simulation(w, at_day=10, state="paused")
    then_series_points(w, "population", 10)
    then_scale_is_log(w, "", kind="population")
    then_series_fields(w, "population", ["adults", "eggs", "larvae", "pupae"])


@pytest.mark.ui
def test_L30_weather_shows_at_most_the_last_90_days(w):
    """L30: the weather shows at most the last 90 days
    Given a live simulation of 91 days, finished at day 91
    Then the weather series holds the days 2 to 91, 90 days
    And each day has rain, temperature and moisture
    """
    given_live_simulation(w, given_options(w, days=91), state="finished")
    then_series_days_are(w, "weather", 2, 91)
    then_series_fields(w, "weather", ["rain", "temperature", "moisture"])


@pytest.mark.ui
def test_L31_transmission_metrics_shown_when_enabled(w):
    """L31: with transmission enabled the transmission metrics are shown
    Given a live simulation launched with transmission enabled, paused at day 10
    Then I see the SEIR series, the bites per day and the total infectious vectors
    """
    given_live_simulation(w, given_options(w, enable_transmission=True), at_day=10, state="paused")
    for kind in ("seir", "bites", "infectious_vectors"):
        then_series_shown(w, kind, True)


@pytest.mark.ui
def test_L32_transmission_metrics_not_shown_without_it(w):
    """L32: without transmission they are not shown
    Given a live simulation launched without transmission, paused at day 10
    Then the SEIR series, the bites per day and the infectious vectors are not shown
    """
    given_live_simulation(w, given_options(w, enable_transmission=False), at_day=10, state="paused")
    for kind in ("seir", "bites", "infectious_vectors"):
        then_series_shown(w, kind, False)


@pytest.mark.ui
def test_L33_at_day_0_series_are_empty_without_error(w):
    """L33: at day 0 the series are empty and there is no error
    Given a live simulation at day 0
    Then each series says it has no days yet
    And no error is shown
    """
    given_live_simulation(w, state="idle")
    then_series_say_no_days_yet(w)
    then_no_error_shown(w)
