"""Paso 8c calibration sweeps: E41 (bite first or mate first) and E42 (queue of not inseminated females).

Runs the scenario specs of ``tests/scenarios`` with an arbitrary variant grid, 10 replicas each, through the
same pool route as the scenario tests (``harness.run_pool_scenario``), and writes the mean of the metrics per
variant to ``results/<name>.json``. Nothing here changes the engine or a default.

    uv run python -m mal_core.abm.calibration.swarm_8c.sweeps e41_weight     # all names: see GRIDS
    MAL_SYNTHETIC_SRC=<data/accra-coastal-test> is needed once to build runs/synthetic/accra-synth-10x10
    (mal-execution/scripts/make_synthetic_aoi.py --scenario E00).
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

from mal_core.abm.tests.scenarios import harness as h

RESULTS = Path(__file__).parent / "results"
P_ANIMAL = {"species.coluzzii.p_animal": 0.0}
E41_METRICS = ["first_mating_fraction", "first_mating_of_mated", "first_bite", "first_mating",
               "swarm_arrivals", "mated_females", "swarm_fraction"]
E42_METRICS = ["uninseminated_fraction_d1", "uninseminated_fraction_d3", "uninseminated_fraction_d7",
               "uninseminated_fraction_d14", "mated_females", "swarm_arrivals", "bites_before_mating_mean",
               "mated_after_bite_fraction", "tail_bites_mean"]
OLF_TOP = {"mating.swarm_olfactory_radius_m": 70.0, "mating.swarm_visual_radius_m": 20.0}
FREE = {"mating.p_mate_male_fraction": 1.0}


def _v(label: str, **cfg: float) -> dict[str, Any]:
    return {"label": label, "config_overrides": {**P_ANIMAL, **cfg}}


def _males(scenario: str, label: str, n: int, **cfg: float) -> dict[str, Any]:
    gen = h.load_spec(scenario)["agents_generate"]
    return {**_v(label, **cfg), "agents_generate": [gen[0], {**gen[1], "count": n}]}


def grids() -> dict[str, tuple[str, list[dict[str, Any]], list[str]]]:
    """The sweep grids: name mapped to (scenario, variants, metrics). The quota grids are kept for reference."""
    w = "mating.swarm_attraction_weight"
    return {
        # OBSOLETE since the male-detection rule replaced the quota: p_mate_male_fraction is
        # reserved (no consumer). The grids below keep the historical quota results only.
        # E41: real quota, weight sweep (the weight is not the lever with the real quota)
        "e41_weight_real_quota": ("E41", [_v(f"w{x}", **{w: x}) for x in (0.1, 0.25, 0.5, 1, 2, 3, 4, 8, 32)], E41_METRICS),
        # E41: free quota, fine weight sweep around the Charlwood 2003 target 0.49
        "e41_weight_free_quota": ("E41", [_v(f"free_w{x}", **FREE, **{w: x}) for x in (0.5, 0.75, 0.9, 1.0, 1.25, 1.5, 2, 3)], E41_METRICS),
        # E41: number of males at the swarm with the real quota
        "e41_males_real_quota": ("E41", [_males("E41", f"males{n}", n) for n in (300, 600, 1000, 1500, 3000)], E41_METRICS),
        # E41: the [P] fraction of Diabate 2011 (0.072 +- 0.0095) and the male survival
        "e41_quota_and_survival": ("E41", [_v(f"pm{f}", **{"mating.p_mate_male_fraction": f}) for f in (0.0625, 0.072, 0.0815)]
                                   + [_v(f"surv{s}", **{"species.coluzzii.male_daily_survival": s}) for s in (0.679, 0.773, 0.867, 1.0)],
                                   E41_METRICS),
        # E41 with the male-detection rule (plan §8.1, the only rule): p = 1 - (1 - q)^M_disp,
        # q = 0.00706 (Diabaté 2009) is the default.
        "e41_male_detection": ("E41", [
            _v("md_default"),
            _v("md_w0.25", **{w: 0.25}), _v("md_w4", **{w: 4.0}),
            _v("md_q0.0064", **{"mating.male_detection_q": 0.0064}),
            _v("md_q0.0077", **{"mating.male_detection_q": 0.0077}),
            _males("E41", "md_males1500", 1500),
            _males("E41", "md_males3000", 3000),
        ], E41_METRICS),
        # E42: what moves the queue of the closed cohort
        "e42_queue": ("E42", [
            _v("base"), _v("free_quota", **FREE),
            _v("w3", **{w: 3.0}), _v("w32", **{w: 32.0}), _v("free_w32", **FREE, **{w: 32.0}),
            _v("olf70_vis20", **OLF_TOP), _v("olf50_vis15", **{"mating.swarm_olfactory_radius_m": 50.0, "mating.swarm_visual_radius_m": 15.0}),
            _v("olf10_vis1", **{"mating.swarm_olfactory_radius_m": 10.0, "mating.swarm_visual_radius_m": 1.0}),
            _v("olf70_vis20_free", **OLF_TOP, **FREE), _v("olf70_vis20_w3", **OLF_TOP, **{w: 3.0}),
            _v("pm0.0815", **{"mating.p_mate_male_fraction": 0.0815}),
            _v("male_survival1", **{"species.coluzzii.male_daily_survival": 1.0}),
            _males("E42", "males1500", 1500), _males("E42", "males1500_free", 1500, **FREE),
            _males("E42", "olf70_vis20_males1500", 1500, **OLF_TOP),
        ], E42_METRICS),
    }


def run(name: str, base_seed: int | None = None) -> list[dict[str, Any]]:
    """Run one named sweep over 10 seeds and return the rows of each variant."""
    scenario, variants, metrics = grids()[name]
    spec = copy.deepcopy(h.load_spec(scenario))
    first = spec["seeds"][0]
    spec["seeds"] = [first + i for i in range(10)]
    spec["replicas"] = 10
    spec["variants"] = variants
    original = h.load_spec
    h.load_spec = lambda sid, *a, **k: spec
    try:
        with tempfile.TemporaryDirectory() as tmp:
            pvs = h.run_pool_scenario(scenario, out_root=Path(tmp), debug=True)
    finally:
        h.load_spec = original
    rows = []
    for pv in pvs:
        row: dict[str, Any] = {"variant": pv.variant}
        for m in metrics:
            agg = pv.aggregate.get(m)
            row[m] = None if agg is None else round(agg["mean"], 4)
        rows.append(row)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps({"scenario": scenario, "replicas": 10, "seeds": spec["seeds"], "rows": rows}, indent=1) + "\n")
    return rows


if __name__ == "__main__":
    for n in (sys.argv[1:] or list(grids())):
        print(n, json.dumps(run(n))[:200])
