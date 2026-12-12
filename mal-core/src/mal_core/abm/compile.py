"""Compilation helper for the C++ ABM engine (mal_abm_fast).

Enables compiling the C++ simulation engine from any directory via:
    malariasim abm --compile
    malariasim abm --compile --worktree .gitagent/worktree
"""
from __future__ import annotations

import importlib.util
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)

ABM_PKG_DIR = Path(__file__).resolve().parent

STATE_MODULE_NAME = "mal_abm_state"
STATE_PYTHON = (3, 12)


def check_state_module_prerequisites(simulate_missing: str | None = None) -> str | None:
    """Return why the pybind11 state module cannot be built, or None if it can.

    The state binding (``mal_abm_state``) needs ``pybind11`` importable from
    this interpreter and Python 3.12 (CMake looks for ``Python 3.12``).

    ``simulate_missing`` ('pybind11' | 'python3.12') forces that check to fail
    without touching the real environment. It exists for tests only and is
    deliberately not exposed by the CLI.
    """
    if simulate_missing not in (None, "pybind11", "python3.12"):
        raise ValueError(f"simulate_missing must be 'pybind11' or 'python3.12', not {simulate_missing!r}")

    if simulate_missing is None:
        no_pybind11 = importlib.util.find_spec("pybind11") is None
        wrong_python = sys.version_info[:2] != STATE_PYTHON
    else:
        no_pybind11 = simulate_missing == "pybind11"
        wrong_python = simulate_missing == "python3.12"

    problems: list[str] = []
    if no_pybind11:
        problems.append(
            "pybind11 no está instalado para este intérprete de Python "
            "(instálalo con `pip install pybind11`); sin él no se construye el módulo mal_abm_state."
        )
    if wrong_python:
        problems.append(
            "El módulo mal_abm_state requiere Python 3.12 (intérprete actual: "
            f"{sys.version_info.major}.{sys.version_info.minor}); no se puede construir con esta versión."
        )
    return " ".join(problems) or None


def _find_state_module(build_dir: Path) -> Path | None:
    """Locate the built ``mal_abm_state`` extension inside the CMake build tree."""
    for d in (build_dir / "src", build_dir):
        hits = [p for p in d.glob(f"{STATE_MODULE_NAME}*") if p.suffix in (".so", ".pyd")]
        if hits:
            return max(hits, key=lambda p: p.stat().st_mtime)
    return None


def resolve_abm_dirs(worktree: str | Path | None = None) -> tuple[Path, Path, Path]:
    """Resolve (source_dir, build_dir, bin_dir) as absolute Paths.

    If worktree is provided, looks for the ABM package inside the worktree
    (e.g. <worktree>/mal-core/src/mal_core/abm or directly at <worktree>).
    Otherwise defaults to the installed ABM_PKG_DIR.
    """
    if worktree:
        wt = Path(worktree).resolve()
        nested_abm = wt / "mal-core" / "src" / "mal_core" / "abm"
        if (nested_abm / "CMakeLists.txt").is_file():
            src_dir = nested_abm
        elif (wt / "CMakeLists.txt").is_file():
            src_dir = wt
        else:
            src_dir = nested_abm
    else:
        src_dir = ABM_PKG_DIR

    build_dir = src_dir / "build"
    bin_dir = src_dir / "bin"
    return src_dir, build_dir, bin_dir


def get_abm_dirs(worktree: str | Path | None = None) -> tuple[Path, Path, Path]:
    """Return (source_dir, build_dir, bin_dir) as absolute Paths."""
    return resolve_abm_dirs(worktree)


def _detect_nproc() -> int:
    """Detect available CPU cores for parallel compilation."""
    return os.cpu_count() or 1


def _find_macos_prefixes() -> list[str]:
    """Find Homebrew package prefixes on macOS."""
    prefixes: list[str] = []
    brew_opt = Path("/opt/homebrew/opt")
    usr_local_opt = Path("/usr/local/opt")

    for opt_root in (brew_opt, usr_local_opt):
        if not opt_root.is_dir():
            continue
        for pkg in ("gdal", "eigen", "nlohmann-json", "googletest", "cli11", "libomp"):
            pfx = opt_root / pkg
            if pfx.is_dir():
                prefixes.append(str(pfx))
    return prefixes


def compile_abm(
    *,
    worktree: str | Path | None = None,
    clean: bool = False,
    build_type: str = "Release",
    target: str | None = None,
    timeout: int | None = None,
    verbose: bool = False,
    simulate_missing: str | None = None,
) -> tuple[bool, str]:
    """Compile the C++ ABM binary (mal_abm_fast) and the mal_abm_state module.

    Both artefacts are copied to ``bin_dir``: the binary as
    ``mal_abm_fast_<platform>`` and the pybind11 module under its own
    (ABI-tagged) file name, which ``state_module.import_state_module`` finds.

    Args:
        worktree: Optional path to a gawt worktree root or ABM source directory.
        clean: If True, removes the build directory before configuring.
        build_type: CMake build type ("Release", "Debug", etc.).
        target: Specific CMake target to build (default: all).
        timeout: Subprocess timeout in seconds.
        verbose: If True, enables verbose build output.
        simulate_missing: Test hook only ('pybind11' | 'python3.12'); forces the
            prerequisite check to fail. Not exposed by the CLI.

    Returns:
        (success, message). On success the message is the binary path followed by
        the state module path; on failure it explains what went wrong.
    """
    problem = check_state_module_prerequisites(simulate_missing)
    if problem:
        return False, problem

    src_dir, build_dir, bin_dir = resolve_abm_dirs(worktree)

    if not (src_dir / "CMakeLists.txt").is_file():
        return False, f"CMakeLists.txt not found in {src_dir}"

    cmake_bin = shutil.which("cmake")
    if not cmake_bin:
        return False, "CMake executable not found in PATH. Please install CMake."

    if clean and build_dir.exists():
        try:
            shutil.rmtree(build_dir)
        except OSError as e:
            return False, f"Failed to clean build directory {build_dir}: {e}"

    # Configure step if CMakeCache.txt does not exist
    cache_file = build_dir / "CMakeCache.txt"
    if not cache_file.exists():
        build_dir.mkdir(parents=True, exist_ok=True)
        configure_cmd = [
            cmake_bin,
            "-S", str(src_dir),
            "-B", str(build_dir),
            f"-DCMAKE_BUILD_TYPE={build_type}",
        ]
        if shutil.which("ninja"):
            configure_cmd.extend(["-G", "Ninja"])

        if sys.platform == "darwin":
            prefixes = _find_macos_prefixes()
            if prefixes:
                configure_cmd.append(f"-DCMAKE_PREFIX_PATH={';'.join(prefixes)}")

        try:
            proc = subprocess.run(
                configure_cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            if proc.returncode != 0:
                err_msg = proc.stderr.strip() or proc.stdout.strip()
                return False, f"CMake configuration failed (exit {proc.returncode}):\n{err_msg}"
        except subprocess.TimeoutExpired:
            return False, f"CMake configuration timed out after {timeout}s."
        except OSError as e:
            return False, f"Failed to execute cmake: {e}"

    # Build step
    jobs = str(_detect_nproc())
    build_cmd = [cmake_bin, "--build", str(build_dir)]
    if target:
        build_cmd.extend(["--target", target])
    if verbose:
        build_cmd.append("--verbose")
    build_cmd.extend(["--", f"-j{jobs}"])

    try:
        proc = subprocess.run(
            build_cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0:
            err_msg = proc.stderr.strip() or proc.stdout.strip()
            return False, f"Compilation failed (exit {proc.returncode}):\n{err_msg}"
    except subprocess.TimeoutExpired:
        return False, f"Compilation timed out after {timeout}s."
    except OSError as e:
        return False, f"Failed to execute cmake build: {e}"

    # Locate the built binary
    candidate_bins = [
        build_dir / "src" / "mal_abm_fast",
        build_dir / "mal_abm_fast",
    ]
    built_bin: Path | None = None
    for cand in candidate_bins:
        if cand.is_file():
            built_bin = cand
            break

    if not built_bin:
        return False, f"Build succeeded but binary not found in {build_dir / 'src'}"

    # The prerequisite check above passed, so a missing state module means CMake
    # did not find pybind11 (e.g. no -Dpybind11_DIR): fail instead of skipping it.
    state_built = _find_state_module(build_dir)
    if state_built is None:
        return False, (
            f"Build succeeded but the mal_abm_state module was not built in {build_dir}. "
            "CMake did not find pybind11 (or Python 3.12); pass -Dpybind11_DIR=<cmake dir> "
            "or rebuild from scratch with --clean."
        )

    bin_dir.mkdir(parents=True, exist_ok=True)

    # Copy the state module next to the binary, keeping its ABI-tagged name.
    dest_state = bin_dir / state_built.name
    try:
        shutil.copy2(state_built, dest_state)
    except OSError as e:
        return False, f"Could not copy {state_built} to {dest_state}: {e}"

    # Copy binary to bin/mal_abm_fast_<platform>
    dest_bin = bin_dir / f"mal_abm_fast_{sys.platform}"
    try:
        shutil.copy2(built_bin, dest_bin)
        dest_bin.chmod(0o755)
    except OSError as e:
        log.warning("Could not copy binary to %s: %s", dest_bin, e)
        # Fall back to returning the built binary directly
        return True, f"{built_bin} (state module: {dest_state})"

    log.info("state module copied to %s", dest_state)
    return True, f"{dest_bin} (state module: {dest_state})"


def _main() -> None:  # pragma: no cover — thin runner evaluated from a CLI toolchain
    """Standalone build entry: ``uv run python mal_core/abm/compile.py``.

    Prints success message or stderr/stdout, and exits non-zero on failure —
    safe to chain with ``&&`` in SLURM/VM build steps.
    """
    ok, msg = compile_abm()
    if ok:
        print(f"Compilation successful: {msg}")
        sys.exit(0)
    else:
        print(f"Compilation failed:\n{msg}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":  # pragma: no cover
    _main()
