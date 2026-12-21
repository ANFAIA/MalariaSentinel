# SPDX-License-Identifier: MIT
"""Acceptance tests L62-L68 of the plan abm-en-directo (Grupo K: the map is moved by the wheel, the drag and the keys). The text is
in each docstring; the plan (section 2, Grupo K) holds the same text.

Each test is [UI]: it needs the built app and its scale driver (dsl_escala.escala_driver), which runs in the container.
The map has no zoom buttons: the gestures are the driver's (real_ui.UiDriver.zoom_by_wheel and drag_map, one helper each).
"""
import math

import pytest

from dsl import *  # noqa: F401,F403
from dsl_escala import (
    cell_menu_open, cell_size_metres, click_cell, drag_cells, drag_window_metres, metric_buttons_offered,
    metric_window_side_metres, press_key, wait_view_holds, wait_view_shape, window_corner_metres, wheel_down_over_cell,
    wheel_up_over_cell, zoom_to_range,
)


def _ceil_half(n: int) -> int:
    return (n + 1) // 2


@pytest.mark.ui
def test_L62_wheel_halves_the_view_around_the_pointer_and_back(w):
    """L62: la rueda acerca y aleja la vista por mitades, centrada en el puntero
    Given a live simulation paused at day 10 with the whole territory in view
    When I turn the mouse wheel up one notch with the pointer over the cell (1, 1)
    Then the view holds half its rows and half its columns, rounded up, and the cell (1, 1) is among them
    When I turn the mouse wheel down one notch with the pointer over the cell (1, 1)
    Then the view holds the whole territory
    """
    given_live_simulation(w, at_day=10, state="paused")
    rows_n, cols_n = w.ui.region_size()
    wheel_up_over_cell(w, (1, 1))
    wait_view_shape(w, _ceil_half(rows_n), _ceil_half(cols_n), (1, 1))
    wheel_down_over_cell(w, (1, 1))
    wait_view_shape(w, rows_n, cols_n, (1, 1))


@pytest.mark.ui
def test_L63_wheel_on_one_cell_zooms_into_its_window_under_the_pointer(w):
    """L63: la rueda sobre una celda abre su ventana métrica a media escala, y el punto bajo el puntero queda bajo él
    Given a live simulation paused at day 10 with one cell in view
    When I turn the mouse wheel up one notch with the pointer a quarter of the way across and down that cell
    Then the window is half the side of the cell
    And its north-west corner is an eighth of the cell's side east and south, so the point under the pointer stays under it
    """
    given_live_simulation(w, at_day=10, state="paused")
    zoom_to_range(w, (5, 5), (5, 5))
    side, _ = cell_size_metres(w)
    wheel_up_over_cell(w, (5, 5), fx=0.25, fy=0.25)
    assert math.isclose(metric_window_side_metres(w), side / 2, rel_tol=1e-6)
    east, south = window_corner_metres(w)
    # the pointer is placed by whole px: the corner is within 2 % of the cell's side of the exact eighth
    assert abs(east - side / 8) <= 0.02 * side and abs(south - side / 8) <= 0.02 * side


@pytest.mark.ui
def test_L64_dragging_the_map_moves_the_cells_and_opens_no_menu(w):
    """L64: arrastrar el mapa mueve las celdas, y el arrastre no abre el menú de una celda
    Given a live simulation paused at day 10, zoomed on the cells from row 2 to 3 and column 5 to 6
    When I drag the map by one cell to the west
    Then the view holds the cells from row 2 to 3 and column 6 to 7
    And no cell menu is open
    """
    given_live_simulation(w, at_day=10, state="paused")
    zoom_to_range(w, (2, 3), (5, 6))
    drag_cells(w, d_cols=-1)
    wait_view_holds(w, (2, 3), (6, 7))
    assert not cell_menu_open(w)


@pytest.mark.ui
def test_L65_dragging_the_metric_window_moves_it_and_opens_no_menu(w):
    """L65: arrastrar la ventana métrica la mueve con el puntero, y el arrastre no elige individuos ni abre el menú
    Given a live simulation paused at day 10 with one cell in view and its metric window at half the cell's side
    When I drag the window 100 m to the east
    Then the window's north-west corner is 100 m further east, at the same south
    And no cell menu is open
    """
    given_live_simulation(w, at_day=10, state="paused")
    zoom_to_range(w, (5, 5), (5, 5))
    wheel_up_over_cell(w, (5, 5))
    east0, south0 = window_corner_metres(w)
    drag_window_metres(w, 100)
    east1, south1 = window_corner_metres(w)
    # the drag is in px: a pixel is a fraction of a metre at this zoom, so the window is within 2 m of the 100 m
    assert abs((east1 - east0) - 100) <= 2
    assert abs(south1 - south0) <= 2
    assert not cell_menu_open(w)


@pytest.mark.ui
def test_L66_a_click_without_a_drag_is_the_cells_click(w):
    """L66: un clic sin arrastre sigue siendo el clic de la celda, y abre su menú
    Given a live simulation paused at day 10, zoomed on the cells from row 2 to 3 and column 5 to 6
    When I click on the cell (2, 5) without moving the pointer
    Then the menu of that cell is open
    And the view is unchanged
    """
    given_live_simulation(w, at_day=10, state="paused")
    zoom_to_range(w, (2, 3), (5, 6))
    click_cell(w, (2, 5))
    assert cell_menu_open(w)
    then_view_holds(w, (2, 3), (5, 6))


@pytest.mark.ui
def test_L67_keys_zoom_the_window_and_move_it_and_escape_leaves_it(w):
    """L67: las teclas + y - acercan y alejan la ventana métrica, las flechas la desplazan y Escape vuelve a la celda
    Given a live simulation paused at day 10 with one cell in view and its metric window at half the cell's side
    When I press +
    Then the window is a quarter of the cell's side, centred where it was: its north-west corner is three eighths of the cell's side east and south
    When I press the right arrow
    Then the window has moved a quarter of its side to the east: its north-west corner is seven sixteenths of the cell's side east
    When I press Escape
    Then the window is the whole cell
    """
    given_live_simulation(w, at_day=10, state="paused")
    zoom_to_range(w, (5, 5), (5, 5))
    wheel_up_over_cell(w, (5, 5))
    side, _ = cell_size_metres(w)
    press_key(w, "+")
    assert math.isclose(metric_window_side_metres(w), side / 4, rel_tol=1e-6)
    east, south = window_corner_metres(w)
    tol = 0.02 * side   # the start of the window is placed by whole px (see L63)
    assert abs(east - 3 * side / 8) <= tol and abs(south - 3 * side / 8) <= tol
    press_key(w, "ArrowRight")
    east, _ = window_corner_metres(w)
    assert abs(east - 7 * side / 16) <= tol
    press_key(w, "Escape")
    assert metric_window_side_metres(w) == side


@pytest.mark.ui
def test_L68_the_metric_zoom_has_no_buttons_and_shift_arrows_move_the_cells(w):
    """L68: el zoom métrico no tiene botones: la rueda, el arrastre y las teclas lo cambian; Shift con las flechas mueve las celdas
    Given a live simulation paused at day 10, zoomed on the cells from row 2 to 3 and column 5 to 6
    When I press Shift and the right arrow
    Then the view holds the cells from row 2 to 3 and column 6 to 7
    And the page offers no button of the metric zoom
    """
    given_live_simulation(w, at_day=10, state="paused")
    zoom_to_range(w, (2, 3), (5, 6))
    press_key(w, "ArrowRight", shift=True)
    wait_view_holds(w, (2, 3), (6, 7))
    assert not metric_buttons_offered(w)
