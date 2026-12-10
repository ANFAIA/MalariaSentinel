"""Layer 3 of the ATDD harness for the ABM state API: protocol drivers.

Plan: docs/plans/in-process/abm-state-api/abm-state-api.md (layer 1 frozen).

`StateApi` is the contract the drivers translate the DSL into. Every operation
here is something the pybind11 binding must offer (P1a/P4). `EmptyStateApi` is
the empty system under test used in the red harness: every operation raises
`NotImplementedError`, so every scenario fails because the behaviour is missing,
never because of a mis-configuration.

When the binding exists, `make_sut()` returns a driver over it instead.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class Rejected(Exception):
    """The API refused an order. `code` is the §7 code; `text` the literal reason."""

    def __init__(self, code: str, text: str = ""):
        super().__init__(f"{code}: {text}")
        self.code = code
        self.text = text


@dataclass
class Reply:
    """Result of an order: optional value, warnings, and batch accounting."""

    value: Any = None
    warnings: list[str] = field(default_factory=list)
    applied: int | None = None
    not_applied: int | None = None
    reason: str | None = None


# Every operation of the contract. The names are the driver's vocabulary; the
# DSL (abm_state_dsl.py) is the only caller.
OPERATIONS: tuple[str, ...] = (
    # engines and run control
    "create_engine", "run_until", "stop_in", "stop_now", "continue_run",
    "launch_held", "release_hold", "completed_days", "is_running", "is_broken",
    "cli_reference",
    # reading
    "read_state", "read_one", "read_cells", "count_by_cell", "read_constant",
    "read_forcing", "read_edit_log", "read_density_grid", "state_dump",
    "debug_view_count", "animation_count", "time_days_loop",
    # control
    "change_constant", "add_entity", "add_batch", "remove_entity", "edit_entity",
    "override_forcing", "replay_edit_log",
    # test inventory
    "constants_inventory",
)


class StateApi:
    """Contract of the layer-3 driver (documentation of the operations)."""

    OPERATIONS = OPERATIONS


class EmptyStateApi(StateApi):
    """Empty SUT: nothing exists yet."""

    def __getattr__(self, name: str):
        if name in OPERATIONS:
            def _missing(*_a, **_k):
                raise NotImplementedError(
                    f"empty SUT: operation '{name}' is not implemented yet"
                )
            return _missing
        raise AttributeError(name)


def make_sut() -> StateApi:
    """Driver factory. P1a replaces this with the pybind11-backed driver."""
    return EmptyStateApi()
