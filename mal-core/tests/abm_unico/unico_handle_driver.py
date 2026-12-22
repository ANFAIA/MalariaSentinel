"""Layer 3 of the ATDD harness for plan abm-handle-unico (sections 3, 5 and 8): the driver of the
single access to the engine, over the compiled module `mal_abm_state`.

Implemented: the engines day by day (open_engine ... release_all), the whole runs (run_abm,
run_command for `abm`, write_outputs), the environment (compile_engine,
module_importable).
Still NotImplementedError: the validate-* commands of run_command (no scenario covers them).

Where the engines and runs come from:
* `reference_field`: the spec of the reference field of the API tests (`BindingStateApi._reference_spec`,
  160 adults, 10 people, 2 pools, on the fixtures of `abm/tests/fixtures`) through `create_engine_cli` with an inline `world`.
* `standard` (E00), `transmission` (E09), `pools` (E20, variant n32), scenario ids (E07, ...): the
  production wrapper (`run_abm_from_manifest`) builds the run; its flags are captured without running
  the binary, and the same config opens the engine with `create_engine_cli(config)`. `plain` is the AOI
  without a scenario.
* Every run works on a COPY of the synthetic AOI in a temporary directory (as the runs of the reference generator did); the
  scenario is declared in that copy only. The real `data/` is never written.
"""
from __future__ import annotations

import hashlib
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
MONTH = 1                                  # the month of the runs (a 365-day run must start in January)
POOL_VARIANT = "n32"                       # the E20 variant used by the runs
KIND_SCENARIO = {"standard": "E00", "transmission": "E09", "pools": "E20"}
MANIFEST_FIELD_KEY = {"hosts": "host_static"}   # manifest field named by a test -> dataset key

# Codes the binding puts in front of its RuntimeError message ("CODE: text").
_EDIT_CODES = {"NOT_FOUND", "READ_ONLY", "WRONG_TYPE", "NOT_IMPLEMENTED", "CONSTANT_NOT_DELETABLE"}
SIDECAR_KEYS = ("n_rollouts", "rollout_index", "seed")   # compact sidecar form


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


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rollout_data(files: dict[str, str], aoi: str, seed: int, n_rollouts: int) -> dict[str, dict[str, str]]:
    """Digest of each rollout's data files (every non-JSON file), keyed by rollout number (1-based, as a string)
    and then by role.

    Rollout k (1-based) of an ensemble writes its files with the index token ``_seed<k-1>`` (4 digits) inserted
    after the base stem ``<aoi>_abm_seed<seed>``, either right after it (``..._seed0000.tif``) or after a
    component (``..._transmission_seed0000.tif``). The role is the file name with that token removed. A
    single-rollout run has no token, and its roles line up with the ensemble's. Every data file must belong
    to exactly one rollout.
    """
    base = f"{aoi}_abm_seed{seed:04d}"
    data = {n: d for n, d in files.items() if not n.endswith(".json")}
    out: dict[str, dict[str, str]] = {}
    owner: dict[str, int] = {}
    for k in range(1, n_rollouts + 1):
        token = "" if n_rollouts == 1 else f"_seed{k - 1:04d}"
        roles: dict[str, str] = {}
        for n, d in data.items():
            if not n.startswith(base):
                continue
            rest = n[len(base):]
            if n_rollouts == 1:
                if re.search(r"_seed\d{4}", rest):
                    continue
                role = rest
            else:
                if rest.count(token) != 1 or re.search(r"_seed\d{4}", rest.replace(token, "", 1)):
                    continue
                role = rest.replace(token, "", 1)
            roles[role] = d
            owner[n] = owner.get(n, 0) + 1
        out[str(k)] = roles
    bad = sorted(n for n in data if owner.get(n, 0) != 1)
    if bad:
        raise RuntimeError(f"data files not owned by exactly one rollout: {bad}")
    return out


def _digests(out: Path) -> dict[str, str]:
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
        # compact form: a JSON that is not an object has none of the keys, so it is {}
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


def _captured_config(run_kwargs: dict[str, Any]) -> dict[str, Any]:
    """The config dict the wrapper gives the engine, captured without running anything."""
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
        raise RuntimeError("el wrapper no pasó los flags por run_in_process: no hay config que capturar")
    return W.clean_flags(captured)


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

        Returns the scenario's config_overrides."""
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
        return {"config_overrides": spec.get("config_overrides")}

    def _run_kwargs(self, inp: Input, rollouts: int, data_root: Path, out: Path, sid: str | None) -> dict[str, Any]:
        """The arguments of run_abm_from_manifest for a run of the harness."""
        from mal_core.abm.tests.scenarios import harness
        kw: dict[str, Any] = dict(
            aoi=AOI, data_root=data_root, year=YEAR, month=MONTH, days=inp.days, seed=inp.seed,
            n_rollouts=rollouts, output_dir=out, bbox=harness.AOI_BBOX, scenario=sid,
            enable_transmission=True, debug=bool(inp.opt("debug", False)))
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
        api = BindingStateApi(m, FIXTURES)
        spec = api._reference_spec(inp.seed, inp.days)
        return m.create_engine_cli(api._world_config(spec)), None

    def _scenario_engine(self, inp: Input, tmp: Path):
        """Engine of a scenario (or of the plain AOI) on a private copy of the AOI, and its output folder."""
        from mal_core.abm.tests.scenarios import harness
        sid = self._scenario_id(inp)
        data_root, out = self._copy_aoi(tmp)
        extra = self._prepare_scenario(inp, sid, data_root) if sid is not None else {"config_overrides": None}
        kw = self._run_kwargs(inp, 1, data_root, out, sid)
        consts_dir = tmp / "consts"
        with harness._constants_for(False, consts_dir), \
                harness._spec_constants(extra["config_overrides"], consts_dir / (sid or "plain")):
            config = _captured_config(kw)
            return self._module().create_engine_cli(config), out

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
        from mal_core.abm.tests.scenarios import harness

        if inp.opt("constants") is not None:
            raise NotImplementedError("HandleDriver.run_abm: constantes en una ejecución completa no están pedidas")
        tmp = Path(tempfile.mkdtemp(prefix="abm_unico_run_"))
        self._run_dirs.append(tmp)
        data_root, out = self._copy_aoi(tmp)
        sid = self._scenario_id(inp)
        try:
            extra = self._prepare_scenario(inp, sid, data_root) if sid is not None else {"config_overrides": None}
        except (ValueError, RuntimeError) as e:
            return RunResult(exit_code=1, message=str(e), output_dir=str(out))
        kw = self._run_kwargs(inp, rollouts, data_root, out, sid)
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
        """The state read at the end of a complete run: the engine of the same config, run to the end.
        Built in a folder of its own, so no output of the run is touched."""
        from mal_core.abm.tests.scenarios import harness
        probe = {**kw, "output_dir": tmp / "probe_out", "timeout": None, "clock": None}
        (tmp / "probe_out").mkdir(exist_ok=True)
        consts_dir = tmp / "probe_consts"
        with harness._constants_for(False, consts_dir), \
                harness._spec_constants(None, consts_dir / "plain"):
            e = self._module().create_engine_cli(_captured_config(probe))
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
