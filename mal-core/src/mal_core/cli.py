"""Typer CLI — command-line interface to the SDSS.

Pipeline order (each stage reads artefacts from the previous one):
    1. malariasim download --aoi {aoi} --datasets era5,chirps
    2. malariasim ingest --aoi {aoi}
    3. malariasim abm --aoi {aoi} --days 30
    4. malariasim score --run-dir {dir}
    5. malariasim train --run-dir {dir} --epochs 50
    6. malariasim predict --aoi {aoi} --scale {regional|national|continental} --year {year}

Standalone commands (no ordering required):
    malariasim feedback --run-dir {dir}
    malariasim status --aoi {aoi}
    malariasim serve --host {host} --port {port}
"""
from __future__ import annotations

import functools
from pathlib import Path

import typer
from typer.core import TyperCommand

from mal_commonlib.aoi import Scale

from .download.manifest import DATA_ROOT
from .prediction.predictor import get_prediction_metadata, run_prediction
from .scenario import load_scenario

app = typer.Typer(
    name="malariasim",
    help="MalariaSentinel SDSS CLI\n\n"
         "Pipeline order: download → ingest → abm → score → train → predict\n"
         "Each stage reads artefacts written by the previous one.",
    no_args_is_help=True,
)


# `--gif` must work both as `--gif <path>` and as a bare flag (default
# artifact name). Typer drops click's optional-value support (`is_flag=False`
# + `flag_value`), so the subcommand rewrites a valueless `--gif` into
# `--gif=<sentinel>` before click parses it; the sentinel then collapses back
# to "use the default path" in the command body.
_GIF_DEFAULT_SENTINEL = "__malariasim_gif_default__"


def _normalise_gif_args(args: list[str]) -> list[str]:
    """Rewrite a value-less ``--gif`` to ``--gif=<sentinel>``.

    Leaves ``--gif PATH`` and ``--gif=PATH`` untouched. A following token that
    starts with ``-`` counts as "no value given".
    """
    out: list[str] = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--gif":
            nxt = args[i + 1] if i + 1 < len(args) else None
            if nxt is None or nxt.startswith("-"):
                out.append(f"--gif={_GIF_DEFAULT_SENTINEL}")
            else:
                out.extend(["--gif", nxt])
                i += 1
        else:
            out.append(arg)
        i += 1
    return out


class _GifAwareCommand(TyperCommand):
    """TyperCommand that accepts ``--gif`` with or without a value."""

    def parse_args(self, ctx, args):  # type: ignore[override]
        """Parse the command arguments, accepting ``--gif`` with or without a value."""
        return super().parse_args(ctx, _normalise_gif_args(list(args)))


def _validate_model_constants() -> None:
    """Gate every command on the single YAML validator (R2).

    One helper, applied through the ``_requires_model_constants``
    decorator: no command duplicates the check and ``--help`` stays
    side-effect free.
    """
    from .config_validation import SchemaError, resolve_path, validate_model_config

    path = resolve_path()
    try:
        validate_model_config(path)
    except SchemaError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from None
    typer.echo(f"model_constants: {path}", err=True)


def _requires_model_constants(fn):
    """Wrap a Typer command so the YAML is validated before it runs."""

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        """Validate the model constants, then run the wrapped command."""
        _validate_model_constants()
        return fn(*args, **kwargs)

    return wrapper


@app.command()
@_requires_model_constants
def predict(
    aoi: str | None = typer.Option(None, "--aoi", help="AOI slug (e.g. ghana)"),
    scale: Scale = typer.Option(Scale.REGIONAL, "--scale", help="Prediction scale"),
    year: int = typer.Option(2026, "--year", help="Simulation year"),
    month: int = typer.Option(1, "--month", help="Simulation month"),
    model: str = typer.Option("dummy", "--model", help="Model name from registry"),
    scenario_path: Path | None = typer.Option(
        None, "--scenario", "-s", help="Path to scenario YAML"
    ),
    rollout_dir: Path | None = typer.Option(
        None, "--rollout-dir", help="Optional path to directory with ABM rollout snapshots"
    ),
) -> None:
    """Generate malaria risk predictions for an AOI.

    Runs a trained model (or dummy predictor) over environmental tensors
    to produce a classified risk map.

    Key parameters:
      --aoi: Area of interest slug
      --scale: regional, national, or continental
      --year/--month: Time window for the prediction
      --model: Name from the prediction model registry
    """
    scenario = None
    if scenario_path is not None:
        scenario = load_scenario(scenario_path)
        aoi = scenario.aoi
        scale = scenario.scale
        year = scenario.year
        month = scenario.month

    if aoi is None:
        typer.echo("Error: --aoi is required when --scenario is not provided", err=True)
        raise typer.Exit(code=1)

    out = run_prediction(
        aoi_slug=aoi,
        scale=scale,
        year=year,
        month=month,
        model_name=model,
        scenario=scenario,
        rollout_dir=rollout_dir,
    )
    typer.echo(f"Prediction saved: {out}")


@app.command()
@_requires_model_constants
def download(
    aoi: str = typer.Option("ghana", "--aoi", help="AOI slug"),
    datasets: str = typer.Option("", "--datasets", help="Comma-separated dataset names (empty = every registered loader, its ABM-profile outputs)"),
    outputs: str = typer.Option("", "--outputs", help="Comma-separated output names (empty = the ABM profile; naming one disables the profile)"),
    years: str = typer.Option("", "--years", help="Comma-separated years"),
    months: str = typer.Option("", "--months", help="Comma-separated months"),
    output_dir: Path = typer.Option(DATA_ROOT, "--output-dir", help="Output root directory (default: the repository's data/)"),
) -> None:
    """Download datasets for an AOI via the plugin registry.

    Auto-discovers all registered downloaders and invokes them.
    Updates data/<aoi>/manifest.json after each successful download.
    Files already on disk, valid and registered are kept: running it again resumes.

    A request that includes a time series (the default profile does: rainfall, air temperature, wind,
    land cover) needs --years. Without it the command stops at once, before downloading anything, with
    a usage error that names --years (exit 2). Static outputs (e.g. --outputs population) need no years.

    Exit codes: 0 everything requested is downloaded or present; 2 usage error, a time series
    requested without --years (nothing was downloaded); 4 something failed, a missing credential
    (e.g. Earth Engine) included, and the summary names it. Exit code 3 is not used. The last line
    printed (after a run) is MALARIASIM_DOWNLOAD_SUMMARY followed by the summary as JSON.

    Examples:
      malariasim download --aoi ghana --years 2024,2025
      malariasim download --aoi ghana --datasets worldpop --outputs population
      malariasim download --aoi ghana --datasets era5 --outputs wind_6hourly --years 2024,2025
    """
    from .download import run_download
    from .download.runner import YearsRequired
    from .download.summary import EXIT_USAGE

    ds_list = [s.strip() for s in datasets.split(",") if s.strip()] if datasets else None
    out_list = [s.strip() for s in outputs.split(",") if s.strip()] if outputs else None
    year_list = [int(y.strip()) for y in years.split(",") if y.strip()] if years else None
    month_list = [int(m.strip()) for m in months.split(",") if m.strip()] if months else None

    from .download.summary import summarise, summary_line

    try:
        result = run_download(
            aoi=aoi,
            datasets=ds_list,
            outputs=out_list,
            years=year_list,
            months=month_list,
            output_dir=output_dir / aoi,
        )
    except YearsRequired as exc:
        # refused before anything was downloaded: a usage error (exit 2), not a failed download (exit 4)
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=EXIT_USAGE) from None
    summary = summarise(result)
    for key, item in summary["items"].items():
        reason = f" ({item['reason']})" if item.get("reason") else ""
        typer.echo(f"  {key}: {item['status']}{reason}")
    counts = summary["counts"]
    typer.echo(
        f"Download {summary['status']}: {counts['downloaded']} downloaded, {counts['present']} already present, "
        f"{counts['failed']} failed"
    )
    # the last line is the machine-readable summary (the app reads it); the exit code says what happened
    typer.echo(summary_line(summary))
    if summary["exit_code"]:
        raise typer.Exit(code=summary["exit_code"])


@app.command()
@_requires_model_constants
def ingest(
    aoi: str = typer.Option("ghana", "--aoi", help="AOI slug"),
    year: int | None = typer.Option(None, "--year", help="Restrict to one downloaded year (default: every year the download covers)"),
    month: int | None = typer.Option(None, "--month", help="Ignored (kept for old scripts): the window is what was downloaded"),
    data_root: Path = typer.Option(DATA_ROOT, "--data-root", help="Data root; the AOI directory is <data-root>/<aoi> (same as `download --output-dir`; default: the repository's data/)"),
    data_dir: Path | None = typer.Option(None, "--data-dir", help="AOI directory, when it is not <data-root>/<aoi>"),
    what: str = typer.Option("all", "--what", help="What to build: env, hosts, all"),
) -> None:
    """Build ABM-ready artifacts for an AOI from what `download` wrote.

    Reads only the files listed in <data-root>/<aoi>/manifest.json and writes
    the daily env NetCDF, the 100 m land-cover artefact and the host grid
    next to them, registering each in the manifest. The time window is the
    period that was downloaded.

    Key parameters:
      --what: env (daily env NC + 100 m land-cover artefact), hosts (host_static.nc),
              or all (default)

    Example:
      malariasim download --aoi accra-coastal-test --years 2024 --months 1,2,3
      malariasim ingest --aoi accra-coastal-test
    """
    from .ingest import build_env_tensor, build_host_dataset

    results = {}
    from mal_commonlib.aoi import AOI as _AOI
    aoi_obj = _AOI.from_slug(aoi) if isinstance(aoi, str) else aoi
    aoi_dir = data_dir if data_dir else data_root / aoi
    root = aoi_dir.parent
    # Every order needs the downloaded artefact (ingest only resolves it).
    from .download.lc_class_100m import require_lc_artefact

    require_lc_artefact(aoi, aoi_dir)
    if what in ("hosts", "all"):
        results["hosts"] = build_host_dataset(
            aoi=aoi_obj, output_dir=aoi_dir, data_root=root,
        )
    if what in ("env", "all"):
        results["env"] = build_env_tensor(
            aoi=aoi, year=year, month=month, output_dir=aoi_dir, data_root=root,
        )

    typer.echo(f"Ingest results: {list(results.keys())}")


def _print_engine_config(run_kwargs: dict) -> None:
    """``abm --print-engine-config``: the engine config as JSON on stdout (exit 0), or the option error (exit 1)."""
    import json

    from .abm.wrapper import OptionError, engine_config_from_manifest

    try:
        config = engine_config_from_manifest(**run_kwargs)
    except OptionError as exc:
        typer.echo(json.dumps({"error": {"option": exc.option, "message": str(exc)}}))
        raise typer.Exit(code=1) from None
    except (ValueError, FileNotFoundError) as exc:  # an error no option owns: the bridge shows the message
        typer.echo(json.dumps({"error": {"option": None, "message": str(exc)}}))
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(config, sort_keys=True, default=str))


@app.command(cls=_GifAwareCommand)
@_requires_model_constants
def abm(
    ctx: typer.Context,
    aoi: str | None = typer.Option(None, "--aoi", help="AOI slug (e.g. ghana). Required for simulation."),
    year: int = typer.Option(2024, "--year", help="Simulation start year."),
    month: int = typer.Option(1, "--month", help="Simulation start month: day 1 reads the env band dated the 1st of this month in --year."),
    seed: int = typer.Option(1, "--seed", help="PRNG seed for reproducibility."),
    days: int = typer.Option(30, "--days", help="Simulation duration in days."),
    n_rollouts: int = typer.Option(1, "--n-rollouts", help="Parallel rollouts for ensemble runs."),
    snapshot_every: int = typer.Option(1, "--snapshot-every", help="Snapshot interval in days (0=final only)."),
    cohort_log: Path | None = typer.Option(None, "--cohort-log", help="Daily cohort JSON path."),
    timeout: int | None = typer.Option(None, "--timeout", help="Optional subprocess timeout in seconds (default: None)."),
    output_dir: Path = typer.Option(Path("runs/abm"), "--output-dir", help="Output directory for simulation results."),
    data_root: Path | None = typer.Option(None, "--data-root", help="Root containing AOI manifest."),
    scenario: str | None = typer.Option(None, "--scenario", help="Scenario id (e.g. E01A): runs the manifest key scenario:<id>. Must be declared in the AOI manifest."),
    bbox: str | None = typer.Option(None, "--bbox", help="Custom AOI bbox 'lon_min,lat_min,lon_max,lat_max' (required for non-catalog AOI slugs)."),
    gif: str | None = typer.Option(None, "--gif", help="Render a native in-process GIF of the run (one frame per --gif-every days). Optional path: bare --gif writes <output-dir>/<aoi>_abm_seedNNNN.gif."),
    gif_every: int = typer.Option(1, "--gif-every", help="Emit one GIF frame every N simulated days."),
    gif_fps: int = typer.Option(6, "--gif-fps", help="GIF playback rate in frames per second."),
    gif_max_width: int = typer.Option(1280, "--gif-max-width", help="GIF canvas width in pixels (clamped to 640..2048; height = 0.60 × width)."),
    compile: bool = typer.Option(False, "--compile", "-c", help="Compile the C++ ABM engine (mal_abm_fast) from source."),
    clean: bool = typer.Option(False, "--clean", help="Clean build directory before compiling (used with --compile)."),
    worktree: Path | None = typer.Option(
        None,
        "--worktree",
        "-w",
        help="Path to gawt worktree (e.g. .gitagent/worktree) for isolated compile and run.",
    ),
    seeding_mode: str = typer.Option("random-viable", "--seeding-mode", help="Initial mosquito seeding mode: 'uniform' | 'random-viable' | 'explicit' | 'host-weighted'."),
    seed_adults_per_patch: int = typer.Option(30, "--seed-adults-per-patch", help="UNIFORM mode: adult mosquitoes seeded per candidate patch (explicit count; 30/270 reproduces the retired capacity-fraction mixing)."),
    seed_immatures_per_patch: int = typer.Option(270, "--seed-immatures-per-patch", help="UNIFORM mode: immatures (eggs+larvae+pupae) seeded per candidate patch."),
    host_seeding_radius_km: float = typer.Option(5.0, "--host-seeding-radius-km", help="HOST_WEIGHTED mode: radius (km) around each patch to weight nearby host abundance."),
    n_detections: int = typer.Option(3, "--n-detections", help="Number of patches to seed. RANDOM_VIABLE / HOST_WEIGHTED modes."),
    n_adults_per_detection: int = typer.Option(50, "--n-adults-per-detection", help="Adult mosquitoes per seeded patch."),
    n_larvae_per_detection: int = typer.Option(30, "--n-larvae-per-detection", help="Larvae per seeded patch."),
    detection_points: str = typer.Option("", "--detection-points", help="EXPLICIT mode: lat/lon points 'lat,lon;lat,lon;...' (e.g. Accra '5.6037,-0.1870')."),
    detection_radius_km: float = typer.Option(5.0, "--detection-radius-km", help="EXPLICIT mode: max snap distance (km) from each point to the nearest habitat patch."),
    enable_transmission: bool = typer.Option(False, "--enable-transmission", help="Enable spatial SEIR-SEI malaria transmission model (M7.4)."),
    debug: bool = typer.Option(False, "--debug", help="Write the per-day debug Parquet files (_agents, _humans, _bites, _mating); independent of --scenario; the size is yours."),
    transmission_snapshot_every: int = typer.Option(0, "--transmission-snapshot-every", help="Transmission snapshot interval in days (0=final only)."),
    human_seeding_mode: str = typer.Option("random-viable", "--human-seeding-mode", help="Human infection seeding mode: 'random-viable' | 'explicit' | 'uniform-legacy' | 'none'."),
    human_outbreak_day: int = typer.Option(0, "--human-outbreak-day", help="Day of simulation to trigger human outbreak (e.g. 60 for 2-month warm-up)."),
    human_outbreak_foci: int = typer.Option(3, "--human-outbreak-foci", help="Number of random foci for human outbreak."),
    human_outbreak_cases: float = typer.Option(50.0, "--human-outbreak-cases", help="Infectious human cases seeded per focus."),
    human_min_cell_pop: float = typer.Option(50.0, "--human-min-cell-pop", help="Minimum cell population to qualify as candidate focus."),
    human_foci_coords: str = typer.Option("", "--human-foci-coords", help="Explicit foci coordinates 'r1,c1:N1;r2,c2:N2'."),
    human_cluster_radius_km: float = typer.Option(0.0, "--human-cluster-radius-km", help="Concentrated-outbreak mode: ONE spatial cluster (core = max-pop viable cell or explicit coord), cases split ~ cell population within this radius. 0 = independent foci."),
    human_outbreak_min_density: float = typer.Option(0.0, "--human-outbreak-min-density", help="Adaptive trigger: outbreak waits until best viable cell reaches this many adult mosquitoes (individuals/cell; the retired normalized 0.5 ≈ 500 adults). 0 = exact day."),
    human_cluster_max_core_pop: float = typer.Option(0.0, "--human-cluster-max-core-pop", help="Cluster core population cap: denser cells are not cores (vectors dilute, R<<1). 0 = no cap."),
    initial_human_prevalence: float | None = typer.Option(None, "--initial-human-prevalence", help="Initial infectious fraction of human population (used in uniform-legacy mode). Default: model_constants.yaml transmission.initial_human_prevalence."),
    initial_vector_infected_frac: float | None = typer.Option(None, "--initial-vector-infected-frac", help="Initial infectious fraction of female mosquitoes. Default: model_constants.yaml transmission.initial_vector_infected_frac."),
    beta_hv: float | None = typer.Option(None, "--beta-hv", help="Human-to-vector transmission probability per bite. Default: model_constants.yaml transmission.beta_hv."),
    beta_vh: float | None = typer.Option(None, "--beta-vh", help="Vector-to-human transmission probability per bite. Default: model_constants.yaml transmission.beta_vh."),
    human_incubation_days: int | None = typer.Option(None, "--human-incubation-days", help="Human intrinsic incubation period in days. Default: model_constants.yaml transmission.human_incubation_days."),
    human_infectious_days: int | None = typer.Option(None, "--human-infectious-days", help="Human infectious duration in days. Default: model_constants.yaml transmission.human_infectious_days."),
    immunity_duration_days: int | None = typer.Option(None, "--immunity-duration-days", help="Duration of temporary human immunity in days. Default: model_constants.yaml transmission.human_immunity_days."),
    enable_immunity: bool = typer.Option(False, "--enable-immunity", help="Enable temporary human immunity waning."),
    print_engine_config: bool = typer.Option(False, "--print-engine-config", help="Print to stdout the JSON config the engine would receive and exit 0, without running or writing anything. An invalid option prints {\"error\":{\"option\",\"message\"}} and exits 1. --n-rollouts > 1 and --gif are refused."),
    live: bool = typer.Option(False, "--live", help="Open the live app (mal-ui) with its launch form pre-filled with the flags given here, instead of running the batch simulation. Nothing runs until you press launch in the app. The call returns when the app's window is closed."),
    live_app: Path | None = typer.Option(None, "--live-app", help="With --live: the mal-ui binary (or mal-ui/run-app.sh) to open. Default: the MAL_UI_APP_BIN variable, then mal-ui/run-app.sh of this repository."),
    threads: int | None = typer.Option(None, "--threads", help="Engine threads (OpenMP): 0 = automatic. Not given: the engine's default (automatic). The live app always sends its form's value."),
    population_limit: int | None = typer.Option(None, "--population-limit", help="Operational population limit of the engine (max_population): the run breaks above it. 0 = no limit. Not given: no limit."),
    print_option_rules: bool = typer.Option(False, "--print-option-rules", help="Print to stdout the value rules of the options (JSON, keyed by option) and exit 0. The launch form of the live app mirrors these rules."),
) -> None:
    """Run the agent-based malaria simulation or compile the C++ engine.

    Simulates Anopheles gambiae population dynamics, dispersal,
    and transmission potential using the mal_abm_fast C++ engine.

    Compilation:
      malariasim abm --compile                      # Compile main C++ engine
      malariasim abm --compile --clean              # Clean recompile from scratch
      malariasim abm --compile --worktree <path>    # Compile inside a gawt worktree
      malariasim abm --compile --aoi ghana          # Compile then run simulation

    Worktree isolation:
      malariasim abm --worktree .gitagent/worktree --aoi ghana --days 30

    Simulation parameters:
      --aoi: AOI slug (e.g. ghana; required when not compiling only)
      --days: One continuous simulation (default 30, max 731; 2024+2025 = 731)
      --n-rollouts: Parallel rollouts for ensemble runs
      --seed: PRNG seed for reproducibility
      --snapshot-every: Intermediate output interval
      --cohort-log: Daily eggs/larvae/pupae/adult statistics JSON
      --gif: Native in-process animation GIF (one frame per --gif-every days)
      --worktree: Path to gawt worktree for isolated execution

    Use one invocation for multi-year runs. Splitting by month loses
    population, aquatic cohort, and engine state.
    """
    if print_option_rules:
        import json

        from .abm.option_rules import option_rules

        typer.echo(json.dumps(option_rules(), sort_keys=True))
        return
    if live:
        # the live app takes the flags the user typed as its launch options; the batch and the compile do not run here
        import os

        from .abm.live_app import LiveAppNotFound, live_options, open_live_app, resolve_live_app

        # typer ships its own click: compare the source by name, not against click's enum
        typed = {
            name: value for name, value in ctx.params.items()
            if getattr(ctx.get_parameter_source(name), "name", None) == "COMMANDLINE"
        }
        options = live_options(typed)
        try:
            command = resolve_live_app(live_app, os.environ)
        except LiveAppNotFound as exc:
            typer.echo(f"Error: {exc}", err=True)
            raise typer.Exit(code=1) from None
        typer.echo(
            f"Opening the live app with {len(options)} option(s) pre-filled; nothing runs until you press launch.",
            err=True,
        )
        raise typer.Exit(code=open_live_app(command, options))

    if compile:
        from .abm import compile_abm

        wt_desc = f" in worktree {worktree}" if worktree else ""
        typer.echo(f"Compiling C++ ABM engine (mal_abm_fast){wt_desc}...")
        success, message = compile_abm(worktree=worktree, clean=clean)
        if not success:
            typer.echo(f"Compilation failed:\n{message}", err=True)
            raise typer.Exit(code=1)
        typer.echo(f"Compilation successful: {message}")
        if not aoi:
            return

    if not aoi and print_engine_config:
        import json

        typer.echo(json.dumps({"error": {"option": "region", "message": "Missing option '--aoi'."}}))
        raise typer.Exit(code=1)

    if not aoi:
        typer.echo(
            "Error: Missing option '--aoi'. Specify --aoi <slug> to run simulation, "
            "or pass --compile to build the engine.",
            err=True,
        )
        raise typer.Exit(code=1)

    from .abm import run_abm_from_manifest

    # The C++ engine needs an explicit bbox for AOI slugs it does not know.
    bbox_kwargs = {"bbox": bbox} if bbox else {}

    run_kwargs = dict(
            aoi=aoi,
            year=year,
            month=month,
            seed=seed,
            days=days,
            n_rollouts=n_rollouts,
            snapshot_every=snapshot_every,
            cohort_log=cohort_log,
            timeout=timeout,
            output_dir=output_dir,
            data_root=data_root,
            worktree=worktree,
            scenario=scenario,
            seeding_mode=seeding_mode,
            seed_adults_per_patch=seed_adults_per_patch,
            seed_immatures_per_patch=seed_immatures_per_patch,
            host_seeding_radius_km=host_seeding_radius_km,
            n_detections=n_detections,
            n_adults_per_detection=n_adults_per_detection,
            n_larvae_per_detection=n_larvae_per_detection,
            detection_points=detection_points or None,
            detection_radius_km=detection_radius_km,
            enable_transmission=enable_transmission,
            debug=debug,
            human_seeding_mode=human_seeding_mode,
            human_outbreak_day=human_outbreak_day,
            human_outbreak_foci=human_outbreak_foci,
            human_outbreak_cases=human_outbreak_cases,
            human_min_cell_pop=human_min_cell_pop,
            human_foci_coords=human_foci_coords,
            human_cluster_radius_km=human_cluster_radius_km,
            human_outbreak_min_density=human_outbreak_min_density,
            human_cluster_max_core_pop=human_cluster_max_core_pop,
            initial_human_prevalence=initial_human_prevalence,
            initial_vector_infected_frac=initial_vector_infected_frac,
            beta_hv=beta_hv,
            beta_vh=beta_vh,
            human_incubation_days=human_incubation_days,
            human_infectious_days=human_infectious_days,
            immunity_duration_days=immunity_duration_days,
            enable_immunity=enable_immunity,
            transmission_snapshot_every=transmission_snapshot_every,
            threads=threads,
            population_limit=population_limit,
            gif=("" if gif == _GIF_DEFAULT_SENTINEL else gif),
            gif_every=gif_every,
            gif_fps=gif_fps,
            gif_max_width=gif_max_width,
            **bbox_kwargs,
    )

    if print_engine_config:
        _print_engine_config(run_kwargs)
        return

    try:
        result = run_abm_from_manifest(**run_kwargs)
    except (ValueError, FileNotFoundError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1)
    typer.echo(f"ABM result: {result}")

    rc = result.get("returncode")
    if rc == 124:
        typer.echo(f"ABM stopped by timeout:\n{result.get('stderr', '')[-1500:]}", err=True)
        raise typer.Exit(code=124)
    if rc not in (0, None):
        typer.echo(
            f"ABM engine failed (rc={rc}):\n{result.get('stderr', '')[-1500:]}",
            err=True,
        )
        raise typer.Exit(code=1)


@app.command("score")
@_requires_model_constants
def score_cmd(
    run_dir: Path | None = typer.Option(None, "--run-dir", help="Directory with ABM outputs"),
    aoi: str | None = typer.Option(None, "--aoi", help="AOI slug (auto-detected from run metadata if omitted)"),
    only: str = typer.Option("", "--only", help="Comma-separated scorer names to run (e.g. d2,d15)"),
    skip: str = typer.Option("", "--skip", help="Comma-separated scorer names to exclude"),
    enable: str = typer.Option("", "--enable", help="Comma-separated MANUAL (AOI-dependent) scorers to activate, e.g. d16_suitability_auc,d25_occurrence_auc"),
    config: Path | None = typer.Option(None, "--config", help="Optional scorers YAML config"),
    list_scorers: bool = typer.Option(False, "--list", help="List registered scorers and exit"),
) -> None:
    """Score a completed ABM run and save scorecard.json inside the run dir.

    Runs every registered scorer against the run's artifacts (state COGs,
    cohort/aquatic JSONs), computes the composite (weighted geometric mean
    of biological + external-validation dimensions), reports binary gates
    apart, and writes scorecard.json into --run-dir.

    AOI-dependent scorers (occurrence AUC, urban ratio, case-data match)
    are MANUAL: they never run unless explicitly activated with --enable
    or enabled: true in a scoring YAML — they need per-AOI datasets that
    not every AOI has.

    Examples:
      malariasim score --run-dir runs/abm/2024-2025-seed0001
      malariasim score --run-dir runs/abm --only d2_survival,d15_persistence
      malariasim score --run-dir runs/abm --enable d25_occurrence_auc
      malariasim score --run-dir runs/abm --skip g24_urban_ratio --list
    """
    from .scoring import format_summary, list_scorers as ls, run_scoring

    if list_scorers:
        for row in ls():
            typer.echo(
                f"{row['kind']:9s} {row['name']:28s} w={row['weight']} "
                f"manual={row['manual']}  {row['description']}"
            )
        return

    if run_dir is None:
        typer.echo("Error: --run-dir is required (or pass --list)", err=True)
        raise typer.Exit(code=1)

    only_list = [s.strip() for s in only.split(",") if s.strip()] or None
    skip_list = [s.strip() for s in skip.split(",") if s.strip()] or None
    enable_list = [s.strip() for s in enable.split(",") if s.strip()] or None
    scorecard = run_scoring(
        run_dir=run_dir,
        aoi=aoi,
        config_path=config,
        only=only_list,
        skip=skip_list,
        enable=enable_list,
    )
    typer.echo(format_summary(scorecard))


@app.command("validate-detections")
@_requires_model_constants
def validate_detections(
    aoi: str = typer.Option(..., "--aoi", help="AOI slug (explicit; e.g. ghana)"),
    occurrence: Path | None = typer.Option(
        None, "--occurrence", help="Detection spots TSV (default: AOI occurrence dataset)"
    ),
    days: int = typer.Option(365, "--days", help="Simulation length (>= 365 recommended)"),
    year: int = typer.Option(2024, "--year", help="Simulation start year"),
    seed: int = typer.Option(1, "--seed", help="PRNG seed"),
    radius_km: float = typer.Option(5.0, "--radius-km", help="Seed snap + coverage radius (km)"),
    n_adults: int = typer.Option(500, "--n-adults-per-detection", help="Adults seeded per spot"),
    n_larvae: int = typer.Option(200, "--n-larvae-per-detection", help="Larvae seeded per spot"),
    snapshot_every: int = typer.Option(30, "--snapshot-every", help="Snapshot interval in days"),
    output_dir: Path = typer.Option(
        Path("runs/validate-detections"), "--output-dir", help="Where to place the run"
    ),
    compile: bool = typer.Option(False, "--compile", "-c", help="Compile the engine first"),
) -> None:
    """Launch-and-measure detection coverage validation (feeds D16).

    Seeds mosquitoes at the AOI's real detection spots (explicit seeding
    mode), runs the ABM for --days, then scores D16_detection_coverage:
    the fraction of spots whose surroundings (radius_km) hold simulated
    adults in the final state. This is the only validation that RUNS a
    simulation instead of scoring an existing run.

    Example:
      malariasim validate-detections --aoi ghana --days 365 --seed 1
    """
    from .scoring import format_summary, run_scoring
    from .scoring.scorers.base import load_occurrence_spots

    if occurrence is None:
        for pattern in (
            f"data/{aoi}/{aoi}_occurrence.txt",
            f"data/{aoi}_idit/occurrence.txt",
        ):
            p = Path(pattern)
            if p.exists():
                occurrence = p
                break
    if occurrence is None or not occurrence.exists():
        typer.echo(f"Error: occurrence dataset not found for AOI {aoi!r}", err=True)
        raise typer.Exit(code=1)

    lats, lons = load_occurrence_spots(occurrence)
    if len(lats) == 0:
        typer.echo("Error: no valid detection spots in occurrence dataset", err=True)
        raise typer.Exit(code=1)
    detection_points = ";".join(f"{la:.6f},{lo:.6f}" for la, lo in zip(lats, lons))
    typer.echo(f"Seeding {len(lats)} detection spots (radius {radius_km} km)...")

    if compile:
        from .abm import compile_abm

        success, message = compile_abm()
        if not success:
            typer.echo(f"Compilation failed:\n{message}", err=True)
            raise typer.Exit(code=1)
        typer.echo(f"Compilation successful: {message}")

    from .abm import run_abm_from_manifest

    run_dir = output_dir / f"{aoi}-{days}d-seed{seed:04d}"
    result = run_abm_from_manifest(
        aoi=aoi,
        year=year,
        month=1,
        seed=seed,
        days=days,
        n_rollouts=1,
        snapshot_every=snapshot_every,
        timeout=None,
        output_dir=run_dir,
        data_root=None,
        worktree=None,
        seeding_mode="explicit",
        detection_points=detection_points,
        detection_radius_km=radius_km,
        n_adults_per_detection=n_adults,
        n_larvae_per_detection=n_larvae,
    )
    typer.echo(f"Validation run complete: {result}")

    scorecard = run_scoring(
        run_dir=run_dir,
        aoi=aoi,
        enable=["D16_detection_coverage"],
    )
    typer.echo(format_summary(scorecard))


@app.command("validate-cases")
@_requires_model_constants
def validate_cases(
    aoi: str = typer.Option("ghana", "--aoi", help="AOI slug (explicit; dataset-dependent, ghana-only score)"),
    start_year: int = typer.Option(2022, "--start-year", help="First simulation year (warm-up)"),
    n_years: int = typer.Option(2, "--n-years", help="Number of years to simulate (last year = contrast)"),
    seed: int = typer.Option(1, "--seed", help="PRNG seed"),
    warmup_months: int = typer.Option(12, "--warmup-months", help="Initial months discarded before the comparison"),
    seed_adults_per_patch: int = typer.Option(30, "--seed-adults-per-patch", help="UNIFORM seeding: adults per candidate patch (explicit count)"),
    seed_immatures_per_patch: int = typer.Option(270, "--seed-immatures-per-patch", help="UNIFORM seeding: immatures per candidate patch"),
    vector_infected_frac: float = typer.Option(1.0, "--vector-infected-frac", help="Initial infected fraction of the vector pool"),
    snapshot_every: int = typer.Option(30, "--snapshot-every", help="Snapshot interval in days"),
    output_dir: Path = typer.Option(Path("runs/validate-cases"), "--output-dir", help="Output root"),
    compile: bool = typer.Option(False, "--compile", "-c", help="Compile the engine first"),
    skip_download: bool = typer.Option(False, "--skip-download", help="Skip the auto download/ingest step"),
) -> None:
    """Launch-and-measure reported-cases validation (feeds D25).

    Runs the ABM with country-wide uniform mosquito seeding and the whole
    vector pool initially infected (--enable-transmission), for
    --n-years. The first --warmup-months are warm-up; the last full
    simulated year is compared against the DHIMS-II reported cases of
    the SAME calendar year (Ghana-only dataset, auto-downloaded).

    Example:
      malariasim validate-cases --aoi ghana --start-year 2022 --n-years 2
    """
    from .scoring import format_summary, run_scoring

    years = [start_year + i for i in range(n_years)]
    env_nc = _ensure_env_stack(aoi, years, skip=skip_download)
    typer.echo(f"Env stack ready: {env_nc}")

    if compile:
        from .abm import compile_abm

        success, message = compile_abm()
        if not success:
            typer.echo(f"Compilation failed:\n{message}", err=True)
            raise typer.Exit(code=1)
        typer.echo(f"Compilation successful: {message}")

    from .abm import run_abm_from_manifest

    run_dir = output_dir / f"{aoi}-{years[0]}-{years[-1]}-seed{seed:04d}"
    result = run_abm_from_manifest(
        aoi=aoi,
        year=start_year,
        month=1,
        days=n_years * 365,
        seed=seed,
        n_rollouts=1,
        snapshot_every=snapshot_every,
        timeout=None,
        output_dir=run_dir,
        data_root=None,
        worktree=None,
        seeding_mode="uniform",
        seed_adults_per_patch=seed_adults_per_patch,
        seed_immatures_per_patch=seed_immatures_per_patch,
        enable_transmission=True,
        human_seeding_mode="none",
        initial_vector_infected_frac=vector_infected_frac,
        env=str(env_nc),
    )
    rc = result.get("returncode")
    if rc not in (0, None):
        typer.echo(
            f"ABM engine failed (rc={rc}):\n{result.get('stderr','')[-1500:]}",
            err=True,
        )
        raise typer.Exit(code=1)
    typer.echo(f"Validation run complete: {result['output_path']}")

    scorecard = run_scoring(
        run_dir=run_dir,
        aoi=aoi,
        enable=["D25_cases_ghana"],
        ctx_extras={"warmup_months": warmup_months},
    )
    typer.echo(format_summary(scorecard))


def _ensure_env_stack(aoi: str, years: list[int], skip: bool = False) -> Path:
    """Ensure the env NC covering ``years`` (and ABM inputs) exist.

    Downloads raw datasets via the plugin registry and builds the daily
    env NC + habitat/hosts artifacts when missing. Returns the
    env NC path.
    """
    from pathlib import Path as P
    from .download.manifest import resolve_dataset_file

    data_dir = P("data") / aoi
    y_min, y_max = min(years), max(years)
    # Manifest-first cache check: the env NC the manifest declares (any
    # declared entry whose period covers the years) is the cached artifact;
    # the constructed conventional name is only the pre-manifest fallback.
    env_nc = resolve_dataset_file(aoi, "env", year=y_min, data_dir=data_dir)
    if env_nc is None:
        env_nc = data_dir / f"{aoi}_regional_{y_min}_{y_max}_env.nc"
    if env_nc.exists():
        return env_nc
    if skip:
        raise FileNotFoundError(f"env NC missing and --skip-download set: {env_nc}")

    from .download import run_download
    from .ingest.daily_nc import build_daily_env_nc

    typer.echo(f"Auto-download: raw datasets for {y_min}-{y_max}...")
    # Only what build_daily_env_nc + the engine actually consume under
    # contract v3.0: rainfall (chirps daily), air temperature (era5),
    # water/wetland/built/crop/open fractions (jrc + dynamic world),
    # land_mask (coastline), hosts inputs
    # (worldpop, glw, wildlife — ghsl/buildings retained as independent
    # host-density consumers).
    run_download(
        aoi=aoi,
        datasets=["chirps", "era5"],
        outputs=["rainfall_daily", "air_temp_daily", "wind_6hourly"],
        years=years,
        months=None,
        output_dir=data_dir,
    )
    for dataset, outputs in (
        ("jrc_gsw", ["habitat_features"]),
        ("dynamic_world", ["class_fractions"]),
        ("worldpop", ["population"]),
        ("glw", ["cattle", "goats", "sheep", "pigs", "chickens"]),
        ("ghsl", ["urban_class"]),
        ("buildings", ["building_fraction"]),
        ("wildlife", ["wildlife_host_proxy"]),
        ("coastline", ["land_mask"]),
    ):
        run_download(aoi=aoi, datasets=[dataset], outputs=outputs, years=years, months=None, output_dir=data_dir)

    typer.echo("Building daily env NC...")
    info = build_daily_env_nc(aoi=aoi, data_dir=data_dir)
    built = P(str(info.get("env_path", env_nc)))
    if not env_nc.exists() and built.exists():
        env_nc = built
    if not env_nc.exists():
        raise FileNotFoundError(f"env NC build failed: {built}")

    _ensure_abm_inputs(aoi, data_dir)
    return env_nc


def _ensure_abm_inputs(aoi: str, data_dir: Path) -> None:
    """Ensure the env NC, the 100 m land-cover artefact and the host grid exist.

    Presence checks go through the catalog (manifest = single source of
    truth; identity keys from INGEST_ARTIFACTS). Production keeps writing
    the conventional names — register_existing/migration covers dirs that
    predate manifests.
    """
    from mal_commonlib.aoi import AOI
    from .download.catalog import INGEST_ARTIFACTS, resolve
    from .ingest import build_host_dataset

    env = resolve(aoi, INGEST_ARTIFACTS["env"].key, data_dir=data_dir)
    if env is None:
        from .ingest import build_env_tensor

        typer.echo("Building the env NC (env builder)...")
        build_env_tensor(
            aoi=aoi,
            year=2024,
            month=1,
            output_dir=data_dir,
            data_root=data_dir.parent,
        )
    # The 100 m artefact is produced by the download stage; ingest only checks it.
    from .download.lc_class_100m import require_lc_artefact

    require_lc_artefact(aoi, data_dir)

    hosts = resolve(
        aoi, INGEST_ARTIFACTS["host_static"].key, data_dir=data_dir
    )
    if hosts is None:
        typer.echo("Building host grid (WorldPop + livestock)...")
        build_host_dataset(AOI.from_slug(aoi), output_dir=data_dir)
        hosts = resolve(
            aoi, INGEST_ARTIFACTS["host_static"].key, data_dir=data_dir
        )
        if hosts is None:
            raise FileNotFoundError(
                "host grid build failed "
                f"(manifest key '{INGEST_ARTIFACTS['host_static'].key}')"
            )


@app.command()
@_requires_model_constants
def train(
    run_dir: Path = typer.Option(..., "--run-dir", help="Directory with ABM rollout outputs"),
    output_dir: Path = typer.Option(Path("runs/training"), "--output-dir", help="Model output directory"),
    epochs: int = typer.Option(50, "--epochs", help="Training epochs"),
    batch_size: int = typer.Option(16, "--batch-size", help="Batch size"),
    lr: float = typer.Option(1e-3, "--lr", help="Learning rate"),
    include_transmission: bool = typer.Option(True, "--include-transmission/--no-transmission", help="Include transmission state rasters in training data"),
    env_path: Path | None = typer.Option(None, "--env-path", help="Optional environmental NetCDF/GeoTIFF raster path"),
) -> None:
    """Train the U-Net surrogate model.

    Trains a U-Net to predict ABM outcomes from environmental tensors,
    enabling fast inference without full ABM runs.

    Key parameters:
      --run-dir: ABM output directory (training data source)
      --epochs: Number of training epochs (default 50)
      --batch-size: Mini-batch size (default 16)
      --lr: Initial learning rate (default 1e-3)
      --include-transmission: Include SEIR transmission states (default True)
      --env-path: Path to climate NetCDF/GeoTIFF raster
    """
    from .training import train_unet

    best_dice = train_unet(
        run_dir=run_dir,
        output_dir=output_dir,
        epochs=epochs,
        batch_size=batch_size,
        lr=lr,
        include_transmission=include_transmission,
        env_path=env_path,
    )
    typer.echo(f"Training complete. Best val_dice: {best_dice:.4f}")


@app.command("datasets")
@_requires_model_constants
def datasets_cmd(
    aoi: str = typer.Option("ghana", "--aoi", help="AOI slug"),
    missing_only: bool = typer.Option(False, "--missing", help="Show only rows not fully registered+on disk"),
) -> None:
    """Dataset catalog: loaders + ingest artifacts vs manifest vs disk.

    One row per known manifest key (download datasets derive from each
    loader's manifest_keys; ingest artifacts from INGEST_ARTIFACTS).
    'disk' shows whether the manifest-declared file actually exists.
    """
    from .download.catalog import catalog_status

    rows = catalog_status(aoi)
    typer.echo(
        f"{'kind':9s} {'key':30s} {'source':44s} {'abm':4s} "
        f"{'manifest':9s} {'disk':6s} file"
    )
    typer.echo("-" * 130)
    for r in rows:
        if missing_only and (r["in_manifest"] and r["on_disk"]):
            continue
        fname = Path(r["path"]).name if r["path"] else "-"
        typer.echo(
            f"{r['kind']:9s} {r['key']:30s} {r['source']:44s} "
            f"{'yes' if r['required_for_abm'] else '-':4s} "
            f"{'yes' if r['in_manifest'] else 'no':9s} "
            f"{'yes' if r['on_disk'] else 'no':6s} {fname}"
        )


@app.command()
@_requires_model_constants
def feedback(
    run_dir: Path = typer.Option(..., "--run-dir", help="Directory with ABM outputs"),
    baseline_dir: Path | None = typer.Option(None, "--baseline", help="Baseline for comparison"),
) -> None:
    """Generate feedback from scoring results.

    Produces a human-readable summary of the weakest dimensions, failed
    gates, and optional baseline comparison.

    Key parameters:
      --run-dir: Path to a scored ABM output directory
      --baseline: Optional baseline run directory for comparison
    """
    from .scoring import get_feedback, run_scoring

    scorecard = run_scoring(run_dir=run_dir)
    baseline = run_scoring(run_dir=baseline_dir) if baseline_dir else None
    fb = get_feedback(scorecard, baseline)
    typer.echo(fb)


@app.command()
@_requires_model_constants
def status(
    aoi: str = typer.Option(..., "--aoi", help="AOI slug"),
) -> None:
    """Show prediction metadata for an AOI."""
    meta = get_prediction_metadata(aoi)
    if meta is None:
        typer.echo(f"No predictions found for AOI {aoi!r}")
        raise typer.Exit(code=1)
    for k, v in meta.items():
        typer.echo(f"  {k}: {v}")


@app.command()
@_requires_model_constants
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host"),
    port: int = typer.Option(8000, "--port", help="Bind port"),
) -> None:
    """Start the SDSS FastAPI server."""
    import uvicorn

    from .server import app as fastapi_app

    typer.echo(f"Starting SDSS server on {host}:{port}")
    uvicorn.run(fastapi_app, host=host, port=port)


def main() -> None:
    """Entry point of the ``malariasim`` console script: runs the Typer application."""
    app()
