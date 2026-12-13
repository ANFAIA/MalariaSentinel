"""The species constants: the active row is the one the engine reads, an edit of a list reaches the configuration,
the rows that nothing reads are refused with their reason, and the constants that are effective only under a
condition take effect when that condition holds (plan abm-state-api, group 5 and 6, 2026-12-11).

An accepted edit must have an effect: a constant is either edited with effect (the complete state differs from the
run without the edit, from the next day boundary on), or refused as READ_ONLY with the reason.
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest

from abm_state_dsl import *  # noqa: F401,F403

ACTIVE = "coluzzii"          # species.default_species of the model configuration
OTHER_ROWS = ("arabiensis", "funestus", "gambiae_ss", "melas", "stephensi")
EDIT_DAY = 2
UNUSED_REASON = "no reader of it reaches the state or an output"
INACTIVE_REASON = "only the active species is read; this species is not active"
DEFAULT_REASON = "the active species is chosen when the process loads the configuration"
PREF_REASON = ("cattle, goat, sheep and wildlife preferences are read only while the engine is built "
               "(host-weighted seeding): only pref.human can change now")
FOREST_REASON = "no pool type reads the forest weight: only the five pool types read the neutral weights"


def _field(w, name, spec):
    """A field from a spec the vocabulary does not express yet (a salinity environment): the engine is registered
    with the driver like any other."""
    w.sut._engines[name] = w.sut._call(lambda: w.sut._m.create_engine_cli(w.sut._world_config(spec)))
    w.engines.append(name)
    return name


def then_refused_because(w, reason: str) -> None:
    """The order is refused as read-only (`solo lectura`) and the engine gave `reason` as the cause."""
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert reason in w.error.detail, f"the reason is {w.error.detail!r}, expected {reason!r}"


def _edited_and_control(w, make, path, value, days, edit_day=EDIT_DAY):
    """Two fields with the same seed: the edited one takes `path` = `value` at `edit_day`, and both run on to the
    end. Returns the complete state of each."""
    a = make("edited")
    b = make("control")
    for engine in (a, b):
        when_run_until(w, edit_day, engine=engine)
    when_change_constant(w, path, value, engine=a)
    then_accepted(w)
    for engine in (a, b):
        when_run_until(w, days, engine=engine)
    return dump_state(w, a), dump_state(w, b)


def _salinity_env(psu: float) -> str:
    """The reference environment with a uniform salinity (the fixture has none: its salinity is 0, fresh water)."""
    out = Path(tempfile.gettempdir()) / f"abm_state_api_env_salinity_{psu:g}.nc"
    if not out.exists():
        import netCDF4

        fixtures = Path(__file__).resolve().parents[2] / "src" / "mal_core" / "abm" / "tests" / "fixtures"
        tmp = out.with_suffix(".tmp.nc")
        shutil.copy(fixtures / "tiny_env.nc", tmp)
        with netCDF4.Dataset(tmp, "r+") as ds:
            ds.variables["salinity_ppt"][:] = psu
        tmp.replace(out)
    return str(out)


# ------------------------------------------------------------- the list edit ---
def test_a_list_edit_of_the_host_preferences_reaches_the_configuration(w):
    """Dado el campo de referencia
    Cuando edito la preferencia de hospedador (pref) del activo con una lista
    Entonces la edición se acepta y la configuración guarda la lista (no ceros)
    """
    given_reference_field(w, seed=7)
    new = [0.9, 0.005, 0.003, 0.001, 0.001]        # only pref.human moves; the other hosts keep their values
    when_change_constant(w, "species.active.pref", new)
    then_accepted(w)
    assert when_read(w, "constantes", {"path": "species.active.pref"})["value"] == pytest.approx(new)


def test_a_list_edit_of_the_cattle_preference_is_refused(w):
    """Dado el campo de referencia
    Cuando edito la lista de preferencias cambiando la preferencia de ganado (la leen solo al construir el motor)
    Entonces se rechaza como solo lectura con el motivo, y el valor no cambia
    """
    given_reference_field(w, seed=7)
    old = when_read(w, "constantes", {"path": "species.active.pref"})["value"]
    new = [old[0], old[1] + 0.1, old[2], old[3], old[4]]
    when_change_constant(w, "species.active.pref", new)
    then_refused_because(w, PREF_REASON)
    assert when_read(w, "constantes", {"path": "species.active.pref"})["value"] == old


def test_a_list_edit_of_the_neutral_weights_reaches_the_configuration(w):
    """Dado el campo de referencia
    Cuando edito los pesos neutros de las zonas (la lista de seis zonas, en orden de zona) con el bosque sin cambio
    Entonces la edición se acepta y la configuración guarda la lista (antes se rechazaba con WRONG_VALUE)
    """
    given_reference_field(w, seed=7)
    new = [0.05, 0.05, 0.05, 0.8, 0.05, 0.0]      # the forest weight (sixth) is 0 in the configuration
    when_change_constant(w, "species.neutral.weights", new)
    then_accepted(w)
    assert when_read(w, "constantes", {"path": "species.neutral.weights"})["value"] == pytest.approx(new)


def test_a_neutral_weight_with_no_pool_type_is_refused(w):
    """Dado el campo de referencia
    Cuando edito el peso de la sexta zona (bosque), que ningún tipo de charca lee
    Entonces se rechaza como solo lectura con el motivo
    """
    given_reference_field(w, seed=7)
    old = when_read(w, "constantes", {"path": "species.neutral.weights"})["value"]
    new = list(old)
    new[5] = old[5] + 0.1
    when_change_constant(w, "species.neutral.weights", new)
    then_refused_because(w, FOREST_REASON)


# --------------------------------------------------------- the weights of a row ---
@pytest.mark.parametrize("path", ["species.active.weights", f"species.{ACTIVE}.weights",
                                  f"species.stephensi.weights"])
def test_the_zone_weights_of_a_species_row_are_refused_as_unused(w, path):
    """Dado el campo de referencia
    Cuando edito los pesos de hábitat de una fila de especie (ningún lector los usa)
    Entonces se rechaza como solo lectura con el motivo de constante sin lector
    """
    given_reference_field(w, seed=7)
    when_change_constant(w, path, [0.25, 0.25, 0.25, 0.125, 0.125, 0.0])
    then_refused_because(w, UNUSED_REASON)


# ------------------------------------------------- the rows that are not active ---
def test_an_edit_of_an_inactive_species_row_is_refused(w):
    """Dado el campo de referencia, con la especie activa coluzzii
    Cuando edito una constante de otra fila (stephensi, que el motor no lee)
    Entonces se rechaza como solo lectura, y el valor no cambia
    """
    given_reference_field(w, seed=7)
    old = when_read(w, "constantes", {"path": "species.stephensi.plume_memory_s"})["value"]
    when_change_constant(w, "species.stephensi.plume_memory_s", old + 0.5)
    then_refused_because(w, INACTIVE_REASON)
    assert when_read(w, "constantes", {"path": "species.stephensi.plume_memory_s"})["value"] == old


@pytest.mark.parametrize("row", OTHER_ROWS)
def test_every_other_row_is_refused_when_it_is_not_the_active_one(w, row):
    """Dado el campo de referencia, con la especie activa coluzzii
    Cuando edito una constante editable de cada otra fila
    Entonces se rechaza como solo lectura con el motivo de especie no activa
    """
    given_reference_field(w, seed=7)
    old = when_read(w, "constantes", {"path": f"species.{row}.flight_speed_ms"})["value"]
    when_change_constant(w, f"species.{row}.flight_speed_ms", old * 2)
    then_refused_because(w, INACTIVE_REASON)


def test_the_row_of_the_active_species_behaves_like_the_active_alias(w):
    """Dado el campo de referencia
    Cuando edito la fila de la especie activa (species.coluzzii.*) y luego species.active.* del mismo parámetro
    Entonces ambas ediciones se aceptan, y las dos lecturas dan el mismo valor (una sola fuente)
    """
    given_reference_field(w, seed=7)
    when_change_constant(w, f"species.{ACTIVE}.plume_memory_s", 0.6)
    then_accepted(w)
    assert when_read(w, "constantes", {"path": "species.active.plume_memory_s"})["value"] == 0.6
    when_change_constant(w, "species.active.plume_memory_s", 0.65)
    then_accepted(w)
    assert when_read(w, "constantes", {"path": f"species.{ACTIVE}.plume_memory_s"})["value"] == 0.65


# ------------------------------------------------------------ the unused rows ---
UNUSED_ACTIVE = ["aestivation_supported", "anemotaxis_rule", "wind_reference", "arrested_daily_survival",
                 "blood_meal_refractory_days", "blood_meal_size_ul", "blood_meal_target_ul", "eggs_per_ul",
                 "first_cycle_target_ul", "meal_size_min_ul"]


@pytest.mark.parametrize("key", UNUSED_ACTIVE)
def test_an_unused_active_species_constant_is_refused_with_the_reason(w, key):
    """Dado el campo de referencia
    Cuando edito una constante de la fila activa que ningún lector usa
    Entonces se rechaza como solo lectura, con el motivo de constante sin lector, y la fila no tiene lector
    """
    given_reference_field(w, seed=7)
    row = when_read(w, "constantes", {"path": f"species.active.{key}"})
    assert row["unused"] is True
    value = row["value"]
    new = (not value) if isinstance(value, bool) else (value + "x" if isinstance(value, str) else value + 1)
    when_change_constant(w, f"species.active.{key}", new)
    then_refused_because(w, UNUSED_REASON)


@pytest.mark.parametrize("row", (ACTIVE,) + OTHER_ROWS)
def test_the_unused_constants_are_unused_in_every_row(w, row):
    """Dado el campo de referencia
    Cuando leo las constantes sin lector de cada fila de especie
    Entonces las diez están marcadas como sin lector, en las seis filas
    """
    given_reference_field(w, seed=7)
    for key in UNUSED_ACTIVE:
        assert when_read(w, "constantes", {"path": f"species.{row}.{key}"})["unused"] is True, key


# ------------------------------------------------------------- default species ---
def test_the_default_species_is_refused_with_its_reason(w):
    """Dado el campo de referencia
    Cuando edito species.default_species
    Entonces se rechaza como solo lectura con el motivo de carga del proceso, y no cambia
    """
    given_reference_field(w, seed=7)
    when_change_constant(w, "species.default_species", "stephensi")
    then_refused_because(w, DEFAULT_REASON)
    assert when_read(w, "constantes", {"path": "species.default_species"})["value"] == ACTIVE


# ----------------------------------------- constants effective under a condition ---
def test_p_animal_takes_effect_with_hosts_in_the_landscape(w):
    """Dado el campo de referencia con paisaje de hospedadores (la división animal existe)
    Cuando edito p_animal a mitad de la ejecución
    Entonces el estado completo difiere del de control
    """
    a, b = _edited_and_control(w, lambda n: given_reference_field(w, seed=7, days=12, name=n, hosts=True),
                               "species.active.p_animal", 0.3, days=12)
    assert a != b, "editing p_animal changed nothing with hosts"


def test_salinity_takes_effect_with_a_salinity_environment(w):
    """Dado un entorno con salinidad de 10 psu (con salinidad 0 el parámetro no actúa)
    Cuando edito la pendiente de salinidad a mitad de la ejecución
    Entonces el estado completo difiere del de control
    """
    def make(name):
        spec = w.sut._spec("reference", 7, 12)
        spec["env_path"] = _salinity_env(10.0)
        return _field(w, name, spec)

    a, b = _edited_and_control(w, make, "species.active.salinity_slope", 0.5, days=12)
    assert a != b, "editing the salinity slope changed nothing with salinity"


def test_wind_block_threshold_takes_effect_with_wind(w):
    """Dado el campo de referencia con viento uniforme de 3 m/s
    Cuando edito el umbral de bloqueo por viento a mitad de la ejecución
    Entonces el estado completo difiere del de control
    """
    a, b = _edited_and_control(
        w, lambda n: given_reference_field(w, seed=7, days=12, name=n, wind_migration={"u": 3.0, "v": 0.0}),
        "species.active.wind_block_threshold_ms", 100.0, days=12)
    assert a != b, "editing the wind block threshold changed nothing with wind"


def test_activity_weights_take_effect_mid_run(w):
    """Dado el campo de referencia
    Cuando edito el perfil horario de actividad (una lista) a mitad de la ejecución
    Entonces el estado completo difiere del de control
    """
    a, b = _edited_and_control(w, lambda n: given_reference_field(w, seed=7, days=12, name=n),
                               "species.active.activity_weights", [0.0, 0.0, 1.0, 0.0], days=12)
    assert a != b, "editing the activity weights changed nothing"
