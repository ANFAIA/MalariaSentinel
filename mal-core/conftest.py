"""Process isolation for the test modules that import torch.

Why: the ABM engine (``mal_abm_state``, linked against Homebrew's libomp) and the torch wheel
(its own libomp, install name ``/opt/llvm-openmp/...``) each bring an OpenMP runtime. Two runtimes
in one process abort (SIGABRT) or segfault, whichever loads second; ``KMP_DUPLICATE_LIB_OK`` turns
the abort into a segfault and is not a fix. The order does not matter: torch first or the engine
first, the process dies.

What: the modules that import torch are not collected by the main session. They run in a child
pytest process that never loads the engine. The same tests run, with the same options, and the
child prints its own summary; the exit status of the session is the worse of the two.

The list is the modules that import torch at module level (``grep -rl "import torch" tests``).
``mal_core.training`` is imported lazily everywhere else, so torch is not loaded by the main session.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_CHILD_ENV = "MALCORE_TORCH_ISOLATED_CHILD"
TORCH_MODULES = frozenset({"test_training_pipeline.py", "test_spec_retirement_training.py"})

_deferred: list[Path] = []


def _is_child() -> bool:
    return os.environ.get(_CHILD_ENV) == "1"


def pytest_ignore_collect(collection_path: Path, config: pytest.Config):
    if _is_child():
        return None
    path = Path(collection_path)
    if path.suffix == ".py" and path.name in TORCH_MODULES and path.parent.name == "tests":
        if path not in _deferred:
            _deferred.append(path)
        return True
    return None


def pytest_sessionfinish(session: pytest.Session, exitstatus):
    if _is_child() or not _deferred or session.config.option.collectonly:
        return
    cmd = [sys.executable, "-m", "pytest", *map(str, _deferred), "-p", "no:cacheprovider"]
    if session.config.option.markexpr:
        cmd += ["-m", session.config.option.markexpr]
    if session.config.option.keyword:
        cmd += ["-k", session.config.option.keyword]
    print("\n== torch test modules, in their own process (the ABM engine and torch cannot share one) ==",
          flush=True)
    code = subprocess.call(cmd, env={**os.environ, _CHILD_ENV: "1"},
                           cwd=str(session.config.invocation_params.dir))
    if code != 0 and session.exitstatus == 0:
        session.exitstatus = code
