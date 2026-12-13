"""Import the pybind11 state binding ``mal_abm_state``.

``malariasim abm --compile`` (see ``compile.py``) copies the built extension to
``abm/bin/``. This module finds it there, or in the CMake build tree
(``abm/build/src``) when working from a source checkout, and imports it.

Lookup order, stopping at the first directory that holds the module:

1. ``$MAL_ABM_STATE_DIR`` (same convention as the state API test drivers),
2. ``abm/bin/``,
3. ``abm/build/src/``.

The directories are added to ``sys.path`` only when a plain import fails.
"""
from __future__ import annotations

import importlib
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType
from typing import Any, Iterator

MODULE_NAME = "mal_abm_state"
STATE_DIR_ENV = "MAL_ABM_STATE_DIR"

ABM_PKG_DIR = Path(__file__).resolve().parent
BIN_DIR = ABM_PKG_DIR / "bin"
BUILD_SRC_DIR = ABM_PKG_DIR / "build" / "src"


def _candidate_dirs() -> list[Path]:
    dirs: list[Path] = []
    env = os.environ.get(STATE_DIR_ENV)
    if env:
        dirs.append(Path(env))
    dirs.extend([BIN_DIR, BUILD_SRC_DIR])
    return dirs


def _holds_module(d: Path) -> bool:
    return d.is_dir() and any(d.glob(f"{MODULE_NAME}*"))


def import_state_module() -> ModuleType:
    """Return the ``mal_abm_state`` module, adding a candidate directory to sys.path if needed.

    Raises:
        ImportError: if the module is not importable from any candidate directory.
            The message tells the user to run ``malariasim abm --compile``.
    """
    try:
        return importlib.import_module(MODULE_NAME)
    except ImportError as first_error:
        last_error: ImportError = first_error

    for d in _candidate_dirs():
        if not _holds_module(d):
            continue
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
        try:
            return importlib.import_module(MODULE_NAME)
        except ImportError as e:
            last_error = e

    searched = ", ".join(str(d) for d in _candidate_dirs())
    raise ImportError(
        f"{MODULE_NAME} no está disponible (buscado en: {searched}). "
        "Ejecuta `malariasim abm --compile` (requiere pybind11 y Python 3.12). "
        f"Último error: {last_error}"
    ) from last_error


@contextmanager
def _captured_stderr() -> Iterator[dict[str, str]]:
    """Collect what the engine writes to the process's stderr (its ``std::cerr``, file descriptor 2).

    The command-line run reports its own refusals there, before it throws an empty message; the text
    is yielded as ``box["text"]`` once the block ends."""
    box = {"text": ""}
    sys.stderr.flush()
    saved = os.dup(2)
    with tempfile.TemporaryFile(mode="w+b") as tmp:
        os.dup2(tmp.fileno(), 2)
        try:
            yield box
        finally:
            os.dup2(saved, 2)
            os.close(saved)
            tmp.seek(0)
            box["text"] = tmp.read().decode("utf-8", errors="replace")


def create_engine_cli_with_cause(module: Any, config: dict[str, Any], **kwargs: Any) -> Any:
    """``module.create_engine_cli(config, **kwargs)``, with the engine's own cause in the error.

    ``config`` is the run's dict of typed values (the flag names in snake_case, see ``wrapper.clean_flags``);
    it is handed to the binding as it is. When the engine does not start, the binding raises a RuntimeError
    whose text has no cause (the run wrote it to stderr). That text is appended to the message here, so
    every caller that reports the error shows why the engine refused."""
    refusal: RuntimeError | None = None
    engine = None
    with _captured_stderr() as box:
        try:
            engine = module.create_engine_cli(config, **kwargs)
        except RuntimeError as exc:
            refusal = exc
    cause = box["text"].strip()
    if refusal is not None:
        suffix = f" | causa del motor: {cause}" if cause else ""
        raise RuntimeError(f"{refusal}{suffix}") from refusal
    if cause:
        sys.stderr.write(cause + "\n")
    return engine
