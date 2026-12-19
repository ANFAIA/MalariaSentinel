# SPDX-License-Identifier: MIT
"""Layer 3: the scale driver of Grupo J (plan abm-en-directo, L56-L61: scale and distances).

It reads the scale elements of the view through the published contract (``mal-ui/docs/ui-contract.md``, section "Nota
de escala"): the scale bar, the cell size, the metric zoom's controls and its window note, the cell menu and the
selected individual. It is reached from ``real_ui.UiDriver.scale()`` and wired by ``dsl_escala.escala_driver``.

What the contract does NOT publish is not read here: the drawing of the swarm (its radius, its males), the drawn area
of a pool and the position of a drawn individual are pixels of the canvas, and no attribute tells where they are. Those
operations raise ``ContractGap`` with the missing piece named, so a scenario that needs them is red for the reason the
contract gives, not for an assertion about the page. The amendment that would publish them is proposed in the report
of the pass (Grupo J), not invented here.

Runs only in the Linux container, through the ``UiDriver`` of ``real_ui.py`` (its WebDriver session).
"""
from __future__ import annotations

from typing import Optional


class ContractGap(NotImplementedError):
    """The published contract does not say what the scenario reads: the missing piece is named in the message."""


class EscalaDriver:
    """The scale elements of the view, read through the ``UiDriver`` that owns the WebDriver session."""

    def __init__(self, ui) -> None:
        self._ui = ui

    # ------------------------------------------------------------------ helpers ---
    def _js(self, script: str, *args):
        self._ui._snap()   # the page is ready and answering: the same wait every reading of the driver makes
        return self._ui._driver().execute_script(script, *args)

    # ------------------------------------------------------------------ scale (L56) ---
    def cell_size_metres(self) -> tuple[int, int]:
        """The size of the cell in view in metres (``p[aria-label="cell size"]``, ``data-width-m`` x ``data-height-m``)."""
        size = self._js(
            "const e = document.querySelector('[aria-label=\"cell size\"]');"
            "return e && e.hasAttribute('data-width-m') ? [e.getAttribute('data-width-m'), e.getAttribute('data-height-m')] : null;")
        if size is None:
            raise LookupError('the page does not say the cell size (no p[aria-label="cell size"] with data-width-m)')
        return int(float(size[0])), int(float(size[1]))

    def bar_metres(self) -> int:
        """The length in metres of the scale bar (``div[aria-label="scale bar"]``, ``data-m``)."""
        metres = self._js(
            "const e = document.querySelector('[aria-label=\"scale bar\"]');"
            "return e && e.hasAttribute('data-m') ? e.getAttribute('data-m') : null;")
        if metres is None:
            raise LookupError('the page shows no scale bar (div[aria-label="scale bar"] without data-m)')
        return int(float(metres))

    # ------------------------------------------------------------------ metric zoom (L57, L61) ---
    def metric_zoom_offered(self) -> bool:
        """True when the metric zoom's controls are shown: they exist only with one cell in view (the group is hidden
        for any other view)."""
        return bool(self._js(
            "const g = document.querySelector('[role=\"group\"][aria-label=\"metric zoom controls\"]');"
            "return !!g && !g.hidden;"))

    def open_metric_zoom(self) -> None:
        """Opens the metric zoom of the cell in view: the whole cell at first (``button[aria-label="metric zoom"]``)."""
        self._ui._click(self._ui._by_label("metric zoom"))

    def zoom_in_metric(self) -> None:
        """One zoom in of the metric window (``button[aria-label="metric zoom in"]``): the window is halved."""
        self._ui._click(self._ui._by_label("metric zoom in"))

    def metric_window_side_metres(self) -> Optional[int]:
        """The side in metres of the metric window (``p[aria-label="metric window"]``, ``data-side-m``); None when the
        metric zoom is not open (the note is hidden)."""
        side = self._js(
            "const e = document.querySelector('[aria-label=\"metric window\"]');"
            "return e && !e.hidden && e.hasAttribute('data-side-m') ? e.getAttribute('data-side-m') : null;")
        return None if side is None else int(float(side))

    def press(self, key: str) -> None:
        """A key on the page (the metric zoom's keys: Escape, +, -, 0 and the arrows), sent to the document body."""
        from selenium.webdriver.common.by import By
        from selenium.webdriver.common.keys import Keys
        names = {"Escape": Keys.ESCAPE, "ArrowLeft": Keys.ARROW_LEFT, "ArrowRight": Keys.ARROW_RIGHT,
                 "ArrowUp": Keys.ARROW_UP, "ArrowDown": Keys.ARROW_DOWN}
        self._ui._driver().find_element(By.TAG_NAME, "body").send_keys(names.get(key, key))

    def zoom_to_range(self, rows: tuple[int, int], cols: tuple[int, int]) -> None:
        """A zoom to the inclusive range of cells (the zoom fields and the zoom button), as ``UiDriver.zoom_on``."""
        self._ui.zoom_on(rows, cols)

    # ------------------------------------------------------------------ cell menu and selection (L60) ---
    def cell_menu_open(self) -> bool:
        """True when the cell menu (``div[role="dialog"][aria-label="cell menu"]``) is on the page."""
        return bool(self._js("return document.querySelector('[role=\"dialog\"][aria-label=\"cell menu\"]') !== null;"))

    def chosen_individual(self) -> Optional[tuple[str, int]]:
        """The individual chosen in the list (``li[data-selected="true"]`` of the individuals section), as (kind, id)."""
        found = self._js(
            "const li = document.querySelector('section[aria-label=\"individuals\"] li[data-selected=\"true\"]');"
            "return li ? [li.getAttribute('data-kind'), li.getAttribute('data-id')] : null;")
        return None if found is None else (found[0], int(found[1]))

    def click_individual(self, kind: str, id_: int) -> None:
        raise ContractGap(
            "the contract publishes no position of a drawn individual: a mosquito is a canvas mark, its list entry "
            f"({kind} {id_}) has no coordinates, so the click cannot be placed (ui-contract.md, section 4)")

    def click_empty_spot_of_cell(self) -> None:
        raise ContractGap(
            "the contract publishes no empty spot of the canvas: a click on a point that may hold a drawn individual "
            "is not the cell's click by construction")

    # ------------------------------------------------------------------ drawing and legend (L58, L59) ---
    def swarm_drawn_radius_metres(self) -> float:
        raise ContractGap("the contract publishes no drawn geometry of the swarm (the radius is a canvas stroke)")

    def swarm_males_radii_metres(self) -> list[float]:
        raise ContractGap("the contract publishes no drawn position of the swarm's males (canvas marks)")

    def pool_drawn_area_m2(self, pool_id: int) -> float:
        raise ContractGap(f"the contract publishes no drawn area of pool {pool_id} (a canvas circle)")

    def legend_says_symbols_enlarged(self) -> bool:
        raise ContractGap('the legend note has no aria-label (p.zoom-hint): its text is not published as an attribute')

    def legend_says_males_illustrative(self) -> bool:
        raise ContractGap('the legend note has no aria-label (p.zoom-hint): its text is not published as an attribute')
