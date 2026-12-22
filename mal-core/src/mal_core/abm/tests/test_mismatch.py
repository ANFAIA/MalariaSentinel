"""Tests of scenarios/mismatch.py with hand-checked numbers. No engine."""
from __future__ import annotations

import math

import pytest

from scenarios import mismatch as m


def target(**over):
    t = {"id": "X.q", "metric": "q", "quantity": "a quantity", "unit": "days",
         "expected": {"point": 60.0, "se": 10.0, "low": None, "high": None, "stated_as": "point_se"},
         "source": {"ref": "Someone et al. 2000", "locator": "Table 1"},
         "seeds": {"first": 1, "count": 4}}
    t.update(over)
    return t


def test_summary_of_four_values_by_hand():
    s = m.summarise([50.0, 60.0, 70.0, 80.0])
    assert s["mean"] == 65.0
    assert s["sd"] == pytest.approx(math.sqrt(500 / 3))          # squares 225+25+25+225 over 3
    assert s["se"] == pytest.approx(s["sd"] / 2)
    half = 3.182 * s["se"]                                        # t(0.975, 3 df) = 3.182
    assert s["ci95"] == pytest.approx([65.0 - half, 65.0 + half])
    assert s["n"] == 4


def test_point_se_reports_difference_relative_and_z():
    r = m.mismatch_of(target(scale=366.0), [50.0, 60.0, 70.0, 80.0])
    mm = r["mismatch"]
    assert mm["signed"] == 5.0                                    # 65 - 60
    assert mm["relative_pct"] == pytest.approx(100 * 5 / 60)
    se_sim = math.sqrt(500 / 3) / 2
    assert mm["z"] == pytest.approx(5.0 / math.hypot(se_sim, 10.0))
    assert mm["interval_distance"] is None and mm["interval_status"] is None


def test_relative_is_withheld_when_the_expected_value_is_near_zero():
    t = target(expected={"point": 2.0, "se": 1.0, "low": None, "high": None, "stated_as": "point_se"}, scale=366.0)
    assert m.mismatch_of(t, [1.0, 2.0, 3.0, 4.0])["mismatch"]["relative_pct"] is None   # 2 < 0.05 * 366
    assert m.relative_allowed(18.3, 366.0) and not m.relative_allowed(18.2, 366.0)


def test_point_has_no_z_and_fraction_scale_is_one():
    t = target(unit="fraction", expected={"point": 0.49, "se": None, "low": None, "high": None, "stated_as": "point"})
    mm = m.mismatch_of(t, [0.40, 0.42, 0.44, 0.46])["mismatch"]
    assert mm["z"] is None
    assert mm["signed"] == pytest.approx(0.43 - 0.49)
    assert mm["relative_pct"] == pytest.approx(100 * (0.43 - 0.49) / 0.49)


def test_interval_inside_outside_and_overlap_only():
    exp = {"point": 0.90, "se": None, "low": 0.85, "high": 0.95, "stated_as": "interval"}
    t = target(unit="fraction", expected=exp)
    inside = m.mismatch_of(t, [0.88, 0.90, 0.92, 0.90])["mismatch"]
    assert inside["interval_status"] == "inside" and inside["interval_distance"] == 0.0
    outside = m.mismatch_of(t, [0.60, 0.61, 0.62, 0.61])["mismatch"]       # CI far below 0.85
    assert outside["interval_status"] == "outside"
    assert outside["interval_distance"] == pytest.approx(0.61 - 0.85)
    assert outside["z"] is None
    wide = m.mismatch_of(t, [0.60, 0.70, 0.80, 0.78])["mismatch"]          # mean 0.72, CI reaches 0.85
    assert wide["interval_status"] == "overlap-only"
    assert wide["interval_distance"] == pytest.approx(0.72 - 0.85)


def test_range_without_a_point_uses_the_distance_to_the_range():
    t = target(unit="fraction", expected={"point": None, "se": None, "low": 0.3, "high": 0.6, "stated_as": "range"})
    mm = m.mismatch_of(t, [0.7, 0.7, 0.7, 0.72])["mismatch"]
    assert mm["signed"] == pytest.approx(0.705 - 0.6) and mm["relative_pct"] is None


def test_same_values_give_the_same_mismatch_and_the_seeds_are_consecutive():
    t = target()
    vals = [51.0, 62.0, 70.0, 73.0]
    assert m.mismatch_of(t, vals) == m.mismatch_of(t, list(vals))
    assert m.seeds_of(t) == [1, 2, 3, 4]


@pytest.mark.parametrize("bad", [
    {"unit": ""}, {"source": {"ref": "x"}}, {"source": None},
    {"expected": {"point": 1.0, "stated_as": "guess"}},
    {"expected": {"point": 1.0, "stated_as": "point_se"}},
    {"expected": {"point": 1.0, "stated_as": "interval"}},
    {"seeds": {"first": 1, "count": 1}},
])
def test_a_target_without_unit_source_or_stated_as_is_rejected(bad):
    with pytest.raises(ValueError):
        m.validate_target(target(**bad))


def test_declared_targets_of_the_scenarios_are_valid():
    from scenarios import harness as h

    for sid in ("E13", "E24", "E41"):
        ts = h.load_spec(sid)["targets"]
        assert ts
        for t in ts:
            m.validate_target(t)
            assert t["seeds"]["count"] == 10
