"""Tests for the scenario recorder plugin, the record_scenarios CLI and the catalogue's report and recording inputs.

The plugin is exercised in a subprocess over a synthetic test directory (fake tests L901-L904 that write their frames
into MAL_UI_RECORD), so the real live tests are never run.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parent
LIVE = TOOLS.parent / "tests" / "live"
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(LIVE))

import record_scenarios  # noqa: E402
from scenario_catalogue import build_catalogue, read_report  # noqa: E402
from scenario_recorder import compact_frames  # noqa: E402

SYNTHETIC = '''\
import json
import os

import pytest


def _append(day):
    frame = {
        "state": "running", "day": day, "days_total": 3,
        "summary": {"day": day, "infected": 10 - day},
        "map": {"cells": [{"row": 0, "col": 0, "count": day}]},
        "history": [{"day": d, "infected": 10 - d} for d in range(1, day)],
    }
    with open(os.environ["MAL_UI_RECORD"], "a", encoding="utf-8") as f:
        f.write(json.dumps(frame) + "\\n")


def test_L901_x():
    """L901: a passing scenario
    Given a passing scenario
    When it runs
    Then it passes
    """
    for day in (1, 2, 3):
        _append(day)


def test_L902_y():
    """L902: a failing scenario
    Given a failing scenario
    When it runs
    Then it fails
    """
    _append(1)
    _append(2)
    assert 1 == 2, "the cell is wrong"


@pytest.mark.parametrize("case", [1, 2])
def test_L903_cases(case):
    """L903: two cases in one recording
    Given two cases
    When each runs
    Then both pass
    """
    _append(case)


@pytest.mark.parametrize("case", [1, 2])
def test_L904_partial(case):
    """L904: one failing case fails the scenario
    Given two cases
    When each runs
    Then both pass
    """
    _append(case)
    assert case == 1, "case two fails"


def test_plain():
    assert "MAL_UI_RECORD" not in os.environ
'''


@pytest.fixture
def synthetic(tmp_path):
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tests / "test_synthetic.py").write_text(SYNTHETIC, encoding="utf-8")
    return tests


def run_recorder(tests: Path, out: Path, *extra: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in ("MAL_UI_RECORD", "MAL_UI_SCENARIOS_OUT")}
    env["PYTHONPATH"] = str(LIVE)
    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-p", "scenario_recorder",
           f"--scenarios-out={out}", "-q", "-c", str(tests / "pytest.ini"), "--rootdir", str(tests), *extra,
           str(tests)]
    return subprocess.run(cmd, cwd=tests.parent, env=env, capture_output=True, text=True, check=False)


def load_report(out: Path) -> dict:
    return json.loads((out / "report.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# The plugin: report and recordings
# --------------------------------------------------------------------------

def test_plugin_writes_report_and_recordings(synthetic, tmp_path):
    out = tmp_path / "out"
    proc = run_recorder(synthetic, out)
    assert proc.returncode == 1, proc.stdout + proc.stderr  # L902 and L904 fail

    results = load_report(out)["results"]
    assert set(results) == {"L901", "L902", "L903", "L904"}  # plain tests are not scenarios
    assert results["L901"]["status"] == "passed"
    assert results["L901"]["reason"] is None
    assert isinstance(results["L901"]["duration_s"], float)
    assert results["L902"]["status"] == "failed"
    assert "the cell is wrong" in results["L902"]["reason"]
    assert results["L903"]["status"] == "passed"  # both cases pass
    assert results["L904"]["status"] == "failed"  # one failing case fails the id
    assert "case two fails" in results["L904"]["reason"]

    recordings = sorted(p.name for p in (out / "recordings").iterdir())
    assert recordings == ["L901.json", "L902.json", "L903.json", "L904.json"]


def test_report_merge_keeps_ids_not_run_now(synthetic, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "report.json").write_text(json.dumps({
        "generated": "2000-01-01T00:00:00+00:00",
        "results": {"L902": {"status": "passed", "reason": None}, "L777": {"status": "failed", "reason": "old"}},
    }), encoding="utf-8")

    proc = run_recorder(synthetic, out, "-k", "test_L901_")
    assert proc.returncode == 0, proc.stdout + proc.stderr

    report = load_report(out)
    assert report["generated"] != "2000-01-01T00:00:00+00:00"
    assert report["results"]["L901"]["status"] == "passed"           # run now: replaced
    assert report["results"]["L902"] == {"status": "passed", "reason": None}  # not run now: kept
    assert report["results"]["L777"] == {"status": "failed", "reason": "old"}  # unknown id: kept


def test_cases_of_one_id_append_to_one_recording(synthetic, tmp_path):
    out = tmp_path / "out"
    run_recorder(synthetic, out, "-k", "test_L903_")
    frames = json.loads((out / "recordings" / "L903.json").read_text(encoding="utf-8"))["frames"]
    assert len(frames) == 2  # one frame from each case


def test_no_scenario_ran_writes_nothing(synthetic, tmp_path):
    out = tmp_path / "out"
    proc = run_recorder(synthetic, out, "-k", "test_plain")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not out.exists()


# --------------------------------------------------------------------------
# The compact recording follows the rules of replay.ts
# --------------------------------------------------------------------------

def _validate_compact(recording: dict) -> list[dict]:
    """Checks what replay.ts parseRecording and expandRecording require; returns the expanded frames."""
    assert recording["version"] == 1
    assert isinstance(recording["id"], str)
    frames = recording["frames"]
    assert frames
    last = frames[-1]
    assert "history" in last and isinstance(last["history"], list)  # the last frame carries the full history
    expanded = []
    for i, frame in enumerate(frames):
        for key in ("state", "day", "days_total", "summary"):
            assert key in frame, (i, key)
        assert isinstance(frame["map"]["cells"], list)
        if "history" in frame:
            history = frame["history"]
        else:
            n = frame["history_len"]
            assert isinstance(n, int) and 0 <= n <= len(last["history"]), (i, n)
            history = last["history"][:n]
        expanded.append({**frame, "history": history})
    return expanded


def test_compact_recording_is_valid_per_replay_rules(synthetic, tmp_path):
    out = tmp_path / "out"
    run_recorder(synthetic, out, "-k", "test_L901_")
    recording = json.loads((out / "recordings" / "L901.json").read_text(encoding="utf-8"))

    assert recording["id"] == "L901"
    assert recording["result"] == {"status": "passed", "reason": None}
    assert "history" not in recording["frames"][0] and recording["frames"][0]["history_len"] == 0
    assert recording["frames"][1]["history_len"] == 1
    assert "history" in recording["frames"][-1]

    expanded = _validate_compact(recording)
    assert [len(f["history"]) for f in expanded] == [0, 1, 2]  # the prefixes of the full history
    assert [f["day"] for f in expanded] == [1, 2, 3]


def test_compact_frames_keeps_a_history_that_is_not_a_prefix():
    frames = [
        {"state": "running", "day": 1, "days_total": 3, "summary": {}, "map": {"cells": []},
         "history": [{"day": 9}]},
        {"state": "running", "day": 2, "days_total": 3, "summary": {}, "map": {"cells": []},
         "history": [{"day": 1}]},
    ]
    compacted = compact_frames(frames)
    assert compacted[0]["history"] == [{"day": 9}]  # not a prefix: kept in full, which replay.ts also accepts
    assert "history_len" not in compacted[0]


# --------------------------------------------------------------------------
# The catalogue: the report is its status source; has_recording tells the recordings apart
# --------------------------------------------------------------------------

def test_catalogue_uses_report_and_has_recording(synthetic, tmp_path):
    out = tmp_path / "out"
    run_recorder(synthetic, out)
    entries = {e["id"]: e for e in build_catalogue(
        [synthetic], report=out / "report.json", recordings=out / "recordings")}

    assert entries["L901"]["status"] == "passed" and entries["L901"]["has_recording"] is True
    assert entries["L902"]["status"] == "failed" and "the cell is wrong" in entries["L902"]["reason"]
    assert entries["L904"]["status"] == "failed"

    without = {e["id"]: e for e in build_catalogue([synthetic])}
    assert all(e["status"] == "not run" and e["has_recording"] is False for e in without.values())


def test_catalogue_report_wins_and_falls_back_to_green(synthetic, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "report.json").write_text(json.dumps({"results": {"L901": {"status": "failed", "reason": "r"}}}),
                                     encoding="utf-8")
    green = tmp_path / "green.txt"
    green.write_text("L902 L901\n", encoding="utf-8")
    entries = {e["id"]: e for e in build_catalogue([synthetic], green=green, report=out / "report.json")}
    assert entries["L901"]["status"] == "failed" and entries["L901"]["reason"] == "r"  # the report wins
    assert entries["L902"]["status"] == "passed"  # not in the report: green.txt


def test_read_report_absent_is_empty(tmp_path):
    assert read_report(tmp_path / "missing.json") == {}


# --------------------------------------------------------------------------
# The CLI
# --------------------------------------------------------------------------

def test_ids_to_expression_matches_exact_ids():
    assert record_scenarios.ids_to_expression("L56,DA1") == "test_L56_ or test_DA1_"
    for bad in ("X1", "L", "L5 6", ""):
        with pytest.raises(ValueError):
            record_scenarios.ids_to_expression(bad)


def test_cli_runs_selected_ids_and_regenerates_catalogue(synthetic, tmp_path, monkeypatch):
    monkeypatch.setattr(record_scenarios, "TESTS", synthetic)
    green = tmp_path / "green.txt"
    green.write_text("L1\n", encoding="utf-8")
    monkeypatch.setattr(record_scenarios, "GREEN", green)
    out = tmp_path / "out"

    rc = record_scenarios.main(["--ids", "L901,L902", "--out", str(out)])
    assert rc == 1  # L902 fails
    assert set(load_report(out)["results"]) == {"L901", "L902"}

    catalogue = json.loads((out / "catalogue.json").read_text(encoding="utf-8"))
    by_id = {e["id"]: e for e in catalogue}
    assert by_id["L901"]["status"] == "passed" and by_id["L901"]["has_recording"] is True
    assert by_id["L902"]["status"] == "failed"
    assert by_id["L903"]["status"] == "not run" and by_id["L903"]["has_recording"] is False
    assert (out / "catalogue.json").read_text(encoding="utf-8").endswith("}\n]\n")  # indent 1, sorted, final newline


def test_cli_no_run_seeds_report_from_green(tmp_path, monkeypatch):
    green = tmp_path / "green.txt"
    green.write_text("L1 L2\nDA1\n", encoding="utf-8")
    monkeypatch.setattr(record_scenarios, "GREEN", green)
    out = tmp_path / "out"

    assert record_scenarios.main(["--no-run", "--out", str(out)]) == 0
    results = load_report(out)["results"]
    assert results == {"L1": {"status": "passed", "reason": None}, "L2": {"status": "passed", "reason": None}}

    catalogue = {e["id"]: e for e in json.loads((out / "catalogue.json").read_text(encoding="utf-8"))}
    assert catalogue["L1"]["status"] == "passed"
    assert catalogue["L56"]["status"] == "not run"
    assert all(e["has_recording"] is False for e in catalogue.values())


def test_cli_no_run_rejects_selection(capsys):
    with pytest.raises(SystemExit):
        record_scenarios.main(["--no-run", "--ids", "L1"])


def test_merge_folds_reports_and_recordings_of_partial_runs(tmp_path):
    for name, sid, status in (("a", "L1", "passed"), ("b", "L2", "failed")):
        part = tmp_path / name
        (part / "recordings").mkdir(parents=True)
        (part / "recordings" / f"{sid}.json").write_text("{}", encoding="utf-8")
        (part / "report.json").write_text(
            json.dumps({"results": {sid: {"status": status, "reason": None}}}), encoding="utf-8")
    out = tmp_path / "out"
    assert record_scenarios.main(["--merge", str(tmp_path / "a"), str(tmp_path / "b"), "--out", str(out)]) == 0
    results = json.loads((out / "report.json").read_text(encoding="utf-8"))["results"]
    assert {k: v["status"] for k, v in results.items()} == {"L1": "passed", "L2": "failed"}
    assert sorted(p.name for p in (out / "recordings").iterdir()) == ["L1.json", "L2.json"]
    catalogue = {e["id"]: e for e in json.loads((out / "catalogue.json").read_text(encoding="utf-8"))}
    assert catalogue["L1"]["has_recording"] is True and catalogue["L1"]["status"] == "passed"


def test_merge_rejects_selection(capsys):
    with pytest.raises(SystemExit):
        record_scenarios.main(["--merge", "x", "--ids", "L1"])
