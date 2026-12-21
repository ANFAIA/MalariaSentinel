# SPDX-License-Identifier: MIT
"""Layer 3 of the Scenarios tab acceptance tests V1-V23 (plan mal-ui-escenarios, section 4): the real drivers.

* ``CatalogDriver`` builds the catalogue with ``mal-ui/tools/abm_scenarios_catalogue.py`` (loaded by path, never copied),
  which reads catalog.yaml, the 32 specifications and the three ABM test modules statically (no engine run). The status
  of each entry comes from the last run of the scenario (the result the runner wrote), merged as the application does.
* ``ReplayDriver`` drives ``mal-ui/frontend/tools/replay_rpc.ts`` (JSON lines to node) over the playback model
  ``frontend/src/replay.ts``. Frames are 1-based, as in dsl_scenarios.py.
* ``ScreenDriver`` drives ``mal-ui/frontend/tools/screen_rpc.ts`` (JSON lines to node) over the Scenarios tab
  ``frontend/src/scenarios-screen.ts``, mounted in linkedom. Its catalogue is the catalogue driver's; the recording of
  the scenario it opens is loaded into the replay driver, so the playback steps the recording the viewer shows.
* ``RunDriver`` runs ``mal-ui/tools/run_scenario.py --id <ID> --out DIR --no-tests`` in a subprocess with this
  interpreter and reads the ``result.json`` and the ``<ID>.recording.json`` it writes. It is wired only where the engine
  can run (``record_available``): in the container, or with the engine compiled on the host.

Operations that are not implemented here are not on these classes: ``drivers_scenarios`` keeps the empty SUT for them, so
they fail with "empty SUT". The application (``[app]``) is ``real_scenarios_app.AppDriver`` (the container's window).

``published_frames`` and ``inject_error_on_day`` of ``RunDriver`` use the two test hooks of the recording listener
(``MAL_RECORDING_PUBLISH_LOG``, ``MAL_RECORDING_FAIL_ON_DAY``, documented in ``mal-ui/docs/ui-contract.md``).
"""
from __future__ import annotations

import functools
import importlib.util
import json
import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
TOOLS = REPO / "mal-ui" / "tools"
FRONTEND = REPO / "mal-ui" / "frontend"
LIVE_TESTS = REPO / "mal-ui" / "tests" / "live"
SCREEN_RPC = FRONTEND / "tools" / "screen_rpc.ts"
REPLAY_RPC = FRONTEND / "tools" / "replay_rpc.ts"
RUN_SCRIPT = TOOLS / "run_scenario.py"
CONTAINER_LIVE_TESTS = Path("/work/mal-ui/tests/live")  # where mal-ui/docker/run.sh mounts the worktree
RPC_TIMEOUT = 60  # seconds: a bounded wait for each answer of node
RUN_TIMEOUT = 1800  # seconds: a bounded wait for one run of a scenario in the engine

_EXTRACTOR = None  # the catalogue of the repository's sources, built once per process
_TEXT_KEYS = ("id", "title", "description", "setup", "implies", "expected", "closes", "today", "variant")


def _extractor():
    """The catalogue extractor, loaded from its file (mal-ui/tools is not a package)."""
    spec = importlib.util.spec_from_file_location("abm_scenarios_catalogue", TOOLS / "abm_scenarios_catalogue.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _repository_catalogue() -> dict:
    global _EXTRACTOR
    if _EXTRACTOR is None:
        _EXTRACTOR = _extractor().build_catalogue()
    return _EXTRACTOR


def _bridge(script: Path, state: dict, op: str, args: list) -> object:
    """One request to a node bridge (JSON lines), answered within RPC_TIMEOUT. A bridge that exits or fails raises."""
    if state.get("proc") is None:
        state["proc"] = subprocess.Popen(["node", str(script)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         text=True, cwd=FRONTEND)
    proc = state["proc"]
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write(json.dumps({"op": op, "args": list(args)}) + "\n")
    proc.stdin.flush()
    ready, _, _ = select.select([proc.stdout], [], [], RPC_TIMEOUT)
    if not ready:
        raise TimeoutError(f"{script.name}: node did not answer {op} within {RPC_TIMEOUT} s")
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError(f"{script.name}: node exited during {op}")
    reply = json.loads(line)
    if not reply["ok"]:
        raise RuntimeError(f"{script.name} failed on {op}: {reply['error']}")
    return reply["result"]


def _close_bridge(state: dict) -> None:
    proc = state.get("proc")
    if proc is not None:
        if proc.stdin is not None:
            proc.stdin.close()
        proc.wait(timeout=10)
        state["proc"] = None


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _shown(frame: dict) -> dict:
    """What the viewer shows of one frame: the day, the summary and the map."""
    return {"day": frame["day"], "summary": frame["summary"], "map": frame["map"]}


class CatalogDriver:
    """``use_sources``, ``build``, ``ids``, ``entry`` and ``shown_strings`` over the static extractor."""

    def __init__(self) -> None:
        self._order: list[str] = []
        self._entries: dict[str, dict] = {}
        self._recorded: dict[str, int] = {}

    def use_sources(self) -> None:
        """The repository's sources: the extractor reads them by default, so there is nothing to choose."""
        self._sources_used = True

    def build(self, results, recorded) -> None:
        """Builds the catalogue. ``results`` maps an id to its last run's result (status, reason, failed); an id with
        no result has never run. The status of an entry is the result's, else ``not run``."""
        self._order, self._entries = [], {}
        for raw in _repository_catalogue()["scenarios"]:
            entry = dict(raw)
            result = (results or {}).get(entry["id"])
            if result is not None:
                entry["status"] = result["status"]
                entry["reason"] = result.get("reason")
                entry["failures"] = list(result.get("failed", []))
            else:
                entry["status"], entry["reason"], entry["failures"] = "not run", None, []
            if entry["id"] in (recorded or {}):
                entry["has_recording"] = True  # the overlay's merge (scenarios-backend.ts): a stored recording shows
            self._order.append(entry["id"])
            self._entries[entry["id"]] = entry
        self._recorded = dict(recorded or {})

    def ids(self) -> list[str]:
        return list(self._order)

    def entry(self, id_: str) -> dict | None:
        return self._entries.get(id_)

    def recorded(self) -> dict[str, int]:
        return dict(self._recorded)

    def shown_strings(self) -> list[str]:
        """Every text the tab shows for each entry: the fields of the entry, never its checks."""
        out: list[str] = []
        for id_ in self._order:
            e = self._entries[id_]
            out += [str(e.get(k) or "") for k in _TEXT_KEYS]
            out += [str(ref) for ref in e.get("paper_refs", [])]
            out += [str(f.get("reason") or "") for f in e.get("failures", [])]
        return out


class ReplayDriver:
    """The playback of a recording, through a long-lived ``node`` process started on first use (``replay_rpc.ts``)."""

    def __init__(self) -> None:
        self._state: dict = {}

    def _call(self, op: str, *args):
        return _bridge(REPLAY_RPC, self._state, op, list(args))

    def load_recording(self, frames: int) -> None:
        self._call("load_recording", frames)

    def load_run(self, run: dict) -> None:
        """The recording file of a run made by RunDriver.run_scenario, at frame 1 and stopped."""
        self._call("load_file", str(run["recording"]))

    def recording_length(self) -> int:
        return self._call("recording_length")

    def seek(self, frame: int) -> None:
        self._call("seek", frame)

    def seek_last(self) -> None:
        self._call("seek_last")

    def shown_frame(self) -> int:
        return self._call("shown_step")

    def shown_log(self) -> list[int]:
        return self._call("shown_log")

    def play(self) -> None:
        self._call("play")

    def pause(self) -> None:
        self._call("pause")

    def play_until(self, frame: int) -> None:
        self._call("play_until", frame)

    def tick(self, n: int) -> None:
        self._call("tick", n)

    def wait_until_stopped(self, timeout: float = 60) -> None:
        deadline = time.monotonic() + timeout
        while self.playing():
            if time.monotonic() > deadline:
                raise TimeoutError("the playback did not stop")
            self.tick(1)

    def playing(self) -> bool:
        return self._call("playing")

    def step_forward(self) -> None:
        self._call("step_forward")

    def step_back(self) -> None:
        self._call("step_back")

    def controls_offered(self) -> list[str]:
        return list(self._call("controls_offered"))

    def view_snapshot(self) -> dict:
        return self._call("view_snapshot")

    def close(self) -> None:
        _close_bridge(self._state)

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 - interpreter shutdown: nothing left to report to
            pass


class ScreenDriver:
    """``open_tab``, ``type_search``, ``listed_ids``, ... over the Scenarios tab in node (``screen_rpc.ts``).

    Before each operation the catalogue and the recorded frames are handed to node again when they changed since the
    last hand-over, so the tab always lists what the catalogue holds. ``choose`` also loads the recording of the scenario
    into the replay driver, so the playback steps the recording the viewer shows. A scenario with no recording leaves the
    replay as it is (a fresh world starts with no recording loaded)."""

    def __init__(self, catalog: CatalogDriver, replay: ReplayDriver) -> None:
        self._catalog, self._replay = catalog, replay
        self._state: dict = {}
        self._sent: str | None = None  # the catalogue and the recorded frames last handed to node, as JSON

    def _call(self, op: str, *args):
        return _bridge(SCREEN_RPC, self._state, op, list(args))

    def _sync(self) -> None:
        """Hands the catalogue and the recorded frames to node when they changed (node mounts the tab on them)."""
        entries = [self._catalog.entry(i) for i in self._catalog.ids()]
        frames = self._catalog.recorded()
        sent = json.dumps({"entries": entries, "frames": frames}, sort_keys=True, default=str)
        if sent == self._sent:
            return
        self._call("load", entries, frames)
        self._sent = sent

    def open_tab(self) -> None:
        self._sync()
        self._call("open_tab")

    def type_search(self, text: str) -> None:
        self._sync()
        self._call("type_search", text)

    def search_text(self) -> str:
        self._sync()
        return self._call("search_text")

    def listed_ids(self) -> list[str]:
        self._sync()
        return self._call("listed_ids")

    def notice(self) -> str | None:
        self._sync()
        return self._call("notice")

    def entry_fields(self, id_: str) -> dict:
        self._sync()
        return self._call("entry_fields", id_)

    def simulation_controls_in_list(self) -> list[str]:
        self._sync()
        return self._call("simulation_controls_in_list")

    def choose(self, id_: str) -> None:
        self._sync()
        self._call("choose", id_)
        frames = self._catalog.recorded().get(id_)
        if frames:
            self._replay.load_recording(frames)

    def back_to_list(self) -> None:
        self._sync()
        self._call("back_to_list")

    def viewer_parts(self) -> list[str]:
        self._sync()
        return self._call("viewer_parts")

    def viewer_read_only_report(self) -> dict[str, bool]:
        self._sync()
        return self._call("viewer_read_only_report")

    def viewer_zoom_inputs(self) -> list[str]:
        self._sync()
        return self._call("viewer_zoom_inputs")

    def viewer_step(self) -> int | None:
        self._sync()
        return self._call("viewer_step")

    def sidebar_sections(self) -> list[str]:
        self._sync()
        return self._call("sidebar_sections")

    def sidebar_info(self) -> dict:
        self._sync()
        return self._call("sidebar_info")

    def failed_checks(self) -> list[dict]:
        self._sync()
        return self._call("failed_checks")

    def run_state(self) -> dict:
        self._sync()
        return self._call("run_state")

    def tab_text(self) -> str:
        self._sync()
        return self._call("tab_text")

    def close(self) -> None:
        _close_bridge(self._state)

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 - interpreter shutdown: nothing left to report to
            pass


def in_container() -> bool:
    """True inside the container of mal-ui/docker/run.sh: the worktree is mounted at /work and run-tests.sh has
    set MAL_UI_APP_BIN (the same signal real_ui.available() uses for the [UI] driver)."""
    return CONTAINER_LIVE_TESTS.is_dir() and bool(os.environ.get("MAL_UI_APP_BIN"))


def engine_python() -> str:
    """The interpreter that has the engine and the workspace packages: ``$MAL_UI_ENGINE_PYTHON`` (set by docker/run.sh),
    else the one running the tests."""
    return os.environ.get("MAL_UI_ENGINE_PYTHON") or sys.executable


@functools.lru_cache(maxsize=1)
def engine_importable() -> bool:
    """True when the compiled engine module (mal_abm_state) can be imported from this checkout. Asked in a subprocess,
    so the test process imports nothing of the engine; it is asked once."""
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(REPO / "mal-commonlib" / "src"), str(REPO / "mal-core" / "src")]))
    code = "import mal_core.abm.state_module as s; s.import_state_module()"
    proc = subprocess.run([engine_python(), "-c", code], env=env, capture_output=True, text=True, timeout=120, check=False)
    return proc.returncode == 0


def record_available() -> bool:
    """The runner can run a scenario here: the engine module can be imported, or the container is used."""
    return in_container() or engine_importable()


def catalog_replay_screen_available() -> bool:
    """The catalogue, the replay and the screen need node (the bridges) and the frontend's bridge files."""
    return shutil.which("node") is not None and REPLAY_RPC.is_file() and SCREEN_RPC.is_file()


PUBLISH_LOG_ENV = "MAL_RECORDING_PUBLISH_LOG"   # the listener's test hooks (mal_core/abm/tests/scenarios/recording.py)
FAIL_ON_DAY_ENV = "MAL_RECORDING_FAIL_ON_DAY"


def run_environment(base: dict, publish_log: Path | None, fail_on_day: int | None) -> dict:
    """The environment of one run of the runner: ``base`` plus the listener's two test hooks, each only when asked for.
    A hook the caller does not ask for is removed, so a hook left in the test process never leaks into a run."""
    env = {k: v for k, v in base.items() if k not in (PUBLISH_LOG_ENV, FAIL_ON_DAY_ENV)}
    if publish_log is not None:
        env[PUBLISH_LOG_ENV] = str(publish_log)
    if fail_on_day is not None:
        env[FAIL_ON_DAY_ENV] = str(fail_on_day)
    return env


def read_published(log: Path) -> list[dict]:
    """The frames the engine published (``day``, ``summary``, ``map``), from the listener's publish log; none when the run
    published nothing (the log is not there)."""
    if not log.is_file():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]


def recording_frames(path: Path) -> list[dict]:
    """The raw frames of a recording file; none when the run wrote no recording."""
    return _read_json(path)["frames"] if path.is_file() else []


class RunDriver:
    """``run_scenario``, ``run_result``, ``recorded_frames``, ``frame_shape``, ``published_frames`` and
    ``inject_error_on_day`` over the runner: ``run_scenario`` runs
    ``mal-ui/tools/run_scenario.py --id <id> --out DIR --no-tests`` in a subprocess (this interpreter, so the container's
    venv). A run is a result in DIR and, when it recorded a frame, a recording; the run's exit code is not the criterion,
    the files are: a scenario whose checks fail still writes its result (exit 0). The two operations that need the
    engine's inside are test hooks of the recording listener, passed by environment (documented in recording.py and in
    ui-contract.md): ``published_frames`` reads the listener's publish log of the run, ``inject_error_on_day`` makes the
    next runs of that scenario stop with an error on that day."""

    def __init__(self) -> None:
        self._dirs: list[Path] = []
        self._fail_on: dict[str, int] = {}

    def inject_error_on_day(self, id_: str, day: int) -> None:
        self._fail_on[id_] = day

    def run_scenario(self, id_: str) -> dict:
        out = Path(tempfile.mkdtemp(prefix=f"scenario-run-{id_}-"))
        self._dirs.append(out)
        out = out / "run"   # the runner replaces its out folder: the publish log lives beside it, not in it
        log = out.parent / "published.jsonl"
        env = run_environment(os.environ, log, self._fail_on.get(id_))
        proc = subprocess.run([engine_python(), str(RUN_SCRIPT), "--id", id_, "--out", str(out), "--no-tests"],
                              capture_output=True, text=True, timeout=RUN_TIMEOUT, check=False, env=env)
        run = {"id": id_, "result": out / "result.json", "recording": out / f"{id_}.recording.json", "published": log}
        if not run["result"].is_file():
            tail = (proc.stdout + proc.stderr)[-800:]
            raise RuntimeError(f"no result of {id_} (run_scenario exit {proc.returncode}): {tail}")
        if id_ not in self._fail_on and not run["recording"].is_file():
            raise RuntimeError(f"no recording of {id_} (run_scenario exit {proc.returncode}): {(proc.stdout + proc.stderr)[-800:]}")
        return run

    def run_result(self, run: dict) -> dict:
        return _read_json(run["result"])

    def recorded_frames(self, run: dict) -> list[dict]:
        return [_shown(f) for f in recording_frames(run["recording"])]

    def frame_shape(self, run: dict) -> list[list[str]]:
        return [sorted(f) for f in recording_frames(run["recording"])]

    def published_frames(self, run: dict) -> list[dict]:
        return read_published(run["published"])

    def close(self) -> None:
        for d in self._dirs:
            shutil.rmtree(d, ignore_errors=True)
        self._dirs = []

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 - interpreter shutdown: nothing left to report to
            pass
