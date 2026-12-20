# SPDX-License-Identifier: MIT
"""Layer 3 skeleton of the scenarios of the Scenarios tab (plan mal-ui-escenarios, section 4).

Four drivers, one per execution level of the plan:

* ``catalog``: the catalogue extractor (``[catalog]``, Python, no app).
* ``replay``: the playback model that implements the read-only ``Backend`` (``[replay]``, TypeScript pure).
* ``screen``: the Scenarios tab with its search, list, read-only viewer and right sidebar (``[screen]``).
* ``record``: the runner and recorder of a scenario (``[record]``, runs in the container).

Wiring: the catalogue, the replay and the screen are real where ``real_scenarios.py`` implements them (``empty_world`` /
``real_world``); the runner, and every operation not yet implemented, are the empty SUT. Any declared
operation of the empty SUT raises
``NotImplementedError`` ("empty SUT"), so a scenario fails because the behaviour is missing and not
because of a misconfiguration. An operation that is not declared in the driver's operation set is a
typo in layer 2, and fails as ``AttributeError`` (not red).

Driver contract (all levels):

* Steps are numbered from 1 (step 1 is the first recorded state, the last is ``recording_length()``).
* Entries are dicts with keys ``id, title, description, text, steps, status, reason``. ``steps`` is a
  list of ``(keyword, text)`` tuples in order; ``status`` is ``passed | failed | not run``.
* Notices and reasons come back as domain keys or domain words, never as engine codes or page strings.
* Every wait takes a bounded timeout and raises ``TimeoutError``; nothing sleeps an unbounded time.
"""
from __future__ import annotations

import shutil
from dataclasses import dataclass, field, replace
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"

CATALOG_OPS = (
    "use_test_files",   # (dirs) -> None: the test folders the catalogue reads (statically, never imported)
    "build",            # (record) -> None: builds the catalogue; record None means no test-run record
    "ids",              # () -> list[str]: the ids the catalogue lists, duplicates included
    "entry",            # (id) -> dict | None
)

REPLAY_OPS = (
    "load_recording",       # (steps) -> None: a recording of `steps` steps, positioned at step 1, stopped
    "load_run",             # (run) -> None: the recording made by record.run_scenario(...)
    "recording_length",     # () -> int
    "seek",                 # (step) -> None: positions on a step, stopped
    "seek_last",            # () -> None: positions on the last step, stopped
    "shown_step",           # () -> int
    "shown_log",            # () -> list[int]: the steps shown since the last play(), in order
    "play",                 # () -> None: starts the playback from the shown step
    "pause",                # () -> None
    "play_until",           # (step) -> None: plays forward and stops on that step
    "tick",                 # (n) -> None: advances the playback clock by n ticks
    "wait_until_stopped",   # (timeout=60) -> None: ticks until the playback stops, raises TimeoutError
    "playing",              # () -> bool
    "step_forward",         # () -> None
    "step_back",            # () -> None
    "controls_offered",     # () -> set[str] of play | pause | back | forward
    "view_snapshot",        # () -> dict with keys day, summary, map: what the viewer shows at the shown step
)

SCREEN_OPS = (
    "open_tab",                    # () -> None: opens the Scenarios tab with no search typed
    "type_search",                 # (text) -> None
    "search_text",                 # () -> str: the text in the search field
    "listed_ids",                  # () -> list[str]: ids of the entries in the list, in list order
    "notice",                      # () -> str | None: domain key: no_match | no_recording | None
    "entry_fields",                # (id) -> dict with keys id, title, description, status
    "simulation_controls_in_list", # () -> list[str]: simulation controls shown inside the list
    "choose",                      # (id) -> None: opens the viewer on that scenario
    "back_to_list",                # () -> None
    "viewer_parts",                # () -> set[str] of map | summary | series | zoom
    "viewer_read_only_report",     # () -> dict[str, bool]: launch_form, left_sidebar, edit_tools, engine_controls (True = offered)
    "viewer_step",                 # () -> int | None: the step the viewer shows
    "sidebar_sections",            # () -> list[str]: the sections the right sidebar shows
    "sidebar_info",                # () -> dict with keys id, title, text, steps, status, reason
)

RECORD_OPS = (
    "run_scenario",      # (id) -> run handle: runs the scenario and records what the application published
    "published_states",  # (run) -> list[dict] with keys day, summary, map: one per state published
    "recorded_steps",    # (run) -> list[dict] with keys day, summary, map: the recording's steps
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
    """The world of one scenario of the Scenarios tab. ``memo`` holds what the DSL remembers between steps
    (the run record of a Given, a view taken at a step); the drivers hold the system's own state."""
    catalog: object
    replay: object
    screen: object
    record: object
    memo: dict = field(default_factory=dict)


class PartialDriver:
    """The real driver's operations first, the empty SUT for every other operation of the level."""

    def __init__(self, real, empty: EmptyScenarioDriver) -> None:
        self._real, self._empty = real, empty

    def __getattr__(self, op: str):
        if not op.startswith("_") and op in type(self._real).__dict__:
            return getattr(self._real, op)
        return getattr(self._empty, op)


def wire_real_catalog_replay(world: ScenariosWorld) -> ScenariosWorld:
    """The same world with the real catalogue, replay and screen drivers; the runner (record) stays the empty SUT.

    The screen shares the catalogue and the replay of the world: it lists the catalogue's scenarios and loads the
    recording of the scenario it opens into the replay."""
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


def _real_catalog_replay_available() -> bool:
    """The catalogue, the replay and the screen need node (the bridges) and the frontend's sources."""
    return (shutil.which("node") is not None and (FRONTEND / "tools" / "replay_rpc.ts").is_file()
            and (FRONTEND / "tools" / "screen_rpc.ts").is_file())


def wire_real_record(world: ScenariosWorld) -> ScenariosWorld:
    """The same world with the real runner and recorder: the record driver runs the scenario in a subprocess."""
    import real_scenarios

    return replace(world, record=PartialDriver(real_scenarios.RecordDriver(), world.record))


def real_world() -> ScenariosWorld:
    """The real drivers that can run here. The catalogue, replay and screen need node. The runner (record) is wired
    only where the application can run (the container, or MAL_UI_RECORD_SCENARIOS=1); on the host it stays the empty
    SUT, so V17-V18 are red for "empty SUT"."""
    import real_scenarios

    world = _empty()
    if _real_catalog_replay_available():
        world = wire_real_catalog_replay(world)
    if real_scenarios.record_available():
        world = wire_real_record(world)
    return world


def _empty() -> ScenariosWorld:
    return ScenariosWorld(
        catalog=EmptyScenarioDriver("catalog", CATALOG_OPS),
        replay=EmptyScenarioDriver("replay", REPLAY_OPS),
        screen=EmptyScenarioDriver("screen", SCREEN_OPS),
        record=EmptyScenarioDriver("record", RECORD_OPS),
    )


def empty_world() -> ScenariosWorld:
    """The world of one scenario: the real drivers that can run here (see real_world), the empty SUT elsewhere."""
    return real_world()
