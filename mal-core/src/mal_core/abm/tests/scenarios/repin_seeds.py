"""Re-pin the seed of a gate scenario (E01A, E01B, ...).

A gate pins one seed. The seed is only a fixture when the outcome it pins is
common among the seeds: this script runs the scenario over a range of seeds,
classifies every run into an outcome, and prints the table, the fraction of
each outcome and the lowest seed that gives each one.

When to run it: a scenario fails because its pinned seed no longer gives the
outcome (the engine or the spec changed). Do not pick a new seed by hand.

    cd mal-core
    uv run python src/mal_core/abm/tests/scenarios/repin_seeds.py E01A \\
        --seeds 20261101-20261200 --outcome no_human_bite_alive --min-fraction 0.05
    uv run python src/mal_core/abm/tests/scenarios/repin_seeds.py E01B \\
        --seeds 20261101-20261200 --outcome human_bite_at_person --min-fraction 0.05
    # the same scan with the person 300 m away (the distance is an argument, the file is not edited)
    ... --distance-m 300
    uv run python src/mal_core/abm/tests/scenarios/repin_seeds.py E03 \\
        --seeds 20261101-20261200 --outcome bites_on_3_days_alive

    # determinism of one pinned seed: two runs, identical artefact digests
    ... --verify 20261117

Outcomes (one per run, from the debug bites file and the cohort log):

* ``human_bite_at_person``  the first human bite lands within 1 m of the person
* ``human_bite_elsewhere``  a human bite away from the person (should not happen with one person)
* ``no_human_bite_alive``   no human bite and the female alive on the last day
* ``no_human_bite_dead``    no human bite and the female dead on the last day

E03 (an uninseminated female keeps host-seeking; no person outcome, bites of any kind count):

* ``bites_on_3_days_alive``      alive on the last day and bitten (human or animal) on at least
                                 ``E03_MIN_BITE_DAYS`` days
* ``bites_on_fewer_days_alive``  alive on the last day, bitten on fewer days
* ``female_dead``                dead on the last day

E07 (a host-seeking female and a gravid, inseminated female; no person in reach; the outcome
is that of the gravid female, the seeded agent with uid 1):

* ``lays_at_pool_unbitten``  she lays in the pool within the window and took no bite before the lay day
* ``bitten_before_lay``      she took a bite before her first lay (the gate of B fails)
* ``no_lay_in_window``       she never lays in the pool within the window

Exit status: 0 when the outcome asked for reaches ``--min-fraction`` (and, with
``--verify``, the two runs are identical); 1 otherwise. The scan runs the seeds one
after the other: every run rewrites the AOI scenario copy, so runs must not overlap.
"""

from __future__ import annotations

import argparse
import copy
import math
import shutil
import sys
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))      # ``import scenarios`` (the package of the harness)

from scenarios import harness as h  # noqa: E402

OUTCOMES = ("human_bite_at_person", "human_bite_elsewhere", "no_human_bite_alive", "no_human_bite_dead")
E03_OUTCOMES = ("bites_on_3_days_alive", "bites_on_fewer_days_alive", "female_dead")
E03_MIN_BITE_DAYS = 3          # the E03 gate: bites (any host) on at least this many days
E07_OUTCOMES = ("lays_at_pool_unbitten", "bitten_before_lay", "no_lay_in_window")
E07_GRAVID_UID = 1             # seeded agents hold the smallest uids, in spec order: agent 1 is the gravid female
E07_POOL_ID = 0
DEFAULT_OUTCOME = {"E03": "bites_on_3_days_alive", "E07": "lays_at_pool_unbitten"}
BITE_RADIUS_M = 1.0


def parse_seeds(text: str) -> list[int]:
    """``20261101-20261200`` or ``20261101,20261117`` (or a mix of both)."""
    out: list[int] = []
    for part in text.split(","):
        part = part.strip()
        if "-" in part:
            lo, hi = part.split("-", 1)
            out.extend(range(int(lo), int(hi) + 1))
        elif part:
            out.append(int(part))
    return out


def classify(alive_last_day: bool, human_bites: Any, person_xy: tuple[float, float]) -> str:
    """The outcome of one run. ``human_bites`` is the human rows of the bites file (may be empty)."""
    if len(human_bites):
        first = human_bites.sort_values(["day", "phase"]).iloc[0]
        dist = math.hypot(float(first["x_m"]) - person_xy[0], float(first["y_m"]) - person_xy[1])
        return "human_bite_at_person" if dist <= BITE_RADIUS_M else "human_bite_elsewhere"
    return "no_human_bite_alive" if alive_last_day else "no_human_bite_dead"


def outcomes_of(sid: str) -> tuple[str, ...]:
    if sid == "E07":
        return E07_OUTCOMES
    return E03_OUTCOMES if sid == "E03" else OUTCOMES


def classify_e07(agents: Any, bites: Any) -> tuple[str, int | None]:
    """The outcome of one E07 run and the day of the gravid female's first lay (None when she never lays).

    The lay is the first day on which her ``pool_id`` (the target of the day's oviposition, set only by
    an oviposition) is the breeding pool. Before that day she is OVIPOSITION_SEEKING or GRAVID, and those
    states take no blood meal, so a bite before the lay is a failure of the gate."""
    g = agents[agents["uid"] == E07_GRAVID_UID].sort_values("day")
    laid = g[g["pool_id"] == E07_POOL_ID]
    if not len(laid):
        return "no_lay_in_window", None
    lay_day = int(laid.iloc[0]["day"])
    mine = bites[bites["mosquito_uid"] == E07_GRAVID_UID]
    if len(mine[mine["day"] < lay_day]):
        return "bitten_before_lay", lay_day
    return "lays_at_pool_unbitten", lay_day


def classify_e03(alive_last_day: bool, bite_days: int) -> str:
    """The outcome of one E03 run: the female alive on the last day, and on how many days she bit."""
    if not alive_last_day:
        return "female_dead"
    return "bites_on_3_days_alive" if bite_days >= E03_MIN_BITE_DAYS else "bites_on_fewer_days_alive"


def _spec_at_distance(spec: dict[str, Any], distance_m: float | None) -> dict[str, Any]:
    """The spec with the person ``distance_m`` east of the female (the geometry of the file when None)."""
    if distance_m is None:
        return spec
    out = copy.deepcopy(spec)
    female = out["agents"][0]
    out["humans"][0]["x"] = female["x"] + distance_m
    out["humans"][0]["y"] = female["y"]
    return out


@contextmanager
def _with_spec(sid: str, spec: dict[str, Any]) -> Iterator[None]:
    """The harness reads the spec of ``sid`` through ``load_spec``: give it the patched spec in memory."""
    original = h.load_spec
    h.load_spec = lambda scenario_id, scenarios_dir=h.SCENARIOS_DIR: (
        copy.deepcopy(spec) if scenario_id == sid else original(scenario_id, scenarios_dir))
    try:
        yield
    finally:
        h.load_spec = original


def run_one(sid: str, seed: int, scratch: Path, spec: dict[str, Any], keep: bool) -> dict[str, Any]:
    """One run of ``sid`` with ``seed`` on the synthetic AOI, classified, with its artefact digests."""
    root = scratch / f"seed{seed:08d}"
    with _with_spec(sid, spec):
        (run,) = h.run_scenario(sid, out_root=root, debug=True, seed_override=seed)
    bites = h._read_frame(next(run.out_dir.glob("*_bites.parquet")))
    human = bites[bites["host"] == "HUMAN"]
    person = (float(spec["humans"][0]["x"]), float(spec["humans"][0]["y"]))
    alive = run.observed["alive_by_day"][-1] == 1
    bite_days = len({b["day"] for b in run.observed.get("bites_by_day", [])
                     if b["human_successful"] + b["animal_successful"] > 0})
    lay_day = None
    if sid == "E07":
        agents = h._read_frame(next(run.out_dir.glob("*_agents.parquet")))
        outcome, lay_day = classify_e07(agents, bites)
    else:
        outcome = classify_e03(alive, bite_days) if sid == "E03" else classify(alive, human, person)
    row = {
        "seed": seed,
        "outcome": outcome,
        "alive_last_day": int(alive),
        "bite_days": bite_days,
        "human_bites": int(len(human)),
        "animal_bites": int(run.observed.get("animal_bites_total", 0)),
        "first_human_day": int(human.sort_values(["day", "phase"]).iloc[0]["day"]) if len(human) else None,
        "lay_day": lay_day,
        "digest": h.artifact_digests(run.out_dir),
    }
    if not keep:
        shutil.rmtree(root, ignore_errors=True)
    return row


def scan(sid: str, seeds: list[int], scratch: Path, distance_m: float | None, keep: bool) -> list[dict[str, Any]]:
    spec = _spec_at_distance(h.load_spec(sid), distance_m)
    return [run_one(sid, s, scratch, spec, keep) for s in seeds]


def report(rows: list[dict[str, Any]], outcome: str, min_fraction: float, outcomes: tuple[str, ...] = OUTCOMES) -> bool:
    total = len(rows)
    counts = Counter(r["outcome"] for r in rows)
    print(f"{'seed':>10}  {'outcome':<22} {'alive_d10':>9} {'bite_days':>9} {'human':>5} {'animal':>6} "
          f"{'1st_human_day':>13} {'lay_day':>7}")
    for r in rows:
        print(f"{r['seed']:>10}  {r['outcome']:<22} {r['alive_last_day']:>9} {r['bite_days']:>9} {r['human_bites']:>5} "
              f"{r['animal_bites']:>6} {str(r['first_human_day'] or '-'):>13} {str(r.get('lay_day') or '-'):>7}")
    print("\noutcome                 runs   fraction   lowest seed")
    for o in outcomes:
        n = counts.get(o, 0)
        lowest = min((r["seed"] for r in rows if r["outcome"] == o), default=None)
        print(f"{o:<22} {n:>5}   {n / total:>8.3f}   {lowest if lowest is not None else '-'}")
    frac = counts.get(outcome, 0) / total if total else 0.0
    ok = frac >= min_fraction
    print(f"\nrequested outcome {outcome!r}: fraction {frac:.3f} vs minimum {min_fraction:.3f} -> "
          f"{'OK' if ok else 'BELOW THE MINIMUM'}")
    return ok


def verify(sid: str, seed: int, scratch: Path, distance_m: float | None) -> bool:
    """Two runs of one seed: the artefact digests must be identical."""
    spec = _spec_at_distance(h.load_spec(sid), distance_m)
    a = run_one(sid, seed, scratch / "verify_a", spec, keep=True)
    b = run_one(sid, seed, scratch / "verify_b", spec, keep=True)
    same = bool(a["digest"]) and a["digest"] == b["digest"]
    print(f"determinism seed {seed}: {len(a['digest'])} artefacts, {'identical' if same else 'DIFFERENT'}")
    return same


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("scenario", help="scenario id, e.g. E01A")
    ap.add_argument("--seeds", default="20261101-20261200", help="range a-b or a list (default 20261101-20261200)")
    ap.add_argument("--outcome", choices=OUTCOMES + E03_OUTCOMES + E07_OUTCOMES, default=None,
                    help="default: no_human_bite_alive (bites_on_3_days_alive for E03, lays_at_pool_unbitten for E07)")
    ap.add_argument("--min-fraction", type=float, default=0.05)
    ap.add_argument("--distance-m", type=float, default=None,
                    help="person this many metres east of the female (default: the spec's geometry)")
    ap.add_argument("--scratch", type=Path, default=h.CHECK_DIR / "_repin",
                    help="scratch directory of the runs (removed run by run)")
    ap.add_argument("--keep", action="store_true", help="keep the output of every run")
    ap.add_argument("--verify", type=int, default=None, metavar="SEED",
                    help="instead of a scan: run SEED twice and compare the artefact digests")
    args = ap.parse_args(argv)

    if not h.engine_available():
        print("the engine module mal_abm_state is not available", file=sys.stderr)
        return 2
    if args.scenario == "E03" and args.distance_m is not None:
        ap.error("E03 has no person distance: its people are placed by its spec")
    if args.verify is not None:
        return 0 if verify(args.scenario, args.verify, args.scratch, args.distance_m) else 1
    outcome = args.outcome or DEFAULT_OUTCOME.get(args.scenario, "no_human_bite_alive")
    if outcome not in outcomes_of(args.scenario):
        ap.error(f"outcome {outcome!r} does not apply to {args.scenario}")
    rows = scan(args.scenario, parse_seeds(args.seeds), args.scratch, args.distance_m, args.keep)
    return 0 if report(rows, outcome, args.min_fraction, outcomes_of(args.scenario)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
