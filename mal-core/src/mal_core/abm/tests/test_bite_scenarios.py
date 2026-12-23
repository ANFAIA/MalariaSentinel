"""Scenarios E28 and E-DF of the non-human bites (plan
individualization-calibracion-picaduras, stage C1).

* E28 adjusts ``species.<row>.p_animal`` against the field human fraction ``h``
  (objective B). It is an ADJUSTMENT: the test that its target equals
  ``1 - p_animal`` only says the YAML and the scenario were set together, never
  that the model reproduces the field.
* E-DF is the smoke gate of the rule D-F (no people, animals, rain): eggs and
  larvae appear.

The first block is engine-free (any platform); the second runs the binary
(darwin) through ``run_pool_scenario`` and reads the run manifest the engine
writes (mode, cascade version, seeds and the counters of the rounds).
"""

from __future__ import annotations

import json
import sys

import pytest
import yaml
from scenarios import harness as h

needs_binary = pytest.mark.skipif(
    not h.engine_available(), reason="the engine module mal_abm_state is not available")

FIELD_H = {"coluzzii": 0.40, "gambiae_ss": 0.42, "funestus": 0.89, "arabiensis": 0.32}


# --- engine-free -------------------------------------------------------------

def test_bite_ids_are_e28_and_e_df_and_e27_belongs_to_the_mobility_plan():
    assert h.BITE_IDS == ["E28", "E-DF"]
    assert h.MOBILITY_IDS == ["E27"]
    assert "E27" not in h.ALL_IDS + h.POOL_IDS + h.BITE_IDS       # E27 is the mobility plan's own id
    for sid in h.BITE_IDS + h.MOBILITY_IDS:
        assert (h.SCENARIOS_DIR / f"{sid}.json").exists()


def test_swarm_ids_are_e40_e41_e42_and_their_files_exist():
    assert h.SWARM_IDS == ["E40", "E41", "E42"]
    for sid in h.SWARM_IDS:
        assert (h.SCENARIOS_DIR / f"{sid}.json").exists()


def test_agent_generator_takes_groups_spread_and_male_fields():
    spec = {"id": "X", "agents": [], "agents_generate": [
        {"count": 3, "x": 100.0, "y": 100.0},
        {"count": 4, "x": 200.0, "y": 200.0, "spread_m": 10.0, "sex": "MALE", "swarm_site_id": 0},
        {"count": 1, "x": 5.0, "y": 5.0, "inseminated": True}]}
    out = h.expand_agent_generators(spec)
    assert "agents_generate" not in out and len(out["agents"]) == 8
    males = [a for a in out["agents"] if a["sex"] == "MALE"]
    assert len(males) == 4 and all(a["swarm_site_id"] == 0 and "state" not in a for a in males)
    assert all(((a["x"] - 200.0) ** 2 + (a["y"] - 200.0) ** 2) ** 0.5 <= 10.0 for a in males)
    assert out["agents"][-1]["inseminated"] is True
    assert h.expand_agent_generators(out) is out


def test_a_variant_may_bring_its_own_agent_generator():
    spec = {"id": "X", "agents": [], "agents_generate": {"count": 2, "x": 1.0, "y": 1.0},
            "variants": [{"label": "a"}, {"label": "b", "agents_generate": {"count": 5, "x": 1.0, "y": 1.0}}]}
    sizes = {lab: len(v["agents"]) for lab, v in h.expand_variants(spec)}
    assert sizes == {"a": 2, "b": 5}


def test_yaml_override_writes_a_list_and_the_tie_target_is_w_over_w_plus_pref():
    assert h._yaml_scalar([0.0, 1.0, 0.0, 0.0]) == "[0.0, 1.0, 0.0, 0.0]"
    text = h.set_constants_keys(h.CONSTANTS_YAML.read_text(), {"species.coluzzii.activity_weights": [0.0, 1.0, 0.0, 0.0]})
    assert yaml.safe_load(text)["species"]["coluzzii"]["activity_weights"] == [0.0, 1.0, 0.0, 0.0]
    cfg = yaml.safe_load(h.CONSTANTS_YAML.read_text())
    pref = cfg["species"]["coluzzii"]["pref"]["human"]
    t = h._target_of({"target_ref": {"tie_swarm_fraction": {"species": "coluzzii", "weight": 3.0}}})
    assert t == pytest.approx(3.0 / (3.0 + pref))


@pytest.mark.parametrize("scenario_id", ["E40", "E41", "E42"])
def test_swarm_scenarios_overrides_are_valid_configurations(tmp_path, scenario_id):
    from mal_core.config_validation import validate_model_config

    for _, v in h.expand_variants(h.load_spec(scenario_id)):
        path = h.write_pool_constants(tmp_path / "mc.yaml", v.get("config_overrides"))
        validate_model_config(path)


def test_agent_generator_expands_once_and_is_not_sent_to_the_engine():
    spec = h.load_spec("E28")
    assert spec["agents"] == [] and spec["agents_generate"]["count"] == 1000
    for _label, v in h.expand_variants(spec):
        assert len(v["agents"]) == 1000 and "agents_generate" not in v
        assert {a["state"] for a in v["agents"]} == {"HOST_SEEKING"}
        assert {a["sex"] for a in v["agents"]} == {"FEMALE"}
        assert "agents_generate" not in h._engine_spec(v, legacy=False)
        assert h.expand_agent_generators(v) is v              # a second expansion is a no-op
    (_, edf), = h.expand_variants(h.load_spec("E-DF"))
    assert len(edf["agents"]) == 100 and edf["humans"] == []   # N = 100 females, no people


def test_e28_targets_are_the_field_values_and_match_p_animal_of_the_yaml():
    spec = h.load_spec("E28")
    yaml_cfg = yaml.safe_load(h.CONSTANTS_YAML.read_text())["species"]
    targets = {e["variant"]: e for e in spec["expectations"] if e["kind"] == "metric_target"}
    assert set(targets) == set(FIELD_H)
    for row, field in FIELD_H.items():
        assert targets[row]["target"] == pytest.approx(field)
        assert targets[row]["metric"] == "h_given_human_round"
        # P_animal was set as 1 - h (plan section 4): they must move together
        assert yaml_cfg[row]["p_animal"] == pytest.approx(1.0 - field)
    assert spec["mode"] == "gate"
    labels = [lab for lab, _ in h.expand_variants(spec)]
    assert labels == ["coluzzii", "gambiae_ss", "funestus", "arabiensis", "jump30", "jump50"]


@pytest.mark.parametrize("scenario_id", ["E28"])
def test_every_config_override_is_a_valid_configuration(tmp_path, scenario_id):
    from mal_core.config_validation import validate_model_config

    for _, v in h.expand_variants(h.load_spec(scenario_id)):
        path = h.write_pool_constants(tmp_path / "mc.yaml", v.get("config_overrides"))
        validate_model_config(path)


def test_bite_metrics_condition_on_the_human_round():
    obs = {"eggs_by_day": [0, 5, 0], "larvae_by_day": [0, 0, 7],
           "run_manifest": {"rounds": {
               "female_days": 100, "human_rounds": 80, "split_animal": 30, "human_meals": 50,
               "df_encounters": 15, "jump_distance_sum_m": 600.0}}}
    m = h.bite_metrics(obs)
    assert m["h_given_human_round"] == pytest.approx(50 / 80)         # D-F bites are not in h
    assert m["non_human_meal_fraction"] == pytest.approx(45 / 95)
    assert m["mean_jump_distance_m"] == pytest.approx(20.0)
    assert m["eggs_max"] == 5.0 and m["larvae_max"] == 7.0 and m["eggs_end"] == 0.0


def test_config_overrides_of_the_default_route_are_honoured(tmp_path):
    import os

    with h._spec_constants({"species.coluzzii.p_animal": 0.0}, tmp_path):
        path = os.environ["MAL_MODEL_CONSTANTS"]
        assert yaml.safe_load(open(path).read())["species"]["coluzzii"]["p_animal"] == 0.0
    with h._spec_constants(None, tmp_path):                          # no overrides: untouched
        pass


# --- the engine --------------------------------------------------------------

@pytest.fixture(scope="module")
def synthetic_aoi():
    import os
    import subprocess

    script = h.REPO_ROOT / "mal-execution" / "scripts" / "make_synthetic_aoi.py"
    cmd = [sys.executable, str(script), "--out", str(h.DATA_ROOT / h.AOI_SLUG), "--scenario", "E00"]
    if os.environ.get("MAL_SYNTHETIC_SRC"):
        cmd += ["--src", os.environ["MAL_SYNTHETIC_SRC"]]
    subprocess.run(cmd, check=True, cwd=h.REPO_ROOT, capture_output=True)


def _run(scenario_id):
    pvs = h.run_pool_scenario(scenario_id)
    return pvs, h.write_pool_reports(pvs)


@needs_binary
def test_e28_gate_the_human_fraction_of_each_species_is_within_the_field_band(synthetic_aoi):
    pvs, report = _run("E28")
    assert h.exit_code(report) == 0, json.dumps(
        {k: [e for e in v["expectations"] if e["status"] == "fail"] for k, v in report.items()})
    gates = [e for v in report.values() for e in v["expectations"] if e["status"] == "pass"]
    assert len(gates) == 4                                           # one per species row
    by = {pv.variant: pv.aggregate for pv in pvs}
    for sp in FIELD_H:
        assert by[sp]["human_round_fraction"]["mean"] == 1.0         # the person is 5 m away: every round is human
        assert by[sp]["df_encounters"]["mean"] == 0.0                # no D-F bite is in h
    # the species of the run is the row: funestus is far more anthropophilic than arabiensis
    assert by["funestus"]["h_given_human_round"]["mean"] > 2 * by["arabiensis"]["h_given_human_round"]["mean"]


@needs_binary
def test_e28_jump_sensitivity_30_versus_50_m(synthetic_aoi):
    pvs, _ = _run("E28")
    by = {pv.variant: pv.aggregate for pv in pvs}
    # mean distance of a uniform disc of radius R is 2R/3
    assert by["jump30"]["mean_jump_distance_m"]["mean"] == pytest.approx(20.0, abs=1.0)
    assert by["jump50"]["mean_jump_distance_m"]["mean"] == pytest.approx(100.0 / 3.0, abs=1.5)
    # the jump does not change who bites whom: same seeds, same split
    assert by["jump30"]["h_given_human_round"]["mean"] == by["jump50"]["h_given_human_round"]["mean"]


@needs_binary
def test_e_df_gate_eggs_and_larvae_appear_with_animals_and_no_people(synthetic_aoi):
    pvs, report = _run("E-DF")
    assert h.exit_code(report) == 0
    (pv,) = pvs
    assert pv.aggregate["eggs_max"]["mean"] > 0 and pv.aggregate["larvae_max"]["mean"] > 0
    assert pv.aggregate["human_meals"]["mean"] == 0                    # no people at all
    assert pv.aggregate["df_encounters"]["mean"] > 0                   # the females fed on animals
    assert pv.aggregate["human_rounds"]["mean"] == 0


@needs_binary
def test_run_manifest_records_mode_model_cascade_version_and_seed(synthetic_aoi):
    """Stage C2: the default mode is ``approx`` with the shipped model of the species."""
    (run,) = h.run_scenario("E00", out_root=h.CHECK_DIR / "_manifest")
    m = run.observed["run_manifest"]
    assert m["heuristic_mode"] == "approx" and m["heuristic_model"].startswith(("tree:", "logistic:"))
    assert m["cascade_version"] == "cascade-paso8c-v1+mobility-2d" and len(m["cascade_params_hash"]) == 16
    assert m["seed"] == int(run.spec["seed"])
    assert m["species"] == "coluzzii" and "micro_seed" in m
    assert m["non_human_bites"]["animal_jump_radius_m"] == 50.0
    assert m["rounds"]["female_days"] == m["rounds"]["human_rounds"] + m["rounds"]["no_human_rounds"]
    assert m["rounds"]["oracle_human_rounds"] == 0                    # the truth is only known in oracle mode


@needs_binary
def test_oracle_mode_records_no_model_and_the_truth(synthetic_aoi):
    spec = {**h.load_spec("E00"), "config_overrides": {"host_seeking.heuristic_mode": "oracle"}}
    out = h.CHECK_DIR / "_oracle"
    with h._spec_constants(spec["config_overrides"], out / "_constants"):
        h._run_engine_once("E00", None, spec, h._engine_spec(spec, legacy=False), out, h.DATA_ROOT, True, 6, False)
    m = json.loads(next(out.glob("*_run_manifest.json")).read_text())
    assert m["heuristic_mode"] == "oracle" and m["heuristic_model"] is None
    assert m["rounds"]["oracle_human_rounds"] == m["rounds"]["human_rounds"]


@needs_binary
def test_approx_without_a_valid_model_is_refused_with_a_clear_message(synthetic_aoi, tmp_path):
    """``approx`` is never run on an invented q: with no model file, or with a model trained for
    another cascade (here: the run has the daily mobility off, the shipped models were trained with it
    on), the run stops and says why."""
    spec = h.load_spec("E00")
    out = h.CHECK_DIR / "_approx"
    with h._spec_constants({"mobility.out_radius_person_m": 0.0}, out / "_constants"):
        with pytest.raises(RuntimeError, match="trained for another run: cascade_version"):
            h._run_engine_once("E00", None, spec, h._engine_spec(spec, legacy=False),
                               out, h.DATA_ROOT, True, 6, False)


# --- E27 (plan individualization-paso-2d, section 7.3): mobility, informative ----

def test_e27_spec_has_two_arms_ten_replicas_and_per_replica_people():
    spec = h.load_spec("E27")
    assert spec["mode"] == "report"                              # informative: it never fails a run
    assert spec["seeds"] == list(range(20261202, 20261212)) and spec["replicas"] == 10
    assert spec["humans_generate"]["count"] == 100_000 and spec["humans_generate"]["per_replica"]
    arms = {lab: v for lab, v in h.expand_variants(spec)}
    assert list(arms) == ["control", "treatment"]
    # the control arm is the mechanism off; the treatment keeps the shipped constants
    assert spec["variants"][0]["config_overrides"] == {"mobility.out_radius_person_m": 0.0,
                                                       "host_seeking.heuristic_mode": "oracle"}   # no trained q without the mobility
    assert spec["variants"][1]["config_overrides"] == {}
    for v in arms.values():
        assert v["humans"] == []                                 # drawn per replica, not at expansion
        assert len(v["agents"]) == 1000
        assert "humans_generate" not in h._engine_spec(v, legacy=False)
    assert "seed" not in spec["humans_generate"]                 # drawn from the master seed
    people = h.generate_humans(spec["humans_generate"], 7)
    assert len(people) == 100_000
    assert people == h.generate_humans(spec["humans_generate"], 7)   # same master seed, same layout
    assert people != h.generate_humans(spec["humans_generate"], 8)
    with pytest.raises(ValueError, match="removed key"):
        h.generate_humans({**spec["humans_generate"], "seed": 7}, 7)


def test_e27_a_fixed_layout_expands_once():
    spec = {**h.load_spec("E27"), "humans_generate": {"count": 5, "width_m": 10.0, "height_m": 10.0}}
    (_, once), (_, _) = h.expand_variants(spec)
    assert len(once["humans"]) == 5
    assert h.expand_human_generators(once) is once               # expanding twice must not double


def test_e27_concentration_metrics():
    import pandas as pd

    bites = pd.DataFrame({
        "host": ["HUMAN"] * 6 + ["OTHER"],
        "human_id": [1, 1, 1, 2, 2, 3, -1],
        "row": [9, 9, 9, 9, 9, 9, 9], "col": [0, 0, 0, 0, 0, 0, 0],
        "x_m": [10.0, 10.0, 10.0, 20.0, 1500.0, 30.0, 0.0],      # one bite is in the next cell east
        "y_m": [10.0, 10.0, 10.0, 10.0, 10.0, 10.0, 0.0],
    })
    m = h.concentration_metrics(bites)
    assert m["human_bites"] == 6 and m["people_bitten"] == 3
    assert m["s_top10"] == pytest.approx(1.0)                    # three people: all inside the top ten
    assert m["bites_outside_home_cell_fraction"] == pytest.approx(1 / 6)
    assert h.concentration_metrics(bites.iloc[:0]) == {"human_bites": 0.0}


def test_e27_study_reads_the_pre_registered_predictions():
    def pv(label, values):
        return h.PoolVariantRun("E27", label, {}, aggregate={
            "s_top10": {"mean": sum(values) / len(values), "values": values}})

    study = h.mobility_study([pv("control", [0.9, 0.92, 0.88]), pv("treatment", [0.80, 0.82, 0.78])])
    assert study["valid_s_control_ge_0.50"] and study["plan_7_3_reading"] == "descent"
    assert study["treatment_ge_0.9_control"] is False
    flat = h.mobility_study([pv("control", [0.9, 0.92, 0.88]), pv("treatment", [0.9, 0.91, 0.89])])
    assert flat["plan_7_3_reading"] == "no_descent" and flat["treatment_ge_0.9_control"] is True
    assert h.mobility_study([pv("control", [0.5])])["status"] == "pending"


@needs_binary
def test_e27_runs_both_arms_and_reports_s(synthetic_aoi):
    pvs = h.run_pool_scenario("E27", enable_transmission=True, debug=True, max_replicas=3)
    report = h.write_pool_reports(pvs)
    assert h.exit_code(report) == 0                              # report mode: it cannot fail
    study = h.mobility_study(pvs)
    assert study["status"] == "ok"
    assert study["valid_s_control_ge_0.50"], study               # the precondition of the plan
    by = {pv.variant: pv.aggregate for pv in pvs}
    assert by["control"]["bites_outside_home_cell_fraction"]["mean"] == 0.0     # nobody moves
    assert by["treatment"]["bites_outside_home_cell_fraction"]["mean"] > 0.0    # somebody was bitten away from home
    # nothing in this arm may be a gate: the pre-registered readings are informative
    assert (h.CHECK_DIR / "_pools" / "E27.study.json").exists()


def _swarm_run(scenario_id):
    pvs = h.run_pool_scenario(scenario_id, debug=True)
    return pvs, h.write_pool_reports(pvs)


@needs_binary
def test_e40_gate_depth_of_band_tie_roulette_and_swarm_window(synthetic_aoi):
    """GATE (Paso 8c, E40; plan §4.1 option A). Tie: the swarm is chosen with w / (w + pref.human);
    the deeper band wins; outside the window and for an inseminated female there is no swarm."""
    pvs, report = _swarm_run("E40")
    assert h.exit_code(report) == 0, json.dumps(
        {k: [e for e in v["expectations"] if e["status"] == "fail"] for k, v in report.items()})
    passed = [e for v in report.values() for e in v["expectations"] if e["status"] == "pass"]
    assert len(passed) == 6                                              # one per variant
    by = {pv.variant: pv.aggregate for pv in pvs}
    assert by["tie_w3"]["swarm_fraction"]["mean"] > by["tie"]["swarm_fraction"]["mean"] + 0.2
    assert by["outside_window"]["swarm_arrivals"]["mean"] == 0
    assert by["outside_window"]["human_landings"]["mean"] == 10000    # all of them bite the person, at night
    assert by["outside_window"]["human_landings_evening"]["mean"] == 0
    assert by["inseminated"]["uninseminated_fraction_d1"]["mean"] == 0.0


@needs_binary
def test_e41_report_first_action_depends_on_the_weight_of_the_swarm(synthetic_aoi):
    """REPORT (Paso 8c, E41; plan 4.1 and 8.1). The night-1 choice of a newly emerged female between a
    house and a swarm is ONE roulette (swarm with probability w / (w + pref.human)) followed by the
    insemination of the female at the swarm (1 - (1 - q)^M). The fraction that mates before its first
    bite must follow that product; it grows with swarm_attraction_weight, it moves little with
    male_detection_q inside its band and it saturates with the number of males. A female that bit first
    does come back to the swarm on a later night (the swarm-only flight of the females that are not
    host seeking), so not every mating is a first action. The 0.49 of Charlwood 2003 (females not yet
    inseminated at their first blood meal) is reported as a mismatch, not asserted."""
    pvs, report = _swarm_run("E41")
    assert h.exit_code(report) == 0
    by = {pv.variant: pv.aggregate for pv in pvs}
    frac = {k: by[k]["first_mating_fraction"]["mean"] for k in by}
    of_mated = {k: by[k]["first_mating_of_mated"]["mean"] for k in by}
    # The weight is the lever of the night-1 choice:
    assert frac["w0_25"] < frac["default"] < frac["w4"]
    # q inside its band (Diabate 2009, sigma 0.5-0.9) and the males past saturation move it little:
    assert frac["q_low"] <= frac["default"] + 0.01 and frac["default"] <= frac["q_high"] + 0.01
    assert frac["males1500"] - frac["default"] < 0.1
    # The closed form of the choice (pref.human 0.99, q 0.00706, 300 males; the keys of the variants):
    for label, w, q, m in (("default", 1.0, 0.00706, 300), ("w0_25", 0.25, 0.00706, 300), ("w4", 4.0, 0.00706, 300),
                           ("q_low", 1.0, 0.0064, 300), ("q_high", 1.0, 0.0077, 300), ("males1500", 1.0, 0.00706, 1500)):
        expected = w / (w + 0.99) * (1.0 - (1.0 - q) ** m)
        assert abs(frac[label] - expected) < 0.04, (label, frac[label], expected)
    # The quantity of Charlwood 2003, Table 1 (among the females at their first blood meal, the fraction not yet
    # inseminated) is a different one from "fraction that mates first": it is reported, over the ten declared seeds.
    entries = h.compute_mismatches(h.load_spec("E41"), [r.observed["metrics"] for r in pvs[0].runs],
                                   [int(r.spec["seed"]) for r in pvs[0].runs])
    (entry,) = entries
    assert entry["simulated"]["n"] == 10 and 0.0 <= entry["simulated"]["mean"] <= 1.0
    h.write_mismatch("E41", entries)
    out = h.CHECK_DIR / "E41_first_action_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"first_mating_fraction": frac, "first_mating_of_mated": of_mated}, indent=2))


@needs_binary
def test_e42_report_the_queue_of_uninseminated_females(synthetic_aoi):
    """REPORT (Paso 8c, E42; plan 4.1 and 8.1). The queue of a cohort of newly emerged females
    (all seeded at age 0, so the day of the run is the age of the female). It reports, it does not
    gate: the references are in the catalogue entry. What it checks is the mechanism: in the village
    some females mate; with no swarm site within swarm_olfactory_radius_m nobody does; and the queue
    depends on the reach of the females (the variant with the bands at their top mates more)."""
    pvs, report = _swarm_run("E42")
    assert h.exit_code(report) == 0
    by = {pv.variant: pv.aggregate for pv in pvs}
    assert by["village"]["mated_females"]["mean"] > 0
    assert by["village"]["uninseminated_fraction_d14"]["mean"] < 1.0
    # Pool beyond the olfactory band of every site: the mating falls by an order of magnitude. It is not zero:
    # the females are spread over 120 m, a few start near a site (and the males choose their site by the females
    # they reach on day 1), and the females that bit wander in the swarm window and some reach a site. Arrivals
    # are not asserted either: they land on sites that mostly have no male.
    assert by["isolated_pool"]["mated_females"]["mean"] < 0.1 * by["village"]["mated_females"]["mean"]
    assert by["isolated_pool"]["uninseminated_fraction_d14"]["mean"] > by["village"]["uninseminated_fraction_d14"]["mean"]
    # The reach of the females is the lever of the queue under the male-detection rule (plan 8.1):
    assert by["reach_top"]["mated_females"]["mean"] > by["village"]["mated_females"]["mean"]
    assert by["reach_top"]["uninseminated_fraction_d14"]["mean"] < by["village"]["uninseminated_fraction_d14"]["mean"]
    out = h.CHECK_DIR / "E42_queue_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({k: {m: v["mean"] for m, v in a.items() if m.startswith(("unins", "mated", "bites", "tail", "swarm"))}
                               for k, a in by.items()}, indent=2))
