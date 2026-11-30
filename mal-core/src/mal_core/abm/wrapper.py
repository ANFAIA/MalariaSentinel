"""CppAbmWrapper — thin Python wrapper around the compiled C++ ABM binary."""
from __future__ import annotations
import logging
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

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

    def run(self, _timeout: int | None = None, **flags) -> dict[str, Any]:
        """Run the binary in its ``run`` subcommand with the given flags.

        Keyword names become dashed command-line flags; ``None`` values are
        dropped and booleans are passed only when true.

        Returns:
            A dict with the captured ``stdout``, ``stderr`` and the process
            ``returncode``.
        """
        if self._flags_schema is None:
            self._flags_schema = self._introspect_flags()
        cmd = [str(self.binary), "run"]
        for name, value in flags.items():
            if value is None:
                continue
            cli = f"--{name.replace('_', '-')}"
            if isinstance(value, bool):
                if value:
                    cmd.append(cli)
            else:
                cmd.extend([cli, str(value)])
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=_timeout, check=False)
        return {"stdout": result.stdout, "stderr": result.stderr, "returncode": result.returncode}

    def get_flags_schema(self) -> dict[str, dict[str, Any]]:
        """Return the flag schema of the binary, introspecting it once."""
        if self._flags_schema is None:
            self._flags_schema = self._introspect_flags()
        return self._flags_schema


def _pools_enabled() -> bool:
    """``pools.enabled`` of the constants file the binary will read
    (``MAL_MODEL_CONSTANTS``, else the repository's model_constants.yaml)."""
    from mal_core.habitat.config import load_config

    return bool(load_config()["pools"]["enabled"])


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
    **kwargs,
) -> dict[str, Any]:
    """Run ABM using manifest to resolve data paths.

    Reads manifest, validates completeness, resolves paths,
    then calls the C++ binary via CppAbmWrapper.

    ``scenario`` selects one declared scenario definition (manifest key
    ``scenario:<id>``) and is forwarded to the binary as ``--scenario``. It is
    looked up by id only; an undeclared id is an explicit error.

    ``use_lc_artifact`` forwards the 100 m land-cover class-count artefact
    (manifest key ``lc_class_fractions_100m``, contract ``habitat`` 5.0) as
    ``--lc-class-fractions``, after validating that it exists and carries the
    expected contract version. The default (None) follows ``pools.enabled`` of
    the constants the binary reads: with it false the command line is the same
    as before; with it true the artefact is passed, except for a scenario run
    on an AOI without one (a pool scenario declares its pools explicitly; the
    engine fails if it does not). True forces it, False never passes it.

    When ``enable_transmission`` is true, the binary also writes a versioned
    per-run JSONL debug artifact beside its automatic transmission GIF:
    ``<transmission-GIF-stem>_debug.jsonl`` (for the default output this is
    ``<aoi>_abm_seedNNNN_transmission_debug.jsonl``). It contains one metadata
    record and one daily record with compartment counts, bites by host group,
    and vector seeding/exposure/EIP event counts. This is distinct from the
    legacy ``emit_transmission_log`` daily summary JSON.
    """
    from mal_core.download.catalog import INGEST_ARTIFACTS, resolve, resolve_scenario
    from mal_core.download.manifest import validate_completeness

    data_root = Path(data_root) if data_root else None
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
    habitat_path = resolve(
        aoi, INGEST_ARTIFACTS["habitat"].key, data_dir=data_dir,
        data_root=data_root,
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
    if not habitat_path:
        raise FileNotFoundError(
            f"No habitat data found for AOI '{aoi}' "
            f"(manifest key '{INGEST_ARTIFACTS['habitat'].key}')"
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
        "habitat": habitat_path,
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

    pass_artifact = use_lc_artifact
    if pass_artifact is None:
        pass_artifact = _pools_enabled()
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

    # Native in-process GIF (plan 04). `gif` arrives in three shapes:
    #   None/False   -> no GIF
    #   ""           -> bare `--gif`: default `<output_dir>/<aoi>_abm_seedNNNN.gif`
    #   str/Path     -> explicit output path, forwarded verbatim
    # The render knobs are forwarded to the C++ CLI in all enabled cases.
    #
    # TRANSMISSION GIF (plan 05): when the run has enable_transmission, the
    # C++ binary ALSO emits a second, automatic GIF named
    # `<stem>_transmission.gif` (sibling of the habitat GIF, or of `--output`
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

    flags.update(kwargs)

    log.info("Running ABM for %s (year=%d, seed=%d)", aoi, year, seed)
    wrapper = CppAbmWrapper(worktree=worktree)
    result = wrapper.run(**flags, _timeout=timeout)

    return {"output_path": str(output_path), **result}
