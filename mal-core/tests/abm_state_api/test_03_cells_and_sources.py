"""Layer 1 mirrored as executable scenarios: Cell filtering, cell convention, single source, cost.

Plan: docs/plans/in-process/abm-state-api/abm-state-api.md (layer 1 FROZEN, tag
atdd-layer1-frozen-abm-state-api). Scenario ID in the test name, Gherkin text in
the docstring. Red harness: every test must fail with NotImplementedError from
the empty SUT. Do not edit these files to make a test pass (ATDD rule).
"""
from abm_state_dsl import *  # noqa: F401,F403
from abm_state_dsl import expected_cell  # noqa: F401


def test_S20a_todo_lo_que_hay_en_una_celda(w):
    """S20a — Todo lo que hay en una celda

    Dado el campo de carga mayor con semilla 7
    Cuando pido todo lo que hay en la celda (fila 3, columna 4)
    Entonces recibo exactamente los mosquitos, personas, charcas y enjambres situados en esa celda, y ninguno de otras
    """
    given_load_field(w, seed=7)
    got = when_read_cells(w, [(3, 4)])
    for kind, items in got.items():
        assert all(i["cell"] == (3, 4) for i in items), kind
    everything = when_read(w, "mosquitos")["items"]
    assert len(got["mosquitos"]) == sum(1 for m in everything if m["cell"] == (3, 4))


def test_S20b_un_conjunto_de_celdas(w):
    """S20b — Un conjunto de celdas

    Dado el campo de carga mayor con semilla 7
    Cuando pido un conjunto de celdas
    Entonces recibo la unión de lo que hay en cada una, sin duplicados
    """
    given_load_field(w, seed=7)
    cells = [(3, 4), (5, 5)]
    union = when_read_cells(w, cells)
    ids = [m["id"] for m in union["mosquitos"]]
    assert len(ids) == len(set(ids))
    singles = sum(len(when_read_cells(w, [c])["mosquitos"]) for c in cells)
    assert len(ids) == singles


def test_S20c_una_celda_vacia(w):
    """S20c — Una celda vacía

    Dado el campo de carga mayor con semilla 7
    Cuando pido una celda sin nada
    Entonces recibo listas vacías
    """
    given_load_field(w, seed=7)
    empty = next(c for c in ((r, k) for r in range(8) for k in range(8))
                 if not any(when_read_cells(w, [c]).values()))
    for items in when_read_cells(w, [empty]).values():
        then_empty(w, items)


def test_S20d_una_celda_fuera_de_la_rejilla(w):
    """S20d — Una celda fuera de la rejilla

    Dado el campo de carga mayor con semilla 7
    Cuando pido una celda fuera de la rejilla
    Entonces se rechaza con el motivo "fuera del mapa"
    """
    given_load_field(w, seed=7)
    when_read_cells(w, [(99, 99)])
    then_rejected(w, "OUT_OF_MAP", "fuera del mapa")


def test_S21a_una_entidad_se_encuentra_en_la_celda_donde_esta_pr(w):
    """S21a — Una entidad se encuentra en la celda donde está (prueba dura)

    Dado el campo ancho con un mosquito, una persona, una charca y un enjambre en posiciones conocidas,
      repartidas en las latitudes 4,6, 8,0 y 11,4 y en los bordes este y norte,
      y con la celda esperada de cada posición calculada fuera del motor
    Cuando pido lo que hay en cada una de esas celdas
    Entonces cada entidad aparece en su celda esperada y en ninguna otra
    """
    rows, cols = 779, 551
    given_wide_field(w, seed=7)
    # cells near latitude 4.6, 8.0 and 11.4, east and north borders (row = rows-1-floor(y/cell))
    targets = [(768, 100), (389, 275), (11, 500), (11, 550), (0, 300)]
    placed = []
    for (r, c) in targets:
        x, y = (c + 0.5) * 1000.0, (rows - 1 - r + 0.5) * 1000.0
        assert expected_cell(x, y, rows, cols) == (r, c)
        placed.append(((r, c), when_add(w, "mosquito", {"sex": "female", "pos_x_m": x, "pos_y_m": y})["id"]))
    for (cell, mid) in placed:
        here = when_read_cells(w, [cell], kinds=("mosquitos",))["mosquitos"]
        assert mid in [m["id"] for m in here]
        assert all(mid not in [m["id"] for m in when_read_cells(w, [o], kinds=("mosquitos",))["mosquitos"]]
                   for (o, _) in placed if o != cell)


def test_S21b_la_rejilla_de_densidad_cuenta_en_la_misma_celda(w):
    """S21b — La rejilla de densidad cuenta en la misma celda

    Dado el campo ancho del escenario S21a
    Cuando leo la rejilla de densidad de adultos
    Entonces cada mosquito se cuenta en su celda esperada
    """
    rows, cols = 779, 551
    given_wide_field(w, seed=7)
    x, y = (275 + 0.5) * 1000.0, (rows - 1 - 389 + 0.5) * 1000.0
    mid = when_add(w, "mosquito", {"sex": "female", "pos_x_m": x, "pos_y_m": y})["id"]
    grid = w.sut.read_density_grid(w.main)
    assert grid[389][275] >= 1
    assert grid[389][275] == len(when_read_cells(w, [(389, 275)], kinds=("mosquitos",))["mosquitos"])


def test_S21c_la_siembra_cae_en_la_celda_elegida(w):
    """S21c — La siembra cae en la celda elegida

    Dado el campo ancho con adultos sembrados en posiciones conocidas, con la celda esperada de cada una calculada fuera del motor
    Cuando leo los mosquitos con 0 días completados
    Entonces cada adulto sembrado se lee en su celda esperada
    """
    rows, cols = 779, 551
    spec = {"adults": [{"lat": 8.0, "lon": -1.0, "sex": "female", "age_days": 2}]}
    given_seeded_field(w, spec, wide=True)
    then_accepted(w)
    m = when_read(w, "mosquitos")["items"][0]
    # the expected cell is computed outside the engine from the sown metric position (plan §2)
    assert m["cell"] == expected_cell(m["pos_x_m"], m["pos_y_m"], rows, cols)


def test_S22_combinar_filtros(w):
    """S22 — Combinar filtros

    Dado el campo de carga mayor con semilla 7
    Cuando pido solo las hembras grávidas de un conjunto de celdas
    Entonces recibo exactamente ese subconjunto
      Y no aparecen los demás
    """
    given_load_field(w, seed=7)
    cells = [(3, 4), (5, 5), (2, 2)]
    got = when_read(w, "mosquitos", {"cells": cells, "sex": "female", "gonotrophic_state": "gravid"})["items"]
    everything = when_read(w, "mosquitos")["items"]
    expect = [m["id"] for m in everything if m["cell"] in cells and m["sex"] == "female"
              and m["gonotrophic_state"] == "gravid"]
    assert sorted(m["id"] for m in got) == sorted(expect)


def test_S23a_mundo_vacio(w):
    """S23a — Mundo vacío

    Dado un campo sin mosquitos ni inmaduros
    Cuando leo mosquitos, picaduras y cohortes
    Entonces cada lectura devuelve una lista vacía
    """
    given_empty_field(w)
    for kind in ("mosquitos", "picaduras", "cohortes"):
        then_empty(w, when_read(w, kind)["items"])


def test_S23b_agregado_por_celdas(w):
    """S23b — Agregado por celdas

    Dado el campo de carga mayor con semilla 7
    Cuando pido el recuento de mosquitos por celda, separado por sexo
    Entonces la suma de todas las celdas coincide con el total de vivos de cada sexo
    """
    given_load_field(w, seed=7)
    counts = when_count_by_cell(w, "mosquitos", by="sex")
    alive = when_read(w, "mosquitos")["items"]
    for sex in ("male", "female"):
        then_sum_matches(w, [c[sex] for c in counts.values()], sum(1 for m in alive if m["sex"] == sex))


def test_S24_animacion_vista_de_depuracion_y_escenarios_ven_lo_(w):
    """S24 — Animación, vista de depuración y escenarios ven lo mismo

    Dado el campo de referencia con 10 días completados y semilla 7
    Cuando cuento las hembras adultas leyendo el estado, en la vista de depuración y en la animación de población
    Entonces los tres números son iguales
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 10)
    n_state = sum(1 for m in when_read(w, "mosquitos")["items"] if m["sex"] == "female")
    assert n_state == w.sut.debug_view_count(w.main, "female_adults") == w.sut.animation_count(w.main, "female_adults")


def test_S25_migrar_un_consumidor_no_cambia_lo_que_produce_temp(w):
    """S25 — Migrar un consumidor no cambia lo que produce (TEMPORAL)

    Dado una ejecución de referencia con semilla 7, con la referencia regenerada tras P1b
    Cuando la animación y la vista de depuración se generan leyendo el estado por la interfaz nueva
    Entonces son idénticas en contenido a las de antes de la migración
    """
    before = w.sut.debug_view_count(None, "reference_output", seed=7, via="legacy")
    after = w.sut.debug_view_count(None, "reference_output", seed=7, via="state_api")
    then_outputs_equal(w, before, after)


def test_S26_coste_sin_uso(w):
    """S26 — Coste sin uso

    Dado el campo de carga mayor con semilla 7, con 4 hilos y la misma compilación salvo la interfaz de estado
    Cuando se ejecuta sin que nadie lea, edite ni pare, 15 veces alternando con y sin interfaz
    Entonces el límite superior del intervalo de confianza del 95 % del cociente entre las medianas de tiempo del bucle de días (con interfaz entre sin interfaz) es como máximo 1,02
    """
    ratios = []
    for _ in range(15):
        with_api = w.sut.time_days_loop(profile="load", seed=7, threads=4, interface=True)
        without = w.sut.time_days_loop(profile="load", seed=7, threads=4, interface=False)
        ratios.append(with_api / without)
    then_ratio_ci_upper_within(ratios, 1.02)
