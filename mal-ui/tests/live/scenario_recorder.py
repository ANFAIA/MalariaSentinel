# SPDX-License-Identifier: MIT
"""Pytest plugin that records the application's run of each acceptance scenario.

Load it with ``-p scenario_recorder`` (the live directory on PYTHONPATH). It is a plugin, not a conftest, and it
changes no test. For every test whose name matches ``test_(L|DA)<n>_``:

- ``MAL_UI_RECORD`` is set to ``<tmp>/<ID>.jsonl`` while the test runs, so the application appends one JSON line per
  ``sim-update`` it publishes. The file is emptied when the first case of an id starts; the cases of one id append to it.
- the outcome of each case is collected from the report hooks. An id passes only if all its cases pass.

At session end the results are merged into ``<out>/report.json`` (only the ids that ran now are replaced; the others are
kept: decision D4 of docs/plans/in-process/mal-ui-escenarios.md). Each id that produced frames also gets
``<out>/recordings/<ID>.json``: a compact recording (version 1) in the form ``frontend/src/replay.ts`` reads. Every frame
but the last carries ``history_len``; the last frame carries the full ``history``.

Output directory: ``--scenarios-out``, else the environment variable ``MAL_UI_SCENARIOS_OUT``, else ``mal-ui/scenarios``.
When no scenario id ran, nothing is written.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

ID_PATTERN = re.compile(r"^test_((?:L|DA)\d+)_")
RECORD_ENV = "MAL_UI_RECORD"
OUT_ENV = "MAL_UI_SCENARIOS_OUT"
RAW_ENV = "MAL_UI_SCENARIOS_RAW"  # optional: a directory that receives <ID>.jsonl, the raw lines of each recording
DEFAULT_OUT = Path(__file__).resolve().parents[2] / "scenarios"
REASON_MAX = 300
_STASH_KEY = pytest.StashKey["_Recorder"]()


def pytest_addoption(parser):
    parser.addoption("--scenarios-out", default=None,
                     help="directory of report.json and recordings/ (default: $MAL_UI_SCENARIOS_OUT or mal-ui/scenarios)")


def pytest_configure(config):
    out = config.getoption("scenarios_out") or os.environ.get(OUT_ENV) or DEFAULT_OUT
    recorder = _Recorder(Path(out).resolve(), Path(tempfile.mkdtemp(prefix="mal-ui-record-")), os.environ.get(RECORD_ENV))
    config.stash[_STASH_KEY] = recorder
    config.pluginmanager.register(recorder, "scenario_recorder_collect")


# --------------------------------------------------------------------------
# Pure helpers
# --------------------------------------------------------------------------

def _message(report) -> str:
    """The failure message of a report, or the skip reason; truncated to REASON_MAX characters."""
    longrepr = report.longrepr
    if longrepr is None:
        text = "failed"
    elif isinstance(longrepr, tuple) and len(longrepr) == 3:  # skip: (path, lineno, "Skipped: reason")
        text = str(longrepr[2])
    else:
        crash = getattr(longrepr, "reprcrash", None)
        text = crash.message if crash is not None else str(longrepr)
    return text.strip()[:REASON_MAX] or "failed"


def compact_frames(frames: list[dict]) -> list[dict]:
    """The compact form of the frames, as ``compactRecording`` in replay.ts makes it.

    Every frame but the last drops its ``history`` for ``history_len`` when that history is a prefix of the last
    frame's history. A frame that is not such a prefix keeps its full history, which replay.ts also accepts.
    """
    if not frames:
        raise ValueError("a recording needs at least one frame")
    last = frames[-1]
    full = last.get("history")
    if not isinstance(full, list):
        raise ValueError("the last frame of a recording must carry its history")
    out: list[dict] = []
    for index, frame in enumerate(frames):
        history = frame.get("history")
        if index == len(frames) - 1 or not isinstance(history, list):
            out.append(frame)
            continue
        if len(history) <= len(full) and history == full[:len(history)]:
            out.append({**{k: v for k, v in frame.items() if k != "history"}, "history_len": len(history)})
        else:
            out.append(frame)
    return out


def _recording_text(sid: str, frames: list[dict], result: dict) -> str:
    payload = {"id": sid, "version": 1, "frames": compact_frames(frames), "result": result}
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"


# --------------------------------------------------------------------------
# The plugin object
# --------------------------------------------------------------------------

class _Recorder:
    def __init__(self, out: Path, tmp: Path, original_env: str | None):
        self.out = out
        self.tmp = tmp
        self.original_env = original_env
        self.started: set[str] = set()
        # id -> nodeid -> {"failed", "skipped", "passed", "reason", "duration"}
        self.cases: dict[str, dict[str, dict]] = {}

    # -- before each test: point the application at the recording of its scenario -----------

    def pytest_runtest_setup(self, item):
        match = ID_PATTERN.match(item.name)
        if match is None:
            os.environ.pop(RECORD_ENV, None)
            return
        sid = match.group(1)
        path = self.tmp / f"{sid}.jsonl"
        if sid not in self.started:
            self.started.add(sid)
            path.unlink(missing_ok=True)
        os.environ[RECORD_ENV] = str(path)

    # -- after each phase: collect the outcome of each case -----------------------------------

    def pytest_runtest_logreport(self, report):
        match = ID_PATTERN.match(report.nodeid.split("::")[-1])
        if match is None:
            return
        case = self.cases.setdefault(match.group(1), {}).setdefault(report.nodeid, {
            "failed": False, "skipped": False, "passed": False, "reason": None, "duration": 0.0,
        })
        case["duration"] += report.duration
        if report.failed:
            case["failed"] = True
            case["reason"] = case["reason"] or _message(report)
        elif report.skipped:
            case["skipped"] = True
            case["reason"] = case["reason"] or _message(report)
        elif report.when == "call" and report.passed:
            case["passed"] = True

    def _result(self, sid: str) -> dict:
        cases = list(self.cases[sid].values())
        duration = round(sum(c["duration"] for c in cases), 3)
        failed = next((c for c in cases if c["failed"]), None)
        if failed is not None:
            return {"status": "failed", "reason": failed["reason"], "duration_s": duration}
        if cases and all(c["passed"] for c in cases):
            return {"status": "passed", "reason": None, "duration_s": duration}
        skipped = next((c for c in cases if c["skipped"]), None)
        return {"status": "not run", "reason": skipped["reason"] if skipped else None, "duration_s": duration}

    # -- at the end: merge the report and write the recordings -------------------------------

    def pytest_sessionfinish(self, session):
        try:
            if self.cases:
                self._write()
        finally:
            if self.original_env is None:
                os.environ.pop(RECORD_ENV, None)
            else:
                os.environ[RECORD_ENV] = self.original_env
            shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self) -> None:
        results = {sid: self._result(sid) for sid in sorted(self.cases)}
        self.out.mkdir(parents=True, exist_ok=True)
        report_path = self.out / "report.json"
        merged: dict = {}
        if report_path.is_file():
            try:
                merged = json.loads(report_path.read_text(encoding="utf-8")).get("results", {})
            except (ValueError, AttributeError) as exc:
                print(f"scenario_recorder: {report_path} is unreadable ({exc}); starting an empty report",
                      file=sys.stderr)
                merged = {}
        merged.update(results)
        generated = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        payload = {"generated": generated, "results": dict(sorted(merged.items()))}
        report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                               encoding="utf-8")

        for sid, result in results.items():
            source = self.tmp / f"{sid}.jsonl"
            if not (source.is_file() and source.stat().st_size > 0):
                continue
            raw_dir = os.environ.get(RAW_ENV)
            if raw_dir:  # the lines as the application wrote them, before compaction (the record driver's oracle)
                Path(raw_dir).mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, Path(raw_dir) / f"{sid}.jsonl")
            frames = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line.strip()]
            recording = {"status": result["status"], "reason": result["reason"]}
            target = self.out / "recordings" / f"{sid}.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(_recording_text(sid, frames, recording), encoding="utf-8")
