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

    # the individuals of the state API (one female, one male at a swarm site, one person, two pools, one bite)
    def read_mosquitos(self) -> list[dict]:
        return [
            {"id": 7, "sex": "female", "pos_x_m": 1250.04, "pos_y_m": 1750.0, "cell": [0, 1], "age_days": self.day,
             "gonotrophic_state": "host_seeking", "infection_state": "susceptible", "destination_pool": None,
             "swarm_site_id": None, "inseminated": False},
            {"id": 8, "sex": "male", "pos_x_m": 1500.0, "pos_y_m": 1500.0, "cell": [0, 1], "age_days": 5,
             "gonotrophic_state": "resting", "infection_state": "infeccioso", "destination_pool": None,
             "swarm_site_id": 4, "inseminated": None},
        ]

    def read_people(self) -> list[dict]:
        return [{"id": 1, "pos_x_m": 1750.0, "pos_y_m": 1250.0, "cell": [0, 1], "state": "expuesto"}]

    def read_pools(self) -> list[dict]:
        return [
            {"id": 100, "pos_x_m": 1100.0, "pos_y_m": 1900.0, "cell": [0, 1], "area_m2": 25.0, "habitat": "open",
             "wet": self.day > 0, "eggs": 5, "larvae": 0, "pupae": 0},
            {"id": 101, "pos_x_m": 1200.0, "pos_y_m": 1800.0, "cell": [0, 1], "area_m2": 10.0, "habitat": "urban",
             "wet": False, "eggs": 0, "larvae": 0, "pupae": 0},
        ]

    def read_swarms(self) -> list[dict]:
        return [{"id": 4, "pos_x_m": 1500.0, "pos_y_m": 1500.0, "cell": [0, 1], "capacity": 40, "occupancy": 1},
                {"id": 5, "pos_x_m": 1600.0, "pos_y_m": 1600.0, "cell": [0, 1], "capacity": 40, "occupancy": 0}]

    def read_bites(self, day: int = -1) -> list[dict]:
        return [{"mosquito": 7, "person": 1, "cell": [0, 1], "pos_x_m": 1250.0, "pos_y_m": 1750.0, "exposed": True},
                {"mosquito": 8, "person": "animal", "cell": [0, 1], "pos_x_m": 1500.0, "pos_y_m": 1500.0, "exposed": False}]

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
    assert "failed_day" not in frame and "reason" not in frame and "census" not in frame
    with_census = rec.build_frame(state="paused", day=1, days_total=3, summary={}, history=[], map={}, census={"cells": []})
    assert list(with_census)[-1] == "census"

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
    assert written["id"] == "TEST" and written["version"] == 2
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


# --- the individuals (version 2): hand-checked tiny case ---------------------------------------------------------

def _engine_state():
    eng = FakeEngine(days=3)
    eng.day = 1
    return eng


def test_pool_table_lists_each_pool_once_with_its_place_and_the_cell_total():
    table = rec.build_pool_table(_engine_state().read_pools(), per_cell=10)
    assert table == {"per_cell": 10, "cells": [{"cell": [0, 1], "total": 2, "items": [
        [100, "open", 1100.0, 1900.0, 25.0], [101, "urban", 1200.0, 1800.0, 10.0]]}]}


def test_pool_table_samples_a_cell_at_a_fixed_stride_and_keeps_the_total():
    pools = [{"id": i, "pos_x_m": 1000.0 + i, "pos_y_m": 1500.0, "cell": [0, 1], "area_m2": 1.0, "habitat": "open"}
             for i in range(10)]
    cell = rec.build_pool_table(pools, per_cell=3)["cells"][0]
    assert cell["total"] == 10
    assert [item[0] for item in cell["items"]] == [0, 4, 8]       # stride ceil(10 / 3) = 4


def test_census_groups_the_individuals_by_cell_in_the_compact_form():
    eng = _engine_state()
    table = rec.build_pool_table(eng.read_pools(), per_cell=10)
    census = rec.build_census(
        mosquitoes=eng.read_mosquitos(), people=eng.read_people(), pools=eng.read_pools(), pool_table=table,
        swarm_sites={s["id"]: s for s in eng.read_swarms()}, bites=eng.read_bites(), per_cell=10)
    assert census["per_cell"] == 10 and len(census["cells"]) == 1
    cell = census["cells"][0]
    assert cell["cell"] == [0, 1]
    # positions in metres rounded to 0.1 m; the sex of a female is 1; the people's state is in English
    assert cell["m"] == [[7, 1, 1, "host_seeking", "susceptible", 1250.0, 1750.0, None, None, 0],
                         [8, 0, 5, "resting", "infeccioso", 1500.0, 1500.0, None, 4, None]]
    assert cell["m_total"] == 2
    assert cell["p"] == [[1, "exposed", 1750.0, 1250.0]] and cell["p_total"] == 1
    # only the pool that is wet or holds immatures is listed (101 is dry and empty); the table has the place
    assert cell["l"] == [[100, 1, 5, 0, 0]]
    # the swarm site 4 holds a male; the site 5 holds none and is not listed
    assert cell["s"] == [[4, 1500.0, 1500.0, 40, 1]]
    assert cell["b"] == [[7, 1, 1250.0, 1750.0, 1], [8, "animal", 1500.0, 1500.0, 0]] and cell["b_total"] == 2


def test_census_caps_each_kind_per_cell_and_counts_the_rest():
    mosquitoes = [{"id": i, "sex": "female", "pos_x_m": 1100.0, "pos_y_m": 1900.0, "cell": [0, 1], "age_days": 1,
                   "gonotrophic_state": "fed", "infection_state": "susceptible", "destination_pool": None,
                   "swarm_site_id": None, "inseminated": True} for i in range(7)]
    census = rec.build_census(mosquitoes=mosquitoes, people=[], pools=[], per_cell=3)
    cell = census["cells"][0]
    assert cell["m_total"] == 7
    assert [m[0] for m in cell["m"]] == [0, 3, 6]                  # stride ceil(7 / 3) = 3
    assert "p" not in cell and "l" not in cell                     # an empty kind is not written


def test_a_cell_without_individuals_is_not_listed():
    assert rec.build_census(mosquitoes=[], people=[], pools=[], per_cell=5) == {"per_cell": 5, "cells": []}


def test_listener_records_the_census_of_every_frame_and_the_pool_table_once(patched, tmp_path):
    patched(FakeEngine(days=2))
    listener = rec.RecordingListener("TEST", tmp_path / "out" / "rec.json", cell_m=1000.0, days_total=2, humans=True,
                                     individuals_per_cell=10)
    h._run_handle({"days": 2}, None, listener=listener)
    assert listener.error is None
    written = json.loads((tmp_path / "out" / "rec.json").read_text())
    assert written["pools"]["cells"][0]["total"] == 2
    for frame in written["frames"]:
        assert frame["census"]["cells"][0]["m_total"] == 2
        assert "pools" not in frame["census"]                      # the pools' places are not repeated in each frame
    # day 0: the pool 100 is dry in the fake (day 0) but holds eggs, so it is listed; day 1 on it is wet
    assert written["frames"][0]["census"]["cells"][0]["l"] == [[100, 0, 5, 0, 0]]
    assert written["frames"][1]["census"]["cells"][0]["l"] == [[100, 1, 5, 0, 0]]


def test_listener_without_individuals_writes_no_census_and_no_pool_table(patched, tmp_path, monkeypatch):
    monkeypatch.setenv(rec.PER_CELL_ENV, "0")
    patched(FakeEngine(days=2))
    listener = _listener(tmp_path, days_total=2)
    h._run_handle({"days": 2}, None, listener=listener)
    written = json.loads((tmp_path / "out" / "rec.json").read_text())
    assert "pools" not in written and all("census" not in f for f in written["frames"])


def test_listener_default_cap_and_the_environment_override(monkeypatch, tmp_path):
    monkeypatch.delenv(rec.PER_CELL_ENV, raising=False)
    assert _listener(tmp_path).per_cell == rec.INDIVIDUALS_PER_CELL
    monkeypatch.setenv(rec.PER_CELL_ENV, "7")
    assert _listener(tmp_path).per_cell == 7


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
    # version 2: the individuals of the engine state. E00 seeds one female: day 0 holds exactly one mosquito
    assert written["version"] == 2
    day0 = written["frames"][0]["census"]["cells"]
    assert sum(c.get("m_total", 0) for c in day0) == 1
    assert sum(c["total"] for c in written["pools"]["cells"]) >= 0
