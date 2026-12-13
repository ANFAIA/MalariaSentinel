# SPDX-License-Identifier: MIT
"""Layer 3: the real ``[host]`` driver of the live-simulation scenarios (plan abm-en-directo, section 4).

Partial on purpose: only the operations a green scenario needs are implemented (now ``run_previous_route`` and
``run_embedded``, for L1). Every other declared operation is the empty SUT's ``NotImplementedError``, so the red
check still tells "behaviour missing" from "misconfiguration".

Each route runs in its own process (``engine_worker.py``): the pytest process never loads the pybind module or the
C library, so two OpenMP runtimes (or torch) can never meet in one process.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from drivers import HOST_OPS, EmptyDriver

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
TIMEOUT_S = 1800


def engine_python() -> str:
    """The interpreter that has `mal_core`: the workspace environment (`uv sync --all-packages`), whichever
    interpreter runs pytest. `MAL_UI_ENGINE_PYTHON` overrides it."""
    if os.environ.get("MAL_UI_ENGINE_PYTHON"):
        return os.environ["MAL_UI_ENGINE_PYTHON"]
    venv = REPO / ".venv" / "bin" / "python"
    return str(venv) if venv.exists() else sys.executable


class RealHost:
    def __init__(self, fallback=None) -> None:
        # what is not implemented here is answered by `fallback` (another partial driver) or, last, the empty SUT
        self._missing = fallback if fallback is not None else EmptyDriver("host", HOST_OPS)

    def __getattr__(self, op: str):
        return getattr(self._missing, op)

    def _run(self, route: str, options: dict) -> list:
        done = subprocess.run([engine_python(), "-I", str(HERE / "engine_worker.py"), route],
                              input=json.dumps(options), capture_output=True, text=True, timeout=TIMEOUT_S)
        lines = [ln for ln in done.stdout.splitlines() if ln.startswith("SERIES ")]
        if done.returncode != 0 or not lines:
            raise RuntimeError(f"engine worker '{route}' failed ({done.returncode}):\n{done.stderr[-2000:]}")
        return json.loads(lines[-1][len("SERIES "):])

    def run_previous_route(self, options: dict) -> list:
        """The engine as used before the C ABI: the pybind module, day by day."""
        return self._run("previous", options)

    def run_embedded(self, options: dict) -> list:
        """The same engine through the plain C ABI, loaded with ctypes."""
        return self._run("embedded", options)


def wire_real_host(sut):
    """Replaces the empty `[host]` driver of `sut` by the real, partial one."""
    sut.host = RealHost(fallback=sut.host)
    return sut
