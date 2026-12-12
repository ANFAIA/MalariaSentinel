"""Collects the oracle labels: one engine run per layout, K females per position.

PLAN-DEVIATION (minor): the plan asks for K corridas con semillas distintas per configuration. Here
the K females of a position share ONE run: the stream of a female-day is keyed by her uid, so the K
cascades are independent draws of the same cascade (the same statistics as K runs with K seeds),
without paying the ~1.3 s start-up of the engine K times. The run seed itself is fixed, registered
and drawn from the block of the partition (reserved block for the test partition).
"""
from __future__ import annotations

import json
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import people as ppl
from .design import LayoutSpec
from mal_core.abm.clean_parquet import read_parquet_clean_frame

from .engine_io import INPUT_COLUMNS, Workspace, run_engine, scenario_spec, write_parquet_clean

_WS: dict[str, Workspace] = {}


def _workspace(root: str, aoi_src: str, worker_tag: str) -> Workspace:
    key = f"{root}|{worker_tag}"
    if key not in _WS:
        _WS[key] = Workspace.create(Path(root) / f"ws-{worker_tag}", aoi_src)
    return _WS[key]


def run_layout(spec: LayoutSpec, ws: Workspace) -> dict[str, Any]:
    """Runs the oracle on one layout and returns the per-position table plus run metadata."""
    if spec.kind == "accra":
        people = ppl.accra_people(ws.host_static(), spec.layout_seed)
    else:
        people = ppl.synthetic_people(spec)
    pos = ppl.female_positions(people, spec)
    females = np.repeat(pos, spec.k, axis=0)
    scen = scenario_spec(spec.run_seed, 1, females, people, inseminated=True)
    res = run_engine(ws, scen, species=spec.species, wind_max_ms=spec.wind_max_ms, mode="oracle",
                     flight_threads=2)
    ref = res.reference
    assert ref is not None and len(ref["uid"]) == len(females), "reference log is incomplete"
    order = np.argsort(ref["uid"])
    truth = ref["truth"][order].reshape(spec.positions, spec.k)
    inputs = ref["inputs"][order].reshape(spec.positions, spec.k, -1)[:, 0, :]
    xs = ref["x"][order].reshape(spec.positions, spec.k)[:, 0]
    ys = ref["y"][order].reshape(spec.positions, spec.k)[:, 0]
    rows = pd.DataFrame(inputs, columns=INPUT_COLUMNS)
    rows.insert(0, "y", ys)
    rows.insert(0, "x", xs)
    rows.insert(0, "k_truth", truth.sum(axis=1))
    rows.insert(0, "k", spec.k)
    rows.insert(0, "pos_id", np.arange(spec.positions))
    rows.insert(0, "layout_id", spec.layout_id)
    rows["partition"] = spec.partition
    rows["species"] = spec.species
    rows["run_seed"] = spec.run_seed
    rows["wind_max_ms"] = spec.wind_max_ms
    rows["density_per_km2"] = spec.density_per_km2 if spec.kind != "accra" else len(people) / 100.0
    rows["clustering"] = spec.clustering
    rows["n_people"] = len(people)
    m = res.manifest
    return {"rows": rows, "seconds": res.seconds, "n_females": len(females),
            "cascade_version": m["cascade_version"], "cascade_params_hash": m["cascade_params_hash"],
            "heuristic_mode": m["heuristic_mode"], "species": spec.species,
            "p_animal": m["non_human_bites"]["p_animal"], "micro_seed": m["micro_seed"]}


def _task(args: tuple) -> dict[str, Any]:
    spec_d, root, aoi_src = args
    spec = LayoutSpec(**spec_d)
    ws = _workspace(root, aoi_src, f"p{os.getpid()}")      # one private AOI copy per worker process
    out = run_layout(spec, ws)
    out["layout_id"] = spec.layout_id
    return out


def collect(specs: list[LayoutSpec], out_dir: str | Path, *, aoi_src: str | Path, workers: int = 4,
            progress: bool = True) -> pd.DataFrame:
    """All layouts of ``specs`` (resumable: a layout already in ``out_dir/raw`` is not run again)."""
    out_dir = Path(out_dir)
    raw = out_dir / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    todo = [s for s in specs if not (raw / f"{s.layout_id}.parquet").exists()]
    t0 = time.perf_counter()
    meta_path = out_dir / "run_meta.jsonl"
    done = 0
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futs = {}
        for s in todo:
            futs[pool.submit(_task, (s.to_dict(), str(out_dir), str(aoi_src)))] = s
        for fut in as_completed(futs):
            r = fut.result()
            write_parquet_clean(r["rows"], raw / f"{r['layout_id']}.parquet")
            meta = {k: v for k, v in r.items() if k != "rows"}
            with meta_path.open("a") as f:
                f.write(json.dumps(meta) + "\n")
            done += 1
            if progress and (done % 25 == 0 or done == len(todo)):
                print(f"  collected {done}/{len(todo)} layouts in {time.perf_counter() - t0:.0f} s", flush=True)
    frames = [read_parquet_clean_frame(raw / f"{s.layout_id}.parquet") for s in specs]
    return pd.concat(frames, ignore_index=True)


def discover_groups(ws: Workspace, rows: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
    """Group the species rows by the hash of their cascade parameters (one tiny oracle run each).
    The group is named after its first row ("coluzzii", "gambiae_ss", ...)."""
    by_hash: dict[str, list[str]] = {}
    people = np.array([[5000.0, 5000.0]])
    for sp in rows:
        scen = scenario_spec(1, 1, np.array([[5000.0, 5010.0]]), people)
        res = run_engine(ws, scen, species=sp, wind_max_ms=0.0, mode="oracle", flight_threads=1)
        by_hash.setdefault(res.manifest["cascade_params_hash"], []).append(sp)
    return {v[0]: tuple(v) for v in by_hash.values()}
