"""Compile-time prerequisites for mal_abm_state, and how it is imported back.

Nothing here builds the engine: cmake and subprocess are patched to fail the
test if they are reached.
"""
from __future__ import annotations

import sys

import pytest
from typer.testing import CliRunner

import mal_core.abm.compile as compile_mod
import mal_core.abm.state_module as state_mod

runner = CliRunner()


@pytest.fixture
def no_build(monkeypatch):
    """Fail the test if compile_abm reaches cmake or a subprocess."""

    def forbidden(*a, **k):  # pragma: no cover - only hit on a regression
        raise AssertionError("compile_abm must not reach cmake in this test")

    monkeypatch.setattr(compile_mod.shutil, "which", forbidden)
    monkeypatch.setattr(compile_mod.subprocess, "run", forbidden)


# --- S12b: prerequisite detection ---------------------------------------------------------------

def test_missing_pybind11_fails_before_cmake(no_build):
    ok, msg = compile_mod.compile_abm(simulate_missing="pybind11")
    assert ok is False
    assert "pybind11" in msg


def test_missing_python312_fails_before_cmake(no_build):
    ok, msg = compile_mod.compile_abm(simulate_missing="python3.12")
    assert ok is False
    assert "3.12" in msg


def test_simulate_missing_rejects_unknown_value():
    with pytest.raises(ValueError):
        compile_mod.check_state_module_prerequisites("numpy")


def test_no_problem_when_prerequisites_present(monkeypatch):
    monkeypatch.setattr(compile_mod.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(compile_mod.sys, "version_info", (3, 12, 9, "final", 0))
    assert compile_mod.check_state_module_prerequisites() is None


def test_cli_compile_exits_nonzero_with_pybind11_message(monkeypatch, no_build):
    from mal_core.cli import app

    monkeypatch.setattr(
        compile_mod,
        "check_state_module_prerequisites",
        lambda simulate_missing=None: "pybind11 no está instalado para este intérprete",
    )
    result = runner.invoke(app, ["abm", "--compile"])
    assert result.exit_code != 0
    assert "pybind11" in result.output


def test_cli_does_not_expose_simulate_option():
    from mal_core.cli import app

    result = runner.invoke(app, ["abm", "--help"])
    assert "--simulate-missing" not in result.output


# --- import_state_module ------------------------------------------------------------------------

@pytest.fixture
def isolated_state_module(monkeypatch):
    """Give the test a state module that is absent at its start, and restore the original afterwards.

    An earlier test may have left the real ``mal_abm_state`` in ``sys.modules`` and its build
    directory in ``sys.path``; either one satisfies a plain import and hides the case under test.
    So both are removed at the start (and the lookup directories with them), and whatever the test
    imported is dropped at the end. The original module and ``sys.path`` are put back."""
    saved_module = sys.modules.pop(state_mod.MODULE_NAME, None)
    saved_path = list(sys.path)
    candidates = {str(d) for d in state_mod._candidate_dirs()}
    sys.path[:] = [p for p in saved_path if p not in candidates]
    monkeypatch.delenv(state_mod.STATE_DIR_ENV, raising=False)
    try:
        yield
    finally:
        sys.modules.pop(state_mod.MODULE_NAME, None)
        if saved_module is not None:
            sys.modules[state_mod.MODULE_NAME] = saved_module
        sys.path[:] = saved_path


def test_import_from_env_dir(monkeypatch, tmp_path, isolated_state_module):
    (tmp_path / "mal_abm_state.py").write_text('MARK = "env"\n')
    monkeypatch.setenv(state_mod.STATE_DIR_ENV, str(tmp_path))
    monkeypatch.setattr(state_mod, "BIN_DIR", tmp_path / "no-bin")
    monkeypatch.setattr(state_mod, "BUILD_SRC_DIR", tmp_path / "no-build")

    mod = state_mod.import_state_module()
    assert mod.MARK == "env"


def test_import_returns_built_module_from_build_src(monkeypatch, isolated_state_module):
    built = list(state_mod.BUILD_SRC_DIR.glob("mal_abm_state*"))
    if not built:
        pytest.skip("mal_abm_state not built under abm/build/src in this checkout")
    monkeypatch.setattr(state_mod, "BIN_DIR", state_mod.BIN_DIR / "absent-for-test")

    mod = state_mod.import_state_module()
    assert mod.__name__ == "mal_abm_state"


def test_import_error_tells_user_to_compile(monkeypatch, tmp_path, isolated_state_module):
    monkeypatch.setattr(state_mod, "BIN_DIR", tmp_path / "bin")
    monkeypatch.setattr(state_mod, "BUILD_SRC_DIR", tmp_path / "build" / "src")

    with pytest.raises(ImportError, match="malariasim abm --compile"):
        state_mod.import_state_module()
