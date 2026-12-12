"""Layer 3 of the ATDD harness for plan abm-handle-unico: the contract of the single access to the
engine, and the empty implementation used while the real driver cannot be imported.

The real driver is `HandleDriver` (unico_handle_driver.py), over the compiled module `mal_abm_state`.
Until it can be imported, `make_sut()` returns `EmptyAccess`: every order raises NotImplementedError.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

REPO = Path(__file__).resolve().parents[3]          # repository root
DEBUG_ROLE = "_transmission_debug.jsonl"      # guarda n_rollouts: differs by design in an ensemble


@dataclass(frozen=True)
class Input:
    """What to run. `kind` is a name of the domain: standard, reference_field, `plain` (the synthetic AOI
    without a scenario), or a scenario id (E00, E07, ...)."""
    kind: str
    seed: int = 1
    days: int = 10
    options: tuple = ()          # (("max_population", 5), ...) kept hashable

    def opt(self, name: str, default: Any = None) -> Any:
        return dict(self.options).get(name, default)


@dataclass
class RunResult:
    exit_code: int
    message: str = ""
    files: dict[str, str] = field(default_factory=dict)      # file name -> content digest
    sidecars: dict[str, dict] = field(default_factory=dict)  # file name -> parsed sidecar
    output_dir: str = ""
    days_completed: int | None = None
    final_state: tuple | None = None       # state read at the end of a whole run (S2)
    rollout_data: dict[int, dict[str, str]] = field(default_factory=dict)   # rollout k (1-based) -> role -> digest of its data


@dataclass
class Edit:
    accepted: bool
    code: str | None = None


@dataclass
class Until:
    reached: bool
    day: int


class AbmAccess(ABC):
    """The single access to the engine, as the scenarios see it.

    Notes for whoever writes the real driver:
    * `run_command(name, args)`: name is `abm`, `validate-detections` or `validate-cases`. Keys for `abm`:
      `aoi`, `days`, `seed`, `manifest_missing` (name of a manifest field to leave out).
    * `timeout_s`, `clock_seconds_per_day` and `failing_rollout` of `run_abm` are test seams (a fake clock
      and an injected failure), not production options.
    * `edit_constant` changes only that engine: two engines in one process do not see each other's edits.
    * `module_importable` must be checked in a clean process, not in the process of pytest.
    * `compile_engine(missing)`: `missing` simulates the lack of `pybind11` or of Python 3.12.
    """

    # -- whole runs (what `malariasim abm` does) ------------------------------------------
    @abstractmethod
    def run_abm(self, inp: Input, rollouts: int = 1, timeout_s: float | None = None,
                clock_seconds_per_day: float | None = None,
                failing_rollout: int | None = None) -> RunResult: ...

    @abstractmethod
    def run_command(self, name: str, args: dict[str, Any]) -> RunResult: ...

    # -- one engine, driven day by day -------------------------------------------------------
    @abstractmethod
    def open_engine(self, inp: Input) -> str: ...
    @abstractmethod
    def advance_to(self, engine: str, day: int) -> int: ...
    @abstractmethod
    def advance_until(self, engine: str, condition: Callable[[str], bool], max_days: int) -> Until: ...
    @abstractmethod
    def completed_days(self, engine: str) -> int: ...
    @abstractmethod
    def read_state(self, engine: str) -> tuple: ...
    @abstractmethod
    def count_adults(self, engine: str) -> int: ...
    @abstractmethod
    def read_constant(self, engine: str, path: str) -> Any: ...
    @abstractmethod
    def edit_constant(self, engine: str, path: str, value: Any) -> Edit: ...
    @abstractmethod
    def write_outputs(self, engine: str) -> RunResult: ...
    @abstractmethod
    def close(self, engine: str) -> None: ...

    # -- environment ---------------------------------------------------------------------------
    @abstractmethod
    def compile_engine(self, missing: str | None) -> RunResult: ...
    @abstractmethod
    def module_importable(self) -> bool: ...
    @abstractmethod
    def release_all(self) -> None: ...


class EmptyAccess(AbmAccess):
    """Nothing is implemented. Every order says so."""

    def _no(self, what: str):
        raise NotImplementedError(f"EmptyAccess.{what}: the single access is not implemented yet")

    def run_abm(self, inp, rollouts=1, timeout_s=None, clock_seconds_per_day=None, failing_rollout=None): self._no("run_abm")
    def run_command(self, name, args): self._no("run_command")
    def open_engine(self, inp): self._no("open_engine")
    def advance_to(self, engine, day): self._no("advance_to")
    def advance_until(self, engine, condition, max_days): self._no("advance_until")
    def completed_days(self, engine): self._no("completed_days")
    def read_state(self, engine): self._no("read_state")
    def count_adults(self, engine): self._no("count_adults")
    def read_constant(self, engine, path): self._no("read_constant")
    def edit_constant(self, engine, path, value): self._no("edit_constant")
    def write_outputs(self, engine): self._no("write_outputs")
    def close(self, engine): self._no("close")
    def compile_engine(self, missing): self._no("compile_engine")
    def module_importable(self): self._no("module_importable")
    def release_all(self): return None


def make_sut() -> AbmAccess:
    """The real driver when it can be imported; the empty one otherwise."""
    try:
        from unico_handle_driver import HandleDriver
    except ModuleNotFoundError as e:
        if e.name != "unico_handle_driver":
            raise                                        # a real failure of the driver is not hidden
        return EmptyAccess()
    return HandleDriver()
