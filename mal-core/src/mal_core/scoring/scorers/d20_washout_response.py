"""D20: Rain-loss response scorer (individual pools; charcas-individuales, TP §6).

Verifies the excess larval loss on rainy days, ``l(R) = l_max (1 - exp(-R/Q_ref))``:
  - ``l(0) = 0``: a dry day adds no excess loss over the dry control.
  - ``l`` is monotone non-decreasing in ``R`` and saturates at ``l_max``.
  - The mean of ``l`` over the 26 rainy nights of Paaijmans et al. 2007
    (Figure 1, digitised in ``config/calibration``) reproduces the observed
    excess loss of L1 (17.5 %) and L4 (4.8 %) within one standard error.
  - Reference cases: R = 0, 10 and 40 mm.

Parameters come from ``rain_loss.*`` in model_constants.yaml (single source).
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from mal_core.habitat.aquatic_stress import rain_loss, rain_loss_probability, stage_ratio
from mal_core.habitat.config import CONFIG

from .base import Scorer, ScorerResult

_CALIBRATION_CSV = (
    Path(__file__).resolve().parents[4] / "config" / "calibration"
    / "paaijmans2007_fig1_nightly_rain.csv"
)
_TARGETS = {
    # stage -> (observed excess loss, standard error), Paaijmans 2007 Fig. 2 [A]
    "L1": (0.175, 0.012),
    "L4": (0.048, 0.005),
}


def _nightly_rain_mm() -> list[float]:
    """Rain of the 26 rainy nights of the Paaijmans calibration (comment lines skipped)."""
    with _CALIBRATION_CSV.open(encoding="utf-8") as fh:
        rows = csv.DictReader(line for line in fh if not line.startswith("#"))
        return [float(row["rain_mm"]) for row in rows]


class WashoutResponseScorer(Scorer):
    """D20: excess larval loss on rainy days (weighted composite)."""

    name = "D20_washout_response"
    kind = "composite"
    weight = 1.0
    description = (
        "Rain loss: l(0) = 0, monotone and saturating at l_max; mean over the "
        "26 Paaijmans nights gives L1 17.5 % and L4 4.8 % within 1 SE"
    )
    min_score = 0.70

    def score(self, run_dir: Path, ctx: dict[str, Any]) -> ScorerResult:
        """Score the rain-loss response against the calibration targets."""
        diagnostics: dict[str, Any] = {}

        # 1. Dry day: no excess loss.
        dry_ok = rain_loss_probability(0.0) == 0.0
        diagnostics["l_0mm"] = rain_loss_probability(0.0)

        # 2. Monotone and saturating over 0..100 mm.
        grid = [0.5 * k for k in range(201)]
        values = [rain_loss_probability(r) for r in grid]
        monotone = all(b >= a - 1e-12 for a, b in zip(values, values[1:]))
        l_max = float(CONFIG["rain_loss"]["l_max"])
        saturates = 0.99 * l_max <= values[-1] <= l_max
        diagnostics["l_100mm"] = round(values[-1], 4)

        # 3. Reference cases.
        cases = {"l_10mm": round(rain_loss_probability(10.0), 4),
                 "l_40mm": round(rain_loss_probability(40.0), 4)}
        diagnostics.update(cases)
        cases_ok = 0.0 < cases["l_10mm"] < cases["l_40mm"] <= l_max + 1e-9

        # 4. Mean over the 26 calibration nights within 1 SE per stage.
        nights = _nightly_rain_mm()
        mean_excess = sum(rain_loss_probability(r) for r in nights) / len(nights)
        stage_ok = {}
        for stage, (target, se) in _TARGETS.items():
            observed = mean_excess * stage_ratio(stage)
            stage_ok[stage] = abs(observed - target) <= se
            diagnostics[f"mean_excess_{stage}"] = round(observed, 4)
        nights_ok = all(stage_ok.values())
        diagnostics["n_nights"] = len(nights)
        diagnostics["rain_loss_40mm_L4"] = round(rain_loss(40.0, "L4"), 4)

        score = 0.0
        if dry_ok:
            score += 0.2
        if monotone and saturates:
            score += 0.2
        if cases_ok:
            score += 0.2
        if nights_ok:
            score += 0.4

        return ScorerResult(
            score=round(score, 4),
            value=round(mean_excess * stage_ratio("L1"), 4),
            target=(
                "l(0) = 0; monotone, saturating at l_max; mean over 26 nights "
                "L1 17.5 % and L4 4.8 % within 1 SE"
            ),
            diagnostics=diagnostics,
            passed=score >= 0.70,
        )
