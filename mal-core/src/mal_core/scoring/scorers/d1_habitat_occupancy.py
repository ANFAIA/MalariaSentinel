"""D1: Habitat occupancy rate (retired with contract 5.0).

The measure was the fraction of HABITAT cells (band 2 > 0) occupied by
adults (band 1 > 0) in the FINAL state snapshot. Contract 5.0 gives the
state COG ONE band (``adult_cell_count``) and the habitat denominator no
longer leaves the engine, so the numerator and the denominator cannot be
read from the COG any more: reading band 1 twice would make every occupied
cell a "habitat" cell and the occupancy would be 1 by construction.

The scorer therefore always returns a skipped result. The class stays so
that the scorer registry and the dimension list keep their identity until
the composite is redesigned. The literature band (Bogh 2004; Ndenga 2011)
that it was scored against is kept in ``OCC_BAND`` / ``OCC_CENTER`` /
``OCC_SIGMA`` for that redesign.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import Scorer, ScorerResult

OCC_BAND = [0.20, 0.70]
OCC_CENTER = 0.45
OCC_SIGMA = 0.15


class HabitatOccupancyScorer(Scorer):
    """Retired habitat occupancy fraction (always skipped, contract 5.0)."""

    name = "D1_habitat_occupancy"
    kind = "composite"
    weight = 1.0
    description = "Retired: the state COG has one band (contract 5.0)"
    min_score = 0.5
    hard_floor = 0.2

    def score(self, run_dir: Path, ctx: dict[str, Any]) -> ScorerResult:
        """Return a skipped result: no habitat denominator in the state COG."""
        return ScorerResult.skipped(
            "state COG has one band (contract 5.0): no habitat denominator",
            "0.20-0.70 of habitat cells occupied",
        )
