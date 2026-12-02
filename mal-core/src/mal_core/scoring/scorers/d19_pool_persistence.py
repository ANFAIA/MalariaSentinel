"""D19: Pool persistence scorer (individual breeding pools; charcas-individuales).

Verifies that the pool model behaves plausibly:
  - A heavy rain pulse keeps the cell moisture ``z`` above the activation
    floor for several days, then ``z`` decays to near zero within the
    drying-memory scale (``pluvial.dry_memory_days``).
  - The fraction of pools that hold water equals ``z``: a pool with threshold
    ``xi`` holds water when ``z >= xi`` and ``xi`` is uniform on [0, 1], so a
    cell with ``z`` fixed at 0.5 has 0.5 +- 0.05 of its pools wet.
  - Permanent pools (``xi = 0``) hold water at ``z = 0``.

Anchors: Bøgh 2004 (habitat colonisation rate, Mbita); Ndenga 2011
(human-made habitats dominate, western Kenya) - persistence is a supply
property, not a rainfall spell.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from mal_core.habitat.config import CONFIG
from mal_core.habitat.pools import PoolParams, simulate_z, wet_state

from .base import Scorer, ScorerResult

_ACTIVE_Z = 0.05
_N_POOLS = 10_000
_WET_TOLERANCE = 0.05


class PoolPersistenceScorer(Scorer):
    """D19: pool water fraction and drying-memory dynamics (composite)."""

    name = "D19_pool_persistence"
    kind = "composite"
    weight = 1.0
    description = (
        "Pools: 30mm pulse keeps z active >=4 days; z decays thereafter; "
        "fraction of wet pools equals z (0.5 +- 0.05 at z = 0.5)"
    )
    min_score = 0.70

    def score(self, run_dir: Path, ctx: dict[str, Any]) -> ScorerResult:
        """Score pool persistence with the shared pluvial recursion.

        Scenario:
          Day 0-2: rain pulses (recharge; the activation pulse)
          Day 3-12: 0 mm (drying memory)

        Checks:
          1. z stays above the activation floor for several days
          2. z falls below the floor inside 3 * pluvial.dry_memory_days
          3. monotone decay through the no-rain phase
          4. the wet fraction of a uniform pool population equals z at z = 0.5,
             and permanent pools are wet at z = 0
        """
        params = PoolParams.from_yaml()
        rain = np.array([30.0, 30.0, 30.0] + [0.0] * 10)
        z_series = simulate_z(rain, params)

        dry_memory = float(CONFIG["pluvial"]["dry_memory_days"])
        active = z_series[3:] >= _ACTIVE_Z
        active_days = int(np.sum(z_series >= _ACTIVE_Z))
        dry_idx = np.flatnonzero(z_series < _ACTIVE_Z)
        dry_day = int(dry_idx[0]) if dry_idx.size else -1
        decay = z_series[3:]

        # Wet fraction: pool thresholds xi are uniform on [0, 1]; use their
        # midpoint quantiles so the fraction is deterministic.
        xi = (np.arange(_N_POOLS) + 0.5) / _N_POOLS
        wet_fraction = float(np.mean(wet_state(xi, 0.5)))
        permanent_wet = bool(wet_state(np.array([0.0]), 0.0)[0])

        diagnostics: dict[str, Any] = {
            "active_days": active_days,
            "dry_day": dry_day,
            "z_series": [round(float(v), 3) for v in z_series],
            "rain_scale_mm": params.rain_scale_mm,
            "dry_memory_days": dry_memory,
            "wet_fraction_at_z05": round(wet_fraction, 4),
            "active_after_pulse_days": int(np.sum(active)),
        }

        # 1. Persistence: a single 30 mm pulse is enough for >= 4 days.
        persistence_ok = active_days >= 4
        # 2. Drying: z falls under the floor within the memory scale.
        dries_out = 0 <= dry_day <= int(3 * dry_memory)
        # 3. Monotone decay after the last recharge.
        monotone = bool(np.all(np.diff(decay) <= 1e-6))
        # 4. Pool water fraction tracks z; permanent pools are always wet.
        fraction_ok = abs(wet_fraction - 0.5) <= _WET_TOLERANCE and permanent_wet

        score = 0.0
        if persistence_ok:
            score += 0.3
        if dries_out:
            score += 0.2
        if monotone:
            score += 0.2
        if fraction_ok:
            score += 0.3

        return ScorerResult(
            score=round(score, 4),
            value=float(active_days),
            target=(
                "active >= 4 days; dries inside 3*DRY_MEMORY; monotone "
                "decay; wet fraction at z = 0.5 within 0.05 of 0.5"
            ),
            diagnostics=diagnostics,
            passed=score >= 0.70,
        )
