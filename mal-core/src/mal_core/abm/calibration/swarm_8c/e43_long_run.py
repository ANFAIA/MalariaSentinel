"""E43 (plan §8.7, K-9): the long run over an AOI with the generated swarm-site field.

For each marker density it runs ``malariasim abm`` for ``--days`` days (one continuous simulation, seeded
with ``--n-detections`` x ``--n-adults-per-detection`` adults), then reports

* the weekly accumulation study of ``harness.swarm_accumulation_study`` (occupied sites, sites at the
  reference size, largest swarm, Gini, turnover) and its verdict;
* from the ``--debug`` agents Parquet, over the last 28 days: the fraction of males with a site and the
  fraction of females inseminated;
* the wall-clock time of the run.

Densities are written into a copy of ``model_constants.yaml`` (``MAL_MODEL_CONSTANTS``); the repository file
is not touched. Results go to ``results/e43_<aoi>.json``.

    uv run python -m mal_core.abm.calibration.swarm_8c.e43_long_run --aoi accra-coastal-test --days 150

AOI preparation (data/ is read-only for the repository, so a copy under the worktree's gitignored data/ was
used): the manifest of ``data/accra-coastal-test`` is stale: it requires the retired mobility CSR files
(``mobility_day``, ``mobility_night``, ``livestock_mobility``, ``mobility_manifest``), which no current code
produces, and it has no ``lc_class_fractions_100m``. In the copy those four keys were dropped and the artefact
was built with ``malariasim ingest --aoi accra-coastal-test --data-dir <copy> --what env`` and added to the
manifest (contract 5.0). The wind file covers 30 days from a date outside the run, so wind is zero.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from mal_core.abm.tests.scenarios import harness as h

RESULTS = Path(__file__).parent / "results"
REPO = h.REPO_ROOT


def constants_with(density: float, extra: dict[str, float], dest: Path) -> Path:
    """Write a copy of the model constants with the given swarm density and extra mating keys to dest."""
    text = (REPO / "mal-core" / "config" / "model_constants.yaml").read_text()
    for key, value in {"swarm_markers_per_km2": density, **extra}.items():
        text, n = re.subn(rf"(\n  {key}:\s*)[0-9.]+", rf"\g<1>{value}", text, count=1)
        assert n == 1, key
    dest.write_text(text)
    return dest


def parquet_summary(path: Path, last_days: int = 28) -> dict[str, float]:
    """Summary of the last days of an agents Parquet: the inseminated fraction of females and the fraction of males with a site."""
    import pyarrow.parquet as pq

    a = pq.read_table(path, columns=["day", "sex", "inseminated", "swarm_site_id"]).to_pandas()
    last = a[a.day >= a.day.max() - last_days + 1]
    f, m = last[last.sex == 1], last[last.sex == 0]
    return {"females_per_day": len(f) / last_days, "males_per_day": len(m) / last_days,
            "female_inseminated_fraction": float(f.inseminated.mean()),
            "male_with_site_fraction": float((m.swarm_site_id >= 0).mean())}


def main() -> None:
    """Run E43: one long run per marker density over the AOI, then write the summary JSON under results/."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--aoi", default="accra-coastal-test")
    ap.add_argument("--days", type=int, default=120)
    ap.add_argument("--month", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--densities", default="1,25,100,400")
    ap.add_argument("--n-detections", type=int, default=100)
    ap.add_argument("--n-adults-per-detection", type=int, default=200)
    ap.add_argument("--extra", default="", help="key=value,... of the mating: block applied to every run")
    ap.add_argument("--tag", default="")
    ap.add_argument("--keep", default="", help="directory to keep the engine outputs in (default: temporary)")
    args = ap.parse_args()
    extra = {k: float(v) for k, v in (p.split("=") for p in args.extra.split(",") if p)}
    out = {"aoi": args.aoi, "days": args.days, "seed": args.seed, "month": args.month, "extra": extra,
           "seeding": {"mode": "random-viable", "n_detections": args.n_detections,
                       "n_adults_per_detection": args.n_adults_per_detection}, "runs": []}
    cli = Path(sys.executable).parent / "malariasim"
    with tempfile.TemporaryDirectory() as tmp:
        for dens in [float(x) for x in args.densities.split(",")]:
            work = Path(args.keep or tmp) / f"d{dens:g}"
            work.mkdir(parents=True, exist_ok=True)
            consts = constants_with(dens, extra, work / "model_constants.yaml")
            cmd = [str(cli), "abm", "--aoi", args.aoi, "--year", "2024", "--month", str(args.month),
                   "--days", str(args.days), "--seed", str(args.seed), "--seeding-mode", "random-viable",
                   "--n-detections", str(args.n_detections), "--n-adults-per-detection", str(args.n_adults_per_detection),
                   "--n-larvae-per-detection", "100", "--snapshot-every", "0", "--debug",
                   "--output-dir", str(work), "--cohort-log", str(work / "cohort.json")]
            t0 = time.time()
            subprocess.run(cmd, check=True, cwd=REPO, capture_output=True,
                           env={**os.environ, "MAL_MODEL_CONSTANTS": str(consts)})
            wall = time.time() - t0
            daily = json.loads((work / "cohort.json").read_text())["daily"]
            study = h.swarm_accumulation_study(daily)
            row = {"markers_per_km2": dens, "wall_seconds": round(wall, 1), "verdict": study["verdict"],
                   "weeks": [{k: round(v, 3) for k, v in w.items()} for w in study["weeks"]]}
            last = daily[-28:]
            for key in ("n_adults", "n_males_no_site", "n_females_uninseminated", "n_matings", "n_swarm_arrivals",
                        "n_sites_occupied", "swarm_size_max", "n_sites_above_reference"):
                row[f"last28_{key}"] = round(sum(d[key] for d in last) / len(last), 2)
            row.update(parquet_summary(next(work.glob("*_agents.parquet"))))
            out["runs"].append(row)
            print(json.dumps({k: row[k] for k in ("markers_per_km2", "wall_seconds", "verdict", "male_with_site_fraction",
                                                  "female_inseminated_fraction", "last28_n_matings")}), flush=True)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"e43_{args.aoi}{args.tag}.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
