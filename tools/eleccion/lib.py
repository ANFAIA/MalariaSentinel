"""Medicion de la concentracion de picaduras (rama sim/eleccion): driver de corridas.

Reutiliza el arnes de escenarios (``mal_core.abm.tests.scenarios.harness``) sin tocar el motor
ni los valores por defecto: cada corrida es una variante de E27 (o de otra especificacion
construida aqui) con ``config_overrides`` sobre una copia del YAML de constantes.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "mal-core" / "src"))
from mal_core.abm.tests.scenarios import harness as h  # noqa: E402

SCRATCH = Path(os.environ.get("ELECCION_RUNS", REPO / "runs" / "eleccion"))


def make_data_root(worker: int) -> Path:
    """A private copy of the synthetic AOI so several runs can go in parallel (the harness
    rewrites the scenario file and the manifest of its data root at every run)."""
    dst = SCRATCH / f"data{worker}"
    if not (dst / h.AOI_SLUG).exists():
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copytree(h.DATA_ROOT / h.AOI_SLUG, dst / h.AOI_SLUG, symlinks=True)
    return dst


def base_spec(scenario: str = "E27", label: str = "control") -> dict:
    """Engine-ready spec of one variant of the scenario (agents expanded, humans_generate kept)."""
    for lab, vs in h.expand_variants(h.load_spec(scenario)):
        if lab == label:
            vs = copy.deepcopy(vs)
            vs["id"] = scenario
            return vs
    raise KeyError(label)


def run_one(spec: dict, overrides: dict, seed: int, tag: str, *, worker: int = 0,
            days: int | None = None, keep: bool = True, debug: bool = True,
            enable_transmission: bool = False):
    """One engine run. Returns (bites DataFrame, out_dir, seconds)."""
    import pyarrow.parquet as pq

    data_root = make_data_root(worker)
    out_dir = SCRATCH / "out" / tag / f"seed{seed}"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    sp = copy.deepcopy(spec)
    sp["config_overrides"] = dict(overrides)
    prepared = h.prepare_pool_spec(sp)
    eng = {**prepared, "seed": seed}
    if days is not None:
        eng["days"] = days
    gen = sp.get("humans_generate")
    if gen:
        eng["humans"] = list(eng.get("humans", [])) + h.generate_humans({**gen, "seed": seed})
    consts = h.write_pool_constants(out_dir.parent / f"model_constants_seed{seed}.yaml", overrides)
    prev = os.environ.get("MAL_MODEL_CONSTANTS")
    os.environ["MAL_MODEL_CONSTANTS"] = str(consts)
    t0 = time.time()
    try:
        h._run_engine_once(spec["id"], None, eng, eng, out_dir,
                           data_root, enable_transmission, 6, debug)
    finally:
        if prev is None:
            os.environ.pop("MAL_MODEL_CONSTANTS", None)
        else:
            os.environ["MAL_MODEL_CONSTANTS"] = prev
    dt = time.time() - t0
    stem = f"{h.AOI_SLUG}_abm_seed{seed:04d}"
    bites = pq.read_table(out_dir / f"{stem}_bites.parquet").to_pandas()
    return bites, out_dir, dt, eng
