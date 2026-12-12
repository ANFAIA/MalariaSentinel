"""The q calibration package (plan individualization-calibracion-picaduras, stage C2).

The first block is engine-free (design, arrangements, models, metrics, Pareto); the second runs the
binary (darwin): parity of the Python models with the C++ ones, the refusal of a model trained for
another cascade, and a tiny end-to-end run of the package.
"""
from __future__ import annotations

import json
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from mal_core.abm.calibration.q_package import design, metrics, models, sweep
from mal_core.abm.calibration.q_package import people as ppl
from mal_core.abm.calibration.q_package.engine_io import (
    REPO_ROOT, Workspace, constants_text, run_engine, scenario_spec)

needs_binary = pytest.mark.skipif(sys.platform != "darwin", reason="the mal_abm_state module is built for darwin")
GROUPS = {"coluzzii": ("coluzzii",), "gambiae_ss": ("gambiae_ss", "funestus")}


# --- design -------------------------------------------------------------------------------------

def test_latin_hypercube_has_one_point_per_stratum_on_every_axis():
    pts = design.latin_hypercube(50, 3, np.random.default_rng(1))
    for j in range(3):
        assert sorted((pts[:, j] * 50).astype(int)) == list(range(50))


def test_layouts_are_deterministic_and_rows_of_a_group_take_turns():
    a = design.layouts_for("train", 12, GROUPS, design.SEED_TRAIN)
    b = design.layouts_for("train", 12, GROUPS, design.SEED_TRAIN)
    assert a == b and len(a) == 24
    assert [s.species for s in a if s.layout_id.startswith("train-gambiae_ss")][:4] == [
        "gambiae_ss", "funestus", "gambiae_ss", "funestus"]
    dens = [s.density_per_km2 for s in a if s.layout_id.startswith("train-coluzzii")]
    assert 1.0 <= min(dens) and max(dens) <= design.DENSITY_MAX_PER_KM2
    assert np.log10(max(dens)) > 4.0 and np.log10(min(dens)) < 0.5      # the log scale is covered


def test_the_test_partition_uses_reserved_seeds_no_training_or_pilot_run_touches():
    train = design.layouts_for("train", 40, GROUPS, design.SEED_TRAIN)
    lhs = design.layouts_for("test_lhs", 20, GROUPS, design.SEED_TEST_LHS)
    accra = design.accra_layouts(GROUPS, (0.0, 3.0), 2)
    seeds = {n: {s.run_seed for s in v} for n, v in {"train": train, "lhs": lhs, "accra": accra}.items()}
    assert not (seeds["train"] & seeds["lhs"]) and not (seeds["train"] & seeds["accra"])
    assert not (seeds["lhs"] & seeds["accra"])
    blocks = [design.SEED_TRAIN, design.SEED_TEST_LHS, design.SEED_TEST_ACCRA, design.SEED_PILOT, design.SEED_AGGREGATE]
    assert len(set(blocks)) == 5 and all(b2 - b1 >= 1_000_000 for b1, b2 in zip(blocks, blocks[1:]))
    # the layouts of the test are not the layouts of training either
    assert not ({s.layout_seed for s in train} & {s.layout_seed for s in lhs})


def test_wind_scale_is_off_below_the_threshold_and_reaches_the_maximum():
    assert design.wind_from_unit(0.1) == 0.0
    assert design.wind_from_unit(0.9999) == pytest.approx(design.WIND_MAX_MS, rel=1e-3)


# --- arrangements -------------------------------------------------------------------------------

def _spec(density, clustering, seed=3):
    return design.LayoutSpec("t", "train", "coluzzii", density, clustering, 0.0, seed, 1)


def test_synthetic_people_follow_the_density_and_stay_inside_the_aoi():
    p = ppl.synthetic_people(_spec(400.0, 0.3))
    assert abs(len(p) - 400 * 2.25) <= 1
    assert p.min() >= ppl.MARGIN_M and p.max() <= design.AOI_SIDE_M - ppl.MARGIN_M
    assert np.array_equal(p, ppl.synthetic_people(_spec(400.0, 0.3)))     # same seed, same layout


def test_clustering_raises_the_dispersion_of_the_counts_per_cell():
    def dispersion(c):
        p = ppl.synthetic_people(_spec(800.0, c, seed=9))
        h, _, _ = np.histogram2d(p[:, 0], p[:, 1], bins=15)        # ~100 m cells over the window
        h = h[h.sum(axis=1) > 0][:, h.sum(axis=0) > 0]
        return h.var() / h.mean()

    assert dispersion(1.0) > 2.0 * dispersion(0.0)


def test_female_positions_stratify_the_distance_to_the_arrangement():
    spec = design.LayoutSpec("t", "train", "coluzzii", 200.0, 0.2, 0.0, 5, 1, positions=50)
    people = ppl.synthetic_people(spec)
    pos = ppl.female_positions(people, spec)
    assert pos.shape == (50, 2)
    from scipy.spatial import cKDTree

    d, _ = cKDTree(people).query(pos)
    assert d.min() < 25.0 and np.median(d) < design.FEMALE_DISTANCE_MAX_M      # near and far positions both


# --- models and metrics ---------------------------------------------------------------------------

def _frame(n=400, seed=0):
    rng = np.random.default_rng(seed)
    n300 = rng.integers(0, 60, n)
    d = np.where(n300 == 0, -1.0, rng.uniform(1, 300, n))
    df = pd.DataFrame({f"n{r}": np.minimum(n300, rng.integers(0, 60, n) * (r / 300.0)).astype(int)
                       for r in models.RADII})
    df["n300"] = n300
    df["d"], df["crowd"] = d, rng.uniform(0, 3, n)
    df["wu"], df["wv"], df["animals_km2"] = rng.normal(0, 1, n), rng.normal(0, 1, n), rng.uniform(0, 3000, n)
    p = 1 / (1 + np.exp(-(1.5 * np.log1p(df["n300"]) - 3.0)))
    df["k"] = 30
    df["k_truth"] = rng.binomial(30, p)
    df["layout_id"] = [f"L{i // 8}" for i in range(n)]
    return df


def test_features_follow_the_cpp_vocabulary():
    df = pd.DataFrame({"n50": [0], "n70": [1], "n100": [3], "n150": [7], "n200": [7], "n250": [9], "n300": [12],
                       "d": [40.0], "crowd": [2.5], "wu": [3.0], "wv": [4.0], "animals_km2": [99.0]})
    got = models.feature_columns(df, ["ln_n_100", "ln_n_300", "d_near", "crowd", "wind_speed", "ln_animals"], 200.0)
    np.testing.assert_allclose(got[0], [np.log1p(3), np.log1p(12), 0.2, 2.5, 5.0, np.log1p(99)])
    df["d"] = -1.0                                             # nobody: the cap, as in C++
    assert models.feature_columns(df, ["d_near"], 200.0)[0, 0] == 1.0


def test_feature_sets_name_the_radii_and_the_variables():
    fs = models.FeatureSet(100, wind=True, animals=False)
    assert fs.names == ["ln_n_50", "ln_n_70", "ln_n_100", "d_near", "crowd", "wind_u", "wind_v", "wind_speed"]
    assert fs.label == "R100+wind"
    assert len(sweep.grid()) == 7 * 2 * 2


def test_logistic_recovers_a_logistic_truth_and_tree_and_table_beat_a_constant():
    df = _frame(2000)
    fs = models.FeatureSet(300, wind=False, animals=False)
    base = models.log_loss(df["k_truth"].to_numpy(float), df["k"].to_numpy(float),
                           np.full(len(df), df["k_truth"].sum() / df["k"].sum()))
    for fam in models.FAMILIES:
        m = models.fit_family(fam, fs, df)
        q = m.predict(df)
        assert np.all((q > 0) & (q < 1))
        assert models.log_loss(df["k_truth"].to_numpy(float), df["k"].to_numpy(float), q) < 0.8 * base, fam
    assert models.fit_family("logistic", fs, df).coef[0] != 0.0


def test_ece_is_zero_for_a_calibrated_q_and_large_for_a_biased_one():
    rng = np.random.default_rng(2)
    q = rng.uniform(0.05, 0.95, 4000)
    k = np.full(4000, 30.0)
    truth = rng.binomial(30, q).astype(float)
    assert metrics.ece(truth, k, q) < 0.01
    assert metrics.ece(truth, k, np.clip(q + 0.15, 0, 1)) > 0.1
    assert metrics.aggregate_error(truth, k, q) == pytest.approx(0.0, abs=0.01)


def test_group_folds_never_split_a_layout_and_cover_everything():
    ids = np.array([f"L{i // 5}" for i in range(100)])
    folds = sweep.group_folds(ids, 5)
    assert sorted(np.concatenate(folds)) == list(range(100))
    for f in folds:
        assert set(ids[f]).isdisjoint(set(np.delete(ids, f)))


def test_pareto_front_and_the_one_percent_rule():
    rows = pd.DataFrame({"label": list("abcde"), "family": "logistic",
                         "cost_ns": [100, 200, 300, 400, 250], "test_log_loss": [0.60, 0.50, 0.495, 0.49, 0.55]})
    mask = sweep.pareto_front(rows)
    assert list(mask) == [True, True, True, True, False]                 # e is dominated by b
    rec = sweep.recommend(rows[mask])
    assert rec["label"] == "d"          # 0.495 is NOT within 1 % of 0.49 (limit 0.4949): only d is
    rows.loc[2, "test_log_loss"] = 0.494
    assert sweep.recommend(rows[sweep.pareto_front(rows)])["label"] == "c"


def test_choose_family_takes_the_simplest_within_the_tolerance_of_the_best_cv():
    fs = models.FeatureSet(100, False, False)
    mk = lambda fam, cv, n: sweep.Point("g", fs, fam, cv, n, {})
    pts = [mk("table", 0.401, 200), mk("logistic", 0.404, 9), mk("tree", 0.400, 27)]
    assert sweep.choose_family(pts).family == "logistic"                 # 0.404 <= 0.400 * 1.01
    pts = [mk("table", 0.401, 200), mk("logistic", 0.450, 9), mk("tree", 0.400, 27)]
    assert sweep.choose_family(pts).family == "tree"


def test_constants_text_sets_a_key_and_refuses_a_missing_one():
    assert 'default_species: "funestus"' in constants_text({"species.default_species": "funestus"})
    with pytest.raises(KeyError):
        constants_text({"species.nonexistent_key": 1})


# --- the engine -----------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def ws(tmp_path_factory):
    import os

    src = REPO_ROOT / "runs" / "synthetic" / "accra-synth-10x10"
    if not (src / "manifest.json").exists():
        script = REPO_ROOT / "mal-execution" / "scripts" / "make_synthetic_aoi.py"
        cmd = [sys.executable, str(script), "--out", str(src), "--scenario", "E00"]
        if os.environ.get("MAL_SYNTHETIC_SRC"):
            cmd += ["--src", os.environ["MAL_SYNTHETIC_SRC"]]
        subprocess.run(cmd, check=True, cwd=REPO_ROOT, capture_output=True)
    return Workspace.create(tmp_path_factory.mktemp("qpkg"), src)


def _small_scenario(seed=11, n_f=300):
    rng = np.random.default_rng(4)
    people = np.column_stack([rng.uniform(4500, 5500, 150), rng.uniform(4500, 5500, 150)])
    fem = np.column_stack([rng.uniform(4300, 5700, n_f), rng.uniform(4300, 5700, n_f)])
    return scenario_spec(seed, 1, fem, people), people


@needs_binary
def test_the_oracle_logs_the_inputs_and_the_truth_of_every_female_day(ws):
    spec, _ = _small_scenario()
    res = run_engine(ws, spec, species="coluzzii", wind_max_ms=0.0, mode="oracle")
    ref = res.reference
    assert len(ref["uid"]) == 300 and set(np.unique(ref["truth"])) <= {0, 1}
    assert ref["inputs"].shape == (300, 12) and (ref["inputs"][:, 6] >= ref["inputs"][:, 0]).all()
    m = res.manifest
    assert m["heuristic_mode"] == "oracle" and m["cascade_version"] == "cascade-paso8c-v1+mobility-2d"
    assert len(m["cascade_params_hash"]) == 16


@needs_binary
@pytest.mark.parametrize("family", ["logistic", "tree"])
def test_the_cpp_model_gives_the_q_of_the_python_model(ws, tmp_path, family):
    """Parity: the model file written by the package, loaded by the engine in approx mode, gives (to the
    precision of float32) the q that the Python model gives on the inputs the engine itself logged."""
    spec, _ = _small_scenario(n_f=600)
    oracle = run_engine(ws, spec, species="coluzzii", wind_max_ms=0.0, mode="oracle")
    df = pd.DataFrame(oracle.reference["inputs"], columns=["n50", "n70", "n100", "n150", "n200", "n250", "n300",
                                                           "d", "crowd", "wu", "wv", "animals_km2"])
    df["k"], df["k_truth"] = 1, oracle.reference["truth"].astype(int)
    fs = models.FeatureSet(200, wind=True, animals=True)
    m = models.fit_family(family, fs, df)
    path = tmp_path / "coluzzii.json"
    models.save_model_json(m, str(path), model_id="parity", species="coluzzii",
                           cascade_version=oracle.manifest["cascade_version"],
                           cascade_hash=oracle.manifest["cascade_params_hash"])
    approx = run_engine(ws, spec, species="coluzzii", wind_max_ms=0.0, mode="approx", round_model=path)
    # option 4: q is read only for the females split to an animal (q = -1 for the others)
    q_cpp = approx.reference["q"]
    split = q_cpp >= 0.0
    assert 0 < split.sum() < len(q_cpp)
    np.testing.assert_allclose(q_cpp[split], m.predict(df)[split], atol=2e-6)
    assert approx.manifest["heuristic_model"] == f"{family}:parity"
    assert approx.manifest["heuristic_mode"] == "approx"
    # common random numbers: the people index the model read is the one the oracle read
    np.testing.assert_array_equal(approx.reference["inputs"], oracle.reference["inputs"])


@needs_binary
def test_a_model_trained_for_another_species_cascade_or_parameters_is_refused(ws, tmp_path):
    spec, _ = _small_scenario(n_f=20)
    oracle = run_engine(ws, spec, species="coluzzii", wind_max_ms=0.0, mode="oracle")
    df = pd.DataFrame(oracle.reference["inputs"], columns=["n50", "n70", "n100", "n150", "n200", "n250", "n300",
                                                           "d", "crowd", "wu", "wv", "animals_km2"])
    df["k"], df["k_truth"] = 1, oracle.reference["truth"].astype(int)
    m = models.fit_family("logistic", models.FeatureSet(100, False, False), df)
    good = dict(model_id="x", species="coluzzii", cascade_version=oracle.manifest["cascade_version"],
                cascade_hash=oracle.manifest["cascade_params_hash"])

    def attempt(**override):
        path = tmp_path / "m.json"
        models.save_model_json(m, str(path), **{**good, **override})
        return run_engine(ws, spec, species="coluzzii", wind_max_ms=0.0, mode="approx", round_model=path)

    attempt()                                                             # the matching model runs
    for override, what in [({"species": "funestus"}, "species"), ({"cascade_version": "cascade-paso5-v1"}, "cascade_version"),
                           ({"cascade_hash": "0" * 16}, "cascade_params_hash")]:
        with pytest.raises(RuntimeError, match=what):
            attempt(**override)
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(RuntimeError, match="cannot open"):                # approx with a directory with no model
        run_engine(ws, spec, species="coluzzii", wind_max_ms=0.0, mode="approx", round_model_dir=empty)


@needs_binary
def test_the_package_runs_end_to_end_on_a_tiny_sample(tmp_path):
    from mal_core.abm.calibration.q_package.pipeline import run_package

    src = REPO_ROOT / "runs" / "synthetic" / "accra-synth-10x10"
    rep = run_package(tmp_path, aoi_src=src, n_train=24, n_test_lhs=8, accra_seeds_per_level=1, workers=2,
                      positions=8, k=10, pilot_seeds=3, agg_seeds=2, agg_females=2000, boot=20, species_rows=("coluzzii", "gambiae_ss"))
    assert set(rep["groups"]) == {"coluzzii", "gambiae_ss"}
    g = rep["groups"]["coluzzii"]
    assert len(g["curve"]) == 7 * 2 * 2 and g["front"] and g["recommendation_deployable"]["label"]
    assert rep["cascade"]["coluzzii"]["cascade_version"].startswith("cascade-paso8c-v1")
    assert rep["heuristic_mode_of_training"] == "oracle" and rep["dataset"]["seed_blocks"]["test_accra_reserved"]
    assert (tmp_path / "models" / "coluzzii.json").exists() and (tmp_path / "report.json").exists()
    assert g["aggregate_engine_front"] and all("verdict" in v for v in g["aggregate_engine_front"].values())
    assert g["engine_cost"]["per_wind"] and rep["pilot_seed_deviation"]["coluzzii"]["scales"]
    # HITL: the report carries verdicts for every point and does not mark anything accepted
    assert g["verdicts"] and "accepted" not in json.dumps(rep)


@needs_binary
def test_option_4_human_bites_equal_the_oracles_and_animal_bites_agree_in_expectation(ws, tmp_path):
    """The reorder of the draws: the females not split to an animal fly the same cascade as in the
    oracle (common random numbers), so the human meals are the oracle's, meal by meal in count; the
    animal meals agree up to the error of q on the split females, under wind and in calm."""
    from mal_core.abm.calibration.q_package.aggregate import animal_bites_per_female_day, bites_per_female_day

    spec, _ = _small_scenario(n_f=4000)
    rows = {}
    for wind in (0.0, 3.0):
        oracle = run_engine(ws, spec, species="coluzzii", wind_max_ms=wind, mode="oracle", debug=False)
        approx = run_engine(ws, spec, species="coluzzii", wind_max_ms=wind, mode="approx", debug=False)
        assert bites_per_female_day(approx.manifest) == bites_per_female_day(oracle.manifest)
        a, b = animal_bites_per_female_day(approx.manifest), animal_bites_per_female_day(oracle.manifest)
        assert abs(a - b) / b < 0.08, (wind, a, b)
        assert approx.manifest["rounds"]["human_meals"] == approx.manifest["rounds"]["split_person"]
        rows[wind] = approx.manifest["rounds"]
    assert rows[3.0]["human_meals"] < rows[0.0]["human_meals"]            # the wind still blocks the landing
