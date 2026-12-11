"""Extra checks (not scenarios): the constants of the host seeking, mobility, transmission and urban sections
either take effect when edited during a run, or are refused with the reason that says why (plan abm-state-api
§14, 2026-12-11).

Three kinds of check:
- an effective constant is edited at day 2 of a run and the complete state must differ from the same run without
  the edit (same seed); each field reaches the use of its constant (infectious mosquitoes that bite people, a
  hosts landscape for the animals, a day phase with flight for the day's out fraction);
- a constant the engine copies only when it is built, or that the state API does not run, is refused as read
  only, with the reason;
- the default sex of the people counts when there is no hosts landscape, and is refused when there is one.
"""
from __future__ import annotations

import pytest

from abm_state_dsl import *  # noqa: F401,F403

EDIT_DAY = 2
DAYS = 20
N_MOSQUITOES = 300
N_PEOPLE = 120


def _seeded_females(n=N_MOSQUITOES):
    """Host-seeking females on the people's grid (the bites reach them within the first days)."""
    return {"adults": [{"x": 500.0 + 600.0 * (i % 12) + 10.0, "y": 900.0 + 500.0 * (i // 12 % 12) + 20.0,
                        "sex": "female", "inseminated": True, "state": "HOST_SEEKING"} for i in range(n)]}


def _field(w, name, days=DAYS, **options):
    return given_reference_field(w, seed=7, days=days, name=name, people=N_PEOPLE,
                                 seeding=_seeded_females(), **options)


def _infected_field(w, name, days=DAYS, **options):
    """The females are infectious from the start (edited before the run, the same in every field of a pair):
    they bite the susceptible people and expose them."""
    field = _field(w, name, days=days, transmission=True, immunity=True, **options)
    for mosquito in when_read(w, "mosquitos", engine=field)["items"]:
        if mosquito["sex"] == "female":
            when_edit(w, "mosquito", mosquito["id"], {"infection_state": "infeccioso"}, engine=field)
    return field


def _edited_and_control(w, make, path, value, edit_day=EDIT_DAY, days=DAYS, before=()):
    """Two fields with the same seed; `before` edits go to both before the run, then the edited field alone
    takes `path` = `value` at `edit_day` (stopped), and both run on to the end. Returns the complete state."""
    a = make("edited")
    b = make("control")
    for engine in (a, b):
        for p, v in before:
            when_change_constant(w, p, v, engine=engine)
            then_accepted(w)
    for engine in (a, b):
        when_run_until(w, edit_day, engine=engine)
    when_change_constant(w, path, value, engine=a)
    then_accepted(w)
    for engine in (a, b):
        when_run_until(w, days, engine=engine)
    return dump_state(w, a), dump_state(w, b)


def _count(w, engine, kind, **filter_):
    items = when_read(w, kind, engine=engine)["items"]
    return sum(1 for it in items if all(it.get(k) == v for k, v in filter_.items()))


# ------------------------------------------------- effective: mosquitoes ---
@pytest.mark.parametrize("path,value", [
    ("host_seeking.starvation_days", 1),           # from 7: the hungry females die sooner
    ("mobility.out_fraction.DAWN.female", 0.99),
    ("mobility.out_fraction.DAWN.male", 0.99),
    ("mobility.out_fraction.EVENING.female", 0.99),
    ("mobility.out_fraction.EVENING.male", 0.99),
    ("mobility.out_fraction.NIGHT.female", 0.99),
    ("mobility.out_fraction.NIGHT.male", 0.99),
], ids=lambda p: p if isinstance(p, str) else str(p))
def test_extra_host_seeking_and_out_fraction_count_when_edited_mid_run(w, path, value):
    """Extra — an edited starvation or out fraction counts from the next day boundary

    Dado el campo de referencia con 120 personas, 300 hembras buscadoras y movilidad de las personas
    Cuando edito la constante a mitad de la ejecución (día 2) y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited, control = _edited_and_control(
        w, lambda n: _field(w, n, transmission=True, mobility=True, immunity=True), path, value)
    assert edited != control, f"editing {path} changed nothing"


def test_extra_human_immunity_counts_for_the_people_who_recover_after_the_edit(w):
    """Extra — an edited immunity duration counts for the people who enter the recovered state afterwards

    The infectious people recover at day 5 (timer 5 days); their immunity is 180 days in the control and 2 in
    the edited field, so the recovered people lose it within the run in the edited field only.

    Dado el campo de referencia con 120 personas (40 infecciosas) y transmisión con inmunidad
    Cuando cambio la inmunidad a 2 días a mitad de la ejecución (día 2) y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    def make(name):
        return given_reference_field(w, seed=7, days=DAYS, name=name, transmission=True, immunity=True,
                                     people=N_PEOPLE, infectious=40)
    edited, control = _edited_and_control(w, make, "transmission.human_immunity_days", 2)
    assert edited != control, "editing transmission.human_immunity_days changed nothing"


# ------------------------------------------------ effective: with hosts ---
@pytest.mark.parametrize("path,value", [
    ("host_seeking.animal_search_radius_m", 2000.0),
    ("host_seeking.animal_jump_radius_m", 2000.0),
    ("host_seeking.animal_ratio_reference", 0.9),
], ids=lambda p: p if isinstance(p, str) else str(p))
def test_extra_animal_search_counts_only_with_a_hosts_landscape(w, path, value):
    """Extra — the animal search counts for the females that split to an animal; the animals come from the hosts

    The landscape of the fixtures holds the animals. Without it there are none to search, so the edit counts
    only when the hosts are given.

    Dado el campo de referencia con un paisaje de hospedadores, 120 personas y 300 hembras buscadoras
    Cuando edito la búsqueda de animales a mitad de la ejecución (día 2) y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited, control = _edited_and_control(
        w, lambda n: _field(w, n, hosts=True, transmission=True, mobility=True, immunity=True), path, value)
    assert edited != control, f"editing {path} changed nothing"


# ------------------------------------------- effective: exposure (transmission) ---
@pytest.mark.parametrize("path,value", [
    ("transmission.beta_vh", 0.0),                  # from 0.5: no human is exposed by a bite after the edit
    ("transmission.human_incubation_days", 1),      # from 12: the people exposed after the edit go on sooner
    ("transmission.human_infectious_days", 2),      # from 20: the people infectious after the edit recover sooner
], ids=["beta_vh", "human_incubation_days", "human_infectious_days"])
def test_extra_human_exposure_constant_counts_for_bites_after_the_edit(w, path, value):
    """Extra — an edited human transmission constant counts for the people exposed or infectious after the edit

    The females are infectious from the start and bite susceptible people, so people are exposed from the first
    day on; the constant is edited at day 2, when exposures keep happening.

    Dado el campo de referencia con 120 personas susceptibles y 300 hembras infecciosas
    Cuando edito la constante a mitad de la ejecución (día 2) y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited, control = _edited_and_control(w, lambda n: _infected_field(w, n), path, value)
    assert edited != control, f"editing {path} changed nothing"


# --------------------------------------- DAY out fraction: needs a day phase with flight ---
DAY_FLIGHT = [0.25, 0.25, 0.25, 0.25]   # activity_weights [DAY, EVENING, NIGHT, DAWN] of the species row


@pytest.mark.parametrize("path,value", [
    ("mobility.out_fraction.DAY.female", 0.99),
    ("mobility.out_fraction.DAY.male", 0.99),
], ids=["female", "male"])
def test_extra_day_out_fraction_counts_when_the_day_phase_flies(w, path, value):
    """Extra — the out fraction of the day counts when the day phase has flight

    The species row gives the day phase no activity (activity_weights DAY = 0), so no female flies in it and the
    people's day positions are not read. With a weight for the day the females fly in it and read the people where
    the day puts them. The day weight is set before the run, in both fields.

    Dado el campo de referencia con movilidad, 120 personas y 300 hembras infecciosas, con actividad de día > 0
    Cuando edito la fracción de salida de día a mitad de la ejecución (día 2) y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited, control = _edited_and_control(
        w, lambda n: _infected_field(w, n, mobility=True),
        path, value, before=[("species.active.activity_weights", DAY_FLIGHT)])
    assert edited != control, f"editing {path} changed nothing with the day phase flying"


def test_extra_day_out_fraction_changes_nothing_when_the_day_phase_does_not_fly(w):
    """Extra — with no activity in the day phase the day's out fraction is not read (the reference species)

    Dado el campo de referencia con movilidad, 120 personas y 300 hembras infecciosas, con la actividad de día = 0
    Cuando edito la fracción de salida de día de las hembras a mitad de la ejecución (día 2) y continúo
    Entonces el estado completo es el mismo que el de la ejecución sin editar
    """
    edited, control = _edited_and_control(
        w, lambda n: _infected_field(w, n, mobility=True), "mobility.out_fraction.DAY.female", 0.99)
    assert edited == control


# ------------------------------------------------ male default of the people ---
def test_extra_male_default_counts_without_a_hosts_landscape(w):
    """Extra — with no hosts landscape the default sex fraction is the one each person draws, at every day boundary

    The people's sex is drawn from mobility.male_fraction_default when there is no landscape; an edit before the
    next day re-draws it. With 0.9 most people become male; the control keeps the default of 0.5.

    Dado el campo de referencia sin paisaje de hospedadores, con 120 personas
    Cuando edito mobility.male_fraction_default a 0.9 a mitad de la ejecución (día 2) y continúo
    Entonces hay más personas masculinas que en la ejecución sin editar, y el estado completo difiere
    """
    edited, control = _edited_and_control(
        w, lambda n: given_reference_field(w, seed=7, days=DAYS, name=n, people=N_PEOPLE),
        "mobility.male_fraction_default", 0.9)
    males_edited = _count(w, "edited", "personas", sex="male")
    males_control = _count(w, "control", "personas", sex="male")
    assert males_edited > males_control + 20, (males_edited, males_control)
    assert edited != control


def test_extra_male_default_is_refused_with_a_hosts_landscape(w):
    """Extra — with a hosts landscape the sex of the people comes from the landscape, so the default is refused

    Dado el campo de referencia con un paisaje de hospedadores
    Cuando edito mobility.male_fraction_default
    Entonces se rechaza como solo lectura con la razón «with a hosts landscape the sex comes from the landscape»,
    y el valor no cambia
    """
    given_reference_field(w, seed=7, hosts=True)
    before = when_read(w, "constantes", {"path": "mobility.male_fraction_default"})["value"]
    when_change_constant(w, "mobility.male_fraction_default", 0.9)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == "with a hosts landscape the sex comes from the landscape"
    assert when_read(w, "constantes", {"path": "mobility.male_fraction_default"})["value"] == before


def test_extra_male_default_is_inventoried_as_read_at_construction_only_with_hosts(w):
    """Extra — the inventory marks the default sex as read only while built when a landscape gives the sex

    Dado el campo de referencia con paisaje de hospedadores y otro sin él
    Cuando leo el inventario
    Entonces con paisaje construction_only es True, y sin paisaje es False
    """
    given_reference_field(w, seed=7, hosts=True, name="with_hosts")
    given_reference_field(w, seed=7, name="without_hosts")
    with_hosts = when_read(w, "constantes", {"path": "mobility.male_fraction_default"}, engine="with_hosts")
    without = when_read(w, "constantes", {"path": "mobility.male_fraction_default"}, engine="without_hosts")
    assert with_hosts["construction_only"] is True
    assert without["construction_only"] is False


# ----------------------------------------------- construction and API-fixed refusals ---
@pytest.mark.parametrize("path", [
    "host_seeking.indoor_attraction_add",
    "host_seeking.indoor_fraction_rural",
    "host_seeking.indoor_fraction_urban",
    "host_seeking.urbanicity_add",
], ids=lambda p: p)
def test_extra_seeding_constant_is_refused_as_read_only_at_construction(w, path):
    """Extra — the constants the engine reads only while it is built (the initial seeding) are refused

    Each one places the initial population or sets the initial infection; the state is then in the engine, so
    an edit during the run would change nothing. The reason says so.

    Dado el campo de referencia detenido, antes del primer día y a mitad de la ejecución
    Cuando edito una constante de siembra inicial
    Entonces se rechaza como solo lectura con la razón de construcción, y el valor no cambia
    """
    given_reference_field(w, seed=7)
    before = when_read(w, "constantes", {"path": path})
    assert before["construction_only"] is True
    when_change_constant(w, path, before["value"] + 0.5 if before["type"] == "number" else before["value"] + 1)
    then_rejected(w, "READ_ONLY", "solo lectura")
    # the reason of each weight is its own: the host-weighted seeding (api_fixed table of the generator)
    assert w.error.detail == ("only read by the host-weighted seeding (--seeding-mode host-weighted with a hosts "
                              "landscape), which runs once when the engine is built")
    assert when_read(w, "constantes", {"path": path})["value"] == before["value"]


def test_extra_heuristic_mode_is_refused_with_the_reason_of_the_build(w):
    """Extra — the heuristic mode is a string: it is chosen when the engine is built, for each binding

    Dado el campo de referencia detenido
    Cuando edito host_seeking.heuristic_mode
    Entonces se rechaza como solo lectura, y la razón dice que el modo se elige al construir el motor
      (oracle con create_engine; --heuristic-mode con create_engine_cli)
    """
    given_reference_field(w, seed=7)
    when_change_constant(w, "host_seeking.heuristic_mode", "oracle")
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == ("a string constant: the heuristic mode is chosen when the engine is built "
                              "(oracle for create_engine; --heuristic-mode for create_engine_cli)")


def test_extra_any_string_constant_is_refused_as_read_only(w):
    """Extra — every string constant is refused as read only (the type is checked before any YAML is written)

    Dado el campo de referencia detenido
    Cuando edito una constante de texto (species.default_species)
    Entonces se rechaza como solo lectura con la razón de la especie activa (se elige al cargar el proceso)
    """
    given_reference_field(w, seed=7)
    when_change_constant(w, "species.default_species", "funestus")
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == "the active species is chosen when the process loads the configuration"


def test_extra_a_list_with_a_string_item_is_refused_as_wrong_type(w):
    """Extra — a list edit takes numbers, booleans and lists only: a string item is refused, never NOT_IMPLEMENTED

    Dado el campo de referencia detenido
    Cuando edito una lista numérica (species.neutral.weights) con un texto dentro
    Entonces se rechaza como tipo incorrecto (WRONG_TYPE), y su valor no cambia
    """
    given_reference_field(w, seed=7)
    old = when_read(w, "constantes", {"path": "species.neutral.weights"})["value"]
    when_change_constant(w, "species.neutral.weights", ["x"] + [0.0] * 5)
    then_rejected(w, "WRONG_TYPE")
    assert when_read(w, "constantes", {"path": "species.neutral.weights"})["value"] == old


def test_extra_beta_urban_is_unused_and_refused(w):
    """Extra — beta_urban feeds the habitat of the urban persistent zone, which no output receives

    habitat_potential gives the urban persistent zone beta_urban * lc_built; that zone is persistent and the
    pluvial mask of the GIF skips it, so the value reaches no state and no picture. The inventory marks it unused.

    Dado el campo de referencia detenido
    Cuando leo el inventario y edito urban.beta_urban
    Entonces unused es True y la edición se rechaza como solo lectura
    """
    given_reference_field(w, seed=7)
    assert when_read(w, "constantes", {"path": "urban.beta_urban"})["unused"] is True
    when_change_constant(w, "urban.beta_urban", 0.5)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == "no reader of it reaches the state or an output"


def test_extra_rain_pools_built_damage_is_refused_with_the_gif_reason(w):
    """Extra — rain_pools_built_damage changes the pluvial mask of the GIF only, cached at the first frame

    Dado el campo de referencia detenido
    Cuando edito urban.rain_pools_built_damage
    Entonces se rechaza como solo lectura con la razón del renderizador del GIF
    """
    given_reference_field(w, seed=7)
    when_change_constant(w, "urban.rain_pools_built_damage", 0.5)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == "read only by the GIF renderer: its pluvial mask is cached at the first frame"


@pytest.mark.parametrize("path", [
    "mobility.indoor_fraction.DAWN", "mobility.indoor_fraction.DAY",
    "mobility.indoor_fraction.EVENING", "mobility.indoor_fraction.NIGHT",
], ids=lambda p: p)
def test_extra_indoor_fraction_of_the_people_is_unused_and_refused(w, path):
    """Extra — the indoor fractions of the people are written into a mask that nothing reads

    fill_indoor_mask writes the indoor mask of every person; only its size is validated. The inventory marks them
    as unused and the edit is refused read only.

    Dado el campo de referencia detenido
    Cuando leo el inventario y edito una fracción en interior de las personas
    Entonces unused es True y la edición se rechaza como solo lectura
    """
    given_reference_field(w, seed=7)
    assert when_read(w, "constantes", {"path": path})["unused"] is True
    when_change_constant(w, path, 0.1)
    then_rejected(w, "READ_ONLY")
