"""Recording of a scenario run as the UI viewer replays it (stdlib only at import time).

The harness (``harness._run_handle``) calls a :class:`RecordingListener` at the points of its day loop:
``on_start`` before the first day, ``on_day`` after each ``run_until(day)``, ``on_failure`` when the engine
fails and ``on_end`` after ``write_outputs()``. The listener builds one frame per call in the shape of the
``sim-update`` event of the UI (``mal-ui/frontend/src/backend.ts``, ``SimUpdate``), the same fields the Rust
builder ``mal-ui/src-tauri/src/backend.rs`` (``event``, ``map_in``, ``run_loop``) gives the page, and writes
them in the compact form of ``CompactRecording`` version 1 (``mal-ui/frontend/src/replay.ts``).

A listener never breaks the engine run: an exception raised inside one of its methods is caught, the first
one is kept in ``RecordingListener.error``, and nothing more is recorded or written.

Test hooks (environment variables read by the listener when it is built; unset in production, where they change
nothing; the acceptance tests V17 and V22 of the Scenarios tab use them, ``mal-ui/docs/ui-contract.md``):

* ``MAL_RECORDING_PUBLISH_LOG=<file>``: every frame the listener builds is also appended to the file, one JSON line with
  ``day``, ``summary`` and ``map`` (what the engine published, written before the recording compacts the frames).
* ``MAL_RECORDING_FAIL_ON_DAY=<n>``: the listener raises ``RuntimeError("injected failure on day n")`` from the engine's
  own loop on day ``n`` (before it captures that day), so the run ends as an engine failure naming the day. With ``n``
  at most 1 it raises before the first frame, so a run that failed at its start records no frame and writes no file.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

RECORDING_VERSION = 2
PER_CELL_ENV = "MAL_RECORDING_INDIVIDUALS_PER_CELL"
#: Items of each kind kept per cell and per frame (the rest is sampled at a fixed stride and counted in ``*_total``).
INDIVIDUALS_PER_CELL = 100
PUBLISH_LOG_ENV = "MAL_RECORDING_PUBLISH_LOG"
FAIL_ON_DAY_ENV = "MAL_RECORDING_FAIL_ON_DAY"


def build_map(shape: Any, density_grid: Any, cell_m: float) -> dict[str, Any]:
    """The map of the whole territory: every cell, row-major, with its adults.

    ``shape`` is ``(rows, cols)`` (``Engine.grid_shape()``); ``density_grid`` is the list ``[[row, col, adults], ...]``
    of ``Engine.read_density_grid()``, which lists only the cells with adults. A cell it does not list has 0 adults.
    """
    rows, cols = int(shape[0]), int(shape[1])
    listed = {(int(r), int(c)): adults for r, c, adults in density_grid}
    cells = [
        {"row": row, "col": col, "adults": listed.get((row, col), 0)}
        for row in range(rows)
        for col in range(cols)
    ]
    return {"rows": rows, "cols": cols, "cells": cells, "cell_m": cell_m}


_PERSON_STATES = {"susceptible": "susceptible", "expuesto": "exposed", "infeccioso": "infectious",
                  "recuperado": "recovered", "exposed": "exposed", "infectious": "infectious", "recovered": "recovered"}


def _sample(items: list[Any], limit: int) -> list[Any]:
    """At most ``limit`` items, taken at a fixed stride (the engine's own way of sampling a view)."""
    if limit <= 0:
        return []
    if len(items) <= limit:
        return items
    stride = -(-len(items) // limit)
    return items[::stride]


def _m(value: Any) -> float:
    return round(float(value), 1)


def build_pool_table(pools: list[dict[str, Any]], per_cell: int = INDIVIDUALS_PER_CELL) -> dict[str, Any]:
    """The breeding pools of the run, once: their place does not change, and a territory holds tens of thousands of them.

    Per cell at most ``per_cell`` pools are kept (a fixed-stride sample, in the engine's order); ``total`` is the count of
    the cell. ``items`` are ``[id, habitat, x, y, area_m2]``. The state of a kept pool (wet, eggs, larvae, pupae) is
    in the frames' census (``l``), listed only while the pool is wet or holds immatures: a kept pool the frame does not
    list is dry and empty.
    """
    cells: dict[tuple[int, int], list[Any]] = {}
    for pl in pools:
        key = (int(pl["cell"][0]), int(pl["cell"][1]))
        cells.setdefault(key, []).append([pl["id"], pl["habitat"], _m(pl["pos_x_m"]), _m(pl["pos_y_m"]),
                                          round(float(pl["area_m2"]), 1)])
    return {"per_cell": per_cell, "cells": [
        {"cell": [r, c], "total": len(items), "items": _sample(items, per_cell)} for (r, c), items in sorted(cells.items())]}


def build_census(
    *,
    mosquitoes: list[dict[str, Any]],
    people: list[dict[str, Any]],
    pools: list[dict[str, Any]],
    pool_table: dict[str, Any] | None = None,
    swarm_sites: dict[int, dict[str, Any]] | None = None,
    bites: list[dict[str, Any]] | None = None,
    per_cell: int = INDIVIDUALS_PER_CELL,
) -> dict[str, Any]:
    """The individuals of one frame, grouped by cell, in a compact form the replay turns back into the live shapes.

    The inputs are the lists of the engine state API (``read_mosquitos``, ``read_people``, ``read_pools``, the
    swarm sites of ``read_swarms`` and ``read_bites``). Per cell and per kind at most ``per_cell`` items are kept (a
    fixed-stride sample, in the engine's order); ``<kind>_total`` is the count the cell holds, so the viewer can say
    how many of them it shows. A cell with no individual is not listed. Items are arrays (positions in metres, rounded
    to 0.1 m: the replay derives the cell fraction from them and the cell side):

    * ``m`` mosquito: ``[id, female(1/0), age_days, gonotrophic_state, infection_state, x, y, destination_pool,
      swarm_site_id, inseminated(1/0/None)]``
    * ``p`` person: ``[id, state, x, y]`` (state in English)
    * ``l`` pool of the ``pool_table`` that is wet or holds immatures: ``[id, wet(1/0), eggs, larvae, pupae]`` (the
      place and the habitat are in the table; ``l_total`` is not listed, the table has it)
    * ``s`` swarm site holding males: ``[id, x, y, capacity, occupancy]``
    * ``b`` bite of the last day: ``[mosquito, person or "animal", x, y, exposed(1/0)]``
    """
    cells: dict[tuple[int, int], dict[str, list[Any]]] = {}

    def put(kind: str, cell: Any, item: list[Any]) -> None:
        key = (int(cell[0]), int(cell[1]))
        cells.setdefault(key, {}).setdefault(kind, []).append(item)

    occupancy: dict[int, int] = {}
    for m in mosquitoes:
        site = m.get("swarm_site_id")
        if site is not None and m.get("sex") == "male":
            occupancy[int(site)] = occupancy.get(int(site), 0) + 1
        insem = m.get("inseminated")
        put("m", m["cell"], [
            m["id"], 1 if m["sex"] == "female" else 0, m["age_days"], m["gonotrophic_state"], m["infection_state"],
            _m(m["pos_x_m"]), _m(m["pos_y_m"]), m.get("destination_pool"), site,
            None if insem is None else int(bool(insem))])
    for p in people:
        put("p", p["cell"], [p["id"], _PERSON_STATES.get(p["state"], "susceptible"), _m(p["pos_x_m"]), _m(p["pos_y_m"])])
    kept = {item[0] for c in (pool_table or {}).get("cells", []) for item in c["items"]}
    for pl in pools:
        busy = bool(pl["wet"]) or pl["eggs"] + pl["larvae"] + pl["pupae"] > 0
        if busy and pl["id"] in kept:
            put("l", pl["cell"], [pl["id"], int(bool(pl["wet"])), pl["eggs"], pl["larvae"], pl["pupae"]])
    for sid, site in (swarm_sites or {}).items():
        if occupancy.get(sid):
            put("s", site["cell"], [sid, _m(site["pos_x_m"]), _m(site["pos_y_m"]), site["capacity"], occupancy[sid]])
    for b in bites or []:
        put("b", b["cell"], [b["mosquito"], b["person"], _m(b["pos_x_m"]), _m(b["pos_y_m"]), int(bool(b["exposed"]))])

    out_cells: list[dict[str, Any]] = []
    for (row, col) in sorted(cells):
        entry: dict[str, Any] = {"cell": [row, col]}
        for kind, items in cells[(row, col)].items():
            if kind in ("s", "l"):      # sites are few; the listed pools are already the table's sample
                entry[kind] = items
            else:
                entry[f"{kind}_total"] = len(items)
                entry[kind] = _sample(items, per_cell)
        out_cells.append(entry)
    return {"per_cell": per_cell, "cells": out_cells}


def build_frame(
    *,
    state: str,
    day: int,
    days_total: int,
    summary: Any,
    history: list[Any],
    map: dict[str, Any],
    layers: Any = None,
    census: dict[str, Any] | None = None,
    failed_day: int | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    """One ``sim-update`` frame. ``individuals`` and ``detail`` are always None: the replay builds them for the view it
    shows from ``census`` (:func:`build_census`), present only when given; ``failed_day`` and ``reason`` are present
    only when given, as the Rust ``event`` does."""
    frame: dict[str, Any] = {
        "state": state,
        "day": day,
        "days_total": days_total,
        "summary": summary,
        "history": history,
        "map": map,
        "individuals": None,
        "detail": None,
        "layers": layers,
    }
    if census is not None:
        frame["census"] = census
    if failed_day is not None:
        frame["failed_day"] = failed_day
    if reason is not None:
        frame["reason"] = reason
    return frame


def _finite(value: Any) -> Any:
    """JSON has no NaN or infinity: such numbers become null (as the engine's readings already do)."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite(v) for v in value]
    return value


def _env_int(name: str) -> int | None:
    raw = os.environ.get(name)
    return int(raw) if raw and raw.strip().lstrip("-").isdigit() else None


class RecordingListener:
    """Records the frames of one run of a scenario and writes them to ``out_path`` (see the module docstring).

    One-shot: :meth:`claim` is True the first time it is called and False afterwards, so the harness gives the
    listener to the first engine run only (first variant, first seed). ``cell_m`` is the cell side of the map,
    ``days_total`` the number of days of the run, ``humans`` whether the human layer is read.
    """

    def __init__(self, scenario_id: str, out_path: str | Path, *, cell_m: float, days_total: int, humans: bool,
                 individuals_per_cell: int | None = None) -> None:
        self.scenario_id = scenario_id
        self.out_path = Path(out_path)
        self.cell_m = float(cell_m)
        self.days_total = int(days_total)
        self.humans = bool(humans)
        self.error: str | None = None
        self._publish_log = os.environ.get(PUBLISH_LOG_ENV) or None
        self._fail_on_day = _env_int(FAIL_ON_DAY_ENV)
        env_cap = _env_int(PER_CELL_ENV)
        #: items per kind and per cell kept in each frame's census; 0 records no individuals
        self.per_cell = individuals_per_cell if individuals_per_cell is not None else (
            env_cap if env_cap is not None else INDIVIDUALS_PER_CELL)
        self._swarm_sites: dict[int, dict[str, Any]] | None = None
        self._census: dict[str, Any] | None = None
        self._pool_table: dict[str, Any] | None = None
        self._claimed = False
        self._frames: list[dict[str, Any]] = []
        self._history: list[Any] = []
        self._day = 0
        self._summary: Any = None
        self._map: dict[str, Any] | None = None
        self._layers: Any = None

    def claim(self) -> bool:
        """True the first time, False afterwards."""
        if self._claimed:
            return False
        self._claimed = True
        return True

    def on_start(self, engine: Any) -> None:
        """Frame of day 0: state ``idle``, no history."""
        self._inject_failure(0)
        self._call("on_start", self._start, engine)

    def on_day(self, engine: Any, day: int) -> None:
        """Frame after ``run_until(day)``: ``paused``, or ``finished`` on the last day."""
        self._inject_failure(day)
        self._call("on_day", self._day_done, engine, day)

    def on_failure(self, engine: Any, day: int, reason: str) -> None:
        """Frame of the failed run: the last good summary and map, with ``failed_day`` and ``reason``. The file is
        written here, because a failed run does not reach ``on_end``."""
        self._call("on_failure", self._failed, day, reason)

    def on_end(self, engine: Any = None) -> Path | None:
        """Writes the recording; returns its path, or None when nothing was written (an error, or no frame)."""
        return self._call("on_end", self._write)

    # -- internals -------------------------------------------------------------------------------------------

    def _call(self, action: str, fn: Any, *args: Any) -> Any:
        if self.error is not None:
            return None
        try:
            return fn(*args)
        except Exception as exc:  # the engine run goes on whatever the listener does
            self.error = f"{action}: {type(exc).__name__}: {exc}"
            return None

    def _inject_failure(self, day: int) -> None:
        """The test hook ``MAL_RECORDING_FAIL_ON_DAY=n``: an error from the engine's loop on day ``n``. A hook of day 1 or
        less fires at the start (day 0), before any frame, so the run records none."""
        n = self._fail_on_day
        if n is not None and day == (0 if n <= 1 else n):
            raise RuntimeError(f"injected failure on day {max(n, 1)}")

    def _capture(self, engine: Any) -> None:
        self._summary = engine.read_summary()
        self._map = build_map(engine.grid_shape(), engine.read_density_grid(), self.cell_m)
        self._layers = engine.read_cell_layers(humans=self.humans)
        self._census = self._read_census(engine) if self.per_cell > 0 else None

    def _read_census(self, engine: Any) -> dict[str, Any]:
        """The individuals of the state, as the live path reads them (the state API, whole map)."""
        if self._swarm_sites is None:       # the sites do not move: read once; the occupancy comes from the males
            self._swarm_sites = {int(s["id"]): s for s in engine.read_swarms()}
        pools = engine.read_pools()
        if self._pool_table is None:        # the pools are listed once, at the first frame (pools added later are not)
            self._pool_table = build_pool_table(pools, self.per_cell)
        return build_census(
            mosquitoes=engine.read_mosquitos(),
            people=engine.read_people() if self.humans else [],
            pools=pools,
            pool_table=self._pool_table,
            swarm_sites=self._swarm_sites,
            bites=engine.read_bites(),
            per_cell=self.per_cell)

    def _append(self, state: str, day: int, failed_day: int | None = None, reason: str | None = None) -> None:
        frame = build_frame(
            state=state, day=day, days_total=self.days_total, summary=self._summary,
            history=list(self._history), map=self._map, layers=self._layers, census=self._census,
            failed_day=failed_day, reason=reason)
        self._frames.append(frame)
        if self._publish_log is not None and failed_day is None:
            line = json.dumps(_finite({"day": day, "summary": self._summary, "map": self._map}), separators=(",", ":"))
            with open(self._publish_log, "a", encoding="utf-8") as log:
                log.write(line + "\n")

    def _start(self, engine: Any) -> None:
        self._capture(engine)
        self._day = 0
        self._append("idle", 0)

    def _day_done(self, engine: Any, day: int) -> None:
        self._capture(engine)
        if day >= 1:
            self._history.append(self._summary)
        self._day = day
        self._append("finished" if day >= self.days_total else "paused", day)

    def _failed(self, day: int, reason: str) -> None:
        if self._map is None:   # nothing was captured: there is no state to show, so no frame and no file
            return
        # the state of the last completed day, as the page keeps it (the failed day is only named)
        self._append("failed", self._day, failed_day=day, reason=str(reason))
        self._write()

    def _write(self) -> Path | None:
        if not self._frames:
            return None
        last = len(self._frames) - 1
        frames: list[dict[str, Any]] = []
        for i, frame in enumerate(self._frames):
            if i == last:
                frames.append(frame)
            else:
                frames.append({("history_len" if k == "history" else k): (len(v) if k == "history" else v)
                               for k, v in frame.items()})
        payload: dict[str, Any] = {"id": self.scenario_id, "version": RECORDING_VERSION, "frames": _finite(frames)}
        if self._pool_table is not None:
            payload["pools"] = self._pool_table
        self.out_path.parent.mkdir(parents=True, exist_ok=True)
        self.out_path.write_text(json.dumps(payload, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        return self.out_path
