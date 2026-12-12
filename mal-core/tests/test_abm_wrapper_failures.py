"""Failures of the in-process ABM run and of its command (plan abm-handle-unico, S7, S9, S6c).

S7: an engine exception on day N gives a non-zero code and a message with «rollout 1» and «día N».
S9: a time limit stops the run at the end of a completed day (code 124, «timeout», the days done),
    and the process can build and run another engine afterwards.
S6c: an invalid request (a manifest without its required fields, an AOI that does not exist,
    ``--days 0``) is refused before the engine is built, with a message that names the problem.

The runs use temporary copies of the synthetic AOI (as ``tests/abm_unico/gen_reference.py`` does):
the real AOI is never written.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

ABM_UNICO = Path(__file__).resolve().parent / "abm_unico"


def _load_gen_reference():
    spec = importlib.util.spec_from_file_location("gen_reference", ABM_UNICO / "gen_reference.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _harness():
    from mal_core.abm.tests.scenarios import harness

    return harness


def _copy_aoi(tmp_path: Path) -> Path:
    """A temporary data root holding a copy of the synthetic AOI."""
    gen = _load_gen_reference()
    harness = _harness()
    data_root = tmp_path / "data"
    shutil.copytree(gen._aoi_source({"aoi": harness.AOI_SLUG}), data_root / harness.AOI_SLUG)
    return data_root


class FakeClock:
    """Reads 0, 1, 2, ... s: the run reads it once at its start and once per completed day,
    so the fake clock advances one second per completed day."""

    def __init__(self) -> None:
        self.reads = 0

    def __call__(self) -> float:
        value = float(self.reads)
        self.reads += 1
        return value


# ---------------------------------------------------------------- S7: an engine failure

def test_S7_engine_failure_on_day_1_is_reported_with_rollout_and_day(tmp_path):
    """E07 with a population limit of 5 (21 seeded): the engine fails on day 1."""
    from mal_core.abm.wrapper import run_abm_from_manifest

    harness = _harness()
    data_root = _copy_aoi(tmp_path)
    consts = tmp_path / "consts"
    consts.mkdir()
    out_dir = tmp_path / "out"
    out_dir.mkdir()

    spec = harness.load_spec("E07")
    eng = {**next(e for label, e in harness.expand_variants(spec) if label is None), "seed": 1, "days": 10}
    aoi_dir = data_root / harness.AOI_SLUG
    (aoi_dir / "scenarios").mkdir(parents=True, exist_ok=True)
    (aoi_dir / "scenarios" / "E07.json").write_text(json.dumps(harness._engine_spec(eng, legacy=False), indent=2))
    harness._declare(aoi_dir, "E07", data_root)

    with harness._constants_for(False, consts), harness._spec_constants(spec.get("config_overrides"), consts / "E07"):
        result = run_abm_from_manifest(
            aoi=harness.AOI_SLUG, data_root=data_root, scenario="E07", bbox=harness.AOI_BBOX,
            year=2024, month=6, days=10, seed=1, output_dir=out_dir,
            enable_transmission=True, debug=False, max_population=5)

    assert result["returncode"] != 0
    assert "rollout 1" in result["stderr"]
    assert "día 1" in result["stderr"]


# ---------------------------------------------------------------- S9: the time limit

def test_S9_time_limit_stops_after_two_days_with_code_124(tmp_path):
    from mal_core.abm.wrapper import run_abm_from_manifest

    harness = _harness()
    data_root = _copy_aoi(tmp_path)
    consts = tmp_path / "consts"
    consts.mkdir()
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    clock = FakeClock()

    with harness._constants_for(False, consts):
        result = run_abm_from_manifest(
            aoi=harness.AOI_SLUG, data_root=data_root, bbox=harness.AOI_BBOX, year=2024, month=6,
            days=365, seed=1, output_dir=out_dir, enable_transmission=True, debug=False,
            timeout=2, clock=clock)

    assert result["returncode"] == 124
    assert "timeout" in result["stderr"]
    assert "2 días completados" in result["stderr"]
    assert clock.reads == 3          # start, after day 1, after day 2: the limit was reached there


def test_S9_a_second_engine_runs_after_a_timeout(tmp_path):
    from mal_core.abm.wrapper import run_abm_from_manifest

    harness = _harness()
    data_root = _copy_aoi(tmp_path)
    consts = tmp_path / "consts"
    consts.mkdir()
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    common = dict(aoi=harness.AOI_SLUG, data_root=data_root, bbox=harness.AOI_BBOX, year=2024, month=6,
                  seed=1, output_dir=out_dir, enable_transmission=True, debug=False)

    with harness._constants_for(False, consts):
        stopped = run_abm_from_manifest(days=365, timeout=2, clock=FakeClock(), **common)
        assert stopped["returncode"] == 124
        again = run_abm_from_manifest(days=3, **common)

    assert again["returncode"] == 0, again["stderr"]
    assert (out_dir / f"{harness.AOI_SLUG}_abm_seed0001.tif").exists()


# ---------------------------------------------------------------- S6c: invalid requests

def test_S6c_days_zero_is_refused_before_the_engine(tmp_path, monkeypatch):
    from mal_core.abm import wrapper

    harness = _harness()
    data_root = _copy_aoi(tmp_path)
    monkeypatch.setattr(wrapper, "run_in_process",
                        lambda *a, **k: pytest.fail("the engine must not be built"))

    with pytest.raises(ValueError, match="0"):
        wrapper.run_abm_from_manifest(aoi=harness.AOI_SLUG, data_root=data_root, bbox=harness.AOI_BBOX,
                                      days=0, output_dir=tmp_path / "out")


def test_S6c_unknown_aoi_is_refused_and_named(tmp_path, monkeypatch):
    from mal_core.abm import wrapper

    monkeypatch.setattr(wrapper, "run_in_process",
                        lambda *a, **k: pytest.fail("the engine must not be built"))
    with pytest.raises(ValueError, match="no-existe-aoi"):
        wrapper.run_abm_from_manifest(aoi="no-existe-aoi", data_root=tmp_path / "data", days=1,
                                      output_dir=tmp_path / "out")


@pytest.mark.parametrize("missing", ["datasets", "datasets.env", "datasets.host_static"])
def test_S6c_manifest_without_a_required_field_names_it(tmp_path, monkeypatch, missing):
    from mal_core.abm import wrapper

    harness = _harness()
    data_root = _copy_aoi(tmp_path)
    path = data_root / harness.AOI_SLUG / "manifest.json"
    manifest = json.loads(path.read_text())
    if missing == "datasets":
        del manifest["datasets"]
    else:
        del manifest["datasets"][missing.split(".")[-1]]
    path.write_text(json.dumps(manifest))
    monkeypatch.setattr(wrapper, "run_in_process",
                        lambda *a, **k: pytest.fail("the engine must not be built"))

    with pytest.raises(ValueError, match=missing.split(".")[-1]):
        wrapper.run_abm_from_manifest(aoi=harness.AOI_SLUG, data_root=data_root, bbox=harness.AOI_BBOX,
                                      days=1, output_dir=tmp_path / "out")


def test_S6c_cli_reports_each_invalid_request_with_nonzero_exit(tmp_path):
    from mal_core.cli import app

    harness = _harness()
    data_root = _copy_aoi(tmp_path)
    runner = CliRunner()

    zero = runner.invoke(app, ["abm", "--aoi", harness.AOI_SLUG, "--data-root", str(data_root),
                               "--days", "0", "--output-dir", str(tmp_path / "out")])
    assert zero.exit_code != 0
    assert "0" in zero.output and "--days" in zero.output

    unknown = runner.invoke(app, ["abm", "--aoi", "no-existe-aoi", "--data-root", str(tmp_path / "data"),
                                  "--days", "1", "--output-dir", str(tmp_path / "out")])
    assert unknown.exit_code != 0
    assert "no-existe-aoi" in unknown.output


def test_S9_cli_passes_timeout_and_exits_124(monkeypatch):
    import mal_core.abm as abm_pkg
    from mal_core.cli import app

    seen = {}

    def fake(**kwargs):
        seen.update(kwargs)
        return {"returncode": 124, "stdout": "", "stderr": "timeout: el límite de 2 s se alcanzó"}

    monkeypatch.setattr(abm_pkg, "run_abm_from_manifest", fake)
    result = CliRunner().invoke(app, ["abm", "--aoi", "ghana", "--days", "1", "--timeout", "2"])

    assert seen["timeout"] == 2
    assert result.exit_code == 124
    assert "timeout" in result.output
