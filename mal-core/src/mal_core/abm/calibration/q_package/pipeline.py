"""The package end to end: oracle labels -> sweep -> Pareto -> aggregate -> versioned report.

Human in the loop (decision 10): the package delivers the COMPLETE Pareto curve and a recommendation;
it never picks the point for the author. Nothing here is marked as accepted: each criterion is reported
with its value, its threshold and its verdict, for every point of the curve.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

from . import aggregate as agg
from . import collect as col
from . import cost as cost_mod
from . import design, sweep
from .engine_io import CONSTANTS_YAML, REPO_ROOT, Workspace, write_parquet_clean
from .models import save_model_json

PACKAGE_VERSION = "q-package-1"
ECE_MAX = 0.02            # criterion (a)
LOGLOSS_TOL = 0.01        # criterion (c)
ACCRA_WINDS_MS = (0.0, 0.5, 1.5, 3.0, 5.0)


def _git_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=REPO_ROOT,
                              check=True).stdout.strip()
    except Exception:
        return "unknown"


def species_parameters(rows: tuple[str, ...]) -> dict[str, Any]:
    """Species rows of the model constants YAML, for the given rows."""
    cfg = yaml.safe_load(CONSTANTS_YAML.read_text())
    return {r: cfg["species"][r] for r in rows}


def dataset_digest(df: pd.DataFrame) -> str:
    """Short SHA-1 digest of a dataset, ignoring the layout id, to tie a model to its data."""
    h = hashlib.sha1()
    h.update(pd.util.hash_pandas_object(df.drop(columns=["layout_id"]), index=False).to_numpy().tobytes())
    return h.hexdigest()[:10]


def run_package(out: str | Path, *, aoi_src: str | Path, n_train: int = 1200, n_test_lhs: int = 100,
                accra_seeds_per_level: int = 4, accra_positions: int = 100, workers: int = 4, positions: int = 24,
                k: int = 30,
                pilot_seeds: int = 10, agg_seeds: int = 6, agg_females: int = agg.AGG_FEMALES, boot: int = 200, skip_aggregate: bool = False,
                species_rows: tuple[str, ...] = design.SPECIES_ROWS) -> dict[str, Any]:
    """Run the whole q-calibration package into out: design, runs, sweep, models and report."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    t_start = time.perf_counter()
    ws = Workspace.create(out / "ws-main", aoi_src)

    groups = col.discover_groups(ws, species_rows)
    print("cascade groups:", groups, flush=True)

    bench = cost_mod.run_bench(ws.aoi_dir / ws._strong_wind_name())
    (out / "bench.json").write_text(json.dumps(bench, indent=1))

    # -- pilot: deviation between seeds of the FULL model (before any heuristic) --------------
    pilot: dict[str, Any] = {}
    for g, rows in groups.items():
        pilot[g] = agg.pilot_seed_deviation(ws, rows[0], n_seeds=pilot_seeds,
                                            scales=(agg.PILOT_FEMALES, agg_females))
        print(f"pilot {g}: " + ", ".join(
            f"{n} females, wind {w}: rel SD {d['rel_sd']:.4f} (margin {d['margin']:.3f})"
            for n, pw in pilot[g]["scales"].items() for w, d in pw.items()), flush=True)
    (out / "pilot.json").write_text(json.dumps(pilot, indent=1))

    # -- oracle labels ------------------------------------------------------------------------
    specs = (design.layouts_for("train", n_train, groups, design.SEED_TRAIN, positions=positions, k=k)
             + design.layouts_for("test_lhs", n_test_lhs, groups, design.SEED_TEST_LHS, positions=positions, k=k)
             + design.accra_layouts(groups, ACCRA_WINDS_MS, accra_seeds_per_level, positions=accra_positions, k=k))
    t0 = time.perf_counter()
    data = col.collect(specs, out / "data", aoi_src=aoi_src, workers=workers)
    collect_s = time.perf_counter() - t0
    data["group"] = data["species"].map({sp: g for g, rows in groups.items() for sp in rows})
    write_parquet_clean(data, out / "dataset.parquet")
    meta = pd.read_json(out / "data" / "run_meta.jsonl", lines=True)
    digest = dataset_digest(data)

    # -- sweep per group ----------------------------------------------------------------------
    all_rows, models = [], {}
    for g in groups:
        d = data[data["group"] == g]
        train = d[d["partition"] == "train"].reset_index(drop=True)
        tests = {"accra": d[d["partition"] == "test_accra"].reset_index(drop=True),
                 "lhs": d[d["partition"] == "test_lhs"].reset_index(drop=True)}
        for fs in sweep.grid():
            pts = sweep.evaluate_point(g, fs, train, tests, boot=boot)
            chosen = sweep.choose_family(pts)
            ns = cost_mod.cost_ns(fs, bench)
            for p in pts:
                all_rows.append({
                    "group": g, "label": fs.label, "radius": fs.radius, "wind": fs.wind, "animals": fs.animals,
                    "family": p.family, "chosen": p is chosen, "n_params": p.n_params, "cv_log_loss": p.cv_log_loss,
                    "cost_ns": ns, "cost_da_relative": cost_mod.da_relative_cost(fs.radius),
                    "test_log_loss": p.test["accra"]["log_loss"], "test_ece": p.test["accra"]["ece"],
                    "test_ece_ci_lo": p.test["accra"].get("ece_ci95", [np.nan, np.nan])[0],
                    "test_ece_ci_hi": p.test["accra"].get("ece_ci95", [np.nan, np.nan])[1],
                    "test_agg_error": p.test["accra"]["aggregate_error"],
                    "lhs_log_loss": p.test["lhs"]["log_loss"], "lhs_ece": p.test["lhs"]["ece"],
                    "lhs_agg_error": p.test["lhs"]["aggregate_error"]})
                models[(g, fs.label, p.family)] = p.model
        print(f"sweep {g} done", flush=True)
    table = pd.DataFrame(all_rows)
    table.to_csv(out / "sweep.csv", index=False)

    # -- Pareto: one point per (radius, variables) with its selected family -------------------
    report: dict[str, Any] = {
        "schema": "malaria-sentinel.q-package-report", "package_version": PACKAGE_VERSION,
        "git_commit": _git_commit(), "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "heuristic_mode_of_training": "oracle",
        "cascade": {g: {"cascade_version": meta[meta["species"].isin(groups[g])]["cascade_version"].iloc[0],
                        "cascade_params_hash": meta[meta["species"].isin(groups[g])]["cascade_params_hash"].iloc[0],
                        "species_rows": list(groups[g])} for g in groups},
        "species_parameters": species_parameters(species_rows),
        "dataset": {"digest": digest, "rows": int(len(data)), "females": int(data["k"].sum()),
                    "k_per_position": k, "positions_per_layout": positions, "n_train_layouts_per_group": n_train,
                    "n_test_lhs_layouts_per_group": n_test_lhs, "accra_winds_ms": list(ACCRA_WINDS_MS),
                    "accra_seeds_per_level": accra_seeds_per_level, "accra_positions": accra_positions,
                    "seed_blocks": {"train": design.SEED_TRAIN, "test_lhs_reserved": design.SEED_TEST_LHS,
                                    "test_accra_reserved": design.SEED_TEST_ACCRA, "pilot": design.SEED_PILOT,
                                    "aggregate": design.SEED_AGGREGATE, "design": design.DESIGN_SEED},
                    "collect_seconds": collect_s, "oracle_seconds_per_run_mean": float(meta["seconds"].mean()),
                    "females_per_run_mean": float(meta["n_females"].mean()), "aggregate_females": agg_females},
        "pilot_seed_deviation": pilot,
        "criteria": {"ece_max": ECE_MAX, "aggregate_margin_base": agg.BASE_MARGIN, "log_loss_tolerance": LOGLOSS_TOL},
        "groups": {}}
    for g in groups:
        sel = table[(table["group"] == g) & table["chosen"]].reset_index(drop=True)
        sel["pareto"] = sweep.pareto_front(sel)
        front = sel[sel["pareto"]].sort_values("cost_ns")
        dep = sel[sel["family"].isin(["logistic", "tree"])].reset_index(drop=True)   # what the engine loads (D-B)
        dep["pareto"] = sweep.pareto_front(dep)
        dep_front = dep[dep["pareto"]].sort_values("cost_ns")
        margin = pilot[g]["scales"][str(agg_females)]["0.0"]["margin"]     # the calm-wind margin (>= 5 %)
        verdict = lambda r: {"ece_ok": bool(r["test_ece"] <= ECE_MAX),
                             "rounds_aggregate_ok": bool(abs(r["test_agg_error"]) <= margin)}
        report["groups"][g] = {
            "curve": json.loads(sel.to_json(orient="records")),
            "front": json.loads(front.to_json(orient="records")),
            "front_deployable_logistic": json.loads(dep_front.to_json(orient="records")),
            "recommendation": sweep.recommend(front),
            "recommendation_deployable": sweep.recommend(dep_front),
            "verdicts": {r["label"] + "/" + r["family"]: verdict(r) for _, r in sel.iterrows()}}

    # -- models of the deployable recommendation, and the aggregate at the engine ---------------
    model_dir = out / "models"
    model_dir.mkdir(exist_ok=True)
    for g, rows in groups.items():
        rec = report["groups"][g]["recommendation_deployable"]
        fs = next(f for f in sweep.grid() if f.label == rec["label"])
        m = models[(g, fs.label, rec["family"])]
        c = report["cascade"][g]
        for sp in rows:
            save_model_json(m, str(model_dir / f"{sp}.json"), model_id=f"{g}-{fs.label}-{rec['family']}-{digest}", species=sp,
                            cascade_version=c["cascade_version"], cascade_hash=c["cascade_params_hash"])
        report["groups"][g]["shipped_model"] = {"label": fs.label, "model_id": f"{g}-{fs.label}-{rec['family']}-{digest}",
                                                "files": [f"{sp}.json" for sp in rows],
                                                "family": rec["family"],
                                                **({"coef": dict(zip(fs.names, map(float, m.coef))),
                                                    "intercept": float(m.intercept)} if rec["family"] == "logistic"
                                                   else {"leaves": int(m.n_params)})}
    if not skip_aggregate:
        for g, rows in groups.items():
            gr = report["groups"][g]
            by_point = {}
            for pt in gr["front_deployable_logistic"]:
                fs = next(f for f in sweep.grid() if f.label == pt["label"])
                m = models[(g, fs.label, pt["family"])]
                path = model_dir / f"_front-{g}-{fs.label}-{pt['family']}.json"
                c = report["cascade"][g]
                save_model_json(m, str(path), model_id=f"{g}-{fs.label}-{pt['family']}-{digest}", species=rows[0],
                                cascade_version=c["cascade_version"], cascade_hash=c["cascade_params_hash"])
                ag = agg.approx_vs_oracle(ws, rows[0], path, n_seeds=agg_seeds, inseminated=True, n_females=agg_females)
                ag["verdict"] = agg.verdict(ag, pilot[g], agg_females)
                by_point[f"{fs.label}/{pt['family']}"] = ag
                print(f"aggregate {g} {fs.label}/{pt['family']}: " + ", ".join(
                    f"wind {w}: {d['paired_rel_diff_mean']:+.3f}" for w, d in ag["per_wind"].items()), flush=True)
            gr["aggregate_engine_front"] = by_point
            rec = gr["recommendation_deployable"]
            fam = rec["family"]
            ag_unins = agg.approx_vs_oracle(ws, rows[0], model_dir / f"{rows[0]}.json", n_seeds=agg_seeds,
                                            inseminated=False, n_females=agg_females)
            ag_unins["verdict"] = agg.verdict(ag_unins, pilot[g], agg_females)
            gr["aggregate_engine_uninseminated_with_swarm"] = ag_unins
            gr["engine_cost"] = agg.engine_cost(ws, rows[0], model_dir / f"{rows[0]}.json",
                                                sizes=(agg_females, 10 * agg_females))
            gr["rounds_vs_bites"] = {
                "note": "criterion (b) at the engine: human bites per female-day, approx against oracle, same seeds. "
                        "The human-ROUND aggregate (sum q / sum truth) is in the sweep (test_agg_error); the bite aggregate "
                        "also loses the females who have a human round and whose cascade does not land (q x P(land)).",
                "recommended_point": f"{rec['label']}/{fam}"}
    report["total_seconds"] = time.perf_counter() - t_start
    (out / "report.json").write_text(json.dumps(report, indent=1, default=float))
    return report
