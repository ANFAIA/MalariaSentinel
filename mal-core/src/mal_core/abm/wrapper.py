"""The Python access to the ABM engine: builds the flags of a run and runs it in this process.

``run_in_process`` drives the ``mal_abm_state`` Handle (``create_engine_cli``, day by day,
``write_outputs``); an ensemble runs each member in its own process (``rollout_worker.launch``).
There is no compiled binary and no subprocess on the single-run path.
"""
from __future__ import annotations
import json
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from .option_rules import (  # noqa: F401  (re-exported: the value rules live in option_rules, one place)
    DAYS_RANGE, HUMAN_SEEDING_MODES, SEEDING_MODES, OptionError, check_option_values, parse_detection_points,
)
from .rollout_worker import launch as _launch_process
from .state_module import create_engine_cli_with_cause

log = logging.getLogger(__name__)

def _default_round_model_dir() -> Path:
    """The folder of the trained models q of the calibration package, one `<species row>.json` each (stage C2).

    In order: ``MAL_ROUND_MODEL_DIR`` (the environment names it), ``mal-core/config/round_models`` (a checkout of the
    repository), ``mal_core/round_models`` (the installed package: the app's embedded Python, where
    ``mal-ui/release/stage-python.sh`` copies the models). The first that is a folder wins; none is a folder: the
    checkout's path (the caller then passes no model and the engine refuses ``approx`` by name).
    """
    env = os.environ.get("MAL_ROUND_MODEL_DIR")
    checkout = Path(__file__).resolve().parents[3] / "config" / "round_models"
    installed = Path(__file__).resolve().parents[1] / "round_models"
    for candidate in ((Path(env),) if env else ()) + (checkout, installed):
        if candidate.is_dir():
            return candidate
    return checkout


DEFAULT_ROUND_MODEL_DIR = _default_round_model_dir()


def _bbox_array(value: Any) -> Any:
    """``bbox`` as the engine takes it: an array of four numbers [W, S, E, N].

    A command-line string ``"W,S,E,N"`` is split; a tuple becomes a list. A value that is not four numbers
    is returned as it came, so the engine names the key that is wrong."""
    if isinstance(value, str):
        try:
            return [float(part) for part in value.split(",")]
        except ValueError:
            return value
    if isinstance(value, tuple):
        return list(value)
    return value


def clean_flags(flags: dict[str, Any]) -> dict[str, Any]:
    """The config dict the engine receives from a flag dict.

    Drops the keys whose value is ``None`` (the binding refuses a ``None`` value) and ``n_rollouts`` (it is
    an argument of ``create_engine_cli``, not a key of the dict). Paths become strings, ``bbox`` an array of
    four numbers; every other value keeps its type (bool, int, float, str) for the binding to check.
    """
    config: dict[str, Any] = {}
    for key, value in flags.items():
        if key == "n_rollouts" or value is None:
            continue
        if isinstance(value, Path):
            value = str(value)
        elif key == "bbox":
            value = _bbox_array(value)
        config[key] = value
    return config


def run_in_process(
    flags: dict[str, Any],
    timeout_s: float | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[str, Any]:
    """Run one simulation in this process, through the ``mal_abm_state`` Handle.

    The engine is built from the config dict of the run (``create_engine_cli``), its days
    are run one by one and the final outputs are written by the code of the command line. Returns
    ``stdout``, ``stderr`` and ``returncode``.

    Failures (one rollout, this process):
      * an engine refusal to start -> returncode 1, stderr ``rollout 1: no arrancó el motor: ...``
        with the engine's cause;
      * an exception of the engine on day N -> returncode 1, stderr ``rollout 1: fallo del motor
        en el día N: ...``;
      * ``timeout_s`` reached at the end of a completed day (approximate: checked only at day
        boundaries, never before the last day) -> the engine is stopped, returncode 124, stderr
        ``timeout: ... N días completados ...``. No output is written.

    ``clock`` (default ``time.monotonic``) is read once when the run starts and once per completed
    day; it exists so that the time limit can be tested with a fake clock.

    ``flags["n_rollouts"] > 1`` runs an ensemble: see ``_run_ensemble``.
    """
    n_rollouts = int(flags.get("n_rollouts") or 1)
    if n_rollouts > 1:
        return _run_ensemble(flags, n_rollouts, timeout_s)
    return run_rollout(flags, timeout_s=timeout_s, clock=clock)


def run_rollout(
    flags: dict[str, Any],
    timeout_s: float | None = None,
    clock: Callable[[], float] | None = None,
    index: int = 0,
    n_rollouts: int = 1,
) -> dict[str, Any]:
    """Run rollout ``index`` (0-based) of an ensemble of ``n_rollouts`` (1 = the single run), in this process.

    The engine is created with ``create_engine_cli(config, rollout_index=index, n_rollouts=n_rollouts)``,
    where ``config = clean_flags(flags)``: the binding applies the seed ``seed + index`` and the member's
    file names. ``n_rollouts`` is not a key of the config (the binding refuses it there). Messages name the
    rollout 1-based, as ``rollout <index+1>``. See ``run_in_process`` for the return shape and the failures.
    """
    from mal_core.abm.state_module import import_state_module

    module = import_state_module()
    days = int(flags["days"])
    now = clock or time.monotonic
    started = now()
    label = f"rollout {index + 1}"
    config = clean_flags(flags)
    try:
        engine = create_engine_cli_with_cause(module, config, rollout_index=index, n_rollouts=n_rollouts)
    except RuntimeError as exc:
        return {"stdout": "", "stderr": f"{label}: no arrancó el motor: {exc}", "returncode": 1}

    completed = 0
    try:
        for day in range(1, days + 1):
            engine.run_until(day)
            completed = day
            if timeout_s is not None and day < days and now() - started >= timeout_s:
                engine.stop_now()
                engine = None                  # the handle closes the command-line run here
                return {
                    "stdout": "",
                    "stderr": (f"timeout: el límite de {timeout_s} s se alcanzó con {completed} "
                               f"días completados de {days}; no se escribieron salidas"),
                    "returncode": 124,
                }
        engine.write_outputs()
    except RuntimeError as exc:
        if engine.is_broken():
            message = f"{label}: fallo del motor en el día {engine.broken_day()}: {exc}"
        else:
            message = f"{label}: error al escribir las salidas tras {completed} días: {exc}"
        return {"stdout": "", "stderr": message, "returncode": 1}
    engine = None                              # the handle closes the command-line run here
    return {"stdout": "", "stderr": "", "returncode": 0}


def _launch_rollout(index: int, n_rollouts: int, flags: dict[str, Any], timeout_s: float | None) -> dict[str, Any]:
    """Run rollout ``index`` (0-based) of ``n_rollouts`` in its own Python process
    (``rollout_worker.launch``). Returns ``{"returncode", "stdout", "stderr"}``. This is the one place
    an ensemble member is launched: the tests replace it to inject a failure in one rollout."""
    return _launch_process(index, n_rollouts, flags, timeout_s)


def _run_ensemble(flags: dict[str, Any], n_rollouts: int, timeout_s: float | None) -> dict[str, Any]:
    """Run the ``n_rollouts`` members in parallel, one process each (``_launch_rollout``).

    A failing member does not cancel the others: all of them finish, and their files stay in the
    output folder. The result fails (the code of the first failing member, the lowest index) when any
    member failed, and its ``stderr`` has one line per failing member, each naming ``rollout <k>``
    (1-based); the engine's own message (``día N``) is kept.
    """
    results: dict[int, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=n_rollouts) as pool:
        futures = {pool.submit(_launch_rollout, i, n_rollouts, flags, timeout_s): i
                   for i in range(n_rollouts)}
        for future, i in futures.items():
            try:
                results[i] = future.result()
            except Exception as exc:               # the launch itself failed: a failure of this member
                results[i] = {"returncode": 1, "stdout": "", "stderr": f"rollout {i + 1}: no se pudo lanzar: {exc}"}

    failed = [i for i in range(n_rollouts) if results[i]["returncode"] != 0]
    if not failed:
        return {"stdout": "", "stderr": "", "returncode": 0}
    messages = []
    for i in failed:
        label = f"rollout {i + 1}"
        err = (results[i].get("stderr") or "").strip()
        if not re.search(rf"rollout {i + 1}\b", err):
            err = f"{label}: {err or 'terminó con código ' + str(results[i]['returncode'])}"
        messages.append(err)
    code = results[failed[0]]["returncode"]
    return {"stdout": "", "stderr": "\n".join(messages), "returncode": code if code > 0 else 1}


def validate_request(aoi: str, data_root: Path | None) -> None:
    """Refuse an invalid request before any engine exists. Each message names what is wrong.

    Checks that the AOI exists (catalog slug or a manifest under the data root), and that its manifest
    has the fields the ABM reads (``aoi``, ``datasets``) and declares every dataset the ABM requires: the
    ``INGEST_ARTIFACTS`` with ``required_for_abm=True`` of the download catalog (``env``, ``host_static``).
    The land-cover artefact is not checked here; ``build_engine_flags`` requires it (see there). The value ranges and the types of the run
    (days, month, ...) are checked by the engine, not here.
    """
    from mal_commonlib.aoi import AOI
    from mal_core.download.catalog import INGEST_ARTIFACTS
    from mal_core.download.manifest import DATA_ROOT

    root = data_root or DATA_ROOT
    manifest_path = Path(root) / aoi / "manifest.json"
    try:
        AOI.from_slug(str(aoi))
        in_catalog = True
    except ValueError:
        in_catalog = False
    if not in_catalog and not manifest_path.exists():
        raise ValueError(
            f"el AOI '{aoi}' no existe: no es un slug del catálogo y no tiene manifiesto "
            f"({manifest_path})")
    if not manifest_path.exists():
        return
    try:
        manifest = json.loads(manifest_path.read_text())
    except json.JSONDecodeError as exc:
        raise ValueError(f"el manifiesto del AOI '{aoi}' ({manifest_path}) no es JSON válido: {exc}") from exc
    for field in ("aoi", "datasets"):
        if field not in manifest:
            raise ValueError(f"el manifiesto del AOI '{aoi}' ({manifest_path}) falta el campo requerido '{field}'")
    if "env" not in manifest["datasets"]:
        raise ValueError(
            f"el manifiesto del AOI '{aoi}' ({manifest_path}) falta el campo requerido 'datasets.env'")
    abm_flag = {"host_static": "--hosts"}      # the command-line flag the ABM reads the dataset as
    for key, artifact in INGEST_ARTIFACTS.items():
        if not artifact.required_for_abm or key == "lc_class_fractions_100m":
            continue
        if key not in manifest["datasets"]:
            flag = f" (el ABM lo lee como {abm_flag[key]})" if key in abm_flag else ""
            raise ValueError(
                f"el manifiesto del AOI '{aoi}' ({manifest_path}) falta el campo requerido "
                f"'datasets.{key}'{flag}")


def check_live_options(days: Any, seeding_mode: str | None, n_rollouts: Any, gif: Any) -> None:
    """Refuse the options a live run cannot take, each one naming its option (``OptionError``).

    Only the two options that the live app alone refuses: more than one rollout and a GIF. The value rules of every
    option (days, seeding mode, ...) are checked by ``build_engine_flags``, with the whole request, for the batch run
    and the live app alike (``option_rules.check_option_values``).
    """
    if int(n_rollouts or 1) > 1:
        raise OptionError("rollouts", "a live simulation runs a single rollout; n-rollouts greater than 1 is not available")
    if gif is not None and gif is not False:
        raise OptionError("gif", "a live simulation does not write a GIF; the gif option is not available")


def engine_config_from_manifest(**kwargs: Any) -> dict[str, Any]:
    """The config dict ``run_abm_from_manifest`` would hand to the engine, without running or writing anything.

    Takes the same arguments as ``run_abm_from_manifest`` (``timeout`` and ``clock`` are ignored). It first
    checks the options a live run cannot take (``check_live_options``); a bad request raises ``OptionError``
    naming the option (an unknown region -> ``region``, missing data files -> ``data root``). No directory is created.
    """
    check_live_options(kwargs.get("days", 30), kwargs.get("seeding_mode"), kwargs.get("n_rollouts", 1), kwargs.get("gif"))
    kwargs.pop("timeout", None)
    kwargs.pop("clock", None)
    try:
        flags, _ = build_engine_flags(create_output_dir=False, **kwargs)
    except FileNotFoundError as exc:
        raise OptionError("data root", str(exc)) from exc
    return clean_flags(flags)


def run_abm_from_manifest(
    aoi: str,
    year: int = 2024,
    month: int = 1,
    days: int = 30,
    seed: int = 1,
    n_rollouts: int = 1,
    output_dir: str | Path | None = None,
    data_root: str | Path | None = None,
    timeout: int | None = None,
    worktree: str | Path | None = None,   # no efecto: el motor corre en este proceso (la CLI lo pasa)
    scenario: str | None = None,
    use_lc_artifact: bool | None = None,
    clock: Callable[[], float] | None = None,
    **kwargs,
) -> dict[str, Any]:
    """Run ABM using manifest to resolve data paths.

    Reads manifest, validates completeness, resolves paths, then runs the
    simulation in this process through the ``mal_abm_state`` Handle (``run_in_process``).

    Invalid requests (an AOI that does not exist, a manifest without its required fields) raise
    ``ValueError`` before the engine is built; the value checks of the run (``days``, ``month``, ...) are
    made by the engine. ``timeout`` (seconds) is the time limit of the in-process run: see
    ``run_in_process``; ``clock`` is its test seam.

    ``scenario`` selects one declared scenario definition (manifest key
    ``scenario:<id>``) and is forwarded to the binary as ``--scenario``. It is
    looked up by id only; an undeclared id is an explicit error.

    The optional manifest key ``swarm_sites`` (the static swarm-site field, plan §8.2)
    is passed in the engine config dict under the same key (``swarm_sites``); without
    it the engine generates the field.

    ``use_lc_artifact`` forwards the 100 m land-cover class-count artefact
    (manifest key ``lc_class_fractions_100m``, contract ``habitat`` 5.0) as
    ``lc_class_fractions``; the engine checks the file and its contract. The default (None) passes the
    artefact and refuses the run when it is missing, with or without a declared scenario (plan
    lc_class_fractions_100m, S14). False never passes it.

    When ``enable_transmission`` is true, the binary also writes a versioned
    per-run JSONL debug artifact beside its automatic transmission GIF:
    ``<transmission-GIF-stem>_debug.jsonl`` (for the default output this is
    ``<aoi>_abm_seedNNNN_transmission_debug.jsonl``). It contains one metadata
    record and one daily record with compartment counts, bites by host group,
    and vector seeding/exposure/EIP event counts. This is distinct from the
    legacy ``emit_transmission_log`` daily summary JSON.
    """
    flags, output_path = build_engine_flags(
        aoi, year=year, month=month, days=days, seed=seed, n_rollouts=n_rollouts, output_dir=output_dir,
        data_root=data_root, scenario=scenario, use_lc_artifact=use_lc_artifact, **kwargs)

    log.info("Running ABM for %s (year=%d, seed=%d)", aoi, year, seed)
    result = run_in_process(flags, timeout_s=timeout, clock=clock)

    return {"output_path": str(output_path), **result}


def build_engine_flags(
    aoi: str,
    year: int = 2024,
    month: int = 1,
    days: int = 30,
    seed: int = 1,
    n_rollouts: int = 1,
    output_dir: str | Path | None = None,
    data_root: str | Path | None = None,
    scenario: str | None = None,
    use_lc_artifact: bool | None = None,
    create_output_dir: bool = True,
    **kwargs,
) -> tuple[dict[str, Any], Path]:
    """The flag dict of a run and its output path: the one construction ``run_abm_from_manifest`` and
    ``engine_config_from_manifest`` share (see ``run_abm_from_manifest`` for the arguments).

    ``create_output_dir=False`` leaves the file system untouched (the config is only read).
    """
    from mal_core.download.catalog import (
        INGEST_ARTIFACTS, resolve, resolve_scenario, resolve_swarm_sites,
    )
    from mal_core.download.manifest import DATA_ROOT, validate_completeness

    # the value rules of every option, before any file is read: the batch run, --print-engine-config and the live app
    # refuse the same values with the same message (option_rules.py)
    check_option_values({"year": year, "month": month, "days": days, "seed": seed, "n_rollouts": n_rollouts, **kwargs})
    data_root = Path(data_root) if data_root else None
    try:
        validate_request(aoi, data_root)
    except ValueError as exc:
        raise OptionError("region", str(exc)) from exc
    complete = validate_completeness(aoi, data_root=data_root)
    if complete:  # non-empty list = missing files
        raise FileNotFoundError(
            f"Missing required ABM data for AOI '{aoi}': {complete}. "
            f"Run: malariasim download --aoi {aoi} --years {year}, then malariasim ingest --aoi {aoi}"
        )

    # The same root the completeness check and validate_request read (the repository's data/, not the
    # working directory: a run from mal-core/ used to look for mal-core/data and found no manifest).
    data_dir = (data_root or DATA_ROOT) / aoi

    # The grid of the run comes from the catalog (aois.yaml) for every catalog slug, so the engine never
    # needs an AOI of its own. A slug outside the catalog must come with its bbox from the caller.
    from mal_commonlib.aoi import AOI

    try:
        catalog_aoi = AOI.from_slug(str(aoi))
    except ValueError:
        catalog_aoi = None
    if catalog_aoi is None and not kwargs.get("bbox"):
        raise OptionError("region", 
            f"el AOI '{aoi}' no es un slug del catálogo (aois.yaml) y no se pasó bbox: "
            "un AOI fuera del catálogo necesita su bbox (y resolution_m y scale)"
        )

    try:
        env_path = resolve(
            aoi, INGEST_ARTIFACTS["env"].key, year=year,
            data_dir=data_dir, data_root=data_root,
        )
        wind_path = resolve(
            aoi, "wind", year=year, data_dir=data_dir, data_root=data_root
        )  # era5 manifest key ("wind" = wind_6hourly output)
    except FileNotFoundError as exc:  # the manifest declares no file for this year: the option is the year
        raise OptionError("year", str(exc)) from exc
    hosts_path = resolve(
        aoi, INGEST_ARTIFACTS["host_static"].key, data_dir=data_dir,
        data_root=data_root,
    )

    if not env_path:
        raise FileNotFoundError(
            f"No env data found for AOI '{aoi}', year {year} "
            f"(manifest key '{INGEST_ARTIFACTS['env'].key}')"
        )
    # Scenario: exactly the declared scenario:<id> key; no fallback to another.
    try:
        scenario_path = (
            resolve_scenario(aoi, scenario, data_dir=data_dir, data_root=data_root)
            if scenario is not None else None
        )
    except (ValueError, FileNotFoundError) as exc:
        raise OptionError("scenario", str(exc)) from exc

    if output_dir is None:
        output_dir = Path("runs") / aoi
    output_dir = Path(output_dir)
    if create_output_dir:
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:  # a path that is not a folder (or not writable): the option is the output dir
            raise OptionError("output dir", f"output dir cannot be created: {exc}") from exc
    output_path = output_dir / f"{aoi}_abm_seed{seed:04d}.tif"

    flags: dict[str, Any] = {
        "aoi": aoi,
        "env": env_path,
        "year": year,
        "month": month,
        "days": days,
        "seed": seed,
        "n_rollouts": n_rollouts,
        "snapshot_every": kwargs.pop("snapshot_every", 1),  # default daily
        "output": str(output_path),
    }
    cohort_log = kwargs.pop("cohort_log", None)
    if cohort_log is None:
        cohort_log = output_dir / f"{aoi}_abm_seed{seed:04d}_cohort.json"
    flags["emit_cohort_log"] = str(cohort_log)

    if catalog_aoi is not None:
        flags["bbox"] = [float(coord) for coord in catalog_aoi.bbox]
        flags["resolution_m"] = catalog_aoi.resolution_m
        flags["scale"] = catalog_aoi.scale.value

    if kwargs.get("enable_transmission"):
        trans_log = kwargs.pop("emit_transmission_log", None) or kwargs.pop("transmission_log", None)
        if trans_log is None:
            trans_log = output_dir / f"{aoi}_abm_seed{seed:04d}_transmission_daily.json"
        flags["emit_transmission_log"] = str(trans_log)

    pass_artifact = True if use_lc_artifact is None else use_lc_artifact
    if pass_artifact:
        # Refuses a missing entry, an entry without contract version or with another version,
        # with the same message whether or not a scenario is declared; the message tells the
        # user to run the download stage. Only use_lc_artifact=False skips the artefact.
        from ..download.lc_class_100m import require_lc_artefact

        flags["lc_class_fractions"] = str(require_lc_artefact(aoi, data_dir))

    if hosts_path:
        flags["hosts"] = hosts_path
    if wind_path:
        flags["wind_field"] = wind_path
    if scenario_path is not None:
        flags["scenario"] = str(scenario_path)
    # Swarm-site field (plan §8.2): optional manifest key ``swarm_sites``. Declared =
    # the AOI's persistent field, passed as the ``swarm_sites`` key of the engine config
    # dict; undeclared = the engine generates one per run and writes ``swarm_sites.json``
    # beside the output.
    swarm_sites_path = resolve_swarm_sites(aoi, data_dir=data_dir, data_root=data_root)
    if swarm_sites_path is not None:
        flags["swarm_sites"] = str(swarm_sites_path)

    # Native in-process GIF (plan 04). `gif` arrives in three shapes:
    #   None/False   -> no GIF
    #   ""           -> bare `--gif`: default `<output_dir>/<aoi>_abm_seedNNNN.gif`
    #   str/Path     -> explicit output path, forwarded verbatim
    # The render knobs are forwarded to the C++ CLI in all enabled cases.
    #
    # TRANSMISSION GIF (plan 05): when the run has enable_transmission, the
    # C++ binary ALSO emits a second, automatic GIF named
    # `<stem>_transmission.gif` (sibling of the plain GIF, or of `--output`
    # when `--gif` is absent). It shares --gif-every/--gif-fps/--gif-max-width
    # and needs NO new kwarg here — its path is computed inside the binary.
    # The binary writes the structured sibling `<stem>_transmission_debug.jsonl`
    # automatically as well; each rollout gets its own seed-suffixed artifact.
    gif = kwargs.pop("gif", None)
    if gif is not None and gif is not False:
        gif_path = (
            Path(gif)
            if isinstance(gif, (str, Path)) and str(gif) != ""
            else output_dir / f"{aoi}_abm_seed{seed:04d}.gif"
        )
        flags["gif"] = str(gif_path)
    for key in ("gif_every", "gif_fps", "gif_max_width"):
        value = kwargs.pop(key, None)
        if value is not None:
            flags[key] = value

    # Non-human bites, phase 1 (plan individualization-calibracion-picaduras, stage C2): the
    # default heuristic mode is `approx`, which needs the trained model q of the calibration
    # package. Unless the caller names a model (`round_model`, `round_model_dir`) or runs the
    # `oracle`, the shipped models of the species are passed.
    if (kwargs.get("heuristic_mode") != "oracle" and "round_model" not in kwargs
            and "round_model_dir" not in kwargs and DEFAULT_ROUND_MODEL_DIR.is_dir()):
        flags["round_model_dir"] = str(DEFAULT_ROUND_MODEL_DIR)

    # the launch form's engine keys that are flags of abm: population_limit is the engine's max_population
    if "population_limit" in kwargs:
        limit = kwargs.pop("population_limit")
        if limit is not None:
            flags["max_population"] = limit
    # the explicit detection points reach the engine as a list of [lat, lon] (the command line gives the text)
    points = kwargs.pop("detection_points", None)
    if isinstance(points, str) and points.strip():
        flags["detection_points"] = parse_detection_points(points)
    elif points not in (None, ""):
        flags["detection_points"] = points
    flags.update(kwargs)
    return flags, output_path
