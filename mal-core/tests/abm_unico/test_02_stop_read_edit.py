"""S3, S3b, S4, S5, S5b: stop, read and edit a run while it is going (plan abm-handle-unico §3)."""
import pytest

from unico_dsl import *  # noqa: F401,F403


def test_S3_stop_when_a_condition_is_met(w):
    """S3. Parar cuando se cumple una condición.

    Dado E07 (una hembra grávida inseminada que pone en una charca; sus adultos nacen en la charca tras unas tres semanas),
      semilla 1, y una ejecución normal de 25 días que cuenta los adultos vivos cada día; D* es el primer día con más adultos
      vivos que los sembrados
    Cuando se avanza hasta que haya más adultos vivos que los sembrados, con un máximo de 25 días
    Entonces se detiene en el día D*, y el estado leído es igual al de la ejecución normal en el día D*
    """
    inp = given_scenario("E07", seed=1, days=25)
    counts = when_run_plain_counting_adults(w, inp, 25)
    d_star = next(d for d, c in enumerate(counts) if d > 0 and c > counts[0])
    engine = given_engine(w, inp)
    until = when_advance_until_more_adults_than(w, engine, counts[0], 25)
    then_stopped_on_day(until, d_star, 25)
    then_state_equals_plain_run(w, engine, inp, d_star)


def test_S3b_the_condition_is_never_met(w):
    """S3b. La condición nunca se cumple.

    Dado E00 con la semilla 1 (una sola hembra, sin pupas)
    Cuando se avanza hasta que haya más adultos vivos que los sembrados, con un máximo de 5 días
    Entonces informa de que no se cumplió, se completan exactamente 5 días y el estado es el de una ejecución normal de 5 días
    """
    inp = given_scenario("E00", seed=1, days=5)
    engine = given_engine(w, inp)
    seeded = w.sut.count_adults(engine)
    until = when_advance_until_more_adults_than(w, engine, seeded, 5)
    then_not_reached_after(until, 5)
    then_state_equals_plain_run(w, engine, inp, 5)


def test_S4_reading_does_not_change_the_result(w):
    """S4. Leer estado intermedio no altera el resultado.

    Dado la entrada estándar
    Cuando se lee el estado de los mosquitos en cada día
    Entonces los ficheros finales son los mismos que los de la ejecución sin lecturas
    """
    std = given_standard_input()
    engine = given_engine(w, std)
    when_read_state_each_day(w, engine, std.days)
    with_reads = w.sut.write_outputs(engine)
    plain = when_run_abm(w, std)
    then_outputs_equal(with_reads, plain)


def test_S5_edit_in_the_middle_of_a_run(w):
    """S5. Editar a mitad de ejecución.

    Dado el campo de referencia (semilla 7), dos motores idénticos A y B con 5 días completados
    Cuando se pone `species.active.flight_speed_ms` de A al doble, se lee el estado y se avanza un día
    Entonces tras la edición el estado de A es igual al de B; tras el día 6 difiere; y a los 10 días también
    """
    inp = given_reference_field(seed=7, days=12)
    a, b = given_engine(w, inp, days_done=5), given_engine(w, inp, days_done=5)
    then_edit_accepted(when_double_constant(w, a, "species.active.flight_speed_ms"))
    assert w.sut.read_state(a) == w.sut.read_state(b), "the edit changed the state already computed"
    for day in (6, 10):
        when_advance_to(w, a, day)
        when_advance_to(w, b, day)
        then_final_states_differ(w.sut.read_state(a), w.sut.read_state(b))


@pytest.mark.parametrize("path,value,code", [
    ("no.existe.constante", 1, "NOT_FOUND"),
    ("ingest.cell_size_hint_m", 1, "READ_ONLY"),
    ("species.active.flight_speed_ms", "rápido", "WRONG_TYPE"),
], ids=["not-found", "read-only", "wrong-type"])
def test_S5b_rejected_edit(w, path, value, code):
    """S5b. Edición rechazada.

    Dado la entrada estándar con 5 días completados
    Cuando se intenta una constante inexistente, una solo de construcción, o un valor de tipo equivocado
    Entonces cada intento se rechaza con su código y el estado leído no cambia
    """
    engine = given_engine(w, given_standard_input(), days_done=5)
    before = w.sut.read_state(engine)
    then_edit_rejected(when_edit_constant(w, engine, path, value), code)
    assert w.sut.read_state(engine) == before, "a rejected edit changed the state"
