# SPDX-License-Identifier: MIT
"""Layer 3 of the Scenarios tab acceptance tests V1-V23 (plan mal-ui-escenarios, section 4).

The tests are the acceptance tests OF THE TAB. What the tab lists and runs are the 29 ABM scenarios (E00-E42, with E01A and E01B in place of E01, and without the retired E08, E10, E12 and E17).

Five drivers, one per execution level of the plan:

* ``catalog``: the catalogue built from the sources (``[catalog]``, Python, no app).
* ``replay``: the playback model that implements the read-only ``Backend`` (``[replay]``, TypeScript, pure).
* ``screen``: the Scenarios tab with its search, list, read-only viewer and right sidebar (``[screen]``).
* ``run``: the runner and recorder of one scenario (``[run]``, ``run_scenario.py`` in a subprocess; needs the engine).
* ``app``: the application itself (``[app]``: the Run control, the stored results, the workspace): the real window of
  the container, driven with WebDriver (``real_scenarios_app.py``); the empty SUT elsewhere.

Wiring: the catalogue, the replay and the screen are real where ``real_scenarios.py`` implements them (``empty_world`` /
``real_world``); the runner is real where the engine can run (``real_scenarios.record_available``); the application is real where
the window can be driven (``real_scenarios_app.available``: the container). Any declared operation of the empty SUT raises ``NotImplementedError`` ("empty SUT"), so a test
fails because the behaviour is missing and not because of a misconfiguration. An operation that is not declared in the
driver's operation set is a typo in layer 2, and fails as ``AttributeError`` (not red).

Driver contract (all levels):

* Frames are numbered from 1 (frame 1 is the first recorded state, the last is ``recording_length()``).
* Catalogue entries are dicts with the keys of catalogue.json (``id, title, description, setup, implies, expected,
  closes, today, checks, ...``) plus ``status`` (``passed | failed | not run``), ``reason`` and ``failures``.
* Notices come back as domain keys (``no_match | not_run | None``), never as page strings.
* Every wait takes a bounded timeout and raises ``TimeoutError``; nothing sleeps an unbounded time.
"""
from __future__ import annotations

import atexit
import shutil
from dataclasses import dataclass, field, replace
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"

CATALOG_OPS = (
    "use_sources",      # () -> None: the catalogue is built from the repository's sources (catalog.yaml, the specs, the
                        #     three scenario test modules, read statically)
    "build",            # (results, recorded) -> None: results maps id -> run result (status, reason, failed); recorded
                        #     maps id -> number of frames of its last run. None or {} means no run has happened.
    "ids",              # () -> list[str]: the ids the catalogue lists, duplicates included, in order
    "entry",            # (id) -> dict | None: the catalogue entry with its status, reason and failures
    "shown_strings",    # () -> list[str]: every text the tab would show for each entry (not the checks' names)
)

REPLAY_OPS = (
    "load_recording",       # (frames) -> None: a synthetic recording of `frames` frames, positioned at frame 1, stopped
    "load_run",             # (run) -> None: the recording of a run made by run_scenario, at frame 1, stopped
    "recording_length",     # () -> int
    "seek",                 # (frame) -> None: positions on a frame, stopped
    "seek_last",            # () -> None: positions on the last frame, stopped
    "shown_frame",          # () -> int: the frame the viewer shows
    "shown_log",            # () -> list[int]: the frames shown since the last play(), in order
    "play",                 # () -> None: starts the playback from the shown frame
    "pause",                # () -> None
    "play_until",           # (frame) -> None: plays forward and stops on that frame
    "tick",                 # (n) -> None: advances the playback clock by n ticks
    "wait_until_stopped",   # (timeout=60) -> None: ticks until the playback stops, raises TimeoutError
    "playing",              # () -> bool
    "step_forward",         # () -> None
    "step_back",            # () -> None
    "controls_offered",     # () -> list[str] of play | pause | back | forward
    "view_snapshot",        # () -> dict with keys day, summary, map: what the viewer shows at the shown frame
)

SCREEN_OPS = (
    "open_tab",                     # () -> None: opens the Scenarios tab with no search typed
    "type_search",                  # (text) -> None
    "search_text",                  # () -> str: the text in the search field
    "listed_ids",                   # () -> list[str]: ids of the entries in the list, in list order
    "notice",                       # () -> str | None: domain key: no_match | not_run | None
    "entry_fields",                 # (id) -> dict with keys id, title, description, status
    "simulation_controls_in_list",  # () -> list[str]: simulation controls shown inside the list
    "choose",                       # (id) -> None: opens the viewer on that scenario
    "back_to_list",                 # () -> None
    "viewer_parts",                 # () -> list[str] of map | summary | series | zoom
    "viewer_read_only_report",      # () -> dict[str, bool]: launch_form, left_sidebar, edit_tools, engine_controls,
                                    #     zoom_buttons, precise_zoom (True = offered)
    "viewer_zoom_inputs",           # () -> list[str]: the zoom inputs the viewer offers (wheel, drag)
    "viewer_step",                  # () -> int | None: the frame the viewer shows, None when no playback is offered
    "sidebar_sections",             # () -> list[str]: the sections the right sidebar shows
    "sidebar_info",                 # () -> dict with keys id, title, description, setup, implies, expected, closes,
                                    #     today, status, reason (None when hidden)
    "failed_checks",                # () -> list[dict] with keys name, assertion, observed, expected: the failed checks
    "run_state",                    # () -> dict with keys offered, disabled, running, in_sidebar: the viewer's Run scenario
                                    #     control (in_sidebar True would be a control in the right sidebar)
    "tab_text",                     # () -> str: all the text the tab shows
)

RUN_OPS = (
    "run_scenario",         # (id) -> run handle: runs the scenario once in the engine and records it
    "run_result",           # (run) -> dict: the result the run wrote (status, reason, checks, failed)
    "recorded_frames",      # (run) -> list[dict] with keys day, summary, map: the frames of the recording
    "frame_shape",          # (run) -> list[list[str]]: the keys of each frame of the recording, in order
    "published_frames",     # (run) -> list[dict] with keys day, summary, map: the frames the engine published
    "inject_error_on_day",  # (id, day) -> None: the run stops with an error on that day (a fault hook)
)

APP_OPS = (
    "start_app",            # (workspace: bool) -> None: opens the application, with or without a workspace
    "start_run",            # (id) -> None: starts the Run scenario control of the scenario, without waiting
    "wait_run_end",         # () -> dict: waits for the run in progress; returns {result, frames} of the run
    "fail_next_run",        # (id) -> None: the next run of the scenario fails (a fault hook)
    "stored_result",        # (id) -> dict | None: the result the application keeps for the scenario
    "stored_frames",        # (id) -> int: the frames of the recording the application keeps for the scenario
    "stored_runs",          # (id) -> list[dict]: every result kept for the scenario (one at most, D4)
    "results_snapshot",     # () -> dict: id -> stored result, for every scenario
    "run_progress",         # (id) -> str | None: the progress shown for a scenario, None when it does not run
    "run_control",          # () -> dict with keys shown, disabled: the Run scenario control of the viewer
    "page_notice",          # () -> str | None: the text that says a run needs the workspace, or None
    "play_stored",          # (id) -> list[int]: plays the stored recording through; the frames shown, in order
)


class EmptyScenarioDriver:
    """The empty SUT for one level. Declared operations raise NotImplementedError; undeclared ones are
    rejected as AttributeError, so a misspelt operation in layer 2 is not mistaken for a missing behaviour."""

    def __init__(self, name: str, ops: tuple) -> None:
        self._name, self._ops = name, ops

    def __getattr__(self, op: str):
        if op.startswith("_") or op not in self._ops:
            raise AttributeError(f"{self._name}.{op} is not a declared operation")

        def missing(*args, **kwargs):
            raise NotImplementedError(f"empty SUT: {self._name}.{op} is not implemented")

        return missing


@dataclass
class ScenariosWorld:
    """The world of one acceptance test of the Scenarios tab. ``memo`` holds what the DSL remembers between steps
    (the run record of a Given, a view taken at a frame); the drivers hold the system's own state."""
    catalog: object
    replay: object
    screen: object
    run: object
    app: object
    memo: dict = field(default_factory=dict)


class PartialDriver:
    """The real driver's operations first, the empty SUT for every other operation of the level."""

    def __init__(self, real, empty: EmptyScenarioDriver) -> None:
        self._real, self._empty = real, empty

    def __getattr__(self, op: str):
        if not op.startswith("_") and op in type(self._real).__dict__:
            return getattr(self._real, op)
        return getattr(self._empty, op)


def wire_real_catalog_replay_screen(world: ScenariosWorld) -> ScenariosWorld:
    """The same world with the real catalogue, replay and screen drivers. The screen shares the catalogue and the
    replay of the world: it lists the catalogue's scenarios and loads the recording of the scenario it opens."""
    import real_scenarios

    catalog = real_scenarios.CatalogDriver()
    replay = real_scenarios.ReplayDriver()
    screen = real_scenarios.ScreenDriver(catalog, replay)
    return replace(
        world,
        catalog=PartialDriver(catalog, world.catalog),
        replay=PartialDriver(replay, world.replay),
        screen=PartialDriver(screen, world.screen),
    )


def wire_real_run(world: ScenariosWorld) -> ScenariosWorld:
    """The same world with the real runner: the run driver calls run_scenario.py in a subprocess."""
    import real_scenarios

    return replace(world, run=PartialDriver(real_scenarios.RunDriver(), world.run))


_APP_DRIVERS: list = []   # the application drivers of the worlds made so far in this process


def wire_real_app(world: ScenariosWorld) -> ScenariosWorld:
    """The same world with the real application: the window of the container, through WebDriver. One window is open at a
    time (one tauri-driver port): the application of the previous world is closed here, because the tests do not close
    their world."""
    import real_scenarios_app

    while _APP_DRIVERS:
        _APP_DRIVERS.pop().close()
    app = real_scenarios_app.AppDriver()
    _APP_DRIVERS.append(app)
    return replace(world, app=PartialDriver(app, world.app))


def close_apps() -> None:
    """Closes the application window of the last world (also at the end of the process)."""
    while _APP_DRIVERS:
        _APP_DRIVERS.pop().close()


atexit.register(close_apps)


def real_world() -> ScenariosWorld:
    """The real drivers that can run here. The catalogue, replay and screen need node (the bridges) and the frontend's
    sources. The runner is wired only where the engine can run (see real_scenarios.record_available) and the application
    only where its window can be driven (real_scenarios_app.available); elsewhere they stay the empty SUT, so the tests that
    run a scenario or use the window are red for "empty SUT"."""
    import real_scenarios
    import real_scenarios_app

    world = _empty()
    if real_scenarios.catalog_replay_screen_available():
        world = wire_real_catalog_replay_screen(world)
    if real_scenarios.record_available():
        world = wire_real_run(world)
    if real_scenarios_app.available():
        world = wire_real_app(world)
    return world


def _empty() -> ScenariosWorld:
    return ScenariosWorld(
        catalog=EmptyScenarioDriver("catalog", CATALOG_OPS),
        replay=EmptyScenarioDriver("replay", REPLAY_OPS),
        screen=EmptyScenarioDriver("screen", SCREEN_OPS),
        run=EmptyScenarioDriver("run", RUN_OPS),
        app=EmptyScenarioDriver("app", APP_OPS),
    )


def empty_world() -> ScenariosWorld:
    """The world of one acceptance test: the real drivers that can run here (see real_world), the empty SUT elsewhere."""
    return real_world()
