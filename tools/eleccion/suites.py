"""Definicion de los brazos de las suites de medicion (cada brazo = una variante de E27)."""
from __future__ import annotations

import copy

import lib


def apply_arm(spec: dict, arm: dict) -> dict:
    spec = copy.deepcopy(spec)
    cl = arm.get("clusters")
    if cl:   # K origin points uniform in a disc of radius R, m females each (deterministic layout)
        import math
        import numpy as np
        rng = np.random.default_rng(int(cl.get("seed", 77)))
        K, m, R = int(cl["K"]), int(cl["m"]), float(cl["R"])
        r = R * np.sqrt(rng.random(K))
        th = 2 * math.pi * rng.random(K)
        spec["agents"] = []
        spec["agents_generate"] = [{"count": m, "x": round(5000 + float(r[i] * math.cos(th[i])), 1),
                                    "y": round(5000 + float(r[i] * math.sin(th[i])), 1), "sex": "FEMALE",
                                    "state": "HOST_SEEKING", "age_days": 0} for i in range(K)]
        spec = lib.h.expand_agent_generators(spec)
    ag = arm.get("agents")
    if ag:
        spec["agents"] = []
        spec["agents_generate"] = {"count": ag["count"], "x": ag.get("x", 5000.0), "y": ag.get("y", 5000.0),
                                   "spread_m": ag.get("spread_m", 0.0), "sex": "FEMALE",
                                   "state": "HOST_SEEKING", "age_days": 0}
        spec = lib.h.expand_agent_generators(spec)
    if arm.get("days"):
        spec["days"] = int(arm["days"])
        spec["rain_series_mm"] = [5.0] * int(arm["days"])
    if arm.get("n_people") is not None:
        spec["humans_generate"] = {**spec["humans_generate"], "count": int(arm["n_people"])}
    if arm.get("humans_window"):
        w = arm["humans_window"]
        spec["humans_generate"] = {**spec["humans_generate"], "width_m": w[0], "height_m": w[1]}
    return spec


def A(name, base="control", overrides=None, **kw):
    ov = {"host_seeking.heuristic_mode": "oracle", "mobility.out_radius_person_m": 0.0}
    ov.update(overrides or {})
    return {"name": name, "base": base, "overrides": ov, **kw}


def suite_ref():
    """Reference arms: E27 control and treatment as shipped (approx), and the oracle twin."""
    return [
        {"name": "C0_e27_control", "base": "control",
         "overrides": {"mobility.out_radius_person_m": 0.0, "host_seeking.heuristic_mode": "oracle"}},
        {"name": "T0_e27_treatment", "base": "treatment", "overrides": {}},
        {"name": "T0o_mobility_oracle", "base": "treatment", "overrides": {"host_seeking.heuristic_mode": "oracle"}},
    ]


SP = "species.coluzzii."


def suite_start():
    """Start-site: the same 1000 females, from a point (E27) to a disc of radius spread_m; control and mobility."""
    out = []
    for sp in (0, 100, 300, 600, 1000, 2000, 3000):
        out.append(A(f"start{sp:04d}_ctl", agents={"count": 1000, "spread_m": float(sp)}))
        out.append(A(f"start{sp:04d}_mob", agents={"count": 1000, "spread_m": float(sp)},
                     overrides={"mobility.out_radius_person_m": 1000.0}))
    return out


def suite_density():
    out = []
    for n in (100000, 50000, 30000, 10000, 3000, 1500):
        out.append(A(f"N{n:06d}_pt", n_people=n))
        out.append(A(f"N{n:06d}_sp1000", n_people=n, agents={"count": 1000, "spread_m": 1000.0}))
    return out


def suite_sense():
    out = []
    for co2 in (30, 50, 75, 100, 150, 200):
        ov = {SP + "co2_activation_radius_m": float(co2)}
        if co2 > 100:
            ov[SP + "exploration_range_m"] = float(co2)
        olf = min(50.0, float(co2))
        ov[SP + "olfactory_radius_m"] = olf
        out.append(A(f"co2_{co2:03d}", overrides=ov))
    for olf in (10, 20, 30, 50, 70, 100):
        ov = {SP + "olfactory_radius_m": float(olf)}
        if olf > 100:
            ov[SP + "co2_activation_radius_m"] = float(olf)
        out.append(A(f"olf_{olf:03d}", overrides=ov))
    return out


def suite_flight():
    out = []
    for cap in (150, 300, 590, 1200, 2400):
        out.append(A(f"cap{cap:04d}", overrides={SP + "daily_move_capacity_m": float(cap),
                                             SP + "directed_flight_budget_h": cap / 0.3375 / 3600.0}))
    for st in (10, 25, 50, 100):
        out.append(A(f"step{st:03d}", overrides={SP + "exploration_step_m": float(st)}))
    for c in (0.0, 0.5, 0.9):
        out.append(A(f"corr{int(c*10):02d}", overrides={SP + "exploration_step_correlation": c}))
    for q in (0.0, 0.1, 0.3, 0.6):
        out.append(A(f"cast{int(q*10):02d}", overrides={SP + "casting_probability": q}))
    for dev in (0.0, 30.0, 90.0):
        out.append(A(f"dev{int(dev):03d}", overrides={SP + "anemotaxis_deviation_deg": dev}))
    return out


def suite_wind():
    return [A("wind_none"),
            A("wind_weak", scenario_id="E19"),
            A("wind_strong", scenario_id="E18")]


def suite_mob():
    out = []
    for r in (0, 100, 300, 1000, 3000):
        out.append(A(f"mobR{r:04d}", overrides={"mobility.out_radius_person_m": float(r)}))
    allf = {f"mobility.out_fraction.{p}.{s}": 0.5 for p in ("DAY", "EVENING", "NIGHT", "DAWN") for s in ("female", "male")}
    out.append(A("mob_all50", overrides={"mobility.out_radius_person_m": 1000.0, **allf}))
    ev = {f"mobility.out_fraction.EVENING.{s}": 0.9 for s in ("female", "male")}
    out.append(A("mob_ev90", overrides={"mobility.out_radius_person_m": 1000.0, **ev}))
    return out


def suite_cycle():
    out = []
    for cyc, first in ((1.0, 2.0), (2.0, 4.0), (4.0, 6.0)):
        out.append(A(f"cycle{int(cyc)}", overrides={"gonotrophic.cycle_duration_days": cyc, "gonotrophic.first_cycle_days": first}))
    for rest in (0.5, 1.0):
        out.append(A(f"rest{int(rest*10):02d}", overrides={"gonotrophic.resting_duration_days": rest}))
    return out


def suite_phase():
    out = []
    for nm, w in (("eve", [0.0, 1.0, 0.0, 0.0]), ("night", [0.0, 0.0, 1.0, 0.0]), ("flat", [0.25, 0.25, 0.25, 0.25]),
                  ("ref", [0.0, 0.255, 0.48, 0.265])):
        out.append(A(f"act_{nm}", overrides={SP + "activity_weights": w}))
        out.append(A(f"act_{nm}_mob", overrides={SP + "activity_weights": w, "mobility.out_radius_person_m": 1000.0}))
    return out


def suite_gen2():
    return [A("g2_ctl", days=60), A("g2_mob", days=60, overrides={"mobility.out_radius_person_m": 1000.0}),
            A("g2_ctl_spread1000", days=60, agents={"count": 1000, "spread_m": 1000.0})]


def suite_village():
    out = []
    F = 200000
    for m in (1, 10, 100, 1000):
        K = F // m
        for mob in (False, True):
            ov = {"mobility.out_radius_person_m": 1000.0} if mob else {}
            out.append(A(f"vil_m{m:04d}_{'mob' if mob else 'ctl'}", overrides=ov, days=15,
                         clusters={"K": K, "m": m, "R": 3000.0}, risk_center=(5000.0, 5000.0, 1500.0)))
    return out


def suite_fact():
    out = []
    for st in (0, 1000):
        for mob in (0, 1):
            for n in (100000, 10000):
                ov = {"mobility.out_radius_person_m": 1000.0} if mob else {}
                out.append(A(f"f_st{st:04d}_mob{mob}_N{n//1000:03d}k", overrides=ov, n_people=n,
                             agents={"count": 1000, "spread_m": float(st)}))
    return out


def suite_vdiag():
    """Village diagnostics (m = 1): which cell-level ingredient adds over-dispersion beyond the geometry."""
    kw = dict(days=15, clusters={"K": 200000, "m": 1, "R": 3000.0}, risk_center=(5000.0, 5000.0, 1500.0))
    return [A("vd_ref", **kw),
            A("vd_no_animal", overrides={SP + "p_animal": 0.0}, **kw),
            A("vd_no_animal_pref", overrides={SP + "p_animal": 0.0, SP + "pref": {"human": 1.0, "cattle": 0.0, "goat": 0.0, "sheep": 0.0, "wildlife": 0.0}}, **kw)]


SUITES = {"vdiag": suite_vdiag, "fact": suite_fact, "village": suite_village, "gen2": suite_gen2, "ref": suite_ref, "start": suite_start, "density": suite_density, "sense": suite_sense,
          "flight": suite_flight, "wind": suite_wind, "mob": suite_mob, "cycle": suite_cycle, "phase": suite_phase}
