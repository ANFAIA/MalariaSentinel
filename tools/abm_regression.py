#!/usr/bin/env python3
"""Byte-level regression of the ABM engine (plan rendimiento-abm, phase 1.0).

Each case runs in a child process through the state API (``mal_abm_state.create_engine_cli``),
the in-process route the CLI uses; the outputs are written by the same C++ code as the command line.

Runs fixed cases and hashes every output file. Cases are built from the committed
test fixtures plus a synthetic wind file written here, so they need no data
outside the repository.

    uv run --project mal-core python tools/abm_regression.py record
    uv run --project mal-core python tools/abm_regression.py check --threads 1 4 8

``record`` stores the hashes of the current engine; ``check`` runs again, with
each thread count, and fails on the first file that differs. The hashes depend on
the compiler and the maths library, so the file is keyed by platform.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import xarray as xr

REPO = Path(__file__).resolve().parents[1]
ABM = REPO / "mal-core/src/mal_core/abm"
FIXTURES = ABM / "tests/fixtures"
CONSTANTS = REPO / "mal-core/config/model_constants.yaml"
GOLDEN = ABM / f"tests/golden/abm_regression_{platform.system()}_{platform.machine()}.json".lower()
BBOX = "0.0,5.7,0.07223082372340844,5.771873683468865"


def write_wind(path: Path, speed: float, days: int = 70) -> Path:
    """Six-hourly u100/v100 whose direction turns through the day and the run."""
    n = days * 4
    t = np.arange(n)
    lat = np.arange(6.0, 5.49, -0.1)
    lon = np.arange(-0.2, 0.31, 0.1)
    angle = 0.7 * t
    shape = (n, lat.size, lon.size)
    factor = (0.5 + 0.5 * (t % 5) / 4.0)[:, None, None]
    u = (speed * np.cos(angle))[:, None, None] * factor * np.ones(shape)
    v = (speed * np.sin(angle))[:, None, None] * factor * np.ones(shape)
    ds = xr.Dataset(
        {"u100": (("valid_time", "latitude", "longitude"), u.astype("float32")),
         "v100": (("valid_time", "latitude", "longitude"), v.astype("float32"))},
        coords={"valid_time": np.datetime64("2024-01-01T00", "ns") + t * np.timedelta64(6, "h"),
                "latitude": lat, "longitude": lon},
    )
    ds.to_netcdf(path, format="NETCDF4")
    return path


# name -> (wind speed in m/s, extra config keys). Light wind lets females land; strong
# wind exercises the blocked micro-steps. The keys are the run's config names (snake_case); `{out}` is
# replaced by the case's output folder.
CASES: dict[str, tuple[float, dict]] = {
    "plain": (0.25, {}),
    "transmission": (0.25, {"enable_transmission": True, "human_seeding_mode": "uniform-legacy",
                            "initial_human_prevalence": 0.3, "initial_vector_infected_frac": 0.1,
                            "gif": "{out}/run.gif", "gif_every": 5, "emit_transmission_log": "{out}/tx.json"}),
    "windy": (3.0, {"enable_transmission": True, "human_seeding_mode": "uniform-legacy",
                    "initial_human_prevalence": 0.3, "initial_vector_infected_frac": 0.1}),
    "rollouts": (0.6, {"n_rollouts": 4, "enable_transmission": True,
                       "human_seeding_mode": "uniform-legacy", "initial_human_prevalence": 0.3,
                       "initial_vector_infected_frac": 0.1}),
}


# The daily mobility of people (plan individualization-paso-2d) is ON in the shipped
# model_constants.yaml. The cases above are the "mechanism off" ones (case A of the
# plan: byte-identical to the run before the mechanism existed), so they run with a
# copy of the constants whose `out_radius_person_m` is 0; the `mobility_*` cases run
# with the shipped constants and pin the mechanism-on behaviour.
MOBILITY_CASES: dict[str, tuple[float, dict]] = {
    "mobility": (0.25, CASES["transmission"][1]),
    "mobility_windy": (3.0, CASES["windy"][1]),
}
CASES.update(MOBILITY_CASES)


def constants_for(name: str, workdir: Path) -> Path:
    """Shipped constants for the mobility cases; the same with the mechanism off otherwise."""
    if name in MOBILITY_CASES:
        return CONSTANTS
    text = re.sub(r"(out_radius_person_m:\s*)[0-9.eE+-]+", r"\g<1>0.0", CONSTANTS.read_text(), count=1)
    off = workdir / "model_constants_mobility_off.yaml"
    off.write_text(text)
    return off


# Phase 1 of the non-human bites (plan individualization-calibracion-picaduras, stage C2): the default
# heuristic mode is `approx`, which needs the trained model q of the package, and a q is valid for ONE
# cascade. The mobility cases run `approx` with the shipped models (the new default, pinned here); the
# mechanism-off cases have no model (the shipped models are trained with the mobility on) and run the
# `oracle`, as before.
ROUND_MODELS = REPO / "mal-core/config/round_models"


def heuristic_config(name: str) -> dict:
    return {"round_model_dir": str(ROUND_MODELS)} if name in MOBILITY_CASES else {"heuristic_mode": "oracle"}


# Child-process body: builds the engine from the config dict (JSON on stdin). `n_rollouts` is an argument
# of the binding, not a key of the config; the days are run and the outputs written, as the command line does.
ENGINE_CASE = """
import json, sys
from mal_core.abm.state_module import import_state_module
config = json.loads(sys.stdin.read())
n_rollouts = config.pop("n_rollouts", 1)
for index in range(n_rollouts):          # one engine per member of the ensemble, seed = seed + index
    engine = import_state_module().create_engine_cli(config, rollout_index=index, n_rollouts=n_rollouts)
    engine.run_until(int(config["days"]))
    engine.write_outputs()
    del engine                           # the handle closes the run: its logs are complete
"""


def run_case(name: str, out: Path, threads: int) -> None:
    speed, extra = CASES[name]
    out.mkdir(parents=True, exist_ok=True)
    wind = write_wind(out.parent / f"wind_{name}.nc", speed)
    config = {
        "bbox": [float(c) for c in BBOX.split(",")], "crs": "EPSG:4326", "resolution_m": 1000,
        "year": 2024, "month": 1, "seed": 42, "days": 60,
        "seeding_mode": "uniform", "seed_adults_per_patch": 2000,
        "seed_immatures_per_patch": 3000,
        "env": str(FIXTURES / "tiny_env.nc"),
        "lc_class_fractions": str(FIXTURES / "tiny_lc_class_fractions_100m.nc"),
        "hosts": str(FIXTURES / "tiny_hosts.nc"), "wind_field": str(wind),
        "emit_cohort_log": str(out / "cohort.json"), "debug": True,
        "output": str(out / "state.tif"), "threads": threads,
        **heuristic_config(name),
        **{k: (v.replace("{out}", str(out)) if isinstance(v, str) else v) for k, v in extra.items()},
    }
    env = {**os.environ, "MAL_MODEL_CONSTANTS": str(constants_for(name, out.parent)),
           "OMP_NUM_THREADS": str(threads)}
    res = subprocess.run([sys.executable, "-c", ENGINE_CASE], input=json.dumps(config),
                         capture_output=True, text=True, env=env, check=False)
    if res.returncode:
        sys.exit(f"{name}: engine failed ({res.returncode})\n{res.stderr[-2000:]}")


def digests(out: Path) -> dict[str, str]:
    # The transmission debug log records the path of the run, so paths are
    # replaced before hashing.
    result = {}
    for p in sorted(out.rglob("*")):
        if p.is_file():
            data = p.read_bytes().replace(str(out).encode(), b"<out>")
            result[str(p.relative_to(out))] = hashlib.sha256(data).hexdigest()
    return result


def summary(out: Path) -> str:
    """What the case exercised, so a case that does nothing is visible."""
    parts = []
    for p in sorted(out.glob("cohort*.json")):
        daily = json.loads(p.read_text())["daily"]
        parts.append(f"births {sum(d.get('n_births', 0) for d in daily)}, adults at end "
                     f"{daily[-1].get('n_adults')}")
    for p in sorted(out.glob("*_debug.jsonl"))[:1]:
        records = [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
        days = [r for r in records if "bites" in r]
        parts.append(f"human bites {sum(r['bites']['human']['successful'] for r in days)}, "
                     f"vector exposures {sum(r['vectors']['new_exposures'] for r in days)}, "
                     f"EIP completions {sum(r['vectors']['eip_completions'] for r in days)}")
    return "; ".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["record", "check"])
    ap.add_argument("--threads", type=int, nargs="+", default=[1])
    ap.add_argument("--case", nargs="+", choices=list(CASES), default=list(CASES))
    ap.add_argument("--keep", type=Path, help="write the outputs here instead of a temporary dir")
    args = ap.parse_args()
    golden = json.loads(GOLDEN.read_text()) if GOLDEN.exists() else {}
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        root = args.keep or Path(tmp)
        for name in args.case:
            for n in (args.threads if args.mode == "check" else [1]):
                out = root / f"{name}_t{n}"
                run_case(name, out, n)
                got = digests(out)
                if args.mode == "record":
                    golden[name] = got
                    print(f"{name}: {len(got)} files recorded ({summary(out)})")
                    continue
                want = golden.get(name)
                if want is None:
                    sys.exit(f"{name}: no recorded hashes in {GOLDEN}")
                diff = sorted(k for k in set(want) | set(got) if want.get(k) != got.get(k))
                failures += bool(diff)
                print(f"{name} threads={n}: " + (f"DIFFERS in {len(diff)} files: {diff[:5]}" if diff
                                                 else f"identical ({len(got)} files)"))
    if args.mode == "record":
        GOLDEN.write_text(json.dumps(golden, indent=1, sort_keys=True) + "\n")
        print(f"wrote {GOLDEN}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
