"""D8: Density-suitability coupling (retired with contract 5.0).

The coupling was a Pearson r between adult density and host-seeking pressure,
read from the second band of the state COG. Contract 5.0 gives the state COG
ONE band (``adult_cell_count``): the pair no longer exists, so the scorer
always returns a skipped result. The class stays so that the scorer registry
and the dimension list keep their identity until the composite is redesigned.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .base import Scorer, ScorerResult


class CouplingScorer(Scorer):
    """Retired density-versus-habitat coupling (always skipped, contract 5.0)."""

    name = "D8_coupling"
    kind = "composite"
    weight = 2.0
    description = "Retired: the state COG has one band (contract 5.0)"
    min_score = 0.4
    hard_floor = 0.1

    def score(self, run_dir: Path, ctx: dict[str, Any]) -> ScorerResult:
        """Return a skipped result: no density/suitability pair exists any more."""
        return ScorerResult.skipped(
            "state COG has one band (contract 5.0): no density/suitability pair",
            target=">=0.30 r")
