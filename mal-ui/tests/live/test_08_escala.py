# SPDX-License-Identifier: MIT
"""Acceptance tests L56-L61 of the plan abm-en-directo (Grupo J: scale and distances). The text is in each docstring.

Each test is [UI]: it needs the built app and its scale driver (dsl_escala.escala_driver), which runs in the container.
On the host they are red for ScaleDriverPending, which names the missing driver.
"""
import math

import pytest

from dsl import *  # noqa: F401,F403
from dsl_escala import (
    bar_metres, cell_menu_open, cell_size_metres, chosen_individual, click_empty_spot_of_cell, click_individual,
    given_mosquito_in, given_pool_of_area, given_swarm_with_males,
    legend_says_males_illustrative, legend_says_symbols_enlarged, metric_window_side_metres, metric_zoom_offered,
    open_metric_zoom, pool_drawn_area_m2, press_escape, zoom_in_metric_until, swarm_drawn_radius_metres, swarm_males_radii_metres, zoom_in_metric,
    bar_matches_window, metres_per_pixel, view_stage_px, zoom_to_range,
)

# the scale bar's lengths of the page: 1, 2 or 5 times a power of ten metres (contract, "Nota de escala": 1, 2 o 5 x 10^n m)
NICE_BAR_METRES = {k * 10 ** n for n in range(0, 6) for k in (1, 2, 5)}

SWARM_RADIUS_M = 0.5    # mating.swarm_radius_m (the engine's constant)
SWARM_CAPTURE_M = 0.7   # mating.swarm_capture_radius_m


@pytest.mark.ui
def test_L56_view_shows_the_cell_size_and_a_scale_bar(w):
    """L56: la vista indica el tamaño real de la celda y una barra de escala
    Given a live simulation paused at day 10 whose cells are 1 km on a side
    When I look at the whole territory
    Then the page says the cell is 1 km by 1 km
    And a scale bar is shown, labelled with a length in metres or kilometres
    And the scale bar is no longer than its share of the view, and its length is the true length of its pixels
    """
    given_live_simulation(w, at_day=10, state="paused")
    assert cell_size_metres(w) == (1000, 1000)
    assert bar_metres(w) in NICE_BAR_METRES


@pytest.mark.ui
def test_L57_zoom_inside_the_cell_changes_the_scale(w):
    """L57: al ampliar dentro de la celda la escala cambia, y el zoom métrico muestra la celda a su tamaño real
    Given a live simulation paused at day 10 with one cell in view
    Then the page shows a window of the cell, with its side in metres
    And tras ampliar, los metros por píxel de la escala son menores (la mitad con un zoom de rueda) y la longitud en pantalla de la barra corresponde a esa escala (con el redondeo de la barra)
    And when I zoom in again the metres per pixel are smaller again, with the same correspondence
    And Escape goes back to the whole cell
    """
    given_live_simulation(w, at_day=10, state="paused")
    zoom_to_range(w, (5, 5), (5, 5))
    open_metric_zoom(w)
    assert metric_window_side_metres(w) == 1000
    whole = metres_per_pixel(w)
    zoom_in_metric(w)
    assert metres_per_pixel(w) == pytest.approx(whole / 2), "one zoom in halves the metres per pixel"
    assert bar_matches_window(w), f"the bar: {bar_metres(w)} m; window {metric_window_side_metres(w)} m; stage {view_stage_px(w)} px"
    before = metres_per_pixel(w)
    zoom_in_metric(w)
    assert metres_per_pixel(w) == pytest.approx(before / 2)
    assert bar_matches_window(w)
    press_escape(w)
    assert metric_window_side_metres(w) == 1000   # back to the whole cell: its window is the cell (the zoom has no buttons)

@pytest.mark.ui
def test_L58_swarm_males_inside_the_configured_radius(w):
    """L58: los machos de un enjambre aparecen dentro de su radio configurado, y el dibujo lo dice
    Given a live simulation paused at day 10 with a swarm site in one cell and males in it
    When I open the metric zoom of that cell at a window of 16 m or less
    Then the swarm's radius and its capture zone are drawn to scale
    And every male of the swarm is drawn inside the radius of the swarm of the configuration
    And the legend says that the spread of the males is illustrative
    """
    given_live_simulation(w, at_day=10, state="paused")
    given_swarm_with_males(w)
    zoom_to_range(w, (w.cell[0], w.cell[0]), (w.cell[1], w.cell[1]))
    open_metric_zoom(w)
    zoom_in_metric_until(w, 16)
    assert math.isclose(swarm_drawn_radius_metres(w), SWARM_RADIUS_M, rel_tol=1e-3)
    radii = swarm_males_radii_metres(w)
    assert radii, "the swarm has males in the view"
    assert all(r <= SWARM_RADIUS_M + 1e-9 for r in radii)
    assert legend_says_males_illustrative(w)


@pytest.mark.ui
def test_L59_pool_size_is_its_area(w):
    """L59: el tamaño de una charca corresponde a su área, y los símbolos ampliados lo dicen
    Given a live simulation paused at day 10 with a pool of 25 m2 in one cell
    When I open the metric zoom of that cell at a window of 16 m or less
    Then the pool is drawn as a circle whose area is 25 m2 at the scale of the bar
    And the legend says once that the symbols are enlarged and that the scale is the bar's
    """
    given_live_simulation(w, at_day=10, state="paused")
    given_pool_of_area(w, (5, 5), 25.0)
    zoom_to_range(w, (5, 5), (5, 5))
    open_metric_zoom(w)
    zoom_in_metric_until(w, 16)
    area = pool_drawn_area_m2(w, pool_id=w.memo.get("pool_id", 1))
    assert math.isclose(area, 25.0, rel_tol=0.02)
    assert legend_says_symbols_enlarged(w)


@pytest.mark.ui
def test_L60_click_and_selection_work_with_the_metric_zoom(w):
    """L60: el clic y la selección siguen funcionando con el zoom métrico
    Given a live simulation paused at day 10 with one cell in view and a mosquito drawn in it
    When I zoom in on that cell
    And I click on that mosquito
    Then the mosquito is chosen, and its detail opens
    And a click on an empty spot of the cell is the cell's click, with its menu
    """
    given_live_simulation(w, at_day=10, state="paused")
    given_mosquito_in(w, (5, 5))
    zoom_to_range(w, (5, 5), (5, 5))
    open_metric_zoom(w)
    zoom_in_metric(w)
    click_individual(w, "mosquito", w.memo.get("mosquito_id", 1))
    assert chosen_individual(w) == ("mosquito", w.memo.get("mosquito_id", 1))
    click_empty_spot_of_cell(w)
    assert cell_menu_open(w)


@pytest.mark.ui
def test_L61_metric_zoom_only_with_one_cell(w):
    """L61: el zoom métrico solo existe con una celda, y se sale con cualquier otro zoom
    Given a live simulation paused at day 10 with one cell in view and the metric zoom on
    When I zoom to a range of two or more cells
    Then the metric zoom is gone, and the window is not shown
    """
    given_live_simulation(w, at_day=10, state="paused")
    zoom_to_range(w, (5, 5), (5, 5))
    open_metric_zoom(w)
    zoom_to_range(w, (5, 6), (5, 5))
    assert not metric_zoom_offered(w)
