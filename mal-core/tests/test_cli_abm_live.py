"""``malariasim abm --live``: the flags the user typed pre-fill the live app's form; no batch runs.

The app is a fake executable that records its arguments (the real app is mal-ui; its side is tested in
mal-ui/frontend with `npm test`). The batch entry point is replaced by a function that fails the test if it is called.
"""
from __future__ import annotations

import json
import re
import stat
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mal_core.abm import live_app

runner = CliRunner()
OPTIONS_TS = Path(__file__).resolve().parents[2] / "mal-ui" / "frontend" / "src" / "options.ts"


@pytest.fixture
def fake_app(tmp_path, monkeypatch):
    """An executable that writes its argv as JSON to ``record`` and exits with ``FAKE_APP_EXIT`` (default 0)."""
    record = tmp_path / "argv.json"
    script = tmp_path / "fake-mal-ui"
    script.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        f"open({str(record)!r}, 'w').write(json.dumps(sys.argv[1:]))\n"
        "sys.exit(int(os.environ.get('FAKE_APP_EXIT', '0')))\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.delenv("MAL_UI_APP_BIN", raising=False)
    monkeypatch.setattr(live_app, "REPO_RUN_APP", tmp_path / "no-such-dir" / "run-app.sh")
    return script, record


@pytest.fixture
def no_batch(monkeypatch):
    """The batch entry point must not be reached in live mode."""
    import mal_core.abm as abm_pkg

    def must_not_run(**kwargs):
        raise AssertionError("the batch simulation ran in --live mode")

    monkeypatch.setattr(abm_pkg, "run_abm_from_manifest", must_not_run)


def _invoke(args):
    from mal_core.cli import app

    return runner.invoke(app, ["abm", *args])


def _recorded(record: Path) -> list[str]:
    return json.loads(record.read_text(encoding="utf-8"))


def test_live_hands_the_typed_flags_to_the_app_as_json_and_runs_no_batch(fake_app, no_batch):
    script, record = fake_app
    result = _invoke([
        "--live", "--live-app", str(script),
        "--aoi", "accra-coastal-test", "--days", "12", "--seed", "7", "--year", "2025", "--month", "3",
        "--seeding-mode", "uniform", "--enable-transmission",
    ])
    assert result.exit_code == 0, result.output
    flag, payload = _recorded(record)
    assert flag == "--options"
    assert json.loads(payload) == {
        "region": "accra-coastal-test", "days": 12, "seed": 7, "year": 2025, "month": 3,
        "seeding_mode": "uniform", "enable_transmission": True,
    }


def test_only_the_flags_typed_are_sent(fake_app, no_batch):
    script, record = fake_app
    result = _invoke(["--live", "--live-app", str(script), "--days", "5"])
    assert result.exit_code == 0, result.output
    options = json.loads(_recorded(record)[1])
    assert options == {"days": 5}  # the form keeps its own defaults for everything else


def test_gif_and_the_paths_are_sent_as_the_app_expects_them(fake_app, no_batch, tmp_path):
    script, record = fake_app
    data = tmp_path / "data"
    result = _invoke(["--live", "--live-app", str(script), "--gif", "x.gif", "--data-root", str(data),
                      "--output-dir", "runs/x"])
    assert result.exit_code == 0, result.output
    options = json.loads(_recorded(record)[1])
    assert options == {"gif": True, "data_root": str(data), "output_dir": "runs/x"}


def test_the_app_exit_code_is_the_command_exit_code(fake_app, no_batch, monkeypatch):
    script, _ = fake_app
    monkeypatch.setenv("FAKE_APP_EXIT", "3")
    result = _invoke(["--live", "--live-app", str(script), "--days", "5"])
    assert result.exit_code == 3


def test_live_does_not_compile_either(fake_app, no_batch, monkeypatch):
    import mal_core.abm as abm_pkg

    script, record = fake_app

    def must_not_compile(**kwargs):
        raise AssertionError("the engine was compiled in --live mode")

    monkeypatch.setattr(abm_pkg, "compile_abm", must_not_compile)
    result = _invoke(["--live", "--live-app", str(script), "--compile"])
    assert result.exit_code == 0, result.output
    # the flag reaches the form, which refuses it at launch, naming the option
    assert json.loads(_recorded(record)[1]) == {"compile": True}


def test_without_an_app_the_error_says_how_to_provide_one(no_batch, monkeypatch):
    monkeypatch.delenv("MAL_UI_APP_BIN", raising=False)
    monkeypatch.setattr(live_app, "REPO_RUN_APP", Path("/nonexistent/mal-ui/run-app.sh"))
    result = _invoke(["--live", "--days", "5"])
    assert result.exit_code == 1
    assert "--live-app" in result.output and "MAL_UI_APP_BIN" in result.output and "run-app.sh" in result.output


def test_a_missing_app_path_is_refused_by_name(no_batch, tmp_path):
    result = _invoke(["--live", "--live-app", str(tmp_path / "gone")])
    assert result.exit_code == 1
    assert "does not exist" in result.output


def test_the_env_variable_is_the_second_choice_and_run_app_sh_the_third(tmp_path, monkeypatch):
    binary = tmp_path / "mal-ui"
    binary.write_text("", encoding="utf-8")
    script = tmp_path / "run-app.sh"
    script.write_text("", encoding="utf-8")
    missing = tmp_path / "nope"

    assert live_app.resolve_live_app(binary, {}, missing) == [str(binary)]
    assert live_app.resolve_live_app(None, {"MAL_UI_APP_BIN": str(binary)}, script) == [str(binary)]
    assert live_app.resolve_live_app(None, {}, script) == ["/bin/bash", str(script)]
    with pytest.raises(live_app.LiveAppNotFound):
        live_app.resolve_live_app(None, {}, missing)
    with pytest.raises(live_app.LiveAppNotFound):
        live_app.resolve_live_app(None, {"MAL_UI_APP_BIN": str(missing)}, script)


def test_live_options_skip_the_switches_and_unset_values():
    given = {"live": True, "live_app": Path("/x"), "print_engine_config": False, "aoi": "ghana", "days": 3,
             "gif": "", "output_dir": Path("runs/abm"), "timeout": None, "detection_points": ""}
    assert live_app.live_options(given) == {
        "region": "ghana", "days": 3, "gif": True, "output_dir": "runs/abm", "detection_points": "",
    }


def test_every_option_sent_is_a_key_of_the_app_form(fake_app, no_batch, tmp_path):
    """The keys must be the ones `mal-ui/frontend/src/options.ts` declares (f/adv/off calls), or the app ignores them."""
    script, record = fake_app
    result = _invoke([
        "--live", "--live-app", str(script), "--aoi", "ghana", "--days", "2", "--year", "2024", "--month", "1",
        "--seed", "1", "--seeding-mode", "uniform", "--snapshot-every", "1", "--bbox", "1,2,3,4",
        "--scenario", "E01A", "--enable-transmission", "--enable-immunity", "--debug", "--clean",
        "--n-rollouts", "1", "--human-foci-coords", "1,2:3", "--beta-hv", "0.5",
        "--transmission-snapshot-every", "0", "--human-seeding-mode", "none",
        "--immunity-duration-days", "30", "--detection-points", "1,2;3,4", "--n-detections", "2",
        "--worktree", str(tmp_path), "--cohort-log", str(tmp_path / "c.json"), "--timeout", "9",
        "--gif-every", "2", "--gif-fps", "4", "--gif-max-width", "800",
    ])
    assert result.exit_code == 0, result.output
    sent = set(json.loads(_recorded(record)[1]))
    declared = set(re.findall(r'\b(?:f|adv|off)\(\s*"([a-z_]+)"', OPTIONS_TS.read_text(encoding="utf-8")))
    assert declared, "options.ts declares no fields: the pattern is stale"
    assert sent <= declared, sorted(sent - declared)
