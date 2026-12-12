"""CppAbmWrapper — thin Python wrapper around the compiled C++ ABM binary."""
from __future__ import annotations
import json
import logging
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)

# The trained models q of the calibration package, one `<species row>.json` each (stage C2).
DEFAULT_ROUND_MODEL_DIR = Path(__file__).resolve().parents[3] / "config" / "round_models"

# Margin (s) over the run's time limit before a rollout's process is killed as hung.
ROLLOUT_GUARD_S = 60.0


def argv_from_flags(flags: dict[str, Any]) -> list[str]:
    """The command-line arguments (``--name value``) of a flag dict, as ``run_cli`` reads them.

    Keyword names become dashed flags; ``None`` values are dropped and booleans are passed only
    when true (a switch, no value).
    """
    argv: list[str] = []
    for name, value in flags.items():
        if value is None:
            continue
        cli = f"--{name.replace('_', '-')}"
        if isinstance(value, bool):
            if value:
                argv.append(cli)
        else:
            argv.extend([cli, str(value)])
    return argv


def run_in_process(
    flags: dict[str, Any],
    observe: list[str] | None = None,
    timeout_s: float | None = None,
    clock: Callable[[], float] | None = None,
) -> dict[str, Any]:
    """Run one simulation in this process, through the ``mal_abm_state`` Handle.

    The engine is built from the same argv the binary would get (``create_engine_cli``), its days
    are run one by one and the final outputs are written by the code of the command line. Returns
    the same shape as the binary route: ``stdout``, ``stderr`` and ``returncode``.

    Failures (one rollout, this process):
      * an exception of the engine on day N -> returncode 1, stderr ``rollout 1: fallo del motor
        en el día N: ...``;
      * ``timeout_s`` reached at the end of a completed day (approximate: checked only at day
        boundaries, never before the last day) -> the engine is stopped, returncode 124, stderr
        ``timeout: ... N días completados ...``. No output is written.

    ``clock`` (default ``time.monotonic``) is read once when the run starts and once per completed
    day; it exists so that the time limit can be tested with a fake clock.

    ``observe=["emergence"]`` also records the first position of every adult that was not seeded
    and writes ``<output stem>_api_observed.json`` (the pool scenarios read it).

    ``flags["n_rollouts"] > 1`` runs an ensemble: see ``_run_ensemble``.
    """
    n_rollouts = int(flags.get("n_rollouts") or 1)
    if n_rollouts > 1:
        return _run_ensemble(flags, n_rollouts, observe, timeout_s)
    return run_rollout(flags, observe=observe, timeout_s=timeout_s, clock=clock)


def run_rollout(
    flags: dict[str, Any],
    observe: list[str] | None = None,
    timeout_s: float | None = None,
    clock: Callable[[], float] | None = None,
    index: int = 0,
    n_rollouts: int = 1,
) -> dict[str, Any]:
    """Run rollout ``index`` (0-based) of an ensemble of ``n_rollouts`` (1 = the single run), in this process.

    The engine is created with ``create_engine_cli(argv, rollout_index=index, n_rollouts=n_rollouts)``:
    the binding applies the seed ``--seed + index`` and the member's file names. ``n_rollouts`` is not
    part of the argv (the binding refuses it there). Messages name the rollout 1-based, as
    ``rollout <index+1>``. See ``run_in_process`` for the return shape and the failures.
    """
    from mal_core.abm.state_module import import_state_module

    module = import_state_module()
    days = int(flags["days"])
    now = clock or time.monotonic
    started = now()
    label = f"rollout {index + 1}"
    argv = argv_from_flags({k: v for k, v in flags.items() if k != "n_rollouts"})
    try:
        engine = module.create_engine_cli(argv, rollout_index=index, n_rollouts=n_rollouts)
    except RuntimeError as exc:
        return {"stdout": "", "stderr": f"{label}: no arrancó el motor: {exc}", "returncode": 1}

    obs: dict[str, Any] = {}
    completed = 0
    try:
        seeded = len(engine.read_mosquitos()) if observe and "emergence" in observe else 0
        first: dict[int, list[float]] = {}
        for day in range(1, days + 1):
            engine.run_until(day)
            completed = day
            if observe and "emergence" in observe:
                for row in engine.read_mosquitos():
                    first.setdefault(row["id"], [float(row["pos_x_m"]), float(row["pos_y_m"])])
            if timeout_s is not None and day < days and now() - started >= timeout_s:
                engine.stop_now()
                engine = None                  # the handle closes the command-line run here
                return {
                    "stdout": "",
                    "stderr": (f"timeout: el límite de {timeout_s} s se alcanzó con {completed} "
                               f"días completados de {days}; no se escribieron salidas"),
                    "returncode": 124,
                }
        if observe and "emergence" in observe:
            obs["emergence_positions"] = [p for uid, p in sorted(first.items()) if uid >= seeded]
        engine.write_outputs()
    except RuntimeError as exc:
        if engine.is_broken():
            message = f"{label}: fallo del motor en el día {engine.broken_day()}: {exc}"
        else:
            message = f"{label}: error al escribir las salidas tras {completed} días: {exc}"
        return {"stdout": "", "stderr": message, "returncode": 1}
    engine = None                              # the handle closes the command-line run here
    if observe:
        # An ensemble member writes its own file names: the output stem with the token `_seedNNNN`.
        observed = Path(str(flags["output"])).with_suffix("")
        if n_rollouts > 1:
            observed = Path(f"{observed}_seed{index:04d}")
        Path(f"{observed}_api_observed.json").write_text(json.dumps(obs))
    return {"stdout": "", "stderr": "", "returncode": 0}


def _launch_rollout(index: int, n_rollouts: int, flags: dict[str, Any], observe: list[str] | None,
                    timeout_s: float | None) -> dict[str, Any]:
    """Run rollout ``index`` (0-based) of ``n_rollouts`` in its own Python process.

    The process is ``python -m mal_core.abm.rollout_worker``; the flags, the observation list and the
    time limit go to it as JSON on stdin. Returns ``{"returncode", "stdout", "stderr"}``. This is the
    one place a rollout is launched: the tests replace it to inject a failure in one rollout.
    """
    payload = json.dumps({"flags": flags, "observe": observe, "timeout_s": timeout_s}, default=str)
    guard = None if timeout_s is None else float(timeout_s) + ROLLOUT_GUARD_S
    cmd = [sys.executable, "-m", "mal_core.abm.rollout_worker",
           "--index", str(index), "--n-rollouts", str(n_rollouts)]
    try:
        proc = subprocess.run(cmd, input=payload, capture_output=True, text=True, timeout=guard, check=False)
    except subprocess.TimeoutExpired:
        return {"returncode": 124, "stdout": "",
                "stderr": f"rollout {index + 1}: timeout: el proceso no terminó en {guard:g} s"}
    return {"returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}


def _run_ensemble(flags: dict[str, Any], n_rollouts: int, observe: list[str] | None,
                  timeout_s: float | None) -> dict[str, Any]:
    """Run the ``n_rollouts`` members in parallel, one process each (``_launch_rollout``).

    A failing member does not cancel the others: all of them finish, and their files stay in the
    output folder. The result fails (the code of the first failing member, the lowest index) when any
    member failed, and its ``stderr`` has one line per failing member, each naming ``rollout <k>``
    (1-based); the engine's own message (``día N``) is kept.
    """
    results: dict[int, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=n_rollouts) as pool:
        futures = {pool.submit(_launch_rollout, i, n_rollouts, flags, observe, timeout_s): i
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


class CppAbmWrapper:
    """Thin Python wrapper that drives the compiled C++ ABM binary.

    It locates the binary, translates keyword arguments into the
    binary's command-line flags and runs it, returning the captured
    process output.
    """

    def __init__(
        self,
        binary_path: Path | None = None,
        worktree: str | Path | None = None,
    ):
        """Bind the wrapper to a binary, resolving one when none is given.

        Args:
            binary_path: explicit path to the compiled binary.
            worktree: root of a worktree whose build directory may hold the
                binary; used when the installed package does not ship one.
        """
        self.worktree = Path(worktree).resolve() if worktree else None
        self.binary = binary_path or self._resolve_binary()
        self._flags_schema: dict[str, dict[str, Any]] | None = None

    def _resolve_binary(self) -> Path:
        """Locate the compiled ABM binary.

        Looks in the worktree (if given) and then in the installed package
        directory, preferring the platform-named binary under ``bin/`` over
        the generic one under ``build/src/``. Raises FileNotFoundError with
        the compile command when no binary is found.
        """
        candidate_dirs: list[Path] = []
        worktree = getattr(self, "worktree", None)
        if worktree:
            wt_abm = worktree / "mal-core" / "src" / "mal_core" / "abm"
            if wt_abm.is_dir():
                candidate_dirs.append(wt_abm)
            elif (worktree / "CMakeLists.txt").is_file():
                candidate_dirs.append(worktree)
            else:
                candidate_dirs.append(wt_abm)
        pkg_dir = Path(__file__).parent
        candidate_dirs.append(pkg_dir)

        for base in candidate_dirs:
            bin_path = base / "bin" / f"mal_abm_fast_{sys.platform}"
            if bin_path.exists():
                return bin_path
            build_path = base / "build" / "src" / "mal_abm_fast"
            if build_path.exists():
                return build_path

        err_hint = "malariasim abm --compile"
        if worktree:
            err_hint += f" --worktree {worktree}"
        raise FileNotFoundError(f"ABM binary not found. Run: {err_hint}")

    def _introspect_flags(self) -> dict[str, dict[str, Any]]:
        """Parse the binary's ``--help`` output into a flag schema.

        Returns a mapping of flag name (underscored) to its type, default
        and help text. An empty mapping is returned when the binary cannot
        be executed or times out.
        """
        try:
            result = subprocess.run([str(self.binary), "--help"], capture_output=True, text=True)
            output = result.stdout + result.stderr
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return {}
        flags: dict[str, dict[str, Any]] = {}
        for match in re.finditer(r"--([\w-]+)\s+(?:<(\w+)>)?\s*(.*)", output):
            name = match.group(1).replace("-", "_")
            ftype = match.group(2) or "bool"
            desc = match.group(3).strip()
            tmap = {"int": int, "float": float, "str": str, "string": str, "bool": bool}
            flags[name] = {"type": tmap.get(ftype, str), "default": None, "help": desc}
        return flags

    def run(self, _timeout: int | None = None, via_api: bool = False, observe: list[str] | None = None,
            **flags) -> dict[str, Any]:
        """Run the binary in its ``run`` subcommand with the given flags.

        Keyword names become dashed command-line flags; ``None`` values are
        dropped and booleans are passed only when true.

        Returns:
            A dict with the captured ``stdout``, ``stderr`` and the process
            ``returncode``.
        """
        if self._flags_schema is None:
            self._flags_schema = self._introspect_flags()
        cmd = [str(self.binary), "run", *argv_from_flags(flags)]
        if via_api:
            return self._run_through_state_api(cmd[2:], int(flags["days"]), _timeout, observe,
                                               str(Path(str(flags["output"])).with_suffix("")) + "_api_observed.json")
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=_timeout, check=False)
        return {"stdout": result.stdout, "stderr": result.stderr, "returncode": result.returncode}

    def _run_through_state_api(self, argv: list[str], days: int, timeout: int | None,
                               observe: list[str] | None = None, observed_path: str | None = None) -> dict[str, Any]:
        """The same run, built and written by the same C++ code (``run_cli``), but driven through the
        state API (``mal_abm_state``): create the engine from the command-line arguments, run the days,
        write the outputs. Done in a child process: the module links its own Arrow, which cannot share a
        process with pyarrow."""
        import json
        import sys

        build = Path(__file__).resolve().parent / "build" / "src"
        code = (
            "import sys, json\n"
            f"sys.path.insert(0, {str(build)!r})\n"
            "import mal_abm_state as m\n"
            "a = json.loads(sys.stdin.read())\n"
            "e = m.create_engine_cli(a['argv'])\n"
            "obs = {}\n"
            "if 'emergence' in a['observe']:\n"
            "    seeded = len(e.read_mosquitos()); first = {}\n"
            "    for d in range(1, a['days'] + 1):\n"
            "        e.run_until(d)\n"
            "        for r in e.read_mosquitos():\n"
            "            first.setdefault(r['id'], [float(r['pos_x_m']), float(r['pos_y_m'])])\n"
            "    obs['emergence_positions'] = [p for u, p in sorted(first.items()) if u >= seeded]\n"
            "e.run_until(a['days'])\n"
            "e.write_outputs()\n"
            "if a['observe']:\n"
            "    open(a['observed_path'], 'w').write(json.dumps(obs))\n"
        )
        result = subprocess.run([sys.executable, "-c", code],
                                input=json.dumps({"argv": argv, "days": days, "observe": observe or [],
                                                  "observed_path": observed_path}),
                                capture_output=True, text=True, timeout=timeout, check=False)
        return {"stdout": result.stdout, "stderr": result.stderr, "returncode": result.returncode}

    def get_flags_schema(self) -> dict[str, dict[str, Any]]:
        """Return the flag schema of the binary, introspecting it once."""
        if self._flags_schema is None:
            self._flags_schema = self._introspect_flags()
        return self._flags_schema


def validate_request(aoi: str, days: int, data_root: Path | None) -> None:
    """Refuse an invalid request before any engine exists. Each message names what is wrong.

    Checks the day count, that the AOI exists (catalog slug or a manifest under the data root),
    and that its manifest has the fields the ABM reads (``aoi``, ``datasets``) and declares every
    dataset the ABM requires: the ``INGEST_ARTIFACTS`` with ``required_for_abm=True`` of the download
    catalog (``env``, ``host_static``). The land-cover artefact is not checked here: a scenario run
    may go without it, and ``run_abm_from_manifest`` checks it where it is used.
    """
    from mal_commonlib.aoi import AOI
    from mal_core.download.catalog import INGEST_ARTIFACTS
    from mal_core.download.manifest import DATA_ROOT

    if isinstance(days, bool) or not isinstance(days, int) or days < 1:
        raise ValueError(f"--days debe ser un entero de al menos 1 (recibido: {days})")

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
    worktree: str | Path | None = None,
    scenario: str | None = None,
    use_lc_artifact: bool | None = None,
    via_api: bool | None = None,
    observe: list[str] | None = None,
    clock: Callable[[], float] | None = None,
    **kwargs,
) -> dict[str, Any]:
    """Run ABM using manifest to resolve data paths.

    Reads manifest, validates completeness, resolves paths, then runs the
    simulation in this process through the ``mal_abm_state`` Handle
    (``run_in_process``). ``via_api=False`` passed explicitly runs the compiled
    binary instead (CppAbmWrapper); it is the alternative path until the binary is removed.

    Invalid requests (``days < 1``, an AOI that does not exist, a manifest without its required
    fields) raise ``ValueError`` before the engine is built. ``timeout`` (seconds) is the time limit
    of the in-process run: see ``run_in_process``; ``clock`` is its test seam.

    ``scenario`` selects one declared scenario definition (manifest key
    ``scenario:<id>``) and is forwarded to the binary as ``--scenario``. It is
    looked up by id only; an undeclared id is an explicit error.

    The optional manifest key ``swarm_sites`` (the static swarm-site field, plan §8.2)
    is forwarded as ``--swarm-sites``; without it the binary generates the field.

    ``use_lc_artifact`` forwards the 100 m land-cover class-count artefact
    (manifest key ``lc_class_fractions_100m``, contract ``habitat`` 5.0) as
    ``--lc-class-fractions``, after validating that it exists and carries the
    expected contract version. The default (None) passes the artefact, except
    for a scenario run on an AOI without one (a pool scenario declares its pools explicitly; the
    engine fails if it does not). True forces it, False never passes it.

    When ``enable_transmission`` is true, the binary also writes a versioned
    per-run JSONL debug artifact beside its automatic transmission GIF:
    ``<transmission-GIF-stem>_debug.jsonl`` (for the default output this is
    ``<aoi>_abm_seedNNNN_transmission_debug.jsonl``). It contains one metadata
    record and one daily record with compartment counts, bites by host group,
    and vector seeding/exposure/EIP event counts. This is distinct from the
    legacy ``emit_transmission_log`` daily summary JSON.
    """
    from mal_core.download.catalog import (
        INGEST_ARTIFACTS, resolve, resolve_scenario, resolve_swarm_sites,
    )
    from mal_core.download.manifest import validate_completeness

    data_root = Path(data_root) if data_root else None
    validate_request(aoi, days, data_root)
    complete = validate_completeness(aoi, data_root=data_root)
    if complete:  # non-empty list = missing files
        raise FileNotFoundError(
            f"Missing required ABM data for AOI '{aoi}': {complete}. "
            f"Run: malariasim download --aoi {aoi} --all"
        )

    data_dir = (data_root or Path("data")) / aoi

    # The C++ engine only knows "ghana" natively; for any other catalog slug
    # forward the aois.yaml bbox/resolution/scale. Custom slugs keep using the
    # caller-provided --bbox.
    catalog_aoi = None
    if not kwargs.get("bbox"):
        try:
            from mal_commonlib.aoi import AOI

            catalog_aoi = AOI.from_slug(str(aoi))
        except ValueError:
            catalog_aoi = None

    env_path = resolve(
        aoi, INGEST_ARTIFACTS["env"].key, year=year,
        data_dir=data_dir, data_root=data_root,
    )
    hosts_path = resolve(
        aoi, INGEST_ARTIFACTS["host_static"].key, data_dir=data_dir,
        data_root=data_root,
    )
    wind_path = resolve(
        aoi, "wind", year=year, data_dir=data_dir, data_root=data_root
    )  # era5 manifest key ("wind" = wind_6hourly output)

    if not env_path:
        raise FileNotFoundError(
            f"No env data found for AOI '{aoi}', year {year} "
            f"(manifest key '{INGEST_ARTIFACTS['env'].key}')"
        )
    # Scenario: exactly the declared scenario:<id> key; no fallback to another.
    scenario_path = (
        resolve_scenario(aoi, scenario, data_dir=data_dir, data_root=data_root)
        if scenario is not None else None
    )

    if output_dir is None:
        output_dir = Path("runs") / aoi
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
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
        flags["bbox"] = ",".join(f"{coord:g}" for coord in catalog_aoi.bbox)
        flags["resolution_m"] = catalog_aoi.resolution_m
        flags["scale"] = catalog_aoi.scale.value

    if kwargs.get("enable_transmission") or kwargs.get("enable-transmission"):
        trans_log = kwargs.pop("emit_transmission_log", None) or kwargs.pop("transmission_log", None)
        if trans_log is None:
            trans_log = output_dir / f"{aoi}_abm_seed{seed:04d}_transmission_daily.json"
        flags["emit_transmission_log"] = str(trans_log)

    pass_artifact = True if use_lc_artifact is None else use_lc_artifact
    if pass_artifact:
        from mal_core.ingest.daily_nc import validate_lc_class_fractions_100m

        lc_path = resolve(
            aoi, INGEST_ARTIFACTS["lc_class_fractions_100m"].key,
            data_dir=data_dir, data_root=data_root,
        )
        if not lc_path and use_lc_artifact is None and scenario is not None:
            pass_artifact = False
        elif not lc_path:
            raise FileNotFoundError(
                f"No 100 m land-cover artefact for AOI '{aoi}' (manifest key "
                f"'{INGEST_ARTIFACTS['lc_class_fractions_100m'].key}'). Build it "
                f"with mal_core.ingest.daily_nc.build_lc_class_fractions_100m."
            )
        if pass_artifact:
            validate_lc_class_fractions_100m(lc_path)
            flags["lc_class_fractions"] = lc_path

    if hosts_path:
        flags["hosts"] = hosts_path
    if wind_path:
        flags["wind_field"] = wind_path
    if scenario_path is not None:
        flags["scenario"] = str(scenario_path)
    # Swarm-site field (plan §8.2): optional manifest key ``swarm_sites``. Declared =
    # the AOI's persistent field, passed as ``--swarm-sites``; undeclared = the binary
    # generates one per run and writes ``swarm_sites.json`` beside the output.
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

    flags.update(kwargs)

    log.info("Running ABM for %s (year=%d, seed=%d)", aoi, year, seed)
    if via_api is False:
        wrapper = CppAbmWrapper(worktree=worktree)
        result = wrapper.run(**flags, _timeout=timeout)
    else:
        result = run_in_process(flags, observe=observe, timeout_s=timeout, clock=clock)

    return {"output_path": str(output_path), **result}
