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
    config: dict[str, Any] = field(default_factory=dict)

    @property
    def main(self) -> str:
        return self.engines[0]


class Refused:
    """Returned by an order the API refused. Using it as data fails the test with the
    refusal, instead of a TypeError (the refusal itself is in `w.error`)."""

    def __init__(self, err: Rejected):
        self._err = err

    def _boom(self, *_a, **_k):
        raise AssertionError(f"order was refused, no data to use: {self._err}")

    __getitem__ = __iter__ = __len__ = __bool__ = __eq__ = _boom


KINDS = ("mosquitos", "personas", "picaduras", "charcas", "cohortes", "enjambres", "constantes",
         "forzamiento", "estadísticas", "registro_de_ediciones")
REFERENCE_GRID = (8, 8)


def _attempt(w: World, fn: Callable[[], Any]) -> Any:
    """Run an order; a refusal is recorded in `w.error` and a `Refused` is returned."""
    w.error = None
    try:
        out = fn()
    except Rejected as r:
        w.error = r
        w.last = None
        return Refused(r)
    w.reply = out if isinstance(out, Reply) else None
    w.last = out.value if isinstance(out, Reply) else out
    return w.last


# ---------------------------------------------------------------- given_ ---
def given_reference_field(w: World, seed: int = 7, days: int = 30, **options) -> str:
    name = options.pop("name", f"E{len(w.engines)}")
    w.sut.create_engine(name, profile="reference", seed=seed, days=days, **{**w.config, **options})
    w.engines.append(name)
    return name


def given_cli_field(w: World, name: str | None = None, days: int = 3, seed: int = 7, **flags) -> str:
    """An engine built by the command line (create_engine_cli); the flags are its options."""
    name = name or f"C{len(w.engines)}"
    w.sut.create_engine_cli(name, days=days, seed=seed, **flags)
    w.engines.append(name)
    return name


def given_wide_field(w: World, seed: int = 7, **options) -> str:
    name = options.pop("name", f"E{len(w.engines)}")
    w.sut.create_engine(name, profile="wide", seed=seed, **{**w.config, **options})
    w.engines.append(name)
    return name


def given_load_field(w: World, seed: int = 7, **options) -> str:
    name = options.pop("name", f"E{len(w.engines)}")
    w.sut.create_engine(name, profile="load", seed=seed, **{**w.config, **options})
    w.engines.append(name)
    return name


def given_empty_field(w: World, **options) -> str:
    name = options.pop("name", f"E{len(w.engines)}")
    w.sut.create_engine(name, profile="empty", seed=7, **{**w.config, **options})
    w.engines.append(name)
    return name


def given_engine_pair(w: World, seed: int = 7) -> tuple[str, str]:
    return (given_reference_field(w, seed, name="A"),
            given_reference_field(w, seed, name="B"))


def given_seeded_field(w: World, spec: dict, **options) -> str:
    name = options.pop("name", f"E{len(w.engines)}")
    _attempt(w, lambda: w.sut.create_engine(
        name, profile="reference", seed=7, seeding=spec, **{**w.config, **options}))
    if w.error is None:
        w.engines.append(name)
    return name


def given_run_stopped_after(w: World, days: int, engine: str | None = None) -> None:
    w.sut.run_until(engine or w.main, days)


def given_run_in_progress(w: World, day: int, engine: str | None = None,
                          until: int | None = None) -> None:
    """Launch the run and hold it inside `day`, so the engine is really running."""
    w.sut.launch_held(engine or w.main, day, until)


def given_population_limit(w: World, n: int) -> None:
    w.config["population_limit"] = n


def given_transmission_active(w: World) -> None:
    w.config["transmission"] = True


def given_mobility(w: World, on: bool) -> None:
    w.config["mobility"] = on


def given_no_wind_field(w: World) -> None:
    w.config["wind_migration"] = False


def given_engine_with_cap_exceeded_on_day(w: World, day: int, seed: int = 7) -> str:
    """Engine whose population cap is exceeded while computing `day` (cap chosen by
    observing the uncapped run), run until it breaks. Returns the engine name."""
    probe = given_reference_field(w, seed=seed, name=f"probe{len(w.engines)}")
    when_run_until(w, day - 1, engine=probe)
    pop_before = len(when_read(w, "mosquitos", engine=probe)["items"])
    when_run_until(w, day, engine=probe)
    pop_day = len(when_read(w, "mosquitos", engine=probe)["items"])
    assert pop_day > pop_before, f"precondition: seed {seed} population does not grow on day {day}"
    name = given_reference_field(w, seed=seed, name=f"capped{len(w.engines)}", population_limit=pop_before)
    when_run_until(w, day + 6, engine=name)
    return name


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
    assert kind in KINDS, f"unknown reading kind {kind!r}"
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


def when_release_hold(w: World, engine: str | None = None):
    return _attempt(w, lambda: w.sut.release_hold(engine or w.main))


def when_wait_idle(w: World, engine: str | None = None):
    return _attempt(w, lambda: w.sut.wait_idle(engine or w.main))


def dump_state(w: World, engine: str | None = None):
    """Complete state of an engine at its last completed day (see glossary 'Estado completo')."""
    return w.sut.state_dump(engine or w.main)


def read_edit_log(w: World, engine: str | None = None):
    return w.sut.read_edit_log(engine or w.main)


def read_forcing(w: World, engine: str, day: int, cell, variable: str):
    return w.sut.read_forcing(engine, day, cell, variable)


def constants_inventory(w: World):
    return w.sut.constants_inventory()


def read_density_grid(w: World, engine: str | None = None):
    return w.sut.read_density_grid(engine or w.main)


def debug_view_count(w: World, engine: str, what: str):
    return w.sut.debug_view_count(engine, what)


def animation_count(w: World, engine: str, what: str):
    return w.sut.animation_count(engine, what)


def consumer_output(w: World, consumer: str, seed: int, via: str):
    return w.sut.consumer_output(consumer, seed, via)


def outputs_of_cli_and_api(w: World, seed: int, days: int):
    """The reference field run by the compiled command-line program and, aside, through the state API:
    {"cli": {...}, "api": {...}} with the exit code and the sha256 of every final output file."""
    return w.sut.cli_outputs_vs_api(seed=seed, days=days)


def completed_days(w: World, engine: str | None = None) -> int:
    return w.sut.completed_days(engine or w.main)


def different_value(old):
    """A value of the same type as `old` that differs from it."""
    if isinstance(old, bool):
        return not old
    if isinstance(old, (int, float)):
        return old + 1
    if isinstance(old, str):
        return old + "_x"
    if isinstance(old, list):
        return list(reversed(old)) if list(reversed(old)) != old else old + old[:1]
    return old


# ----------------------------------------------------------------- then_ ---
def then_completed_days(w: World, n: int, engine: str | None = None) -> None:
    got = w.sut.completed_days(engine or w.main)
    assert got == n, f"expected {n} completed days, got {got}"


def then_all_share_date(w: World, readings: list[dict], n: int) -> None:
    days = {r["completed_days"] for r in readings}
    assert days == {n}, f"readings carry days {days}, expected only {n}"


def then_state_equal(w: World, a, b) -> None:
    assert a == b, "full states differ"


def for_each_seed_pair(run: Callable[[int, bool], float], seeds=SEEDS_20) -> list[float]:
    """Differences (with edit - without edit) of a magnitude, one per seed."""
    return [run(s, True) - run(s, False) for s in seeds]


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
    """Mean of (with edit - without edit) over seed pairs; returns (mean, lo, hi).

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


def then_median_time_within(with_times: list[float], without_times: list[float],
                            percent: float = 2.0, ci95: bool = True) -> None:
    """Upper bound of the 95 % bootstrap CI of median(with)/median(without) <= 1 + percent/100."""
    import random
    rng = random.Random(0)
    ratios = []
    for _ in range(2000):
        a = [rng.choice(with_times) for _ in with_times]
        b = [rng.choice(without_times) for _ in without_times]
        ratios.append(statistics.median(a) / statistics.median(b))
    ratios.sort()
    upper = ratios[int(0.975 * len(ratios))] if ci95 else statistics.median(with_times) / statistics.median(without_times)
    assert upper <= 1 + percent / 100.0, f"median ratio upper bound {upper:.4f} > {1 + percent / 100.0}"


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
