"""Tests for the ABM runner / wrapper pipeline.

These tests verify the *flag plumbing* and *chunking logic* without
requiring a compiled C++ binary or real geospatial data. The default route runs the engine in
this process through the ``mal_abm_state`` Handle: the tests replace the Handle's constructor by a
recorder (``create_engine_cli``), so the argv is fixed and no engine runs. The binary route
(``via_api=False``) is the one that still runs ``CppAbmWrapper``; it is patched as well.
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

# ── Flag plumbing ─────────────────────────────────────────────────

class TestFlagPlumbing:
    """Verify that flags reach the engine (the argv of create_engine_cli) correctly."""

    def test_run_abm_passes_snapshot_every(self, monkeypatch):
        """run_abm() should include snapshot_every in flags."""
        from mal_core.abm.runner import run_abm

        argvs = _record_argv(monkeypatch)
        result = run_abm(aoi="ghana", year=2024, month=1, days=7, seed=1, snapshot_every=1)

        assert result["returncode"] == 0, result["stderr"]
        (argv,) = argvs
        assert _value(argv, "--snapshot-every") == "1"

    def test_run_abm_passes_timeout(self):
        """The binary route (via_api=False) forwards run_abm()'s timeout to the process runner."""
        from mal_core.abm.runner import run_abm

        with patch("mal_core.abm.runner.CppAbmWrapper") as MockWrapper:
            mock_instance = MockWrapper.return_value
            mock_instance.run.return_value = {
                "stdout": "", "stderr": "", "returncode": 0,
            }
            run_abm(
                aoi="ghana", year=2024, month=1,
                days=7, seed=1, timeout=1200, via_api=False,
            )
            call_kwargs = mock_instance.run.call_args[1]
            assert call_kwargs.get("_timeout") == 1200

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

    def test_run_abm_rejects_bad_days(self):
        """days out of range should raise ValueError."""
        from mal_core.abm.runner import run_abm

        with pytest.raises(ValueError, match="days must be"):
            run_abm(aoi="ghana", days=0)
        with pytest.raises(ValueError, match="days must be"):
            run_abm(aoi="ghana", days=732)


# ── Argv of the Handle (flag formatting) ─────────────────────────

class TestFlagsToHandleArgv:
    """Test the flag-to-argv conversion of the in-process run (the argv create_engine_cli receives)."""

    def test_bool_flag_true(self, monkeypatch):
        """Boolean True should produce --flag (no value)."""
        from mal_core.abm.runner import run_abm

        argvs = _record_argv(monkeypatch)
        run_abm(aoi="ghana", debug=True, days=7)

        (argv,) = argvs
        assert "--debug" in argv
        assert _value(argv, "--days") == "7"

    def test_snapshot_every_in_flags(self, monkeypatch):
        """snapshot_every should appear as --snapshot-every in the argv."""
        from mal_core.abm.runner import run_abm

        argvs = _record_argv(monkeypatch)
        run_abm(aoi="ghana", snapshot_every=1, days=7)

        (argv,) = argvs
        assert _value(argv, "--snapshot-every") == "1"


# ── run_abm_from_manifest snapshot_every ─────────────────────────

class TestManifestWrapper:
    """Test that run_abm_from_manifest includes snapshot_every."""

    def test_snapshot_every_default_in_flags(self, monkeypatch):
        """Default snapshot_every=1 should be in the argv the engine receives."""
        from mal_core.abm.wrapper import run_abm_from_manifest

        argvs = _record_argv(monkeypatch)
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
        (argv,) = argvs
        assert _value(argv, "--snapshot-every") == "1"

    def test_run_abm_passes_worktree(self):
        """The binary route (via_api=False) passes worktree to CppAbmWrapper."""
        from mal_core.abm.runner import run_abm

        with patch("mal_core.abm.runner.CppAbmWrapper") as MockWrapper:
            mock_instance = MockWrapper.return_value
            mock_instance.run.return_value = {
                "stdout": "", "stderr": "", "returncode": 0,
            }
            run_abm(
                aoi="ghana", year=2024, month=1,
                days=7, seed=1, worktree="/tmp/fake_worktree", via_api=False,
            )
            MockWrapper.assert_called_once_with(worktree="/tmp/fake_worktree")
