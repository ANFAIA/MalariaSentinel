"""Tests of the scenario recording (``scenarios/recording.py``) and of the listener hook of the harness.

The tests (a) to (g) run on any platform with a fake engine. Test (h) runs E00 on the engine and is skipped
when the compiled ``mal_abm_state`` module or the synthetic AOI is not available.
"""

from __future__ import annotations

import json

import pytest
from scenarios import harness as h
from scenarios import recording as rec


def _engine_available() -> bool:
    try:
        from mal_core.abm.state_module import import_state_module

        import_state_module()
    except ImportError:
        return False
    return (h.DATA_ROOT / h.AOI_SLUG / "manifest.json").exists()


class FakeEngine:
    """The readers and run methods the harness and the listener use, with a 2x2 territory of one adult cell."""

    def __init__(self, *, days: int = 3, fail_at: int | None = None, summary_error: Exception | None = None) -> None:
        self.days = days
        self.fail_at = fail_at
        self.summary_error = summary_error
        self.day = 0
        self.broken = False
        self.calls: list[object] = []

    def grid_shape(self) -> list[int]:
        return [2, 2]

    def read_density_grid(self) -> list[list[int]]:
        return [[0, 1, 5]]

    def read_summary(self) -> dict:
        if self.summary_error is not None:
            raise self.summary_error
        return {"day": self.day, "females": 10 * self.day, "males": 0, "infectious": 0}

    def read_cell_layers(self, humans: bool = True) -> dict:
        return {"pools": [[0, 0, 1, 1, 0]], "humans": None if not humans else []}

    def run_until(self, day: int) -> None:
        self.calls.append(("run_until", day))
        if self.fail_at is not None and day == self.fail_at:
            self.broken = True
            raise RuntimeError(f"ENGINE_FAILED: day {day}")
        self.day = day

    def write_outputs(self) -> None:
        self.calls.append("write_outputs")

    def is_broken(self) -> bool:
        return self.broken

    def broken_day(self) -> int:
        return self.fail_at if self.broken else 0


@pytest.fixture
def patched(monkeypatch):
    """Routes ``_run_handle`` to a FakeEngine: no module, and the flags are passed through unchanged."""
    import mal_core.abm.state_module as sm
    import mal_core.abm.wrapper as wr

    box: dict = {}

    def install(engine: FakeEngine) -> FakeEngine:
        box["engine"] = engine
        monkeypatch.setattr(sm, "import_state_module", lambda: object())
        monkeypatch.setattr(sm, "create_engine_cli_with_cause", lambda module, config, **kw: box["engine"])
        monkeypatch.setattr(wr, "clean_flags", lambda flags: dict(flags))
        return engine

    return install


def _listener(tmp_path, days_total: int = 3) -> rec.RecordingListener:
    return rec.RecordingListener("TEST", tmp_path / "out" / "rec.json", cell_m=1000.0,
                                 days_total=days_total, humans=False)


def test_build_map_fills_every_cell_row_major():
    cells_map = rec.build_map([2, 2], [[0, 1, 5]], 1000.0)
    assert cells_map["rows"] == 2 and cells_map["cols"] == 2 and cells_map["cell_m"] == 1000.0
    assert [(c["row"], c["col"]) for c in cells_map["cells"]] == [(0, 0), (0, 1), (1, 0), (1, 1)]
    assert [c["adults"] for c in cells_map["cells"]] == [0, 5, 0, 0]


def test_build_frame_key_order_and_optional_failure_fields():
    frame = rec.build_frame(state="paused", day=1, days_total=3, summary={"day": 1}, history=[],
                            map={"rows": 1, "cols": 1, "cells": [], "cell_m": 1.0})
    assert list(frame) == ["state", "day", "days_total", "summary", "history", "map",
                           "individuals", "detail", "layers"]
    assert frame["individuals"] is None and frame["detail"] is None and frame["layers"] is None
    assert "failed_day" not in frame and "reason" not in frame

    failed = rec.build_frame(state="failed", day=1, days_total=3, summary=None, history=[], map={},
                             failed_day=2, reason="boom")
    assert failed["failed_day"] == 2 and failed["reason"] == "boom"
    assert list(failed)[-2:] == ["failed_day", "reason"]


def test_listener_writes_compact_recording_over_three_days(patched, tmp_path):
    patched(FakeEngine(days=3))
    listener = _listener(tmp_path)
    h._run_handle({"days": 3}, None, listener=listener)

    assert listener.error is None
    written = json.loads((tmp_path / "out" / "rec.json").read_text())
    assert written["id"] == "TEST" and written["version"] == 1
    frames = written["frames"]
    assert [f["state"] for f in frames] == ["idle", "paused", "paused", "finished"]
    assert [f["day"] for f in frames] == [0, 1, 2, 3]
    assert [f.get("history_len") for f in frames[:3]] == [0, 1, 2]
    assert all("history" not in f for f in frames[:3])
    assert len(frames[3]["history"]) == 3
    assert frames[3]["history"][-1]["day"] == 3


def test_listener_records_failure_and_error_still_propagates(patched, tmp_path):
    patched(FakeEngine(days=3, fail_at=2))
    listener = _listener(tmp_path)
    with pytest.raises(RuntimeError, match="ENGINE_FAILED"):
        h._run_handle({"days": 3}, None, listener=listener)

    frames = json.loads((tmp_path / "out" / "rec.json").read_text())["frames"]
    last = frames[-1]
    assert last["state"] == "failed"
    assert last["failed_day"] == 2
    assert "ENGINE_FAILED" in last["reason"]
    assert last["day"] == 1                        # the last completed day, as the page keeps it
    assert len(last["history"]) == 1               # the summary of day 1 is the last good one
    assert last["summary"]["day"] == 1


def test_a_listener_error_does_not_stop_the_run(patched, tmp_path):
    engine = patched(FakeEngine(days=3, summary_error=ValueError("boom")))
    listener = _listener(tmp_path)
    h._run_handle({"days": 3}, None, listener=listener)   # no exception

    assert listener.error is not None and "boom" in listener.error
    assert engine.calls[-1] == "write_outputs"             # the run went to its end
    assert ("run_until", 3) in engine.calls
    assert listener.on_end() is None
    assert not (tmp_path / "out" / "rec.json").exists()     # nothing written once the error is set


def test_hook_fail_on_day_stops_the_run_with_the_frames_before_it(patched, tmp_path, monkeypatch):
    monkeypatch.setenv(rec.FAIL_ON_DAY_ENV, "3")
    patched(FakeEngine(days=5))
    listener = _listener(tmp_path, days_total=5)
    with pytest.raises(RuntimeError, match="injected failure on day 3"):
        h._run_handle({"days": 5}, None, listener=listener)

    frames = json.loads((tmp_path / "out" / "rec.json").read_text())["frames"]
    assert [f["day"] for f in frames] == [0, 1, 2, 2]
    assert frames[-1]["state"] == "failed" and frames[-1]["failed_day"] == 3
    assert "injected failure on day 3" in frames[-1]["reason"]


def test_hook_fail_on_day_one_records_no_frame_and_writes_no_file(patched, tmp_path, monkeypatch):
    monkeypatch.setenv(rec.FAIL_ON_DAY_ENV, "1")
    patched(FakeEngine(days=5))
    listener = _listener(tmp_path, days_total=5)
    with pytest.raises(RuntimeError, match="injected failure on day 1"):
        h._run_handle({"days": 5}, None, listener=listener)

    assert not (tmp_path / "out" / "rec.json").exists()


def test_hook_publish_log_holds_the_frames_the_listener_built(patched, tmp_path, monkeypatch):
    log = tmp_path / "published.jsonl"
    monkeypatch.setenv(rec.PUBLISH_LOG_ENV, str(log))
    patched(FakeEngine(days=3))
    listener = _listener(tmp_path)
    h._run_handle({"days": 3}, None, listener=listener)

    published = [json.loads(line) for line in log.read_text().splitlines()]
    assert [f["day"] for f in published] == [0, 1, 2, 3]
    assert set(published[0]) == {"day", "summary", "map"}
    recorded = json.loads((tmp_path / "out" / "rec.json").read_text())["frames"]
    assert [(f["day"], f["summary"], f["map"]) for f in recorded] == [(f["day"], f["summary"], f["map"]) for f in published]


def test_without_the_hooks_nothing_changes(patched, tmp_path, monkeypatch):
    monkeypatch.delenv(rec.FAIL_ON_DAY_ENV, raising=False)
    monkeypatch.delenv(rec.PUBLISH_LOG_ENV, raising=False)
    patched(FakeEngine(days=3))
    listener = _listener(tmp_path)
    h._run_handle({"days": 3}, None, listener=listener)
    assert listener.error is None
    assert (tmp_path / "out" / "rec.json").exists()


def test_claim_is_one_shot(tmp_path):
    listener = _listener(tmp_path)
    assert listener.claim() is True
    assert listener.claim() is False
    assert listener.claim() is False


def test_without_listener_the_engine_calls_are_unchanged(patched, tmp_path):
    engine = patched(FakeEngine(days=3))
    h._run_handle({"days": 3}, None)
    assert engine.calls == [("run_until", 1), ("run_until", 2), ("run_until", 3), "write_outputs"]


def test_recording_has_the_fields_the_viewer_reads(patched, tmp_path):
    patched(FakeEngine(days=3))
    listener = _listener(tmp_path)
    h._run_handle({"days": 3}, None, listener=listener)
    frames = json.loads((tmp_path / "out" / "rec.json").read_text())["frames"]
    for frame in frames:
        assert {"state", "day", "days_total", "summary", "map", "layers"} <= set(frame)
        assert "history" in frame or "history_len" in frame
        assert set(frame["map"]) >= {"rows", "cols", "cells", "cell_m"}
        assert all({"row", "col", "adults"} <= set(c) for c in frame["map"]["cells"])
        assert frame["days_total"] == 3


@pytest.mark.skipif(not _engine_available(),
                    reason="needs the compiled mal_abm_state module and the synthetic AOI manifest")
def test_scenario_e00_is_recorded_on_the_engine(tmp_path):
    days = int(h.load_spec("E00")["days"])
    listener = rec.RecordingListener("E00", tmp_path / "E00_recording.json", cell_m=h.CELL_M,
                                     days_total=days, humans=True)
    h.run_scenario("E00", out_root=tmp_path, listener=listener)
    assert listener.error is None
    written = json.loads((tmp_path / "E00_recording.json").read_text())
    assert written["id"] == "E00" and written["frames"][0]["state"] == "idle"
