"""Layer 3 of the ATDD harness for plan abm-handle-unico: the contract of the single access
to the engine, an empty implementation (red phase) and the parts that do not depend on the
engine (frozen reference, repository scanner).

The real driver (`HandleDriver`, over the `mal_abm_state` module) is written in the green
loop. Until then `make_sut()` returns `EmptyAccess`: every order raises NotImplementedError,
so every scenario that needs the engine fails for the right reason (behaviour missing).
"""
from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

REPO = Path(__file__).resolve().parents[3]          # repository root
HERE = Path(__file__).resolve().parent
REFERENCE_JSON = HERE / "reference_hashes.json"
REFERENCE_DIR = REPO / "data" / "migration-reference"
SYNTHETIC_AOI_SLUG = "accra-synth-10x10"
DEBUG_ROLE = "_transmission_debug.jsonl"      # guarda n_rollouts: differs by design in an ensemble


@dataclass(frozen=True)
class Input:
    """What to run. `kind` is a name of the domain: standard, pools, transmission,
    reference_field, or a scenario id (E00, E07, ...)."""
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
      `aoi`, `days`, `seed`, `manifest_missing` (name of a manifest field to leave out). For the two
      `validate-*` commands the only key is `fixture`: the name of the small input saved in phase 0.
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
    def read_bites(self, run: RunResult) -> list: ...
    @abstractmethod
    def read_bites_clean_process(self, run: RunResult) -> list: ...
    @abstractmethod
    def scenario_verdicts(self, ids: tuple[str, ...]) -> dict[str, str]: ...
    @abstractmethod
    def compile_engine(self, missing: str | None) -> RunResult: ...
    @abstractmethod
    def module_importable(self) -> bool: ...
    @abstractmethod
    def load_module_and_pyarrow(self) -> None:
        """Make sure the engine module and pyarrow are both loaded in this process (S10)."""
    @abstractmethod
    def release_all(self) -> None: ...


class EmptyAccess(AbmAccess):
    """Red phase: nothing is implemented. Every order says so."""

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
    def read_bites(self, run): self._no("read_bites")
    def read_bites_clean_process(self, run): self._no("read_bites_clean_process")
    def scenario_verdicts(self, ids): self._no("scenario_verdicts")
    def compile_engine(self, missing): self._no("compile_engine")
    def module_importable(self): self._no("module_importable")
    def load_module_and_pyarrow(self): self._no("load_module_and_pyarrow")
    def release_all(self): return None


def make_sut() -> AbmAccess:
    """The real driver once it exists; the empty one while the harness is red."""
    try:
        from unico_handle_driver import HandleDriver      # written in the green loop
    except ModuleNotFoundError as e:
        if e.name != "unico_handle_driver":
            raise                                        # a real failure of the driver is not hidden
        return EmptyAccess()
    return HandleDriver()


# -- frozen reference (generated once with the old command line, deleted at the end) ------------

class ReferenceMissing(AssertionError):
    pass


class FrozenCliReference:
    """Digests of the files the old command line wrote, plus the scenario verdicts of phase 0."""

    def __init__(self, path: Path = REFERENCE_JSON):
        self.path = path

    def _load(self) -> dict:
        if not self.path.exists():
            raise ReferenceMissing(
                "referencia ausente, ejecuta el generador de la fase 0 (reference_hashes.json)")
        return json.loads(self.path.read_text(encoding="utf-8"))

    def files(self, name: str) -> dict[str, str]:
        data = self._load()
        if name not in data.get("runs", {}):
            raise ReferenceMissing(f"referencia ausente: {name}")
        return data["runs"][name]["files"]

    def sidecars(self, name: str) -> dict[str, dict]:
        return self._load()["runs"][name].get("sidecars", {})

    def rollout_data(self, name: str) -> dict[str, dict[str, str]]:
        """Frozen per-rollout data digests of an ensemble entry (keys: rollout number as a string)."""
        data = self._load()
        if name not in data.get("runs", {}) or "rollout_data" not in data["runs"][name]:
            raise ReferenceMissing(f"referencia sin rollout_data: {name}")
        return data["runs"][name]["rollout_data"]

    def solo_data(self, seed: int) -> dict[str, str]:
        """Data digests (role -> digest) of the frozen single-rollout run of `seed` (`solo_seed<seed>`).

        The role is the file name after the base stem `<aoi>_abm_seed<seed>`; JSON files are left out.
        """
        base = f"{SYNTHETIC_AOI_SLUG}_abm_seed{seed:04d}"
        files = self.files(f"solo_seed{seed}")
        roles = {}
        for n, d in files.items():
            if n.endswith(".json"):
                continue
            if not n.startswith(base):
                raise AssertionError(f"solo_seed{seed}: data file {n} does not belong to seed {seed}")
            roles[n[len(base):]] = d
        return roles

    def verdicts(self) -> dict[str, str]:
        return self._load()["verdicts"]


# -- repository scanner (S13a, S13b): pure file search, no engine ----------------------------------

SCAN_SCOPE = ("mal-core/src", "tools", "mal-execution", ".github")
TEXT_SUFFIXES = {".py", ".cpp", ".cc", ".hpp", ".h", ".txt", ".sh", ".yml", ".yaml", ".toml", ".cmake", ".md"}
SKIP_DIRS = {"build", ".venv", "__pycache__", "node_modules", ".git"}


def scan_repo(patterns: dict[str, str], only_files: dict[str, tuple[str, ...]] | None = None,
              scope: tuple[str, ...] = SCAN_SCOPE) -> dict[str, list[str]]:
    """Return {label: [file:line, ...]} for every pattern (regex) that matches in the scope.

    `only_files[label]` limits a pattern to files whose path ends with one of the given
    suffixes. The tests of this plan (tests/abm_unico) are outside the scope.
    """
    found: dict[str, list[str]] = {k: [] for k in patterns}
    rx = {k: re.compile(v) for k, v in patterns.items()}
    for top in scope:
        base = REPO / top
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or any(part in SKIP_DIRS for part in path.parts):
                continue
            if path.suffix not in TEXT_SUFFIXES and path.name != "CMakeLists.txt":
                continue
            rel = path.relative_to(REPO).as_posix()
            try:
                lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
            except OSError:
                continue
            for label, r in rx.items():
                if only_files and label in only_files and not rel.endswith(only_files[label]):
                    continue
                for i, line in enumerate(lines, 1):
                    if r.search(line):
                        found[label].append(f"{rel}:{i}")
    return found


def find_files(name: str, scope: tuple[str, ...] = SCAN_SCOPE) -> list[str]:
    out = []
    for top in scope:
        base = REPO / top
        if base.exists():
            out += [p.relative_to(REPO).as_posix() for p in base.rglob(name)
                    if not any(part in SKIP_DIRS for part in p.parts)]
    return out


def scan_second_path() -> dict[str, list[str]]:
    """S13a: what is left of the second path (binary, `via_api`, `observe`, route switch, child Python,
    wrapper used by the harness, binary used by the runner)."""
    return scan_repo(
        {"exe": r"add_executable\(\s*mal_abm_fast\b",
         "via_api": r"\bvia_api\b",
         "observe": r"(--observe|\"observe\"|'observe'|\bobserve\s*[:=])",
         "route": r"MAL_SCENARIO_ROUTE",
         "child_python": r"sys\.executable",
         "harness_wrapper": r"(run_abm_from_manifest|import\s+.*wrapper|from\s+\S*wrapper\s+import)",
         "runner_binary": r"CppAbmWrapper"},
        only_files={"child_python": ("abm/wrapper.py",),
                    "harness_wrapper": ("scenarios/harness.py",),
                    "runner_binary": ("abm/runner.py",)})


def scan_hook() -> dict[str, list[str]]:
    """S13b: what is left of the hook and of the command-line entry point."""
    found = scan_repo({"RunHook": r"\bRunHook\b", "CliHook": r"\bCliHook\b", "run_cli": r"\bint\s+run_cli\s*\("})
    found["main.cpp"] = find_files("main.cpp")
    return found
