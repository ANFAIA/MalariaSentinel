"""The pools of the artefact route under the state API: the registry is derived again at the day boundary, but the pools
the state API edited keep their edits, a pool the user added or removed is not touched by the derivation, the cell of a
pool is the one of the grid of the environment (the same convention as every other cell, south row included), and the
pool constants are refused as read-only where the pools were given one by one (a scenario, not an artefact).

Plan abm-state-api, group 7, round 2 (2026-12-11).
"""
from __future__ import annotations

import pytest

from abm_state_dsl import *  # noqa: F401,F403

EDIT_DAY = 2
DAYS = 12
IN_MAP = (3500.0, 4500.0)     # a point of the 8 x 8 km reference field, away from its borders


def _ids(w, engine):
    return [p["id"] for p in when_read(w, "charcas", engine=engine)["items"]]


def _pools(w, engine):
    return {p["id"]: p for p in when_read(w, "charcas", engine=engine)["items"]}


def _first_random(w, engine):
    """A pool the pool law derives and the law can remove (not permanent)."""
    return next(p["id"] for p in when_read(w, "charcas", engine=engine)["items"] if p["type"] != "permanent")


# ------------------------------------------------- edits kept by the derivation ---
def test_user_edited_area_is_kept_when_the_area_law_changes(w):
    """Dado el campo con la ruta de charcas (artefacto), ejecutado 2 días
    Cuando edito el área de una charca a 50 m2 y cambio pools.area_ln_mu
    Entonces la charca editada conserva 50 m2, y otra charca no editada sí sigue la ley nueva
    """
    e = given_cli_field(w, "ref", days=DAYS)
    when_run_until(w, EDIT_DAY, engine=e)
    victim, other = _ids(w, e)[:2]
    # the fixture pools lie outside the map: the victim is first put inside it (an edit checks the position it keeps)
    when_edit(w, "charca", victim, {"pos_x_m": IN_MAP[0], "pos_y_m": IN_MAP[1]}, engine=e)
    then_accepted(w)
    when_edit(w, "charca", victim, {"area_m2": 50.0}, engine=e)
    then_accepted(w)
    before_other = _pools(w, e)[other]["area_m2"]
    when_change_constant(w, "pools.area_ln_mu", 2.5, engine=e)
    then_accepted(w)
    when_run_until(w, EDIT_DAY + 1, engine=e)
    after = _pools(w, e)
    assert after[victim]["area_m2"] == 50.0, after[victim]["area_m2"]
    assert after[other]["area_m2"] != before_other, "the law did not reach a pool the user did not edit"


def test_user_edited_position_survives_removal_by_n0_zero_and_restoration(w):
    """Dado el campo con la ruta de charcas, ejecutado 2 días
    Cuando muevo una charca aleatoria a (3500, 4500), pongo n0 a 0 (se retira) y vuelvo a 800 (se restaura)
    Entonces la charca vuelve con la posición que le di, no con la derivada
    """
    e = given_cli_field(w, "ref", days=DAYS)
    when_run_until(w, EDIT_DAY, engine=e)
    victim = _first_random(w, e)
    when_edit(w, "charca", victim, {"pos_x_m": IN_MAP[0], "pos_y_m": IN_MAP[1]}, engine=e)
    then_accepted(w)
    when_change_constant(w, "pools.n0_per_km2", 0.0, engine=e)
    then_accepted(w)
    when_run_until(w, EDIT_DAY + 1, engine=e)
    assert victim not in _ids(w, e), "n0 = 0 must take the random pool away"
    when_change_constant(w, "pools.n0_per_km2", 800.0, engine=e)
    then_accepted(w)
    when_run_until(w, EDIT_DAY + 2, engine=e)
    back = _pools(w, e)[victim]
    assert (back["pos_x_m"], back["pos_y_m"]) == IN_MAP, (back["pos_x_m"], back["pos_y_m"])


def test_returning_from_n0_zero_to_800_does_not_bring_the_cohorts_back(w):
    """Dado una charca aleatoria con una cohorte de huevos (50), que retiro con n0 = 0
    Cuando vuelvo a n0 = 800 y la charca se restaura
    Entonces la charca vuelve, pero la cohorte no: las cohortes se pierden al retirar la charca (documentado en
    PoolRuntime::refresh_registry)
    """
    e = given_cli_field(w, "ref", days=DAYS)
    when_run_until(w, EDIT_DAY, engine=e)
    victim = _first_random(w, e)
    when_add(w, "cohorte", {"pool": victim, "n": 50, "stage": "huevo"}, engine=e)
    then_accepted(w)
    when_change_constant(w, "pools.n0_per_km2", 0.0, engine=e)
    then_accepted(w)
    when_run_until(w, EDIT_DAY + 1, engine=e)
    when_change_constant(w, "pools.n0_per_km2", 800.0, engine=e)
    then_accepted(w)
    when_run_until(w, EDIT_DAY + 2, engine=e)
    assert victim in _ids(w, e), "the pool derived again must come back"
    cohorts = when_read(w, "cohortes", engine=e)["items"]
    assert not [c for c in cohorts if c["pool"] == victim], "the cohorts of a removed pool must not come back"


# ------------------------------------------------- a pool the user added or removed ---
def test_user_pool_added_then_removed_is_not_touched_by_the_pool_law(w):
    """Dado el campo con la ruta de charcas, ejecutado 2 días
    Cuando añado una charca de usuario, cambio n0 (0 y luego 1600) y después la borro y vuelvo a cambiar n0
    Entonces mientras existe conserva su área, y una vez borrada no vuelve con la ley
    """
    e = given_cli_field(w, "ref", days=DAYS)
    when_run_until(w, EDIT_DAY, engine=e)
    uid = when_add(w, "charca", {"pos_x_m": 4500.0, "pos_y_m": 4500.0, "area_m2": 50.0, "type": "permanent"},
                   engine=e)["id"]
    then_accepted(w)
    when_change_constant(w, "pools.n0_per_km2", 0.0, engine=e)
    then_accepted(w)
    when_run_until(w, EDIT_DAY + 1, engine=e)
    assert _pools(w, e)[uid]["area_m2"] == 50.0, "the pool law took a pool the user added"
    when_remove(w, "charca", uid, engine=e)
    then_accepted(w)
    when_change_constant(w, "pools.n0_per_km2", 1600.0, engine=e)
    then_accepted(w)
    when_run_until(w, EDIT_DAY + 2, engine=e)
    assert uid not in _ids(w, e), "a removed user pool came back with the pool law"


# ----------------------------------------------- one cell convention, south row included ---
def _cli_on_a_taller_aoi(w, name, out_dir):
    """The command line on the tiny environment (8 x 8 cells) with an AOI of 9 rows of 1 km: the pools are indexed on
    the grid of the environment, and the AOI accepts positions up to 9 km north."""
    args = ["--aoi", "state-api", "--bbox", "0.0,0.0,0.0719,0.0810", "--resolution-m", "1000",
            "--env", str(w.sut._fx / "tiny_env.nc"),
            "--lc-class-fractions", str(w.sut._fx / "tiny_lc_class_fractions_100m.nc"),
            "--days", "3", "--seed", "7", "--year", "2024", "--month", "6",
            "--heuristic-mode", "oracle", "--output", str(out_dir / "ref.tif")]
    w.sut._engines[name] = w.sut._call(lambda: w.sut._m.create_engine_cli(args))
    w.engines.append(name)
    return name


def test_a_pool_on_the_south_row_is_in_the_grid_and_takes_the_cell_of_the_convention(w, tmp_path):
    """Dado un AOI de 9 filas de 1 km y un campo ambiental de 8 x 8 celdas (la rejilla de las charcas)
    Cuando añado una charca en y = 500 m y edito otra a y = 500 m
    Entonces ambas están en la última fila de la rejilla (la del sur), con la celda de la convención (aoi.hpp), y en
    y = 0 m el punto queda fuera del mapa (el borde sur no pertenece al mapa)
    """
    e = _cli_on_a_taller_aoi(w, "taller", tmp_path)
    r = when_add(w, "charca", {"pos_x_m": 4500.0, "pos_y_m": 500.0, "area_m2": 50.0, "type": "permanent"}, engine=e)
    then_accepted(w)
    assert tuple(when_read_one(w, "charca", r["id"], engine=e)["cell"]) == (7, 4)
    victim = _ids(w, e)[0]
    when_edit(w, "charca", victim, {"pos_x_m": 2500.0, "pos_y_m": 500.0}, engine=e)
    then_accepted(w)
    assert tuple(_pools(w, e)[victim]["cell"]) == (7, 2)
    when_add(w, "charca", {"pos_x_m": 4500.0, "pos_y_m": 0.0, "area_m2": 50.0, "type": "permanent"}, engine=e)
    then_rejected(w, "OUT_OF_MAP")


# ------------------------------------------------- pools given one by one ---
@pytest.mark.parametrize("path", ["pools.n0_per_km2", "pools.area_ln_mu", "pools.area_ln_sigma",
                                  "pools.area_min_m2", "pools.area_max_m2", "pools.area_xi_correlation",
                                  "pools.shoreline_width_m", "pools.water_block_min_fraction"])
def test_a_pool_constant_is_refused_when_the_pools_were_given_one_by_one(w, path):
    """Dado el campo de referencia, cuyas charcas son explícitas (escenario, no artefacto)
    Cuando edito una constante de la ley de charcas
    Entonces se rechaza como solo lectura, con el motivo de que la ley no las genera, y el valor no cambia
    """
    e = given_reference_field(w, seed=7, days=2, name="ref")
    old = when_read(w, "constantes", {"path": path}, engine=e)["value"]
    when_change_constant(w, path, old * 2 + 1 if old else 1.0, engine=e)
    then_rejected(w, "READ_ONLY")
    assert w.error.detail == ("the pools were given one by one (no pool artefact): the pool law does not generate them"), \
        w.error.detail
    assert when_read(w, "constantes", {"path": path}, engine=e)["value"] == old
