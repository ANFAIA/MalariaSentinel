"""Cost per query of q (Pareto cost axis): measured in C++ by ``bench_round_model``.

The cost of a model is the cost of the people scan of its largest radius (with the bin-density disc,
a base input) plus the cost of each candidate variable it reads (the wind lookup, the animal-density
cell read). The tree and the table read the same inputs as the logistic regression, so they share its
scan cost; their own evaluation (a few comparisons or a hash lookup) is a few ns and is NOT added:
the people scan dominates by two to four orders of magnitude (D-A: the cost grows with r^2).
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .engine_io import REPO_ROOT
from .models import FeatureSet

BENCH = REPO_ROOT / "mal-core/src/mal_core/abm/build/tests/bench_round_model"
HEADLINE_DENSITY = 2339.0   # mean of the populated cells of the test AOI (D-A table) [M]


def run_bench(wind_nc: str | Path | None = None, binary: Path = BENCH) -> list[dict]:
    """Run the cost benchmark binary and return its JSON rows, one per query configuration."""
    cmd = [str(binary)] + ([str(wind_nc)] if wind_nc else [])
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    return [json.loads(line) for line in out.splitlines() if line.startswith("{")]


def cost_ns(fs: FeatureSet, bench: list[dict], density: float = HEADLINE_DENSITY) -> float:
    """Nanoseconds per query of the benchmark row that matches a feature set at the headline density."""
    people = [b for b in bench if b["kind"] == "people" and b["density_per_km2"] == density
              and b["radius_m"] == fs.radius and b["crowd"] == fs.crowd]
    if not people:
        raise KeyError(f"no benchmark row for density {density}, radius {fs.radius}")
    total = people[0]["ns_per_query"]
    if fs.wind:
        total += next(b["ns_per_query"] for b in bench if b["kind"] == "wind")
    if fs.animals:
        total += next(b["ns_per_query"] for b in bench if b["kind"] == "animals")
    return float(total)


def da_relative_cost(radius: int) -> float:
    """The D-A table's bins per query relative to 50 m: ((2r + 25) / 75)^2 / 1."""
    return ((2.0 * radius + 25.0) / 125.0) ** 2
