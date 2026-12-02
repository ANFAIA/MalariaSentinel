"""Tests for the proxy-habitat aquatic stress + canon pool scorers D19/D20
(contract v3.0, promoted 2026-10-17 from the deleted calibration harness).

The pool water balance is gone; what remains biologically is the
aquatic-stress layer (desiccation ramp, heavy-rain washout) driven by the
habitat-dry streak, and the D19/D20 scorers re-anchored on the proxy
model.
"""
from __future__ import annotations

import math

from mal_core.habitat.aquatic_stress import (
    desiccation_rate,
    rain_loss,
    rain_loss_probability,
    stage_ratio,
)
from mal_core.habitat.config import CONFIG

_AQ = CONFIG["aquatic_stress"]
DESICC_BASE_DAILY = float(_AQ["desicc_base_daily"])
DESICCATION_GRACE_DAYS = int(_AQ["desicc_grace_days"])
RAIN_LOSS_L_MAX = float(CONFIG["rain_loss"]["l_max"])
from mal_core.habitat.availability import update_pluvial_state
from mal_core.scoring.scorers.d19_pool_persistence import PoolPersistenceScorer
from mal_core.scoring.scorers.d20_washout_response import WashoutResponseScorer

# ---------------------------------------------------------------------------
# pluvial recursion tests (availability)
# ---------------------------------------------------------------------------


class TestPluvialAvailability:
    def test_single_pulse_activates(self) -> None:
        """A 30 mm pulse lifts z well above the activation floor."""
        import numpy as np

        z = update_pluvial_state(
            np.zeros(1), np.array([30.0]), delta_days=1.0
        )
        assert float(z[0]) > 0.7

    def test_decay_is_monotone(self) -> None:
        import numpy as np

        z = float(update_pluvial_state(
            np.zeros(1), np.array([20.0]), delta_days=1.0
        )[0])
        prev = z
        for _ in range(5):
            nxt = float(update_pluvial_state(
                np.array([prev]), np.zeros(1), delta_days=1.0
            )[0])
            assert nxt <= prev
            prev = nxt

    def test_recharge_never_exceeds_one(self) -> None:
        import numpy as np

        z = update_pluvial_state(
            np.zeros(1), np.array([100.0])
        )
        assert float(z[0]) <= 1.0

    def test_memory_time_scale(self) -> None:
        """The z decay after DRY_MEMORY_DAYS lands near e^{-1}."""

        import numpy as np

        z = update_pluvial_state(
            np.array([1.0]), np.zeros(1), delta_days=5.0
        )
        assert abs(float(z[0]) - math.exp(-1.0)) < 0.02

    def test_temperature_is_never_a_pluvial_forcing(self) -> None:
        """update_pluvial_state takes no temperature — temperature acts
        through the existing aquatic development/survival, never a second
        supply term."""
        import inspect

        params = list(
            inspect.signature(update_pluvial_state).parameters
        )
        assert "temp" not in {p.lower() for p in params}


# ---------------------------------------------------------------------------
# aquatic stress constants (preserved)
# ---------------------------------------------------------------------------


class TestDesiccationRate:
    def test_inside_grace(self) -> None:
        assert desiccation_rate(DESICCATION_GRACE_DAYS - 1) == 0.0

    def test_after_grace_ramps(self) -> None:
        rate = desiccation_rate(DESICCATION_GRACE_DAYS + 2)
        assert 0.0 < rate <= DESICC_BASE_DAILY

    def test_saturates(self) -> None:
        rate = desiccation_rate(30)
        assert rate > DESICC_BASE_DAILY * 0.9


class TestRainLoss:
    def test_dry_day_adds_no_loss(self) -> None:
        assert rain_loss_probability(0.0) == 0.0
        assert rain_loss(0.0, "L4") == 0.0

    def test_monotone_and_saturating(self) -> None:
        grid = [float(r) for r in range(0, 201, 5)]
        values = [rain_loss_probability(r) for r in grid]
        assert all(b >= a for a, b in zip(values, values[1:]))
        assert 0.99 * RAIN_LOSS_L_MAX <= values[-1] <= RAIN_LOSS_L_MAX

    def test_reference_cases_are_ordered(self) -> None:
        assert 0.0 < rain_loss_probability(10.0) < rain_loss_probability(40.0)

    def test_no_40mm_threshold(self) -> None:
        """There is no washout threshold: 39 mm and 41 mm differ smoothly."""
        assert rain_loss_probability(39.0) < rain_loss_probability(41.0)

    def test_stage_ratio_scales_the_loss(self) -> None:
        assert stage_ratio("L1") == 1.0
        assert math.isclose(stage_ratio("L4"), 0.27)
        assert math.isclose(rain_loss(40.0, "L4"),
                            stage_ratio("L4") * rain_loss_probability(40.0))


# ---------------------------------------------------------------------------
# static conditions on the new habitat surface
# ---------------------------------------------------------------------------




# ---------------------------------------------------------------------------
# Canon scorers D19 / D20
# ---------------------------------------------------------------------------


class TestPoolPersistenceScorer:
    def test_reference_scenario_passes(self, tmp_path) -> None:
        scorer = PoolPersistenceScorer()
        result = scorer.score(tmp_path, {})
        assert result.passed is True
        assert result.score >= 0.70
        assert result.value >= 4.0  # active days
        assert result.diagnostics["active_days"] >= 4
        # the wet fraction of the pool population tracks z (0.5 at z = 0.5)
        assert abs(result.diagnostics["wet_fraction_at_z05"] - 0.5) <= 0.05

    def test_name_and_kind(self, tmp_path) -> None:
        scorer = PoolPersistenceScorer()
        assert scorer.name == "D19_pool_persistence"
        assert scorer.kind == "composite"


class TestWashoutResponseScorer:
    def test_reference_thresholds_pass(self, tmp_path) -> None:
        scorer = WashoutResponseScorer()
        result = scorer.score(tmp_path, {})
        assert result.passed is True
        assert result.score >= 0.70
        assert result.diagnostics["l_0mm"] == 0.0
        assert abs(result.diagnostics["mean_excess_L1"] - 0.175) <= 0.012
        assert abs(result.diagnostics["mean_excess_L4"] - 0.048) <= 0.005

    def test_name_and_kind(self, tmp_path) -> None:
        scorer = WashoutResponseScorer()
        assert scorer.name == "D20_washout_response"
        assert scorer.kind == "composite"
