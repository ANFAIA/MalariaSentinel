# SPDX-License-Identifier: MIT
"""Layer 2 of the Grupo J (scale and distances, plan abm-en-directo section 2, L56-L61): the vocabulary of the zoom's scale.

Nothing here names a selector: the page's elements are read by the scale driver (``escala_driver``), which runs only where
the app is built (the container). Until that driver exists each step says so, so a scenario is red for the reason it names
and not for an assertion about the page. Measures are in metres, the bar's length in metres (``bar_metres``).
"""
from __future__ import annotations


class ScaleDriverPending(NotImplementedError):
    """The page's scale driver is not wired here: it needs the built app (the container), not the host."""


def escala_driver(w):
    """The driver of the scale elements (scale bar, cell size, metric window, swarm drawing). It is the real `[UI]`
    driver's (`UiDriver.scale()`, real_ui_escala.py) when that driver is wired (the container); on the host the empty
    SUT has none, and the step says so."""
    real = getattr(w.ui, "_real", None)   # the composite's real driver; the empty SUT has none
    if real is None or not hasattr(real, "scale"):
        raise ScaleDriverPending("driver de escala pendiente: requiere la app construida (contenedor); no hay driver en el host")
    return real.scale()


def cell_size_metres(w) -> tuple[int, int]:
    """The size of the cell in view, width and height in metres, as the page says it."""
    return escala_driver(w).cell_size_metres()


def bar_metres(w) -> int:
    """The length in metres of the scale bar, as the page says it."""
    return escala_driver(w).bar_metres()


def open_metric_zoom(w) -> None:
    """Opens the metric zoom of the one cell in view (the whole cell at first)."""
    escala_driver(w).open_metric_zoom()


def zoom_in_metric(w) -> None:
    escala_driver(w).zoom_in_metric()


def press_escape(w) -> None:
    escala_driver(w).press("Escape")


def metric_window_side_metres(w) -> int:
    return escala_driver(w).metric_window_side_metres()


def swarm_males_radii_metres(w) -> list[float]:
    """The distance of each male drawn in the swarm from the swarm's site, in metres of the view."""
    return escala_driver(w).swarm_males_radii_metres()


def swarm_drawn_radius_metres(w) -> float:
    return escala_driver(w).swarm_drawn_radius_metres()


def pool_drawn_area_m2(w, pool_id: int) -> float:
    return escala_driver(w).pool_drawn_area_m2(pool_id)


def legend_says_symbols_enlarged(w) -> bool:
    return escala_driver(w).legend_says_symbols_enlarged()


def legend_says_males_illustrative(w) -> bool:
    return escala_driver(w).legend_says_males_illustrative()


def click_individual(w, kind: str, id_: int) -> None:
    escala_driver(w).click_individual(kind, id_)


def click_empty_spot_of_cell(w) -> None:
    escala_driver(w).click_empty_spot_of_cell()


def chosen_individual(w) -> tuple[str, int] | None:
    return escala_driver(w).chosen_individual()


def cell_menu_open(w) -> bool:
    return escala_driver(w).cell_menu_open()


def zoom_to_range(w, rows: tuple[int, int], cols: tuple[int, int]) -> None:
    escala_driver(w).zoom_to_range(rows, cols)


def metric_zoom_offered(w) -> bool:
    return escala_driver(w).metric_zoom_offered()
