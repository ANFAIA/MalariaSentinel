"""Tests of run_scenario.py. Host python, no engine: the harness, the listener and pytest are stubbed."""
from __future__ import annotations

import json
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

import run_scenario as rs

LISTENERS: list["FakeListener"] = []


class FakeListener:
    """Stands in for RecordingListener: writes a tiny recording on on_end."""

    def __init__(self, scenario_id, out_path, *, cell_m, days_total, humans):
        self.scenario_id = scenario_id
        self.out_path = Path(out_path)
        self.kwargs = {"cell_m": cell_m, "days_total": days_total, "humans": humans}
        self.error = None
        self.failure = None
        self._claimed = False
        LISTENERS.append(self)

    def claim(self):
        if self._claimed:
            return False
        self._claimed = True
        return True

    def on_start(self, engine):
        pass

    def on_day(self, engine, day):
        pass

    def on_failure(self, engine, day, reason):
        self.failure = reason

    def on_end(self, engine=None):
        self.out_path.parent.mkdir(parents=True, exist_ok=True)
        self.out_path.write_text(json.dumps({"scenario": self.scenario_id, "frames": [{"day": 0}]}))
        return self.out_path


def _exp(kind="metric_target", **extra):
    return {"kind": kind, **extra}


def make_harness(*, spec_expectations=(), raise_exc=None, variants=(None,), pool=False):
    """A fake harness. Expectations carry ``_status`` / ``_detail`` for the fake evaluate()."""
    calls = {}

    def load_spec(scenario_id, scenarios_dir=None):
        return {"id": scenario_id, "mode": "gate", "days": 10, "expectations": list(spec_expectations)}

    def expand_variants(spec):
        return [(label, {"days": 10, "seed": 1, "expectations": spec["expectations"]}) for label in variants]

    def evaluate(spec, observed, *, variant=None, pools_enabled=True, aggregates=None):
        results = []
        for exp in spec["expectations"]:
            if exp.get("variant") not in (None, variant):
                continue
            results.append({"expectation": exp, "status": exp["_status"], "detail": exp.get("_detail", {})})
        return {"expectations": results, "passed": all(r["status"] != "fail" for r in results)}

    def run_scenario(scenario_id, out_root, data_root, listener):
        calls["run_scenario"] = {"out_root": out_root, "data_root": data_root, "listener": listener}
        listener.claim()
        listener.on_start(None)
        listener.on_day(None, 1)
        if raise_exc is not None:
            listener.on_failure(None, 1, str(raise_exc))
            raise raise_exc
        listener.on_end(None)
        return [SimpleNamespace(scenario_id=scenario_id, variant=v, out_dir=Path(out_root) / str(v),
                                spec={"expectations": list(spec_expectations)}, observed={"x": 1})
                for v in variants]

    def run_pool_scenario(scenario_id, out_root, data_root, listener):
        calls["run_pool_scenario"] = {"out_root": out_root, "listener": listener}
        listener.claim()
        return [SimpleNamespace(scenario_id=scenario_id, variant=v, spec={}, runs=[SimpleNamespace(observed={})],
                                aggregate={}) for v in variants]

    def write_pool_reports(pvs, out_root):
        calls["write_pool_reports"] = {"out_root": out_root}
        return {(pv.variant or "base"): {"expectations": [
            {"expectation": e["expectation"], "status": e["status"], "detail": e["detail"]}
            for e in evaluate({"expectations": list(spec_expectations)}, {}, variant=pv.variant)["expectations"]
        ]} for pv in pvs}

    return SimpleNamespace(
        ALL_IDS=["E00", "E05"], POOL_IDS=["E20"], BITE_IDS=["E28", "E-DF"], MOBILITY_IDS=["E27"],
        SWARM_IDS=["E40"], CELL_M=1000.0, AOI_SLUG=rs.AOI_SLUG,
        load_spec=load_spec, expand_variants=expand_variants, evaluate=evaluate,
        run_scenario=run_scenario, run_pool_scenario=run_pool_scenario,
        write_pool_reports=write_pool_reports, _calls=calls,
    )


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Fake harness + fake listener + no engine import error + a data root with the AOI manifest present."""
    LISTENERS.clear()
    monkeypatch.setattr(rs, "engine_import_error", lambda: None)
    monkeypatch.setattr(rs, "load_listener_class", lambda: FakeListener)
    data_root = tmp_path / "data"
    (data_root / rs.AOI_SLUG).mkdir(parents=True)
    (data_root / rs.AOI_SLUG / "manifest.json").write_text("{}")
    catalogue = tmp_path / "catalogue.json"
    catalogue.write_text(json.dumps({"version": 2, "scenarios": []}))
    state = {"data_root": data_root, "catalogue": catalogue, "out": tmp_path / "out"}

    def use(harness):
        monkeypatch.setattr(rs, "load_harness", lambda: harness)
        return state

    state["use"] = use
    return state


def _argv(env, scenario_id="E05", *extra):
    return ["--id", scenario_id, "--out", str(env["out"]), "--data-root", str(env["data_root"]),
            "--catalogue", str(env["catalogue"]), "--no-tests", *extra]


def _result(out: Path) -> dict:
    return json.loads((out / "result.json").read_text())


def test_passing_run_writes_result_and_patches_the_recording(env, capsys):
    env["use"](make_harness(spec_expectations=[_exp(name="survival", _status="pass", _detail={"value": 0.4})]))
    assert rs.main(_argv(env)) == 0
    res = _result(env["out"])
    assert res["status"] == "passed" and res["reason"] is None
    assert res["id"] == "E05" and res["version"] == 1
    assert res["variant"] is None and res["variants_run"] == [None]
    assert res["failed"] == [] and res["duration_s"] >= 0
    assert res["generated"].endswith("Z")
    (check,) = res["checks"]
    assert check["source"] == "expectation" and check["status"] == "passed" and check["observed"] == 0.4
    rec = json.loads((env["out"] / "E05.recording.json").read_text())
    assert rec["result"] == {"status": "passed", "reason": None}
    assert rec["frames"] == [{"day": 0}]
    assert not (env["out"] / "_engine").exists()
    assert "running E05" in capsys.readouterr().out
    assert LISTENERS[0].kwargs == {"cell_m": 1000.0, "days_total": 10, "humans": True}


def test_one_failed_expectation_carries_name_assertion_observed_and_expected(env):
    catalogue = {"version": 2, "scenarios": [{"id": "E05", "checks": [
        {"source": "expectation", "name": "survival: 0.44", "asserts": "Survival matches the reported value."}]}]}
    env["catalogue"].write_text(json.dumps(catalogue))
    env["use"](make_harness(spec_expectations=[
        _exp(name="survival: 0.44", _status="fail", _detail={"value": 0.10, "target": 0.44, "tol": 0.02})]))
    assert rs.main(_argv(env)) == 0
    res = _result(env["out"])
    assert res["status"] == "failed"
    (failed,) = res["failed"]
    assert failed["name"] == "survival: 0.44"
    assert failed["assertion"] == "Survival matches the reported value."
    assert failed["observed"] == 0.10
    assert failed["expected"] == {"value": 0.44, "tol": 0.02}
    assert "survival: 0.44" in res["reason"]
    rec = json.loads((env["out"] / "E05.recording.json").read_text())
    assert rec["result"]["status"] == "failed"


def test_engine_runtime_error_is_a_failed_check_named_engine(env):
    env["use"](make_harness(raise_exc=RuntimeError("E05: the engine stopped on day 3")))
    assert rs.main(_argv(env)) == 0
    res = _result(env["out"])
    assert res["status"] == "failed"
    assert res["reason"] == "E05: the engine stopped on day 3"
    (check,) = res["checks"]
    assert check["name"] == "engine" and check["status"] == "failed"
    assert check["message"] == "E05: the engine stopped on day 3"
    # the listener was told about the failure and still wrote its recording, patched with the result
    assert LISTENERS[0].failure == "E05: the engine stopped on day 3"
    rec = json.loads((env["out"] / "E05.recording.json").read_text())
    assert rec["result"]["status"] == "failed"


def test_import_error_is_not_run_with_exit_zero_and_no_recording(env, monkeypatch):
    monkeypatch.setattr(rs, "engine_import_error", lambda: "No module named 'mal_abm_state'")
    env["use"](make_harness(spec_expectations=[_exp(_status="pass")]))
    assert rs.main(_argv(env)) == 0
    res = _result(env["out"])
    assert res["status"] == "not run"
    assert "mal_abm_state" in res["reason"]
    assert res["checks"] == [] and res["failed"] == [] and res["variants_run"] == []
    assert not (env["out"] / "E05.recording.json").exists()
    assert LISTENERS == []


def test_import_error_raised_during_the_run_is_also_not_run(env):
    env["use"](make_harness(raise_exc=ImportError("No module named 'mal_abm_state'")))
    assert rs.main(_argv(env)) == 0
    res = _result(env["out"])
    assert res["status"] == "not run"
    assert not (env["out"] / "E05.recording.json").exists()


def test_junit_report_becomes_checks_with_failure_message_and_assertion(env, monkeypatch, tmp_path):
    node = "test_scenarios.py::test_thing[E05]"
    catalogue = {"version": 2, "scenarios": [{"id": "E05", "checks": [
        {"source": "test", "name": "test_thing", "asserts": "FIDELITY. The thing holds.", "node_id": node},
        {"source": "test", "name": "test_other", "asserts": "The other thing.",
         "node_id": "test_scenarios.py::test_other[E05]"},
    ]}]}
    env["catalogue"].write_text(json.dumps(catalogue))
    xml = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" tests="3">
  <testcase classname="test_scenarios" name="test_thing[E05]" time="0.1"/>
  <testcase classname="test_scenarios" name="test_other[E05]" time="0.1">
    <failure message="AssertionError: assert 3 == 4">Traceback ... long text</failure>
  </testcase>
  <testcase classname="test_scenarios" name="test_skip[E05]" time="0.0"><skipped message="not here"/></testcase>
</testsuite></testsuites>"""
    seen = {}

    def fake_run(cmd, cwd=None, env=None, capture_output=None, text=None):
        seen["cmd"], seen["cwd"], seen["env"] = cmd, cwd, env
        junit = [c.split("=", 1)[1] for c in cmd if c.startswith("--junitxml=")][0]
        Path(junit).write_text(xml)
        return SimpleNamespace(returncode=1, stdout="", stderr="")

    monkeypatch.setattr(rs.subprocess, "run", fake_run)
    env["use"](make_harness(spec_expectations=[]))
    assert rs.main(["--id", "E05", "--out", str(env["out"]), "--data-root", str(env["data_root"]),
                    "--catalogue", str(env["catalogue"])]) == 0

    assert seen["cmd"][1:3] == ["-m", "pytest"]
    assert {"-p", "no:cacheprovider", "-q"} <= set(seen["cmd"])
    assert node in seen["cmd"] and seen["cwd"] == rs.TESTS_DIR
    assert seen["env"]["MAL_UI_DATA_ROOT"] == str(env["data_root"])

    res = _result(env["out"])
    by_name = {c["name"]: c for c in res["checks"]}
    assert by_name["test_thing"]["status"] == "passed"
    assert by_name["test_thing"]["assertion"] == "FIDELITY. The thing holds."
    assert by_name["test_thing"]["node_id"] == node
    failing = by_name["test_other"]
    assert failing["status"] == "failed"
    assert failing["message"] == "AssertionError: assert 3 == 4"
    assert failing["assertion"] == "The other thing."
    assert res["status"] == "failed"
    assert [c["name"] for c in res["failed"]] == ["test_other"]
    assert by_name["test_skip[E05]"]["status"] == "skipped"


def test_junit_message_is_cut_to_2000_characters(tmp_path):
    xml = tmp_path / "j.xml"
    xml.write_text('<testsuites><testsuite><testcase classname="test_scenarios" name="test_x[E05]">'
                   '<failure message="%s"/></testcase></testsuite></testsuites>' % ("x" * 5000))
    (check,) = rs.junit_checks(xml, [{"name": "test_x", "node_id": "test_scenarios.py::test_x[E05]",
                                      "asserts": "a"}])
    assert len(check["message"]) == 2000


def test_catalogue_test_that_pytest_did_not_report_is_a_failure(tmp_path):
    xml = tmp_path / "j.xml"
    xml.write_text("<testsuites><testsuite/></testsuites>")
    (check,) = rs.junit_checks(xml, [{"name": "test_gone", "node_id": "test_scenarios.py::test_gone[E05]",
                                      "asserts": "gone"}])
    assert check["status"] == "failed" and check["node_id"] == "test_scenarios.py::test_gone[E05]"


def test_unknown_id_is_a_usage_error_and_writes_nothing(env):
    env["use"](make_harness())
    assert rs.main(["--id", "E99", "--out", str(env["out"]), "--data-root", str(env["data_root"]),
                    "--catalogue", str(env["catalogue"])]) == 2
    assert not env["out"].exists()


def test_an_unimplemented_scenario_is_refused_as_a_usage_error_and_writes_nothing(env):
    env["use"](make_harness())
    env["catalogue"].write_text(json.dumps({"version": 2, "scenarios": [
        {"id": "E04", "implemented": False, "today": "Not implemented: needs Step 3 (the blood-meal volume)."}]}))
    assert rs.main(["--id", "E04", "--out", str(env["out"]), "--data-root", str(env["data_root"]),
                    "--catalogue", str(env["catalogue"])]) == 2
    assert not env["out"].exists()
    assert LISTENERS == []


def test_out_inside_the_repository_data_folder_is_refused(env):
    env["use"](make_harness())
    assert rs.main(["--id", "E05", "--out", str(rs.REPO / "data" / "x"), "--data-root", str(env["data_root"]),
                    "--catalogue", str(env["catalogue"])]) == 2


def test_aoi_generator_runs_only_when_the_manifest_is_missing(tmp_path, monkeypatch):
    calls = []

    def fake_run(cmd, capture_output=None, text=None):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(rs.subprocess, "run", fake_run)
    data_root = tmp_path / "root"
    data_root.mkdir()
    assert rs.ensure_aoi(data_root, None) is None
    assert len(calls) == 1
    cmd = calls[0]
    assert cmd[0] == rs.sys.executable and cmd[1] == str(rs.AOI_SCRIPT)
    assert cmd[cmd.index("--out") + 1] == str(data_root / rs.AOI_SLUG)
    assert cmd[cmd.index("--scenario") + 1] == "E00"
    assert "--src" not in cmd

    (data_root / rs.AOI_SLUG).mkdir()
    (data_root / rs.AOI_SLUG / "manifest.json").write_text("{}")
    assert rs.ensure_aoi(data_root, Path("/src/window")) is None
    assert len(calls) == 1                                   # manifest present: no generator call


def test_aoi_generator_failure_is_not_run(env, monkeypatch, tmp_path):
    (env["data_root"] / rs.AOI_SLUG / "manifest.json").unlink()
    monkeypatch.setattr(rs.subprocess, "run",
                        lambda cmd, capture_output=None, text=None: SimpleNamespace(
                            returncode=1, stdout="", stderr="no source window"))
    env["use"](make_harness(spec_expectations=[_exp(_status="pass")]))
    assert rs.main(_argv(env)) == 0
    res = _result(env["out"])
    assert res["status"] == "not run" and "no source window" in res["reason"]
    assert not (env["out"] / "E05.recording.json").exists()


def test_src_comes_from_the_environment_when_not_given(monkeypatch, tmp_path):
    # MAL_SYNTHETIC_SRC wins over MAL_UI_DATA_SRC, so a shell that exports it (the Docker runner does) would
    # make this test read the wrong variable: the test isolates itself from it.
    monkeypatch.delenv("MAL_SYNTHETIC_SRC", raising=False)
    monkeypatch.setenv("MAL_UI_DATA_SRC", str(tmp_path / "srcroot"))
    assert rs.resolve_src(None) == (tmp_path / "srcroot" / "accra-coastal-test").resolve()
    monkeypatch.delenv("MAL_UI_DATA_SRC")
    assert rs.resolve_src(None) is None


def test_an_older_out_directory_is_replaced(env):
    env["out"].mkdir(parents=True)
    (env["out"] / "old.txt").write_text("stale")
    (env["out"] / "result.json").write_text(json.dumps({"status": "failed", "stale": True}))
    env["use"](make_harness(spec_expectations=[_exp(_status="pass")]))
    assert rs.main(_argv(env)) == 0
    assert not (env["out"] / "old.txt").exists()
    res = _result(env["out"])
    assert res["status"] == "passed" and "stale" not in res


def test_listener_error_is_added_to_the_reason_but_not_the_status(env, monkeypatch):
    class Noisy(FakeListener):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.error = "frame 2 could not be built"

    env["use"](make_harness(spec_expectations=[_exp(_status="pass")]))
    monkeypatch.setattr(rs, "load_listener_class", lambda: Noisy)
    assert rs.main(_argv(env)) == 0
    res = _result(env["out"])
    assert res["status"] == "passed"
    assert res["reason"] == "recording: frame 2 could not be built"


def test_pool_route_uses_run_pool_scenario_with_one_check_per_expectation_of_the_first_variant(env):
    exps = [
        _exp(name="shared", _status="pass"),                       # no variant: checked once
        _exp(name="n32 only", variant="n32", _status="fail", _detail={"value": 1, "target": 2}),
        _exp(name="dry only", variant="dry", _status="pass"),
    ]
    harness = make_harness(spec_expectations=exps, variants=("n32", "dry"), pool=True)
    env["use"](harness)
    assert rs.main(_argv(env, "E20")) == 0
    res = _result(env["out"])
    assert "run_pool_scenario" in harness._calls and "run_scenario" not in harness._calls
    assert harness._calls["write_pool_reports"]["out_root"] == env["out"] / "_engine"
    assert res["variant"] == "n32" and res["variants_run"] == ["n32", "dry"]
    names = [c["name"] for c in res["checks"]]
    assert names == ["shared", "n32 only (n32)", "dry only (dry)"]
    assert res["status"] == "failed"
    assert LISTENERS[0].kwargs["humans"] is False           # pool runs do not transmit by default


def test_crash_is_exit_three_with_the_cause_on_the_last_stderr_line(env, monkeypatch, capsys):
    def boom():
        raise OSError("disk full")

    monkeypatch.setattr(rs, "load_harness", boom)
    assert rs.main(_argv(env)) == 3
    last = capsys.readouterr().err.strip().splitlines()[-1]
    assert last == "OSError: disk full"


def test_argparse_error_is_exit_two():
    assert rs.main(["--out", "x"]) == 2


def test_a_classname_with_the_package_path_still_matches_the_catalogue():
    cat = [{"node_id": "test_scenarios.py::test_x[E05]", "name": "test_x"}]
    assert rs._match_catalogue(cat, "test_x[E05]", "mal_core.abm.tests.test_scenarios") is cat[0]
    assert rs._match_catalogue(cat, "test_x[E05]", "mal_core.abm.tests.test_other") is None


def test_synthetic_src_wins_over_the_data_src(monkeypatch, tmp_path):
    monkeypatch.setenv("MAL_UI_DATA_SRC", str(tmp_path / "srcroot"))
    monkeypatch.setenv("MAL_SYNTHETIC_SRC", str(tmp_path / "copy"))
    assert rs.resolve_src(None) == (tmp_path / "copy").resolve()
    assert rs.resolve_src(str(tmp_path / "arg")) == (tmp_path / "arg").resolve()


def test_a_scenario_with_targets_is_reported_with_its_mismatches(env):
    h = make_harness()
    entry = {"target": "E05.q", "unit": "days", "expected": {"point": 1.0, "stated_as": "point"},
             "simulated": {"mean": 3.0, "n": 10, "ci95": [2.0, 4.0], "values": []},
             "mismatch": {"signed": 2.0, "relative_pct": 200.0, "interval_distance": None,
                          "interval_status": None, "z": None}}
    h.load_spec = lambda scenario_id, scenarios_dir=None: {"id": scenario_id, "mode": "report", "days": 10,
                                                           "expectations": [], "targets": [{"id": "E05.q"}]}

    def run_targets(scenario_id, out_root, data_root, listener, report_root):
        listener.claim()
        listener.on_end(None)
        return [[SimpleNamespace(variant=None, spec={"expectations": []}, observed={})]], [entry]

    h.run_targets = run_targets
    assert rs.main(_argv(env["use"](h) and env, "E05")) == 0
    result = json.loads((env["out"] / "result.json").read_text())
    assert result["status"] == "reported" and result["version"] == 1
    assert result["mismatches"] == [entry]
    assert json.loads((env["out"] / "E05.recording.json").read_text())["result"]["status"] == "reported"
