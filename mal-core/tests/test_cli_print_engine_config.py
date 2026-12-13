"""``malariasim abm --print-engine-config``: the engine config as JSON, without the engine and without outputs.

The reference is the interception of ``mal-ui/tests/live/engine_worker.py::engine_config`` (the old route, which
patches ``wrapper.run_in_process``): both must give the same dict. Needs the dataset of ``accra-coastal-test``
under ``~/.cache/malariasentinel/data``.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from typer.testing import CliRunner

DATA_ROOT = Path(os.environ.get("MAL_UI_DATA_ROOT", Path.home() / ".cache" / "malariasentinel" / "data"))
pytestmark = pytest.mark.skipif(not (DATA_ROOT / "accra-coastal-test").is_dir(), reason="needs accra-coastal-test data")

runner = CliRunner()
BASE = ["abm", "--print-engine-config", "--aoi", "accra-coastal-test", "--data-root", str(DATA_ROOT),
        "--year", "2024", "--month", "1", "--seed", "20261117", "--days", "30"]


# every flag `abm` passes with its default (the old route leaves them to the wrapper / the engine)
CLI_DEFAULTS = {
    "seed_adults_per_patch": 30, "seed_immatures_per_patch": 270, "host_seeding_radius_km": 5.0, "n_detections": 3,
    "n_adults_per_detection": 50, "n_larvae_per_detection": 30, "detection_radius_km": 5.0,
    "enable_transmission": False, "debug": False, "human_seeding_mode": "random-viable", "human_outbreak_day": 0,
    "human_outbreak_foci": 3, "human_outbreak_cases": 50.0, "human_min_cell_pop": 50.0, "human_foci_coords": "",
    "human_cluster_radius_km": 0.0, "human_outbreak_min_density": 0.0, "human_cluster_max_core_pop": 0.0,
    "enable_immunity": False, "transmission_snapshot_every": 0,
    "gif_every": 1, "gif_fps": 6, "gif_max_width": 1280,
}


def _invoke(*extra: str, output_dir: Path):
    from mal_core.cli import app

    return runner.invoke(app, [*BASE, "--output-dir", str(output_dir), *extra])


def _stdout_json(result) -> dict:
    return json.loads(result.stdout)  # stdout only: the model_constants notice goes to stderr


def _old_route(out_dir: Path) -> dict:
    """What engine_worker.engine_config does: run_abm_from_manifest stopped where it hands the flags over."""
    from mal_core.abm import wrapper

    class Captured(Exception):
        pass

    def capture(flags, timeout_s=None, clock=None):
        raise Captured(wrapper.clean_flags(flags))

    original = wrapper.run_in_process
    wrapper.run_in_process = capture
    try:
        wrapper.run_abm_from_manifest(aoi="accra-coastal-test", year=2024, month=1, days=30, seed=20261117,
                                      output_dir=str(out_dir), data_root=DATA_ROOT, seeding_mode="random-viable",
                                      threads=None)
    except Captured as got:
        return got.args[0]
    finally:
        wrapper.run_in_process = original
    raise AssertionError("the engine was not reached")


def test_prints_a_valid_json_equal_to_the_old_route(tmp_path):
    out = tmp_path / "out"
    result = _invoke(output_dir=out)
    assert result.exit_code == 0, result.output
    config = _stdout_json(result)
    assert config["aoi"] == "accra-coastal-test" and config["days"] == 30 and config["seed"] == 20261117
    assert not out.exists()
    expected = json.loads(json.dumps(_old_route(out), default=str))
    expected.pop("threads", None)
    # The old route passes only the options of the form; the CLI adds every default of `abm` on top of them.
    assert {k: config[k] for k in expected} == expected
    assert {k: v for k, v in config.items() if k not in expected} == CLI_DEFAULTS


def test_output_is_stable(tmp_path):
    a = _invoke(output_dir=tmp_path / "o", output_dir_unused=None) if False else _invoke(output_dir=tmp_path / "o")
    b = _invoke(output_dir=tmp_path / "o")
    assert a.stdout == b.stdout


def test_creates_no_output_directory(tmp_path):
    out = tmp_path / "never"
    result = _invoke(output_dir=out)
    assert result.exit_code == 0
    assert not out.exists()
    assert list(tmp_path.iterdir()) == []


def test_other_flags_are_applied(tmp_path):
    result = _invoke("--enable-transmission", "--seeding-mode", "uniform", output_dir=tmp_path / "o")
    config = _stdout_json(result)
    assert config["enable_transmission"] is True and config["seeding_mode"] == "uniform"
    assert "emit_transmission_log" in config


@pytest.mark.parametrize("extra, replace_aoi, option", [
    (["--seeding-mode", "banana"], None, "seeding mode"),
    (["--days", "0"], None, "days"),
    ([], "atlantis", "region"),
    (["--n-rollouts", "3"], None, "rollouts"),
    (["--gif"], None, "gif"),
    (["--gif", "x.gif"], None, "gif"),
])
def test_each_invalid_option_names_itself(tmp_path, extra, replace_aoi, option):
    from mal_core.cli import app

    args = [*BASE, "--output-dir", str(tmp_path / "o"), *extra]
    if replace_aoi:
        args[args.index("accra-coastal-test")] = replace_aoi
    result = runner.invoke(app, args)
    assert result.exit_code != 0
    error = json.loads(result.stdout)["error"]
    assert error["option"] == option and error["message"]
    assert not (tmp_path / "o").exists()


def test_without_the_flag_the_command_still_runs_the_engine(monkeypatch, tmp_path):
    import mal_core.abm as abm_pkg
    from mal_core.cli import app

    seen = {}
    monkeypatch.setattr(abm_pkg, "run_abm_from_manifest", lambda **kw: seen.update(kw) or {"returncode": 0})
    result = runner.invoke(app, ["abm", "--aoi", "ghana", "--days", "1"])
    assert result.exit_code == 0 and seen["aoi"] == "ghana"
