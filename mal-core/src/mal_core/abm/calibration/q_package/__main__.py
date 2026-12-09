"""``python -m mal_core.abm.calibration.q_package`` : run the package (see ``pipeline.run_package``)."""
from __future__ import annotations

import argparse
import json

from .pipeline import run_package


def main() -> None:
    """Command-line entry point of the q-calibration package."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, help="output directory (dataset, sweep, models, report.json)")
    ap.add_argument("--aoi-src", default="runs/synthetic/accra-synth-10x10",
                    help="synthetic AOI directory (mal-execution/scripts/make_synthetic_aoi.py)")
    ap.add_argument("--n-train", type=int, default=1200, help="training layouts per cascade group")
    ap.add_argument("--n-test-lhs", type=int, default=100, help="held-out LHS layouts per group (reserved seeds)")
    ap.add_argument("--accra-seeds", type=int, default=4)
    ap.add_argument("--accra-positions", type=int, default=100)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--positions", type=int, default=24)
    ap.add_argument("--k", type=int, default=30, help="females per position (K of the soft label)")
    ap.add_argument("--pilot-seeds", type=int, default=10)
    ap.add_argument("--agg-seeds", type=int, default=6)
    ap.add_argument("--agg-females", type=int, default=20000)
    ap.add_argument("--skip-aggregate", action="store_true")
    a = ap.parse_args()
    rep = run_package(a.out, aoi_src=a.aoi_src, n_train=a.n_train, n_test_lhs=a.n_test_lhs,
                      accra_seeds_per_level=a.accra_seeds, accra_positions=a.accra_positions, workers=a.workers, positions=a.positions, k=a.k,
                      pilot_seeds=a.pilot_seeds, agg_seeds=a.agg_seeds, agg_females=a.agg_females, skip_aggregate=a.skip_aggregate)
    for g, r in rep["groups"].items():
        print(g, "recommendation:", json.dumps(r["recommendation"]), "deployable:", json.dumps(r["recommendation_deployable"]))


if __name__ == "__main__":
    main()
