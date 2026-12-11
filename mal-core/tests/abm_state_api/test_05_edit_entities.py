"""Layer 1 mirrored as executable scenarios: Editing entities, forcing, edit log (P4).

Plan: docs/plans/in-process/abm-state-api/abm-state-api.md (layer 1 FROZEN, tag
atdd-layer1-frozen-abm-state-api). Scenario ID in the test name, Gherkin text in
the docstring. Red harness: every test must fail with NotImplementedError from
the empty SUT. Do not edit these files to make a test pass (ATDD rule).
"""
from abm_state_dsl import *  # noqa: F401,F403
from abm_state_dsl import REFERENCE_GRID, SEEDS_20, expected_cell  # noqa: F401


def test_S32a_anadir_un_mosquito(w):
    """S32a — Añadir un mosquito

    Dado el campo de referencia detenido con 5 días completados y 20 mosquitos
    Cuando añado una hembra con posición, estado y edad indicados
    Entonces hay 21 mosquitos
      Y el nuevo recibe un identificador que no se había usado nunca
      Y se lee con exactamente los valores indicados, con posición y celda coherentes
    """
    given_reference_field(w)
    seen = set()
    for d in range(0, 6):
        when_run_until(w, d)
        seen |= {m["id"] for m in when_read(w, "mosquitos")["items"]}
    n0 = len(when_read(w, "mosquitos")["items"])
    r = when_add(w, "mosquito", {"sex": "female", "pos_x_m": 3500.0, "pos_y_m": 3500.0,
                                 "gonotrophic_state": "gravid", "age_days": 3})
    then_accepted(w)
    assert len(when_read(w, "mosquitos")["items"]) == n0 + 1
    assert r["id"] not in seen
    m = when_read_one(w, "mosquito", r["id"])
    assert (m["sex"], m["pos_x_m"], m["pos_y_m"], m["age_days"], m["gonotrophic_state"]) == \
        ("female", 3500.0, 3500.0, 3, "gravid")
    assert m["cell"] == expected_cell(3500.0, 3500.0, *REFERENCE_GRID)


def test_S32b_una_hembra_anadida_cambia_el_sistema(w):
    """S32b — Una hembra añadida cambia el sistema

    Dado el campo de referencia detenido con 5 días completados, temperatura fija de 25 °C, una charca permanente y las 20 semillas
    Cuando añado una hembra grávida en la misma celda que la charca y continúo 2 días
    Entonces, en media, los huevos presentes en esa charca al final del día 2 son más que sin la hembra
    """
    def run(seed, edited):
        e = given_reference_field(w, seed=seed, name=f"g{seed}{edited}", temperature_c=25.0, permanent_pool=True)
        when_run_until(w, 5, engine=e)
        if edited:
            pool = when_read(w, "charcas", engine=e)["items"][0]
            when_add(w, "mosquito", {"sex": "female", "gonotrophic_state": "gravid",
                                     "pos_x_m": pool["pos_x_m"], "pos_y_m": pool["pos_y_m"]}, engine=e)
            then_accepted(w)
        when_run_until(w, 7, engine=e)
        return sum(p["eggs"] for p in when_read(w, "charcas", engine=e)["items"][:1])
    then_mean_difference_over_seed_pairs(run, sign=+1)


def test_S32c_un_mosquito_anadido_persiste_y_envejece(w):
    """S32c — Un mosquito añadido persiste y envejece

    Dado el escenario S32a, con la hembra añadida con edad 3
    Cuando continúo 2 días y la hembra sigue viva
    Entonces se lee con su mismo identificador y su edad es 5
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 5)
    r = when_add(w, "mosquito", {"sex": "female", "pos_x_m": 3500.0, "pos_y_m": 3500.0, "age_days": 3})
    when_run_until(w, 7)
    m = when_read_one(w, "mosquito", r["id"])
    assert w.error is None, "precondition: the added female is still alive (choose another seed)"
    assert m["id"] == r["id"] and m["age_days"] == 5


def test_S33_quitar_un_mosquito(w):
    """S33 — Quitar un mosquito

    Dado el campo de referencia detenido con un mosquito M
    Cuando quito M
    Entonces M deja de leerse y el recuento baja en uno
      Y los demás conservan su identificador y sus datos
      Y M no vuelve a aparecer en ningún día posterior, y su identificador no se reutiliza
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 5)
    before = {m["id"]: m for m in when_read(w, "mosquitos")["items"]}
    target = sorted(before)[0]
    when_remove(w, "mosquito", target)
    then_accepted(w)
    after = {m["id"]: m for m in when_read(w, "mosquitos")["items"]}
    assert target not in after and len(after) == len(before) - 1
    assert all(after[i] == before[i] for i in after)
    when_run_until(w, 8)
    assert target not in {m["id"] for m in when_read(w, "mosquitos")["items"]}
    new = when_add(w, "mosquito", {"sex": "male", "pos_x_m": 500.0, "pos_y_m": 500.0})
    assert new["id"] != target


def test_S34a_mover_un_mosquito(w):
    """S34a — Mover un mosquito

    Dado el campo ancho con la migración por viento desactivada, detenido, con una hembra H en una posición A
    Cuando muevo H a una posición B situada a más de dos alcances diarios de A
    Entonces H se lee en B, con su celda coherente
      Y al día siguiente H se lee a menos de un alcance diario de B y a más de un alcance diario de A
    """
    given_wide_field(w, seed=7, wind_migration=False)
    a = (100_000.0, 400_000.0)
    h = when_add(w, "mosquito", {"sex": "female", "pos_x_m": a[0], "pos_y_m": a[1]})
    reach = when_read(w, "constantes", {"path": "species.active.daily_move_capacity_m"})["value"]
    b = (a[0] + 2.5 * reach, a[1])
    when_edit(w, "mosquito", h["id"], {"pos_x_m": b[0], "pos_y_m": b[1]})
    m = when_read_one(w, "mosquito", h["id"])
    assert (m["pos_x_m"], m["pos_y_m"]) == b and m["cell"] == expected_cell(b[0], b[1], 779, 551)
    when_run_until(w, 1)
    m = when_read_one(w, "mosquito", h["id"])
    dist = lambda p, q: ((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2) ** 0.5
    here = (m["pos_x_m"], m["pos_y_m"])
    assert dist(here, b) < reach and dist(here, a) > reach


def test_S34b_cambiar_el_estado_de_un_mosquito(w):
    """S34b — Cambiar el estado de un mosquito

    Dado el campo de referencia detenido con una hembra H
    Cuando cambio su estado gonotrófico y su estado de infección a "expuesto"
    Entonces se leen los valores nuevos
      Y su progreso de incubación es 0
    """
    given_reference_field(w, seed=7)
    h = next(m for m in when_read(w, "mosquitos")["items"] if m["sex"] == "female")
    new_state = "gravid" if h["gonotrophic_state"] != "gravid" else "fed"
    when_edit(w, "mosquito", h["id"], {"gonotrophic_state": new_state, "infection_state": "expuesto"})
    then_accepted(w)
    m = when_read_one(w, "mosquito", h["id"])
    assert m["gonotrophic_state"] == new_state and m["infection_state"] == "expuesto"
    assert m["incubation_progress"] == 0


def test_S35a_una_persona_infecciosa_se_recupera(w):
    """S35a — Una persona infecciosa se recupera

    Dado el campo de referencia detenido, con transmisión activa, la movilidad apagada y la inmunidad activada
    Cuando cambio el estado de una persona a infecciosa y continúo hasta pasar su periodo infeccioso
    Entonces se lee infecciosa en los días intermedios y "recuperada" al final del periodo
    """
    given_reference_field(w, seed=7, transmission=True, mobility=False, immunity=True)
    p = when_read(w, "personas")["items"][0]
    when_edit(w, "persona", p["id"], {"state": "infeccioso"})
    period = when_read(w, "constantes", {"path": "transmission.human_infectious_days"})["value"]
    for d in range(1, period):
        when_run_until(w, d)
        assert when_read_one(w, "persona", p["id"])["state"] == "infeccioso"
    when_run_until(w, period)
    assert when_read_one(w, "persona", p["id"])["state"] == "recuperado"


def test_S35b_mover_una_persona(w):
    """S35b — Mover una persona

    Dado el campo de referencia detenido con una persona X infecciosa en la celda C1
    Cuando muevo a X a la celda C2
    Entonces X recibe un identificador nuevo y el anterior deja de leerse
      Y se encuentra al filtrar por C2 y no por C1
      Y conserva su sexo, su estado y los días que le quedan en él
    """
    given_mobility(w, False)
    given_reference_field(w, seed=7)
    before = {p["id"] for p in when_read(w, "personas")["items"]}
    x0 = when_read(w, "personas")["items"][0]
    when_edit(w, "persona", x0["id"], {"state": "infeccioso"})
    then_accepted(w)
    x = when_read_one(w, "persona", x0["id"])
    assert x["state"] == "infeccioso"
    c1 = x["home_cell"]
    c2 = (0, 0) if c1 != (0, 0) else (7, 7)
    when_edit(w, "persona", x["id"], {"home_cell": c2})
    then_accepted(w)
    when_read_one(w, "persona", x["id"])
    then_rejected(w, "NOT_FOUND", "no existe")
    after = when_read(w, "personas")["items"]
    new_ids = {p["id"] for p in after} - before
    assert len(new_ids) == 1
    new_id = next(iter(new_ids))
    moved = when_read_one(w, "persona", new_id)
    assert (moved["sex"], moved["state"], moved["days_left"]) == (x["sex"], x["state"], x["days_left"])
    assert new_id in [p["id"] for p in when_read_cells(w, [c2], kinds=("personas",))["personas"]]
    assert new_id not in [p["id"] for p in when_read_cells(w, [c1], kinds=("personas",))["personas"]]


def test_S35c_anadir_una_persona(w):
    """S35c — Añadir una persona

    Dado el campo de referencia detenido con 10 personas
    Cuando añado una persona
    Entonces hay 11, la nueva recibe un identificador que no se había usado y se lee con sus valores
      Y existe en los días siguientes
    """
    given_reference_field(w, seed=7)
    before = {p["id"] for p in when_read(w, "personas")["items"]}
    r = when_add(w, "persona", {"home_cell": (2, 2), "sex": "female"})
    then_accepted(w)
    people = when_read(w, "personas")["items"]
    assert len(people) == 11 and r["id"] not in before
    new = next(p for p in people if p["id"] == r["id"])
    assert new["home_cell"] == (2, 2) and new["sex"] == "female"
    when_run_until(w, 2)
    assert r["id"] in {p["id"] for p in when_read(w, "personas")["items"]}


def test_S36a_anadir_una_charca(w):
    """S36a — Añadir una charca

    Dado el campo de referencia detenido, con las 20 semillas
    Cuando añado una charca con posición, área en m² y tipo
    Entonces aparece con identificador estable, se encuentra al filtrar por su celda y sigue existiendo después
    """
    given_reference_field(w, seed=7)
    r = when_add(w, "charca", {"pos_x_m": 4500.0, "pos_y_m": 4500.0, "area_m2": 50.0, "type": "permanent"})
    then_accepted(w)
    p = when_read_one(w, "charca", r["id"])
    assert p["area_m2"] == 50.0 and p["type"] == "permanent"
    assert r["id"] in [q["id"] for q in when_read_cells(w, [expected_cell(4500.0, 4500.0, *REFERENCE_GRID)],
                                                        kinds=("charcas",))["charcas"]]
    when_run_until(w, 3)
    assert r["id"] in [q["id"] for q in when_read(w, "charcas")["items"]]


def test_S36b_cambiar_el_area_de_una_charca(w):
    """S36b — Cambiar el área de una charca

    Dado el campo de referencia detenido con una charca P
    Cuando cambio su área
    Entonces se lee el área nueva en los días siguientes
    """
    given_reference_field(w, seed=7)
    p = when_read(w, "charcas")["items"][0]
    when_edit(w, "charca", p["id"], {"area_m2": p["area_m2"] + 10.0})
    then_accepted(w)
    for d in (1, 2):
        when_run_until(w, d)
        assert when_read_one(w, "charca", p["id"])["area_m2"] == p["area_m2"] + 10.0


def test_S36c_quitar_una_charca(w):
    """S36c — Quitar una charca

    Dado el campo de referencia detenido con una charca P con huevos, larvas y pupas, y hembras que la tienen como destino
    Cuando quito P
    Entonces P deja de leerse y ninguna cohorte se lee con P como charca
      Y los huevos, larvas y pupas de P ya no cuentan en el total de inmaduros
      Y las hembras que la tenían como destino leen la charca de destino vacía
      Y las demás charcas conservan su identificador
      Y P no vuelve a leerse en ningún día posterior
    """
    given_reference_field(w, seed=3)
    when_run_until(w, 2)
    mosq = when_read(w, "mosquitos")["items"]
    holders = lambda pid: [m["id"] for m in mosq if m["destination_pool"] == pid]
    pools = when_read(w, "charcas")["items"]
    p = next((q for q in pools if q["eggs"] > 0 and q["larvae"] > 0 and q["pupae"] > 0 and holders(q["id"])), None)
    assert p is not None, "precondition: a pool with eggs, larvae and pupae and with females that target it"
    others = {q["id"] for q in pools if q["id"] != p["id"]}
    immatures = lambda items: sum(q["eggs"] + q["larvae"] + q["pupae"] for q in items)
    total_before = immatures(pools)
    when_remove(w, "charca", p["id"])
    then_accepted(w)
    after = when_read(w, "charcas")["items"]
    assert p["id"] not in [q["id"] for q in after]
    assert all(c["pool"] != p["id"] for c in when_read(w, "cohortes")["items"])
    assert immatures(after) == total_before - (p["eggs"] + p["larvae"] + p["pupae"])
    now = {m["id"]: m for m in when_read(w, "mosquitos")["items"]}
    assert all(now[i]["destination_pool"] in (None, "") for i in holders(p["id"]) if i in now)
    assert {q["id"] for q in after} == others
    when_run_until(w, 8)
    assert p["id"] not in [q["id"] for q in when_read(w, "charcas")["items"]]


def test_S36d_mover_una_charca(w):
    """S36d — Mover una charca

    Dado el campo de referencia detenido con una charca P con una cohorte
    Cuando la muevo a otra celda
    Entonces se encuentra al filtrar por la celda nueva y no por la antigua
      Y conserva su identificador y su cohorte
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 5)
    p = next(q for q in when_read(w, "charcas")["items"] if q["eggs"] + q["larvae"] + q["pupae"] > 0)
    cohorts_before = sorted((c["arrival_day"], c["stage"], c["n"]) for c in when_read(w, "cohortes", {"pool": p["id"]})["items"])
    old = p["cell"]
    new = (0, 0) if old != (0, 0) else (7, 7)
    x, y = (new[1] + 0.5) * 1000.0, (7 - new[0] + 0.5) * 1000.0
    when_edit(w, "charca", p["id"], {"pos_x_m": x, "pos_y_m": y})
    then_accepted(w)
    assert p["id"] in [q["id"] for q in when_read_cells(w, [new], kinds=("charcas",))["charcas"]]
    assert p["id"] not in [q["id"] for q in when_read_cells(w, [old], kinds=("charcas",))["charcas"]]
    cohorts_after = sorted((c["arrival_day"], c["stage"], c["n"]) for c in when_read(w, "cohortes", {"pool": p["id"]})["items"])
    assert cohorts_after == cohorts_before


def test_S36e_una_charca_anadida_recibe_huevos(w):
    """S36e — Una charca añadida recibe huevos

    Dado el escenario S36a, con una hembra grávida añadida en la celda de la charca nueva y temperatura fija de 25 °C
    Cuando continúo 2 días
    Entonces, en media, los huevos presentes en la charca nueva al final del día 2 son más que sin la hembra
    """
    def run(seed, edited):
        e = given_reference_field(w, seed=seed, name=f"c{seed}{edited}", temperature_c=25.0)
        r = when_add(w, "charca", {"pos_x_m": 4500.0, "pos_y_m": 4500.0, "area_m2": 50.0, "type": "permanent"}, engine=e)
        if edited:
            when_add(w, "mosquito", {"sex": "female", "gonotrophic_state": "gravid",
                                     "pos_x_m": 4500.0, "pos_y_m": 4500.0}, engine=e)
        when_run_until(w, 2, engine=e)
        return next(p["eggs"] for p in when_read(w, "charcas", engine=e)["items"] if p["id"] == r["id"])
    then_mean_difference_over_seed_pairs(run, sign=+1)


def test_S37a_anadir_una_cohorte(w):
    """S37a — Añadir una cohorte

    Dado el campo de referencia detenido, con una charca y una cohorte de 100 larvas
    Cuando añado 50 huevos en esa charca
    Entonces la charca suma 50 huevos más y la suma por etapas sigue coincidiendo con las estadísticas tras el siguiente día completado
    """
    given_reference_field(w, seed=7, cohort={"stage": "larva", "n": 100})
    big = next(c for c in when_read(w, "cohortes")["items"] if c["stage"] == "larva" and c["n"] == 100)
    pool = when_read_one(w, "charca", big["pool"])
    eggs0, larvae0 = pool["eggs"], pool["larvae"]
    when_add(w, "cohorte", {"pool": pool["id"], "stage": "huevo", "n": 50})
    then_accepted(w)
    after = when_read_one(w, "charca", pool["id"])
    assert after["eggs"] == eggs0 + 50 and after["larvae"] == larvae0
    when_run_until(w, 1)
    stats = when_read(w, "estadísticas")["items"][-1]
    then_sum_matches(w, [q["eggs"] + q["larvae"] + q["pupae"] for q in when_read(w, "charcas")["items"]],
                     stats["immatures_total"])


def test_S37b_reducir_una_cohorte(w):
    """S37b — Reducir una cohorte

    Dado el campo de referencia detenido con una cohorte de 100 larvas
    Cuando cambio su número a 10
    Entonces la suma por etapas refleja 10
    """
    given_reference_field(w, seed=7, cohort={"stage": "larva", "n": 100})
    c = next(x for x in when_read(w, "cohortes")["items"] if x["n"] == 100)
    before = when_read_one(w, "charca", c["pool"])["larvae"]
    when_edit(w, "cohorte", c["id"], {"n": 10})
    then_accepted(w)
    assert when_read_one(w, "cohorte", c["id"])["n"] == 10
    assert when_read_one(w, "charca", c["pool"])["larvae"] == before - 90


def test_S37c_quitar_una_cohorte(w):
    """S37c — Quitar una cohorte

    Dado el campo de referencia detenido con una cohorte de huevos
    Cuando la quito
    Entonces deja de leerse, la suma de huevos baja en esa cantidad y no reaparece
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 3)
    c = next(x for x in when_read(w, "cohortes")["items"] if x["stage"] == "huevo")
    eggs_before = sum(q["eggs"] for q in when_read(w, "charcas")["items"])
    when_remove(w, "cohorte", c["id"])
    then_accepted(w)
    assert all(x["id"] != c["id"] for x in when_read(w, "cohortes")["items"])
    assert sum(q["eggs"] for q in when_read(w, "charcas")["items"]) == eggs_before - c["n"]
    when_run_until(w, 4)
    assert all(x["id"] != c["id"] for x in when_read(w, "cohortes")["items"])


def test_S37d_una_cohorte_a_cero_desaparece(w):
    """S37d — Una cohorte a cero desaparece

    Dado el campo de referencia detenido con una cohorte de 100 larvas
    Cuando cambio su número a 0
    Entonces la cohorte deja de leerse
    """
    given_reference_field(w, seed=7, cohort={"stage": "larva", "n": 100})
    c = next(x for x in when_read(w, "cohortes")["items"] if x["n"] == 100)
    when_edit(w, "cohorte", c["id"], {"n": 0})
    then_accepted(w)
    assert all(x["id"] != c["id"] for x in when_read(w, "cohortes")["items"])


def test_S37e_los_individuos_anadidos_siguen_en_los_dias_siguientes(w):
    """S37e — Los individuos añadidos siguen en los días siguientes

    Dado el escenario S37a
    Cuando continúo 1 día
    Entonces los 50 se leen todavía en esa charca (como huevos o ya como larvas), salvo los que hayan muerto
      Y el total no supera 50
    """
    def pool_immatures(engine, pid):
        q = when_read_one(w, "charca", pid, engine=engine)
        return q["eggs"] + q["larvae"] + q["pupae"]
    a = given_reference_field(w, seed=7, name="edit", cohort={"stage": "larva", "n": 100})
    b = given_reference_field(w, seed=7, name="control", cohort={"stage": "larva", "n": 100})
    pid = next(c for c in when_read(w, "cohortes", engine=a)["items"] if c["n"] == 100)["pool"]
    when_add(w, "cohorte", {"pool": pid, "stage": "huevo", "n": 50}, engine=a)
    when_run_until(w, 1, engine=a)
    when_run_until(w, 1, engine=b)
    qa, qb = when_read_one(w, "charca", pid, engine=a), when_read_one(w, "charca", pid, engine=b)
    gain = (qa["eggs"] + qa["larvae"]) - (qb["eggs"] + qb["larvae"])
    assert qa["pupae"] == qb["pupae"], "eggs added today cannot be pupae tomorrow"
    assert 25 <= gain <= 50, f"the added 50 must still be there as eggs or larvae (minus deaths); gain was {gain}"
    assert pool_immatures(a, pid) - pool_immatures(b, pid) <= 50


def test_S38a_anadir_un_enjambre(w):
    """S38a — Añadir un enjambre

    Dado el campo de referencia detenido
    Cuando añado un enjambre con posición y capacidad
    Entonces aparece con identificador estable y sigue existiendo después
      Y se encuentra al filtrar por su celda
    """
    given_reference_field(w, seed=7)
    r = when_add(w, "enjambre", {"pos_x_m": 2500.0, "pos_y_m": 2500.0, "capacity": 10})
    then_accepted(w)
    assert r["id"] in [s["id"] for s in when_read_cells(w, [expected_cell(2500.0, 2500.0, 8, 8)],
                                                        kinds=("enjambres",))["enjambres"]]
    when_run_until(w, 3)
    assert r["id"] in [s["id"] for s in when_read(w, "enjambres")["items"]]


def test_S38b_reducir_la_capacidad_sin_pasar_de_la_ocupacion(w):
    """S38b — Reducir la capacidad sin pasar de la ocupación

    Dado un enjambre con capacidad 10 y 6 machos en sitio
    Cuando cambio su capacidad a 8
    Entonces se lee 8
    """
    given_reference_field(w, seed=7, swarm={"capacity": 10, "males": 6})
    s = when_read(w, "enjambres")["items"][0]
    assert s["capacity"] == 10 and s["occupancy"] == 6
    when_edit(w, "enjambre", s["id"], {"capacity": 8})
    then_accepted(w)
    assert when_read_one(w, "enjambre", s["id"])["capacity"] == 8


def test_S38c_quitar_un_enjambre_deja_sueltos_a_sus_machos(w):
    """S38c — Quitar un enjambre deja sueltos a sus machos

    Dado el campo de referencia con un segundo enjambre S2 añadido, detenido, con 5 machos asignados al enjambre S
    Cuando quito S
    Entonces los 5 machos se leen "sueltos" justo después de quitarlo
      Y S no vuelve a leerse en ningún día posterior
    """
    given_reference_field(w, seed=7, swarm={"capacity": 10, "males": 5}, second_swarm=True)
    swarms = when_read(w, "enjambres")["items"]
    assert len(swarms) == 2
    s = next(x for x in swarms if x["occupancy"] == 5)
    members = [m["id"] for m in when_read(w, "mosquitos")["items"] if m.get("swarm_site_id") == s["id"]]
    assert len(members) == 5
    when_remove(w, "enjambre", s["id"])
    then_accepted(w)
    after = {m["id"]: m for m in when_read(w, "mosquitos")["items"]}
    assert all(after[i]["swarm_status"] == "suelto" for i in members)
    assert s["id"] not in [x["id"] for x in when_read(w, "enjambres")["items"]]
    when_run_until(w, 1)
    assert s["id"] not in [x["id"] for x in when_read(w, "enjambres")["items"]]


def test_S38d_los_machos_sueltos_vuelan_al_dia_siguiente(w):
    """S38d — Los machos sueltos vuelan al día siguiente

    Dado el escenario S38c con las 20 semillas
    Cuando continúo 1 día
    Entonces cada uno de los 5 machos que sigue vivo se lee en una posición distinta de la que tenía
      Y cada uno está en otro enjambre o suelto
      Y los que han muerto ya no se leen
    """
    tested = 0
    for seed in SEEDS_20:
        e = given_reference_field(w, seed=seed, name=f"j{seed}", swarm={"capacity": 10, "males": 5}, second_swarm=True)
        s = next(x for x in when_read(w, "enjambres", engine=e)["items"] if x["occupancy"] == 5)
        items = when_read(w, "mosquitos", engine=e)["items"]
        members = [m["id"] for m in items if m.get("swarm_site_id") == s["id"]]
        assert len(members) == 5, "precondition: five males in the swarm to remove"
        pos0 = {m["id"]: (m["pos_x_m"], m["pos_y_m"]) for m in items if m["id"] in members}
        when_remove(w, "enjambre", s["id"], engine=e)
        when_run_until(w, 1, engine=e)
        now = {m["id"]: m for m in when_read(w, "mosquitos", engine=e)["items"]}
        for i in members:
            if i in now:                              # the dead are simply not read
                tested += 1
                assert (now[i]["pos_x_m"], now[i]["pos_y_m"]) != pos0[i]
                assert now[i]["swarm_status"] in ("suelto", "en sitio") and now[i].get("swarm_site_id") != s["id"]
    assert tested > 0, "no male survived to be checked in any seed"


def test_S38e_reducir_la_capacidad_por_debajo_de_la_ocupacion(w):
    """S38e — Reducir la capacidad por debajo de la ocupación

    Dado un enjambre con capacidad 8 y 6 machos en sitio
    Cuando cambio su capacidad a 4
    Entonces se rechaza con el motivo "capacidad superada" y la capacidad sigue en 8
    """
    given_reference_field(w, seed=7, swarm={"capacity": 8, "males": 6})
    s = when_read(w, "enjambres")["items"][0]
    assert s["capacity"] == 8 and s["occupancy"] == 6
    when_edit(w, "enjambre", s["id"], {"capacity": 4})
    then_rejected(w, "CAPACITY_EXCEEDED", "capacidad superada")
    assert when_read_one(w, "enjambre", s["id"])["capacity"] == 8


def test_S38f_los_machos_sueltos_siguen_volando_el_segundo_dia(w):
    """S38f — Los machos sueltos siguen volando el segundo día

    Dado el escenario S38d, tras 1 día
    Cuando continúo un día más
    Entonces cada macho que sigue vivo y suelto se lee en una posición distinta de la del día anterior
    """
    tested = 0
    for seed in SEEDS_20:
        e = given_reference_field(w, seed=seed, name=f"k{seed}", swarm={"capacity": 10, "males": 5}, second_swarm=True)
        s = next(x for x in when_read(w, "enjambres", engine=e)["items"] if x["occupancy"] == 5)
        members = [m["id"] for m in when_read(w, "mosquitos", engine=e)["items"] if m.get("swarm_site_id") == s["id"]]
        assert len(members) == 5, "precondition: five males in the swarm to remove"
        when_remove(w, "enjambre", s["id"], engine=e)
        when_run_until(w, 1, engine=e)
        day1 = {m["id"]: m for m in when_read(w, "mosquitos", engine=e)["items"]}
        when_run_until(w, 2, engine=e)
        day2 = {m["id"]: m for m in when_read(w, "mosquitos", engine=e)["items"]}
        for i in members:
            if i in day1 and i in day2 and day1[i]["swarm_status"] == "suelto" and day2[i]["swarm_status"] == "suelto":
                tested += 1
                assert (day1[i]["pos_x_m"], day1[i]["pos_y_m"]) != (day2[i]["pos_x_m"], day2[i]["pos_y_m"])
    assert tested > 0, "no male stayed loose for two days in any seed"


def test_S39_forzamiento_editado(w):
    """S39 — Forzamiento editado

    Dado el campo ancho con clima (sin serie de lluvia de escenario), detenido con 5 días completados, y las 20 semillas
    Cuando fijo la lluvia de la celda (fila 3, columna 4) a 50 mm por día desde el día 6 y continúo hasta el día 10
    Entonces la lluvia leída en esa celda es 50 mm en cada día desde el 6 hasta el 10
      Y no se recarga del clima original
      Y, en media, la superficie húmeda de las charcas de esa celda en el día 10 es mayor que sin la edición
    """
    cell = (3, 4)
    def run(seed, edited):
        e = given_wide_field(w, seed=seed, name=f"f{seed}{edited}", rain_series=False)
        when_run_until(w, 5, engine=e)
        if edited:
            when_override_forcing(w, 6, cell, "rain_mm", 50.0, engine=e)
            then_accepted(w)
        when_run_until(w, 10, engine=e)
        if edited:
            for d in range(6, 11):
                assert read_forcing(w, e, d, cell, "rain_mm") == 50.0
        return sum(p["area_m2"] for p in when_read(w, "charcas", {"cells": [cell]}, engine=e)["items"] if p["wet"])
    then_mean_difference_over_seed_pairs(run, sign=+1)


def test_S40a_el_registro_anota_cada_edicion(w):
    """S40a — El registro anota cada edición

    Dado el campo de referencia con semilla 7, con una constante cambiada en el día 3 y una charca quitada en el día 6
    Cuando leo el registro de ediciones tras el día 10
    Entonces contiene dos entradas, con su día, operación, objeto y valores
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 3)
    when_change_constant(w, "adults.daily_mort_basal", 0.80)
    when_run_until(w, 6)
    pool = when_read(w, "charcas")["items"][0]
    when_remove(w, "charca", pool["id"])
    when_run_until(w, 10)
    log = read_edit_log(w)
    assert len(log) == 2
    assert [e["day"] for e in log] == [3, 6]
    assert log[0]["object"] == "adults.daily_mort_basal" and 0.80 in log[0]["values"].values()
    assert log[1]["object"] == pool["id"] and log[1]["kind"] == "charca"


def test_S40b_repetir_un_registro_de_ediciones_da_el_mismo_resultado(w):
    """S40b — Repetir un registro de ediciones da el mismo resultado

    Dado el registro de ediciones de S40a
    Cuando repito la ejecución desde cero con semilla 7 aplicando ese registro hasta el día 10
    Entonces el estado completo en el día 10 es idéntico al de la ejecución original
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 3)
    when_change_constant(w, "adults.daily_mort_basal", 0.80)
    when_run_until(w, 6)
    when_remove(w, "charca", when_read(w, "charcas")["items"][0]["id"])
    when_run_until(w, 10)
    original = dump_state(w)
    when_replay(w, read_edit_log(w), seed=7, until=10)
    then_state_equal(w, original, w.last["state"])


def test_S41_una_edicion_cambia_el_sistema_de_poblacion(w):
    """S41 — Una edición cambia el sistema de población

    Dado el campo de referencia ampliado a 200 personas, transmisión activa, población máxima 1.000 y las 20 semillas
    Cuando, en el día 5, añado 100 hembras infecciosas repartidas por igual entre las celdas que tienen personas y continúo hasta el día 30
    Entonces, en media, las personas infecciosas al día 30 son más que sin las hembras
    """
    def run(seed, edited):
        e = given_reference_field(w, seed=seed, name=f"p{seed}{edited}", people=200, transmission=True,
                                  population_limit=1000)
        when_run_until(w, 5, engine=e)
        if edited:
            cells = sorted({p["home_cell"] for p in when_read(w, "personas", engine=e)["items"]})
            specs = [{"sex": "female", "infection_state": "infeccioso",
                      "pos_x_m": (cells[i % len(cells)][1] + 0.5) * 1000.0,
                      "pos_y_m": (7 - cells[i % len(cells)][0] + 0.5) * 1000.0} for i in range(100)]
            when_add_batch(w, "mosquito", specs, engine=e)
            then_accepted(w)
        when_run_until(w, 30, engine=e)
        return sum(1 for p in when_read(w, "personas", engine=e)["items"] if p["state"] == "infeccioso")
    then_mean_difference_over_seed_pairs(run, sign=+1)
