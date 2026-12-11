"""Extra checks (not scenarios): the initial seeding constants of the transmission model take effect when they
are edited before the first day, and are refused with the reason after it (group 3, plan abm-state-api §14).

- `transmission.initial_human_prevalence` is read only by the uniform-legacy seeding mode, which the command line
  chooses (`--human-seeding-mode uniform-legacy`); an edit before the first day re-seeds the people, so the state
  equals the one of a build with the edited value.
- `transmission.initial_vector_infected_frac` seeds the adult females; an edit before the first day re-seeds them
  (the females seeded before are restored and the transmission stream is rewound), so the state equals the one of
  a build with the edited value, and editing it back to 0 restores the build without seeding.
- Both are refused after the first day, after an entity edit before it (the re-seed would undo that edit), and,
  when the transmission model is off, with the reason that nothing seeds them.
- `transmission.human_infectious_days` sets the timers of the infectious people at the seeding (1 + slot % days), so
  an edit before the first day re-seeds the people with the edited period: the state equals the one of a build with
  it, with and without the hosts landscape (several people per cell) and in every seeding mode. Refused, with the
  reason, after an entity edit; explicit people (a scenario) keep their timers, and with the transmission model off
  it counts from the next day, as before.
- The weights of the host-weighted seeding (host_seeking.indoor_*, urbanicity_add) are read only when the engine is
  built with --seeding-mode host-weighted, so they are refused as read only with that reason.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from abm_state_dsl import *  # noqa: F401,F403

UNIFORM = {"enable_transmission": True, "human_seeding_mode": "uniform-legacy"}
HOSTS = str(Path(__file__).resolve().parents[2] / "src/mal_core/abm/tests/fixtures/tiny_hosts.nc")


def _infectious_people(w, engine):
    return sum(1 for p in when_read(w, "personas", engine=engine)["items"] if p["state"] == "infeccioso")


def _infectious_females(w, engine):
    return sum(1 for m in when_read(w, "mosquitos", engine=engine)["items"]
               if m["sex"] == "female" and m["infection_state"] == "infeccioso")


def _as_json(w, kind, engine):
    return json.dumps(when_read(w, kind, engine=engine), sort_keys=True)


def _some_position(w, engine):
    person = when_read(w, "personas", engine=engine)["items"][0]
    return person["pos_x_m"], person["pos_y_m"]


# ------------------------------------------------ initial human prevalence ---
def test_extra_initial_human_prevalence_edited_before_day_one_equals_a_build_with_it(w):
    """Extra — an edited initial human prevalence re-seeds the people before the first day

    Dado un motor de la línea de comandos con transmisión, siembra uniform-legacy y prevalencia 0.2
    Cuando edito la prevalencia a 0.6 antes del día 1 y lo comparo con un motor construido con 0.6
    Entonces las personas son las mismas, hay más infecciosas que antes de editar, y el estado completo es igual
      tras 2 días
    """
    given_cli_field(w, name="edited", initial_human_prevalence=0.2, **UNIFORM)
    before = _infectious_people(w, "edited")
    given_cli_field(w, name="control", initial_human_prevalence=0.6, **UNIFORM)
    when_change_constant(w, "transmission.initial_human_prevalence", 0.6, engine="edited")
    then_accepted(w)
    assert _infectious_people(w, "edited") > before
    assert when_read(w, "personas", engine="edited") == when_read(w, "personas", engine="control")
    when_run_until(w, 2, engine="edited")
    when_run_until(w, 2, engine="control")
    assert dump_state(w, "edited") == dump_state(w, "control")


def test_extra_initial_human_prevalence_is_refused_after_the_first_day(w):
    """Extra — after the first day the initial prevalence is refused as read only

    Dado un motor de la línea de comandos con siembra uniform-legacy que ha completado 1 día
    Cuando edito transmission.initial_human_prevalence
    Entonces se rechaza como solo lectura con la razón «initial condition: only before the first day»
    """
    given_cli_field(w, initial_human_prevalence=0.2, **UNIFORM)
    when_run_until(w, 1)
    when_change_constant(w, "transmission.initial_human_prevalence", 0.6)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == "initial condition: only before the first day"


def test_extra_initial_human_prevalence_is_refused_outside_the_uniform_legacy_mode(w):
    """Extra — the prevalence is read only by the uniform-legacy seeding mode

    Dado un motor de la línea de comandos con transmisión y la siembra por defecto (random-viable)
    Cuando edito transmission.initial_human_prevalence antes del día 1
    Entonces se rechaza como solo lectura con la razón «only the uniform-legacy seeding mode reads it»
    """
    given_cli_field(w, enable_transmission=True)
    when_change_constant(w, "transmission.initial_human_prevalence", 0.6)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == "only the uniform-legacy seeding mode reads it"


def test_extra_initial_human_prevalence_is_refused_after_an_entity_edit(w):
    """Extra — after an entity edit before the first day the re-seed would undo that edit, so it is refused

    Dado un motor de la línea de comandos con siembra uniform-legacy al que añado un mosquito antes del día 1
    Cuando edito transmission.initial_human_prevalence
    Entonces se rechaza como solo lectura con la razón «entity edits were made before the first day»
    """
    given_cli_field(w, initial_human_prevalence=0.2, **UNIFORM)
    x, y = _some_position(w, w.main)
    when_add(w, "mosquito", {"sex": "female", "pos_x_m": x, "pos_y_m": y})
    then_accepted(w)
    when_change_constant(w, "transmission.initial_human_prevalence", 0.6)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == "entity edits were made before the first day"


# -------------------------------------------------- initial vector infection ---
def test_extra_initial_vector_infected_frac_edited_before_day_one_equals_a_build_with_it(w):
    """Extra — an edited initial vector infection re-seeds the females before the first day

    Dado un motor de la línea de comandos con transmisión y sin siembra de vectores
    Cuando edito transmission.initial_vector_infected_frac a 0.3 antes del día 1 y lo comparo con un motor
      construido con 0.3
    Entonces hay hembras infecciosas (en el motor editado y en el construido) y el estado completo es igual tras 2 días
    """
    given_cli_field(w, name="edited", **UNIFORM)
    assert _infectious_females(w, "edited") == 0
    given_cli_field(w, name="control", initial_vector_infected_frac=0.3, **UNIFORM)
    when_change_constant(w, "transmission.initial_vector_infected_frac", 0.3, engine="edited")
    then_accepted(w)
    assert _infectious_females(w, "edited") > 0
    assert _infectious_females(w, "edited") == _infectious_females(w, "control")
    when_run_until(w, 2, engine="edited")
    when_run_until(w, 2, engine="control")
    assert dump_state(w, "edited") == dump_state(w, "control")


def test_extra_initial_vector_infected_frac_edited_back_to_zero_restores_the_build(w):
    """Extra — an edit back to the default restores the females seeded before, bit by bit

    Dado un motor de la línea de comandos sin siembra de vectores, al que edito la siembra a 0.3 antes del día 1
    Cuando la vuelvo a editar a 0
    Entonces el estado completo tras 2 días es el de un motor construido con 0 (sin edición)
    """
    given_cli_field(w, name="edited", **UNIFORM)
    given_cli_field(w, name="control", **UNIFORM)
    when_change_constant(w, "transmission.initial_vector_infected_frac", 0.3, engine="edited")
    then_accepted(w)
    when_change_constant(w, "transmission.initial_vector_infected_frac", 0.0, engine="edited")
    then_accepted(w)
    assert _infectious_females(w, "edited") == 0
    when_run_until(w, 2, engine="edited")
    when_run_until(w, 2, engine="control")
    assert dump_state(w, "edited") == dump_state(w, "control")


def test_extra_initial_vector_infected_frac_is_refused_after_the_first_day(w):
    """Extra — after the first day the initial vector infection is refused as read only

    Dado un motor de la línea de comandos con transmisión que ha completado 1 día
    Cuando edito transmission.initial_vector_infected_frac
    Entonces se rechaza como solo lectura con la razón «initial condition: only before the first day»
    """
    given_cli_field(w, **UNIFORM)
    when_run_until(w, 1)
    when_change_constant(w, "transmission.initial_vector_infected_frac", 0.3)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == "initial condition: only before the first day"


def test_extra_initial_vector_infected_frac_is_refused_after_an_entity_edit(w):
    """Extra — after an entity edit before the first day the re-seed is refused, so that edit is kept

    Dado un motor de la línea de comandos con transmisión al que añado un mosquito antes del día 1
    Cuando edito transmission.initial_vector_infected_frac
    Entonces se rechaza como solo lectura con la razón «entity edits were made before the first day»
    """
    given_cli_field(w, **UNIFORM)
    x, y = _some_position(w, w.main)
    when_add(w, "mosquito", {"sex": "female", "pos_x_m": x, "pos_y_m": y})
    then_accepted(w)
    when_change_constant(w, "transmission.initial_vector_infected_frac", 0.3)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == "entity edits were made before the first day"


def test_extra_seeding_constants_are_refused_when_the_transmission_model_is_off(w):
    """Extra — with the transmission model off nothing seeds the people or the females

    Dado un motor de la línea de comandos sin transmisión
    Cuando edito una de las dos constantes de siembra inicial
    Entonces se rechaza como solo lectura con la razón «the transmission model is off: nothing seeds it»
    """
    given_cli_field(w)
    for path in ("transmission.initial_human_prevalence", "transmission.initial_vector_infected_frac"):
        when_change_constant(w, path, 0.3)
        then_rejected(w, "READ_ONLY", "solo lectura")
        assert w.error.detail == "the transmission model is off: nothing seeds it"


# ------------------------------------------------ infectious period at the seeding ---
def _people_pair_after_edit(w, edited_flags, control_flags, edits):
    """Builds the edited engine with `edited_flags`, edits each (path, value) before the first day, and builds the
    control with `control_flags` (the build with the edited values); the people must be the same before day 1."""
    given_cli_field(w, name="edited", **edited_flags)
    given_cli_field(w, name="control", **control_flags)
    for path, value in edits:
        when_change_constant(w, path, value, engine="edited")
        then_accepted(w)
    return "edited", "control"


@pytest.mark.parametrize("hosts", [False, True], ids=["one-person-per-cell", "hosts-landscape"])
@pytest.mark.parametrize("mode", ["uniform-legacy", "random-viable"])
def test_extra_infectious_days_edited_before_day_one_equals_a_build_with_it(w, mode, hosts):
    """Extra — an edited infectious period re-seeds the people before the first day, as a build with it does

    Dado un motor de la línea de comandos con transmisión, siembra {modo} y prevalencia 0.2, con o sin hosts
    Cuando edito transmission.human_infectious_days a 2 antes del día 1 y lo comparo con un motor construido con 2
    Entonces las personas son las mismas antes del día 1 (los temporizadores del sembrado) y el estado completo es
      igual tras 2 días
    """
    flags = dict(enable_transmission=True, human_seeding_mode=mode, initial_human_prevalence=0.2)
    if hosts:
        flags["hosts"] = HOSTS
    edited, control = _people_pair_after_edit(
        w, {**flags, "human_infectious_days": 20}, {**flags, "human_infectious_days": 2},
        [("transmission.human_infectious_days", 2)])
    assert _as_json(w, "personas", edited) == _as_json(w, "personas", control)
    assert _as_json(w, "mosquitos", edited) == _as_json(w, "mosquitos", control)   # NaN positions: compare as text
    when_run_until(w, 2, engine=edited)
    when_run_until(w, 2, engine=control)
    assert dump_state(w, edited) == dump_state(w, control)


def test_extra_infectious_days_edit_changes_the_timers_of_the_seeded_people(w):
    """Extra — the edit is not vacuous: the infectious people carry the new period after it, not the build's

    Dado un motor de la línea de comandos con siembra uniform-legacy, prevalencia 0.2 y hosts
    Cuando edito transmission.human_infectious_days a 2 antes del día 1
    Entonces hay infecciosas, y sus temporizadores son los de un período de 2 días (no los de 20)
    """
    given_cli_field(w, name="edited", **UNIFORM, initial_human_prevalence=0.2, human_infectious_days=20,
                    hosts=HOSTS)
    before = when_read(w, "personas", engine="edited")["items"]
    when_change_constant(w, "transmission.human_infectious_days", 2, engine="edited")
    then_accepted(w)
    after = when_read(w, "personas", engine="edited")["items"]
    assert _infectious_people(w, "edited") > 0
    assert before != after


def test_extra_infectious_days_edited_after_a_person_edit_is_refused(w):
    """Extra — after a person edit before the first day the re-seed would undo it, so the edit is refused

    Dado un motor de la línea de comandos con transmisión al que añado una persona antes del día 1
    Cuando edito transmission.human_infectious_days
    Entonces se rechaza como solo lectura con la razón «entity edits were made before the first day»
    """
    given_cli_field(w, **UNIFORM, initial_human_prevalence=0.2)
    x, y = _some_position(w, w.main)
    when_add(w, "persona", {"pos_x_m": x, "pos_y_m": y})
    then_accepted(w)
    when_change_constant(w, "transmission.human_infectious_days", 2)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == "entity edits were made before the first day"


def test_extra_infectious_days_edited_with_explicit_people_keeps_their_timers(w):
    """Extra — explicit people (a scenario) are not re-seeded: the uniform seeding never made them

    Dado un motor de referencia con transmisión y 120 personas dadas una a una
    Cuando edito transmission.human_infectious_days antes del día 1
    Entonces la edición se acepta y las personas dadas conservan sus temporizadores (no se re-siembran)
    """
    given_reference_field(w, name="scenario", transmission=True, people=120)
    before = _as_json(w, "personas", "scenario")
    when_change_constant(w, "transmission.human_infectious_days", 2, engine="scenario")
    then_accepted(w)
    assert _as_json(w, "personas", "scenario") == before


def test_extra_infectious_days_counts_from_the_next_day_without_the_transmission_model(w):
    """Extra — with the transmission model off nothing is seeded, so the edit is accepted as any other

    Dado un motor de la línea de comandos sin transmisión
    Cuando edito transmission.human_infectious_days antes del día 1
    Entonces la edición se acepta
    """
    given_cli_field(w)
    when_change_constant(w, "transmission.human_infectious_days", 2)
    then_accepted(w)


# ------------------------------------------- reasons of the host-weighted weights ---
HOST_WEIGHTED_REASON = ("only read by the host-weighted seeding (--seeding-mode host-weighted with a hosts landscape), "
                        "which runs once when the engine is built")


@pytest.mark.parametrize("path", ["host_seeking.indoor_attraction_add", "host_seeking.indoor_fraction_rural",
                                  "host_seeking.indoor_fraction_urban", "host_seeking.urbanicity_add"])
def test_extra_host_weighted_weights_are_refused_with_their_reason(w, path):
    """Extra — the weights of the host-weighted seeding are read once, when the engine is built

    Dado un motor de la línea de comandos con transmisión y hosts
    Cuando edito uno de los pesos de la siembra ponderada por hospedadores
    Entonces se rechaza como solo lectura con la razón de la siembra ponderada
    """
    given_cli_field(w, **UNIFORM, hosts=HOSTS)
    when_change_constant(w, path, 0.5)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == HOST_WEIGHTED_REASON


def test_extra_rain_pools_built_damage_is_refused_with_the_gif_reason(w):
    """Extra — the damage of the built rain pools is read only by the GIF renderer, which caches its mask

    Dado un motor de la línea de comandos
    Cuando edito urban.rain_pools_built_damage
    Entonces se rechaza como solo lectura con la razón del renderizador
    """
    given_cli_field(w)
    when_change_constant(w, "urban.rain_pools_built_damage", 0.5)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert w.error.detail == "read only by the GIF renderer: its pluvial mask is cached at the first frame"
