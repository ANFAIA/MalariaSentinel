#!/usr/bin/env python3
"""One run of the full Accra AOI (data root of make_accra_root.py) with the mobility mechanism
off (control) or on (treatment, the shipped constants), for the Paso 2d measurements A, C and F.

Arms: ``control`` (mobility off, heuristic_mode oracle: the trained q is valid for one cascade only, so the
control cannot run ``approx``, as in E27), ``treatment`` (the shipped constants: mobility on, ``approx``) and
``treatment_oracle`` (mobility on, ``oracle``: differs from the control ONLY in the mobility).

Usage: run_accra.py --root <data root> --arm control|treatment|treatment_oracle --days 60 --seed 42 --out <dir> [--threads N]
Prints one JSON line with the wall time (s) of the engine call and the exit code; the peak RSS is
taken from ``/usr/bin/time -l`` around the whole script.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from mal_core.abm.wrapper import run_abm_from_manifest

ROOT = Path(__file__).resolve().parents[7]
CONSTANTS = ROOT / "mal-core" / "config" / "model_constants.yaml"


def main() -> int:
    """Run one arm of the full Accra AOI with the mobility mechanism on or off and print one JSON line."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--arm", choices=("control", "treatment", "treatment_oracle"), required=True)
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--month", type=int, default=6)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--threads", type=int, default=None)
    ap.add_argument("--no-debug", action="store_true")
    ap.add_argument("--seeding-mode", default=None, help="forwarded to the binary (e.g. uniform)")
    ap.add_argument("--seed-adults-per-patch", type=int, default=None)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    if a.arm != "treatment":
        from mal_core.abm.tests.scenarios.harness import write_pool_constants
        ov = {"host_seeking.heuristic_mode": "oracle"}
        if a.arm == "control":
            ov["mobility.out_radius_person_m"] = 0.0
        os.environ["MAL_MODEL_CONSTANTS"] = str(write_pool_constants(a.out / "model_constants.yaml", ov))
    extra = {}
    if a.threads:
        extra["threads"] = a.threads
    if a.seeding_mode:
        extra["seeding_mode"] = a.seeding_mode
    if a.seed_adults_per_patch is not None:
        extra["seed_adults_per_patch"] = a.seed_adults_per_patch
    t0 = time.time()
    res = run_abm_from_manifest(
        aoi="accra-coastal-test", data_root=a.root, year=2024, month=a.month, days=a.days,
        seed=a.seed, output_dir=a.out, enable_transmission=True, debug=not a.no_debug, **extra)
    print(json.dumps({"arm": a.arm, "days": a.days, "seed": a.seed, "wall_s": round(time.time() - t0, 1),
                      "returncode": res.get("returncode")}))
    if res.get("returncode", 0) != 0:
        print(res.get("stderr", "")[-2000:])
    return int(res.get("returncode", 0) != 0)


if __name__ == "__main__":
    raise SystemExit(main())
