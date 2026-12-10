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
    "launch_held", "release_hold", "wait_idle", "release_all", "completed_days", "is_running",
    "is_broken", "cli_reference", "consumer_output",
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

    def _spec(self, profile: str, seed: int, days: int) -> dict:
        if profile != "reference":
            raise NotImplementedError(f"empty SUT: operation 'create_engine({profile})' is not implemented yet")
        return dict(
            seed=seed, days=days, env_path=str(self._fx / "tiny_env.nc"), bbox=self._BBOX,
            resolution_m=1000,
            pools=[{"x": 2500.0, "y": 2500.0}, {"x": 5500.0, "y": 5500.0}],
            adults=[{"x": 1500.0 + 300.0 * i, "y": 2000.0 + 200.0 * i,
                     "sex": "female" if i % 2 else "male"} for i in range(20)],
            people=[{"x": 500.0 + 600.0 * i, "y": 900.0 + 500.0 * i} for i in range(10)],
        )

    def create_engine(self, name, profile="reference", seed=7, days=30, **options):
        if options:
            raise NotImplementedError("empty SUT: operation 'create_engine(options)' is not implemented yet")
        self._engines[name] = self._m.create_engine(self._spec(profile, seed, days))

    def completed_days(self, engine):
        return self._engines[engine].completed_days()

    def run_until(self, engine, day):
        try:
            self._engines[engine].run_until(day)
        except ValueError as e:
            if "already passed" in str(e):
                raise Rejected("DAY_PASSED", f"el día {day} ya pasó") from e
            raise

    def read_state(self, engine, kind, filt, day):
        if filt or day is not None or kind not in ("mosquitos", "personas"):
            raise NotImplementedError(f"empty SUT: operation 'read_state({kind}, filter/day)' is not implemented yet")
        e = self._engines[engine]
        items = e.read_mosquitos() if kind == "mosquitos" else e.read_people()
        return {"completed_days": e.completed_days(), "items": items, "mark": None}

    def read_one(self, engine, kind, id):
        if kind != "mosquito":
            raise NotImplementedError(f"empty SUT: operation 'read_one({kind})' is not implemented yet")
        for m in self._engines[engine].read_mosquitos():
            if m["id"] == id:
                return m
        raise Rejected("NOT_FOUND", "no existe")

    def cli_reference(self, seed, days):
        """Independent oracle: a second engine, read through the raw SoA columns and the
        engine's own daily counters (not through `read_mosquitos`)."""
        e = self._m.create_engine(self._spec("reference", seed, 30))
        e.run_until(days)
        c = e.raw_adult_columns()
        ref = e.engine_reference()
        recs = {}
        for i, uid in enumerate(c["uid"]):
            female = c["sex"][i] == 1
            site = c["site"][i]
            recs[uid] = {"id": uid, "sex": "female" if female else "male",
                         "pos_x_m": c["x"][i], "pos_y_m": c["y"][i], "cell": (c["row"][i], c["col"][i]),
                         "age_days": ref["completed_days"] - c["age"][i], "gonotrophic_state": c["gstate"][i],
                         "days_in_state": c["timer"][i],
                         "swarm_status": None if female else ("en sitio" if site >= 0 else ("pendiente" if site == -2 else "suelto")),
                         "swarm_site_id": site if (not female and site >= 0) else None,
                         "inseminated": bool(c["insem"][i]) if female else None}
        return {"completed_days": ref["completed_days"], "adults_alive": ref["adults_alive"], "mosquitos": recs}


def make_sut() -> StateApi:
    """Driver factory: the binding when it is built, otherwise the empty SUT."""
    module, fixtures = _load_binding()
    return BindingStateApi(module, fixtures) if module is not None else EmptyStateApi()
