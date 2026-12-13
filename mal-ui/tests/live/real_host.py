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
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from drivers import HOST_OPS, EmptyDriver

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
TIMEOUT_S = 1800
REGION = "accra-coastal-test"
DATA_ROOT = Path(os.environ.get("MAL_UI_DATA_ROOT", Path.home() / ".cache" / "malariasentinel" / "data"))
CARGO_DIR = Path(os.environ.get("CARGO_TARGET_DIR", Path.home() / ".cache" / "malariasentinel-ui" / REPO.name / "cargo-target"))
_BUILT = False


def engine_python() -> str:
    """The interpreter that has `mal_core`: the workspace environment (`uv sync --all-packages`), whichever
    interpreter runs pytest. `MAL_UI_ENGINE_PYTHON` overrides it."""
    if os.environ.get("MAL_UI_ENGINE_PYTHON"):
        return os.environ["MAL_UI_ENGINE_PYTHON"]
    venv = REPO / ".venv" / "bin" / "python"
    return str(venv) if venv.exists() else sys.executable


def sim_host_binary() -> Path:
    """The headless backend (`mal-ui/src-tauri/src/bin/sim_host.rs`), built once per process (a no-op when current).
    `MAL_UI_SIM_HOST` names a ready binary instead."""
    global _BUILT
    if os.environ.get("MAL_UI_SIM_HOST"):
        return Path(os.environ["MAL_UI_SIM_HOST"])
    if not _BUILT:
        env = {**os.environ, "CARGO_TARGET_DIR": str(CARGO_DIR),
               "PATH": f"{Path.home() / '.cargo' / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}"}
        done = subprocess.run(["cargo", "build", "--bin", "sim_host"], cwd=REPO / "mal-ui" / "src-tauri", env=env,
                              capture_output=True, text=True)
        if done.returncode != 0:
            raise RuntimeError(f"cargo build of sim_host failed:\n{done.stderr[-2000:]}")
        _BUILT = True
    return CARGO_DIR / "debug" / "sim_host"


class _SimHost:
    """One `sim_host` process driven with JSON lines: replies and `sim-update` events come back on stdout."""

    def __init__(self, binary: Path, config_fixture: Path) -> None:
        env = {**os.environ, "MAL_UI_CONFIG_FIXTURE": str(config_fixture)}
        self.binary = binary
        self.proc = subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, env=env)
        self.replies: queue.Queue = queue.Queue()
        self.events: list = []
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue                       # the engine's own log lines
            if "reply" in msg:
                self.replies.put(msg["reply"])
            elif msg.get("event") == "sim-update":
                self.events.append(msg["payload"])

    def send(self, cmd: str, timeout: float = 600, **args) -> dict:
        self.proc.stdin.write(json.dumps({"cmd": cmd, **args}) + "\n")
        self.proc.stdin.flush()
        return self.replies.get(timeout=timeout)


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

    # ---- the application as a process (level [host], scenario L2) ----
    _sims: list = []

    def _config_fixture(self, workdir: Path, days: int) -> Path:
        """The engine configuration `malariasim abm` would hand over for the region (written once per simulation)."""
        options = {"region": REGION, "year": 2024, "month": 1, "seed": 20261117, "days": days, "threads": 1,
                   "population_limit": 0}
        out_dir = workdir / "out"
        out_dir.mkdir()
        done = subprocess.run([engine_python(), "-I", str(HERE / "engine_worker.py"), "config", str(out_dir)],
                              input=json.dumps(options), capture_output=True, text=True, timeout=TIMEOUT_S)
        lines = [ln for ln in done.stdout.splitlines() if ln.startswith("CONFIG ")]
        if done.returncode != 0 or not lines:
            raise RuntimeError(f"engine config failed ({done.returncode}):\n{done.stderr[-2000:]}")
        path = workdir / "engine_config.json"
        path.write_text(lines[-1][len("CONFIG "):])
        return path

    def start_simulation(self, situation: str, day: int):
        """Starts the application (headless backend) and brings its simulation to `situation`:
        running between day 3 and 4 | idle at day 0 | paused at day 10. Region accra-coastal-test, 30 days."""
        days = 30
        workdir = Path(tempfile.mkdtemp(prefix="mal_ui_host_"))
        sim = _SimHost(sim_host_binary(), self._config_fixture(workdir, days))
        sim.workdir = workdir
        RealHost._sims.append(sim)
        options = {"region": REGION, "year": 2024, "month": 1, "seed": 20261117, "days": days, "threads": 1,
                   "population_limit": 0}
        assert sim.send("launch", options=options)["ok"], "launch refused"
        if situation == "running":
            assert sim.send("continue_run")["ok"]
            reached = sim.send("wait", state="running", min_day=day, timeout_s=300)
            assert reached["reached"] and reached["day"] >= day, reached
        elif situation == "paused":
            assert sim.send("continue_run", until=day)["ok"]
            reached = sim.send("wait", state="paused", min_day=day, timeout_s=300)
            assert reached["reached"] and reached["day"] == day, reached
        else:
            assert situation == "idle", situation
            assert sim.send("get_state")["state"] == "idle"
        return sim

    def close_application(self, handle) -> float:
        """Asks the application to close; returns the seconds until its process has ended."""
        start = time.monotonic()
        handle.send("close", timeout=60)
        handle.proc.wait(timeout=60)
        seconds = time.monotonic() - start
        shutil.rmtree(handle.workdir, ignore_errors=True)
        return seconds

    def application_processes_alive(self) -> int:
        """Processes of the application still alive: the ones started here plus any `sim_host` of this build."""
        tracked = sum(1 for sim in RealHost._sims if sim.proc.poll() is None)
        found = subprocess.run(["pgrep", "-f", str(sim_host_binary())], capture_output=True, text=True)
        return max(tracked, len(found.stdout.split()))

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
