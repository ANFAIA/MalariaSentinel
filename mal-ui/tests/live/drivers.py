# SPDX-License-Identifier: MIT
"""Layer 3: protocol drivers of the live-simulation scenarios (plan abm-en-directo, section 4).

Three drivers, one per execution level of the plan:

* ``HostDriver``: the engine without any interface (C ABI / Rust test), level ``[host]``.
* ``UiDriver``: the real application through ``tauri-driver`` (WebDriver) in the Linux
  container, level ``[UI]``. It reads the page only through the published contract: ARIA
  roles and labels plus ``data-*`` attributes (decision D3 = b).
* ``ViewDriver``: pure view logic (zoom, clipping), unit-level, level ``[vista]``.

Red harness: every driver is an ``EmptyDriver``. Any operation raises ``NotImplementedError``
("empty SUT"), so a scenario fails because the behaviour is missing, not because of a
misconfiguration. The green loop replaces the empty drivers with the real ones, one scenario
at a time, without touching layers 1 and 2.

Driver contract (all levels):

* Reasons are returned in domain words ("population limit exceeded", "people cannot be removed",
  "the day has passed", "a simulation is already active", "position outside the cell"); the
  driver translates engine codes. The DSL and the tests never see a code.
* Every ``wait_until_*`` takes a ``timeout`` (default 60 s) and raises ``TimeoutError``; never sleeps
  an unbounded time. ``observe_updates(n)`` samples on each published update, not on a timer.
* Simulation states: ``idle | running | pausing | paused | finished | failed``.
* ``summary()`` carries ``day``, the day it describes.
* ``changes()`` returns entries ``{day, kind, target, value}``: for a constant, ``value`` is the new value;
  for an addition, ``value`` is the number of individuals added in that one action.

The operations each driver must offer are listed in ``HOST_OPS``, ``UI_OPS`` and ``VIEW_OPS``:
that list is the interface the DSL (layer 2) depends on, and nothing else.
"""
from __future__ import annotations

HOST_OPS = (
    "run_previous_route",        # (options) -> Series: the engine as used before the change
    "run_embedded",              # (options) -> Series: the engine embedded in the application
    "run_batch",                 # (options) -> Series: `malariasim abm` with the options
    "adults_by_cell_at",         # (options, day) -> {(row, col): n}: reference run
    "limit_that_breaks_on_day",  # (options, day) -> int: raises if the population does not grow on that day
    "start_simulation",          # (situation, day) -> handle; situation in running|idle|paused
    "close_application",         # (handle) -> seconds
    "application_processes_alive",  # () -> int
    "region_size",               # (region) -> (rows, cols)
    "population_at",             # (options, day) -> int: mosquitoes after that day, reference run
)

UI_OPS = (
    "restart_application", "launch", "options_shown", "simulation_exists",
    "state", "day", "days_total", "continue_", "pause", "wait_until_day_beyond",
    "wait_until_state", "summary", "series", "map_cells", "map_sum", "map_label_day",
    "scale_label", "view_cells", "view_mode", "zoom_on", "move_view", "zoom_out",
    "listed", "open_individual", "find_cell_with_mosquitoes", "find_cell_without_mosquitoes",
    "find_cell_with_person", "set_constant", "add", "begin_add", "placement_limited_to",
    "edit", "remove", "changes", "tools_offered", "tools_offered_with_state", "error_shown", "reason",
    "population_snapshot", "observe_updates", "message_names", "failed_day",
    "completed_days", "no_mosquitoes_notice", "hold_for", "region_size",
    "adults_by_cell", "no_days_notice", "series_shown",
    # data preparation (plan mal-ui-datos, section 4): the data screen and the fake malariasim
    "workspace_fixture", "scratch_folder", "forget_workspace", "set_job_mode", "open_data_screen",
    "open_simulation_screen", "set_workspace", "workspace_state", "workspace_path", "workspace_asked", "workspace_debug",
    "prepare_data", "download_data", "ingest_data", "stop_data_job", "wait_data_job_state",
    "commands_received", "data_alert", "log_lines_with_arrival", "job_processes_alive", "failed_step",
    "downloaded_files_kept", "actions_offered", "simulation_text_mentions",
    # the embedded Python of the application (plan mal-ui-datos, DA14-DA16): chosen before the application starts
    "use_embedded_python", "data_job_state",
    # the scale givens (Grupo J, dsl_escala): the pool's area through its controls
    "edit_pool_area",
)

VIEW_OPS = ("set_grid", "zoom_on", "move_view", "zoom_out", "cells_held", "mode")


class EmptyDriver:
    """The empty SUT: every declared operation is missing. A name that is not declared in the
    driver's operation list is a typo in layer 2 or in a test, and fails as AttributeError (not red)."""

    def __init__(self, name: str, ops: tuple) -> None:
        self._name, self._ops = name, ops

    def __getattr__(self, op: str):
        if op.startswith("_") or op not in self._ops:
            raise AttributeError(f"{self._name}.{op} is not a declared operation")

        def missing(*args, **kwargs):
            raise NotImplementedError(f"empty SUT: {self._name}.{op}")

        return missing


class Sut:
    """The three drivers a scenario can use."""

    def __init__(self, host, ui, view) -> None:
        self.host, self.ui, self.view = host, ui, view


def empty_sut() -> Sut:
    return Sut(EmptyDriver("host", HOST_OPS), EmptyDriver("ui", UI_OPS), EmptyDriver("view", VIEW_OPS))
