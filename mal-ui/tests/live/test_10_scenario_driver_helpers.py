# SPDX-License-Identifier: MIT
"""Unit tests of the pure helpers of the Scenarios tab drivers (real_scenarios.py, real_scenarios_app.py). They run on the host,
without the engine, the window or Docker: they are not acceptance tests of the tab (those are test_09_scenarios.py)."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import real_scenarios as rs
import real_scenarios_app as app

STUB_RUNNER = '''
import json, os, sys
print(json.dumps({"args": sys.argv[1:], "fail_on_day": os.environ.get("MAL_RECORDING_FAIL_ON_DAY")}))
'''


# --- the run driver's helpers ------------------------------------------------------------------------------------------

def test_run_environment_adds_only_the_hooks_asked_for(tmp_path):
    env = rs.run_environment({"A": "1"}, tmp_path / "log", 3)
    assert env == {"A": "1", rs.PUBLISH_LOG_ENV: str(tmp_path / "log"), rs.FAIL_ON_DAY_ENV: "3"}
    assert rs.run_environment({"A": "1"}, None, None) == {"A": "1"}


def test_run_environment_drops_a_hook_left_in_the_base(tmp_path):
    base = {rs.FAIL_ON_DAY_ENV: "9", rs.PUBLISH_LOG_ENV: "/x", "A": "1"}
    assert rs.run_environment(base, None, None) == {"A": "1"}


def test_read_published_reads_one_frame_per_line_and_none_without_a_log(tmp_path):
    log = tmp_path / "published.jsonl"
    assert rs.read_published(log) == []
    log.write_text('{"day":0,"summary":{},"map":{}}\n\n{"day":1,"summary":{},"map":{}}\n')
    assert [f["day"] for f in rs.read_published(log)] == [0, 1]


def test_recording_frames_of_a_missing_file_is_empty(tmp_path):
    assert rs.recording_frames(tmp_path / "none.json") == []
    (tmp_path / "r.json").write_text(json.dumps({"frames": [{"day": 0}]}))
    assert rs.recording_frames(tmp_path / "r.json") == [{"day": 0}]


def test_run_driver_inject_error_is_remembered_per_scenario():
    driver = rs.RunDriver()
    driver.inject_error_on_day("E05", 3)
    assert driver._fail_on == {"E05": 3}


# --- the application driver's helpers -----------------------------------------------------------------------------------

def _workspace(tmp_path) -> Path:
    stub = tmp_path / "stub_runner.py"
    stub.write_text(STUB_RUNNER)
    venv = tmp_path / "venv"
    venv.mkdir()
    return app.make_scenario_workspace(tmp_path / "ws", venv, real_runner=stub)


def _launch(ws: Path, *args: str) -> dict:
    runner = ws / "mal-ui" / "tools" / "run_scenario.py"
    out = subprocess.run([sys.executable, str(runner), *args], capture_output=True, text=True, check=True,
                         env={k: v for k, v in os.environ.items() if k != "MAL_RECORDING_FAIL_ON_DAY"}).stdout
    return json.loads(out)


def test_the_workspace_has_the_environment_and_the_runner_the_application_looks_for(tmp_path):
    ws = _workspace(tmp_path)
    assert (ws / ".venv").is_symlink()
    assert (ws / "mal-ui" / "tools" / "run_scenario.py").is_file()


def test_the_wrapper_runs_the_real_runner_without_the_tests(tmp_path):
    ws = _workspace(tmp_path)
    seen = _launch(ws, "--id", "E05", "--out", "x")
    assert seen == {"args": ["--id", "E05", "--out", "x", "--no-tests"], "fail_on_day": None}


def test_the_wrapper_fails_only_the_next_run_of_the_asked_scenario(tmp_path):
    ws = _workspace(tmp_path)
    app.ask_next_run_to_fail(ws, "E05")
    assert _launch(ws, "--id", "E06")["fail_on_day"] is None      # another scenario: the request stays
    assert (ws / app.FAIL_FLAG).is_file()
    assert _launch(ws, "--id", "E05")["fail_on_day"] == str(app.FAIL_DAY)
    assert not (ws / app.FAIL_FLAG).exists()                       # one run only
    assert _launch(ws, "--id", "E05")["fail_on_day"] is None


def test_a_stored_run_is_what_the_application_keeps(tmp_path):
    app.write_stored_run(tmp_path, "E05", frames=4)
    assert app.read_result(tmp_path, "E05")["status"] == "passed"
    assert app.recording_frame_count(tmp_path, "E05") == 4
    assert app.read_result(tmp_path, "E06") is None and app.recording_frame_count(tmp_path, "E06") == 0
    assert set(app.all_results(tmp_path)) == {"E05"}
    assert len(app.kept_runs(tmp_path, "E05")) == 1


def test_an_older_recording_that_stayed_is_seen_as_a_kept_run(tmp_path):
    app.write_stored_run(tmp_path, "E05")
    (tmp_path / "E05" / "old" ).mkdir()
    (tmp_path / "E05" / "old" / "E05.recording.json").write_text("{}")
    assert len(app.kept_runs(tmp_path, "E05")) == 2


def test_parse_step():
    assert app.parse_step("step 3 of 6") == (3, 6)
    assert app.parse_step("Running…") is None and app.parse_step("") is None


@pytest.mark.skipif(shutil.which("node") is None or not rs.REPLAY_RPC.is_file(), reason="needs node and the replay bridge")
def test_the_stored_recording_is_one_the_viewer_can_play(tmp_path):
    app.write_stored_run(tmp_path, "E05", frames=app.STORED_FRAMES)
    replay = rs.ReplayDriver()
    try:
        replay.load_run({"recording": tmp_path / "E05" / "E05.recording.json"})
        assert replay.recording_length() == app.STORED_FRAMES
    finally:
        replay.close()
