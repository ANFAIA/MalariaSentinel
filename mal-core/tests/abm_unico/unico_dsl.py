"""Layer 2 of the ATDD harness for plan abm-handle-unico: domain vocabulary
(given_*, when_*, then_*). No technology appears here; everything goes through the layer-3
driver held by the `World`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from unico_drivers import DEBUG_ROLE, AbmAccess, Edit, Input, RunResult, Until

STANDARD = Input(kind="standard", seed=1, days=10)


@dataclass
class World:
    sut: AbmAccess
    engines: list[str] = field(default_factory=list)
    clock: float | None = None
    last: Any = None


# ---------------------------------------------------------------- Given
def given_standard_input() -> Input:
    return STANDARD


def given_plain_input(seed: int = 1, days: int = 30) -> Input:
    """The synthetic AOI without a scenario (kind 'plain')."""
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


def when_compile(w: World, missing: str | None = None) -> RunResult:
    w.last = w.sut.compile_engine(missing)
    return w.last


# ---------------------------------------------------------------- Then
# File names of a run of the plain AOI with seed 1: the ensemble stem (rollout 0 uses seed 1 too).
ENSEMBLE_STEM = "accra-synth-10x10_abm_seed0001"
SWARM_FILE = "swarm_sites.json"        # rollout 0 keeps this name without a suffix (commit 614d6fe)
_SUFFIX = re.compile(r"_seed(\d{4})")


def _rollout_index_of(name: str) -> int | None:
    """The rollout a file of an ensemble belongs to: the index of its one `_seed000k` suffix, read after the
    ensemble stem when the file has it. None when the name does not follow the convention."""
    if name == SWARM_FILE:
        return 0
    rest = name[len(ENSEMBLE_STEM):] if name.startswith(ENSEMBLE_STEM) else name
    found = _SUFFIX.findall(rest)
    return int(found[0]) if len(found) == 1 else None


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


def then_ensemble_names_follow_convention(run: RunResult, rollouts: int) -> None:
    """Every file carries the suffix `_seed000k` of its rollout k (0-based), once; the only exception is
    `swarm_sites.json`, the file of rollout 0. Every rollout has files."""
    assert run.exit_code == 0, f"exit code {run.exit_code}: {run.message}"
    index = {n: _rollout_index_of(n) for n in run.files}
    bad = sorted(n for n, k in index.items() if k is None or not 0 <= k < rollouts)
    assert not bad, f"names that do not follow the convention: {bad[:5]}"
    assert set(index.values()) == set(range(rollouts)), f"rollouts with files: {sorted(set(index.values()))}"


def then_ensemble_sidecars(run: RunResult, rollouts: int) -> None:
    """The sidecars give n_rollouts = `rollouts`, and their rollout_index is the index of the rollout in the name."""
    counts = [s["n_rollouts"] for s in run.sidecars.values() if "n_rollouts" in s]
    assert counts, "no sidecar says n_rollouts"
    assert all(c == rollouts for c in counts), f"n_rollouts values: {sorted(set(counts))}"
    indices = set()
    for name, side in run.sidecars.items():
        if "rollout_index" not in side:
            continue
        k = _rollout_index_of(name)
        assert side["rollout_index"] == k, f"{name}: rollout_index {side['rollout_index']}, its name says {k}"
        indices.add(side["rollout_index"])
    assert indices == set(range(rollouts)), f"rollout_index values: {sorted(indices)}"


def _data_roles(run: RunResult, k: int) -> dict[str, str]:
    """Digest of each data file of rollout k (1-based) by role, without the debug log."""
    return {r: d for r, d in run.rollout_data.get(k, {}).items() if r != DEBUG_ROLE}


def then_rollouts_equal_solo_runs(run: RunResult, solos: list[RunResult]) -> None:
    """Data of rollout k (1-based) equals the data of the single run of seed k (`solos[k - 1]`), except the debug log."""
    for k, solo in enumerate(solos, start=1):
        assert solo.exit_code == 0, f"the single run of seed {k} failed: {solo.message}"
        got, expected = _data_roles(run, k), _data_roles(solo, 1)
        assert got, f"no data for rollout {k}"
        assert got == expected, (f"rollout {k} differs from its single run: missing {sorted(set(expected) - set(got))}, "
                                 f"extra {sorted(set(got) - set(expected))}, "
                                 f"different {sorted(r for r in got if r in expected and got[r] != expected[r])}")


def then_rollouts_equal_clean_run(run: RunResult, clean: RunResult, rollouts: tuple[int, ...]) -> None:
    """Data of each listed rollout (1-based) equals the data of the same rollout in the run without failure."""
    assert clean.exit_code == 0, f"the run without failure failed: {clean.message}"
    for k in rollouts:
        assert run.rollout_data.get(k), f"no data for rollout {k}"
        assert run.rollout_data[k] == clean.rollout_data.get(k), f"rollout {k} differs from the run without failure"


def then_days_completed(run: RunResult, n: int) -> None:
    assert run.days_completed == n, f"{run.days_completed} days completed, expected {n}"


def then_can_run_again(w: World, inp: Input) -> None:
    again = w.sut.run_abm(Input(inp.kind, inp.seed, 1, inp.options))
    assert again.exit_code == 0, f"a second run failed: {again.message}"


def then_module_importable(w: World) -> None:
    assert w.sut.module_importable(), "the module cannot be imported after compiling"
