"""Wiring tests for the native `malariasim abm --gif` path (plan 04).

The wrapper tests fix the argv that the in-process run hands to the Handle (``create_engine_cli``):
the Handle's constructor is replaced by a recorder, so no engine runs.
"""
from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

runner = CliRunner()


class _FakeEngine:
    def run_until(self, day):
        pass

    def write_outputs(self):
        pass

    def stop_now(self):
        pass

    def is_broken(self):
        return False


def _record_argv(monkeypatch) -> list[list[str]]:
    """Replace ``create_engine_cli`` by a recorder; returns the list of argv it received."""
    from mal_core.abm import state_module

    argvs: list[list[str]] = []

    class _Module:
        @staticmethod
        def create_engine_cli(argv, **_kwargs):
            argvs.append(list(argv))
            return _FakeEngine()

    monkeypatch.setattr(state_module, "import_state_module", lambda: _Module)
    return argvs


def _value(argv: list[str], flag: str) -> str:
    """The value that follows ``flag`` in the argv (the flag must be there)."""
    return argv[argv.index(flag) + 1]


def _fake_abm(monkeypatch):
    import mal_core.abm as abm_pkg

    captured: dict = {}

    def fake(**kwargs):
        captured.update(kwargs)
        return {"returncode": 0, "stdout": "", "stderr": "", "output_path": ""}

    monkeypatch.setattr(abm_pkg, "run_abm_from_manifest", fake)
    return captured


def test_cli_forwards_explicit_gif_path(monkeypatch, tmp_path):
    """`--gif <path>` must reach the wrapper as that exact path."""
    from mal_core.cli import app

    captured = _fake_abm(monkeypatch)
    out = tmp_path / "explicit.gif"

    result = runner.invoke(
        app,
        [
            "abm", "--aoi", "ghana", "--days", "2", "--output-dir", str(tmp_path),
            "--gif", str(out), "--gif-every", "2", "--gif-fps", "4",
            "--gif-max-width", "800",
        ],
    )

    assert result.exit_code == 0, result.output
    assert captured["gif"] == str(out)
    assert captured["gif_every"] == 2
    assert captured["gif_fps"] == 4
    assert captured["gif_max_width"] == 800


def test_cli_bare_gif_uses_default_artifact_name(monkeypatch, tmp_path):
    """Bare `--gif` (no value) must still work and request the default name."""
    from mal_core.cli import app

    captured = _fake_abm(monkeypatch)

    result = runner.invoke(
        app, ["abm", "--aoi", "ghana", "--days", "1", "--output-dir", str(tmp_path), "--gif"]
    )

    assert result.exit_code == 0, result.output
    # "" is the wrapper's "use <output_dir>/<aoi>_abm_seedNNNN.gif" marker.
    assert captured["gif"] == ""


def test_cli_no_gif_leaves_it_disabled(monkeypatch, tmp_path):
    from mal_core.cli import app

    captured = _fake_abm(monkeypatch)

    result = runner.invoke(
        app, ["abm", "--aoi", "ghana", "--days", "1", "--output-dir", str(tmp_path)]
    )

    assert result.exit_code == 0, result.output
    assert captured["gif"] is None


def _patch_resolve(monkeypatch, tmp_path):
    import mal_core.download.catalog as catalog_mod
    import mal_core.download.manifest as manifest_mod

    monkeypatch.setattr(catalog_mod, "resolve", lambda *a, key=None, **k: str(tmp_path / "env.bin"))
    monkeypatch.setattr(manifest_mod, "validate_completeness", lambda *a, **k: [])


def test_wrapper_maps_gif_to_default_artifact_path(monkeypatch, tmp_path):
    """`gif=""` (bare flag) becomes `<output_dir>/<aoi>_abm_seedNNNN.gif`."""
    from mal_core.abm import wrapper as wrapper_mod

    argvs = _record_argv(monkeypatch)
    _patch_resolve(monkeypatch, tmp_path)

    result = wrapper_mod.run_abm_from_manifest(
        aoi="ghana", year=2024, month=1, days=1, seed=7,
        output_dir=tmp_path, data_root=tmp_path, use_lc_artifact=False, gif="",
        gif_every=3, gif_fps=5, gif_max_width=720,
    )

    assert result["returncode"] == 0
    (argv,) = argvs
    gif = _value(argv, "--gif")
    assert gif == str(tmp_path / "ghana_abm_seed0007.gif")
    assert _value(argv, "--gif-every") == "3"
    assert _value(argv, "--gif-fps") == "5"
    assert _value(argv, "--gif-max-width") == "720"
    assert Path(gif).suffix == ".gif"


def test_wrapper_honours_explicit_gif_path(monkeypatch, tmp_path):
    from mal_core.abm import wrapper as wrapper_mod

    argvs = _record_argv(monkeypatch)
    _patch_resolve(monkeypatch, tmp_path)

    explicit = tmp_path / "nested" / "run.gif"
    wrapper_mod.run_abm_from_manifest(
        aoi="ghana", year=2024, month=1, days=1, seed=7,
        output_dir=tmp_path, data_root=tmp_path, use_lc_artifact=False, gif=str(explicit),
    )

    (argv,) = argvs
    assert _value(argv, "--gif") == str(explicit)


def test_wrapper_transmission_sets_trans_log_and_keeps_gif(monkeypatch, tmp_path):
    """Transmission on: the `_transmission` sibling artifact appears (daily
    log), the habitat GIF maps normally, and NO new transmission-GIF kwarg is
    required — the binary auto-emits `<stem>_transmission.gif` itself."""
    from mal_core.abm import wrapper as wrapper_mod

    argvs = _record_argv(monkeypatch)
    _patch_resolve(monkeypatch, tmp_path)

    wrapper_mod.run_abm_from_manifest(
        aoi="ghana", year=2024, month=1, days=1, seed=7,
        output_dir=tmp_path, data_root=tmp_path, use_lc_artifact=False, gif="",
        enable_transmission=True,
    )

    (argv,) = argvs
    # Transmission daily-log sibling uses the `_transmission` naming that the
    # binary's automatic `_transmission.gif` also follows.
    assert _value(argv, "--emit-transmission-log").endswith("_transmission_daily.json")
    # The habitat GIF is still mapped to its default; no extra GIF kwarg.
    assert _value(argv, "--gif") == str(tmp_path / "ghana_abm_seed0007.gif")
    # enable_transmission reaches the engine (a switch: no value), which then emits the GIF.
    assert "--enable-transmission" in argv
    assert not any(a.startswith("--transmission-gif") for a in argv)


def test_wrapper_without_transmission_omits_trans_artifacts(monkeypatch, tmp_path):
    """Transmission off: no `_transmission` log is requested (and the binary
    therefore emits no `_transmission.gif`)."""
    from mal_core.abm import wrapper as wrapper_mod

    argvs = _record_argv(monkeypatch)
    _patch_resolve(monkeypatch, tmp_path)

    wrapper_mod.run_abm_from_manifest(
        aoi="ghana", year=2024, month=1, days=1, seed=7,
        output_dir=tmp_path, data_root=tmp_path, use_lc_artifact=False, gif="",
    )

    (argv,) = argvs
    assert "--emit-transmission-log" not in argv
    assert "--enable-transmission" not in argv
