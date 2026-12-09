"""Criterion (b): the aggregate. Pilot of the deviation between seeds of the full model, and the
approx-vs-oracle paired comparison (common random numbers: same seed, same scenario)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from . import people as ppl
from .design import SEED_AGGREGATE, SEED_PILOT, LayoutSpec
from .engine_io import Workspace, run_engine, scenario_spec

BASE_MARGIN = 0.05        # +-5 % of human bites per female and day
PILOT_FEMALES = 1000      # the scale of the catalogue's scenarios (E27, E28) [M]
AGG_FEMALES = 20000


N_SWARM_SITES = 150        # swarm sites among the people of the Accra layout (Paso 8c) [A]


def _scenario(ws: Workspace, seed: int, n_females: int, *, inseminated: bool, accra_seed: int = 5):
    """The Accra layout and a FIXED set of female positions (the seed changes the cascade streams and
    the mobility, never the scenario), with swarm sites among the houses."""
    spec = LayoutSpec("agg", "aggregate", "coluzzii", float("nan"), float("nan"), 0.0, accra_seed, seed,
                      kind="accra", positions=n_females, k=1)
    people = ppl.accra_people(ws.host_static(), accra_seed)
    pos = ppl.female_positions(people, spec)
    rng = np.random.default_rng(accra_seed + 31)
    sites = people[rng.integers(0, len(people), N_SWARM_SITES)] + rng.normal(0.0, 20.0, (N_SWARM_SITES, 2))
    return scenario_spec(seed, 1, pos, people, inseminated=inseminated, swarm_sites=sites)


def bites_per_female_day(manifest: dict) -> float:
    """Human meals per female-day, from the rounds block of a run manifest."""
    r = manifest["rounds"]
    return r["human_meals"] / max(1, r["female_days"])


def animal_bites_per_female_day(manifest: dict) -> float:
    """Meals on animals: the jumps of a human round split to an animal plus the D-F bites."""
    r = manifest["rounds"]
    return (r["split_animal"] + r["df_encounters"]) / max(1, r["female_days"])


def pilot_seed_deviation(ws: Workspace, species: str, *, n_seeds: int = 10,
                         scales: tuple[int, ...] = (PILOT_FEMALES, AGG_FEMALES),
                         winds_ms: tuple[float, ...] = (0.0, 3.0)) -> dict[str, Any]:
    """Relative standard deviation, across seeds, of the human bites per female and day of the FULL
    model (oracle, no heuristic), measured BEFORE the package is run (criterion (b)). Two scales: the
    catalogue's (1 000 females, E27/E28) and the one of the aggregate check (20 000). The margin of a
    scenario is max(5 %, 2 x its relative SD): per wind level, because few bites (strong wind) are noisier."""
    out: dict[str, Any] = {"n_seeds": n_seeds, "scales": {}}
    for n in scales:
        per_wind = {}
        for w in winds_ms:
            vals = []
            for i in range(n_seeds):
                seed = SEED_PILOT + i
                res = run_engine(ws, _scenario(ws, seed, n, inseminated=True), species=species,
                                 wind_max_ms=w, mode="oracle", debug=False)
                vals.append(bites_per_female_day(res.manifest))
            v = np.array(vals)
            rel = float(v.std(ddof=1) / v.mean())
            per_wind[str(w)] = {"mean": float(v.mean()), "sd": float(v.std(ddof=1)), "rel_sd": rel,
                                "margin": max(BASE_MARGIN, 2.0 * rel), "values": [float(x) for x in v],
                                "seeds": [SEED_PILOT + i for i in range(n_seeds)]}
        out["scales"][str(n)] = per_wind
    out["margin_rule"] = "max(5 %, 2 x relative SD between seeds of the full model), per wind level"
    return out


def approx_vs_oracle(ws: Workspace, species: str, model_path: str | Path, *, n_seeds: int = 8,
                     n_females: int = AGG_FEMALES, winds_ms: tuple[float, ...] = (0.0, 3.0),
                     inseminated: bool = True) -> dict[str, Any]:
    """Paired comparison of human bites per female-day: approx (with ``model_path``) against oracle,
    same seed (common random numbers), same scenario."""
    out: dict[str, Any] = {"species": species, "model": str(model_path), "inseminated": inseminated,
                           "n_females": n_females, "per_wind": {}}
    for w in winds_ms:
        o, a, t_o, t_a, hr_o, hr_a = [], [], [], [], [], []
        ao, aa = [], []
        for i in range(n_seeds):
            seed = SEED_AGGREGATE + i
            scen = _scenario(ws, seed, n_females, inseminated=inseminated)
            ro = run_engine(ws, scen, species=species, wind_max_ms=w, mode="oracle", debug=False)
            ra = run_engine(ws, scen, species=species, wind_max_ms=w, mode="approx",
                            round_model=model_path, debug=False)
            o.append(bites_per_female_day(ro.manifest))
            a.append(bites_per_female_day(ra.manifest))
            ao.append(animal_bites_per_female_day(ro.manifest))
            aa.append(animal_bites_per_female_day(ra.manifest))
            hr_o.append(ro.manifest["rounds"]["human_rounds"] / n_females)
            hr_a.append(ra.manifest["rounds"]["human_rounds"] / n_females)
            t_o.append(ro.seconds)
            t_a.append(ra.seconds)
        o, a = np.array(o), np.array(a)
        rel = (a - o) / o
        ao, aa = np.array(ao), np.array(aa)
        arel = (aa - ao) / ao
        out["per_wind"][str(w)] = {
            "animal_oracle_mean": float(ao.mean()), "animal_approx_mean": float(aa.mean()),
            "animal_paired_rel_diff_mean": float(arel.mean()), "animal_paired_rel_diff_sd": float(arel.std(ddof=1)),
            "animal_rel_diff_per_seed": [float(x) for x in arel],
            "oracle_mean": float(o.mean()), "approx_mean": float(a.mean()),
            "paired_rel_diff_mean": float(rel.mean()), "paired_rel_diff_sd": float(rel.std(ddof=1)),
            "rel_diff_per_seed": [float(x) for x in rel],
            "human_round_fraction_oracle": float(np.mean(hr_o)), "human_round_fraction_approx": float(np.mean(hr_a)),
            "seconds_oracle_mean": float(np.mean(t_o)), "seconds_approx_mean": float(np.mean(t_a)),
            "seeds": [SEED_AGGREGATE + i for i in range(n_seeds)]}
    out["worst_abs_rel_diff"] = max(abs(d["paired_rel_diff_mean"]) for d in out["per_wind"].values())
    out["worst_abs_rel_diff_animal"] = max(abs(d["animal_paired_rel_diff_mean"]) for d in out["per_wind"].values())
    return out


def verdict(ag: dict[str, Any], pilot: dict[str, Any], n_females: int = AGG_FEMALES) -> dict[str, Any]:
    """Per wind level: |paired relative difference| against the margin of that level's pilot."""
    margins = pilot["scales"][str(n_females)]
    per = {w: {"abs_rel_diff": abs(d["paired_rel_diff_mean"]), "abs_rel_diff_animal": abs(d["animal_paired_rel_diff_mean"]),
               "margin": margins[w]["margin"],
               "ok": bool(abs(d["paired_rel_diff_mean"]) <= margins[w]["margin"]
                          and abs(d["animal_paired_rel_diff_mean"]) <= margins[w]["margin"])}
           for w, d in ag["per_wind"].items()}
    return {"per_wind": per, "ok": all(v["ok"] for v in per.values())}


def engine_cost(ws: Workspace, species: str, model_path: str | Path, *, sizes: tuple[int, int] = (20_000, 200_000),
                winds_ms: tuple[float, ...] = (0.0, 3.0)) -> dict[str, Any]:
    """Wall time of the engine (mobility on, 2 threads) at two sizes, oracle against approx: the
    difference over the difference of sizes is the marginal cost of a female-day (the start-up cancels)."""
    out: dict[str, Any] = {"sizes": list(sizes), "threads": 2, "per_wind": {}}
    for w in winds_ms:
        t: dict[str, list[float]] = {"oracle": [], "approx": []}
        for n in sizes:
            scen = _scenario(ws, SEED_AGGREGATE, n, inseminated=True)
            for mode in ("oracle", "approx"):
                res = run_engine(ws, scen, species=species, wind_max_ms=w, mode=mode, debug=False,
                                 round_model=model_path if mode == "approx" else None)
                t[mode].append(res.seconds)
        d = float(sizes[1] - sizes[0])
        out["per_wind"][str(w)] = {
            "seconds": t, "us_per_female_day_oracle": 1e6 * (t["oracle"][1] - t["oracle"][0]) / d,
            "us_per_female_day_approx": 1e6 * (t["approx"][1] - t["approx"][0]) / d,
            "speedup_marginal": (t["oracle"][1] - t["oracle"][0]) / max(1e-9, t["approx"][1] - t["approx"][0])}
    return out
