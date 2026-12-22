"""Mismatch between a simulated quantity and a value measured in a paper (engine-free).

A scenario with ``targets`` is not a gate: it reports how far the simulation is from the paper. Each
target declares the value as the paper states it (``expected``), where it comes from (``source``)
and the declared seeds. This module turns the per-seed values into the mismatch; it never decides
pass or fail and it invents no band: every bound it uses is the paper's.

``stated_as`` says how the paper states the value:

* ``point``     one number, no uncertainty;
* ``point_se``  one number and its standard error (``se``);
* ``interval``  one number with the interval the paper gives (``low``, ``high``);
* ``range``     the spread the paper reports across its rows (``low``, ``high``), with the point
                when the paper also gives one.
"""
from __future__ import annotations

import math
import statistics
from typing import Any

STATED_AS = ("point", "point_se", "interval", "range")
# The relative difference is only shown when the expected value is clearly above zero: |expected|
# at least this share of the scale of the quantity (1 for a fraction, the number of observed days
# for a count of days). Below that, a percentage of a value near zero explodes and says nothing.
RELATIVE_MIN_SHARE_OF_SCALE = 0.05

# Two-sided 95 % Student t, by degrees of freedom (n - 1), from the standard table.
_T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262,
        10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110,
        18: 2.101, 19: 2.093, 20: 2.086, 25: 2.060, 30: 2.042}


def t95(df: int) -> float:
    """Two-sided 95 % t quantile for ``df`` degrees of freedom (table above; 1.96 beyond 30)."""
    if df < 1:
        raise ValueError("degrees of freedom must be at least 1")
    if df in _T95:
        return _T95[df]
    if df > 30:
        return 1.96
    lower = max(k for k in _T95 if k < df)
    upper = min(k for k in _T95 if k > df)
    w = (df - lower) / (upper - lower)
    return _T95[lower] + w * (_T95[upper] - _T95[lower])


def validate_target(target: dict[str, Any]) -> None:
    """Rejects a target with no unit, no source or no ``stated_as`` (and the values it then needs)."""
    tid = target.get("id", "?")
    for key in ("id", "metric", "quantity"):
        if not target.get(key):
            raise ValueError(f"target {tid}: missing {key}")
    if not target.get("unit"):
        raise ValueError(f"target {tid}: missing unit")
    source = target.get("source") or {}
    if not source.get("ref") or not source.get("locator"):
        raise ValueError(f"target {tid}: missing source (ref and locator)")
    exp = target.get("expected") or {}
    stated = exp.get("stated_as")
    if stated not in STATED_AS:
        raise ValueError(f"target {tid}: stated_as must be one of {STATED_AS}, not {stated!r}")
    if stated in ("point", "point_se") and exp.get("point") is None:
        raise ValueError(f"target {tid}: stated_as {stated} needs a point")
    if stated == "point_se" and exp.get("se") is None:
        raise ValueError(f"target {tid}: stated_as point_se needs se")
    if stated in ("interval", "range") and (exp.get("low") is None or exp.get("high") is None):
        raise ValueError(f"target {tid}: stated_as {stated} needs low and high")
    seeds = target.get("seeds") or {}
    if not isinstance(seeds.get("first"), int) or not isinstance(seeds.get("count"), int) or seeds["count"] < 2:
        raise ValueError(f"target {tid}: seeds needs an integer first and a count of at least 2")


def seeds_of(target: dict[str, Any]) -> list[int]:
    """The declared consecutive seed list."""
    return [target["seeds"]["first"] + k for k in range(target["seeds"]["count"])]


def summarise(values: list[float]) -> dict[str, Any]:
    """mean, sd, se = sd / sqrt(n), 95 % interval of the mean (t) and the values."""
    n = len(values)
    if n < 2:
        raise ValueError("at least two values are needed for a spread")
    mean = statistics.fmean(values)
    sd = statistics.stdev(values)
    se = sd / math.sqrt(n)
    half = t95(n - 1) * se
    return {"mean": mean, "sd": sd, "se": se, "n": n, "ci95": [mean - half, mean + half],
            "values": [float(v) for v in values]}


def relative_allowed(expected: float, scale: float) -> bool:
    return abs(expected) >= RELATIVE_MIN_SHARE_OF_SCALE * abs(scale)


def mismatch_of(target: dict[str, Any], values: list[float]) -> dict[str, Any]:
    """One report entry: the declared target plus the simulated summary and the mismatch."""
    validate_target(target)
    exp = target["expected"]
    sim = summarise(values)
    mean = sim["mean"]
    stated = exp["stated_as"]
    point = exp.get("point")
    low, high = exp.get("low"), exp.get("high")

    signed = None if point is None else mean - point
    scale = target.get("scale")
    if scale is None:
        scale = 1.0 if target["unit"] in ("fraction", "share") else (abs(point) if point is not None else 1.0)
    relative = None
    if point is not None and signed is not None and relative_allowed(point, scale):
        relative = 100.0 * signed / abs(point)

    distance = status = None
    if stated in ("interval", "range"):
        if low <= mean <= high:
            distance, status = 0.0, "inside"
        else:
            distance = mean - high if mean > high else mean - low
            ci_lo, ci_hi = sim["ci95"]
            status = "overlap-only" if (ci_hi >= low and ci_lo <= high) else "outside"
    if signed is None and distance is not None:
        signed = distance        # the paper states no single value: the distance to its interval

    z = None
    if stated == "point_se":
        denom = math.hypot(sim["se"], float(exp["se"]))
        z = None if denom == 0.0 else signed / denom

    return {
        "target": target["id"], "quantity": target["quantity"], "unit": target["unit"],
        "expected": dict(exp), "source": dict(target["source"]), "simulated": sim,
        "mismatch": {"signed": signed, "relative_pct": relative, "interval_distance": distance,
                     "interval_status": status, "z": z},
    }
