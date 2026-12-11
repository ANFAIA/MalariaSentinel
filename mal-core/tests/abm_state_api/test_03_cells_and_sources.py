"""Layer 1 mirrored as executable scenarios: Cell filtering, cell convention, single source, cost.

import math
Plan: docs/plans/in-process/abm-state-api/abm-state-api.md (layer 1 FROZEN, tag
atdd-layer1-frozen-abm-state-api). Scenario ID in the test name, Gherkin text in
the docstring. Red harness: every test must fail with NotImplementedError from
the empty SUT. Do not edit these files to make a test pass (ATDD rule).
"""
from abm_state_dsl import *  # noqa: F401,F403
from abm_state_dsl import REFERENCE_GRID, SEEDS_20, expected_cell  # noqa: F401


def test_S20a_todo_lo_que_hay_en_una_celda(w):
    """S20a — Todo lo que hay en una celda

    Dado el campo de carga mayor con semilla 7
    Cuando pido todo lo que hay en la celda (fila 3, columna 4)
    Entonces recibo exactamente los mosquitos, personas, charcas y enjambres situados en esa celda, y ninguno de otras
    """
    given_load_field(w, seed=7)
    cell = (3, 4)
    got = when_read_cells(w, [cell])
    for kind in ("mosquitos", "personas", "charcas", "enjambres"):
        assert all(i["cell"] == cell for i in got[kind]), kind
        everything = when_read(w, kind)["items"]
        expect = sorted(i["id"] for i in everything if i["cell"] == cell)
        assert sorted(i["id"] for i in got[kind]) == expect, kind
    assert got["mosquitos"], "precondition: the cell holds mosquitos in the load field"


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
    rows, cols = REFERENCE_GRID
    empties = [(r, c) for r in range(rows) for c in range(cols)
               if not any(when_read_cells(w, [(r, c)]).values())]
    assert empties, "precondition: the load field has at least one empty cell"
    for items in when_read_cells(w, [empties[0]]).values():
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


def test_S21a_una_entidad_se_encuentra_en_la_celda_donde_esta_prueba_dura(w):
    """S21a — Una entidad se encuentra en la celda donde está (prueba dura)

    Dado el campo ancho con un mosquito, una persona, una charca y un enjambre en posiciones conocidas,
      repartidas en las latitudes 4,6, 8,0 y 11,4 y en los bordes este y norte,
      y con la celda esperada de cada posición calculada fuera del motor
    Cuando pido lo que hay en cada una de esas celdas
    Entonces cada entidad aparece en su celda esperada y en ninguna otra
    """
    rows, cols = 779, 551
    given_wide_field(w, seed=7)
    # near latitude 4.6, 8.0 and 11.4 (rows 768, 389, 11), plus east and north borders
    spots = [(768, 100), (389, 275), (11, 500)]
    placed = []
    for (r, c) in spots:
        x, y = (c + 0.5) * 1000.0, (rows - 1 - r + 0.5) * 1000.0
        assert expected_cell(x, y, rows, cols) == (r, c)
        placed.append(((r, c), x, y))
    placed.append(((300, 550), cols * 1000.0 - 1.0, (rows - 1 - 300 + 0.5) * 1000.0))     # east border, inside
    placed.append(((0, 300), 300500.0, rows * 1000.0))                                    # north border, inside
    for cell, x, y in placed:
        assert expected_cell(x, y, rows, cols) == cell
    ids = {}
    for cell, x, y in placed:
        ids[(cell, "mosquitos")] = when_add(w, "mosquito", {"sex": "female", "pos_x_m": x, "pos_y_m": y})["id"]
        ids[(cell, "personas")] = when_add(w, "persona", {"home_cell": cell, "sex": "female"})["id"]
        ids[(cell, "charcas")] = when_add(w, "charca", {"pos_x_m": x, "pos_y_m": y, "area_m2": 50.0, "type": "permanent"})["id"]
        ids[(cell, "enjambres")] = when_add(w, "enjambre", {"pos_x_m": x, "pos_y_m": y, "capacity": 10})["id"]
    for cell, _, _ in placed:
        got = when_read_cells(w, [cell])
        for kind in ("mosquitos", "personas", "charcas", "enjambres"):
            assert ids[(cell, kind)] in [i["id"] for i in got[kind]], (cell, kind)
            for other, _, _ in placed:
                if other != cell:
                    assert ids[(other, kind)] not in [i["id"] for i in got[kind]], (cell, other, kind)


def test_S21b_la_rejilla_de_densidad_cuenta_en_la_misma_celda(w):
    """S21b — La rejilla de densidad cuenta en la misma celda

    Dado el campo ancho del escenario S21a
    Cuando leo la rejilla de densidad de adultos
    Entonces cada mosquito se cuenta en su celda esperada
    """
    rows, cols = 779, 551
    given_wide_field(w, seed=7)
    cells = [(768, 100), (389, 275), (11, 500)]
    for (r, c) in cells:
        when_add(w, "mosquito", {"sex": "female", "pos_x_m": (c + 0.5) * 1000.0,
                                 "pos_y_m": (rows - 1 - r + 0.5) * 1000.0})
    grid = read_density_grid(w)
    for (r, c) in cells:
        here = len(when_read_cells(w, [(r, c)], kinds=("mosquitos",))["mosquitos"])
        assert here >= 1 and grid[r][c] == here, (r, c)


def test_S21c_la_siembra_cae_en_la_celda_elegida(w):
    """S21c — La siembra cae en la celda elegida

    Dado el campo ancho con adultos sembrados en posiciones conocidas, con la celda esperada de cada una calculada fuera del motor
    Cuando leo los mosquitos con 0 días completados
    Entonces cada adulto sembrado se lee en su celda esperada
    """
    rows, cols = 779, 551
    lats = (4.6, 8.0, 11.4)
    spec = {"adults": [{"lat": lat, "lon": -1.0, "sex": "female", "age_days": 2} for lat in lats]}
    given_seeded_field(w, spec, wide=True)
    then_accepted(w)
    # Oracle outside the engine: metric position of a lat/lon on the field (SW corner -3.5 E, 4.5 N;
    # 111 195.08 m per degree of latitude; longitude scaled by the cosine of the point's own
    # latitude), then the plan's cell definition (plan §2).
    mpd, west, south = 111195.08023353292, -3.5, 4.5
    expected = {}
    for lat in lats:
        x = (-1.0 - west) * mpd * math.cos(math.radians(lat))
        y = (lat - south) * mpd
        expected[round(y)] = (expected_cell(x, y, rows, cols), x, y)
    items = when_read(w, "mosquitos")["items"]
    assert len(items) == len(lats)
    for m in sorted(items, key=lambda r: r["pos_y_m"]):
        cell, x, y = expected[round(m["pos_y_m"])]
        assert abs(m["pos_x_m"] - x) < 1.0 and abs(m["pos_y_m"] - y) < 1.0, (m, x, y)
        assert m["cell"] == cell, (m["cell"], cell)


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


def test_S24_animacion_vista_de_depuracion_y_escenarios_ven_lo_mismo(w):
    """S24 — Animación, vista de depuración y escenarios ven lo mismo

    Dado el campo de referencia con 10 días completados y semilla 7
    Cuando cuento las hembras adultas leyendo el estado, en la vista de depuración y en la animación de población
    Entonces los tres números son iguales
    """
    given_reference_field(w, seed=7)
    when_run_until(w, 10)
    n_state = sum(1 for m in when_read(w, "mosquitos")["items"] if m["sex"] == "female")
    assert n_state > 0
    assert n_state == debug_view_count(w, w.main, "female_adults") == animation_count(w, w.main, "female_adults")


def test_S25_migrar_un_consumidor_no_cambia_lo_que_produce_temporal(w):
    """S25 — Migrar un consumidor no cambia lo que produce (TEMPORAL)

    Dado una ejecución de referencia con semilla 7, con la referencia regenerada tras P1b
    Cuando la animación y la vista de depuración se generan leyendo el estado por la interfaz nueva
    Entonces son idénticas en contenido a las de antes de la migración
    """
    before = consumer_output(w, "animation", 7, "legacy"), consumer_output(w, "debug_view", 7, "legacy")
    after = consumer_output(w, "animation", 7, "state_api"), consumer_output(w, "debug_view", 7, "state_api")
    assert all(before) and all(after), "precondition: both consumers produce output"
    then_outputs_equal(w, before, after)


def test_S26_coste_sin_uso(w):
    """S26 — Coste sin uso

    Dado el campo de carga mayor con semilla 7, con 4 hilos y la misma compilación salvo la interfaz de estado
    Cuando se ejecuta sin que nadie lea, edite ni pare, 15 veces alternando con y sin interfaz
    Entonces el límite superior del intervalo de confianza del 95 % del cociente entre las medianas de tiempo del bucle de días (con interfaz entre sin interfaz) es como máximo 1,02
    """
    with_times, without_times = [], []
    for _ in range(15):                                  # alternating, to cancel drift
        with_times.append(time_days_loop(w, "load", 7, 4, with_state_api=True))
        without_times.append(time_days_loop(w, "load", 7, 4, with_state_api=False))
    then_median_time_within(with_times, without_times, percent=2.0, ci95=True)


def test_extra_borde_exacto_una_sola_convencion_de_celda(w):
    """Extra (plan §2, one cell convention): a position exactly on a grid line belongs to the cell
    to its north and to its west, for a mosquito and for a pool.

    Dado el campo de referencia, con un adulto sembrado y una charca añadida exactamente en y = 4 000 m, x = 3 000 m
    Cuando leo el adulto y la charca con 0 días completados
    Entonces los dos están en la celda que contiene la línea por su lado norte y oeste
    """
    spec = {"adults": [{"x": 3000.0, "y": 4000.0, "sex": "female", "age_days": 2}]}
    given_seeded_field(w, spec)
    then_accepted(w)
    when_add(w, "charca", {"pos_x_m": 3000.0, "pos_y_m": 4000.0, "area_m2": 50.0, "type": "permanent"})
    then_accepted(w)
    want = expected_cell(3000.0, 4000.0, *REFERENCE_GRID)
    (m,) = when_read(w, "mosquitos")["items"]
    new_pool = max(when_read(w, "charcas")["items"], key=lambda r: r["id"])
    assert m["cell"] == want == (4, 3)
    assert new_pool["cell"] == want
