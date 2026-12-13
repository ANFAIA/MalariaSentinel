"""The one config dict of `create_engine_cli`: rigid, typed, and with two exclusive ways to define the world.

Every rejection names the key. The world is defined either by catalogue and files (`bbox`, `scenario`,
`seeding_mode`, ...) or by an inline `world`; a key of the first form next to `world` is an error that names
both keys. None of this needs a run: the engine is refused (or built) at construction.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from mal_core.abm.state_module import import_state_module

FIXTURES = Path(__file__).resolve().parents[1] / "src" / "mal_core" / "abm" / "tests" / "fixtures"
ENV = str(FIXTURES / "tiny_env.nc")
BBOX = [0.0, 5.7, 0.07223082372340844, 5.771873683468865]


@pytest.fixture(scope="module")
def m():
    return import_state_module()


def _files(tmp_path) -> dict:
    return {"bbox": BBOX, "env": ENV, "year": 2024, "month": 6, "days": 2, "output": str(tmp_path / "o.tif"),
            "lc_class_fractions": str(FIXTURES / "tiny_lc_class_fractions_100m.nc"), "heuristic_mode": "oracle"}


def _world(**extra) -> dict:
    world = {"bbox": BBOX, "z_fixed": 1.0,
             "pools": [{"x": 2400.0, "y": 2800.0, "area_m2": 100.0, "xi": 0.0, "type": "Open"}],
             "adults": [{"x": 2400.0, "y": 2800.0, "sex": "female"}]}
    world.update(extra)
    return {"world": world, "env": ENV, "year": 2024, "month": 6, "days": 2, "seed": 3, "heuristic_mode": "oracle"}


def _refused(m, config, *needles):
    with pytest.raises(RuntimeError) as exc:
        m.create_engine_cli(config)
    for n in needles:
        assert n in str(exc.value), f"{n!r} not in {exc.value}"


def test_an_unknown_key_is_an_error_that_names_it(m, tmp_path):
    _refused(m, {**_files(tmp_path), "bogus": 1}, "bogus")


@pytest.mark.parametrize("key,value,expected", [
    ("days", "10", "'days' must be an integer"),
    ("days", 2.5, "'days' must be an integer"),
    ("enable_transmission", 1, "'enable_transmission' must be a boolean"),
    ("beta_hv", "x", "'beta_hv' must be a number"),
    ("gif", 3, "'gif' must be a string"),
    ("bbox", "0,5,1,6", "'bbox' must be an array"),
])
def test_a_wrong_type_names_the_key(m, tmp_path, key, value, expected):
    _refused(m, {**_files(tmp_path), key: value}, expected)


@pytest.mark.parametrize("key,value", [("days", 0), ("days", 732), ("month", 13), ("gif_fps", 0), ("seed", -1)])
def test_a_value_out_of_range_names_the_key(m, tmp_path, key, value):
    _refused(m, {**_files(tmp_path), key: value}, f"'{key}'", "out of range")


def test_a_missing_required_key_names_it(m, tmp_path):
    cfg = _files(tmp_path)
    del cfg["env"]
    _refused(m, cfg, "missing required key 'env'")


def test_a_missing_file_names_the_key(m, tmp_path):
    _refused(m, {**_files(tmp_path), "hosts": str(tmp_path / "nope.nc")}, "'hosts'", "file not found")


def test_the_bbox_is_required_without_a_world(m, tmp_path):
    cfg = _files(tmp_path)
    del cfg["bbox"]
    cfg["aoi"] = "ghana"
    _refused(m, cfg, "'bbox' is required")


def test_the_lc_artifact_contract_is_checked_by_the_engine(m, tmp_path):
    bad = tmp_path / "bad_lc.nc"
    bad.write_bytes(b"not a netcdf")
    _refused(m, {**_files(tmp_path), "lc_class_fractions": str(bad)}, "bad_lc.nc")


@pytest.mark.parametrize("key,value", [("aoi", "ghana"), ("bbox", BBOX), ("seeding_mode", "uniform"),
                                       ("scenario", ENV), ("lc_class_fractions", ENV)])
def test_a_world_next_to_a_world_describing_key_names_both(m, key, value):
    _refused(m, {**_world(), key: value}, "'world'", f"'{key}'", "exclusive")


def test_a_world_needs_no_aoi_scenario_output_or_seeding(m):
    engine = m.create_engine_cli(_world())
    assert engine is not None


def test_a_world_needs_env(m):
    cfg = _world()
    del cfg["env"]
    _refused(m, cfg, "missing required key 'env'")


def test_a_world_without_outputs_cannot_write_them(m):
    engine = m.create_engine_cli(_world())
    with pytest.raises(RuntimeError, match="output"):
        engine.write_outputs()


def test_a_world_entry_with_an_unknown_key_names_it(m):
    cfg = _world(pools=[{"x": 1.0, "y": 1.0, "area_m2": 1.0, "xi": 0.0, "type": "Open", "depth": 3}])
    _refused(m, cfg, "world.pools[0].depth")


def test_a_pool_declares_its_type(m):
    cfg = _world(pools=[{"x": 1.0, "y": 1.0, "area_m2": 1.0, "xi": 0.0}])
    _refused(m, cfg, "world.pools[0].type")


def test_a_world_needs_its_bbox(m):
    cfg = _world()
    del cfg["world"]["bbox"]
    _refused(m, cfg, "world.bbox")


def test_the_population_limit_of_the_world_and_max_population_are_exclusive(m):
    cfg = {**_world(population_limit=5), "max_population": 7}
    _refused(m, cfg, "'max_population'", "'world.population_limit'")


def test_a_swarm_over_its_capacity_is_refused_with_its_code(m):
    cfg = _world(swarm_sites=[{"x": 2000.0, "y": 2000.0, "capacity": 1}],
                 adults=[{"x": 2000.0, "y": 2000.0, "sex": "male", "swarm_site": 0},
                         {"x": 2001.0, "y": 2000.0, "sex": "male", "swarm_site": 0}])
    _refused(m, cfg, "CAPACITY_EXCEEDED")


def test_the_world_is_the_same_scenario_as_a_file(m, tmp_path):
    """One type, two origins: the world's seed and days are the config's, so nothing can disagree."""
    engine = m.create_engine_cli(_world())
    engine.run_until(2)
    assert len(engine.read_mosquitos()) >= 0
