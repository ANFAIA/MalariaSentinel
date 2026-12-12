"""Layer 2 of the ATDD harness for plan abm-handle-unico: domain vocabulary
(given_*, when_*, then_*). No technology appears here; everything goes through the layer-3
driver held by the `World`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from unico_drivers import (DEBUG_ROLE, AbmAccess, Edit, FrozenCliReference, Input, RunResult, Until, scan_hook,
                           scan_second_path)

STANDARD = Input(kind="standard", seed=1, days=10)
POOLS = Input(kind="E20", seed=1, days=10)
TRANSMISSION = Input(kind="transmission", seed=1, days=10)       # scenario chosen in phase 0
REFERENCE_INPUTS = {"standard": STANDARD, "pools": POOLS, "transmission": TRANSMISSION}


@dataclass
class World:
    sut: AbmAccess
    reference: FrozenCliReference = field(default_factory=FrozenCliReference)
    engines: list[str] = field(default_factory=list)
    clock: float | None = None
    last: Any = None


# ---------------------------------------------------------------- Given
def given_standard_input() -> Input:
    return STANDARD


def given_reference_input(name: str) -> Input:
    return REFERENCE_INPUTS[name]


def given_plain_input(seed: int = 1, days: int = 30) -> Input:
    """The synthetic AOI without a scenario (kind 'plain'): the input of the ensemble reference."""
    return Input(kind="plain", seed=seed, days=days)


def given_scenario(kind: str, seed: int = 1, days: int = 10, **options) -> Input:
    return Input(kind=kind, seed=seed, days=days, options=tuple(sorted(options.items())))


def given_reference_field(seed: int = 7, days: int = 12) -> Input:
    return Input(kind="reference_field", seed=seed, days=days)


def given_max_population(inp: Input, n: int) -> Input:
    return Input(inp.kind, inp.seed, inp.days, tuple(sorted({**dict(inp.options), "max_population": n}.items())))


def given_fake_clock(w: World, seconds_per_day: float) -> None:
    w.clock = seconds_per_day


def given_engine(w: World, inp: Input, days_done: int = 0) -> str:
    e = w.sut.open_engine(inp)
    w.engines.append(e)
    if days_done:
        w.sut.advance_to(e, days_done)
    return e


# ---------------------------------------------------------------- When
def when_run_abm(w: World, inp: Input, rollouts: int = 1, timeout_s: float | None = None,
                 failing_rollout: int | None = None) -> RunResult:
    w.last = w.sut.run_abm(inp, rollouts=rollouts, timeout_s=timeout_s,
                           clock_seconds_per_day=w.clock, failing_rollout=failing_rollout)
    return w.last


def when_run_command(w: World, name: str, args: dict[str, Any]) -> RunResult:
    w.last = w.sut.run_command(name, args)
    return w.last


def when_read_state_each_day(w: World, engine: str, days: int) -> list[tuple]:
    out = []
    for d in range(1, days + 1):
        w.sut.advance_to(engine, d)
        out.append(w.sut.read_state(engine))
    return out


def when_run_plain_counting_adults(w: World, inp: Input, days: int) -> list[int]:
    """A normal run, read every day. Entry 0 is the count before the first day."""
    e = given_engine(w, inp)
    counts = [w.sut.count_adults(e)]
    for d in range(1, days + 1):
        w.sut.advance_to(e, d)
        counts.append(w.sut.count_adults(e))
    return counts


def when_advance_until_more_adults_than(w: World, engine: str, seeded: int, max_days: int) -> Until:
    return w.sut.advance_until(engine, lambda e: w.sut.count_adults(e) > seeded, max_days)


def when_edit_constant(w: World, engine: str, path: str, value: Any) -> Edit:
    return w.sut.edit_constant(engine, path, value)


def when_double_constant(w: World, engine: str, path: str) -> Edit:
    return w.sut.edit_constant(engine, path, 2 * w.sut.read_constant(engine, path))


def when_advance_to(w: World, engine: str, day: int) -> int:
    return w.sut.advance_to(engine, day)


def when_read_bites(w: World, run: RunResult) -> list:
    return w.sut.read_bites(run)


def when_compile(w: World, missing: str | None = None) -> RunResult:
    w.last = w.sut.compile_engine(missing)
    return w.last


def when_search_for_second_path() -> dict[str, list[str]]:
    return scan_second_path()


def when_search_for_the_hook() -> dict[str, list[str]]:
    return scan_hook()


def given_module_and_pyarrow_loaded(w: World) -> None:
    w.sut.load_module_and_pyarrow()


# ---------------------------------------------------------------- Then
def then_outputs_equal_reference(w: World, run: RunResult, reference_name: str) -> None:
    ref = w.reference.files(reference_name)
    assert run.exit_code == 0, f"exit code {run.exit_code}: {run.message}"
    assert set(run.files) == set(ref), (
        f"different files: missing {sorted(set(ref) - set(run.files))}, extra {sorted(set(run.files) - set(ref))}")
    bad = sorted(n for n in ref if run.files[n] != ref[n])
    assert not bad, f"different content: {bad}"


def then_outputs_equal(a: RunResult, b: RunResult) -> None:
    assert a.exit_code == 0 and b.exit_code == 0, f"a run failed: {a.message!r} / {b.message!r}"
    assert a.files and b.files, "a run wrote no files"
    assert a.files == b.files, "the two runs wrote different files or content"


def then_final_states_equal_and_differ_from(a: RunResult, b: RunResult, other: RunResult) -> None:
    assert a.final_state is not None and a.final_state == b.final_state, "the final states of the two runs differ"
    assert other.final_state is not None and other.final_state != a.final_state, "the other seed gave the same final state"


def then_final_states_differ(a: tuple, b: tuple) -> None:
    assert a != b, "the final states are equal"


def then_stopped_on_day(until: Until, day: int, max_days: int) -> None:
    assert until.reached, "the condition was not reached"
    assert until.day == day <= max_days, f"stopped on day {until.day}, expected {day}"


def then_not_reached_after(until: Until, days: int) -> None:
    assert not until.reached and until.day == days, f"reached={until.reached}, day={until.day}"


def then_state_equals_plain_run(w: World, engine: str, inp: Input, day: int) -> None:
    plain = given_engine(w, inp, days_done=day)
    assert w.sut.read_state(engine) == w.sut.read_state(plain), f"state differs from a plain run of {day} days"


def then_edit_accepted(edit: Edit) -> None:
    assert edit.accepted, f"edit refused: {edit.code}"


def then_edit_rejected(edit: Edit, code: str) -> None:
    assert not edit.accepted and edit.code == code, f"expected {code}, got accepted={edit.accepted} code={edit.code}"


def then_exit_code(run: RunResult, n: int) -> None:
    assert run.exit_code == n, f"exit code {run.exit_code}, expected {n}: {run.message}"


def then_failed_and_message_has(run: RunResult, *fragments: str) -> None:
    assert run.exit_code != 0, "the command ended with code 0"
    low = run.message.lower()
    for f in fragments:
        assert f.lower() in low, f"message lacks {f!r}: {run.message!r}"


def then_rollouts_equal_solo_runs(w: World, run: RunResult, rollouts: tuple[int, ...]) -> None:
    """Data of rollout k (1-based) equals the frozen single run of seed k (`solo_seed<k>`), except the debug log."""
    for k in rollouts:
        got = {r: d for r, d in run.rollout_data.get(k, {}).items() if r != DEBUG_ROLE}
        solo = {r: d for r, d in w.reference.solo_data(k).items() if r != DEBUG_ROLE}
        assert got, f"no data for rollout {k}"
        assert got == solo, (f"rollout {k} differs from solo_seed{k}: missing {sorted(set(solo) - set(got))}, "
                             f"extra {sorted(set(got) - set(solo))}, "
                             f"different {sorted(r for r in got if r in solo and got[r] != solo[r])}")


def then_rollouts_equal_reference(w: World, run: RunResult, reference_name: str, rollouts: tuple[int, ...]) -> None:
    """Data of each listed rollout (1-based) equals the frozen rollout of the same number in `reference_name`."""
    ref = w.reference.rollout_data(reference_name)
    for k in rollouts:
        assert run.rollout_data.get(k), f"no data for rollout {k}"
        assert run.rollout_data[k] == ref[str(k)], f"rollout {k} differs from {reference_name} rollout {k}"


def then_ensemble_names_follow_reference(w: World, run: RunResult, reference_name: str) -> None:
    ref = w.reference.files(reference_name)
    assert run.exit_code == 0, f"exit code {run.exit_code}: {run.message}"
    assert set(run.files) == set(ref), f"names differ: {sorted(set(run.files) ^ set(ref))}"
    ref_side = w.reference.sidecars(reference_name)
    assert ref_side, "the reference has no sidecars to compare"
    for n, s in ref_side.items():
        assert run.sidecars.get(n) == s, f"sidecar {n}: got {run.sidecars.get(n)}, expected {s}"


def then_days_completed(run: RunResult, n: int) -> None:
    assert run.days_completed == n, f"{run.days_completed} days completed, expected {n}"


def then_can_run_again(w: World, inp: Input) -> None:
    again = w.sut.run_abm(Input(inp.kind, inp.seed, 1, inp.options))
    assert again.exit_code == 0, f"a second run failed: {again.message}"


def then_rows_equal(a: list, b: list) -> None:
    assert a == b and len(a) > 0, f"{len(a)} rows vs {len(b)} rows"


def then_verdicts_equal_before(w: World, ids: tuple[str, ...]) -> None:
    now = w.sut.scenario_verdicts(ids)
    before = {k: v for k, v in w.reference.verdicts().items() if k in ids}
    diff = {k: (before.get(k), now.get(k)) for k in ids if before.get(k) != now.get(k)}
    assert not diff, f"verdicts changed (before, now): {diff}"


def then_module_importable(w: World) -> None:
    assert w.sut.module_importable(), "the module cannot be imported after compiling"


def then_nothing_found(found: dict[str, list[str]]) -> None:
    left = {k: v for k, v in found.items() if v}
    assert not left, "still present: " + "; ".join(f"{k}: {v[:3]}" for k, v in left.items())
