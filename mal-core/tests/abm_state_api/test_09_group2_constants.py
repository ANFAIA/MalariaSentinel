"""Extra checks (not scenarios): the constants of the dispersal, gonotrophic, pluvial and integration sections
take effect when edited during a run, and the edits the engine cannot use are refused (plan abm-state-api §14,
2026-12-11).

Each constant is exercised by a field that really reaches its use: wind-driven dispersal needs a wind field
(`wind_migration`), January, gravid females and the night hours; the pluvial state needs pools with a drying
threshold and a moisture that follows the rain. For each one the same run is made with and without the edit;
the complete state must differ from the next day boundary on.
"""
from __future__ import annotations

import pytest

from abm_state_dsl import *  # noqa: F401,F403

EDIT_DAY = 2
DAYS = 20
# The wind migrants of the reference field leave the 8 km map within days: after day 12 their positions are no
# longer read (outside the map), so the dispersal checks run to day 12, where the migrants are still on the map.
DIS_DAYS = 12
WIND = {"u": 3.0, "v": 0.0}      # m/s, above the 0.1 m/s threshold of the wind migration
GRAVID = [{"x": 3000.0 + 60.0 * (i % 10), "y": 3000.0 + 60.0 * (i // 10), "sex": "female",
           "inseminated": True, "state": "GRAVID"} for i in range(100)]


def _field(w, name, spec):
    """A field from a spec the vocabulary does not express yet (a drying pool threshold, moisture that
    follows the rain): the engine is registered with the driver like any other."""
    w.sut._engines[name] = w.sut._call(lambda: w.sut._m.create_engine_cli(w.sut._world_config(spec)))
    w.engines.append(name)
    return name


def _edited_and_control(w, make, path, value, edit_day=EDIT_DAY, days=DAYS):
    """Two fields with the same seed: the edited one takes `path` = `value` at `edit_day` (stopped), and both
    run on to the end. Returns the complete state of each."""
    a = make("edited")
    b = make("control")
    for engine in (a, b):
        when_run_until(w, edit_day, engine=engine)
    when_change_constant(w, path, value, engine=a)
    then_accepted(w)
    for engine in (a, b):
        when_run_until(w, days, engine=engine)
    return dump_state(w, a), dump_state(w, b)


def _windy_gravid(w, name, days=DIS_DAYS, **options):
    return given_reference_field(w, seed=7, days=days, name=name, wind_migration=WIND,
                                 seeding={"adults": GRAVID}, **options)


# ---------------------------------------------------------------- dispersal ---
DISPERSAL = [
    ("dispersal.wind_migration_prob", 0.0, "the daily probability of wind migration"),
    ("dispersal.wind_flight_hours", 0.0, "the hours of wind-driven flight"),
    ("dispersal.wind_self_speed_ms", 0.0, "the own speed added to the wind"),
    ("dispersal.wind_survival", 1.0, "the survival during wind migration"),
    ("dispersal.night_start_hour", 21, "the start of the night window (the flight hour falls outside it)"),
    ("dispersal.night_end_hour", 19, "the end of the night window (the flight hour falls outside it)"),
    ("dispersal.flight_hour", 12, "the hour at which the day's dispersal is computed (a daytime hour)"),
]


@pytest.mark.parametrize("path,value,why", DISPERSAL, ids=[c[0] for c in DISPERSAL])
def test_extra_dispersal_constant_counts_for_windy_gravid_females_at_night(w, path, value, why):
    """Extra — an edited dispersal constant counts for the gravid females that migrate with the wind

    Dado el campo de referencia con un viento uniforme de 3 m/s, enero y 100 hembras grávidas inseminadas
    Cuando edito la constante a mitad de la ejecución (día 2) y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar (%s)
    """ % why
    edited, control = _edited_and_control(w, lambda n: _windy_gravid(w, n), path, value, days=DIS_DAYS)
    assert edited != control, f"editing {path} changed nothing"


def test_extra_wind_field_of_the_api_moves_the_gravid_females(w):
    """Extra — the wind field given to the state API is the one the engine uses

    Dado el campo de referencia con las 100 hembras grávidas, con y sin viento uniforme de 3 m/s
    Cuando continúo la ejecución
    Entonces el estado completo difiere: el viento llega al motor (no es solo el valor de las constantes)
    """
    windy = _windy_gravid(w, "windy")
    calm = given_reference_field(w, seed=7, days=DIS_DAYS, name="calm", seeding={"adults": GRAVID})
    for e in (windy, calm):
        when_run_until(w, DIS_DAYS, engine=e)
    assert dump_state(w, windy) != dump_state(w, calm), "the wind field given to the API had no effect"


# -------------------------------------------------------------- gonotrophic ---
@pytest.mark.parametrize("path,value", [
    ("gonotrophic.egg_batch_min", 150),     # above the mean of the batch, so the floor binds
    ("gonotrophic.egg_batch_max", 100),     # below the mean, so the cap binds
], ids=["egg_batch_min", "egg_batch_max"])
def test_extra_egg_batch_bound_counts_when_the_batch_draw_reaches_it(w, path, value):
    """Extra — an edited bound of the egg batch counts when the draw reaches it

    Dado el campo de referencia, con hembras inseminadas que ponen huevos en los días siguientes
    Cuando cambio la cota del lote de huevos a mitad de la ejecución (día 2) y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited, control = _edited_and_control(
        w, lambda n: given_reference_field(w, seed=7, days=DAYS, name=n), path, value, days=12)
    assert edited != control, f"editing {path} changed nothing"


# ----------------------------------------------------------------- pluvial ---
def _dry_pools_field(w, name):
    """Reference field with pools of drying threshold 0.3, and no rain in the cells of the pools from day 1."""
    field = _field(w, name, _dynamic_pools_spec(w))
    for cell in [p["cell"] for p in when_read(w, "charcas", engine=field)["items"]]:
        when_override_forcing(w, 1, cell, "rain_mm", 0.0, engine=field)
    return field


def _dynamic_pools_spec(w):
    """Reference field whose moisture follows the climate rain and whose pools dry under a threshold xi."""
    spec = w.sut._spec("reference", 7, DAYS)
    spec["z_fixed"] = None
    for pool in spec["pools"]:
        pool["xi"] = 0.3
    return spec


@pytest.mark.parametrize("path,value,why", [
    ("pluvial.delta_days", 4.0, "the time step of the moisture update"),
    ("pluvial.dry_memory_days", 0.5, "the dry memory of the pools"),
    ("pluvial.rain_scale_mm", 50.0, "the rain scale of the moisture response"),
], ids=["delta_days", "dry_memory_days", "rain_scale_mm"])
def test_extra_pluvial_constant_counts_in_the_moisture_of_the_pools(w, path, value, why):
    """Extra — an edited pluvial constant counts in the moisture of pools with a drying threshold

    Dado un campo con la humedad siguiendo la lluvia del clima y charcas con umbral de secado xi = 0.3
    Cuando edito la constante a mitad de la ejecución (día 2) y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar (%s)
    """ % why
    edited, control = _edited_and_control(
        w, lambda n: _field(w, n, _dynamic_pools_spec(w)), path, value)
    assert edited != control, f"editing {path} changed nothing"


def test_extra_pluvial_cold_start_counts_when_edited_before_the_first_day(w):
    """Extra — the cold start of the pluvial state counts when it is edited before the first day

    The pools sit in cells whose rain is zero from day 1 (both fields alike), so their moisture is only the
    cold start decaying: 0.8 in the edited field, 0 in the control. Their drying threshold (xi = 0.3) is crossed
    on day 2 in the edited field only, and the pools then differ.

    Dado un campo con charcas de umbral de secado 0.3 en celdas sin lluvia desde el día 1
    Cuando edito pluvial.cold_start_z = 0.8 antes del primer día y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited = _dry_pools_field(w, "edited")
    control = _dry_pools_field(w, "control")
    when_change_constant(w, "pluvial.cold_start_z", 0.8, engine=edited)
    then_accepted(w)
    for e in (edited, control):
        when_run_until(w, DAYS, engine=e)
    assert dump_state(w, edited) != dump_state(w, control), "the cold start edited before day 1 changed nothing"


def test_extra_pluvial_cold_start_is_refused_read_only_after_the_first_day(w):
    """Extra — the cold start is an initial condition: once a day is completed an edit is refused

    Dado el campo de referencia tras completar un día
    Cuando edito pluvial.cold_start_z
    Entonces se rechaza como solo lectura, con la razón de condición inicial, y el valor no cambia
    """
    name = given_reference_field(w, seed=7)
    when_run_until(w, 1)
    before = when_read(w, "constantes", {"path": "pluvial.cold_start_z"})["value"]
    when_change_constant(w, "pluvial.cold_start_z", 0.8)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == "initial condition: only before the first day"
    assert when_read(w, "constantes", {"path": "pluvial.cold_start_z"})["value"] == before


def test_extra_pluvial_cold_start_is_marked_as_an_initial_condition_in_the_inventory(w):
    """Extra — the inventory says which constants are initial conditions and which are read by Python only

    Dado el campo de referencia detenido
    Cuando leo el inventario de constantes
    Entonces pluvial.cold_start_z es condición inicial, y gonotrophic.feeding_success_rate es solo Python
    """
    given_reference_field(w, seed=7)
    cold = when_read(w, "constantes", {"path": "pluvial.cold_start_z"})
    feeding = when_read(w, "constantes", {"path": "gonotrophic.feeding_success_rate"})
    assert cold["initial_condition"] is True and cold["python_only"] is False and cold["unused"] is False
    assert feeding["python_only"] is True and feeding["unused"] is False and feeding["initial_condition"] is False


def test_extra_constant_read_by_python_only_is_refused_with_the_reason(w):
    """Extra — a constant only the Python pipeline reads is refused on edit, saying so

    Dado el campo de referencia detenido
    Cuando edito gonotrophic.feeding_success_rate (la lee tools/equilibrium_check.py, no el motor)
    Entonces se rechaza como solo lectura con la razón «read by the Python pipeline, not by the engine»
    """
    given_reference_field(w, seed=7)
    when_change_constant(w, "gonotrophic.feeding_success_rate", 0.5)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == "read by the Python pipeline, not by the engine"


@pytest.mark.parametrize("path", [
    "integration.directed_flight_budget_h",
    "integration.plume_memory_s",
], ids=lambda p: p)
def test_extra_shadowed_integration_constant_is_refused_as_unused(w, path):
    """Extra — an integration constant the species row overrides is unused and refused on edit

    The engine copies the value and then takes the species row instead (host_cascade.cpp, "the species row wins"),
    so no computation reads the integration value. The species row is the one that counts.

    Dado el campo de referencia detenido
    Cuando edito una constante de integración que la fila de especie sustituye
    Entonces se rechaza como solo lectura
    """
    given_reference_field(w, seed=7)
    when_change_constant(w, path, 1.0)
    then_rejected(w, "READ_ONLY")


@pytest.mark.parametrize("path", ["geodesy.metres_per_deg_lat"], ids=lambda p: p)
def test_extra_derived_geodesy_constant_is_refused_as_unused(w, path):
    """Extra — the stored metres per degree are derived from the radius and read by nobody

    Dado el campo de referencia detenido
    Cuando edito geodesy.metres_per_deg_lat (el motor usa pi * geodesy.earth_radius_m / 180)
    Entonces se rechaza como solo lectura
    """
    given_reference_field(w, seed=7)
    when_change_constant(w, path, 111000.0)
    then_rejected(w, "READ_ONLY")


@pytest.mark.parametrize("day", [0, 2], ids=["before_day_1", "mid_run"])
def test_extra_earth_radius_is_refused_on_a_built_engine(w, day):
    """Extra — the Earth radius is read only while the engine is built: the cell grid is built from it

    The AOI grid (H, W, the cells of pools, habitat and density) is built at construction from
    kMetresPerDegLat() = pi * geodesy.earth_radius_m / 180. Re-deriving the metres at a day boundary would move
    the positions on a grid that keeps the old size, so the radius is refused on a built engine, before and
    during the run.

    Dado el campo de referencia detenido (antes del día 1, o a mitad de la ejecución)
    Cuando edito geodesy.earth_radius_m
    Entonces se rechaza como solo lectura con la razón «the constant is read only while the engine is built»
    """
    given_reference_field(w, seed=7)
    if day:
        when_run_until(w, day)
    radius = when_read(w, "constantes", {"path": "geodesy.earth_radius_m"})["value"]
    when_change_constant(w, "geodesy.earth_radius_m", radius * 1.5)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == "the constant is read only while the engine is built"
    assert when_read(w, "constantes", {"path": "geodesy.earth_radius_m"})["value"] == radius


def test_extra_default_earth_radius_gives_the_stored_metres_per_degree(w):
    """Extra — with the default radius the derived metres per degree are the stored ones, bit for bit

    Dado el valor por defecto de geodesy.earth_radius_m
    Cuando leo geodesy.metres_per_deg_lat
    Entonces es igual a pi * radio / 180 (el mismo doble, sin redondeo)
    """
    import math
    given_reference_field(w, seed=7)
    radius = when_read(w, "constantes", {"path": "geodesy.earth_radius_m"})["value"]
    stored = when_read(w, "constantes", {"path": "geodesy.metres_per_deg_lat"})["value"]
    assert stored == math.pi * radius / 180.0


# ------------------------------------------------------------- integration ---
def _people_field(w, name):
    return given_reference_field(w, seed=7, days=DAYS, name=name, transmission=True, mobility=True,
                                 immunity=True, people=120, infectious=40)


def test_extra_landing_speed_hold_counts_for_host_landing_by_contact(w):
    """Extra — an edited landing hold time counts for the mosquitoes that land on people

    Dado el campo de referencia con 120 personas (40 infecciosas) y transmisión
    Cuando subo el tiempo de mantenimiento del gate de aterrizaje a 1e4 s a mitad de la ejecución (día 2)
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited, control = _edited_and_control(w, lambda n: _people_field(w, n), "integration.landing_speed_hold_s", 1e4)
    assert edited != control, "editing integration.landing_speed_hold_s changed nothing"


def test_extra_landing_speed_is_refused_as_the_identity_of_the_round_model(w):
    """Extra — the landing speed gate is not implemented: the speed is refused on edit, saying why

    integration.landing_speed_mm_s enters cascade_params_hash (round_model.cpp), the identity of the cascade that
    a trained q is valid for, and the run manifest. No dynamics reads it: the landing gate of host_cascade.cpp uses
    landing_speed_hold_s alone (the speed condition documented in host_cascade.hpp is not implemented). An edit
    would change the cascade identity during a run while the loaded q keeps the old one, so it is refused.

    Dado el campo de referencia con 120 personas (40 infecciosas) y transmisión, en modo oracle
    Cuando subo integration.landing_speed_mm_s a 1e4 mm/s a mitad de la ejecución (día 2)
    Entonces se rechaza como solo lectura con la razón «does not drive the dynamics: ...», y el estado no cambia
    """
    a = _people_field(w, "edited")
    b = _people_field(w, "control")
    for engine in (a, b):
        when_run_until(w, EDIT_DAY, engine=engine)
    when_change_constant(w, "integration.landing_speed_mm_s", 1e4, engine=a)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == (
        "does not drive the dynamics: the speed gate is not implemented; it only enters the cascade parameter "
        "hash that validates the loaded round model")
    for engine in (a, b):
        when_run_until(w, DAYS, engine=engine)
    assert dump_state(w, a) == dump_state(w, b), "the refused edit changed the state"


def test_extra_landing_speed_is_inventoried_as_identity_only(w):
    """Extra — the inventory marks the landing speed as an identity constant, not as unused or python-only

    Dado el campo de referencia detenido
    Cuando leo el inventario de constantes
    Entonces integration.landing_speed_mm_s tiene identity_only = True y unused = False
    """
    given_reference_field(w, seed=7)
    speed = when_read(w, "constantes", {"path": "integration.landing_speed_mm_s"})
    assert speed["identity_only"] is True and speed["unused"] is False and speed["python_only"] is False


def test_extra_phase_durations_count_when_one_phase_is_short(w):
    """Extra — an edited list of phase durations counts for the flight of the phase that gets shorter

    Dado el campo de referencia con 120 personas (40 infecciosas) y transmisión
    Cuando cambio la fase de la tarde a 0.01 h (la lista suma 24 h) a mitad de la ejecución (día 2)
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited, control = _edited_and_control(
        w, lambda n: _people_field(w, n), "integration.phase_duration_hours", [12.0, 0.01, 6.0, 5.99])
    assert edited != control, "editing integration.phase_duration_hours changed nothing"


@pytest.mark.parametrize("value", [[0.0005, 0.0005, 0.0005, 0.0005], [12.0, 4.0, 6.0, 3.0]],
                         ids=["adds_to_0.002h", "adds_to_25h"])
def test_extra_phase_durations_that_do_not_add_up_to_24h_are_refused(w, value):
    """Extra — a list of phase durations that does not add up to 24 h is refused when edited

    Dado el campo de referencia detenido
    Cuando edito integration.phase_duration_hours con una lista que no suma 24 h
    Entonces la edición se rechaza con WRONG_VALUE, y la lista no cambia
    """
    given_reference_field(w, seed=7)
    before = when_read(w, "constantes", {"path": "integration.phase_duration_hours"})["value"]
    when_change_constant(w, "integration.phase_duration_hours", value)
    then_rejected(w, "WRONG_VALUE")
    assert when_read(w, "constantes", {"path": "integration.phase_duration_hours"})["value"] == before
