"""Layer 2 of the ATDD harness: domain vocabulary (given_*, when_*, then_*).

Signatures follow §8 of the plan. No technology appears here: everything goes
through the layer-3 driver held by the `World`.
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from typing import Any, Callable

from abm_state_drivers import Rejected, Reply, StateApi

SEEDS_20 = tuple(range(1, 21))

# Two-sided 95 % Student t critical values by degrees of freedom.
_T95 = {4: 2.776, 9: 2.262, 14: 2.145, 19: 2.093, 29: 2.045}


def _t95(df: int) -> float:
    if df in _T95:
        return _T95[df]
    return 1.96 if df >= 30 else _T95[min(_T95, key=lambda k: abs(k - df))]


@dataclass
class World:
    sut: StateApi
    engines: list[str] = field(default_factory=list)
    last: Any = None
    error: Rejected | None = None
    reply: Reply | None = None
    notes: dict[str, Any] = field(default_factory=dict)

    @property
    def main(self) -> str:
        return self.engines[0]


def _attempt(w: World, fn: Callable[[], Any]) -> Any:
    """Run an order; a refusal is recorded, never raised."""
    w.error = None
    try:
        out = fn()
    except Rejected as r:
        w.error = r
        w.last = None
        return None
    w.reply = out if isinstance(out, Reply) else None
    w.last = out.value if isinstance(out, Reply) else out
    return w.last


# ---------------------------------------------------------------- given_ ---
def given_reference_field(w: World, seed: int = 7, days: int = 30, **options) -> str:
    name = options.pop("name", f"E{len(w.engines)}")
    w.sut.create_engine(name, profile="reference", seed=seed, days=days, **options)
    w.engines.append(name)
    return name


def given_wide_field(w: World, seed: int = 7, **options) -> str:
    name = options.pop("name", f"E{len(w.engines)}")
    w.sut.create_engine(name, profile="wide", seed=seed, **options)
    w.engines.append(name)
    return name


def given_load_field(w: World, seed: int = 7, **options) -> str:
    name = options.pop("name", f"E{len(w.engines)}")
    w.sut.create_engine(name, profile="load", seed=seed, **options)
    w.engines.append(name)
    return name


def given_empty_field(w: World, **options) -> str:
    name = options.pop("name", f"E{len(w.engines)}")
    w.sut.create_engine(name, profile="empty", seed=7, **options)
    w.engines.append(name)
    return name


def given_engine_pair(w: World, seed: int = 7) -> tuple[str, str]:
    return (given_reference_field(w, seed, name="A"),
            given_reference_field(w, seed, name="B"))


def given_seeded_field(w: World, spec: dict, **options) -> str:
    name = options.pop("name", f"E{len(w.engines)}")
    _attempt(w, lambda: w.sut.create_engine(
        name, profile="reference", seed=7, seeding=spec, **options))
    if w.error is None:
        w.engines.append(name)
    return name


def given_run_stopped_after(w: World, days: int, engine: str | None = None) -> None:
    w.sut.run_until(engine or w.main, days)


def given_run_in_progress(w: World, day: int, engine: str | None = None) -> None:
    """Launch the run and hold it inside `day`, so the engine is really running."""
    w.sut.launch_held(engine or w.main, day)


def given_stop_requested_during_day(w: World, day: int, engine: str | None = None) -> None:
    w.sut.launch_held(engine or w.main, day)


def given_population_limit(w: World, n: int, engine: str | None = None) -> None:
    w.sut.edit_entity(engine or w.main, "run_option", "population_limit", {"value": n})


# ----------------------------------------------------------------- when_ ---
def when_run_until(w: World, day: int, engine: str | None = None):
    return _attempt(w, lambda: w.sut.run_until(engine or w.main, day))


def when_stop_in(w: World, n: int, engine: str | None = None):
    return _attempt(w, lambda: w.sut.stop_in(engine or w.main, n))


def when_stop_now(w: World, engine: str | None = None):
    return _attempt(w, lambda: w.sut.stop_now(engine or w.main))


def when_continue(w: World, until: int | None = None, engine: str | None = None):
    return _attempt(w, lambda: w.sut.continue_run(engine or w.main, until))


def when_read(w: World, kind: str, filter: dict | None = None, engine: str | None = None,
              day: int | None = None):
    return _attempt(w, lambda: w.sut.read_state(engine or w.main, kind, filter or {}, day))


def when_read_one(w: World, kind: str, id, engine: str | None = None):
    return _attempt(w, lambda: w.sut.read_one(engine or w.main, kind, id))


def when_read_cells(w: World, cells, kinds=("mosquitos", "personas", "charcas", "enjambres"),
                    engine: str | None = None):
    return _attempt(w, lambda: w.sut.read_cells(engine or w.main, cells, kinds))


def when_count_by_cell(w: World, kind: str, by: str, engine: str | None = None):
    return _attempt(w, lambda: w.sut.count_by_cell(engine or w.main, kind, by))


def when_change_constant(w: World, path: str, value, engine: str | None = None):
    return _attempt(w, lambda: w.sut.change_constant(engine or w.main, path, value))


def when_add(w: World, kind: str, spec: dict, engine: str | None = None):
    return _attempt(w, lambda: w.sut.add_entity(engine or w.main, kind, spec))


def when_add_batch(w: World, kind: str, specs: list, engine: str | None = None):
    return _attempt(w, lambda: w.sut.add_batch(engine or w.main, kind, specs))


def when_remove(w: World, kind: str, id, engine: str | None = None):
    return _attempt(w, lambda: w.sut.remove_entity(engine or w.main, kind, id))


def when_edit(w: World, kind: str, id, changes: dict, engine: str | None = None):
    return _attempt(w, lambda: w.sut.edit_entity(engine or w.main, kind, id, changes))


def when_override_forcing(w: World, day: int, cell, variable: str, value: float,
                          engine: str | None = None):
    return _attempt(w, lambda: w.sut.override_forcing(engine or w.main, day, cell, variable, value))


def when_replay(w: World, edit_log, seed: int = 7, until: int | None = None):
    return _attempt(w, lambda: w.sut.replay_edit_log(edit_log, seed, until))


# ----------------------------------------------------------------- then_ ---
def then_completed_days(w: World, n: int, engine: str | None = None) -> None:
    got = w.sut.completed_days(engine or w.main)
    assert got == n, f"expected {n} completed days, got {got}"


def then_all_share_date(w: World, readings: list[dict], n: int) -> None:
    days = {r["completed_days"] for r in readings}
    assert days == {n}, f"readings carry days {days}, expected only {n}"


def then_state_equal(w: World, a, b) -> None:
    assert a == b, "full states differ"


def then_same_identity(w: World, before, after) -> None:
    assert before == after, f"identity changed: {before!r} -> {after!r}"


def then_rejected(w: World, code: str, text: str | None = None) -> None:
    assert w.error is not None, f"expected rejection {code}, order was accepted"
    assert w.error.code == code, f"expected {code}, got {w.error.code}"
    if text is not None:
        assert w.error.text == text, f"expected text {text!r}, got {w.error.text!r}"


def then_accepted(w: World) -> None:
    assert w.error is None, f"order refused: {w.error}"


def then_warning(w: World, code: str) -> None:
    assert w.reply is not None and code in w.reply.warnings, \
        f"expected warning {code}, got {w.reply.warnings if w.reply else None}"


def then_empty(w: World, value) -> None:
    assert len(value) == 0, f"expected empty, got {len(value)} items"


def then_engine_broken(w: World, engine: str | None = None) -> None:
    assert w.sut.is_broken(engine or w.main), "engine should be broken"


def then_readable_while_broken(w: World, mark: str, engine: str | None = None) -> None:
    out = w.sut.read_state(engine or w.main, "mosquitos", {}, None)
    assert out is not None and mark in str(out.get("mark", "")), \
        f"broken engine reading must carry {mark!r}"


def then_sum_matches(w: World, parts, total) -> None:
    assert sum(parts) == total, f"sum {sum(parts)} != total {total}"


def then_batch_accounting(w: World, applied: int, not_applied: int, reason: str) -> None:
    r = w.reply
    assert r is not None and (r.applied, r.not_applied, r.reason) == (applied, not_applied, reason), \
        f"batch accounting {r}"


def mean_difference_over_seed_pairs(run: Callable[[int, bool], float],
                                    seeds=SEEDS_20) -> tuple[float, float, float]:
    """Mean (without edit - with edit... see sign) over pairs; returns (mean, lo, hi).

    `run(seed, edited)` returns the magnitude. The difference is
    with_edit - without_edit, so a positive mean means the edit raised it.
    """
    d = [run(s, True) - run(s, False) for s in seeds]
    m = statistics.fmean(d)
    se = statistics.stdev(d) / math.sqrt(len(d)) if len(d) > 1 else float("inf")
    h = _t95(len(d) - 1) * se
    return m, m - h, m + h


def then_mean_difference_over_seed_pairs(run: Callable[[int, bool], float], sign: int,
                                         seeds=SEEDS_20) -> None:
    """sign=+1: edit raises the magnitude; -1: lowers it. 95 % CI must exclude 0."""
    m, lo, hi = mean_difference_over_seed_pairs(run, seeds)
    if sign > 0:
        assert lo > 0, f"mean diff {m:.3f}, CI [{lo:.3f}, {hi:.3f}] does not exclude 0 (expected >0)"
    else:
        assert hi < 0, f"mean diff {m:.3f}, CI [{lo:.3f}, {hi:.3f}] does not exclude 0 (expected <0)"


def then_ratio_ci_upper_within(ratios: list[float], limit: float) -> None:
    n = len(ratios)
    m = statistics.fmean(ratios)
    se = statistics.stdev(ratios) / math.sqrt(n)
    upper = m + _t95(n - 1) * se
    assert upper <= limit, f"upper CI of ratio {upper:.4f} > {limit}"


def then_outputs_equal(w: World, a, b) -> None:
    assert a == b, "outputs differ in content"


# ---------------------------------------------------------- cell oracle ---
def expected_cell(x_m: float, y_m: float, rows: int, cols: int, cell_m: float = 1000.0):
    """Independent position->cell oracle (plan §2): origin SW, x east, y north.

    Returns (row, col), or None when the position is outside the map.
    North and west borders belong to the cell; south and east do not.
    """
    col = math.floor(x_m / cell_m)                     # west border in, east border out
    row_from_south = math.ceil(y_m / cell_m) - 1       # north border in, south border out
    if not (0 <= col < cols and 0 <= row_from_south < rows):
        return None
    return (rows - 1 - row_from_south, col)
