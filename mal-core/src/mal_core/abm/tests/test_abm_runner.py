"""Tests for the ABM runner / wrapper pipeline.

These tests verify the *flag plumbing* and *chunking logic* without
requiring a compiled C++ binary or real geospatial data. The default route runs the engine in
this process through the ``mal_abm_state`` Handle: the tests replace the Handle's constructor by a
recorder (``create_engine_cli``), so the config dict is fixed and no engine runs.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest


class _FakeEngine:
    def run_until(self, day):
        pass

    def write_outputs(self):
        pass

    def stop_now(self):
        pass

    def is_broken(self):
        return False


def _record_config(monkeypatch) -> list[dict]:
    """Replace ``create_engine_cli`` by a recorder; returns the list of config dicts it received."""
    from mal_core.abm import state_module

    configs: list[dict] = []

    class _Module:
        @staticmethod
        def create_engine_cli(config, **_kwargs):
            configs.append(dict(config))
            return _FakeEngine()

    monkeypatch.setattr(state_module, "import_state_module", lambda: _Module)
    return configs

# ── Flag plumbing ─────────────────────────────────────────────────

class TestFlagPlumbing:
    """Verify that flags reach the engine (the config of create_engine_cli) correctly."""

    def test_run_abm_passes_snapshot_every(self, monkeypatch):
        """run_abm() should include snapshot_every in flags."""
        from mal_core.abm.runner import run_abm

        configs = _record_config(monkeypatch)
        result = run_abm(aoi="ghana", year=2024, month=1, days=7, seed=1, snapshot_every=1)

        assert result["returncode"] == 0, result["stderr"]
        (cfg,) = configs
        assert cfg["snapshot_every"] == 1

    def test_run_abm_passes_timeout(self):
        """run_abm()'s timeout reaches the in-process run as its time limit."""
        from mal_core.abm.runner import run_abm

        with patch("mal_core.abm.runner.run_in_process",
                   return_value={"stdout": "", "stderr": "", "returncode": 0}) as run:
            run_abm(aoi="ghana", year=2024, month=1, days=7, seed=1, timeout=1200)
        assert run.call_args.kwargs.get("timeout_s") == 1200

    def test_run_abm_output_dir_created(self):
        """Output directory should be created if it doesn't exist."""
        from mal_core.abm.runner import run_abm

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "new_subdir"
            assert not out.exists()
            with patch("mal_core.abm.runner.run_in_process",
                       return_value={"stdout": "", "stderr": "", "returncode": 0}):
                run_abm(
                    aoi="ghana", year=2024, month=1,
                    days=7, output_dir=out,
                )
                assert out.exists()


# ── Config of the Handle (typed values) ──────────────────────────

class TestFlagsToHandleConfig:
    """The flags of the in-process run reach create_engine_cli as typed values in its config dict."""

    def test_bool_flag_true_is_passed_as_true(self, monkeypatch):
        """A boolean flag reaches the config as a bool."""
        from mal_core.abm.runner import run_abm

        configs = _record_config(monkeypatch)
        run_abm(aoi="ghana", debug=True, days=7)

        (cfg,) = configs
        assert cfg["debug"] is True
        assert cfg["days"] == 7

    def test_bool_flag_false_is_passed_as_false(self, monkeypatch):
        """A boolean False is a value of the config (the binding checks it), not an absent key."""
        from mal_core.abm.runner import run_abm

        configs = _record_config(monkeypatch)
        run_abm(aoi="ghana", debug=False, days=7)

        (cfg,) = configs
        assert cfg["debug"] is False

    def test_snapshot_every_in_flags(self, monkeypatch):
        """snapshot_every should reach the config as snapshot_every."""
        from mal_core.abm.runner import run_abm

        configs = _record_config(monkeypatch)
        run_abm(aoi="ghana", snapshot_every=1, days=7)

        (cfg,) = configs
        assert cfg["snapshot_every"] == 1
        assert "n_rollouts" not in cfg


# ── run_abm_from_manifest snapshot_every ─────────────────────────

class TestManifestWrapper:
    """Test that run_abm_from_manifest includes snapshot_every."""

    def test_snapshot_every_default_in_flags(self, monkeypatch):
        """Default snapshot_every=1 should be in the config the engine receives."""
        from mal_core.abm.wrapper import run_abm_from_manifest

        configs = _record_config(monkeypatch)
        out_dir = None
        with tempfile.TemporaryDirectory() as tmp, \
                patch("mal_core.download.manifest.validate_completeness", return_value=[]), \
                patch("mal_core.download.catalog.resolve", return_value=Path(tmp) / "env.bin"):
            out_dir = Path(tmp) / "runs" / "ghana"
            result = run_abm_from_manifest(
                aoi="ghana", year=2024, month=1,
                days=7, output_dir=out_dir,
                data_root=Path(tmp) / "data",   # no manifest there: the AOI is a catalog slug
                use_lc_artifact=False,   # snapshot plumbing; no artefact in this run
            )

        assert result["returncode"] == 0, result["stderr"]
        (cfg,) = configs
        assert cfg["snapshot_every"] == 1
        assert cfg["aoi"] == "ghana"
        assert cfg["bbox"] == [-3.5, 4.5, 1.5, 11.5]      # the catalog grid, sent with every catalog run
        assert cfg["resolution_m"] == 1000
        assert cfg["scale"] == "regional"
        assert all(v is not None for v in cfg.values())
