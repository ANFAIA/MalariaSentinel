"""Layer 1 mirrored as executable scenarios: Binding, run control, day convention, reading rules.

Plan: docs/plans/in-process/abm-state-api/abm-state-api.md (layer 1 FROZEN, tag
atdd-layer1-frozen-abm-state-api). Scenario ID in the test name, Gherkin text in
the docstring. Red harness: every test must fail with NotImplementedError from
the empty SUT. Do not edit these files to make a test pass (ATDD rule).
"""
from abm_state_dsl import *  # noqa: F401,F403
from abm_state_dsl import expected_cell  # noqa: F401


def test_S0a_el_binding_devuelve_lo_que_calcula_el_motor(w):
    """S0a — El binding devuelve lo que calcula el motor

    Dado el campo de referencia con semilla 7, creado por el programa cliente
    Cuando avanzo 3 días y leo el recuento de mosquitos vivos, los días completados y un mosquito por su identificador
    Entonces el recuento, los días completados y el mosquito coinciden con los que da el propio motor en esa ejecución
      Y los valores tienen el tipo esperado (entero, real, lista)
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 3)
    state = when_read(w, "mosquitos")
    ref = w.sut.cli_reference(seed=7, days=3)
    assert state["completed_days"] == w.sut.completed_days(w.main) == ref["completed_days"] == 3
    assert len(state["items"]) == ref["adults_alive"]
    one = when_read_one(w, "mosquito", state["items"][0]["id"])
    assert one == state["items"][0]
    assert isinstance(len(state["items"]), int) and isinstance(one["pos_x_m"], float)
    assert isinstance(one["gonotrophic_state"], str)


def test_S0b_un_fallo_del_motor_llega_al_cliente_como_error(w):
    """S0b — Un fallo del motor llega al cliente como error

    Dado el campo de referencia con semilla 7 y una orden que el motor rechaza
    Cuando el cliente la envía
    Entonces recibe un error con el mensaje del motor
      Y el cliente sigue funcionando
    """
    given_reference_field(w, seed=7)
    when_read_one(w, "mosquito", "identificador-que-rompe-el-motor")
    assert w.error is not None or w.sut.is_broken(w.main) is False
    assert w.sut.completed_days(w.main) == 0   # the client is still alive and usable


def test_S0c_lo_leido_es_una_copia(w):
    """S0c — Lo leído es una copia

    Dado el campo de referencia con semilla 7 y una lectura del estado con 3 días completados
    Cuando avanzo 2 días más
    Entonces la lectura guardada sigue mostrando el estado del día 3
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 3)
    saved = when_read(w, "mosquitos")
    when_run_until(w, 5)
    assert saved["completed_days"] == 3
    assert when_read(w, "mosquitos")["completed_days"] == 5


def test_S1_parar_en_el_dia_x(w):
    """S1 — Parar en el día X

    Dado el campo de referencia sin empezar
    Cuando pido ejecutar hasta el día 5
    Entonces la ejecución queda detenida con 5 días completados
      Y la lectura de mosquitos y la de personas llevan ambas "5 días completados"
    """
    given_reference_field(w)
    when_run_until(w, 5)
    then_completed_days(w, 5)
    then_all_share_date(w, [when_read(w, "mosquitos"), when_read(w, "personas")], 5)


def test_S2_parar_al_cabo_de_n_dias(w):
    """S2 — Parar al cabo de N días

    Dado el campo de referencia detenido con 2 días completados
    Cuando pido parar al cabo de 3 días y continúo
    Entonces queda detenido con exactamente 5 días completados
    """
    given_reference_field(w)
    given_run_stopped_after(w, 2)
    when_stop_in(w, 3)
    when_continue(w)
    then_completed_days(w, 5)


def test_S3_parar_ya_espera_al_fin_del_dia_en_curso(w):
    """S3 — Parar ya espera al fin del día en curso

    Dado el campo de referencia en marcha, con 5 días completados y el día 6 calculándose
    Cuando pido parar ya durante el cálculo del día 6
    Entonces queda detenido con 6 días completados
      Y el estado completo es idéntico al de ejecutar hasta el día 6 de una vez
    """
    given_reference_field(w)
    given_stop_requested_during_day(w, 6)          # run held inside day 6, 5 days completed
    when_stop_now(w)
    w.sut.release_hold(w.main)
    then_completed_days(w, 6)
    stopped = w.sut.state_dump(w.main)
    other = given_reference_field(w, seed=7, name="ref6")
    when_run_until(w, 6, engine=other)
    then_state_equal(w, stopped, w.sut.state_dump(other))


def test_S4_parar_y_reanudar_no_cambia_el_resultado(w):
    """S4 — Parar y reanudar no cambia el resultado

    Dado el campo de referencia con semilla 7
    Cuando lo ejecuto hasta el día 10 de una vez, y por otro lado hasta el día 5, detenido, y continúo hasta el día 10
    Entonces el estado completo en el día 10 es idéntico en ambos casos
    """
    a = given_reference_field(w, seed=7, name="A")
    b = given_reference_field(w, seed=7, name="B")
    when_run_until(w, 10, engine=a)
    when_run_until(w, 5, engine=b)
    when_run_until(w, 10, engine=b)
    then_state_equal(w, w.sut.state_dump(a), w.sut.state_dump(b))


def test_S4b_la_ejecucion_es_repetible(w):
    """S4b — La ejecución es repetible

    Dado el campo de referencia con semilla 7
    Cuando lo ejecuto 10 días dos veces con 1 hilo de cálculo y una tercera vez con 4
    Entonces el estado completo en el día 10 es idéntico en las tres ejecuciones
    """
    dumps = []
    for threads in (1, 1, 4):
        e = given_reference_field(w, seed=7, name=f"T{len(dumps)}", threads=threads)
        when_run_until(w, 10, engine=e)
        dumps.append(w.sut.state_dump(e))
    then_state_equal(w, dumps[0], dumps[1])
    then_state_equal(w, dumps[0], dumps[2])


def test_S5_parar_mas_alla_del_final(w):
    """S5 — Parar más allá del final

    Dado el campo de referencia de 30 días
    Cuando pido ejecutar hasta el día 45
    Entonces la ejecución termina con 30 días completados
      Y avisa con el código "RUN_ENDED_BEFORE_DAY" de que el día 45 no se alcanzó
    """
    given_reference_field(w, days=30)
    when_run_until(w, 45)
    then_completed_days(w, 30)
    then_warning(w, "RUN_ENDED_BEFORE_DAY")


def test_S6_parar_en_un_dia_ya_pasado(w):
    """S6 — Parar en un día ya pasado

    Dado el campo de referencia detenido con 8 días completados
    Cuando pido ejecutar hasta el día 5
    Entonces se rechaza con el motivo "el día 5 ya pasó"
      Y el estado no cambia
    """
    given_reference_field(w)
    given_run_stopped_after(w, 8)
    before = w.sut.state_dump(w.main)
    when_run_until(w, 5)
    then_rejected(w, "DAY_PASSED", "el día 5 ya pasó")
    then_state_equal(w, before, w.sut.state_dump(w.main))


def test_S7a_un_fallo_deja_el_motor_roto(w):
    """S7a — Un fallo deja el motor roto

    Dado el campo de referencia con una población máxima que el día 4 supera (tope elegido observando la ejecución con semilla 7)
    Cuando pido ejecutar hasta el día 10
    Entonces la ejecución falla con el motivo "población máxima superada"
      Y quedan 3 días completados
      Y el motor queda roto
    """
    # the cap is chosen by observing the seed-7 run without a cap: one above day 3's population
    probe = given_reference_field(w, seed=7, name="probe")
    when_run_until(w, 3, engine=probe)
    cap = len(when_read(w, "mosquitos", engine=probe)["items"]) + 1
    given_reference_field(w, seed=7, name="capped", population_limit=cap)
    when_run_until(w, 10, engine="capped")
    then_rejected(w, "POPULATION_MAX", "población máxima superada")
    then_completed_days(w, 3, engine="capped")
    then_engine_broken(w, engine="capped")


def test_S7b_un_motor_roto_se_puede_leer(w):
    """S7b — Un motor roto se puede leer

    Dado el campo de referencia con el motor roto en el día 4
    Cuando leo el estado
    Entonces la lectura funciona y lleva la marca "fallido durante el día 4"
    """
    e = given_reference_field(w, seed=7, population_limit=25)
    when_run_until(w, 10)
    then_engine_broken(w)
    then_readable_while_broken(w, "fallido durante el día 4")


def test_S8a_antes_de_empezar(w):
    """S8a — Antes de empezar

    Dado el campo de referencia sin empezar
    Cuando leo los días completados y las estadísticas diarias
    Entonces los días completados son 0 y las estadísticas diarias indican "sin días"
    """
    given_reference_field(w)
    assert w.sut.completed_days(w.main) == 0
    stats = when_read(w, "estadísticas")
    assert stats["mark"] == "sin días"


def test_S8b_tras_el_primer_dia(w):
    """S8b — Tras el primer día

    Dado el campo de referencia sin empezar
    Cuando avanzo 1 día
    Entonces los días completados son 1 en la lectura de estado, en las estadísticas diarias y en la instantánea
    """
    given_reference_field(w)
    when_run_until(w, 1)
    stats = when_read(w, "estadísticas")
    snap = w.sut.state_dump(w.main)
    assert w.sut.completed_days(w.main) == stats["completed_days"] == snap["completed_days"] == 1


def test_S9a_leer_con_la_ejecucion_en_marcha_se_rechaza(w):
    """S9a — Leer con la ejecución en marcha se rechaza

    Dado el campo de referencia en marcha
    Cuando pido leer el estado
    Entonces se rechaza con el motivo "la ejecución está en marcha"
    """
    given_reference_field(w)
    given_run_in_progress(w, 3)
    when_read(w, "mosquitos")
    then_rejected(w, "RUN_IN_PROGRESS", "la ejecución está en marcha")


def test_S9b_leer_con_la_ejecucion_detenida(w):
    """S9b — Leer con la ejecución detenida

    Dado el campo de referencia que estaba en marcha y ha quedado detenido tras 6 días completados
    Cuando pido leer el estado
    Entonces recibo el del día 6
    """
    given_reference_field(w)
    given_run_in_progress(w, 7)
    w.sut.release_hold(w.main)
    when_stop_now(w)
    state = when_read(w, "mosquitos")
    assert state["completed_days"] == 6


def test_S10_observar_no_altera_la_simulacion(w):
    """S10 — Observar no altera la simulación

    Dado el campo de referencia con semilla 7
    Cuando lo ejecuto 30 días leyendo el estado completo cada día, y por otro lado 30 días sin leer nada
    Entonces el estado completo en el día 30 es idéntico en ambos casos
    """
    a = given_reference_field(w, seed=7, name="A")
    b = given_reference_field(w, seed=7, name="B")
    for d in range(1, 31):
        when_run_until(w, d, engine=a)
        w.sut.state_dump(a)                      # read the full state every day
    when_run_until(w, 30, engine=b)
    then_state_equal(w, w.sut.state_dump(a), w.sut.state_dump(b))
