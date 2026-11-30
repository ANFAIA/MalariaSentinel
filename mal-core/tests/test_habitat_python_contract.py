"""Unit tests for the Python habitat contract (pluvial state and aquatic stress).

Parity: the numeric assertions on the pluvial recursion are mirrored by a C++
assertion in ``mal-core/src/mal_core/abm/tests/test_habitat_availability.cpp``.

Removed with the individual breeding pools (charcas-individuales): the static
potential mapping (``potential.py``), the species capacity and the
Beverton-Holt K (``capacity.py``) and the urban and open-pluvial coefficients
were tests of that retired code and are no longer here.
"""
from __future__ import annotations

import math

import numpy as np
from mal_core.habitat.config import CONFIG

from mal_core.habitat import aquatic_stress, availability

# ---------------------------------------------------------------------------
# package exports (task-01 B2): __all__ must resolve for every name
# ---------------------------------------------------------------------------

def test_star_import_exports_resolve():
    import mal_core.habitat as hab

    namespace: dict[str, object] = {}
    exec("from mal_core.habitat import *", namespace)  # noqa: S102
    for name in hab.__all__:
        assert name in namespace, f"{name} declared in __all__ but not exported"
        assert getattr(hab, name) is namespace[name]


# ---------------------------------------------------------------------------
# availability.py - pluvial response (plan 02 §5.2)
# ---------------------------------------------------------------------------

def test_no_rain_decay_matches_exponential_memory():
    z0 = np.array([1.0, 0.4])
    z1 = availability.update_pluvial_state(z0, 0.0)
    assert np.allclose(z1, z0 * math.exp(
        -1.0 / float(CONFIG["pluvial"]["dry_memory_days"])))


def test_heavy_rain_repractives_toward_full():
    z = availability.update_pluvial_state(0.0, 100.0)
    expected = 1.0 - math.exp(
        -100.0 / float(CONFIG["pluvial"]["rain_scale_mm"]))
    assert math.isclose(float(z), expected)


def test_reference_example_20mm_from_cold_start():
    # Canonical rain_scale_mm=2.5 (engine value): recharge = 1 - e^-8.
    z = availability.update_pluvial_state(0.0, 20.0)
    assert math.isclose(float(z), 1.0 - math.exp(-20.0 / 2.5), rel_tol=1e-9)


def test_cold_start_is_zero():
    z = availability.warm_up_pluvial(np.array([0.0, 0.0, 0.0]))
    assert math.isclose(float(z), 0.0)


def test_warmup_causal_heavy_pre_rain_raises_day0():
    # A heavy shower on the last warm-up day must raise day-0 z.
    z = availability.warm_up_pluvial(np.array([0.0, 0.0, 50.0]))
    assert float(z) > 0.0


# ---------------------------------------------------------------------------
# aquatic_stress.py - desiccation and rain loss (plan 02 §7.2, TP §5-§6)
# ---------------------------------------------------------------------------

def test_desiccation_grace_then_ramp_to_baseline():
    _aq = CONFIG["aquatic_stress"]
    grace = int(_aq["desicc_grace_days"])
    assert aquatic_stress.desiccation_rate(grace) == 0.0
    rate = aquatic_stress.desiccation_rate(grace + 20)
    base = float(_aq["desicc_base_daily"])
    assert 0.0 < rate <= base
    assert math.isclose(rate, base, rel_tol=0.05)


def test_rain_loss_zero_on_dry_day_and_saturating():
    l_max = float(CONFIG["rain_loss"]["l_max"])
    assert aquatic_stress.rain_loss_probability(0.0) == 0.0
    assert 0.0 < aquatic_stress.rain_loss_probability(10.0) < l_max
    assert math.isclose(aquatic_stress.rain_loss_probability(1000.0), l_max,
                        rel_tol=1e-6)


def test_rain_loss_scales_by_stage_ratio():
    rl = CONFIG["rain_loss"]
    assert math.isclose(aquatic_stress.stage_ratio("L4"),
                        float(rl["stage_ratio_l4"]))
    assert math.isclose(aquatic_stress.rain_loss(40.0, "L4"),
                        float(rl["stage_ratio_l4"])
                        * aquatic_stress.rain_loss_probability(40.0))


# ---------------------------------------------------------------------------
# pluvial configuration
# ---------------------------------------------------------------------------

def test_activation_scales_documented():
    assert CONFIG["pluvial"]["rain_scale_mm"] > 0.0
    assert CONFIG["pluvial"]["dry_memory_days"] > 0.0
