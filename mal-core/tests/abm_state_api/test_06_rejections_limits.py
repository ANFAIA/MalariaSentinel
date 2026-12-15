"""Layer 1 mirrored as executable scenarios: Rejections, limits, isolation, run limits.

Plan: docs/plans/completed/abm-state-api/abm-state-api.md (layer 1 FROZEN, tag
atdd-layer1-frozen-abm-state-api). Scenario ID in the test name, Gherkin text in
the docstring. Red harness: every test must fail with NotImplementedError from
the empty SUT. Do not edit these files to make a test pass (ATDD rule).
"""
from abm_state_dsl import *  # noqa: F401,F403
from abm_state_dsl import REFERENCE_GRID, SEEDS_20, expected_cell  # noqa: F401


def test_S42a_borrar_una_constante(w):
    """S42a — Borrar una constante

    Dado el campo de referencia detenido
    Cuando intento borrar una constante
    Entonces se rechaza con el motivo "las constantes no se borran" y el valor no cambia
    """
    given_reference_field(w)
    path = "adults.daily_mort_basal"
    when_edit(w, "constante", path, {"delete": True})
    then_rejected(w, "CONSTANT_NOT_DELETABLE", "las constantes no se borran")
    assert when_read(w, "constantes", {"path": path})["value"] == 0.87


def test_S42b_cambiar_una_constante_que_no_existe(w):
    """S42b — Cambiar una constante que no existe

    Dado el campo de referencia detenido
    Cuando intento cambiar una constante cuya ruta no existe
    Entonces se rechaza con el motivo "no existe"
    """
    given_reference_field(w)
    when_change_constant(w, "no.existe.esta.ruta", 1.0)
    then_rejected(w, "NOT_FOUND", "no existe")


def test_S42c_dar_a_una_constante_numerica_un_texto(w):
    """S42c — Dar a una constante numérica un texto

    Dado el campo de referencia detenido
    Cuando intento dar a una constante numérica un texto
    Entonces se rechaza con el motivo "tipo equivocado" y el valor no cambia
    """
    given_reference_field(w)
    when_change_constant(w, "adults.daily_mort_basal", "texto")
    then_rejected(w, "WRONG_TYPE", "tipo equivocado")
    assert when_read(w, "constantes", {"path": "adults.daily_mort_basal"})["value"] == 0.87


def test_S42d_cambiar_el_identificador_o_el_sexo_de_un_mosquito(w):
    """S42d — Cambiar el identificador o el sexo de un mosquito

    Dado el campo de referencia detenido con una hembra H inseminada (elegida observando la ejecución con semilla 7)
    Cuando intento cambiar su identificador o su sexo
    Entonces se rechaza con el motivo "campo no editable"
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 10)
    h = next((m for m in when_read(w, "mosquitos")["items"] if m["sex"] == "female" and m["inseminated"]), None)
    assert h is not None, "precondition: an inseminated female exists on day 10 of the seed-7 run"
    when_edit(w, "mosquito", h["id"], {"id": 999999})
    then_rejected(w, "IMMUTABLE_FIELD", "campo no editable")
    when_edit(w, "mosquito", h["id"], {"sex": "male"})
    then_rejected(w, "IMMUTABLE_FIELD", "campo no editable")


def test_S42e_desinseminar_a_una_hembra(w):
    """S42e — Desinseminar a una hembra

    Dado el campo de referencia detenido con una hembra H inseminada
    Cuando intento desinseminarla
    Entonces se rechaza con el motivo "campo no editable"
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 10)
    h = next((m for m in when_read(w, "mosquitos")["items"] if m["sex"] == "female" and m["inseminated"]), None)
    assert h is not None, "precondition: an inseminated female exists on day 10 of the seed-7 run"
    when_edit(w, "mosquito", h["id"], {"inseminated": False})
    then_rejected(w, "IMMUTABLE_FIELD", "campo no editable")


def test_S42f_fijar_la_celda_de_un_mosquito_directamente(w):
    """S42f — Fijar la celda de un mosquito directamente

    Dado el campo de referencia detenido con una hembra H
    Cuando intento fijar su celda sin cambiar su posición
    Entonces se rechaza con el motivo "campo derivado"
    """
    given_reference_field(w, seed=7)
    h = next(m for m in when_read(w, "mosquitos")["items"] if m["sex"] == "female")
    when_edit(w, "mosquito", h["id"], {"cell": (0, 0)})
    then_rejected(w, "DERIVED_FIELD", "campo derivado")


def test_S42g_quitar_o_editar_una_entidad_que_no_existe(w):
    """S42g — Quitar o editar una entidad que no existe

    Dado el campo de referencia detenido, con un mosquito muerto y una charca ya quitada
    Cuando intento quitar o editar el mosquito muerto, o la charca quitada
    Entonces se rechaza con el motivo "no existe"
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 5)
    alive5 = {m["id"] for m in when_read(w, "mosquitos")["items"]}
    when_run_until(w, 6)
    dead = sorted(alive5 - {m["id"] for m in when_read(w, "mosquitos")["items"]})
    assert dead, "precondition: a mosquito died on day 6 of the seed-7 run"
    when_remove(w, "mosquito", dead[0])
    then_rejected(w, "NOT_FOUND", "no existe")
    when_edit(w, "mosquito", dead[0], {"age_days": 1})
    then_rejected(w, "NOT_FOUND", "no existe")
    pool = when_read(w, "charcas")["items"][0]
    when_remove(w, "charca", pool["id"])
    then_accepted(w)
    when_remove(w, "charca", pool["id"])
    then_rejected(w, "NOT_FOUND", "no existe")


def test_S42h_anadir_una_cohorte_a_una_charca_quitada(w):
    """S42h — Añadir una cohorte a una charca quitada

    Dado el campo de referencia detenido, con una charca ya quitada
    Cuando intento añadirle una cohorte
    Entonces se rechaza con el motivo "no existe"
    """
    given_reference_field(w, seed=7)
    pool = when_read(w, "charcas")["items"][0]
    when_remove(w, "charca", pool["id"])
    when_add(w, "cohorte", {"pool": pool["id"], "stage": "huevo", "n": 5})
    then_rejected(w, "NOT_FOUND", "no existe")


def test_S42i_rechazo_con_la_ejecucion_en_marcha(w):
    """S42i — Rechazo con la ejecución en marcha

    Dado el campo de referencia en marcha
    Cuando intento editar
    Entonces se rechaza con el motivo "la ejecución está en marcha"
    """
    given_reference_field(w)
    given_run_in_progress(w, 3)
    when_add(w, "mosquito", {"sex": "female", "pos_x_m": 500.0, "pos_y_m": 500.0})
    then_rejected(w, "RUN_IN_PROGRESS", "la ejecución está en marcha")


def test_S42j_rechazo_con_el_motor_roto(w):
    """S42j — Rechazo con el motor roto

    Dado el campo de referencia con el motor roto
    Cuando intento editar o avanzar
    Entonces se rechaza con el motivo "el motor está roto"
    """
    name = given_engine_with_cap_exceeded_on_day(w, 4)
    then_engine_broken(w, engine=name)
    when_add(w, "mosquito", {"sex": "female", "pos_x_m": 500.0, "pos_y_m": 500.0}, engine=name)
    then_rejected(w, "ENGINE_BROKEN", "el motor está roto")
    when_continue(w, until=12, engine=name)
    then_rejected(w, "ENGINE_BROKEN", "el motor está roto")


def test_S42k_editar_sin_empezar_se_acepta(w):
    """S42k — Editar sin empezar se acepta

    Dado el campo de referencia sin empezar
    Cuando intento editar
    Entonces se acepta (sin empezar equivale a detenido con 0 días completados)
    """
    given_reference_field(w)
    assert completed_days(w, w.main) == 0
    when_add(w, "mosquito", {"sex": "female", "pos_x_m": 500.0, "pos_y_m": 500.0})
    then_accepted(w)


def test_S43a_limite_de_un_enjambre_en_lote(w):
    """S43a — Límite de un enjambre, en lote

    Dado un enjambre de capacidad 10 con 8 machos
    Cuando asigno 5 machos más en una sola petición
    Entonces se asignan los 2 primeros de la lista
      Y la respuesta informa de que 3 no se aplicaron por "capacidad superada"
    """
    given_reference_field(w, seed=7, swarm={"capacity": 10, "males": 8})
    s = when_read(w, "enjambres")["items"][0]
    loose = [m["id"] for m in when_read(w, "mosquitos")["items"] if m["sex"] == "male" and m["swarm_status"] != "en sitio"][:5]
    assert len(loose) == 5, "precondition: five loose males"
    when_edit(w, "enjambre", s["id"], {"assign": loose})
    then_batch_accounting(w, applied=2, not_applied=3, reason="capacidad superada")
    members = {m["id"] for m in when_read(w, "mosquitos")["items"] if m.get("swarm_site_id") == s["id"]}
    assert set(loose[:2]) <= members and not (set(loose[2:]) & members)
    assert when_read_one(w, "enjambre", s["id"])["occupancy"] == 10


def test_S43b_llegar_exactamente_al_limite(w):
    """S43b — Llegar exactamente al límite

    Dado un enjambre de capacidad 10 con 9 machos
    Cuando asigno 1 macho más
    Entonces se asigna y la ocupación es 10
    """
    given_reference_field(w, seed=7, swarm={"capacity": 10, "males": 9})
    s = when_read(w, "enjambres")["items"][0]
    assert s["occupancy"] == 9
    extra = next(m["id"] for m in when_read(w, "mosquitos")["items"] if m["sex"] == "male" and m["swarm_status"] != "en sitio")
    when_edit(w, "enjambre", s["id"], {"assign": [extra]})
    then_accepted(w)
    assert when_read_one(w, "enjambre", s["id"])["occupancy"] == 10


def test_S43c_superar_el_limite_individual(w):
    """S43c — Superar el límite, individual

    Dado un enjambre de capacidad 10 con 10 machos
    Cuando asigno 1 macho más
    Entonces se rechaza con el motivo "capacidad superada" y la ocupación sigue en 10
    """
    given_reference_field(w, seed=7, swarm={"capacity": 10, "males": 10})
    s = when_read(w, "enjambres")["items"][0]
    assert s["occupancy"] == 10
    extra = next(m["id"] for m in when_read(w, "mosquitos")["items"] if m["sex"] == "male" and m["swarm_status"] != "en sitio")
    when_edit(w, "enjambre", s["id"], {"assign": [extra]})
    then_rejected(w, "CAPACITY_EXCEEDED", "capacidad superada")
    assert when_read_one(w, "enjambre", s["id"])["occupancy"] == 10


def test_S43d_siembra_por_encima_de_la_capacidad(w):
    """S43d — Siembra por encima de la capacidad

    Dado un escenario que siembra 15 machos asignados a un enjambre de capacidad 10
    Cuando creo el campo con esa siembra
    Entonces la siembra se rechaza entera con el motivo "capacidad superada"
    """
    spec = {"swarms": [{"capacity": 10}], "males": [{"swarm": 0} for _ in range(15)]}
    given_seeded_field(w, spec)
    then_rejected(w, "CAPACITY_EXCEEDED", "capacidad superada")
    assert w.engines == [], "the whole seeding is rejected: no engine is left half-built"


def test_S43e_poblacion_maxima_individual(w):
    """S43e — Población máxima, individual

    Dado el campo de referencia con población máxima 25 y 25 mosquitos adultos vivos
    Cuando intento añadir un mosquito
    Entonces se rechaza con el motivo "población máxima superada"
    """
    given_reference_field(w, seed=7, adults=25, population_limit=25)
    assert len(when_read(w, "mosquitos")["items"]) == 25
    when_add(w, "mosquito", {"sex": "female", "pos_x_m": 500.0, "pos_y_m": 500.0})
    then_rejected(w, "POPULATION_MAX", "población máxima superada")


def test_S43f_poblacion_maxima_en_lote(w):
    """S43f — Población máxima, en lote

    Dado el campo de referencia con población máxima 25 y 22 mosquitos adultos vivos
    Cuando añado un lote de 5 mosquitos
    Entonces se añaden los 3 primeros de la lista
      Y la respuesta informa de que 2 no se aplicaron por "población máxima superada"
    """
    given_reference_field(w, seed=7, adults=22, population_limit=25)
    assert len(when_read(w, "mosquitos")["items"]) == 22
    specs = [{"sex": "female", "pos_x_m": 500.0 + i, "pos_y_m": 500.0} for i in range(5)]
    when_add_batch(w, "mosquito", specs)
    then_batch_accounting(w, applied=3, not_applied=2, reason="población máxima superada")
    assert len(when_read(w, "mosquitos")["items"]) == 25


def test_S43g_colocar_fuera_de_la_rejilla(w):
    """S43g — Colocar fuera de la rejilla

    Dado el campo de referencia detenido
    Cuando intento colocar una entidad fuera de la rejilla
    Entonces se rechaza con el motivo "fuera del mapa"
    """
    given_reference_field(w)
    when_add(w, "mosquito", {"sex": "female", "pos_x_m": -5.0, "pos_y_m": 500.0})
    then_rejected(w, "OUT_OF_MAP", "fuera del mapa")
    when_add(w, "mosquito", {"sex": "female", "pos_x_m": 8000.0, "pos_y_m": 500.0})
    then_rejected(w, "OUT_OF_MAP", "fuera del mapa")


def test_S43h_colocar_en_el_borde(w):
    """S43h — Colocar en el borde

    Dado el campo de referencia detenido
    Cuando coloco una entidad en la posición exacta del borde norte-oeste de la rejilla
    Entonces se acepta y se lee en la celda de fila 0, columna 0
    """
    given_reference_field(w)
    r = when_add(w, "mosquito", {"sex": "female", "pos_x_m": 0.0, "pos_y_m": 8000.0})
    then_accepted(w)
    assert when_read_one(w, "mosquito", r["id"])["cell"] == (0, 0)


def test_S44a_parar_un_motor_no_para_al_otro(w):
    """S44a — Parar un motor no para al otro

    Dado dos motores del campo de referencia con la misma semilla
    Cuando paro uno en el día 5 y dejo el otro en marcha hasta el día 10
    Entonces el primero queda con 5 días completados y el segundo con 10
    """
    a, b = given_engine_pair(w, seed=7)
    given_run_in_progress(w, 8, engine=b, until=10)       # b is really running
    when_run_until(w, 5, engine=a)
    when_release_hold(w, engine=b)
    when_wait_idle(w, engine=b)
    then_completed_days(w, 5, engine=a)
    then_completed_days(w, 10, engine=b)


def test_S44b_una_edicion_en_un_motor_no_afecta_al_otro(w):
    """S44b — Una edición en un motor no afecta al otro

    Dado dos motores del campo de referencia con la misma semilla
    Cuando cambio una constante y la lluvia de una celda solo en el primero
    Entonces el segundo conserva sus valores originales
    """
    a, b = given_engine_pair(w, seed=7)
    when_change_constant(w, "adults.daily_mort_basal", 0.65, engine=a)
    when_override_forcing(w, 1, (3, 4), "rain_mm", 50.0, engine=a)
    then_accepted(w)
    assert when_read(w, "constantes", {"path": "adults.daily_mort_basal"}, engine=a)["value"] == 0.65
    assert read_forcing(w, a, 1, (3, 4), "rain_mm") == 50.0
    assert when_read(w, "constantes", {"path": "adults.daily_mort_basal"}, engine=b)["value"] == 0.87
    assert read_forcing(w, b, 1, (3, 4), "rain_mm") != 50.0


def test_S45a_ejecutar_hasta_el_dia_0(w):
    """S45a — Ejecutar hasta el día 0

    Dado el campo de referencia sin empezar
    Cuando pido ejecutar hasta el día 0
    Entonces no ocurre nada y quedan 0 días completados
    """
    given_reference_field(w)
    when_run_until(w, 0)
    then_accepted(w)
    then_completed_days(w, 0)


def test_S45b_continuar_tras_el_final(w):
    """S45b — Continuar tras el final

    Dado el campo de referencia con la simulación terminada (30 días)
    Cuando pido continuar
    Entonces se rechaza con el motivo "la simulación terminó"
    """
    given_reference_field(w, days=30)
    when_run_until(w, 30)
    when_continue(w)
    then_rejected(w, "RUN_ENDED", "la simulación terminó")


def test_S46_quitar_una_persona_la_quita_y_las_demas_conservan_su_id(w):
    """S46 — Quitar una persona la quita; las demás conservan su identificador

    Enmienda de abm-en-directo §8 (2026-12-15): antes "no se permite quitar personas" (D15, REMOVE_NOT_SUPPORTED).

    Dado el campo de referencia detenido con las personas P
    Cuando quito a X
    Entonces la orden se acepta
      Y X deja de leerse, y las demás personas de P siguen con su mismo identificador
      Y una persona nueva no recibe el identificador de X
    """
    given_reference_field(w, seed=7)
    before = when_read(w, "personas")["items"]
    x = before[0]
    when_remove(w, "persona", x["id"])
    then_accepted(w)
    after = when_read(w, "personas")["items"]
    assert {p["id"] for p in after} == {p["id"] for p in before} - {x["id"]}
    new = when_add(w, "persona", {"home_cell": x["home_cell"], "sex": "female"})
    then_accepted(w)
    assert new["id"] != x["id"]
