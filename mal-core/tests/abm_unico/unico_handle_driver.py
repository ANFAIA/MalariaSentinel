"""Layer 3 of the ATDD harness for plan abm-handle-unico (sections 3, 5 and 8): the driver of ONE engine
driven day by day, over the compiled module `mal_abm_state`.

Covered here: open_engine, advance_to, advance_until, completed_days, read_state, count_adults,
read_constant, edit_constant, close, release_all. The whole-run orders (run_abm, run_command,
write_outputs) and the environment orders (read_bites*, scenario_verdicts, compile_engine,
module_importable, load_module_and_pyarrow) are phases 1 and 3 and stay NotImplementedError.

Where the engines come from:
* `reference_field`: the spec of the reference field of the API tests (`BindingStateApi._reference_spec`,
  160 adults, 10 people, 2 pools, on the fixtures of `abm/tests/fixtures`) through `create_engine(spec)`.
* `standard` (scenario E00), `transmission` (scenario E09) and scenario ids (E07, ...): the command line
  the production wrapper would build for that run (`run_abm_from_manifest`), captured without executing
  the binary, and opened with `create_engine_cli(argv)`, as `_run_through_state_api` does.
  The AOI is COPIED to a temporary directory per engine (as gen_reference does); the scenario is declared
  in that copy only. The real `data/` is never written. The temporary directory is removed on close().
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

from unico_drivers import REPO, AbmAccess, Edit, Input, Until

HERE = Path(__file__).resolve().parent
FIXTURES = REPO / "mal-core" / "src" / "mal_core" / "abm" / "tests" / "fixtures"
BUILD_DIR = REPO / "mal-core" / "src" / "mal_core" / "abm" / "build" / "src"
SYNTHETIC_AOI = REPO / "runs" / "synthetic" / "accra-synth-10x10"   # the copy source (never written)
AOI = "accra-synth-10x10"
KIND_SCENARIO = {"standard": "E00", "transmission": "E09"}

# Codes the binding puts in front of its RuntimeError message ("CODE: text").
_EDIT_CODES = {"NOT_FOUND", "READ_ONLY", "WRONG_TYPE", "NOT_IMPLEMENTED", "CONSTANT_NOT_DELETABLE"}


def _later(name: str):
    def _no(self, *_a, **_k):
        raise NotImplementedError(f"HandleDriver.{name}: fase 1/3 (ejecuciones completas y entorno)")
    _no.__name__ = name
    return _no


class HandleDriver(AbmAccess):
    def __init__(self) -> None:
        self._m = None                       # the module, loaded on first use
        self._engines: dict[str, Any] = {}   # name -> mal_abm_state.Engine
        self._tmp: dict[str, Path] = {}      # name -> temporary directory of its AOI copy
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
        return m.create_engine(spec)

    def _scenario_engine(self, inp: Input, tmp: Path):
        """Engine of a scenario (or of the standard input = E00) on a private copy of the AOI.

        Mirrors gen_reference._run_scenario and harness._run_engine_once: the scenario file the engine
        reads is written in the copy, the scenario is declared in the copy's manifest, and the command
        line comes from the production wrapper (captured, not executed)."""
        from mal_core.abm.tests.scenarios import harness
        from mal_core.abm.wrapper import run_abm_from_manifest
        import mal_core.abm.wrapper as W

        sid = KIND_SCENARIO.get(inp.kind, inp.kind)
        data_root = tmp / "data"
        aoi_dir = data_root / AOI
        shutil.copytree(SYNTHETIC_AOI, aoi_dir)
        out = tmp / "out"
        out.mkdir()
        consts_dir = tmp / "consts"

        spec = harness.load_spec(sid)
        chosen = [eng for label, eng in harness.expand_variants(spec) if label is None]
        if len(chosen) != 1:
            raise RuntimeError(f"{sid}: el escenario tiene variantes; el driver necesita una sin variante")
        eng = {**chosen[0], "seed": inp.seed, "days": inp.days}
        if isinstance(eng.get("rain_series_mm"), list) and len(eng["rain_series_mm"]) > inp.days:
            eng["rain_series_mm"] = eng["rain_series_mm"][:inp.days]
        run_spec = harness._engine_spec(eng, legacy=False)
        (aoi_dir / "scenarios" / f"{sid}.json").write_text(json.dumps(run_spec, indent=2))
        harness._declare(aoi_dir, sid, data_root)              # declares the scenario in the copy only

        captured: dict[str, Any] = {}

        def _capture(self_, _timeout=None, via_api=False, observe=None, **flags):
            captured.update(flags)
            return {"stdout": "", "stderr": "", "returncode": 0}

        kwargs: dict[str, Any] = {}
        if inp.opt("max_population") is not None:
            kwargs["max_population"] = inp.opt("max_population")
        original = W.CppAbmWrapper.run
        W.CppAbmWrapper.run = _capture
        try:
            with harness._constants_for(False, consts_dir), \
                    harness._spec_constants(spec.get("config_overrides"), consts_dir / sid):
                run_abm_from_manifest(
                    aoi=AOI, data_root=data_root, year=2024, bbox=harness.AOI_BBOX, month=6,
                    days=inp.days, seed=inp.seed, scenario=sid, output_dir=out,
                    enable_transmission=True, debug=False, via_api=True, observe=None, **kwargs)
        finally:
            W.CppAbmWrapper.run = original
        argv: list[str] = []
        for name, value in captured.items():
            if value is None:
                continue
            flag = f"--{name.replace('_', '-')}"
            if isinstance(value, bool):
                if value:
                    argv.append(flag)
            else:
                argv += [flag, str(value)]
        with harness._constants_for(False, consts_dir), \
                harness._spec_constants(spec.get("config_overrides"), consts_dir / sid):
            return self._module().create_engine_cli(argv)

    def open_engine(self, inp: Input) -> str:
        name = self._new_name()
        if inp.kind == "reference_field":
            e = self._reference_engine(inp)
        else:
            tmp = Path(tempfile.mkdtemp(prefix="abm_unico_drv_"))
            self._tmp[name] = tmp
            try:
                e = self._scenario_engine(inp, tmp)
            except BaseException:
                shutil.rmtree(tmp, ignore_errors=True)
                del self._tmp[name]
                raise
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
        tmp = self._tmp.pop(name, None)
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)

    def close(self, engine: str) -> None:
        self._drop(engine)

    def release_all(self) -> None:
        for name in list(self._engines) + [n for n in self._tmp if n not in self._engines]:
            self._drop(name)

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
        rows = []
        for m in self._eng(engine).read_mosquitos():
            rows.append((m["id"], m["sex"], m["pos_x_m"], m["pos_y_m"], m["gonotrophic_state"],
                         m["age_days"], m["infection_state"], m.get("inseminated")))
        return tuple(sorted(rows, key=lambda r: r[0]))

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

    # -- fase 1/3 -----------------------------------------------------------------------------
    run_abm = _later("run_abm")
    run_command = _later("run_command")
    write_outputs = _later("write_outputs")
    read_bites = _later("read_bites")
    read_bites_clean_process = _later("read_bites_clean_process")
    scenario_verdicts = _later("scenario_verdicts")
    compile_engine = _later("compile_engine")
    module_importable = _later("module_importable")
    load_module_and_pyarrow = _later("load_module_and_pyarrow")
