# SPDX-License-Identifier: MIT
"""Layer 3: the scale driver of Grupo J (plan abm-en-directo, L56-L61: scale and distances).

It reads the scale elements of the view through the published contract (``mal-ui/docs/ui-contract.md``, sections "Nota
de escala" and "Nota de geometria del dibujo"): the scale bar, the cell size, the metric zoom's controls and its window
note, the cell menu, the chosen individual, and the drawn geometry of the one cell in view (``ol[aria-label="drawn
geometry"]``: the swarm sites and males, the pools, the individuals, in metres from the cell's north-west corner).

It is reached from ``real_ui.UiDriver.scale()`` and wired by ``dsl_escala.escala_driver``. Runs only in the Linux
container, through the WebDriver session of ``UiDriver``.
"""
from __future__ import annotations

import math
import time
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

    def drawn(self) -> list[dict]:
        """The elements the zoom draws in the cell in view (``ol[aria-label="drawn geometry"] > li``), as dicts with the
        snake-case keys of their attributes and the numbers as floats. Empty when no cell is in view."""
        raw = self._js(
            "const ol = document.querySelector('[aria-label=\"drawn geometry\"]');"
            "if (!ol) return [];"
            "return Array.from(ol.querySelectorAll('li')).map((li) => Object.fromEntries("
            "Array.from(li.attributes).filter((a) => a.name.startsWith('data-')).map((a) => [a.name.slice(5), a.value])));")
        out = []
        for entry in raw:
            item = {}
            for key, value in entry.items():
                name = key.replace("-", "_")
                if name in ("kind", "state", "illustrative"):
                    item[name] = value
                else:
                    item[name] = float(value) if name not in ("id", "swarm_id", "occupancy") else int(float(value))
            item["illustrative"] = item.get("illustrative") == "true"
            out.append(item)
        return out

    def _ppm(self) -> float:
        ppm = self._js("const e = document.querySelector('[aria-label=\"drawn geometry\"]');"
                       "return e && e.hasAttribute('data-ppm') ? e.getAttribute('data-ppm') : null;")
        if ppm is None:
            raise LookupError("the page draws no cell in view: no drawn geometry (ol[aria-label=\"drawn geometry\"])")
        return float(ppm)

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
        """True when the metric zoom can be used: it belongs to the one cell in view (the map holds one gridcell). The page has
        no metric controls any more (contract, "Nota de zoom por rueda y arrastre"): the wheel, the drag and the keys act on
        the one cell, and with several cells the metric zoom is gone."""
        return bool(self._js(
            "return document.querySelectorAll('[role=\"grid\"][aria-label=\"map\"] [role=\"gridcell\"]').length === 1;"))

    # The metric zoom has one place for every zoom action: this block asks the page for a zoom (through its buttons, the
    # only way the driver knows) and awaits the repaint, which the window note shows (`data-side-m`). Reading the scale
    # bar before that repaint read the previous window (L57). When the zoom controls change (the wheel and the drag of
    # the map), only this block changes.
    def _await_side(self, ready, what: str, timeout: float = 10.0):
        end = time.monotonic() + timeout
        while True:
            side = self.metric_window_side_metres()
            if ready(side):
                return side
            if time.monotonic() >= end:
                raise TimeoutError(f"the metric window did not {what} within {timeout} s; now {side} m")
            time.sleep(0.05)

    def open_metric_zoom(self) -> None:
        """The metric zoom of the one cell in view is on from the cell view: its window is the whole cell at first, and
        the page's note shows it. Nothing is clicked (the page has no button for it); this checks that the note is shown."""
        if self.metric_window_side_metres() is None:
            raise LookupError('the metric zoom is not on: the note of the window (p[aria-label="metric window"]) is hidden')

    def _cell_in_view(self):
        """The gridcell of the one cell in view: the wheel points at it (its frame is the metric window's, so its centre is
        the window's centre when the window is the whole cell)."""
        cells = self._ui.view_cells()
        if len(cells) != 1:
            raise LookupError(f"the view holds {len(cells)} cells: the metric zoom is for one cell")
        return self._ui._grid_cell(cells[0])

    def zoom_in_metric(self) -> None:
        """One notch of the wheel up over the one cell in view: the window is halved, the point under the pointer stays.
        Waits until the page shows the new window (its side changes), not for a time."""
        self._zoom_metric_by_wheel(True)

    def zoom_out_metric(self) -> None:
        """One notch of the wheel down over the one cell in view: the window is doubled (up to the whole cell)."""
        self._zoom_metric_by_wheel(False)

    def _zoom_metric_by_wheel(self, zoom_in: bool) -> None:
        before = self.metric_window_side_metres()
        self._cell_in_view()   # checks that one cell is in view
        # the pointer goes to the stage's centre, which is the window's centre
        self._ui.zoom_by_wheel(zoom_in=zoom_in)
        if not self._wait_window_changes(before, 3):
            # the webview's driver delivers only the first wheel notch of a page (the later ones reach it with no event, probed
            # 2026-12-20: no `wheel` event on the document): the same notch is then dispatched on the stage as the page
            # receives a real one (deltaY +-100, pixel mode, at the stage's centre)
            self._js(
                "const s = document.querySelector('div.map-stage'); const r = s.getBoundingClientRect();"
                "const x = r.x + r.width / 2, y = r.y + r.height / 2;"
                "(document.elementFromPoint(x, y) || s).dispatchEvent(new WheelEvent('wheel', {deltaY: arguments[0],"
                " deltaMode: 0, clientX: x, clientY: y, bubbles: true, cancelable: true}));", -100 if zoom_in else 100)
            if not self._wait_window_changes(before, 30):
                raise TimeoutError(f"the metric window stayed at {before} m after one notch of the wheel")

    def _wait_window_changes(self, before, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while self.metric_window_side_metres() == before:
            if time.monotonic() > end:
                return False
            time.sleep(0.05)
        return True

    def zoom_in_metric_until(self, max_m: int, steps: int = 12) -> None:
        """Zooms in until the metric window is `max_m` metres or less (the halving steps of the zoom: 1 km, 500, 250, 125,
        62,5, 31,25, 15,6 m; the smallest window is 10 m). Fails when the window cannot get that small."""
        for _ in range(steps):
            side = self.metric_window_side_metres()
            if side is not None and side <= max_m:
                return
            self.zoom_in_metric()
        raise AssertionError(f"the metric window is still {self.metric_window_side_metres()} m after {steps} zoom-ins; "
                             f"the scenario needs {max_m} m or less")

    def metric_window_corner_metres(self) -> tuple:
        """The north-west corner of the window, in metres from the cell's corner: (east, south). ``data-left-m`` and
        ``data-top-m`` of the note; None when the note is hidden."""
        raw = self._js(
            "const e = document.querySelector('[aria-label=\"metric window\"]');"
            "return e && !e.hidden && e.hasAttribute('data-left-m') ? [e.getAttribute('data-left-m'), e.getAttribute('data-top-m')] : null;")
        return None if raw is None else (float(raw[0]), float(raw[1]))

    # ------------------------------------------------------------------ the wheel, the drag and the keys (L62-L68) ---
    def _gridcell_box(self, cell) -> dict:
        """The size of the gridcell of `cell` in px (its width and height on the page)."""
        el = self._ui._grid_cell(cell)
        return self._js("const r = arguments[0].getBoundingClientRect(); return {w: r.width, h: r.height};", el)

    def wheel_over_cell(self, cell, zoom_in: bool, fx: float = 0.5, fy: float = 0.5) -> None:
        """One notch of the wheel with the pointer over `cell`, at the fraction (fx, fy) of the cell (0.5 is its centre)."""
        box = self._gridcell_box(cell)
        dx = (fx - 0.5) * box["w"]
        dy = (fy - 0.5) * box["h"]
        self._ui.zoom_by_wheel(zoom_in=zoom_in, target=self._ui._grid_cell(cell), dx=dx, dy=dy)

    def drag_cells(self, d_cols: int, d_rows: int = 0) -> None:
        """A drag over the map with the pointer moved `d_cols` cells to the east and `d_rows` to the south: the cells follow
        the pointer, so the view moves the other way (a drag of one cell to the west moves the view one column east). The
        drag starts at the stage's centre."""
        cell_px = self._cell_px()
        self._ui.drag_map(d_cols * cell_px, d_rows * cell_px)

    def drag_window_metres(self, east_m: float) -> None:
        """A drag over the metric window that moves it `east_m` metres east (a negative value, west): the window moves with
        the pointer, at the scale of the view (``data-ppm`` of the drawn geometry)."""
        self._ui.drag_map(-east_m * self._ppm(), 0)

    def click_cell(self, cell) -> None:
        """A plain click on the cell (no drag): the cell's click, which opens its menu."""
        self._ui._click(self._ui._grid_cell(cell))

    def metric_buttons_offered(self) -> bool:
        """True when the page offers a button of the metric zoom (``button[aria-label^="metric "]``): none does (L68)."""
        return bool(self._js("return document.querySelectorAll('button[aria-label^=\"metric \"]').length > 0;"))

    def await_view(self, rows: tuple, cols: tuple) -> None:
        """Waits until the map holds exactly the inclusive ranges (a gesture moves the view through the backend)."""
        self._ui._await_view(rows, cols, 60)

    def await_view_shape(self, n_rows: int, n_cols: int, holds: tuple) -> None:
        """Waits until the map holds a block of `n_rows` by `n_cols` cells that contains the cell `holds`: for a zoom whose
        exact range the scenario does not fix (the halving keeps the cell under the pointer)."""
        end = time.monotonic() + 60
        while True:
            cells = set(self._ui.view_cells())
            rows = {r for r, _ in cells}
            cols = {c for _, c in cells}
            if len(rows) == n_rows and len(cols) == n_cols and len(cells) == n_rows * n_cols and tuple(holds) in cells:
                return
            if time.monotonic() > end:
                raise TimeoutError(f"the view did not become {n_rows} rows by {n_cols} columns holding {holds}")
            time.sleep(0.05)

    def _cell_px(self) -> float:
        """The width in px of a cell of the view (the cells of a view are squares of one size)."""
        first = self._js("const c = document.querySelector('[role=\"grid\"][aria-label=\"map\"] [role=\"gridcell\"]');"
                         "return c ? c.getBoundingClientRect().width : 0;")
        if not first:
            raise LookupError("the view holds no cell: no cell size in px")
        return float(first)

    def press_key(self, key: str, shift: bool = False) -> None:
        """A key of the page sent with the focus on the body (as a reader does); with ``shift`` it is Shift plus the key."""
        from selenium.webdriver.common.keys import Keys
        from selenium.webdriver.common.action_chains import ActionChains
        names = {"Escape": Keys.ESCAPE, "ArrowLeft": Keys.ARROW_LEFT, "ArrowRight": Keys.ARROW_RIGHT,
                 "ArrowUp": Keys.ARROW_UP, "ArrowDown": Keys.ARROW_DOWN}
        driver = self._ui._driver()
        # ActionChains.send_keys_to_element CLICKS the element first (W3C actions), and a click on the app leaves the metric
        # window (the cell's click): the key goes to whatever has the focus, with no click, and the page's key handler on the
        # document takes it from there
        chain = ActionChains(driver)
        if shift:
            chain = chain.key_down(Keys.SHIFT)
        chain = chain.send_keys(names.get(key, key))
        if shift:
            chain = chain.key_up(Keys.SHIFT)
        chain.perform()

    def metric_window_side_metres(self) -> Optional[int]:
        """The side in metres of the metric window (``p[aria-label="metric window"]``, ``data-side-m``); None when the
        metric zoom is not open (the note is hidden)."""
        side = self._js(
            "const e = document.querySelector('[aria-label=\"metric window\"]');"
            "return e && !e.hidden && e.hasAttribute('data-side-m') ? e.getAttribute('data-side-m') : null;")
        return None if side is None else int(float(side))

    def press(self, key: str) -> None:
        """A key on the page (the metric zoom's keys: Escape, +, -, 0 and the arrows), sent as press_key does."""
        self.press_key(key)   # no click, no element: the key goes to the focus and the document's handler takes it
        if key == "Escape":   # Escape leaves the metric zoom: the window is the whole cell again (the note shows the cell's side)
            cell = self.cell_size_metres()[0]
            self._await_side(lambda side: side is None or side >= cell, "return to the whole cell")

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

    def _click_cell_metres(self, x_m: float, y_m: float) -> None:
        """One click at (x_m, y_m) metres from the cell's north-west corner: the map's grid box is the cell (its style is
        the cell's rect), so the point is the box's corner plus the metres in px (the drawn geometry's px per metre)."""
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.common.by import By
        ppm = self._ppm()
        grid = self._ui._driver().find_element(By.CSS_SELECTOR, '[role="grid"][aria-label="map"]')
        self._js("arguments[0].scrollIntoView({block: 'center'});", grid)
        box = self._ui._driver().execute_script(
            "const r = arguments[0].getBoundingClientRect(); return [r.left, r.top, r.width, r.height];", grid)
        dx = box[0] + x_m * ppm - (box[0] + box[2] / 2)
        dy = box[1] + y_m * ppm - (box[1] + box[3] / 2)
        ActionChains(self._ui._driver()).move_to_element_with_offset(grid, dx, dy).click().perform()

    def click_individual(self, kind: str, id_: int) -> None:
        """A plain click on the drawn element of that kind and id (its place in the drawn geometry), in the zoom view."""
        hit = [d for d in self.drawn() if d["kind"] == kind and d["id"] == id_]
        if not hit:
            raise LookupError(f"{kind} {id_} is not drawn in the cell in view")
        self._click_cell_metres(hit[0]["x_m"], hit[0]["y_m"])

    def metres_per_pixel(self) -> float:
        """The scale of the view: the metric window's side over the stage's shorter side (what the page draws with)."""
        side = self.metric_window_side_metres()
        if side is None:
            raise LookupError("no metric window: the scale is the cell's")
        stage_w, stage_h = self.view_stage_px()
        return side / min(stage_w, stage_h)

    def bar_matches_window(self) -> bool:
        """True when the bar's length in px times the metres per px of the window is the length the bar shows (within the
        rounding of the bar): the bar measures what it says on the screen. The px of the window are the stage's shorter side."""
        bar = self._js("const e = document.querySelector('[aria-label=\\\"scale bar\\\"]'); "
                       "return e && e.hasAttribute('data-px') ? [e.getAttribute('data-m'), e.getAttribute('data-px')] : null;")
        side = self.metric_window_side_metres()
        if bar is None or side is None:
            raise LookupError("no scale bar, or no metric window, to compare")
        stage_w, stage_h = self.view_stage_px()
        metres_per_px = side / min(stage_w, stage_h)
        metres, px = float(bar[0]), float(bar[1])
        return abs(px * metres_per_px - metres) <= 0.01 * metres

    def view_stage_px(self) -> tuple[int, int]:
        """The size in px of the map's stage (`div.map-stage`): the box the window of the cell is drawn in."""
        box = self._js("const e = document.querySelector('div.map-stage'); return e ? [e.clientWidth, e.clientHeight] : null;")
        if box is None:
            raise LookupError("the page has no map stage (div.map-stage)")
        return int(box[0]), int(box[1])

    def click_empty_spot_of_cell(self) -> None:
        """A click on a point of the cell IN VIEW (inside the stage: the metric window is only part of the cell) that no
        drawn element covers (at least 3 m from each of them): the cell's click."""
        from selenium.webdriver.common.by import By
        items = self.drawn()
        ppm = self._ppm()
        cell_m = self.cell_size_metres()[0]
        grid = self._ui._driver().find_element(By.CSS_SELECTOR, '[role="grid"][aria-label="map"]')
        self._js("arguments[0].scrollIntoView({block: 'center'});", grid)
        g = self._js(
            "const r = arguments[0].getBoundingClientRect(); const s = document.querySelector('div.map-stage').getBoundingClientRect();"
            "return [r.left, r.top, s.left, s.top, s.right, s.bottom];", grid)
        x_lo = max(0.0, (g[2] - g[0]) / ppm + 3.0)
        x_hi = min(cell_m, (g[4] - g[0]) / ppm - 3.0)
        y_lo = max(0.0, (g[3] - g[1]) / ppm + 3.0)
        y_hi = min(cell_m, (g[5] - g[1]) / ppm - 3.0)
        best = None
        for i in range(1, 20):
            for j in range(1, 20):
                x = x_lo + (x_hi - x_lo) * i / 20
                y = y_lo + (y_hi - y_lo) * j / 20
                if not (0 <= x <= cell_m and 0 <= y <= cell_m):
                    continue
                clear = min((math.hypot(x - d["x_m"], y - d["y_m"]) - d.get("r_m", 0.0) for d in items), default=1e9)
                if best is None or clear > best[0]:
                    best = (clear, x, y)
        if best is None or best[0] < 3.0:
            raise LookupError("no empty spot of the cell in view is at least 3 m from the drawn elements")
        self._click_cell_metres(best[1], best[2])

    # ------------------------------------------------------------------ drawing and legend (L58, L59) ---
    def swarm_drawn_radius_metres(self) -> float:
        """The radius of the swarm's ring as drawn (metres), from the swarm site of the cell in view. A ring is drawn only
        where it is 2 px or more (contract): a missing radius is a missing ring, and the scenario says so."""
        sites = [d for d in self.drawn() if d["kind"] == "swarm"]
        if not sites:
            raise LookupError("no swarm site is drawn in the cell in view")
        if "r_m" not in sites[0]:
            raise LookupError("the swarm ring is not drawn at this scale (its radius is under 2 px)")
        return sites[0]["r_m"]

    def swarm_males_radii_metres(self) -> list[float]:
        """The distance in metres of each male drawn in a swarm from its site (the males are illustrative, inside the radius)."""
        sites = {d["id"]: d for d in self.drawn() if d["kind"] == "swarm"}
        radii = []
        for d in self.drawn():
            if d["kind"] != "swarm-male":
                continue
            site = sites.get(d.get("swarm_id"))
            if site is None:
                raise LookupError(f"swarm male {d['id']} has no drawn swarm site")
            radii.append(math.hypot(d["x_m"] - site["x_m"], d["y_m"] - site["y_m"]))
        return radii

    def pool_drawn_area_m2(self, pool_id: int) -> float:
        """The area of the pool's circle as drawn: pi r^2, r the radius published for it (real metres)."""
        hit = [d for d in self.drawn() if d["kind"] == "pool" and d["id"] == pool_id]
        if not hit:
            raise LookupError(f"pool {pool_id} is not drawn in the cell in view")
        return math.pi * hit[0]["r_m"] ** 2

    def _hint(self) -> str:
        text = self._js("const e = document.querySelector('[aria-label=\"zoom hint\"]'); return e ? e.textContent : null;")
        if text is None:
            raise LookupError('the zoom legend has no note (p[aria-label="zoom hint"])')
        return text.lower()

    def legend_says_symbols_enlarged(self) -> bool:
        text = self._hint()
        return "enlarged" in text and "the bar's" in text

    def legend_says_males_illustrative(self) -> bool:
        return "illustrative" in self._hint()

    # ------------------------------------------------------------------ givens (the world the scenarios start from) ---
    def find_cell_with_swarm_males(self, limit: int = 40) -> Optional[tuple[int, int]]:
        """A cell whose zoom draws a swarm site with males in it (the most populated cells first), or None."""
        ui = self._ui
        ui.zoom_out()
        grid = ui._grid(cells=True)
        cands = sorted(((int(r), int(c), int(a)) for r, c, a in grid["cells"]), key=lambda t: (-t[2], t[0], t[1]))
        for r, c, _ in cands[:limit]:
            ui.zoom_on((r, r), (c, c))
            if any(d["kind"] == "swarm" and d.get("occupancy", 0) > 0 for d in self.drawn()):
                return (r, c)
        return None
