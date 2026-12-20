# SPDX-License-Identifier: MIT
"""Layer 3: the real ``[host]`` driver of the live-simulation scenarios (plan abm-en-directo, section 4).

Partial on purpose: only the operations a green scenario needs are implemented (now ``run_previous_route`` and
``run_embedded``, for L1). Every other declared operation is the empty SUT's ``NotImplementedError``, so the red
check still tells "behaviour missing" from "misconfiguration".

Each route runs in its own process (``engine_worker.py``): the pytest process never loads the pybind module or the
C library, so two OpenMP runtimes (or torch) can never meet in one process.
"""
from __future__ import annotations

import ctypes
import ctypes.util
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
from timing import timed, traced

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
TIMEOUT_S = 1800
REGION = "accra-coastal-test"
# the engine reads the real data where the container mounts it (MAL_UI_DATA_SRC, read-only): the data root of the
# application is NOT imposed on every scenario (a data scenario needs a writable root of its own)
DATA_ROOT = Path(os.environ.get("MAL_UI_DATA_ROOT") or os.environ.get("MAL_UI_DATA_SRC")
                 or Path.home() / ".cache" / "malariasentinel" / "data")
CARGO_DIR = Path(os.environ.get("CARGO_TARGET_DIR", Path.home() / ".cache" / "malariasentinel-ui" / REPO.name / "cargo-target"))
_BUILT = False


def engine_python() -> str:
    """The interpreter that has `mal_core`: the workspace environment (`uv sync --all-packages`), whichever
    interpreter runs pytest. `MAL_UI_ENGINE_PYTHON` overrides it."""
    if os.environ.get("MAL_UI_ENGINE_PYTHON"):
        return os.environ["MAL_UI_ENGINE_PYTHON"]
    venv = REPO / ".venv" / "bin" / "python"
    return str(venv) if venv.exists() else sys.executable


def malariasim_command() -> list:
    """The command of `malariasim`: `MAL_UI_MALARIASIM` (a command line), else the workspace environment's script."""
    if os.environ.get("MAL_UI_MALARIASIM"):
        return os.environ["MAL_UI_MALARIASIM"].split()
    return [str(Path(engine_python()).with_name("malariasim"))]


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


# ---- the real window (L2 with a display): the application closed the way a user closes it ----
# Used when the container has a display and the real `[UI]` driver is available; the headless `sim_host` is the
# fallback everywhere else (macOS, no display).

def _window_available() -> bool:
    import real_ui
    return real_ui.available() and bool(os.environ.get("DISPLAY"))


def _alive(pid: int) -> bool:
    """A process that has ended counts as ended, also while its parent has not reaped it yet (state Z)."""
    out = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(out) and not out.startswith("Z")


def _tree(pid: int) -> set:
    """The process and every process it started (the WebKit helpers of the window included)."""
    kids: dict = {}
    for line in subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True).stdout.splitlines():
        parts = line.split()
        if len(parts) == 2:
            kids.setdefault(int(parts[1]), []).append(int(parts[0]))
    found, todo = {pid}, [pid]
    while todo:
        for child in kids.get(todo.pop(), []):
            if child not in found:
                found.add(child)
                todo.append(child)
    return found


def _application_pids() -> set:
    """Every running process of the application binary (`mal-ui`)."""
    return {int(p) for p in subprocess.run(["pgrep", "-x", "mal-ui"], capture_output=True, text=True).stdout.split()}


def _visible_windows(pid: int) -> list:
    done = subprocess.run(["xdotool", "search", "--onlyvisible", "--pid", str(pid)], capture_output=True, text=True)
    return [int(w) for w in done.stdout.split()]


class _XClientMessage(ctypes.Structure):
    """`XClientMessageEvent` of Xlib (64-bit layout; ctypes aligns the fields like the C struct)."""
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
                ("display", ctypes.c_void_p), ("window", ctypes.c_ulong), ("message_type", ctypes.c_ulong),
                ("format", ctypes.c_int), ("data", ctypes.c_long * 5)]


def _send_wm_delete_window(window: int) -> None:
    """Sends the `WM_DELETE_WINDOW` client message to `window`: what a window manager sends when the user closes the
    window. Xvfb runs no window manager here, so `xdotool windowclose` (which destroys the window) and `wmctrl -c`
    (which asks a manager) cannot do it; this is the protocol message itself."""
    xlib = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
    xlib.XOpenDisplay.restype = ctypes.c_void_p
    xlib.XOpenDisplay.argtypes = [ctypes.c_char_p]
    xlib.XInternAtom.restype = ctypes.c_ulong
    xlib.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    xlib.XSendEvent.restype = ctypes.c_int
    xlib.XSendEvent.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_long, ctypes.c_void_p]
    xlib.XFlush.argtypes = [ctypes.c_void_p]
    xlib.XCloseDisplay.argtypes = [ctypes.c_void_p]
    display = xlib.XOpenDisplay(os.environ["DISPLAY"].encode())
    if not display:
        raise RuntimeError(f"no X display {os.environ['DISPLAY']!r}")
    try:
        protocols = xlib.XInternAtom(display, b"WM_PROTOCOLS", 0)
        delete = xlib.XInternAtom(display, b"WM_DELETE_WINDOW", 0)
        event = _XClientMessage(type=33, window=window, message_type=protocols, format=32)  # 33 = ClientMessage
        event.data[0] = delete
        event.data[1] = 0                                                                 # CurrentTime
        xlib.XSendEvent(display, window, 0, 0, ctypes.byref(event))                       # no mask: the owner client
        xlib.XFlush(display)
    finally:
        xlib.XCloseDisplay(display)


class _AppWindow:
    """The application started as its window (tauri-driver), its simulation brought to the situation through the page."""

    def __init__(self, ui, pid: int) -> None:
        self.ui, self.pid = ui, pid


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

    @traced("host.sim_send")
    def send(self, cmd: str, timeout: float = 600, **args) -> dict:
        self.proc.stdin.write(json.dumps({"cmd": cmd, **args}) + "\n")
        self.proc.stdin.flush()
        return self.replies.get(timeout=timeout)


def _configured_paths() -> list:
    """The paths of every value of model_constants.yaml (the configuration the engine reads): the generator of the
    constants metadata reads the same file (mal-ui/tools/gen_constants_meta.py, standard library only)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("gen_constants_meta", REPO / "mal-ui" / "tools" / "gen_constants_meta.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    return sorted(gen.build())


class RealHost:
    def __init__(self, fallback=None) -> None:
        # what is not implemented here is answered by `fallback` (another partial driver) or, last, the empty SUT
        self._missing = fallback if fallback is not None else EmptyDriver("host", HOST_OPS)

    def __getattr__(self, op: str):
        return getattr(self._missing, op)

    def _run(self, route: str, options: dict) -> list:
        with timed(f"host.engine_worker.{route}"):
            done = subprocess.run([engine_python(), "-I", str(HERE / "engine_worker.py"), route],
                                  input=json.dumps(options), capture_output=True, text=True, timeout=TIMEOUT_S)
        lines = [ln for ln in done.stdout.splitlines() if ln.startswith("SERIES ")]
        if done.returncode != 0 or not lines:
            raise RuntimeError(f"engine worker '{route}' failed ({done.returncode}):\n{done.stderr[-2000:]}")
        return json.loads(lines[-1][len("SERIES "):])

    # ---- the application as a process (level [host], scenario L2) ----
    _sims: list = []

    @traced("host.config_fixture")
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

    _window_pids: set = set()   # processes of the windows closed here (checked again by application_processes_alive)

    @traced("host.start_simulation")
    def start_simulation(self, situation: str, day: int):
        """Starts the application and brings its simulation to `situation`: running between day 3 and 4 | idle at day 0 |
        paused at day 10. Region accra-coastal-test, 30 days. With a display: the application as its window, driven
        through the page; without one: the headless backend (`sim_host`)."""
        if _window_available():
            return self._start_window(situation, day)
        return self._start_headless(situation, day)

    @traced("host.start_window")
    def _start_window(self, situation: str, day: int) -> _AppWindow:
        import real_ui
        ui = real_ui.UiDriver()
        try:
            ui.launch({"region": REGION, "year": 2024, "month": 1, "seed": 20261117, "days": 30, "threads": 1,
                       "population_limit": 0})
            if situation == "running":
                ui.continue_()
                ui.wait_until_day_beyond(day - 1)
                assert ui.state() == "running", ui.state()
            elif situation == "paused":
                ui.continue_(until=day)
                ui.wait_until_state("paused")
                assert ui.day() == day, ui.day()
            else:
                assert situation == "idle", situation
                assert ui.state() == "idle", ui.state()
            pids = _application_pids()
            assert len(pids) == 1, f"expected one running application, found {sorted(pids)}"
        except BaseException:
            ui.close()   # a failed start must not keep its WebDriver session: the next start would be refused
            raise
        return _AppWindow(ui, pids.pop())

    @traced("host.start_headless")
    def _start_headless(self, situation: str, day: int):
        """The headless backend (`sim_host`), the same situations as `_start_window`."""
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

    @traced("host.close_application")
    def close_application(self, handle) -> float:
        """Closes the application; returns the seconds until its processes have ended. A window is closed as a user
        closes it (`WM_DELETE_WINDOW`); a headless backend is asked with the `close` command."""
        if isinstance(handle, _AppWindow):
            return self._close_window(handle)
        start = time.monotonic()
        handle.send("close", timeout=60)
        handle.proc.wait(timeout=60)
        seconds = time.monotonic() - start
        shutil.rmtree(handle.workdir, ignore_errors=True)
        return seconds

    @traced("host.close_window")
    def _close_window(self, handle: _AppWindow) -> float:
        tree = _tree(handle.pid)   # before the close: the application and the processes it started
        windows = _visible_windows(handle.pid)
        assert windows, f"no visible window of the application (pid {handle.pid})"
        print(f"\n[host] L2 close path: real window close, WM_DELETE_WINDOW to window {windows[0]} "
              f"(pid {handle.pid}, processes {sorted(tree)})")
        start = time.monotonic()
        _send_wm_delete_window(windows[0])
        deadline = start + 60
        while time.monotonic() < deadline and any(_alive(p) for p in tree):
            time.sleep(0.05)
        seconds = time.monotonic() - start
        left = sorted(p for p in tree if _alive(p))
        print(f"[host] L2 close path: processes ended in {seconds:.2f} s; still alive: {left or 'none'}")
        RealHost._window_pids.update(tree)
        try:
            handle.ui.close()   # the WebDriver session and tauri-driver end after the window: not timed
        except Exception as err:  # the application is gone; a session that cannot be deleted is not the scenario
            print(f"[host] L2: ending the WebDriver session: {err!r}")
        return seconds

    def application_processes_alive(self) -> int:
        """Processes of the application still alive: the windows closed here (and any `mal-ui` running), plus the
        headless backends started here (and any `sim_host` of this build)."""
        window = {p for p in RealHost._window_pids | _application_pids() if _alive(p)}
        if not RealHost._sims:
            return len(window)
        tracked = sum(1 for sim in RealHost._sims if sim.proc.poll() is None)
        found = subprocess.run(["pgrep", "-f", str(sim_host_binary())], capture_output=True, text=True)
        return max(tracked, len(found.stdout.split())) + len(window)

    def run_previous_route(self, options: dict) -> list:
        """The engine as used before the C ABI: the pybind module, day by day."""
        return self._run("previous", options)

    def run_embedded(self, options: dict) -> list:
        """The same engine through the plain C ABI, loaded with ctypes."""
        return self._run("embedded", options)

    @traced("host.run_batch")
    def run_batch(self, options: dict) -> list:
        """`malariasim abm` with the options (the command line of the batch run), daily adults from its cohort log.
        The command line has no `--threads`: one thread is asked with `OMP_NUM_THREADS=1` (the engine's `threads` = 0
        means "whatever OpenMP gives")."""
        cli = ["abm", "--aoi", options["region"], "--year", str(options["year"]), "--month", str(options["month"]),
               "--days", str(options["days"]), "--seed", str(options["seed"]), "--data-root", str(DATA_ROOT)]
        if options.get("enable_transmission"):
            cli.append("--enable-transmission")
        if options.get("seeding_mode"):
            cli += ["--seeding-mode", str(options["seeding_mode"])]
        with tempfile.TemporaryDirectory(prefix="mal_ui_batch_") as out_dir:
            cohort = Path(out_dir) / "cohort.json"
            done = subprocess.run([*malariasim_command(), *cli, "--output-dir", out_dir, "--cohort-log", str(cohort)],
                                  capture_output=True, text=True, timeout=TIMEOUT_S, cwd=Path.cwd(),   # the engine writes runs/ here: per worker
                                  env={**os.environ, "OMP_NUM_THREADS": str(options.get("threads", 1))})
            if done.returncode != 0 or not cohort.exists():
                raise RuntimeError(f"malariasim abm failed ({done.returncode}):\n{(done.stdout + done.stderr)[-2000:]}")
            daily = json.loads(cohort.read_text())["daily"]
        # cohort entry `day` k (0-based) is the state after the k+1-th day
        return [{"day": d["day"] + 1, "adults": d["n_adults"], "eggs": d["n_eggs"], "larvae": d["n_larvae"],
                 "pupae": d["n_pupae"]} for d in daily]

    @traced("host.adults_by_cell_at")
    def adults_by_cell_at(self, options: dict, day: int) -> dict:
        """Adults per cell after `day` of a reference run with the options (the engine's density grid, C ABI)."""
        grid = self._run("cells", {**options, "days": day})
        return {(int(r), int(c)): int(n) for r, c, n in grid}

    @traced("host.population_at")
    def population_at(self, options: dict, day: int) -> int:
        """Mosquitoes (adult agents, what the engine's population limit counts) after `day`, in a reference run."""
        return self._reference_adults({**options, "days": day})[day - 1]

    @traced("host.limit_that_breaks_on_day")
    def limit_that_breaks_on_day(self, options: dict, day: int) -> int:
        """The population limit that makes the engine fail during `day`: the largest population of days 1 to day-1 in
        a reference run with the same seed (the engine fails on the first day whose population exceeds the limit, so
        no earlier day may exceed it). Raises if the population on `day` does not exceed that limit."""
        adults = self._reference_adults({**options, "days": day})
        limit = max(adults[:day - 1])
        if not adults[day - 1] > limit:
            raise AssertionError(f"the population on day {day} ({adults[day - 1]}) does not exceed the largest of "
                                 f"days 1 to {day - 1} ({limit}): {adults}")
        return limit

    @traced("host.reference_adults")
    def _reference_adults(self, options: dict) -> list:
        """Adults per day of a run to the end, with the options (embedded route, the engine of the application)."""
        return [p["adults"] for p in self._run("embedded", {**options, "population_limit": 0})]


    def constants_check(self, options: dict) -> dict:
        """Plan Grupo I (L47): the constants the engine lists and, for each, whether its own value is accepted or refused
        with the reason `read_constants` gave. `configured` = every value of model_constants.yaml (its paths)."""
        report = self._run("constants", options)
        return {"configured": _configured_paths(), "checks": report["checks"]}


def wire_real_host(sut):
    """Replaces the empty `[host]` driver of `sut` by the real, partial one."""
    sut.host = RealHost(fallback=sut.host)
    return sut
