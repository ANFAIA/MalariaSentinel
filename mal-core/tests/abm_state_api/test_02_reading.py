"""Layer 1 mirrored as executable scenarios: Reading mosquitos, people, bites, pools, cohorts, swarms, constants.

Plan: docs/plans/in-process/abm-state-api/abm-state-api.md (layer 1 FROZEN, tag
atdd-layer1-frozen-abm-state-api). Scenario ID in the test name, Gherkin text in
the docstring. Red harness: every test must fail with NotImplementedError from
the empty SUT. Do not edit these files to make a test pass (ATDD rule).
"""
from abm_state_dsl import *  # noqa: F401,F403
from abm_state_dsl import REFERENCE_GRID, SEEDS_20, expected_cell  # noqa: F401


def test_S11_un_mosquito_conserva_su_identidad(w):
    """S11 — Un mosquito conserva su identidad

    Dado el campo de referencia con semilla 7 y un mosquito M vivo en el día 3 que sigue vivo en el día 10
    Cuando otros mosquitos mueren y nacen entre los días 3 y 10
    Entonces M se lee en el día 10 con el mismo identificador y su edad ha crecido 7 días
      Y ningún otro mosquito se lee con el identificador de M
    """
    probe = given_reference_field(w, seed=7, name="probe")
    when_run_until(w, 3, engine=probe)
    items3 = when_read(w, "mosquitos", engine=probe)["items"]
    when_run_until(w, 10, engine=probe)
    items10 = when_read(w, "mosquitos", engine=probe)["items"]
    ids3 = {m["id"]: m for m in items3}
    survivors = sorted(set(ids3) & {m["id"] for m in items10})
    assert survivors, "precondition: the seed-7 run keeps a mosquito alive from day 3 to 10"
    mid = survivors[0]
    now = next(m for m in items10 if m["id"] == mid)
    then_same_identity(w, mid, when_read_one(w, "mosquito", mid, engine=probe)["id"])
    assert now["age_days"] == ids3[mid]["age_days"] + 7
    assert [m["id"] for m in items10].count(mid) == 1


def test_S12_un_mosquito_muerto_deja_de_leerse(w):
    """S12 — Un mosquito muerto deja de leerse

    Dado el campo de referencia con semilla 7 y un mosquito M vivo en el día 5 que ha muerto en el día 6
    Cuando leo tras el día 6
    Entonces M no aparece entre los vivos
      Y pedir M por su identificador se rechaza con el motivo "no existe"
    """
    probe = given_reference_field(w, seed=7, name="probe")
    when_run_until(w, 5, engine=probe)
    alive5 = {m["id"] for m in when_read(w, "mosquitos", engine=probe)["items"]}
    when_run_until(w, 6, engine=probe)
    alive6 = {m["id"] for m in when_read(w, "mosquitos", engine=probe)["items"]}
    dead = sorted(alive5 - alive6)
    assert dead, "the seed-7 run must lose at least one mosquito on day 6"
    assert dead[0] not in alive6
    when_read_one(w, "mosquito", dead[0], engine=probe)
    then_rejected(w, "NOT_FOUND", "no existe")


def test_S13a_datos_comunes_de_un_mosquito_adulto(w):
    """S13a — Datos comunes de un mosquito adulto

    Dado un mosquito adulto del campo de referencia con semilla 7 y 5 días completados
    Cuando lo leo
    Entonces recibo: identificador, sexo, posición en metros, celda, edad en días, estado del ciclo gonotrófico,
      días en ese estado, ciclos completados, estado de infección (susceptible, expuesto o infeccioso),
      progreso de incubación y charca de destino del día (vacía si no tiene)
      Y la celda leída es la que corresponde a la posición según la definición de §2, calculada fuera del motor
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 5)
    rows, cols = REFERENCE_GRID
    for m in when_read(w, "mosquitos")["items"]:
        for k in ("id", "sex", "pos_x_m", "pos_y_m", "cell", "age_days", "gonotrophic_state",
                  "days_in_state", "cycles_completed", "infection_state", "incubation_progress",
                  "destination_pool"):
            assert k in m, k
        assert m["sex"] in ("male", "female")
        assert isinstance(m["cycles_completed"], int)
        assert m["infection_state"] in ("susceptible", "expuesto", "infeccioso")
        assert m["cell"] == expected_cell(m["pos_x_m"], m["pos_y_m"], rows, cols)


def test_S13b_la_edad_cuenta_desde_el_nacimiento(w):
    """S13b — La edad cuenta desde el nacimiento

    Dado un mosquito que nace durante el cálculo del día 4 (queda con día de nacimiento 4)
    Cuando lo leo con 10 días completados
    Entonces su edad es 6
    """
    probe = given_reference_field(w, seed=7, name="probe")
    when_run_until(w, 3, engine=probe)
    ids3 = {m["id"] for m in when_read(w, "mosquitos", engine=probe)["items"]}
    when_run_until(w, 4, engine=probe)
    born4 = {m["id"] for m in when_read(w, "mosquitos", engine=probe)["items"]} - ids3
    when_run_until(w, 10, engine=probe)
    items10 = {m["id"]: m for m in when_read(w, "mosquitos", engine=probe)["items"]}
    alive = sorted(born4 & set(items10))
    assert alive, "precondition: some mosquito born while computing day 4 is alive on day 10"
    assert items10[alive[0]]["age_days"] == 6


def test_S13c_un_macho_informa_de_su_situacion_respecto_de_los_enjambres(w):
    """S13c — Un macho informa de su situación respecto de los enjambres

    Dado un macho del campo de referencia con semilla 7 y 5 días completados
    Cuando lo leo
    Entonces indica si está suelto, pendiente o en un sitio y, si está en un sitio, cuál
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 5)
    male = next(m for m in when_read(w, "mosquitos")["items"] if m["sex"] == "male")
    assert male["swarm_status"] in ("suelto", "pendiente", "en sitio")
    assert (male["swarm_status"] != "en sitio") or male["swarm_site_id"] is not None


def test_S13d_una_hembra_informa_de_su_inseminacion(w):
    """S13d — Una hembra informa de su inseminación

    Dado una hembra del campo de referencia con semilla 7 y 5 días completados
    Cuando la leo
    Entonces indica si está inseminada y cuántas noches lleva sin inseminar
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 5)
    f = next(m for m in when_read(w, "mosquitos")["items"] if m["sex"] == "female")
    assert isinstance(f["inseminated"], bool) and f["nights_uninseminated"] >= 0


def test_S14a_todas_las_personas_son_legibles(w):
    """S14a — Todas las personas son legibles

    Dado el campo de referencia con 10 personas, 2 infecciosas, y la movilidad apagada
    Cuando leo las personas
    Entonces recibo las 10 (también las susceptibles), con identificador, estado (susceptible, expuesto, infeccioso o recuperado),
      días restantes en el estado (vacío si es susceptible), sexo, celda de casa y posición actual
      Y el recuento por estado coincide con el de las estadísticas diarias tras el siguiente día completado
    """
    given_mobility(w, False)
    given_reference_field(w, seed=7, people=10, infectious=2)
    people = when_read(w, "personas")["items"]
    assert len(people) == 10
    assert sum(1 for p in people if p["state"] == "infeccioso") == 2
    for p in people:
        for k in ("id", "state", "days_left", "sex", "home_cell", "pos_x_m", "pos_y_m"):
            assert k in p, k
        assert (p["days_left"] is None) == (p["state"] == "susceptible")
    when_run_until(w, 1)
    stats = when_read(w, "estadísticas")["items"][-1]
    by_state = {}
    for p in when_read(w, "personas")["items"]:
        by_state[p["state"]] = by_state.get(p["state"], 0) + 1
    assert by_state == stats["people_by_state"]


def test_S14b_la_movilidad_no_cambia_el_identificador_de_una_persona(w):
    """S14b — La movilidad no cambia el identificador de una persona

    Dado el campo de referencia con la movilidad encendida y 3 días completados
    Cuando leo una persona P a lo largo de 3 días completados
    Entonces su identificador y su celda de casa son los mismos cada día
      Y su posición actual puede variar entre el interior de su radio de desplazamiento
    """
    given_mobility(w, True)
    given_reference_field(w, seed=7)
    p0 = when_read(w, "personas")["items"][0]["id"]
    seen = []
    for d in (1, 2, 3):
        when_run_until(w, d)
        p = when_read_one(w, "persona", p0)
        seen.append(p)
    assert len({p["id"] for p in seen}) == 1 and len({p["home_cell"] for p in seen}) == 1
    for p in seen:
        dist = ((p["pos_x_m"] - p["home_x_m"]) ** 2 + (p["pos_y_m"] - p["home_y_m"]) ** 2) ** 0.5
        assert dist <= 1000.0


def test_S15a_quien_pico_a_quien_ultimo_dia(w):
    """S15a — Quién picó a quién, último día

    Dado el campo de referencia con 10 días completados
    Cuando leo las picaduras del último día completado
    Entonces cada comida indica el mosquito, la persona o "animal", la fase del día, la celda, la posición y si expuso a la persona
      Y la suma de comidas a personas coincide con las personas picadas de ese día en las estadísticas diarias
    """
    given_transmission_active(w)
    given_reference_field(w, seed=7)
    when_run_until(w, 10)
    bites = when_read(w, "picaduras")["items"]
    assert bites, "precondition: the last day has bites"
    for b in bites:
        for k in ("mosquito", "person", "day_phase", "cell", "pos_x_m", "pos_y_m", "exposed"):
            assert k in b, k
    to_people = sum(1 for b in bites if b["person"] != "animal")
    stats = when_read(w, "estadísticas")["items"][-1]
    then_sum_matches(w, [1] * to_people, stats["people_bitten"])


def test_S15b_picaduras_de_un_dia_anterior(w):
    """S15b — Picaduras de un día anterior

    Dado el campo de referencia con 10 días completados
    Cuando pido las picaduras del día 9
    Entonces se rechaza con el motivo "ese día ya no está disponible"
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 10)
    when_read(w, "picaduras", day=9)
    then_rejected(w, "DAY_UNAVAILABLE", "ese día ya no está disponible")


def test_S16_charcas(w):
    """S16 — Charcas

    Dado el campo de referencia con 10 días completados
    Cuando leo las charcas
    Entonces cada una indica identificador, posición, celda, área en m², tipo, si está húmeda o seca y la racha de días secos
      Y, para cada charca, cuántos huevos, larvas y pupas contiene
      Y la suma sobre todas coincide con el total de inmaduros de las estadísticas diarias del último día completado
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 10)
    pools = when_read(w, "charcas")["items"]
    assert pools
    for p in pools:
        for k in ("id", "pos_x_m", "pos_y_m", "cell", "area_m2", "type", "wet", "dry_streak_days",
                  "eggs", "larvae", "pupae"):
            assert k in p, k
    last = when_read(w, "estadísticas")["items"][-1]
    then_sum_matches(w, [p["eggs"] + p["larvae"] + p["pupae"] for p in pools], last["immatures_total"])


def test_S17_cohortes_de_inmaduros(w):
    """S17 — Cohortes de inmaduros

    Dado el campo de referencia con 10 días completados
    Cuando leo las cohortes de una charca
    Entonces cada cohorte indica la charca, el día de llegada, la etapa (huevo, larva o pupa), el estadio y el número de individuos
      Y la suma de individuos por etapa coincide con la de esa charca (S16)
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 10)
    pool = next(p for p in when_read(w, "charcas")["items"] if p["eggs"] + p["larvae"] + p["pupae"] > 0)
    cohorts = when_read(w, "cohortes", {"pool": pool["id"]})["items"]
    assert cohorts
    for c in cohorts:
        for k in ("pool", "arrival_day", "stage", "instar", "n"):
            assert k in c, k
    for stage, key in (("huevo", "eggs"), ("larva", "larvae"), ("pupa", "pupae")):
        then_sum_matches(w, [c["n"] for c in cohorts if c["stage"] == stage], pool[key])


def test_S18_enjambres(w):
    """S18 — Enjambres

    Dado el campo de referencia con 10 días completados
    Cuando leo los enjambres
    Entonces cada uno indica identificador, posición, capacidad y ocupación
      Y la ocupación nunca supera la capacidad
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 10)
    swarms = when_read(w, "enjambres")["items"]
    assert swarms
    for s in swarms:
        for k in ("id", "pos_x_m", "pos_y_m", "capacity", "occupancy"):
            assert k in s, k
        assert s["occupancy"] <= s["capacity"]


def test_S19a_leer_constantes(w):
    """S19a — Leer constantes

    Dado el campo de referencia
    Cuando leo una constante por su ruta (por ejemplo de la especie activa) o todas
    Entonces recibo su valor con su tipo (número, entero, booleano, cadena, lista o tabla por especie)
      Y las constantes sin uso también se leen, marcadas "sin uso"
    """
    given_reference_field(w)
    c = when_read(w, "constantes", {"path": "adults.daily_mort_basal"})
    assert c["value"] == 0.87 and c["type"] == "number"
    allc = when_read(w, "constantes")["items"]
    assert any(x.get("unused") for x in allc), "unused constants must be readable and marked"
    assert {x["type"] for x in allc} >= {"number", "integer", "boolean", "string", "list", "table"}


def test_S19b_una_ruta_inexistente(w):
    """S19b — Una ruta inexistente

    Dado el campo de referencia
    Cuando pido una constante cuya ruta no existe
    Entonces se rechaza con el motivo "no existe"
    """
    given_reference_field(w)
    when_read(w, "constantes", {"path": "no.existe.esta.ruta"})
    then_rejected(w, "NOT_FOUND", "no existe")
