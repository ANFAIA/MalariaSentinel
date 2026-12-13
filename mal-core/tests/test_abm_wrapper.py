"""Tests for the ABM wrapper: the config dict that the in-process run hands to the Handle.

The run builds its config dict with ``clean_flags`` and calls ``create_engine_cli(config)``; the tests
replace the Handle's constructor by a recorder, so the config is fixed and no engine runs.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from mal_core.abm.wrapper import clean_flags, run_in_process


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


def test_wrapper_omits_none_flags(monkeypatch):
    """None means "not specified": the key is not sent (the binding refuses a None value)."""
    configs = _record_config(monkeypatch)

    result = run_in_process({"aoi": "ghana", "days": 1, "seed": 1, "beta_hv": None, "beta_vh": 0.5})

    assert result["returncode"] == 0, result["stderr"]
    (cfg,) = configs
    assert "beta_hv" not in cfg
    assert cfg["beta_vh"] == 0.5


def test_in_process_run_hands_the_typed_config_to_the_handle(monkeypatch):
    """The run hands the flags to create_engine_cli as one config dict of typed values, and never starts a process."""
    configs = _record_config(monkeypatch)

    with patch("subprocess.run", side_effect=AssertionError("no process may run")):
        result = run_in_process({"aoi": "ghana", "days": 30, "seed": 1, "debug": False})

    assert result == {"stdout": "", "stderr": "", "returncode": 0}
    (cfg,) = configs
    assert cfg == {"aoi": "ghana", "days": 30, "seed": 1, "debug": False}


def test_clean_flags_drops_none_and_n_rollouts_and_keeps_types():
    cfg = clean_flags({"aoi": "ghana", "n_rollouts": 3, "env": Path("/x/env.nc"), "gif": None,
                       "enable_transmission": True, "resolution_m": 1000, "gif_fps": 2.5})
    assert cfg == {"aoi": "ghana", "env": "/x/env.nc", "enable_transmission": True,
                   "resolution_m": 1000, "gif_fps": 2.5}
    assert isinstance(cfg["env"], str)


def test_clean_flags_sends_bbox_as_an_array_of_numbers():
    assert clean_flags({"bbox": "-3.5,4.5,1.5,11.5"})["bbox"] == [-3.5, 4.5, 1.5, 11.5]
    assert clean_flags({"bbox": (0.0, 0.0, 1.0, 1.0)})["bbox"] == [0.0, 0.0, 1.0, 1.0]
    # not four numbers: kept as it came, so the engine names the key
    assert clean_flags({"bbox": "1,2,x"})["bbox"] == "1,2,x"
