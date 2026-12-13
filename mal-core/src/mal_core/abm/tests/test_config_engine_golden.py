"""ConfigEngineGolden: CLI-driven golden runs of the frozen model constants (plan constants-yaml §6/§8).

Replaces the former ctest ``ConfigEngineGolden`` (``test_config_engine_golden.cpp``), which ran the
``mal_abm_fast`` binary through ``std::system``. The same four facts are checked here, through the
``mal_abm_state`` binding: the engine is built by ``create_engine_cli`` from the config the command line
would take, and the files are written by the same code that writes them for the command line.

* The collision guards of ``--emit-transmission-log`` (the state sidecars, the automatic debug log) reject
  the run before any day is computed, and the colliding file is not written.
* A multi-rollout run names each member's log ``transmission_seedNNNN.json`` and never writes the shared path.

The fixtures are committed under ``tests/fixtures/`` (tiny 8x8 AOI, see ``make_golden_fixtures.py``).
A missing fixture or a missing ``mal_abm_state`` module is a failure, never a silent skip.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from mal_core.abm.state_module import import_state_module
from mal_core.abm.wrapper import clean_flags

FIXTURES = Path(__file__).resolve().parent / "fixtures"
BBOX = "0.0,5.7,0.07223082372340844,5.771873683468865"
SEED = 42
REFUSED = "ENGINE_FAILED"  # create_engine_cli refuses a run whose config does not start (run_cli exit != 0)


@pytest.fixture(scope="module")
def state():
    return import_state_module()


@pytest.fixture(autouse=True)
def _fixtures_present():
    for name in ("tiny_env.nc", "tiny_lc_class_fractions_100m.nc", "tiny_hosts.nc"):
        assert (FIXTURES / name).exists(), f"golden fixture missing: {FIXTURES / name}"


def _config(out_dir: Path, output: str = "state.tif", **extra) -> dict:
    """The config of the golden run (the flags of the former ctest command line, without the verb ``run``)."""
    flags = {
        "bbox": BBOX,
        "crs": "EPSG:4326",
        "resolution_m": 1000,
        "year": 2024,
        "month": 1,
        "seed": SEED,
        "days": 1,
        "enable_transmission": True,
        "initial_vector_infected_frac": 0.2,
        "env": FIXTURES / "tiny_env.nc",
        "lc_class_fractions": FIXTURES / "tiny_lc_class_fractions_100m.nc",
        "hosts": FIXTURES / "tiny_hosts.nc",
        "output": out_dir / output,
    }
    flags.update(extra)
    return clean_flags(flags)


def _assert_refused_without_output(state, config: dict, colliding: Path) -> None:
    with pytest.raises(RuntimeError, match=REFUSED):
        state.create_engine_cli(config)
    assert not colliding.exists(), f"collision path must not be written: {colliding}"


def test_colliding_transmission_log_path_is_rejected(state, tmp_path):
    colliding = tmp_path / "state.json"
    config = _config(tmp_path, emit_transmission_log=colliding)
    _assert_refused_without_output(state, config, colliding)


def test_colliding_transmission_debug_log_path_is_rejected(state, tmp_path):
    colliding = tmp_path / "state_transmission_debug.jsonl"
    config = _config(tmp_path, emit_transmission_log=colliding)
    _assert_refused_without_output(state, config, colliding)


# Same guard, diagnostic sidecars: the engine writes `_aquatic.json` unconditionally (submodel present)
# and `_foci.json` on outbreak.
@pytest.mark.parametrize("suffix", ["_aquatic.json", "_foci.json"])
def test_colliding_diagnostic_sidecar_paths_are_rejected(state, tmp_path, suffix):
    colliding = tmp_path / ("state" + suffix)
    config = _config(tmp_path, emit_transmission_log=colliding)
    _assert_refused_without_output(state, config, colliding)


# With N rollouts the requested log stem is replaced by one file per rollout: `transmission_seedNNNN.json`.
# The binding takes the rollout as an argument, not as a key of the config (the config refuses n_rollouts).
def test_multi_rollout_transmission_log_names_are_unique(state, tmp_path):
    requested = tmp_path / "transmission_log.json"
    config = _config(tmp_path, emit_transmission_log=requested, heuristic_mode="oracle")  # no trained q for this fixture (stage C2)
    n_rollouts = 2
    for index in range(n_rollouts):
        engine = state.create_engine_cli(config, rollout_index=index, n_rollouts=n_rollouts)
        try:
            engine.run_until(1)
            engine.write_outputs()
        finally:
            engine = None  # the handle closes the command-line run here

    assert (tmp_path / "transmission_seed0000.json").exists()
    assert (tmp_path / "transmission_seed0001.json").exists()
    assert not requested.exists(), "the shared requested path must not be written for N>1"
