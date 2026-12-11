"""The constants of the group 7 (contracts, ingest, pools, version): the pool constants take effect on a run that has a
pool artefact (the pool route of the command line), the ingest sentinel reaches the outputs written after its edit, and
the constants that nothing reads, or that are fixed once the engine is built, are refused as read-only with the reason
(plan abm-state-api, group 7).

Three kinds of check:
- an effective pool constant is edited at day 2 of a run (stopped) and the complete state must differ from the same run
  without the edit (same seed); the registry is derived again at the day boundary: pools are added, removed, restored
  and their area and persistence threshold follow the constant;
- the nodata sentinel of ingest is written into the sidecar of the outputs written after the edit;
- a constant no reader takes, or that the engine fixes when it is built, is refused as read-only with the reason.
"""
from __future__ import annotations

import json

import pytest

from abm_state_dsl import *  # noqa: F401,F403

EDIT_DAY = 2
DAYS = 12


def _cli_pair(w, days=DAYS):
    """Two engines of the command line on the reference field (the pool route: the artefact is the fixture)."""
    return given_cli_field(w, "edited", days=days), given_cli_field(w, "control", days=days)


def _run_edit_control(w, path, value, days=DAYS, edit_day=EDIT_DAY):
    """`path` = `value` at `edit_day` on one engine; both run on to `days`. Returns the states (edited, control)."""
    edited, control = _cli_pair(w, days=days)
    for name in (edited, control):
        when_run_until(w, edit_day, engine=name)
    when_change_constant(w, path, value, engine=edited)
    then_accepted(w)
    for name in (edited, control):
        when_run_until(w, days, engine=name)
    return edited, control


def _pool_ids(w, engine):
    return [p["id"] for p in when_read(w, "charcas", engine=engine)["items"]]


# ---------------------------------------------- effective: pools ---
@pytest.mark.parametrize("path,value", [
    ("pools.n0_per_km2", 1600.0),           # from 800: the candidate sites double, so the pools that are added count
    ("pools.area_ln_mu", 2.5),              # from 1.34: the areas move up (the derived area of every random pool)
    ("pools.area_ln_sigma", 0.2),           # from its default: the spread of the areas
    ("pools.area_min_m2", 5.0),             # from 0.02: the areas below 5 m2 are raised
    ("pools.area_max_m2", 2.0),             # from 100: the areas above 2 m2 are cut
    ("pools.area_xi_correlation", 0.0),     # from 0.9: the persistence thresholds (xi) are drawn again
    ("pools.shoreline_width_m", 5.0),       # from 0.5: the area of the permanent pools (shore strip)
    ("pools.water_block_min_fraction", 0.5),  # from 0.01: the block with 1 flooded pixel loses its permanent pool
], ids=lambda p: p if isinstance(p, str) and "." in p else str(p)[:12])
def test_extra_pool_constant_counts_when_edited_mid_run(w, path, value):
    """Extra — an edited pool constant counts from the next day boundary: the registry is derived again

    Dado el campo de referencia con la ruta de charcas (artefacto), ejecutado 2 días
    Cuando edito la constante de las charcas al día 2 y continúo hasta el día 12
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited, control = _run_edit_control(w, path, value)
    assert dump_state(w, edited) != dump_state(w, control), f"editing {path} changed nothing"


def test_extra_n0_edited_mid_run_adds_the_pools_that_it_derives(w):
    """Extra — a higher density of candidate sites adds pools (new ids, dry until the next water state)

    Dado el campo de referencia con la ruta de charcas
    Cuando la densidad n0 pasa de 800 a 1600 al día 2
    Entonces hay más charcas que en la ejecución sin editar, y las que existían siguen con su identidad
    """
    edited, control = _run_edit_control(w, "pools.n0_per_km2", 1600.0)
    before_edit = _pool_ids(w, control)
    after = _pool_ids(w, edited)
    assert len(after) > len(before_edit), (len(after), len(before_edit))
    assert set(before_edit) <= set(after)


def test_extra_n0_edited_to_zero_removes_the_random_pools_and_their_cohorts(w):
    """Extra — the pools the configuration no longer derives are removed, with their cohorts

    Dado el campo de referencia con la ruta de charcas
    Cuando la densidad n0 pasa a 0 al día 2 (no hay charcas aleatorias)
    Entonces las charcas que quedan son las permanentes, y ninguna cohorte apunta a una charca retirada
    """
    edited, control = _run_edit_control(w, "pools.n0_per_km2", 0.0)
    kept = set(_pool_ids(w, edited))
    assert kept < set(_pool_ids(w, control))
    cohorts = when_read(w, "cohortes", engine=edited)["items"]
    assert all(c["pool"] in kept for c in cohorts), "a cohort still points to a removed pool"


def test_extra_n0_restored_after_removal_derives_the_same_pools_again(w):
    """Extra — a pool that the configuration derives again comes back under its own identity

    Dado el campo de referencia con la ruta de charcas
    Cuando la densidad n0 pasa a 0 al día 2 y vuelve a 800 al día 4
    Entonces el número de charcas vivas es el de la ejecución sin editar
    """
    edited, control = _cli_pair(w)
    for name in (edited, control):
        when_run_until(w, EDIT_DAY, engine=name)
    when_change_constant(w, "pools.n0_per_km2", 0.0, engine=edited)
    then_accepted(w)
    when_run_until(w, EDIT_DAY + 2, engine=edited)
    when_change_constant(w, "pools.n0_per_km2", 800.0, engine=edited)
    then_accepted(w)
    for name in (edited, control):
        when_run_until(w, DAYS, engine=name)
    assert len(_pool_ids(w, edited)) == len(_pool_ids(w, control))


def test_extra_pool_constant_at_its_current_value_changes_nothing(w):
    """Extra — an edit to the value the constant already has derives the same registry

    Dado el campo de referencia con la ruta de charcas
    Cuando edito la densidad n0 a su valor actual (800) al día 2
    Entonces el estado completo es el de la ejecución sin editar
    """
    edited, control = _run_edit_control(w, "pools.n0_per_km2", 800.0)
    assert dump_state(w, edited) == dump_state(w, control)


def test_extra_a_removed_pool_stays_removed_when_the_configuration_changes(w):
    """Extra — a pool the state API removed is not brought back by a derivation

    Dado el campo de referencia con la ruta de charcas
    Cuando retiro una charca al día 2 y edito la densidad n0 al día 2
    Entonces la charca retirada no vuelve a aparecer entre las vivas
    """
    edited, _control = _cli_pair(w)
    when_run_until(w, EDIT_DAY, engine=edited)
    victim = _pool_ids(w, edited)[0]
    when_remove(w, "charca", victim, engine=edited)
    then_accepted(w)
    when_change_constant(w, "pools.n0_per_km2", 1600.0, engine=edited)
    then_accepted(w)
    when_run_until(w, EDIT_DAY + 1, engine=edited)
    assert victim not in _pool_ids(w, edited)


# ----------------------------------------------- not editable: pools ---
def test_extra_block_degrees_is_refused_as_the_identity_of_the_artefact(w):
    """Extra — the block size is the identity of the artefact: it is refused, with the reason

    Dado el campo de referencia con la ruta de charcas
    Cuando edito el tamaño del bloque
    Entonces se rechaza como solo lectura, con el motivo de identidad del artefacto
    """
    name = given_cli_field(w, "ref", days=2)
    when_change_constant(w, "pools.block_degrees", 0.001, engine=name)
    then_rejected(w, "READ_ONLY")
    assert "identity of the artefact" in w.error.detail, w.error.detail


# --------------------------------------------------- ingest: sentinel ---
def _cli_with_output(w, name, out_dir, days=3):
    args = ["--aoi", "state-api", "--bbox", ",".join(map(str, w.sut._BBOX)), "--resolution-m", "1000",
            "--env", str(w.sut._fx / "tiny_env.nc"),
            "--lc-class-fractions", str(w.sut._fx / "tiny_lc_class_fractions_100m.nc"),
            "--days", str(days), "--seed", "7", "--year", "2024", "--month", "6",
            "--heuristic-mode", "oracle", "--output", str(out_dir / "ref.tif")]
    w.sut._engines[name] = w.sut._call(lambda: w.sut._m.create_engine_cli(args))
    w.engines.append(name)
    return name


def test_extra_nodata_sentinel_edited_counts_for_the_outputs_written_after_it(w, tmp_path):
    """Extra — the nodata sentinel is stamped on the outputs written after the edit (sidecar `nodata`)

    Dado el campo de la línea de órdenes ejecutado 2 días
    Cuando edito ingest.nodata_sentinel a -1234 y escribo las salidas
    Entonces el sidecar del estado dice nodata -1234 (y sin editar dice -9999)
    """
    (tmp_path / "e").mkdir()
    (tmp_path / "c").mkdir()
    edited = _cli_with_output(w, "edited", tmp_path / "e")
    control = _cli_with_output(w, "control", tmp_path / "c")
    when_run_until(w, 2, engine=edited)
    when_run_until(w, 2, engine=control)
    when_change_constant(w, "ingest.nodata_sentinel", -1234.0, engine=edited)
    then_accepted(w)
    w.sut._call(lambda: w.sut._engines[edited].write_outputs())
    w.sut._call(lambda: w.sut._engines[control].write_outputs())
    assert json.loads((tmp_path / "e" / "ref.json").read_text())["nodata"] == -1234.0
    assert json.loads((tmp_path / "c" / "ref.json").read_text())["nodata"] == -9999.0


# --------------------------------------------- refused: read by nothing / fixed at build ---
@pytest.mark.parametrize("path,value,reason", [
    ("ingest.residential_from_indoor_frac", 0.5, "no reader of it reaches the state or an output"),
    ("version", 2, "no reader of it reaches the state or an output"),
    ("ingest.cell_size_hint_m", 500, "the grid is built with the resolution of the AOI when the engine is built"),
    ("contracts.habitat", "5.0", "chosen when the engine is built"),
    ("contracts.cogs_state", "5.0", "the version is written into the sidecar of every output"),
    ("contracts.env_nc", "5.0", "read by the Python pipeline"),
    ("ingest.nodata_sentinel_int", -9999, "read by the Python pipeline"),
], ids=lambda p: p if isinstance(p, str) and "." in p else str(p)[:20])
def test_extra_a_constant_the_engine_does_not_take_is_refused_with_its_reason(w, path, value, reason):
    """Extra — a constant the engine does not take at an edit is refused as read-only, with its reason

    Dado el campo de la línea de órdenes
    Cuando edito la constante (que no llega al estado ni a la salida, o se fija al construir)
    Entonces se rechaza como solo lectura, con el motivo, y su valor no cambia
    """
    name = given_cli_field(w, "ref", days=2)
    old = when_read(w, "constantes", {"path": path}, engine=name)["value"]
    when_change_constant(w, path, value, engine=name)
    then_rejected(w, "READ_ONLY")
    assert reason in w.error.detail, w.error.detail
    assert when_read(w, "constantes", {"path": path}, engine=name)["value"] == old
