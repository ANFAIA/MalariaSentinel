"""Scenario harness (plan 13.3.1): runs one scenario directly on the ``mal_abm_state`` Handle.

The flags of a run are resolved from the AOI's manifest (``resolve`` / ``resolve_scenario``, the keys the
production wrapper reads); the config dict of the run is ``wrapper.clean_flags(flags)``; the engine is
created with ``create_engine_cli(config)``, advanced day by day, and its outputs are written by the code of
the command line. The observables that the files do not carry are read from the engine. The harness has
one route: it does not go through the production entry point of the runs.

Step 0/1 scope: load and expand a scenario, run it, collect the observables
the current chain exposes (daily cohort log, adult-cell COG bands, transmission
debug JSONL) and write

* ``runs/_check_current/<id>.baseline.json`` - what today's chain does (Paso 1;
  a regression reference, NOT an expectation);
* ``runs/_check_current/<id>.observed.json`` - observed vs. expected (empty
  expectations until the step that implements the behaviour writes them).

``mode == "gate"`` fails (non-zero) only when an expectation is violated; with
no expectations a gate cannot fail, which is the Paso 0/1 state.

A gate that pins a seed (E01A, E01B) depends on that seed giving its outcome. When the
pinned seed stops giving it, run ``scenarios/repin_seeds.py <id> --outcome <outcome>``: it
scans a seed range, prints the outcome table and the lowest seed per outcome, and refuses an
outcome below 5% of the seeds. Do not pick a seed by hand.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[6]
SCENARIOS_DIR = Path(__file__).resolve().parent
MAL_CORE_DIR = Path(__file__).resolve().parents[5]              # mal-core/
DEFAULT_ROUND_MODEL_DIR = MAL_CORE_DIR / "config" / "round_models"  # the shipped models q (as the wrapper)
AOI_SLUG = "accra-synth-10x10"
AOI_BBOX = "-0.2,5.7,-0.10971147034573944,5.789842104336081"
CELL_M = 1000.0                  # cell side of the synthetic AOI (m)
GRID_CELLS = 10                  # 10 x 10 cells
DATA_ROOT = REPO_ROOT / "runs" / "synthetic"
CHECK_DIR = REPO_ROOT / "runs" / "_check_current"
# E00-E19 on the default route (pools on). E01 is replaced by two gates with their own pinned seeds
# (E01A: the person is not found; E01B: found by a random flight). Re-pin a seed with
# ``scenarios/repin_seeds.py`` when its gate stops giving the outcome.
ALL_IDS = ["E00", "E01A", "E01B"] + [f"E{i:02d}" for i in range(2, 20) if i not in (8, 10, 12, 17)]   # E08, E10, E12 and E17 are retired (author, 2026-12-22)
POOL_IDS = ["E20", "E21", "E22", "E24", "E25", "E26"]   # E23 is retired (plan charcas-individuales)
# Non-human bites (plan individualization-calibracion-picaduras): E28 adjusts P_animal
# against the field human fraction h (objective B); E-DF is the smoke gate of the
# cycle with animals and no people (decision 17).
# Both run through ``run_pool_scenario`` (replicas, per-variant constants copy).
BITE_IDS = ["E28", "E-DF"]
# Daily mobility of people (plan individualization-paso-2d, section 7.3): E27 measures the
# concentration `s` of the human bites on the ten most bitten people with the mechanism off
# (control) and on (treatment). Informative, never a gate. Also through ``run_pool_scenario``.
MOBILITY_IDS = ["E27"]


# Swarm as a source of stimulus (plan individualization-and-movement §4.1, Paso 8c): E40 is the
# gate of the competition person-swarm (depth of band, tie, window); E41 and E42 are reports.
# They run through ``run_pool_scenario`` with ``debug=True`` (they read the Parquet files).
SWARM_IDS = ["E40", "E41", "E42"]

# Non-spec keys the harness itself reads from a variant element.
_VARIANT_ONLY = {"label"}

# Keys the harness consumes and never sends to the engine (DIP section 2 plus
# the harness-side conveniences of package F):
#   replicas, seeds, tolerances  one engine run per seed; tolerances feed the checks
#   pools_generate               expanded into the frozen ``pools`` list (see generate_pools); it
#                                declares NO seed: the layout is drawn from the run's master seed
#                                (sub-stream label ``pools_generate``), so every replica has its own
#   rain_series_source           a CSV resolved into ``rain_series_mm``
#   config_overrides             dotted model_constants keys applied to a temp copy of the YAML
#   legacy_overrides            keys that replace the spec's keys on the LEGACY route only
#                                (value null removes the key); temporary, removed with the legacy code
#   agents_generate              {count, x, y, sex, state, age_days}: ``count`` identical
#                                agents appended to ``agents`` (E28, E-DF: a hundred females
#                                at one point would be a thousand lines of JSON). A LIST of such
#                                groups is also accepted; a group may carry ``spread_m`` (the
#                                agents lie on a deterministic sunflower spiral of that radius
#                                around (x, y)), ``swarm_site_id`` and ``inseminated``
#   humans_generate              {count, width_m, height_m, state, per_replica}: ``count``
#                                people uniform over the rectangle, appended to ``humans`` (E27:
#                                100 000 people). No declared seed: the layout is drawn from the
#                                master seed (sub-stream ``humans_generate``). With ``per_replica``
#                                it is drawn again from the seed of each replica
#                                (``run_pool_scenario``).
HARNESS_KEYS = frozenset({
    "replicas", "seeds", "tolerances", "pools_generate", "rain_series_source",
    "config_overrides", "legacy_overrides", "agents_generate", "humans_generate", "targets",
})


def engine_available() -> bool:
    """True when the compiled engine module ``mal_abm_state`` can be imported on this platform (any platform: the tests
    of the scenarios need the engine, not a given operating system)."""
    try:
        from mal_core.abm.state_module import import_state_module
        import_state_module()
    except Exception:
        return False
    return True


@dataclass
class ScenarioRun:
    scenario_id: str
    variant: str | None
    out_dir: Path
    spec: dict[str, Any]
    observed: dict[str, Any] = field(default_factory=dict)


def load_spec(scenario_id: str, scenarios_dir: Path = SCENARIOS_DIR) -> dict[str, Any]:
    spec = json.loads((scenarios_dir / f"{scenario_id}.json").read_text())
    if spec.get("id") != scenario_id:
        raise ValueError(f"{scenario_id}.json declares id {spec.get('id')!r}")
    return spec


_M64 = 0xFFFFFFFFFFFFFFFF


def derive_substream_seed(master: int, label: str) -> int:
    """Python twin of ``derive_substream_seed`` (prng.cpp): FNV-1a 64 of ``label`` xor-ed into the master, then one
    splitmix64 step. Every random draw of a scenario fixture derives from the run's master seed through this."""
    h = 0xcbf29ce484222325
    for c in label.encode():
        h = ((h ^ c) * 0x100000001b3) & _M64
    st = (int(master) ^ h) & _M64
    st = (st + 0x9e3779b97f4a7c15) & _M64
    z = ((st ^ (st >> 30)) * 0xbf58476d1ce4e5b9) & _M64
    z = ((z ^ (z >> 27)) * 0x94d049bb133111eb) & _M64
    return z ^ (z >> 31)


def _reject_declared_seed(block: str, gen: dict[str, Any]) -> None:
    if "seed" in gen:
        raise ValueError(
            f"${block}.seed: removed key: a generator draws from the run's master seed "
            f"(sub-stream '{block}'); an independent seed would give every replica the same layout")


def _generated_agents(gen: dict[str, Any]) -> list[dict[str, Any]]:
    """One group of ``agents_generate``: ``count`` agents at (x, y), or on a sunflower
    spiral of radius ``spread_m`` around it (deterministic, no random draw)."""
    import math

    base: dict[str, Any] = {"sex": gen.get("sex", "FEMALE"), "age_days": gen.get("age_days", 0)}
    if base["sex"] == "FEMALE":
        base["state"] = gen.get("state", "HOST_SEEKING")
    elif "state" in gen:
        base["state"] = gen["state"]
    for key in ("swarm_site_id", "inseminated"):
        if key in gen:
            base[key] = gen[key]
    n, spread = int(gen["count"]), float(gen.get("spread_m", 0.0))
    golden = math.pi * (3.0 - math.sqrt(5.0))
    out = []
    for i in range(n):
        r = spread * math.sqrt((i + 0.5) / n) if spread > 0.0 else 0.0
        out.append({"x": round(gen["x"] + r * math.cos(i * golden), 1),
                    "y": round(gen["y"] + r * math.sin(i * golden), 1), **base})
    return out


def expand_agent_generators(spec: dict[str, Any]) -> dict[str, Any]:
    """``agents_generate`` -> its agents appended to ``agents``, and the key is
    dropped; a spec without it is returned as is. The key is one group or a list."""
    gen = spec.get("agents_generate")
    if not gen:
        return spec
    out = copy.deepcopy(spec)
    groups = gen if isinstance(gen, list) else [gen]
    agents = list(out.get("agents", []))
    for g in groups:
        agents += _generated_agents(g)
    out["agents"] = agents
    del out["agents_generate"]          # expanded once: expanding twice must not double
    return out


def generate_humans(gen: dict[str, Any], master_seed: int) -> list[dict[str, Any]]:
    """A ``humans_generate`` block -> ``count`` susceptible people uniform over the
    rectangle [0, width_m) x [0, height_m): a scenario fixture drawn from the sub-stream
    ``humans_generate`` of ``master_seed`` (the engine receives explicit people, as the schema says)."""
    import numpy as np

    _reject_declared_seed("humans_generate", gen)
    n = int(gen["count"])
    rng = np.random.default_rng(derive_substream_seed(master_seed, "humans_generate"))
    xs = rng.random(n) * float(gen["width_m"])
    ys = rng.random(n) * float(gen["height_m"])
    state = gen.get("state", "SUSCEPTIBLE")
    return [{"x": round(float(xs[i]), 3), "y": round(float(ys[i]), 3), "state": state, "timer": 0}
            for i in range(n)]


def expand_human_generators(spec: dict[str, Any]) -> dict[str, Any]:
    """``humans_generate`` -> people appended to ``humans`` (the key stays: it is
    a harness key and ``_engine_spec`` removes it). A block flagged ``per_replica``
    is left for ``run_pool_scenario``, which draws it with each replica's seed."""
    gen = spec.get("humans_generate")
    if not gen or gen.get("per_replica") or spec.get("_humans_generated"):
        return spec
    out = copy.deepcopy(spec)
    out["humans"] = list(out.get("humans", [])) + generate_humans(gen, int(spec["seed"]))
    out["_humans_generated"] = True        # expanding twice must not double (harness-only marker)
    return out


def expand_variants(spec: dict[str, Any]) -> list[tuple[str | None, dict[str, Any]]]:
    """One (label, engine-ready spec) per variant; ``[(None, spec)]`` if none.

    The engine parser rejects non-empty ``variants`` (seeding.cpp), so the
    harness writes one expanded JSON per variant, with the same seed.
    """
    spec = expand_human_generators(spec)
    variants = spec.get("variants") or []
    if not variants:
        return [(None, expand_agent_generators(spec))]
    out = []
    for i, v in enumerate(variants):
        merged = copy.deepcopy(spec)
        merged["variants"] = []
        for k, val in v.items():
            if k in _VARIANT_ONLY:
                continue
            merged[k] = val
        merged["id"] = spec["id"]
        # A variant may bring its own ``agents_generate`` (E40, E42): expand after the merge.
        out.append((v.get("label", f"v{i}"), expand_agent_generators(merged)))
    return out


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _collect(out_dir: Path, seed: int) -> dict[str, Any]:
    stem = f"{AOI_SLUG}_abm_seed{seed:04d}"
    cohort = json.loads((out_dir / f"{stem}_cohort.json").read_text())
    daily = cohort["daily"]
    obs: dict[str, Any] = {
        "adults_by_day": [d["n_adults"] for d in daily],
        "alive_by_day": [d["n_alive"] for d in daily],
        "births_by_day": [d["n_births"] for d in daily],
        "deaths_by_day": [d["n_deaths"] for d in daily],
        # Male layer (Paso 8): per-night diagnostics of the cohort log (plan §8.6, §8.7).
        "males_no_site_by_day": [d.get("n_males_no_site", 0) for d in daily],
        "females_uninseminated_by_day": [d.get("n_females_uninseminated", 0) for d in daily],
        "matings_by_day": [d.get("n_matings", 0) for d in daily],
        "swarm_sites_occupied_by_day": [d.get("n_sites_occupied", 0) for d in daily],
        "swarm_gini_by_day": [d.get("swarm_gini", 0.0) for d in daily],
        # Paso 8c: females that reached a capture disc in the swarm window, per day.
        "swarm_arrivals_by_day": [d.get("n_swarm_arrivals", 0) for d in daily],
    }
    dbg = out_dir / f"{stem}_transmission_debug.jsonl"
    if dbg.exists():
        bites = []
        for line in dbg.read_text().splitlines():
            rec = json.loads(line)
            if rec.get("record_type") == "daily":
                h = rec["bites"]["human"]
                bites.append({
                    "day": rec["day"],
                    "human_attempts": h["attempts"],
                    "human_successful": h["successful"],
                    "human_infectious": h["infectious"],
                    # every non-human meal (D-F forage, animal jump): all host types but human
                    "animal_successful": rec["bites"]["animal"]["successful"],
                    "events_by_cell": rec["bites"]["events_by_cell"],
                })
        obs["bites_by_day"] = bites
        obs["human_bites_total"] = sum(b["human_successful"] for b in bites)
        obs["animal_bites_total"] = sum(b["animal_successful"] for b in bites)
    obs["eggs_by_day"] = [d.get("n_eggs", 0) for d in daily]
    obs["larvae_by_day"] = [d.get("n_larvae", 0) for d in daily]
    manifest = out_dir / f"{stem}_run_manifest.json"
    if manifest.exists():
        obs["run_manifest"] = json.loads(manifest.read_text())
    # adult cell counts per day from the COG snapshots (band 1 = adult_cell_count, contract 5.0)
    try:
        import rasterio

        cells = []
        for tif in sorted(out_dir.glob(f"{stem}_day*.tif")):
            with rasterio.open(tif) as ds:
                a = ds.read(1)
            nz = [[int(r), int(c), float(a[r, c])] for r, c in zip(*a.nonzero())]
            cells.append({"snapshot": tif.stem[-6:], "occupied_cells": nz})
        obs["adult_cells_by_snapshot"] = cells
    except ImportError:  # pragma: no cover
        pass
    return obs


def swarm_accumulation_study(daily: list[dict[str, Any]], week: int = 7) -> dict[str, Any]:
    """E43 (plan §8.7, K-9): MEASURE whether the males pile up in few sites.

    ``daily`` is the ``daily`` list of a cohort log. Per week (mean of its days) it
    reports the occupied sites, the sites at or above ``male_swarm_reference_size``,
    the largest swarm, the Gini index of M(s) over all sites and the turnover (sites
    whose occupied/empty status changed). Verdict: ``healthy`` = stable or rotating;
    ``unhealthy`` = the number of occupied sites AND the Gini index grow weekly without
    a single decrease (monotonic), which is the signal to rebuild the assignment rule.
    A study, not a gate: nothing here fails a run.
    """
    weeks: list[dict[str, float]] = []
    for w0 in range(0, len(daily) - week + 1, week):
        chunk = daily[w0:w0 + week]
        mean = lambda key: sum(d.get(key, 0) for d in chunk) / len(chunk)
        weeks.append({
            "first_day": chunk[0]["day"],
            "sites_occupied": mean("n_sites_occupied"),
            "sites_above_reference": mean("n_sites_above_reference"),
            "swarm_size_max": mean("swarm_size_max"),
            "gini": mean("swarm_gini"),
            "turnover": mean("n_sites_turnover"),
        })

    def monotone_up(key: str) -> bool:
        series = [w[key] for w in weeks]
        return len(series) >= 3 and all(b > a for a, b in zip(series, series[1:]))

    unhealthy = monotone_up("sites_occupied") and monotone_up("gini")
    return {"weeks": weeks, "verdict": "unhealthy" if unhealthy else "healthy"}


def run_scenario(
    scenario_id: str,
    out_root: Path = CHECK_DIR,
    data_root: Path = DATA_ROOT,
    enable_transmission: bool = True,
    month: int = 1,
    seed_override: int | None = None,
    debug: bool = False,
    legacy: bool = False,
    listener: Any = None,
) -> list[ScenarioRun]:
    """Run every variant of ``scenario_id`` through the manifest route.

    The pool route is the only route: the engine's own constants; the wrapper
    passes the 100 m class-fraction artefact from the manifest. ``legacy=True``
    (the removed patch route) raises. Pool scenarios go through
    ``run_pool_scenario``. ``listener`` (a ``recording.RecordingListener``, or None) is given to the
    first engine run only; None changes nothing.
    """
    spec = load_spec(scenario_id)
    runs: list[ScenarioRun] = []
    with _constants_for(legacy, out_root / "_constants"), _spec_constants(
            spec.get("config_overrides"), out_root / "_constants" / scenario_id):
        for label, eng_spec in expand_variants(spec):
            if seed_override is not None:
                eng_spec = {**eng_spec, "seed": seed_override}
            sub = scenario_id if label is None else f"{scenario_id}_{label}"
            out_dir = out_root / sub
            if out_dir.exists():
                shutil.rmtree(out_dir)
            out_dir.mkdir(parents=True)
            _run_engine_once(
                scenario_id, label, eng_spec, _engine_spec(eng_spec, legacy=legacy),
                out_dir, data_root, enable_transmission, month, debug, listener=listener)
            run = ScenarioRun(scenario_id, label, out_dir, eng_spec)
            run.observed = _collect(out_dir, int(eng_spec["seed"]))
            runs.append(run)
    return runs


@contextmanager
def _spec_constants(config_overrides: dict[str, Any] | None, dest_dir: Path) -> Iterator[None]:
    """Run the block with a copy of ``model_constants.yaml`` carrying the scenario's
    ``config_overrides`` (the engine reads it through ``MAL_MODEL_CONSTANTS``). A
    no-op without overrides, so the scenarios of the default route are unchanged.
    The previous value of the variable is restored on exit."""
    if not config_overrides:
        yield
        return
    import os

    consts = write_pool_constants(dest_dir / "model_constants.yaml", config_overrides)
    previous = os.environ.get("MAL_MODEL_CONSTANTS")
    os.environ["MAL_MODEL_CONSTANTS"] = str(consts)
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("MAL_MODEL_CONSTANTS", None)
        else:
            os.environ["MAL_MODEL_CONSTANTS"] = previous


@contextmanager
def _constants_for(legacy: bool, dest_dir: Path) -> Iterator[None]:
    """Point the engine at the legacy constants copy for the duration of the
    block (``legacy=True``); a no-op on the default route. The previous value
    of ``MAL_MODEL_CONSTANTS`` is restored on exit."""
    if not legacy:
        yield
        return
    raise RuntimeError("the legacy patch route was removed (charcas-individuales W3 step 2)")
    import os

    consts = write_legacy_constants(dest_dir / "model_constants.yaml")
    previous = os.environ.get("MAL_MODEL_CONSTANTS")
    os.environ["MAL_MODEL_CONSTANTS"] = str(consts)
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("MAL_MODEL_CONSTANTS", None)
        else:
            os.environ["MAL_MODEL_CONSTANTS"] = previous


def _run_engine_once(
    scenario_id: str,
    label: str | None,
    eng_spec: dict[str, Any],
    run_spec: dict[str, Any],
    out_dir: Path,
    data_root: Path,
    enable_transmission: bool,
    month: int,
    debug: bool,
    listener: Any = None,
) -> None:
    """One run on the Handle with ``run_spec`` as the scenario file the engine reads
    (``eng_spec`` supplies days and seed). ``listener`` is used only when it is given and
    ``listener.claim()`` is True (the first run of the listener)."""
    # Regenerate the AOI scenario copy with the (possibly expanded) spec.
    aoi_dir = data_root / AOI_SLUG
    target = aoi_dir / "scenarios" / f"{scenario_id}.json"
    original = target.read_text() if target.exists() else None
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(run_spec, indent=2))
    _declare(aoi_dir, scenario_id, data_root)
    try:
        flags = _scenario_flags(
            scenario_id, data_root, out_dir, days=int(eng_spec["days"]), seed=int(eng_spec["seed"]),
            month=month, enable_transmission=enable_transmission, debug=debug)
        track = (["emergence"] if any(e.get("kind") == "emergence_at_pool"
                                        for e in run_spec.get("expectations", [])) else None)
        active = listener if (listener is not None and listener.claim()) else None
        _run_handle(flags, track, listener=active)
    except RuntimeError as exc:
        raise RuntimeError(f"{scenario_id}{'/' + label if label else ''}: {exc}") from exc
    finally:
        if original is not None:
            target.write_text(original)


def _scenario_flags(
    scenario_id: str,
    data_root: Path,
    out_dir: Path,
    *,
    days: int,
    seed: int,
    month: int,
    enable_transmission: bool,
    debug: bool,
    year: int = 2024,
) -> dict[str, Any]:
    """The flags of one run of ``scenario_id`` on the synthetic AOI, resolved from its manifest.

    The keys are the ones the production wrapper resolves for a scenario run (env, hosts, wind, the
    scenario file, the 100 m land-cover artefact when declared, the swarm-site field when declared, the
    round models), so the config is the one the production run hands to the engine. The manifest must already declare
    ``scenario:<id>`` (``_declare``). Raises ``FileNotFoundError`` for a missing required input."""
    from mal_core.download.catalog import INGEST_ARTIFACTS, resolve, resolve_scenario, resolve_swarm_sites
    from mal_core.download.manifest import validate_completeness

    complete = validate_completeness(AOI_SLUG, data_root=data_root)
    if complete:
        raise FileNotFoundError(f"Missing required ABM data for AOI '{AOI_SLUG}': {complete}")
    data_dir = data_root / AOI_SLUG
    env_path = resolve(AOI_SLUG, INGEST_ARTIFACTS["env"].key, year=year, data_dir=data_dir, data_root=data_root)
    if not env_path:
        raise FileNotFoundError(f"No env data found for AOI '{AOI_SLUG}', year {year}")
    hosts_path = resolve(AOI_SLUG, INGEST_ARTIFACTS["host_static"].key, data_dir=data_dir, data_root=data_root)
    wind_path = resolve(AOI_SLUG, "wind", year=year, data_dir=data_dir, data_root=data_root)
    scenario_path = resolve_scenario(AOI_SLUG, scenario_id, data_dir=data_dir, data_root=data_root)

    out_dir.mkdir(parents=True, exist_ok=True)
    output_path = out_dir / f"{AOI_SLUG}_abm_seed{seed:04d}.tif"
    flags: dict[str, Any] = {
        "aoi": AOI_SLUG,
        "env": env_path,
        "year": year,
        "month": month,
        "days": days,
        "seed": seed,
        "snapshot_every": 1,
        "output": str(output_path),
        "emit_cohort_log": str(out_dir / f"{AOI_SLUG}_abm_seed{seed:04d}_cohort.json"),
    }
    if enable_transmission:
        flags["emit_transmission_log"] = str(out_dir / f"{AOI_SLUG}_abm_seed{seed:04d}_transmission_daily.json")
    lc_path = resolve(AOI_SLUG, INGEST_ARTIFACTS["lc_class_fractions_100m"].key,
                      data_dir=data_dir, data_root=data_root)
    if lc_path:                                    # a scenario run on an AOI without it goes without
        flags["lc_class_fractions"] = lc_path
    if hosts_path:
        flags["hosts"] = hosts_path
    if wind_path:
        flags["wind_field"] = wind_path
    flags["scenario"] = str(scenario_path)
    swarm_sites_path = resolve_swarm_sites(AOI_SLUG, data_dir=data_dir, data_root=data_root)
    if swarm_sites_path is not None:
        flags["swarm_sites"] = str(swarm_sites_path)
    flags["bbox"] = AOI_BBOX
    flags["enable_transmission"] = enable_transmission
    flags["debug"] = debug
    if DEFAULT_ROUND_MODEL_DIR.is_dir():
        flags["round_model_dir"] = str(DEFAULT_ROUND_MODEL_DIR)
    return flags


def _run_handle(flags: dict[str, Any], track: list[str] | None, listener: Any = None) -> None:
    """One run in this process on the Handle, day by day, as the wrapper's rollout does it:
    ``create_engine_cli(config)``, ``run_until(day)`` for each day, ``write_outputs()``, then the engine is
    dropped (the command-line run closes there, so its debug log is complete). With ``track`` the
    first position of every adult that was not seeded is written to ``<stem>_api_observed.json``.
    With ``listener`` (None by default: nothing changes) it is told of the run: ``on_start(engine)`` after the
    engine is created, ``on_day(engine, day)`` after each day, ``on_failure(engine, day, reason)`` when the
    run raises, and ``on_end(engine)`` after ``write_outputs()``.
    Raises ``RuntimeError`` (the engine's failure, naming the day) when the engine fails."""
    from mal_core.abm.state_module import create_engine_cli_with_cause, import_state_module
    from mal_core.abm.wrapper import clean_flags

    module = import_state_module()
    days = int(flags["days"])
    engine = create_engine_cli_with_cause(module, clean_flags(flags), rollout_index=0, n_rollouts=1)
    emerged = bool(track) and "emergence" in track
    first: dict[int, list[float]] = {}
    seeded = 0
    day = 0
    try:
        seeded = len(engine.read_mosquitos()) if emerged else 0
        if listener is not None:
            listener.on_start(engine)
        for day in range(1, days + 1):
            engine.run_until(day)
            if emerged:
                for row in engine.read_mosquitos():
                    first.setdefault(row["id"], [float(row["pos_x_m"]), float(row["pos_y_m"])])
            if listener is not None:
                listener.on_day(engine, day)
        engine.write_outputs()
        if listener is not None:
            listener.on_end(engine)
    except RuntimeError as exc:
        if listener is not None:
            failed = engine.broken_day() if engine.is_broken() and engine.broken_day() > 0 else day
            listener.on_failure(engine, failed, str(exc))
        if engine.is_broken():
            raise RuntimeError(f"rollout 1: fallo del motor en el día {engine.broken_day()}: {exc}") from exc
        raise RuntimeError(f"rollout 1: error al escribir las salidas: {exc}") from exc
    finally:
        engine = None                              # the handle closes the command-line run here
    if emerged:
        observed = Path(str(flags["output"])).with_suffix("")
        positions = [p for uid, p in sorted(first.items()) if uid >= seeded]
        Path(f"{observed}_api_observed.json").write_text(json.dumps({"emergence_positions": positions}))


WIND_SCENARIOS = ("E18", "E19")
WEAK_WIND_MAX_MS = 0.2   # below wind_block_threshold_ms (= flight_speed_ms, 0.3375)


def _weak_wind_file(aoi_dir: Path, strong_name: str) -> Path:
    """A copy of the synthetic wind field scaled so its speed never exceeds
    WEAK_WIND_MAX_MS: a breeze, below the blocking threshold of the cascade."""
    import numpy as np
    import xarray as xr

    out = aoi_dir / strong_name.replace(".nc", "_weak.nc")
    if out.exists():
        return out
    with xr.open_dataset(aoi_dir / strong_name) as ds:
        ds = ds.load()
    speed = np.hypot(ds["u100"], ds["v100"])
    scale = WEAK_WIND_MAX_MS / float(speed.max())
    ds["u100"] = ds["u100"] * scale
    ds["v100"] = ds["v100"] * scale
    ds.attrs["title"] = str(ds.attrs.get("title", "")) + f" (scaled x{scale:.4f}: weak wind for E19)"
    ds.to_netcdf(out)
    return out


def _declare(aoi_dir: Path, scenario_id: str, data_root: Path) -> None:
    """Declare exactly one scenario key in the manifest (plan 13.5)."""
    from mal_core.download.manifest import read_manifest, update_dataset

    manifest = read_manifest(AOI_SLUG, data_root=data_root)
    for key in [k for k in manifest["datasets"] if k.startswith("scenario:")]:
        if key != f"scenario:{scenario_id}":
            manifest["datasets"].pop(key)
    # The wind field is loaded ONLY by the wind scenarios (plan 13.1/13.6): with
    # it declared, every scenario would fly under a 2-5 m/s wind that blocks
    # the advance of the cascade (headwind >= flight speed). Stash the entry the
    # AOI builder wrote and put it back for them: E18 uses the field as built
    # (strong: it blocks), E19 a weak copy (below the blocking threshold).
    stash = aoi_dir / "wind_entry.json"
    current = manifest["datasets"].get("wind")
    if current is not None and "_weak" not in current["files"]["wind"]:
        stash.write_text(json.dumps(current))      # always the STRONG entry
    if scenario_id in WIND_SCENARIOS:
        if stash.exists():
            entry = json.loads(stash.read_text())
            if scenario_id == "E19":
                entry = dict(entry)
                entry["files"] = {"wind": _weak_wind_file(aoi_dir, entry["files"]["wind"]).name}
            manifest["datasets"]["wind"] = entry
    else:
        manifest["datasets"].pop("wind", None)
    path = aoi_dir / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2))
    update_dataset(
        AOI_SLUG, f"scenario:{scenario_id}", scenario_id,
        f"scenarios/{scenario_id}.json", type="static", data_root=data_root,
    )


def evaluate(
    spec: dict[str, Any],
    observed: dict[str, Any],
    *,
    variant: str | None = None,
    pools_enabled: bool = True,
    aggregates: dict[str, dict[str, dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Compare observed vs. expectations. No expectations -> nothing to fail.

    An expectation without ``kind`` (the Paso 0/1 form) stays ``pending``. One
    with ``applies_when: "pools_enabled"`` is ``skipped`` when ``pools_enabled``
    is false (the legacy route, where the behaviour does not exist). The default
    is the default route (pools on). One that names
    a ``variant`` is evaluated only for that variant. ``aggregates`` maps
    variant label -> metric -> {mean, se, n, values} (``aggregate_replicas``).
    """
    results = []
    for exp in spec.get("expectations", []):
        if exp.get("variant") not in (None, variant):
            continue
        if exp.get("applies_when") == "pools_enabled" and not pools_enabled:
            results.append({"expectation": exp, "status": "skipped"})
        elif "kind" not in exp:
            results.append({"expectation": exp, "status": "pending"})
        else:
            status, detail = _check(exp, spec, observed, aggregates or {}, variant)
            results.append({"expectation": exp, "status": status, "detail": detail})
    failed = [r for r in results if r["status"] == "fail"]
    return {
        "id": spec["id"],
        "mode": spec["mode"],
        "expectations": results,
        "passed": not failed,
        "observed": observed,
    }


def write_reports(runs: list[ScenarioRun], out_root: Path = CHECK_DIR) -> dict[str, Any]:
    scenario_id = runs[0].scenario_id
    baseline = {
        "id": scenario_id,
        "note": "Paso 1 baseline: what the current chain does. Regression "
                "reference, not an expectation.",
        "variants": {(r.variant or "base"): r.observed for r in runs},
    }
    (out_root / f"{scenario_id}.baseline.json").write_text(
        json.dumps(baseline, indent=2, sort_keys=True))
    report = {
        (r.variant or "base"): evaluate(r.spec, r.observed) for r in runs
    }
    (out_root / f"{scenario_id}.observed.json").write_text(
        json.dumps(report, indent=2, sort_keys=True))
    return report


def exit_code(report: dict[str, Any]) -> int:
    """gate -> non-zero when an expectation fails; report -> always 0."""
    for ev in report.values():
        if ev["mode"] == "gate" and not ev["passed"]:
            return 1
    return 0


# ----------------------------------------------------------------------------
# Pool route (plan charcas-individuales, package F)
#
# A pool scenario runs on the pool route, the only route of the engine.
# ``POOLS_ENGINE_READY = False`` makes ``run_pool_scenario`` refuse to run
# unless the caller passes ``force=True``. Everything
# else in this block (loading, expanding, preparing the engine file, the
# constants copy, aggregation and the expectation checks) is engine-free and
# unit-tested.
# ----------------------------------------------------------------------------

POOLS_ENGINE_READY = True
CONSTANTS_YAML = REPO_ROOT / "mal-core" / "config" / "model_constants.yaml"


def _yaml_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(_yaml_scalar(v) for v in value) + "]"
    return f'"{value}"'


def set_constants_keys(text: str, overrides: dict[str, Any]) -> str:
    """Set dotted scalar keys (``species.coluzzii.x``, ``pools.n0_per_km2``) in the
    flat ``model_constants.yaml`` text, keeping every comment. A key that does
    not exist is an error, never a silent no-op."""
    import re

    lines = text.split("\n")
    for dotted, value in overrides.items():
        want = dotted.split(".")
        stack: list[tuple[int, str]] = []
        hit = False
        for i, line in enumerate(lines):
            m = re.match(r"^(\s*)([A-Za-z_]\w*):(.*)$", line)
            if m is None:
                continue
            indent, key, rest = len(m.group(1)), m.group(2), m.group(3)
            while stack and stack[-1][0] >= indent:
                stack.pop()
            if [k for _, k in stack] + [key] == want:
                comment = re.search(r"\s+#.*$", rest)
                lines[i] = f"{m.group(1)}{key}: {_yaml_scalar(value)}" + (
                    comment.group(0) if comment else "")
                hit = True
                break
            stack.append((indent, key))
        if not hit:
            raise KeyError(f"model_constants.yaml has no key {dotted!r}")
    return "\n".join(lines)


def write_pool_constants(dest: Path, config_overrides: dict[str, Any] | None = None) -> Path:
    """A copy of ``model_constants.yaml`` with the scenario's ``config_overrides``. The binary reads it through the
    ``MAL_MODEL_CONSTANTS`` environment variable (``config.cc``)."""
    text = set_constants_keys(
        CONSTANTS_YAML.read_text(), {**(config_overrides or {})})
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text)
    return dest


def generate_pools(gen: dict[str, Any], master_seed: int) -> list[dict[str, Any]]:
    """Expand a ``pools_generate`` block into the frozen ``pools`` list.

    ``{count, type, xi: "uniform"|"correlated", layout: {x0, y0,
    width_m, height_m}}``. Areas follow the truncated lognormal of TP section 3
    (constants from ``CONFIG['pools']``); ``xi = 1 - Phi(rho_c*Z_A +
    sqrt(1-rho_c^2)*eps)`` ("correlated") or a uniform ("uniform"). This is a
    scenario FIXTURE drawn from the sub-stream ``pools_generate`` of ``master_seed`` (the run's
    seed: the same master gives the same layout, another master another layout), not the
    engine's registry (which uses ``mix64`` per block): the engine receives explicit pools,
    as the frozen schema says. A declared ``seed`` is rejected.
    """
    import math

    import numpy as np
    from mal_core.habitat.config import CONFIG
    from scipy.special import ndtr, ndtri

    _reject_declared_seed("pools_generate", gen)
    cfg = CONFIG["pools"]
    n = int(gen["count"])
    rng = np.random.default_rng(derive_substream_seed(master_seed, "pools_generate"))
    mu, sg = float(cfg["area_ln_mu"]), float(cfg["area_ln_sigma"])
    lo = ndtr((math.log(float(cfg["area_min_m2"])) - mu) / sg)
    hi = ndtr((math.log(float(cfg["area_max_m2"])) - mu) / sg)
    eps_open = 1e-12
    q = np.clip(rng.random(n), eps_open, 1 - eps_open)
    area = np.exp(mu + sg * ndtri(lo + q * (hi - lo)))
    if gen.get("xi", "correlated") == "uniform":
        xi = rng.random(n)
    else:
        rho = float(cfg["area_xi_correlation"])
        y = rho * ndtri(q) + math.sqrt(1.0 - rho * rho) * rng.standard_normal(n)
        xi = 1.0 - ndtr(y)
    lay = gen["layout"]
    xs = float(lay["x0"]) + rng.random(n) * float(lay["width_m"])
    ys = float(lay["y0"]) + rng.random(n) * float(lay["height_m"])
    return [
        {"id": i, "x": round(float(xs[i]), 3), "y": round(float(ys[i]), 3),
         "area_m2": round(float(area[i]), 6), "xi": round(float(xi[i]), 6),
         "type": gen.get("type", "Open")}
        for i in range(n)
    ]


def resolve_rain_series(src: dict[str, Any], repo_root: Path = REPO_ROOT) -> list[float]:
    """Daily rain from ``rain_series_source``: the ``column`` of ``file`` (a CSV
    with a header), preceded by the last ``warmup_days`` rows of ``warmup_file``
    when both are given. A missing file is an explicit error."""
    import csv

    def read(rel: str) -> list[float]:
        path = repo_root / rel
        if not path.exists():
            raise FileNotFoundError(f"rain series {rel} not found (produced by package A)")
        with path.open(newline="") as fh:
            rows = [r for r in csv.DictReader(r for r in fh if not r.startswith("#"))]
        return [float(r[src.get("column", "rain_mm")]) for r in rows]

    series = read(src["file"])
    warm = int(src.get("warmup_days", 0))
    if warm and src.get("warmup_file"):
        series = read(src["warmup_file"])[-warm:] + series
    return series


def write_legacy_constants(dest: Path, config_overrides: dict[str, Any] | None = None) -> Path:
    """Removed with the legacy patch route (W3 step 2): there is no route switch."""
    raise RuntimeError("the legacy patch route was removed (charcas-individuales W3 step 2)")

def _engine_spec(spec: dict[str, Any], legacy: bool) -> dict[str, Any]:
    """What the engine reads: harness-only keys removed. On the legacy route
    ``legacy_overrides`` is applied first (a null value removes the key)."""
    out = copy.deepcopy(spec)
    if legacy:
        for k, v in (out.get("legacy_overrides") or {}).items():
            if v is None:
                out.pop(k, None)
            else:
                out[k] = copy.deepcopy(v)
    for k in HARNESS_KEYS:
        out.pop(k, None)
    out.pop("_humans_generated", None)
    return out


def prepare_pool_spec(spec: dict[str, Any], repo_root: Path = REPO_ROOT,
                      seed: int | None = None) -> dict[str, Any]:
    """Engine-ready spec of one variant on the default route (pools on):
    ``pools_generate`` (drawn from the master ``seed``, default the spec's) and ``rain_series_source`` expanded, harness keys
    removed. ``days`` follows the rain series when the series is a file."""
    work = copy.deepcopy(spec)
    if "pools_generate" in work:
        work["pools"] = generate_pools(work["pools_generate"], int(spec["seed"] if seed is None else seed))
    if "rain_series_source" in work:
        series = resolve_rain_series(work["rain_series_source"], repo_root)
        work["rain_series_mm"] = series
        work["days"] = len(series)
    out = _engine_spec(work, legacy=False)
    out["variants"] = []
    return out


def salinity_suitability(psu: float, row: dict[str, Any]) -> float:
    """Python twin of ``salinity_suitability`` (species_params.cpp), used only to
    state the E26 reference value."""
    import math

    hi, opt = float(row["salinity_hi_tol_ppt"]), float(row["salinity_opt_ppt"])
    if psu >= hi:
        return 0.0
    above = psu - opt
    if above <= 0.0:
        return 1.0
    if hi - opt <= 0.0:
        return 0.0
    s = (1.0 - above / (hi - opt)) * math.exp(-float(row["salinity_slope"]) * above)
    return min(1.0, max(0.0, s))


def aggregate_replicas(per_run: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """metric -> {mean, se, n, values} over the replicas that all report it."""
    import statistics

    if not per_run:
        return {}
    keys = set.intersection(*(set(m) for m in per_run))
    out: dict[str, dict[str, Any]] = {}
    for k in sorted(keys):
        vals = [m[k] for m in per_run]
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vals):
            continue
        vals = [float(v) for v in vals]
        n = len(vals)
        se = statistics.stdev(vals) / n ** 0.5 if n > 1 else 0.0
        out[k] = {"mean": statistics.fmean(vals), "se": se, "n": n, "values": vals}
    return out


def _target_of(exp: dict[str, Any]) -> float:
    if "target" in exp:
        return float(exp["target"])
    ref = exp["target_ref"]
    if "salinity_suitability" in ref:
        from mal_core.habitat.config import CONFIG

        r = ref["salinity_suitability"]
        sp = CONFIG["species"]
        name = sp["default_species"] if r.get("species", "default") == "default" else r["species"]
        return salinity_suitability(float(r["psu"]), sp[name])
    if "tie_swarm_fraction" in ref:
        # E40: on a tie of band the swarm is chosen with probability w / (w + pref.human).
        import yaml

        r = ref["tie_swarm_fraction"]
        cfg = yaml.safe_load(CONSTANTS_YAML.read_text())
        w = float(r.get("weight", cfg["mating"]["swarm_attraction_weight"]))
        pref_human = float(cfg["species"][r.get("species", cfg["species"]["default_species"])]["pref"]["human"])
        return w / (w + pref_human)
    raise ValueError(f"unknown target_ref {ref!r}")


def _check(
    exp: dict[str, Any],
    spec: dict[str, Any],
    observed: dict[str, Any],
    aggregates: dict[str, dict[str, dict[str, Any]]],
    variant: str | None,
) -> tuple[str, dict[str, Any]]:
    """One expectation -> (status, detail). ``pending`` = the observable is not
    there yet (a gate cannot fail on it); ``reported`` = report_only."""
    kind = exp["kind"]
    mine = aggregates.get(variant or "base", {})

    def mean(label: str | None, metric: str) -> float | None:
        a = aggregates.get(label or variant or "base", {}).get(metric)
        return None if a is None else float(a["mean"])

    if kind == "report_only":
        return "reported", {m: mine.get(m, {}).get("mean") for m in exp.get("metrics", [])}

    if kind == "emergence_at_pool":
        pos = observed.get("emergence_positions")
        if pos is None:
            return "pending", {"reason": "no emergence positions (run with debug=True)"}
        pools = {p["id"]: p for p in spec.get("pools", [])}
        pool = pools.get(exp["pool_id"])
        if pool is None:
            return "pending", {"reason": f"pool {exp['pool_id']} is not in the spec"}
        tol = float(exp.get("tolerance_m", 1.0))
        dists = [((x - pool["x"]) ** 2 + (y - pool["y"]) ** 2) ** 0.5 for x, y in pos]
        ok = bool(dists) and max(dists) <= tol
        return ("pass" if ok else "fail"), {"n_emerged": len(dists),
                                            "max_distance_m": max(dists, default=None)}

    metric = exp.get("metric")
    if kind == "spearman_positive":
        xs, ys = mine.get(exp["x"], {}).get("values"), mine.get(exp["y"], {}).get("values")
        if not xs or not ys or len(xs) != len(ys) or len(xs) < 3:
            return "pending", {"reason": "per-replica values missing"}
        from scipy.stats import spearmanr

        rho = float(spearmanr(xs, ys).statistic)
        return ("pass" if rho > 0 else "fail"), {"spearman": rho, "n": len(xs)}

    val = mean(None, metric)
    if val is None:
        return "pending", {"reason": f"metric {metric!r} not observed"}

    if kind == "metric_target":
        target = _target_of(exp)
        tol = float(exp["tol"])
        ok = abs(val - target) <= tol + 1e-12
        detail = {"value": val, "target": target, "tol": tol}
        if "reported_vs" in exp:
            dev = abs(val - float(exp["reported_vs"]))
            detail["deviation_vs_reported"] = dev
            ok = ok and dev <= float(exp["reported_dev_max"]) + 1e-12
        return ("pass" if ok else "fail"), detail

    if kind == "metric_bound":
        ok = ("gt" not in exp or val > float(exp["gt"])) and (
            "lt" not in exp or val < float(exp["lt"]))
        return ("pass" if ok else "fail"), {"value": val}

    control = mean(exp.get("control"), metric)
    if control is None:
        return "pending", {"reason": f"control {exp.get('control')!r} not observed"}

    if kind == "excess_vs_control":
        excess = val - control
        half = float(exp.get("n_se", 1.0)) * float(exp["se"])
        ok = abs(excess - float(exp["target"])) <= half + 1e-12
        return ("pass" if ok else "fail"), {"excess": excess, "target": exp["target"],
                                            "half_width": half}

    if kind == "ratio_at_least_control":
        # Informative inequality (E27): value / control >= target.
        if control == 0.0:
            return "pending", {"reason": "control is zero"}
        ratio = val / control
        return ("pass" if ratio >= float(exp["target"]) - 1e-12 else "fail"), {
            "ratio": ratio, "target": exp["target"]}

    if kind == "ratio_to_control":
        if control == 0.0:
            return "pending", {"reason": "control is zero"}
        ratio = val / control
        target = _target_of(exp)
        ok = abs(ratio - target) <= float(exp["tol"]) + 1e-12
        return ("pass" if ok else "fail"), {"ratio": ratio, "target": target,
                                            "provisional": bool(exp.get("provisional"))}

    raise ValueError(f"unknown expectation kind {kind!r}")


def _read_frame(path: Path):
    """A Parquet file as a pandas DataFrame, read in a child process (``clean_parquet``).

    Pandas must keep its strings as Python objects in this process: its default pyarrow-backed strings,
    created after the Handle module (which links its own Arrow) has run, came out with garbled labels
    (``KeyError: 'host'`` on a 12-column bites file; a ``[...]`` selection on a new frame failed the same
    way even under ``option_context``). The option is set for the process, once it is needed here.
    Plan abm-handle-unico, risk 1."""
    import pandas as pd
    from mal_core.abm.clean_parquet import read_parquet_clean_frame

    if pd.get_option("mode.string_storage") != "python":
        pd.set_option("mode.string_storage", "python")
    return read_parquet_clean_frame(path)


def _emergence_positions(out_dir: Path, stem: str, n_seeded: int) -> list[list[float]] | None:
    """(x, y) of the first appearance of every adult that was not seeded, from
    the ``--debug`` agents Parquet (the seeded adults hold the ``n_seeded``
    smallest uids). On the pool route the file has ``pool_id``; an emerged adult
    must carry its natal pool on that first day, else it is left out."""
    path = out_dir / f"{stem}_agents.parquet"
    if not path.exists():
        return None

    t = _read_frame(path).sort_values(["day", "uid"])
    first = t.groupby("uid", sort=True).first()
    seeded = set(first.index[:n_seeded])
    return [[float(r.x_m), float(r.y_m)] for uid, r in first.iterrows()
            if uid not in seeded and ("pool_id" not in first.columns or r.pool_id >= 0)]


def bite_metrics(obs: dict[str, Any]) -> dict[str, float]:
    """Metrics of the non-human bites (E28, E-DF) from the run manifest and the
    cohort log. ``h_given_human_round`` is the human fraction CONDITIONAL on a
    human round, human / (human + animal of phase 2) (plan section 4): the D-F
    bites are not part of it, so E28 can set it against the field ``h``."""
    out: dict[str, float] = {}
    eggs, larvae = obs.get("eggs_by_day"), obs.get("larvae_by_day")
    if eggs:
        out["eggs_end"], out["eggs_max"] = float(eggs[-1]), float(max(eggs))
    if larvae:
        out["larvae_end"], out["larvae_max"] = float(larvae[-1]), float(max(larvae))
    r = (obs.get("run_manifest") or {}).get("rounds")
    if r:
        out["female_days"] = float(r["female_days"])
        out["human_rounds"] = float(r["human_rounds"])
        out["split_animal"] = float(r["split_animal"])
        out["human_meals"] = float(r["human_meals"])
        out["df_encounters"] = float(r["df_encounters"])
        two_phase = r["human_meals"] + r["split_animal"]
        if two_phase > 0:
            out["h_given_human_round"] = r["human_meals"] / two_phase
        if r["split_animal"] > 0 and "jump_distance_sum_m" in r:
            out["mean_jump_distance_m"] = r["jump_distance_sum_m"] / r["split_animal"]
        if r["female_days"] > 0:
            out["human_round_fraction"] = r["human_rounds"] / r["female_days"]
        meals = two_phase + r["df_encounters"]
        if meals > 0:
            out["non_human_meal_fraction"] = (r["split_animal"] + r["df_encounters"]) / meals
    return out


def concentration_metrics(bites: Any) -> dict[str, float]:
    """Concentration of the bites on people (E27, plan individualization-paso-2d, section 7.3)
    from the ``bites.parquet`` frame: ``s_top10`` is the share of the human bites that fall
    on the ten most bitten people; ``bites_outside_home_cell_fraction`` the share on a
    person who was not in the cell of her home (she was away)."""
    import numpy as np

    human = bites[bites["host"] == "HUMAN"]
    n = len(human)
    out: dict[str, float] = {"human_bites": float(n)}
    if n == 0:
        return out
    per_person = human.groupby("human_id").size().sort_values(ascending=False)
    out["people_bitten"] = float(len(per_person))
    out["s_top10"] = float(per_person.iloc[:10].sum() / n)
    cell_m = CELL_M
    col = np.floor(human["x_m"].to_numpy() / cell_m).astype(int)
    # `row` counts from the northern row; y grows north from the SW corner.
    row = GRID_CELLS - 1 - np.floor(human["y_m"].to_numpy() / cell_m).astype(int)
    away = (col != human["col"].to_numpy()) | (row != human["row"].to_numpy())
    out["bites_outside_home_cell_fraction"] = float(away.mean())
    return out


EVENING_PHASE = 1


def swarm_metrics(out_dir: Path, stem: str, obs: dict[str, Any]) -> dict[str, float]:
    """Metrics of the swarm as a source of stimulus (E40-E42, plan §4.1), from the cohort
    log and, when the run was made with ``--debug``, the bites, mating and agents Parquet.

    * ``swarm_arrivals``: females that reached a capture disc in the swarm window.
    * ``human_landings_evening``: landings on a person in the EVENING phase (the phase of the
      window); ``swarm_fraction`` = arrivals / (arrivals + those landings): who the females
      went to in the window (E40).
    * ``first_bite`` / ``first_mating`` / ``first_mating_fraction``: per female, what came first,
      a bite or the mating (E41); the mating of a night is placed in the EVENING phase.
      ``first_mating_of_mated`` is the same fraction over the mated females only (the way
      Charlwood 2003 counts it: of the females with sperm, how many were still unfed).
    * ``uninseminated_fraction_d<k>``, ``bites_before_mating_mean``, ``mated_after_bite_fraction``,
      ``tail_bites_mean``: the queue of uninseminated females (E42).
    """
    out: dict[str, float] = {}
    arrivals = float(sum(obs.get("swarm_arrivals_by_day", [])))
    out["swarm_arrivals"] = arrivals
    bites_p, mating_p, agents_p = (out_dir / f"{stem}_{k}.parquet" for k in ("bites", "mating", "agents"))
    if not (bites_p.exists() and mating_p.exists() and agents_p.exists()):
        return out

    bites = _read_frame(bites_p)
    mating = _read_frame(mating_p)
    agents = _read_frame(agents_p)
    human = bites[bites["host"] == "HUMAN"]
    evening = float((human["phase"] == EVENING_PHASE).sum())
    out["human_landings"] = float(len(human))
    out["human_landings_evening"] = evening
    if arrivals + evening > 0:
        out["swarm_fraction"] = arrivals / (arrivals + evening)
        out["person_fraction"] = evening / (arrivals + evening)
    # Per female: the time of the first bite and of the mating, as (day, phase).
    # Only the landings on people have a time: a meal on an animal (jump, D-F) is outside the phases.
    bites = human
    first_bite = {int(u): (int(d), int(p)) for u, d, p in
                  bites.sort_values(["day", "phase"]).drop_duplicates("mosquito_uid")[
                      ["mosquito_uid", "day", "phase"]].itertuples(index=False)}
    mated = {int(f): (int(d), EVENING_PHASE) for f, d in
             mating.sort_values("day").drop_duplicates("female_uid")[["female_uid", "day"]].itertuples(index=False)}
    fb = fm = 0
    for uid in set(first_bite) | set(mated):
        b, m = first_bite.get(uid), mated.get(uid)
        if m is not None and (b is None or m <= b):
            fm += 1
        else:
            fb += 1
    out["first_bite"], out["first_mating"] = float(fb), float(fm)
    if fb + fm:
        out["first_mating_fraction"] = fm / (fb + fm)
    out["mated_females"] = float(len(mated))
    # Charlwood 2003, Table 1: among the females at their FIRST blood meal, the fraction not yet inseminated
    # (the females that fed, mated or not; the mating of a night counts as before a bite of that night).
    if first_bite:
        out["first_meal_uninseminated_fraction"] = sum(
            1 for u, b in first_bite.items() if mated.get(u) is None or mated[u] > b) / len(first_bite)
    # Charlwood 2003 reads the mated females only: of those with sperm, how many had not fed yet.
    mated_before = sum(1 for u, m in mated.items() if first_bite.get(u) is None or m <= first_bite[u])
    if mated:
        out["first_mating_of_mated"] = mated_before / len(mated)
    # E42: the queue.
    females = agents[agents["sex"] == 1]
    for k in (1, 3, 7, 14):
        day = females[females["day"] == k]
        if len(day):
            out[f"uninseminated_fraction_d{k}"] = float((~day["inseminated"].astype(bool)).mean())
    if mated:
        counts = []
        for uid, m in mated.items():
            mine = bites[bites["mosquito_uid"] == uid]
            counts.append(int(((mine["day"] < m[0]) | ((mine["day"] == m[0]) & (mine["phase"] < m[1]))).sum()))
        out["bites_before_mating_mean"] = sum(counts) / len(counts)
        out["mated_after_bite_fraction"] = sum(1 for c in counts if c > 0) / len(counts)
    last = females[females["day"] == females["day"].max()]
    tail = last[~last["inseminated"].astype(bool)]
    if len(tail):
        per = bites.groupby("mosquito_uid").size()
        out["tail_bites_mean"] = float(sum(int(per.get(int(u), 0)) for u in tail["uid"]) / len(tail))
    return out


def _collect_pool_observables(out_dir: Path, seed: int, spec: dict[str, Any]) -> dict[str, Any]:
    """Legacy observables plus the pool ones. ``<stem>_pool_metrics.json`` is the
    W2 output (package F): a flat ``{metric: number}`` object per run."""
    obs = _collect(out_dir, seed)
    stem = f"{AOI_SLUG}_abm_seed{seed:04d}"
    metrics = out_dir / f"{stem}_pool_metrics.json"
    obs["metrics"] = json.loads(metrics.read_text()) if metrics.exists() else {}
    obs["metrics"].update(bite_metrics(obs))
    bites_file = out_dir / f"{stem}_bites.parquet"
    if bites_file.exists():
        obs["metrics"].update(concentration_metrics(_read_frame(bites_file)))


    obs["metrics"].update(swarm_metrics(out_dir, stem, obs))
    wf = obs["metrics"].get("water_fraction_formed_pools")
    if wf is not None:
        # Minakawa 2005 counts DAYS with water per pool over the year: the fraction times the observed days
        obs["metrics"]["days_with_water_per_formed_pool"] = wf * (int(spec["days"]) - int(spec.get("observe_from_day", 0)))
    pos = _emergence_positions(out_dir, stem, len(spec.get("agents", [])) + len(spec.get("females", [])))
    observed = out_dir / f"{stem}_api_observed.json"
    if pos is None and observed.exists():          # read through the state API, without --debug
        pos = json.loads(observed.read_text()).get("emergence_positions")
    if pos is not None:
        obs["emergence_positions"] = pos
    return obs


@dataclass
class PoolVariantRun:
    scenario_id: str
    variant: str | None
    spec: dict[str, Any]
    runs: list[ScenarioRun] = field(default_factory=list)
    aggregate: dict[str, dict[str, Any]] = field(default_factory=dict)


def run_pool_scenario(
    scenario_id: str,
    out_root: Path = CHECK_DIR / "_pools",
    data_root: Path = DATA_ROOT,
    *,
    max_replicas: int | None = None,
    month: int = 1,
    debug: bool = False,
    enable_transmission: bool = False,
    force: bool = False,
    listener: Any = None,
) -> list[PoolVariantRun]:
    """Run every variant of a scenario through the manifest route with
    the pool route: one engine run per seed of the variant, a temp copy of the
    constants (``MAL_MODEL_CONSTANTS``) carrying the scenario's
    ``config_overrides``, and the replicas aggregated.

    Raises unless ``POOLS_ENGINE_READY`` or ``force`` is true. ``max_replicas`` truncates the
    seeds for smoke runs. ``listener`` (None by default) is given to the first engine run only.
    """
    import os

    if not (POOLS_ENGINE_READY or force):
        raise RuntimeError(
            "pool scenarios need the pool engine; set harness.POOLS_ENGINE_READY = True")
    spec = load_spec(scenario_id)
    out: list[PoolVariantRun] = []
    for label, vspec in expand_variants(spec):
        seeds = [int(s) for s in (vspec.get("seeds") or [vspec["seed"]])]
        if max_replicas is not None:
            seeds = seeds[:max_replicas]
        sub = scenario_id if label is None else f"{scenario_id}_{label}"
        consts = write_pool_constants(out_root / sub / "model_constants.yaml",
                                      vspec.get("config_overrides"))
        pv = PoolVariantRun(scenario_id, label, prepare_pool_spec(vspec))
        previous = os.environ.get("MAL_MODEL_CONSTANTS")
        os.environ["MAL_MODEL_CONSTANTS"] = str(consts)
        try:
            for seed in seeds:
                out_dir = out_root / sub / f"seed{seed}"
                if out_dir.exists():
                    shutil.rmtree(out_dir)
                out_dir.mkdir(parents=True)
                eng = {**prepare_pool_spec(vspec, seed=seed), "seed": seed}
                gen = vspec.get("humans_generate")
                if gen and gen.get("per_replica"):
                    eng["humans"] = list(eng.get("humans", [])) + generate_humans(gen, seed)
                _run_engine_once(scenario_id, label, eng, eng, out_dir, data_root,
                                 enable_transmission, month, debug, listener=listener)
                run = ScenarioRun(scenario_id, label, out_dir, eng)
                run.observed = _collect_pool_observables(out_dir, seed, eng)
                pv.runs.append(run)
        finally:
            if previous is None:
                os.environ.pop("MAL_MODEL_CONSTANTS", None)
            else:
                os.environ["MAL_MODEL_CONSTANTS"] = previous
        pv.aggregate = aggregate_replicas([r.observed["metrics"] for r in pv.runs])
        out.append(pv)
    return out


def mobility_study(pvs: list[PoolVariantRun]) -> dict[str, Any]:
    """E27 (plan individualization-paso-2d, section 7.3): the concentration ``s`` of the
    bites per arm, the spread of the control and the pre-registered readings. INFORMATIVE:
    nothing here fails a run.

    * validity: ``s_control >= 0.50`` (otherwise E27 is marked not valid and repeated with another N);
    * plan section 7.3: a descent ``s_trat < s_control`` is predicted; ``|diff| <= 2 sigma_c`` is
      "no descent" (investigate with measurement F) and ``s_trat > s_control + 2 sigma_c`` is outside
      the prediction (sigma_c = standard deviation of ``s_control`` across the replicas);
    * the delivery brief of F2: ``s_trat >= 0.9 s_control``.
    """
    import statistics

    arms = {(pv.variant or "base"): pv.aggregate.get("s_top10") for pv in pvs}
    ctl, trt = arms.get("control"), arms.get("treatment")
    if not ctl or not trt:
        return {"status": "pending", "reason": "s_top10 not observed in both arms (run with debug and transmission)"}
    s_c, s_t = float(ctl["mean"]), float(trt["mean"])
    sigma_c = statistics.stdev(ctl["values"]) if len(ctl["values"]) > 1 else 0.0
    diff = s_t - s_c
    if abs(diff) <= 2.0 * sigma_c:
        reading = "no_descent"
    elif diff < 0:
        reading = "descent"
    else:
        reading = "above_control"
    return {
        "status": "ok",
        "s_control": s_c, "s_treatment": s_t, "sigma_control": sigma_c,
        "s_control_per_replica": ctl["values"], "s_treatment_per_replica": trt["values"],
        "valid_s_control_ge_0.50": s_c >= 0.50,
        "plan_7_3_reading": reading,
        "treatment_ge_0.9_control": s_t >= 0.9 * s_c,
        "ratio_treatment_over_control": (s_t / s_c) if s_c else None,
    }


def write_pool_reports(pvs: list[PoolVariantRun], out_root: Path = CHECK_DIR / "_pools") -> dict[str, Any]:
    """Evaluate the expectations of the scenario against the aggregates of all
    its variants (cross-variant checks need them) and write
    ``<id>.pools.observed.json``."""
    aggregates = {(pv.variant or "base"): pv.aggregate for pv in pvs}
    report = {}
    for pv in pvs:
        merged_obs = pv.runs[0].observed if pv.runs else {}
        report[pv.variant or "base"] = evaluate(
            pv.spec, merged_obs, variant=pv.variant, pools_enabled=True, aggregates=aggregates)
        report[pv.variant or "base"]["observed"] = {
            k: {kk: vv for kk, vv in v.items() if kk != "values"} for k, v in pv.aggregate.items()}
    out_root.mkdir(parents=True, exist_ok=True)
    (out_root / f"{pvs[0].scenario_id}.pools.observed.json").write_text(
        json.dumps(report, indent=2, sort_keys=True))
    if pvs[0].scenario_id in MOBILITY_IDS:
        (out_root / f"{pvs[0].scenario_id}.study.json").write_text(
            json.dumps(mobility_study(pvs), indent=2, sort_keys=True))
    return report


def artifact_digests(out_dir: Path) -> dict[str, str]:
    """Byte-level digests of the deterministic artifacts (plan Nivel 5).

    GeoPackages are excluded (gpkg stamps last_change).
    """
    keep = (".tif", ".json", ".jsonl", ".parquet")
    return {
        p.name: _sha256(p)
        for p in sorted(out_dir.iterdir())
        if p.suffix in keep
    }


if __name__ == "__main__":  # pragma: no cover
    import sys

    ids = sys.argv[1:] or ["E00", "E01A", "E01B", "E02"]
    rc = 0
    for sid in ids:
        rep = write_reports(run_scenario(sid))
        rc = max(rc, exit_code(rep))
        print(sid, "ok" if exit_code(rep) == 0 else "FAIL")
    sys.exit(rc)


# ----------------------------------------------------------------------------
# Targets: the mismatch between the simulation and a value measured in a paper
#
# A scenario with ``targets`` does not pass or fail: it reports the mismatch (``mismatch.py``) over the
# declared consecutive seeds. The FIRST seed's run (of the first variant) is the one the listener records.
# ----------------------------------------------------------------------------

def inseminated_share_after_night(run: "ScenarioRun") -> float | None:
    """Share of the females alive at the end of day 1 that are inseminated (needs the debug Parquet)."""
    try:
        path = next(run.out_dir.glob("*_agents.parquet"))
    except StopIteration:
        return None
    agents = _read_frame(path)
    females = agents[(agents["sex"] == 1) & (agents["day"] == 1)]
    if len(females) == 0:
        return None
    return float(females["inseminated"].astype(bool).mean())


def run_scenario_seeds(
    scenario_id: str,
    out_root: Path = CHECK_DIR,
    data_root: Path = DATA_ROOT,
    *,
    listener: Any = None,
) -> list[ScenarioRun]:
    """The default-route run of a scenario with targets: one run per declared seed, the first with the listener.
    Each run carries ``observed["metrics"]`` with the quantities the targets name."""
    from .mismatch import seeds_of

    spec = load_spec(scenario_id)
    seeds = seeds_of(spec["targets"][0])
    runs: list[ScenarioRun] = []
    for k, seed in enumerate(seeds):
        (run,) = run_scenario(scenario_id, out_root=out_root / f"seed{seed}", data_root=data_root, debug=True,
                              seed_override=seed, listener=listener if k == 0 else None)
        share = inseminated_share_after_night(run)
        run.observed["metrics"] = {} if share is None else {"inseminated_share_after_night": share}
        runs.append(run)
    return runs


def compute_mismatches(spec: dict[str, Any], metrics_per_seed: list[dict[str, float]],
                       seeds: list[int]) -> list[dict[str, Any]]:
    """One mismatch entry per declared target from the metrics of each seed's run (in seed order)."""
    from .mismatch import mismatch_of, seeds_of

    out = []
    for target in spec["targets"]:
        if seeds_of(target) != list(seeds):
            raise ValueError(f"{target['id']}: the runs used seeds {list(seeds)}, not the declared {seeds_of(target)}")
        values = [m.get(target["metric"]) for m in metrics_per_seed]
        if any(v is None for v in values):
            raise ValueError(f"{target['id']}: metric {target['metric']!r} missing in a run")
        out.append(mismatch_of(target, [float(v) for v in values]))
    return out


def write_mismatch(scenario_id: str, entries: list[dict[str, Any]], out_root: Path = CHECK_DIR) -> Path:
    out_root.mkdir(parents=True, exist_ok=True)
    path = out_root / f"{scenario_id}.mismatch.json"
    path.write_text(json.dumps(entries, indent=2))
    return path


def run_targets(scenario_id: str, out_root: Path = CHECK_DIR, data_root: Path = DATA_ROOT, *,
                listener: Any = None, report_root: Path | None = None) -> tuple[list[Any], list[dict[str, Any]]]:
    """Runs a scenario with targets over its declared seeds and writes ``<id>.mismatch.json``.
    Returns (what the route returned, the mismatch entries). The default-route scenarios (E13) run one engine
    run per seed; the pool-route ones (E24, E41) run their variants over the seeds of the spec, and the
    target is read from the FIRST variant, the one the listener records."""
    spec = load_spec(scenario_id)
    if not spec.get("targets"):
        raise ValueError(f"{scenario_id} declares no targets")
    for t in spec["targets"]:
        from .mismatch import validate_target
        validate_target(t)
    if scenario_id in ALL_IDS:
        runs = run_scenario_seeds(scenario_id, out_root, data_root, listener=listener)
        returned: list[Any] = [runs]
        metrics = [r.observed["metrics"] for r in runs]
        seeds = [int(r.spec["seed"]) for r in runs]
    else:
        pvs = run_pool_scenario(scenario_id, out_root=out_root, data_root=data_root, debug=True, listener=listener)
        returned = pvs
        metrics = [r.observed["metrics"] for r in pvs[0].runs]
        seeds = [int(r.spec["seed"]) for r in pvs[0].runs]
    entries = compute_mismatches(spec, metrics, seeds)
    write_mismatch(scenario_id, entries, report_root if report_root is not None else CHECK_DIR)
    return returned, entries
