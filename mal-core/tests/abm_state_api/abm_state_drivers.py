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

    def __init__(self, code: str, text: str = "", detail: str = ""):
        super().__init__(f"{code}: {text}")
        self.code = code
        self.text = text
        self.detail = detail          # the reason the engine gave, when it gave one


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
    "launch_held", "release_hold", "wait_idle", "release_all", "completed_days", "is_running",
    "is_broken", "cli_outputs_vs_api", "consumer_output",
    # reading
    "read_state", "read_one", "read_cells", "count_by_cell", "read_constant",
    "read_forcing", "read_edit_log", "read_density_grid", "state_dump",
    "debug_view_count", "animation_count",
    # control
    "change_constant", "add_entity", "add_batch", "remove_entity", "edit_entity",
    "override_forcing", "replay_edit_log",
    # test inventory
    "constants_inventory",
)


class StateApi:
    """Contract of the layer-3 driver (documentation of the operations).

    Conventions every driver must honour:
    - `read_state` returns {"completed_days": int, "items": [...], "mark": str|None}.
    - Every entity read carries "cell" (derived by the API from its position); persons
      also carry "home_cell", "home_x_m", "home_y_m"; mosquitos "swarm_status",
      "swarm_site_id"; pools "wet" and "area_m2"; stats "people_by_state",
      "people_bitten", "immatures_total".
    - Orders raise `Rejected(code, text)`; batches return `Reply(applied, not_applied, reason)`.
    - `launch_held(engine, day, until=None)` starts the run in another thread and holds it
      inside `day` (so the engine is really running) until `release_hold`.
    - `debug_view_count(engine, what)` counts per consumer; `consumer_output(consumer, seed, via)`
      returns the full output of "animation" or "debug_view" via "legacy" or "state_api".
    """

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


def _load_binding():
    """Import the compiled pybind11 module (built under abm/build/src) if it exists."""
    import importlib
    import os
    import sys
    from pathlib import Path

    here = Path(__file__).resolve()
    abm = here.parents[2] / "src" / "mal_core" / "abm"
    for d in (os.environ.get("MAL_ABM_STATE_DIR"), str(abm / "build" / "src")):
        if d and d not in sys.path and Path(d).is_dir():
            sys.path.insert(0, d)
    try:
        return importlib.import_module("mal_abm_state"), abm / "tests" / "fixtures"
    except ImportError:
        return None, None


class BindingStateApi(EmptyStateApi):
    """Driver over the pybind11 binding. Operations not built yet stay red
    (they inherit the empty SUT's NotImplementedError)."""

    # Reference field: tiny 8 x 8 environment of 1 km cells, 2 pools, 20 adults, 10 people.
    _BBOX = [0.0, 0.0, 0.0719, 0.0719]

    def __init__(self, module, fixtures):
        self._m, self._fx = module, fixtures
        self._engines: dict[str, Any] = {}

    def _env_with_temperature(self, t):
        """Copy of the reference environment with a constant air temperature (fixed-temperature fields)."""
        import shutil
        import tempfile
        from pathlib import Path

        out = Path(tempfile.gettempdir()) / f"abm_state_api_env_{t:g}C.nc"
        if not out.exists():
            import netCDF4

            tmp = out.with_suffix(".tmp.nc")
            shutil.copy(self._fx / "tiny_env.nc", tmp)
            with netCDF4.Dataset(tmp, "r+") as ds:
                ds.variables["air_temp_c"][:] = t
            tmp.replace(out)
        return str(out)

    def _wind_field(self, u: float, v: float) -> str:
        """A uniform wind field over the reference grid (u100/v100 as the GRIB/NetCDF files of the
        command line), 6-hourly from 2024-01-01 for 400 days, cached per (u, v)."""
        import tempfile
        from pathlib import Path

        out = Path(tempfile.gettempdir()) / f"abm_state_api_wind_{u:g}_{v:g}.nc"
        if not out.exists():
            import netCDF4
            import numpy as np

            tmp = out.with_suffix(".tmp.nc")
            lat = np.round(np.arange(0.12, -0.0601, -0.01), 4)       # north first, as the GRIB files
            lon = np.round(np.arange(-0.06, 0.1301, 0.01), 4)
            nt = 4 * 400
            with netCDF4.Dataset(tmp, "w") as ds:
                ds.createDimension("valid_time", nt)
                ds.createDimension("latitude", len(lat))
                ds.createDimension("longitude", len(lon))
                t = ds.createVariable("valid_time", "i8", ("valid_time",))
                t.units = "seconds since 1970-01-01 00:00:00"
                t.calendar = "proleptic_gregorian"
                t[:] = 1704067200 + 21600 * np.arange(nt)
                ds.createVariable("latitude", "f8", ("latitude",))[:] = lat
                ds.createVariable("longitude", "f8", ("longitude",))[:] = lon
                for name, val in (("u100", u), ("v100", v)):
                    var = ds.createVariable(name, "f4", ("valid_time", "latitude", "longitude"))
                    var.units = "m s**-1"
                    var[:] = np.full((nt, len(lat), len(lon)), val, dtype="f4")
            tmp.replace(out)
        return str(out)

    def _spec(self, profile: str, seed: int, days: int) -> dict:
        if profile not in ("reference", "load", "empty", "wide"):
            raise NotImplementedError(f"empty SUT: operation 'create_engine({profile})' is not implemented yet")
        spec = self._reference_spec(seed, days)
        if profile == "load":
            # Larger load on the same 8 x 8 map, kept inside x 0.4-5.6 km, y 1.2-6.4 km so that
            # some cells stay empty.
            spec["adults"] = [{"x": 400.0 + (i * 137) % 5200, "y": 1200.0 + (i * 211) % 5200,
                               "sex": "female" if i % 2 else "male", "inseminated": bool(i % 2),
                               "state": "GRAVID" if i % 6 == 1 else "HOST_SEEKING"} for i in range(400)]
            spec["people"] = [{"x": 450.0 + (i * 173) % 5100, "y": 1250.0 + (i * 229) % 5100} for i in range(60)]
            spec["pools"] = [{"x": 1500.0 + 900.0 * k, "y": 2000.0 + 700.0 * k} for k in range(5)]
            spec["aquatic"] = [{"stage": "larva", "instar": 2, "count": 50, "pool": k} for k in range(5)]
            spec["swarm_sites"] = [{"x": 1800.0 + 800.0 * k, "y": 2600.0 + 600.0 * k, "capacity": 60} for k in range(4)]
        if profile == "empty":
            spec["adults"], spec["aquatic"] = [], []
        if profile == "wide":
            # The Ghana field: 551 x 779 cells of 1 km, real climate; nothing seeded but two pools.
            spec.update(env_path=self._wide_env(), bbox=[-3.5, 4.5, 1.5, 11.5], resolution_m=1000,
                        adults=[], aquatic=[], people=[], swarm_sites=[],
                        pools=[{"x": 100500.0, "y": 400500.0}, {"x": 300500.0, "y": 500500.0},
                               {"x": 4500.0, "y": 775500.0, "xi": 0.6}, {"x": 4800.0, "y": 775200.0, "xi": 0.6}],
                        z_fixed=None)   # the last two sit in cell (3, 4)
        return spec

    def _wide_env(self):
        """Synthetic environment on the Ghana grid (551 x 779 cells of 1 km): constant climate, a
        few days. Only the geometry matters to the scenarios that use the wide field."""
        import tempfile
        from pathlib import Path

        out = Path(tempfile.gettempdir()) / "abm_state_api_env_wide_ghana_v2.nc"
        if not out.exists():
            import netCDF4
            import numpy as np

            tmp = out.with_suffix(".tmp.nc")
            nt, h, w = 95, 779, 551
            with netCDF4.Dataset(tmp, "w") as ds:
                ds.setncatts({"Conventions": "CF-1.8", "title": "synthetic wide field on the Ghana grid",
                              "aoi_slug": "ghana", "scale": "regional", "contract_version": "3.0"})
                ds.createDimension("time", nt); ds.createDimension("y", h); ds.createDimension("x", w)
                t = ds.createVariable("time", "i8", ("time",)); t.units = "days since 2024-01-01 00:00:00"
                t.calendar = "proleptic_gregorian"; t[:] = np.arange(nt)
                ds.createVariable("y", "i8", ("y",))[:] = np.arange(h)
                ds.createVariable("x", "i8", ("x",))[:] = np.arange(w)
                for name, val in (("rainfall", 0.0), ("air_temp_c", 26.0), ("salinity_ppt", 0.0)):
                    v = ds.createVariable(name, "f4", ("time", "y", "x"), zlib=True, fill_value=-9999.0)
                    v[:] = np.full((nt, h, w), val, dtype="f4")
                for name in ("jrc_persistent", "lc_built", "lc_wetland", "lc_open_plus_water", "lc_crop"):
                    v = ds.createVariable(name, "f4", ("y", "x"), zlib=True, fill_value=-9999.0)
                    v[:] = np.zeros((h, w), dtype="f4")
            tmp.replace(out)
        return str(out)

    @staticmethod
    def _base_adults() -> list:
        return [{"x": 1500.0 + 300.0 * (i % 20), "y": 2000.0 + 200.0 * (i % 20),
                 "sex": "female" if i % 2 else "male", "inseminated": bool(i % 2),
                 "state": ("GRAVID", "BLOOD_FED", "RESTING", "HOST_SEEKING", "EGG_MATURING", "BLOOD_FED")[(i // 2) % 6]}
                for i in range(60)]

    @staticmethod
    def _laying_wave() -> list:
        """100 inseminated females around the two pools in staggered stages of the gonotrophic cycle,
        so that some lay eggs on day 3 and some on day 5 (egg cohorts and pool visits exist then)."""
        import math

        pools = [(2400.0, 2800.0), (3200.0, 3400.0)]
        states = ["GRAVID", "BLOOD_FED", "EGG_MATURING", "GRAVID", "RESTING"]
        out, k = [], 0
        for st in states:
            for _ in range(20):
                px, py = pools[k % 2]
                a, r = 2 * math.pi * k / 7.3, 150.0 + (k * 53) % 200
                out.append({"x": px + r * math.cos(a), "y": py + r * math.sin(a), "sex": "female",
                            "inseminated": True, "state": st})
                k += 1
        return out

    def _reference_spec(self, seed: int, days: int) -> dict:
        return dict(
            seed=seed, days=days, env_path=str(self._fx / "tiny_env.nc"), bbox=self._BBOX,
            resolution_m=1000,
            pools=[{"x": 2400.0, "y": 2800.0}, {"x": 3200.0, "y": 3400.0}],
            adults=self._base_adults() + self._laying_wave(),
            aquatic=[{"stage": "pupa", "count": 12, "pool": 0, "development": 0.3},
                     {"stage": "pupa", "count": 8, "pool": 1, "development": 0.0},
                     {"stage": "larva", "instar": 4, "count": 600, "pool": 0, "development": 0.55},
                     {"stage": "larva", "instar": 4, "count": 240, "pool": 1, "development": 0.75},
                     {"stage": "larva", "instar": 3, "count": 60, "pool": 1, "development": 0.7},
                     {"stage": "larva", "instar": 2, "count": 60, "pool": 0, "development": 0.2},
                     {"stage": "larva", "instar": 1, "count": 60, "pool": 1, "development": 0.2},
                     {"stage": "egg", "count": 400, "pool": 0}, {"stage": "egg", "count": 300, "pool": 1}],
            swarm_sites=[{"x": 2100.0, "y": 2400.0, "capacity": 60}, {"x": 3900.0, "y": 3200.0, "capacity": 60}],
            people=[{"x": 500.0 + 600.0 * i, "y": 900.0 + 500.0 * i} for i in range(10)],
        )

    def create_engine_cli(self, name, days=3, seed=7, **flags):
        """The engine of the command line (create_engine_cli) on the fixtures of the reference field. Each keyword
        is a command-line option (underscores become dashes); a boolean is a switch passed only when true."""
        import tempfile
        from pathlib import Path

        out = Path(tempfile.mkdtemp(prefix="cli_engine_"))
        args = ["--aoi", "state-api", "--bbox", ",".join(map(str, self._BBOX)), "--resolution-m", "1000",
                "--env", str(self._fx / "tiny_env.nc"),
                "--lc-class-fractions", str(self._fx / "tiny_lc_class_fractions_100m.nc"),
                "--days", str(days), "--seed", str(seed), "--year", "2024", "--month", "6",
                "--heuristic-mode", "oracle", "--output", str(out / "ref.tif")]
        for key, value in flags.items():
            if isinstance(value, bool):
                if value:
                    args.append("--" + key.replace("_", "-"))
            else:
                args += ["--" + key.replace("_", "-"), str(value)]
        self._engines[name] = self._call(lambda: self._m.create_engine_cli(args))

    def create_engine(self, name, profile="reference", seed=7, days=30, **options):
        if options.pop("wide", False):
            profile = "wide"
        hosts = options.pop("hosts", False)   # the hosts landscape of the fixtures (animals, the sex of the people)
        known = {"population_limit", "threads", "mobility", "transmission", "immunity"}
        shaped = {"wind_migration", "rain_series", "people", "infectious", "adults", "cohort", "swarm", "second_swarm", "temperature_c",
                  "permanent_pool", "seeding"}
        if set(options) - known - shaped:
            raise NotImplementedError("empty SUT: operation 'create_engine(options)' is not implemented yet")
        spec = self._spec(profile, seed, days)
        if hosts:
            spec["hosts_path"] = str(self._fx / "tiny_hosts.nc")
        spec.update({k: v for k, v in options.items() if k in known})
        if "people" in options or "infectious" in options:
            n = options.get("people", len(spec["people"]))
            spec["people"] = [{"x": 500.0 + 600.0 * (i % 12), "y": 900.0 + 500.0 * (i // 12 % 12) + 37.0 * (i % 5),
                               "state": "INFECTIOUS" if i < options.get("infectious", 0) else "SUSCEPTIBLE",
                               "timer_days": 5.0 if i < options.get("infectious", 0) else 0.0} for i in range(n)]
        if "adults" in options:
            spec["adults"] = spec["adults"][: options["adults"]]
        if "cohort" in options:
            c = options["cohort"]
            spec["aquatic"] = spec["aquatic"] + [{"stage": c["stage"], "instar": 2, "count": c["n"], "pool": 0,
                                                  "development": 0.5}]
        if "swarm" in options:
            sw = options["swarm"]
            spec["swarm_sites"] = [{"x": 2100.0, "y": 2400.0, "capacity": sw["capacity"]}]
            if options.get("second_swarm"):
                spec["swarm_sites"].append({"x": 3900.0, "y": 3200.0, "capacity": 60})
            spec["adults"] = spec["adults"] + [
                {"x": 2100.0 + 3.0 * i, "y": 2400.0, "sex": "male", "swarm_site": 0} for i in range(sw["males"])]
        if "seeding" in options:
            sd = options["seeding"]
            if "swarms" in sd:
                spec["swarm_sites"] = [{"x": 2100.0 + 900.0 * i, "y": 2400.0, "capacity": s["capacity"]}
                                       for i, s in enumerate(sd["swarms"])]
                spec["adults"] = [{"x": 2100.0 + 3.0 * i, "y": 2400.0, "sex": "male", "swarm_site": m["swarm"]}
                                  for i, m in enumerate(sd.get("males", []))]
            elif "adults" in sd:
                spec["adults"] = [dict(a) for a in sd["adults"]]
            else:
                raise NotImplementedError("empty SUT: operation 'create_engine(seeding)' is not implemented yet")
        if "temperature_c" in options:
            spec["env_path"] = self._env_with_temperature(options["temperature_c"])
        if options.get("wind_migration") not in (None, False):
            # the wind field of the command line (--wind-field): a uniform field, u, v in m/s
            uv = options["wind_migration"]
            u, v = (uv["u"], uv["v"]) if isinstance(uv, dict) else (3.0, 0.0)
            spec["wind_field_path"] = self._wind_field(float(u), float(v))
        self._engines[name] = self._call(lambda: self._m.create_engine(spec))

    _TEXT = {
        "RUN_IN_PROGRESS": "la ejecución está en marcha",
        "ENGINE_BROKEN": "el motor está roto", "POPULATION_MAX": "población máxima superada",
        "RUN_ENDED": "la simulación terminó", "NOT_FOUND": "no existe", "DAY_UNAVAILABLE": "ese día ya no está disponible", "OUT_OF_MAP": "fuera del mapa",
        "IMMUTABLE_FIELD": "campo no editable", "DERIVED_FIELD": "campo derivado", "WRONG_TYPE": "tipo equivocado",
        "CAPACITY_EXCEEDED": "capacidad superada", "READ_ONLY": "solo lectura",
        "REMOVE_NOT_SUPPORTED": "no se permite quitar personas",
        "CONSTANT_NOT_DELETABLE": "las constantes no se borran",
    }

    def _call(self, fn, day=None):
        """Run a binding call; a refusal comes back as `Rejected` with the §7 text."""
        try:
            return fn()
        except RuntimeError as e:
            code, _, msg = str(e).partition(": ")
            if code == "DAY_PASSED":
                raise Rejected(code, f"el día {day} ya pasó") from e
            if code == "NOT_IMPLEMENTED":
                raise NotImplementedError(f"empty SUT: operation '{msg.strip()}' is not implemented yet") from e
            if code in self._TEXT:
                raise Rejected(code, self._TEXT[code], detail=msg.strip()) from e
            raise Rejected(code if code.isupper() else "ENGINE_FAILED", msg or str(e)) from e

    def completed_days(self, engine):
        return self._engines[engine].completed_days()

    def is_broken(self, engine):
        return self._engines[engine].is_broken()

    def is_running(self, engine):
        return self._engines[engine].is_running()

    def run_until(self, engine, day):
        e = self._engines[engine]
        reached = self._call(lambda: e.run_until(day), day)
        return Reply(value=reached, warnings=list(e.last_warnings()))

    def stop_in(self, engine, n):
        self._call(lambda: self._engines[engine].stop_in(n))

    def stop_now(self, engine):
        self._engines[engine].stop_now()

    def continue_run(self, engine, until=None):
        e = self._engines[engine]
        reached = self._call(lambda: e.continue_run(-1 if until is None else until))
        return Reply(value=reached)

    def launch_held(self, engine, day, until=None):
        self._call(lambda: self._engines[engine].launch(day, -1 if until is None else until))

    def release_hold(self, engine):
        self._engines[engine].release_hold()

    def wait_idle(self, engine):
        self._engines[engine].wait_idle()

    def release_all(self):
        for e in self._engines.values():
            e.release_all()

    _READERS = {"mosquitos": "read_mosquitos", "personas": "read_people", "picaduras": "read_bites",
                "charcas": "read_pools", "cohortes": "read_cohorts", "enjambres": "read_swarms",
                "estadísticas": "read_stats"}

    _KIND_OF = {"mosquitos": "mosquito", "personas": "persona", "picaduras": "picadura", "charcas": "charca",
                "cohortes": "cohorte", "enjambres": "enjambre", "estadísticas": "estadistica"}

    def read_state(self, engine, kind, filt, day):
        if kind == "constantes":
            e = self._engines[engine]
            got = self._read_constant(e, filt)
            if isinstance(got, list):
                return {"completed_days": e.completed_days(), "items": got, "mark": None}
            return got
        if day is not None and kind != "picaduras" or kind not in self._READERS:
            raise NotImplementedError(f"empty SUT: operation 'read_state({kind}, filter/day)' is not implemented yet")
        e = self._engines[engine]
        if kind == "picaduras" and day is not None:
            items = self._call(lambda: e.read_bites(day))
        else:
            items = self._call(lambda: getattr(e, self._READERS[kind])())
        for key, want in filt.items():
            if key == "cells":
                cells = {tuple(c) for c in want}
                items = [i for i in items if tuple(i["cell"]) in cells]
            else:
                items = [i for i in items if i.get(key) == want]
        mark = e.read_mark(self._KIND_OF[kind])
        return {"completed_days": e.completed_days(), "items": items, "mark": mark}

    def constants_inventory(self):
        e = next(iter(self._engines.values()), None) or self._m.create_engine(self._spec("reference", 7, 1))
        return e.read_constants()

    def _read_constant(self, e, filt):
        items = self._call(e.read_constants)
        path = filt.get("path")
        if path is None:
            return items
        for c in items:
            if c["path"] == path:
                return c
        raise Rejected("NOT_FOUND", "no existe")

    def read_density_grid(self, engine):
        """The engine's own adult density grid (rows x columns), as the state COG and the outbreak gate read it."""
        e = self._engines[engine]
        rows, cols = e.grid_shape()
        grid = [[0] * cols for _ in range(rows)]
        for r, c, n in self._call(lambda: e.read_density_grid()):
            grid[r][c] += n
        return grid

    # -- consumers (plan P2) -------------------------------------------------
    _GONO_PUBLIC = {"BLOOD_FED": "fed"}

    @staticmethod
    def _parquet_rows(path):
        """Read a Parquet file in a child process: the binding links its own Arrow, and pyarrow cannot
        be loaded into the same process."""
        import json
        import subprocess
        import sys

        code = "import json,sys,pyarrow.parquet as pq;print(json.dumps(pq.read_table(sys.argv[1]).to_pylist()))"
        out = subprocess.run([sys.executable, "-I", "-c", code, path], capture_output=True, text=True, check=True)
        return json.loads(out.stdout)

    def _debug_rows(self, e):
        paths = [p for p in self._call(lambda: e.debug_view())["paths"] if p.endswith("_agents.parquet")]
        t = self._parquet_rows(paths[0])
        return sorted((r["uid"], r["sex"], r["x_m"], r["y_m"], r["row"], r["col"], r["age_days"],
                       self._GONO_PUBLIC.get(r["gonotrophic_state"], r["gonotrophic_state"].lower()),
                       r["swarm_site_id"], int(r["inseminated"]), r["nights_uninseminated"]) for r in t)

    def debug_view_count(self, engine, what):
        if what != "female_adults":
            raise NotImplementedError(f"empty SUT: operation 'debug_view_count({what})' is not implemented yet")
        e = self._engines[engine]
        paths = [p for p in self._call(lambda: e.debug_view())["paths"] if p.endswith("_agents.parquet")]
        return sum(1 for r in self._parquet_rows(paths[0]) if r["sex"] == 1)

    def animation_count(self, engine, what):
        if what != "female_adults":
            raise NotImplementedError(f"empty SUT: operation 'animation_count({what})' is not implemented yet")
        return self._call(lambda: self._engines[engine].animation_frame())["n_females"]

    def consumer_output(self, consumer, seed, via):
        """Full output of a consumer on the reference run (10 days), by the legacy or the state-API path."""
        if consumer not in ("animation", "debug_view") or via not in ("legacy", "state_api"):
            raise NotImplementedError(f"empty SUT: operation 'consumer_output({consumer}, {via})' is not implemented yet")
        name = f"consumer_{consumer}_{via}_{seed}"
        self.create_engine(name, profile="reference", seed=seed, days=30)
        self.run_until(name, 10)
        e = self._engines[name]
        if consumer == "debug_view":
            if via == "legacy":
                return sorted(tuple(r) for r in e.legacy_consumers()["rows"])
            return self._debug_rows(e)
        got = e.legacy_consumers() if via == "legacy" else e.animation_frame()
        return {k: got[k] for k in ("n_females", "n_males", "n_infected")} | {"cells": sorted(map(tuple, got["cells"]))}

    def read_cells(self, engine, cells, kinds):
        e = self._engines[engine]
        cells = [tuple(c) for c in cells]
        return {kind: self._call(lambda k=kind: e.read_in_cells(self._KIND_OF[k], cells)) for kind in kinds}

    def count_by_cell(self, engine, kind, by):
        e = self._engines[engine]
        out = {}
        for it in self._call(lambda: getattr(e, self._READERS[kind])()):
            cell = tuple(it["cell"])
            bucket = out.setdefault(cell, {})
            bucket[it[by]] = bucket.get(it[by], 0) + 1
        for bucket in out.values():
            for k in ("male", "female"):
                bucket.setdefault(k, 0)
        return out

    def change_constant(self, engine, path, value):
        self._call(lambda: self._engines[engine].change_constant(path, value))

    def override_forcing(self, engine, day, cell, variable, value):
        self._call(lambda: self._engines[engine].override_forcing(day, tuple(cell), variable, float(value)))

    def read_forcing(self, engine, day, cell, variable):
        return self._call(lambda: self._engines[engine].read_forcing(day, tuple(cell), variable))

    def read_edit_log(self, engine):
        return [dict(x) for x in self._engines[engine].read_edit_log()]

    def replay_edit_log(self, edit_log, seed, until):
        """Re-run from scratch applying the log at the day each edit was made."""
        name = f"replay{len(self._engines)}"
        self.create_engine(name, profile="reference", seed=seed, days=30)
        for e in edit_log:
            self.run_until(name, e["day"])
            op, kind, obj, vals = e["op"], e["kind"], e["object"], e["values"]
            if op == "change_constant":
                self.change_constant(name, obj, vals["value"])
            elif op == "add":
                self.add_entity(name, kind, vals)
            elif op == "remove":
                self.remove_entity(name, kind, obj)
            elif op == "edit":
                self.edit_entity(name, kind, obj, vals)
            elif op == "override_forcing":
                self.override_forcing(name, vals["day"], obj, vals["variable"], vals["value"])
        self.run_until(name, until)
        return Reply(value={"state": self.state_dump(name)})

    def add_entity(self, engine, kind, spec):
        got = self._call(lambda: self._engines[engine].add_entity(kind, dict(spec)))
        return Reply(value=got)

    def remove_entity(self, engine, kind, id):
        self._call(lambda: self._engines[engine].remove_entity(kind, id))

    def edit_entity(self, engine, kind, id, changes):
        got = self._call(lambda: self._engines[engine].edit_entity(kind, id, dict(changes)))
        if got and "applied" in got:
            reason = {"CAPACITY_EXCEEDED": "capacidad superada"}.get(got["reason"], got["reason"])
            return Reply(applied=got["applied"], not_applied=got["not_applied"], reason=reason)
        return Reply()

    def add_batch(self, engine, kind, specs):
        applied, last = 0, None
        for sp in specs:
            try:
                self._call(lambda: self._engines[engine].add_entity(kind, dict(sp)))
                applied += 1
            except Rejected as r:
                last = r
                break
        reason = last.text if last else None
        if applied == 0 and last:
            raise last
        return Reply(applied=applied, not_applied=len(specs) - applied, reason=reason)

    def state_dump(self, engine):
        """Complete state at the last completed day: every reading that is state."""
        e = self._engines[engine]
        out = {"completed_days": e.completed_days()}
        for kind in ("mosquitos", "personas", "picaduras", "charcas", "cohortes", "enjambres", "estadísticas"):
            out[kind] = self._call(lambda: getattr(e, self._READERS[kind])())
        return out

    def read_one(self, engine, kind, id):
        if kind not in ("persona", "charca", "cohorte", "enjambre", "mosquito"):
            raise NotImplementedError(f"empty SUT: operation 'read_one({kind})' is not implemented yet")
        return self._call(lambda: self._engines[engine].read_one(kind, id))

    def cli_outputs_vs_api(self, seed, days):
        """The reference field run twice: by the compiled command-line program and, aside, through the
        state API (same C++ code builds the engine and writes the files). Returns the final output files
        of both runs: {name: sha256} each, plus the exit codes."""
        import hashlib
        import json
        import subprocess
        import tempfile
        from pathlib import Path

        from mal_core.abm.wrapper import CppAbmWrapper

        build = Path(__file__).resolve().parents[2] / "src" / "mal_core" / "abm" / "build"
        subprocess.run(["ninja", "-C", str(build)], check=True, capture_output=True)   # compile the program
        spec = self._reference_spec(seed, days)
        state = {"TENERAL", "HOST_SEEKING", "BLOOD_FED", "RESTING", "GRAVID"}
        scenario = {
            "id": "reference", "mode": "report", "seed": seed, "days": days, "z_fixed": spec["z_fixed"] if "z_fixed" in spec else 1.0,
            "agents": [{"x": a["x"], "y": a["y"], "sex": a["sex"].upper(), "age_days": a.get("age_days", 0),
                        **({"state": a["state"]} if a.get("state") in state else {}),
                        **({"inseminated": a["inseminated"]} if "inseminated" in a else {})}
                       for a in spec["adults"] if "swarm_site" not in a and a.get("state", "HOST_SEEKING") in state],
            "humans": [{"x": p["x"], "y": p["y"], "state": p.get("state", "SUSCEPTIBLE"), "timer": p.get("timer_days", 0.0)}
                       for p in spec["people"]],
            "pools": [{"id": i, "x": p["x"], "y": p["y"], "area_m2": p.get("area_m2", 100.0), "xi": p.get("xi", 0.0),
                       "type": "Open"} for i, p in enumerate(spec["pools"])],
            "aquatic": [{"pool_id": c["pool"], "stage": {"pupa": "PUPA", "egg": "EGG"}.get(c["stage"], f"L{c.get('instar', 1)}"),
                         "count": c["count"], "development": c.get("development", 0.0)} for c in spec["aquatic"]],
        }
        out = {}
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "scenario.json").write_text(json.dumps(scenario))
            for via in ("cli", "api"):
                d = tmp / via
                d.mkdir()
                args = ["--aoi", "state-api", "--bbox", ",".join(map(str, spec["bbox"])), "--resolution-m", "1000",
                        "--env", spec["env_path"], "--scenario", str(tmp / "scenario.json"), "--days", str(days),
                        "--seed", str(seed), "--year", "2024", "--month", "6", "--snapshot-every", "1",
                        "--heuristic-mode", "oracle", "--output", str(d / "ref.tif"), "--emit-cohort-log", str(d / "ref_cohort.json")]
                w = CppAbmWrapper(binary_path=build / "src" / "mal_abm_fast")
                if via == "cli":
                    r = subprocess.run([str(w.binary), "run", *args], capture_output=True, text=True)
                    rc = r.returncode
                else:
                    rc = w._run_through_state_api(args, days, None)["returncode"]
                out[via] = {"returncode": rc, "files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                                        for p in sorted(d.iterdir())}}
        return out


def make_sut() -> StateApi:
    """Driver factory: the binding when it is built, otherwise the empty SUT."""
    module, fixtures = _load_binding()
    return BindingStateApi(module, fixtures) if module is not None else EmptyStateApi()
