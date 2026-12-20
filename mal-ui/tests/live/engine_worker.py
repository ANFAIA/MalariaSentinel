# SPDX-License-Identifier: MIT
"""One run of the engine in its own process, by one of the two routes (plan abm-en-directo, scenario L1).

Run as ``python engine_worker.py previous|embedded|cells`` with the options of the DSL as JSON on stdin; prints one
JSON line on stdout: the daily series ``[{day, adults, eggs, larvae, pupae, people_by_state}, ...]``, or for ``cells``
the density grid after the last day ``[[row, col, adults], ...]``.

* ``previous``: the engine as it was used before the C ABI: the pybind module ``mal_abm_state``
  (``create_engine_cli`` + ``run_until``, the readers ``read_stats`` and ``read_pools``).
* ``embedded``: the same engine through the plain C ABI (``mal_abm_state.h``), loaded with ctypes. The pybind module
  is never imported in this process, so the two OpenMP runtimes cannot meet.

Both routes get the configuration from the code of ``malariasim abm`` (``run_abm_from_manifest``, stopped at the
point where it hands the flags to the engine), so they build the same engine with the same data.
Each route is a separate process: the pytest process loads neither.
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
import tempfile
from pathlib import Path

# the engine reads the real data where the container mounts it (MAL_UI_DATA_SRC, read-only): the data root of the
# application is NOT imposed on every scenario (a data scenario needs a writable root of its own)
DATA_ROOT = Path(os.environ.get("MAL_UI_DATA_ROOT") or os.environ.get("MAL_UI_DATA_SRC")
                 or Path.home() / ".cache" / "malariasentinel" / "data")
ABM_DIR = Path(__file__).resolve().parents[3] / "mal-core" / "src" / "mal_core" / "abm"
ROUTE_KEYS = ("region", "year", "month", "seed", "days", "threads", "population_limit")


class _Captured(Exception):
    def __init__(self, flags):
        self.flags = flags


def engine_config(options: dict, out_dir: str) -> dict:
    """The config dict `malariasim abm` hands to the engine for these options (the run itself is not started)."""
    from mal_core.abm import wrapper

    def capture(flags, timeout_s=None, clock=None):
        raise _Captured(wrapper.clean_flags(flags))

    wrapper.run_in_process = capture
    extra = {k: v for k, v in options.items() if k not in ROUTE_KEYS}
    if options.get("population_limit"):
        extra["max_population"] = options["population_limit"]
    try:
        wrapper.run_abm_from_manifest(
            aoi=options["region"], year=options["year"], month=options["month"], days=options["days"],
            seed=options["seed"], output_dir=out_dir, data_root=DATA_ROOT, threads=options["threads"], **extra)
    except _Captured as got:
        return got.flags
    raise RuntimeError("run_abm_from_manifest did not reach the engine")


def previous_route(config: dict, days: int) -> list[dict]:
    from mal_core.abm.state_module import create_engine_cli_with_cause, import_state_module

    module = import_state_module()
    engine = create_engine_cli_with_cause(module, config)
    series = []
    for day in range(1, days + 1):
        engine.run_until(day)
        stats = engine.read_stats()[-1]
        pools = engine.read_pools()
        series.append({"day": day, "adults": stats["adults"],
                       "eggs": sum(p["eggs"] for p in pools), "larvae": sum(p["larvae"] for p in pools),
                       "pupae": sum(p["pupae"] for p in pools), "people_by_state": stats["people_by_state"]})
    return series


class CAbi:
    """ctypes view of include/mal_abm_state.h."""

    def __init__(self, path: Path) -> None:
        lib = ctypes.CDLL(str(path))
        c_char_pp, vp = ctypes.POINTER(ctypes.c_char_p), ctypes.c_void_p
        lib.mal_abm_state_abi_version.restype = ctypes.c_int
        lib.mal_abm_state_create.argtypes = [ctypes.c_char_p, ctypes.POINTER(vp), ctypes.POINTER(vp)]
        lib.mal_abm_state_create.restype = ctypes.c_int
        lib.mal_abm_state_call.argtypes = [vp, ctypes.c_char_p, ctypes.c_char_p]
        lib.mal_abm_state_call.restype = vp                  # not c_char_p: the string must be freed by the library
        lib.mal_abm_state_destroy.argtypes = [vp]
        lib.mal_abm_state_free_string.argtypes = [vp]
        self.lib = lib
        self.engine = vp()
        assert lib.mal_abm_state_abi_version() == 1

    def _take(self, ptr) -> dict:
        try:
            return json.loads(ctypes.string_at(ptr).decode("utf-8"))
        finally:
            self.lib.mal_abm_state_free_string(ptr)

    def create(self, config: dict) -> dict:
        out = ctypes.c_void_p()
        self.lib.mal_abm_state_create(json.dumps(config).encode(), ctypes.byref(self.engine), ctypes.byref(out))
        return self._take(out)

    def call(self, op: str, **args):
        env = self._take(self.lib.mal_abm_state_call(self.engine, op.encode(), json.dumps(args).encode()))
        if not env["ok"]:
            raise RuntimeError(f"{op}: {env['error']}")
        return env["result"]

    def destroy(self) -> None:
        self.lib.mal_abm_state_destroy(self.engine)
        self.engine = ctypes.c_void_p()


def capi_library() -> Path:
    if os.environ.get("MAL_ABM_CAPI_LIB"):
        return Path(os.environ["MAL_ABM_CAPI_LIB"])
    for suffix in ("dylib", "so"):
        p = ABM_DIR / "build" / "src" / f"libmal_abm_state_capi.{suffix}"
        if p.exists():
            return p
    raise FileNotFoundError("libmal_abm_state_capi not built: run `malariasim abm --compile`")


def embedded_route(config: dict, days: int) -> list[dict]:
    abi = CAbi(capi_library())
    made = abi.create(config)
    if not made["ok"]:
        raise RuntimeError(f"create: {made['error']}")
    series = []
    try:
        for day in range(1, days + 1):
            abi.call("run_until", day=day)
            s = abi.call("read_summary")
            stats = abi.call("read_stats")[-1]
            series.append({"day": day, "adults": s["females"] + s["males"], "eggs": s["eggs"], "larvae": s["larvae"],
                           "pupae": s["pupae"], "people_by_state": stats["people_by_state"]})
    finally:
        abi.destroy()
    return series


def cells_route(config: dict, days: int) -> list[list]:
    """The density grid of the engine after `days` (the adults of every cell, `read_density_grid`): the reference of
    the per-cell scenarios (L18), run through the C ABI like the application."""
    abi = CAbi(capi_library())
    made = abi.create(config)
    if not made["ok"]:
        raise RuntimeError(f"create: {made['error']}")
    try:
        abi.call("run_until", day=days)
        return abi.call("read_density_grid")
    finally:
        abi.destroy()


def constants_route(config: dict) -> dict:
    """Plan abm-en-directo, Grupo I (L47): every constant the engine lists, read by `read_constants`, and the outcome of a
    change of each one to its own value (`change_constant`). The reason of the refusal is the one `read_constants` gives
    (`edit_refusal`). Aliases (species.active.*) and tables are not listed; a text constant is tried too (the engine refuses it)."""
    abi = CAbi(capi_library())
    made = abi.create(config)
    if not made["ok"]:
        raise RuntimeError(f"create: {made['error']}")
    checks = []
    try:
        for c in abi.call("read_constants"):
            if c["type"] == "table" or c["path"].startswith("species.active."):
                continue
            entry = {"path": c["path"], "type": c["type"], "refusal": c["edit_refusal"], "accepted": None, "reason": None}
            env = abi._take(abi.lib.mal_abm_state_call(abi.engine, b"change_constant",
                                                       json.dumps({"path": c["path"], "value": c["value"]}).encode()))
            entry["accepted"] = bool(env["ok"])
            if not env["ok"]:
                entry["reason"] = env["error"]["message"]
            checks.append(entry)
    finally:
        abi.destroy()
    return {"checks": checks}


def main() -> None:
    route = sys.argv[1]
    options = json.load(sys.stdin)
    if route == "config":                       # `engine_worker.py config <out_dir>`: only the config, for the Rust host
        sys.stdout.write("\nCONFIG " + json.dumps(engine_config(options, sys.argv[2])) + "\n")
        return
    with tempfile.TemporaryDirectory(prefix="mal_ui_live_") as out_dir:
        config = engine_config(options, out_dir)
        days = int(options["days"])
        if route == "cells":
            series = cells_route(config, days)
        elif route == "constants":
            series = constants_route(config)
        else:
            series = (previous_route if route == "previous" else embedded_route)(config, days)
        if route in ("embedded", "cells"):
            assert "mal_abm_state" not in sys.modules, "the pybind module must not be loaded on the embedded route"
    sys.stdout.write("\nSERIES " + json.dumps(series) + "\n")


if __name__ == "__main__":
    main()
