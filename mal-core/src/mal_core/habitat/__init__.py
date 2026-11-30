"""Breeding-habitat helpers of the individual-pool model (charcas-individuales).

Submodules
----------
* ``pools``          - the pool registry in Python: PoolParams, the uniform
  thresholds ``xi`` (wet when ``z >= xi``), the 100 m artefact reader and the
  moisture index ``z`` (``update_z``, ``simulate_z``, ``wet_state``).
* ``availability``   - the cell moisture index ``z`` (exponential drying
  memory + rain recharge), including the causal warm-up.
* ``aquatic_stress`` - aquatic mechanisms: desiccation ramp (``desiccation_rate``)
  and excess larval loss on rainy days (``rain_loss``), mirroring the C++
  ``mal_abm_fast`` engine.
* ``config``         - the CONFIG singleton read from
  ``mal-core/config/model_constants.yaml``.

The Python side is pure numpy. The C++ engine re-implements the same physics;
parity is enforced by unit tests against this reference.
"""
from __future__ import annotations

from . import aquatic_stress, availability, config  # noqa: F401 - package-level access

from .config import (  # noqa: F401
    CONFIG,
    habitat_names,
    dynamics_map,
    persistent_names,
    pluvial_names,
)

HABITAT_TYPES = habitat_names()
HABITAT_DYNAMICS = dynamics_map()

__all__ = [
    "aquatic_stress",
    "availability",
    "config",
    "CONFIG",
    "HABITAT_TYPES",
    "HABITAT_DYNAMICS",
]
