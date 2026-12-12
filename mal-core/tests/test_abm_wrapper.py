"""Tests for the ABM wrapper: the argv that the in-process run hands to the Handle.

The run builds its argument list with ``argv_from_flags`` and calls ``create_engine_cli(argv)``; the
tests replace the Handle's constructor by a recorder, so the argv is fixed and no engine runs.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from mal_core.abm.wrapper import CppAbmWrapper, run_in_process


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


def test_wrapper_resolve_binary_not_found(tmp_path):
    """CppAbmWrapper._resolve_binary raises when no binary exists."""
    # Create a wrapper with no binary_path to trigger _resolve_binary
    # We mock the parent directory to a temp dir with no build/bin subdirs
    wrapper = CppAbmWrapper.__new__(CppAbmWrapper)
    # Override the file path resolution by patching __file__
    import mal_core.abm.wrapper as mod
    original_file = mod.__file__
    try:
        mod.__file__ = str(tmp_path / "wrapper.py")
        with pytest.raises(FileNotFoundError, match="ABM binary not found"):
            wrapper._resolve_binary()
    finally:
        mod.__file__ = original_file


def test_wrapper_omits_none_flags(monkeypatch):
    """None means "not specified": never forward a flag, let the C++ read YAML."""
    argvs = _record_argv(monkeypatch)

    result = run_in_process({"aoi": "ghana", "days": 1, "seed": 1, "beta_hv": None, "beta_vh": 0.5})

    assert result["returncode"] == 0, result["stderr"]
    (argv,) = argvs
    assert "--beta-hv" not in argv
    assert argv[argv.index("--beta-vh") + 1] == "0.5"


def test_in_process_run_builds_the_handle_argv(monkeypatch):
    """The run hands the flags to create_engine_cli as ``--name value`` pairs, and never starts a process."""
    argvs = _record_argv(monkeypatch)

    with patch("subprocess.run", side_effect=AssertionError("no process may run")):
        result = run_in_process({"aoi": "ghana", "days": 30, "seed": 1})

    assert result == {"stdout": "", "stderr": "", "returncode": 0}
    (argv,) = argvs
    assert argv[argv.index("--aoi") + 1] == "ghana"
    assert argv[argv.index("--days") + 1] == "30"
    assert argv[argv.index("--seed") + 1] == "1"
