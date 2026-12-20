# SPDX-License-Identifier: MIT
"""Layer 3 of the Scenarios tab (plan mal-ui-escenarios, section 4): the real catalogue and replay drivers.

* ``CatalogDriver`` calls the catalogue extractor ``mal-ui/tools/scenario_catalogue.py`` (loaded by path, never
  copied). The run record of a test run is handed to the extractor as a junit report, so the status comes from the
  same code path as a real pytest run. Only the L and DA scenarios are catalogued: the plan's scope (section 1).
* ``ReplayDriver`` drives ``mal-ui/frontend/tools/replay_rpc.ts`` (JSON lines to node) over the playback model
  ``frontend/src/replay.ts``. Steps are 1-based, as in dsl_scenarios.py.

Operations that are not implemented here are not on these classes: ``drivers_scenarios.wire_real_catalog_replay``
keeps the empty SUT for them, so they still fail with "empty SUT".
"""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path
from xml.sax.saxutils import escape

REPO = Path(__file__).resolve().parents[3]
TOOLS = REPO / "mal-ui" / "tools"
FRONTEND = REPO / "mal-ui" / "frontend"
LIVE_TESTS = REPO / "mal-ui" / "tests" / "live"

PLAN_ID = re.compile(r"^(L|DA)\d+$")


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
