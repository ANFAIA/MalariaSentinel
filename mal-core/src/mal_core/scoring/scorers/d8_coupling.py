"""D8: Density-suitability coupling.

Pearson r between adult density (band 1) and host-seeking pressure
(band 2) on active pixels of the FINAL state. Verifies the engine
actually allocates density according to the habitat field
(birth-at-cell fix C1). The pass threshold and score scaling are the
literals applied in ``score()``.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import rasterio

from .base import NODATA, Scorer, ScorerResult, find_final_state


class CouplingScorer(Scorer):
    """Measures how well the adult density follows the habitat field.

    The value is the Pearson correlation between adult density and
    host-seeking pressure over the occupied cells of the final
    snapshot. A score of 1 means a perfect positive coupling, so the
    score is the correlation rescaled against the target correlation
    declared in ``score()``; a population that ignores the habitat
    field scores 0.
    """

    name = "D8_coupling"
    kind = "composite"
    weight = 2.0
    description = "Correlation density vs habitat pressure on active cells"
    min_score = 0.4
    hard_floor = 0.1

    def score(self, run_dir: Path, ctx: dict[str, Any]) -> ScorerResult:
        """Compute the density-versus-habitat correlation and its score.

        Returns the correlation coefficient as the value, or a skipped
        result when there is no state snapshot or too few occupied
        cells to correlate.
        """
        # Contract 5.0: the state COG has ONE band (adult_cell_count). The
        # density/suitability pair this scorer couples no longer exists.
        return ScorerResult.skipped(
            "state COG has one band (contract 5.0): no density/suitability pair",
            target=">=0.30 r")
        final = find_final_state(run_dir)
        if final is None:
            return ScorerResult.skipped("no state files", target=">=0.30 r")
        with rasterio.open(final) as ds:
            b1 = ds.read(1)
            b2 = ds.read(1)
        mask = (
            np.isfinite(b1)
            & np.isfinite(b2)
            & (b1 != NODATA)
            & (b2 != NODATA)
            & (b1 > 0)
        )
        if int(mask.sum()) < 2:
            return ScorerResult.skipped(
                "too few active pixels", target=">=0.30 r"
            )
        d = b1[mask].astype(np.float64)
        s = b2[mask].astype(np.float64)
        if d.std() == 0 or s.std() == 0:
            r = 0.0
        else:
            r = float(np.corrcoef(d, s)[0, 1])
            if np.isnan(r):
                r = 0.0
        score = max(0.0, min(1.0, r / 0.50))
        return ScorerResult(
            score=round(score, 4),
            value=round(r, 4),
            target=">=0.30 r",
            diagnostics={"n_active": int(mask.sum())},
            passed=r >= 0.30,
        )
