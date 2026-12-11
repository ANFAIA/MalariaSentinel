"""Extra checks (not scenarios): an edited constant counts from the next day boundary in every part of
the engine that copied the configuration when it was built (plan abm-state-api §14, 2026-12-11).

For each group the same run is made with and without the edit; the complete state must differ.
"""
import pytest

from abm_state_dsl import *  # noqa: F401,F403

# (constant, value, engine options, days, why: the part of the engine that held a copy)
CASES = [
    ("larva.survival_s0", 0.2, {}, 12, "pool parameters (larval survival)"),
    ("larva.capacity_per_m2", 1.0, {}, 12, "pool parameters (larval capacity)"),
    ("gonotrophic.egg_batch_mean", 5, {}, 12, "gonotrophic cycle parameters"),
    ("thermal.larva_development_scale", 0.0, {}, 8, "thermal development rate"),
    ("species.active.male_ratio", 0.9, {}, 8, "species row of the submodel"),
    ("species.active.flight_speed_ms", 0.05, {}, 8, "perception cascade parameters"),
    ("transmission.beta_hv", 1.0, {"transmission": True, "infectious": 60, "people": 60}, 25, "transmission parameters"),
    ("mobility.out_radius_person_m", 3000.0, {"transmission": True, "mobility": True, "infectious": 8, "people": 60}, 12,
     "daily mobility of the people"),
]


@pytest.mark.parametrize("path,value,options,days,why", CASES, ids=[c[0] for c in CASES])
def test_extra_edited_constant_counts_from_the_next_day(w, path, value, options, days, why):
    """Extra — an edited constant is not left without effect by a copy made when the engine was built

    Dado el campo de referencia y una constante que una parte del motor copió al construirse
    Cuando la edito a mitad de la ejecución (estando detenido) y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    a = given_reference_field(w, seed=7, days=days, name="edited", **options)
    b = given_reference_field(w, seed=7, days=days, name="control", **options)
    for e in (a, b):
        when_run_until(w, 2, engine=e)
    when_change_constant(w, path, value, engine=a)
    then_accepted(w)
    for e in (a, b):
        when_run_until(w, days, engine=e)
    assert dump_state(w, a) != dump_state(w, b), f"editing {path} changed nothing ({why})"


def test_extra_edited_duration_counts_for_whoever_enters_the_state(w):
    """Extra — an edited duration of a disease state counts for the people who enter it afterwards

    Dado el campo de referencia con transmisión y una persona susceptible X
    Cuando cambio los días infecciosos a 2, continúo 1 día y pongo a X infecciosa
    Entonces a X le quedan 2 días en el estado, y a una persona igual de un motor sin editar, el valor de siempre
    """
    a = given_reference_field(w, seed=7, name="edited", transmission=True)
    b = given_reference_field(w, seed=7, name="control", transmission=True)
    when_change_constant(w, "transmission.human_infectious_days", 2, engine=a)
    then_accepted(w)
    for e in (a, b):
        when_run_until(w, 1, engine=e)
    x = next(p for p in when_read(w, "personas", engine=a)["items"] if p["state"] == "susceptible")["id"]
    y = next(p for p in when_read(w, "personas", engine=b)["items"] if p["state"] == "susceptible")["id"]
    when_edit(w, "persona", x, {"state": "infeccioso"}, engine=a)
    when_edit(w, "persona", y, {"state": "infeccioso"}, engine=b)
    assert when_read_one(w, "persona", x, engine=a)["days_left"] == 2
    assert when_read_one(w, "persona", y, engine=b)["days_left"] > 2


def test_extra_a_constant_read_only_at_construction_is_refused(w):
    """Extra — a constant that only builds the engine is not edited without effect

    Dado el campo de referencia detenido
    Cuando cambio una constante que solo se lee al construir el motor (el tamaño de celda del AOI)
    Entonces se rechaza como solo lectura, y su valor no cambia
    """
    given_reference_field(w, seed=7)
    old = when_read(w, "constantes", {"path": "ingest.cell_size_hint_m"})
    assert old["construction_only"] is True
    when_change_constant(w, "ingest.cell_size_hint_m", old["value"] + 1)
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert when_read(w, "constantes", {"path": "ingest.cell_size_hint_m"})["value"] == old["value"]
