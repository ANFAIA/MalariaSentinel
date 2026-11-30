"""Aquatic stress mechanisms of the individual breeding pools.

* ``desiccation_rate(days_dry)`` - grace period first
  ``aquatic_stress.desicc_grace_days`` days, then an exponential ramp to
  ``desicc_base_daily`` (ramp exponent ``desicc_ramp_decay``). Applies to
  eggs and the early instars (L1, L2) of a pool that holds no water.
* ``rain_loss(rain_mm, stage)`` - excess larval loss on a rainy day
  (plan charcas-individuales, TP §6):
  ``l(R) * r_stage`` with ``l(R) = l_max * (1 - exp(-R / q_ref))``.
  ``l(0) = 0``, monotone and saturating at ``l_max``. ``r_stage`` is the
  relative loss of the stage (``rain_loss.stage_ratio_*``). The loss only
  applies to a pool that holds water that day; the caller decides that.

Values live in ``mal-core/config/model_constants.yaml`` (``rain_loss`` and
``aquatic_stress`` sections); ``desiccation_rate`` mirrors
``mal_abm_fast/aquatic_stress.hpp`` 1:1.
"""
from __future__ import annotations

import math

from .config import CONFIG

_STRESS = CONFIG["aquatic_stress"]
_RAIN = CONFIG["rain_loss"]

_STAGE_RATIO: dict[str, float] = {
    "egg": float(_RAIN["egg_ratio"]),
    "L1": float(_RAIN["stage_ratio_l1"]),
    "L2": float(_RAIN["stage_ratio_l2"]),
    "L3": float(_RAIN["stage_ratio_l3"]),
    "L4": float(_RAIN["stage_ratio_l4"]),
    "pupa": float(_RAIN["pupa_ratio"]),
}


def desiccation_rate(days_dry: int | float) -> float:
    """Daily mortality fraction at a dry (not active) patch."""
    grace = float(_STRESS["desicc_grace_days"])
    if days_dry <= grace:
        return 0.0
    past_grace = float(days_dry) - grace
    ramp = 1.0 - math.exp(
        -float(_STRESS["desicc_ramp_decay"]) * past_grace)
    return float(_STRESS["desicc_base_daily"]) * ramp


def stage_ratio(stage: str) -> float:
    """Relative rain loss of one stage: ``egg``, ``L1``..``L4`` or ``pupa``."""
    return _STAGE_RATIO[stage]


def rain_loss_probability(rain_mm: float) -> float:
    """``l(R)``: excess loss probability of a stage with ratio 1 on a rainy day."""
    rain = max(0.0, float(rain_mm))
    return float(_RAIN["l_max"]) * (1.0 - math.exp(-rain / float(_RAIN["q_ref"])))


def rain_loss(rain_mm: float, stage: str = "L1") -> float:
    """Excess larval loss probability of one stage on a day with ``rain_mm``."""
    return rain_loss_probability(rain_mm) * stage_ratio(stage)


__all__ = [
    "desiccation_rate",
    "rain_loss",
    "rain_loss_probability",
    "stage_ratio",
]
