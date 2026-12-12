"""Layer 3 of the ATDD harness for plan abm-handle-unico (sections 3, 5 and 8): the driver of the
single access to the engine, over the compiled module `mal_abm_state`.

Implemented: the engines day by day (open_engine ... release_all), the whole runs (run_abm,
run_command for `abm`, write_outputs), the environment (read_bites*, compile_engine,
module_importable, load_module_and_pyarrow).
Still NotImplementedError: scenario_verdicts (fase 2) and the validate-* commands of run_command
(S6b, pending a decision of the author).

Where the engines and runs come from:
* `reference_field`: the spec of the reference field of the API tests (`BindingStateApi._reference_spec`,
  160 adults, 10 people, 2 pools, on the fixtures of `abm/tests/fixtures`) through `create_engine(spec)`.
* `standard` (E00), `transmission` (E09), `pools` (E20, variant n32), scenario ids (E07, ...): the
  production wrapper (`run_abm_from_manifest`) builds the run; its flags are captured without running
  the binary, and the same argv opens the engine with `create_engine_cli(argv)`. `plain` is the AOI
  without a scenario.
* Every run works on a COPY of the synthetic AOI in a temporary directory (as gen_reference does); the
  scenario is declared in that copy only. The real `data/` is never written.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

from unico_drivers import REPO, AbmAccess, Edit, Input, RunResult, Until

HERE = Path(__file__).resolve().parent
FIXTURES = REPO / "mal-core" / "src" / "mal_core" / "abm" / "tests" / "fixtures"
BUILD_DIR = REPO / "mal-core" / "src" / "mal_core" / "abm" / "build" / "src"
SRC_DIR = REPO / "mal-core" / "src"
SYNTHETIC_AOI = REPO / "runs" / "synthetic" / "accra-synth-10x10"   # the copy source (never written)
AOI = "accra-synth-10x10"
YEAR = 2024
MONTH = 6                                  # the month of the reference runs (gen_reference)
POOL_VARIANT = "n32"                       # the E20 variant of the reference (gen_reference)
KIND_SCENARIO = {"standard": "E00", "transmission": "E09", "pools": "E20"}
MANIFEST_FIELD_KEY = {"hosts": "host_static"}   # manifest field named by a test -> dataset key

# Codes the binding puts in front of its RuntimeError message ("CODE: text").
_EDIT_CODES = {"NOT_FOUND", "READ_ONLY", "WRONG_TYPE", "NOT_IMPLEMENTED", "CONSTANT_NOT_DELETABLE"}
SIDECAR_KEYS = ("n_rollouts", "rollout_index", "seed")   # compact sidecar form (gen_reference)


def _later(name: str, why: str):
    def _no(self, *_a, **_k):
        raise NotImplementedError(f"HandleDriver.{name}: {why}")
    _no.__name__ = name
    return _no


def _state_of(engine_obj) -> tuple:
    """The state of an engine as a tuple sorted by id: the fields the scenarios compare."""
    rows = []
    for m in engine_obj.read_mosquitos():
        rows.append((m["id"], m["sex"], m["pos_x_m"], m["pos_y_m"], m["gonotrophic_state"],
                     m["age_days"], m["infection_state"], m.get("inseminated")))
    return tuple(sorted(rows, key=lambda r: r[0]))


def _digests(out: Path) -> dict[str, str]:
    from gen_reference import _sha256
    if not out.is_dir():
        return {}
    return {p.name: _sha256(p) for p in sorted(out.iterdir()) if p.is_file()}


def _sidecars(out: Path, files: dict[str, str]) -> dict[str, dict]:
    res: dict[str, dict] = {}
    for name in files:
        if not name.endswith(".json"):
            continue
        try:
            data = json.loads((out / name).read_text())
        except (OSError, ValueError):
            continue
        # as gen_reference._compact: a JSON that is not an object has none of the keys, so it is {}
        res[name] = {k: data[k] for k in SIDECAR_KEYS if isinstance(data, dict) and k in data}
    return res


def _days_from_files(files: dict[str, str]) -> int | None:
    days = [int(m.group(1)) for n in files if (m := re.search(r"_day(\d{3})\.tif$", n))]
    return max(days) if days else None


class _FakeClock:
    """Returns `t`, then advances it by `step`. The wrapper reads the clock once at the start and once
    per completed day, so the elapsed time grows by `step` for each completed day."""

    def __init__(self, step: float) -> None:
        self.t = 0.0
        self.step = step

    def __call__(self) -> float:
        value = self.t
        self.t += self.step
        return value


@contextmanager
def _inject_failure(rollout: int | None) -> Iterator[None]:
    """Make rollout `rollout` (1-based) fail in the wrapper's process launcher."""
    if rollout is None:
        yield
        return
    import mal_core.abm.wrapper as W
    if not hasattr(W, "_launch_rollout"):
        raise RuntimeError("mal_core.abm.wrapper no tiene _launch_rollout: no se puede inyectar el fallo")
    original = W._launch_rollout

    def failing(*args, **kwargs):
        index = args[0] if args else kwargs["index"]          # 0-based in the wrapper
        if index == rollout - 1:
            return {"returncode": 1, "stdout": "", "stderr": f"rollout {rollout}: fallo inyectado"}
        return original(*args, **kwargs)

    W._launch_rollout = failing
    try:
        yield
    finally:
        W._launch_rollout = original


def _captured_argv(run_kwargs: dict[str, Any]) -> list[str]:
    """The command-line arguments the wrapper gives the engine, captured without running anything."""
    import mal_core.abm.wrapper as W
    captured: dict[str, Any] = {}

    def _capture(flags, *_a, **_k):
        captured.update(flags)
        return {"stdout": "", "stderr": "", "returncode": 0}

    original = W.run_in_process
    W.run_in_process = _capture
    try:
        W.run_abm_from_manifest(**run_kwargs)
    finally:
        W.run_in_process = original
    if not captured:
        raise RuntimeError("el wrapper no pasó los flags por run_in_process: no hay argv que capturar")
    return W.argv_from_flags(captured)


class HandleDriver(AbmAccess):
    def __init__(self) -> None:
        self._m = None                       # the module, loaded on first use
        self._engines: dict[str, Any] = {}   # name -> mal_abm_state.Engine
        self._tmp: dict[str, Path] = {}      # name -> temporary directory of its AOI copy
        self._out: dict[str, Path] = {}      # name -> output directory of its engine
        self._run_dirs: list[Path] = []      # temporary directories of whole runs (until release_all)
        self._seq = 0

    # -- module -------------------------------------------------------------------------------
    def _module(self):
        if self._m is None:
            import importlib
            for d in (os.environ.get("MAL_ABM_STATE_DIR"), str(BUILD_DIR)):
                if d and d not in sys.path and Path(d).is_dir():
                    sys.path.insert(0, d)
            try:
                self._m = importlib.import_module("mal_abm_state")
            except ImportError as e:
                raise RuntimeError(
                    f"mal_abm_state no importable ({e}); compílalo o define MAL_ABM_STATE_DIR") from e
        return self._m

    def _eng(self, engine: str):
        return self._engines[engine]

    # -- scenario copy (shared by engines and whole runs) --------------------------------------
    @staticmethod
    def _scenario_id(inp: Input) -> str | None:
        if inp.kind == "plain":
            return None
        return KIND_SCENARIO.get(inp.kind, inp.kind)

    @staticmethod
    def _copy_aoi(tmp: Path) -> tuple[Path, Path]:
        data_root = tmp / "data"
        shutil.copytree(SYNTHETIC_AOI, data_root / AOI)
        out = tmp / "out"
        out.mkdir()
        return data_root, out

    @staticmethod
    def _prepare_scenario(inp: Input, sid: str, data_root: Path) -> dict[str, Any]:
        """Write the scenario file of `sid` in the copy and declare it in the copy's manifest.

        Returns the scenario's config_overrides and the observation list its pool expectations need."""
        from mal_core.abm.tests.scenarios import harness

        spec = harness.load_spec(sid)
        wanted = POOL_VARIANT if sid == "E20" else None
        chosen = [eng for label, eng in harness.expand_variants(spec) if label == wanted]
        if len(chosen) != 1:
            raise RuntimeError(f"{sid}: no hay exactamente una variante {wanted!r}")
        eng = {**chosen[0], "seed": inp.seed, "days": inp.days}
        if isinstance(eng.get("rain_series_mm"), list) and len(eng["rain_series_mm"]) > inp.days:
            eng["rain_series_mm"] = eng["rain_series_mm"][:inp.days]
        run_spec = harness._engine_spec(eng, legacy=False)
        aoi_dir = data_root / AOI
        (aoi_dir / "scenarios").mkdir(parents=True, exist_ok=True)
        (aoi_dir / "scenarios" / f"{sid}.json").write_text(json.dumps(run_spec, indent=2))
        harness._declare(aoi_dir, sid, data_root)            # declared in the copy only
        observe = (["emergence"] if any(e.get("kind") == "emergence_at_pool"
                                        for e in run_spec.get("expectations", [])) else None)
        return {"config_overrides": spec.get("config_overrides"), "observe": observe}

    def _run_kwargs(self, inp: Input, rollouts: int, data_root: Path, out: Path, sid: str | None,
                    observe: list[str] | None) -> dict[str, Any]:
        """The arguments of run_abm_from_manifest of the reference runs (gen_reference)."""
        from mal_core.abm.tests.scenarios import harness
        kw: dict[str, Any] = dict(
            aoi=AOI, data_root=data_root, year=YEAR, month=MONTH, days=inp.days, seed=inp.seed,
            n_rollouts=rollouts, output_dir=out, bbox=harness.AOI_BBOX, scenario=sid,
            enable_transmission=True, debug=bool(inp.opt("debug", False)), observe=observe)
        if inp.opt("max_population") is not None:
            kw["max_population"] = inp.opt("max_population")
        return kw

    # -- engines ------------------------------------------------------------------------------
    def _new_name(self) -> str:
        self._seq += 1
        return f"engine{self._seq}"

    def _reference_engine(self, inp: Input):
        api_dir = str(HERE.parent / "abm_state_api")
        if api_dir not in sys.path:
            sys.path.insert(0, api_dir)
        from abm_state_drivers import BindingStateApi     # the reference spec of the API tests
        m = self._module()
        spec = BindingStateApi(m, FIXTURES)._reference_spec(inp.seed, inp.days)
        return m.create_engine(spec), None

    def _scenario_engine(self, inp: Input, tmp: Path):
        """Engine of a scenario (or of the plain AOI) on a private copy of the AOI, and its output folder."""
        from mal_core.abm.tests.scenarios import harness
        sid = self._scenario_id(inp)
        data_root, out = self._copy_aoi(tmp)
        extra = self._prepare_scenario(inp, sid, data_root) if sid is not None else {
            "config_overrides": None, "observe": None}
        kw = self._run_kwargs(inp, 1, data_root, out, sid, extra["observe"])
        consts_dir = tmp / "consts"
        with harness._constants_for(False, consts_dir), \
                harness._spec_constants(extra["config_overrides"], consts_dir / (sid or "plain")):
            argv = _captured_argv(kw)
            return self._module().create_engine_cli(argv), out

    def open_engine(self, inp: Input) -> str:
        name = self._new_name()
        if inp.kind == "reference_field":
            e, out = self._reference_engine(inp)
        else:
            tmp = Path(tempfile.mkdtemp(prefix="abm_unico_drv_"))
            self._tmp[name] = tmp
            try:
                e, out = self._scenario_engine(inp, tmp)
            except BaseException:
                shutil.rmtree(tmp, ignore_errors=True)
                del self._tmp[name]
                raise
        if out is not None:
            self._out[name] = out
        self._engines[name] = e
        for path, value in inp.opt("constants", ()):
            edit = self.edit_constant(name, path, value)
            if not edit.accepted:
                raise RuntimeError(f"la constante {path} se rechazó antes del día 1: {edit.code}")
        return name

    def _drop(self, name: str) -> None:
        e = self._engines.pop(name, None)
        if e is not None:
            e.release_all()
        self._out.pop(name, None)
        tmp = self._tmp.pop(name, None)
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)

    def close(self, engine: str) -> None:
        self._drop(engine)

    def release_all(self) -> None:
        for name in list(self._engines) + [n for n in self._tmp if n not in self._engines]:
            self._drop(name)
        for d in self._run_dirs:
            shutil.rmtree(d, ignore_errors=True)
        self._run_dirs = []

    # -- whole runs (what `malariasim abm` does) -------------------------------------------------
    def run_abm(self, inp: Input, rollouts: int = 1, timeout_s: float | None = None,
                clock_seconds_per_day: float | None = None,
                failing_rollout: int | None = None) -> RunResult:
        import mal_core.abm.wrapper as W
        from gen_reference import _rollout_data
        from mal_core.abm.tests.scenarios import harness

        if inp.opt("constants") is not None:
            raise NotImplementedError("HandleDriver.run_abm: constantes en una ejecución completa no están pedidas")
        tmp = Path(tempfile.mkdtemp(prefix="abm_unico_run_"))
        self._run_dirs.append(tmp)
        data_root, out = self._copy_aoi(tmp)
        sid = self._scenario_id(inp)
        try:
            extra = self._prepare_scenario(inp, sid, data_root) if sid is not None else {
                "config_overrides": None, "observe": None}
        except (ValueError, RuntimeError) as e:
            return RunResult(exit_code=1, message=str(e), output_dir=str(out))
        kw = self._run_kwargs(inp, rollouts, data_root, out, sid, extra["observe"])
        if timeout_s is not None:
            kw["timeout"] = timeout_s
        if clock_seconds_per_day is not None:
            kw["clock"] = _FakeClock(clock_seconds_per_day)

        consts_dir = tmp / "consts"
        with harness._constants_for(False, consts_dir), \
                harness._spec_constants(extra["config_overrides"], consts_dir / (sid or "plain")):
            try:
                with _inject_failure(failing_rollout):
                    result = W.run_abm_from_manifest(**kw)
            except (ValueError, FileNotFoundError, RuntimeError) as e:
                return RunResult(exit_code=1, message=str(e), output_dir=str(out))
            rc = int(result.get("returncode", 0) or 0)
            files = _digests(out)
            final_state = None
            if rc == 0 and rollouts == 1 and failing_rollout is None:
                final_state = self._final_state(kw, inp.days, tmp)

        rollout_data = {int(k): v for k, v in _rollout_data(files, AOI, inp.seed, rollouts).items()}
        message = result.get("stderr", "") or ""
        if rc == 124:
            m = re.search(r"(\d+) días completados", message)
            days_done = int(m.group(1)) if m else None
        else:
            days_done = _days_from_files(files)
        return RunResult(exit_code=rc, message=message, files=files, sidecars=_sidecars(out, files),
                         output_dir=str(out), days_completed=days_done, final_state=final_state,
                         rollout_data=rollout_data)

    def _final_state(self, kw: dict[str, Any], days: int, tmp: Path) -> tuple:
        """The state read at the end of a complete run: the engine of the same argv, run to the end.
        Built in a folder of its own, so no output of the run is touched."""
        from mal_core.abm.tests.scenarios import harness
        probe = {**kw, "output_dir": tmp / "probe_out", "timeout": None, "clock": None}
        (tmp / "probe_out").mkdir(exist_ok=True)
        consts_dir = tmp / "probe_consts"
        with harness._constants_for(False, consts_dir), \
                harness._spec_constants(None, consts_dir / "plain"):
            e = self._module().create_engine_cli(_captured_argv(probe))
            try:
                for d in range(1, days + 1):
                    e.run_until(d)
                return _state_of(e)
            finally:
                e.release_all()

    def run_command(self, name: str, args: dict[str, Any]) -> RunResult:
        from typer.testing import CliRunner
        from mal_core.abm.tests.scenarios import harness
        from mal_core.cli import app

        if name in ("validate-detections", "validate-cases"):
            raise NotImplementedError(f"HandleDriver.run_command('{name}'): S6b pendiente de decisión del autor")
        if name != "abm":
            raise ValueError(f"orden desconocida: {name}")

        aoi = args["aoi"]
        tmp = Path(tempfile.mkdtemp(prefix="abm_unico_cmd_"))
        self._run_dirs.append(tmp)
        data_root = tmp / "data"
        data_root.mkdir()
        out = tmp / "out"
        out.mkdir()
        consts_dir = tmp / "consts"
        sid = None
        overrides = None
        argv = ["abm", "--aoi", aoi, "--days", str(args["days"]), "--seed", str(args.get("seed", 1)),
                "--year", str(YEAR), "--month", str(MONTH), "--data-root", str(data_root),
                "--output-dir", str(out), "--enable-transmission"]
        if aoi == AOI:
            shutil.copytree(SYNTHETIC_AOI, data_root / AOI)
            sid = args.get("scenario", KIND_SCENARIO["standard"])      # the standard input is E00
            overrides = self._prepare_scenario(
                Input("standard", int(args.get("seed", 1)), int(args["days"])), sid, data_root)["config_overrides"]
            missing = args.get("manifest_missing")
            if missing:
                manifest_path = data_root / AOI / "manifest.json"
                manifest = json.loads(manifest_path.read_text())
                manifest["datasets"].pop(MANIFEST_FIELD_KEY.get(missing, missing), None)
                manifest_path.write_text(json.dumps(manifest, indent=2))
            argv += ["--bbox", harness.AOI_BBOX, "--scenario", sid]

        with harness._constants_for(False, consts_dir), \
                harness._spec_constants(overrides, consts_dir / (sid or "plain")):
            res = CliRunner().invoke(app, argv)
        message = res.output or ""
        if res.exception is not None and not isinstance(res.exception, SystemExit):
            message += f"\n{res.exception!r}"
        files = _digests(out)
        return RunResult(exit_code=res.exit_code, message=message, files=files,
                         sidecars=_sidecars(out, files), output_dir=str(out),
                         days_completed=_days_from_files(files))

    def write_outputs(self, engine: str) -> RunResult:
        """Write the outputs of the engine. As the wrapper does (`engine = None` after writing), the run
        ends here: the handle is released so that its files (the debug log included) are complete."""
        out = self._out.get(engine)
        if out is None:
            return RunResult(exit_code=1, message="este motor no tiene carpeta de salida (reference_field)")
        e = self._engines.pop(engine)
        try:
            e.write_outputs()
        except RuntimeError as err:
            e.release_all()
            del e
            return RunResult(exit_code=1, message=str(err), output_dir=str(out))
        e.release_all()
        del e                                   # the last reference: the handle closes the run here
        files = _digests(out)
        return RunResult(exit_code=0, files=files, sidecars=_sidecars(out, files), output_dir=str(out))

    # -- day by day ---------------------------------------------------------------------------
    def advance_to(self, engine: str, day: int) -> int:
        return int(self._eng(engine).run_until(day))

    def advance_until(self, engine: str, condition: Callable[[str], bool], max_days: int) -> Until:
        """Advance one day at a time; stop on the first day (checked after each day, day 0 included)
        where `condition(engine)` holds, or when `max_days` is completed."""
        if condition(engine):
            return Until(True, self.completed_days(engine))
        while self.completed_days(engine) < max_days:
            day = self.advance_to(engine, self.completed_days(engine) + 1)
            if condition(engine):
                return Until(True, day)
        return Until(False, self.completed_days(engine))

    def completed_days(self, engine: str) -> int:
        return int(self._eng(engine).completed_days())

    def read_state(self, engine: str) -> tuple:
        return _state_of(self._eng(engine))

    def count_adults(self, engine: str) -> int:
        return len(self._eng(engine).read_mosquitos())

    def read_constant(self, engine: str, path: str) -> Any:
        for c in self._eng(engine).read_constants():
            if c["path"] == path:
                return c["value"]
        raise KeyError(path)

    def edit_constant(self, engine: str, path: str, value: Any) -> Edit:
        try:
            self._eng(engine).change_constant(path, value)
        except RuntimeError as e:
            code = str(e).split(":", 1)[0].strip()
            if code in _EDIT_CODES:
                return Edit(accepted=False, code=code)
            raise
        return Edit(accepted=True, code=None)

    # -- environment ---------------------------------------------------------------------------
    def read_bites(self, run: RunResult) -> list:
        """The bite rows of the run's Parquet files, read in a clean child process (decision 2 of the plan:
        in this process the module's Arrow and pyarrow clash, ArrowKeyError)."""
        from mal_core.abm.clean_parquet import read_parquet_clean
        rows: list = []
        for p in sorted(Path(run.output_dir).glob("*bites*.parquet")):
            rows += read_parquet_clean(p)
        return rows

    def read_bites_clean_process(self, run: RunResult) -> list:
        from mal_core.abm.clean_parquet import read_parquet_clean
        rows: list = []
        for p in sorted(Path(run.output_dir).glob("*bites*.parquet")):
            rows += read_parquet_clean(p)
        return rows

    def scenario_verdicts(self, ids: tuple[str, ...]) -> dict[str, str]:
        """The verdict of each scenario id, by the route of the Handle (the harness runs the scenarios
        directly on `mal_abm_state`). The scenario suites run in a temporary copy of the tree, with the
        same suites, copies and classification as `gen_reference.verdicts` (imported, not copied): the
        outcome of each test is counted for the scenario it covers, and `_verdict` decides."""
        import gen_reference as g                 # tests/abm_unico: the reference generator (read-only use)

        module_dir = next((d for d in (BUILD_DIR.parent.parent / "bin", BUILD_DIR)
                           if d.is_dir() and any(d.glob("mal_abm_state*"))), BUILD_DIR)
        with tempfile.TemporaryDirectory(prefix="abm_unico_verdicts_") as tmp:
            dest = Path(tmp) / "tree"
            for rel in g.COPY_TREES:
                shutil.copytree(g.REPO / rel, dest / rel, ignore=g.COPY_IGNORE)
            shutil.copytree(g.REPO / "data" / "accra-coastal-test",
                            dest / "data" / "accra-coastal-test", ignore=g.COPY_IGNORE)
            junit = Path(tmp) / "junit.xml"
            env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "MAL_ABM_STATE_DIR": str(module_dir),
                   "PYTHONPATH": os.pathsep.join([str(dest / "mal-core" / "src"),
                                                  str(dest / "mal-commonlib" / "src")])}
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", *g.VERDICT_SUITES, "-p", "no:cacheprovider", "-q",
                 "-o", "junit_family=xunit2", f"--junitxml={junit}"],
                cwd=dest, env=env, capture_output=True, text=True)
            if not junit.exists():
                raise RuntimeError(f"pytest no produjo informe JUnit; cola de stderr:\n{proc.stderr[-1500:]}")
            outcomes = g._outcomes(junit)
        covered: dict[str, set[str]] = {sid: set() for sid in ids}
        for name, outcome in outcomes:
            sid = g._scenario_of(name)
            if sid in covered:
                covered[sid].add(outcome)
        verdicts: dict[str, str] = {}
        for sid in ids:
            if sid not in g.catalog_ids():        # not in the catalogue (E23, E29-E39): no verdict, as in the reference
                continue
            spec = json.loads((g.REPO / g.SCENARIOS_REL / f"{sid}.json").read_text())
            verdicts[sid] = g._verdict(covered[sid], spec.get("mode"))
        return verdicts

    def compile_engine(self, missing: str | None) -> RunResult:
        from mal_core.abm.compile import check_state_module_prerequisites, compile_abm
        if missing is not None:
            # the vocabulary of the scenarios ("python") is the one of the module ("python3.12")
            module_name = {"pybind11": "pybind11", "python": "python3.12"}[missing]
            ok, message = compile_abm(simulate_missing=module_name)  # stops at the prerequisite check
            return RunResult(exit_code=0 if ok else 1, message=message)
        problem = check_state_module_prerequisites()
        if problem:
            return RunResult(exit_code=1, message=problem)
        if not self.module_importable():
            return RunResult(exit_code=1, message="mal_abm_state no importable en un proceso limpio")
        return RunResult(exit_code=0)

    def module_importable(self) -> bool:
        """Import the module in a clean interpreter (-I: no environment, no current directory)."""
        code = (f"import sys; sys.path.insert(0, {str(SRC_DIR)!r}); "
                "from mal_core.abm.state_module import import_state_module; import_state_module()")
        proc = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=False)
        return proc.returncode == 0

    def load_module_and_pyarrow(self) -> None:
        self._module()
        import pyarrow.parquet  # noqa: F401
