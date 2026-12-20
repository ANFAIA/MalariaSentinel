# SPDX-License-Identifier: MIT
"""Layer 3 of the Scenarios tab (plan mal-ui-escenarios, section 4): the real catalogue and replay drivers.

* ``CatalogDriver`` calls the catalogue extractor ``mal-ui/tools/scenario_catalogue.py`` (loaded by path, never
  copied). The run record of a test run is handed to the extractor as a junit report, so the status comes from the
  same code path as a real pytest run. Only the L and DA scenarios are catalogued: the plan's scope (section 1).
* ``ReplayDriver`` drives ``mal-ui/frontend/tools/replay_rpc.ts`` (JSON lines to node) over the playback model
  ``frontend/src/replay.ts``. Steps are 1-based, as in dsl_scenarios.py.
* ``ScreenDriver`` drives ``mal-ui/frontend/tools/screen_rpc.ts`` (JSON lines to node) over the Scenarios tab
  ``frontend/src/scenarios-screen.ts``, mounted in linkedom. Its catalogue is the catalogue driver's, and the recording
  of the scenario it opens is loaded into the replay driver, so the playback steps the recording the viewer shows.

* ``RecordDriver`` (the runner and recorder, ``[record]``) runs ``mal-ui/tools/record_scenarios.py --ids <id>`` in a
  subprocess with this interpreter, and reads the recording it wrote. It is wired only where the application can run
  (``record_available``): in the container, or with ``MAL_UI_RECORD_SCENARIOS=1``.

Operations that are not implemented here are not on these classes: ``drivers_scenarios.wire_real_catalog_replay``
keeps the empty SUT for them, so they still fail with "empty SUT".
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from xml.sax.saxutils import escape

REPO = Path(__file__).resolve().parents[3]
TOOLS = REPO / "mal-ui" / "tools"
FRONTEND = REPO / "mal-ui" / "frontend"
LIVE_TESTS = REPO / "mal-ui" / "tests" / "live"
SCREEN_RPC = FRONTEND / "tools" / "screen_rpc.ts"
RECORD_SCRIPT = TOOLS / "record_scenarios.py"
CONTAINER_LIVE_TESTS = Path("/work/mal-ui/tests/live")  # where mal-ui/docker/run.sh mounts the worktree

PLAN_ID = re.compile(r"^(L|DA)\d+$")
# the steps of the synthetic recording of a scenario that has one (the DA scenarios are data jobs: no recording, plan 1)
RECORDING_STEPS = 5
RPC_TIMEOUT = 60  # seconds: a bounded wait for each answer of node
RECORD_TIMEOUT = 1800  # seconds: a bounded wait for one run of a scenario in the application (V17, V18)
RUN_ID = re.compile(r"^L\d+$")  # the scenarios the recorder runs (record_scenarios.py --ids takes L<n> or DA<n>)
RAW_ENV = "MAL_UI_SCENARIOS_RAW"  # read by scenario_recorder.py: where the raw lines of each recording are copied


def _extractor():
    """The catalogue extractor, loaded from its file (mal-ui/tools is not a package)."""
    spec = importlib.util.spec_from_file_location("scenario_catalogue", TOOLS / "scenario_catalogue.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _junit_of_record(record: dict | None, path: Path) -> None:
    """Writes the run record as a junit report: a passed case, a failed case with its reason; absent means not run."""
    if record is None:
        cases = []
    else:
        cases = [f'<testcase classname="live" name="test_{i}_run"/>' for i in record["passed"]]
        cases += [f'<testcase classname="live" name="test_{i}_run"><failure message="{escape(reason)}">'
                  f"{escape(reason)}</failure></testcase>" for i, reason in record["failed"].items()]
    path.write_text('<?xml version="1.0"?><testsuite name="run">' + "".join(cases) + "</testsuite>", encoding="utf-8")


class CatalogDriver:
    """``use_test_files``, ``build``, ``ids`` and ``entry`` over the static extractor."""

    def __init__(self) -> None:
        self._dirs: list[Path] = [LIVE_TESTS]  # the default: the live tests of the plans (a scenario may not set it)
        self._entries: dict[str, dict] = {}

    def use_test_files(self, dirs) -> None:
        self._dirs = [Path(d) if Path(d).is_absolute() else REPO / d for d in dirs]

    def build(self, record) -> None:
        extractor = _extractor()
        with tempfile.TemporaryDirectory() as tmp:
            junit = None
            if record is not None:
                junit = Path(tmp) / "run.xml"
                _junit_of_record(record, junit)
            built = extractor.build_catalogue(self._dirs, junit=junit)
        self._entries = {}
        for raw in built:
            if not PLAN_ID.match(raw["id"]):
                continue  # the viewer's own scenarios (V) are not catalogued
            self._entries[raw["id"]] = _shape(raw)

    def ids(self) -> list[str]:
        return list(self._entries)

    def entry(self, id_: str) -> dict | None:
        return self._entries.get(id_)


def _shape(raw: dict) -> dict:
    """The extractor's entry in the DSL's contract: text is the lines after `ID: title`, steps are (keyword, text)."""
    lines = raw["text"].splitlines()
    return {
        "id": raw["id"],
        "title": raw["title"],
        "description": raw["description"],
        "text": "\n".join(lines[1:]),
        "steps": [(s["kind"], s["text"]) for s in raw["steps"]],
        "status": raw["status"],
        "reason": raw["reason"],
    }


class ReplayDriver:
    """The playback of a synthetic recording, through a long-lived ``node`` process started on first use."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None

    def _call(self, op: str, *args):
        if self._proc is None:
            self._proc = subprocess.Popen(
                ["node", str(FRONTEND / "tools" / "replay_rpc.ts")], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, text=True, cwd=FRONTEND)
        assert self._proc.stdin is not None and self._proc.stdout is not None
        self._proc.stdin.write(json.dumps({"op": op, "args": list(args)}) + "\n")
        self._proc.stdin.flush()
        line = self._proc.stdout.readline()
        if not line:
            raise RuntimeError(f"replay driver: node exited during {op}")
        reply = json.loads(line)
        if not reply["ok"]:
            raise RuntimeError(f"replay failed on {op}: {reply['error']}")
        return reply["result"]

    def load_recording(self, steps: int) -> None:
        self._call("load_recording", steps)

    def load_run(self, run: dict) -> None:
        """The recording file of a run made by RecordDriver.run_scenario, positioned at step 1 and stopped."""
        self._call("load_file", str(run["recording"]))

    def recording_length(self) -> int:
        return self._call("recording_length")

    def seek(self, step: int) -> None:
        self._call("seek", step)

    def seek_last(self) -> None:
        self._call("seek_last")

    def shown_step(self) -> int:
        return self._call("shown_step")

    def shown_log(self) -> list[int]:
        return self._call("shown_log")

    def play(self) -> None:
        self._call("play")

    def pause(self) -> None:
        self._call("pause")

    def play_until(self, step: int) -> None:
        self._call("play_until", step)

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

    def controls_offered(self) -> set[str]:
        return set(self._call("controls_offered"))

    def view_snapshot(self) -> dict:
        return self._call("view_snapshot")

    def close(self) -> None:
        if self._proc is not None:
            if self._proc.stdin is not None:
                self._proc.stdin.close()
            self._proc.wait(timeout=10)
            self._proc = None

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 - interpreter shutdown: nothing left to report to
            pass


def in_container() -> bool:
    """True inside the container of mal-ui/docker/run.sh: the worktree is mounted at /work and run-scenarios.sh has
    set MAL_UI_APP_BIN (the same signal real_ui.available() uses for the [UI] driver)."""
    return CONTAINER_LIVE_TESTS.is_dir() and bool(os.environ.get("MAL_UI_APP_BIN"))


def record_available() -> bool:
    """The runner can run a scenario here: inside the container, or where MAL_UI_RECORD_SCENARIOS=1 says so."""
    return os.environ.get("MAL_UI_RECORD_SCENARIOS") == "1" or in_container()


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _shown(frame: dict) -> dict:
    """What the viewer shows of one state: the day, the summary and the map."""
    return {"day": frame["day"], "summary": frame["summary"], "map": frame["map"]}


def check_states(frames: list[dict]) -> None:
    """The oracle of the emitted sequence (the application's own publishes, before compaction): the run starts idle at
    day 0, its days never go back, days_total is the same in every state, and every map holds one cell for each
    (row, col) of its grid. Raises AssertionError naming what is wrong."""
    assert frames, "the application published no state"
    first = frames[0]
    assert first.get("state") == "idle" and first.get("day") == 0, (
        f"the first published state is {first.get('state')!r} at day {first.get('day')!r}, expected idle at day 0")
    days = [f["day"] for f in frames]
    assert all(a <= b for a, b in zip(days, days[1:])), f"the published days go back: {days}"
    totals = {f.get("days_total") for f in frames}
    assert len(totals) == 1, f"days_total changes during the run: {sorted(totals, key=str)}"
    for n, f in enumerate(frames, start=1):
        m = f["map"]
        grid = {(r, c) for r in range(m["rows"]) for c in range(m["cols"])}
        cells = {(c["row"], c["col"]) for c in m["cells"]}
        assert len(m["cells"]) == len(grid) and cells == grid, (
            f"state {n} (day {f['day']}): the map has {len(m['cells'])} cells for a {m['rows']}x{m['cols']} grid")


class RecordDriver:
    """``run_scenario``, ``published_states`` and ``recorded_steps`` over the recorder: ``run_scenario`` runs
    ``mal-ui/tools/record_scenarios.py --ids <id>`` in a subprocess (this interpreter, so the container's venv), with
    ``MAL_UI_SCENARIOS_RAW`` set so the recorder also keeps the raw lines the application wrote.

    The oracle is the application's own sequence: ``published_states`` are the raw lines (what the app emitted), and
    ``recorded_steps`` are the frames of the recording. A scenario that fails in its test still records what it
    published (the recorder writes frames for every case), so the exit code of the run is not the criterion; the
    recording is."""

    def __init__(self) -> None:
        self._dirs: list[Path] = []

    def run_scenario(self, id_: str) -> dict:
        if not RUN_ID.match(id_):
            raise ValueError(f"the recorder runs L<n> scenarios, not {id_!r}")
        out = Path(tempfile.mkdtemp(prefix=f"scenario-run-{id_}-"))
        self._dirs.append(out)
        raw = out / "raw"
        env = dict(os.environ, **{RAW_ENV: str(raw)})
        proc = subprocess.run([sys.executable, str(RECORD_SCRIPT), "--ids", id_, "--out", str(out)],
                              env=env, capture_output=True, text=True, timeout=RECORD_TIMEOUT, check=False)
        run = {"id": id_, "recording": out / "recordings" / f"{id_}.json", "raw": raw / f"{id_}.jsonl"}
        if not (run["recording"].is_file() and run["raw"].is_file()):
            tail = (proc.stdout + proc.stderr)[-800:]
            raise RuntimeError(f"no recording of {id_} (record_scenarios exit {proc.returncode}): {tail}")
        check_states(_read_jsonl(run["raw"]))
        return run

    def published_states(self, run: dict) -> list[dict]:
        return [_shown(f) for f in _read_jsonl(run["raw"])]

    def recorded_steps(self, run: dict) -> list[dict]:
        payload = json.loads(run["recording"].read_text(encoding="utf-8"))
        return [_shown(f) for f in payload["frames"]]

    def close(self) -> None:
        for d in self._dirs:
            shutil.rmtree(d, ignore_errors=True)
        self._dirs = []

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 - interpreter shutdown: nothing left to report to
            pass


class ScreenDriver:
    """``open_tab``, ``type_search``, ``listed_ids``, ... over the Scenarios tab in node (``screen_rpc.ts``).

    The tab is built from the catalogue driver's entries. Before each operation the entries are handed to node again
    when they changed since the last hand-over (a rebuilt catalogue), so the tab always lists what the catalogue holds.
    ``choose`` also loads the recording of the scenario into the replay driver, so the playback steps the recording the
    viewer shows. A scenario without a recording (the DA ones) does not touch the replay: a fresh world starts with no
    recording loaded, and within one world the replay keeps the last recording chosen.
    """

    def __init__(self, catalog: CatalogDriver, replay: ReplayDriver) -> None:
        self._catalog, self._replay = catalog, replay
        self._proc: subprocess.Popen | None = None
        self._sent: str | None = None  # the catalogue last handed to node, as JSON

    def _call(self, op: str, *args):
        if self._proc is None:
            self._proc = subprocess.Popen(
                ["node", str(SCREEN_RPC)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=FRONTEND)
        assert self._proc.stdin is not None and self._proc.stdout is not None
        self._proc.stdin.write(json.dumps({"op": op, "args": list(args)}) + "\n")
        self._proc.stdin.flush()
        ready, _, _ = select.select([self._proc.stdout], [], [], RPC_TIMEOUT)
        if not ready:
            raise TimeoutError(f"screen driver: node did not answer {op} within {RPC_TIMEOUT} s")
        line = self._proc.stdout.readline()
        if not line:
            raise RuntimeError(f"screen driver: node exited during {op}")
        reply = json.loads(line)
        if not reply["ok"]:
            raise RuntimeError(f"screen failed on {op}: {reply['error']}")
        return reply["result"]

    def _entries(self) -> list[dict]:
        """The catalogue's entries in the screen's contract: steps as {kind, text}, and a recording flag."""
        out = []
        for id_ in self._catalog.ids():
            e = self._catalog.entry(id_)
            steps = [{"kind": kind, "text": text} for kind, text in e["steps"]]
            out.append({**e, "steps": steps, "has_recording": not id_.startswith("DA")})
        return out

    def _sync(self) -> None:
        """Hands the catalogue and the recording lengths to node when they changed (node mounts the tab on them)."""
        entries = self._entries()
        sent = json.dumps(entries, sort_keys=True)
        if sent == self._sent:
            return
        frames = {e["id"]: RECORDING_STEPS for e in entries if e["has_recording"]}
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
        if not id_.startswith("DA"):
            self._replay.load_recording(RECORDING_STEPS)

    def back_to_list(self) -> None:
        self._sync()
        self._call("back_to_list")

    def viewer_parts(self) -> set[str]:
        self._sync()
        return set(self._call("viewer_parts"))

    def viewer_read_only_report(self) -> dict[str, bool]:
        self._sync()
        return self._call("viewer_read_only_report")

    def viewer_step(self) -> int | None:
        self._sync()
        return self._call("viewer_step")

    def sidebar_sections(self) -> list[str]:
        self._sync()
        return self._call("sidebar_sections")

    def sidebar_info(self) -> dict:
        self._sync()
        info = self._call("sidebar_info")
        info["steps"] = [tuple(s) for s in info["steps"]]
        return info

    def close(self) -> None:
        if self._proc is not None:
            if self._proc.stdin is not None:
                self._proc.stdin.close()
            self._proc.wait(timeout=10)
            self._proc = None

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 - interpreter shutdown: nothing left to report to
            pass
