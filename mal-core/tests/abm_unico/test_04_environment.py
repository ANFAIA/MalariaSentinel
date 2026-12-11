"""S10, S11, S12a, S12b, S14: environment, verdicts, build and constants (plan abm-handle-unico §3)."""
import pytest

from unico_dsl import *  # noqa: F401,F403

# E00..E42 and E-DF; the catalogue has no E23.
SCENARIO_IDS = tuple(f"E{n:02d}" for n in range(0, 43) if n != 23) + ("E-DF",)


@pytest.mark.migration
def test_S10_read_parquet_with_the_module_loaded(w):
    """S10. Leer Parquet con el módulo cargado.  TRANSITORIO: borrar al cerrar el plan

    Dado una ejecución con `--debug` que escribe el Parquet de picaduras, en un proceso donde ya están
      cargados el módulo y pyarrow
    Cuando el harness lee las picaduras
    Entonces las filas coinciden con las de una lectura en un proceso limpio, y el proceso no se cae
    """
    given_module_and_pyarrow_loaded(w)
    run = when_run_abm(w, given_scenario("standard", seed=1, days=10, debug=True))
    then_rows_equal(when_read_bites(w, run), w.sut.read_bites_clean_process(run))


@pytest.mark.migration
def test_S11_scenario_verdicts_do_not_change(w):
    """S11. Los escenarios del harness no cambian de veredicto.  TRANSITORIO: borrar al cerrar el plan

    Dado E00 a E42 y E-DF, y los veredictos que dieron en la fase 0
    Cuando se ejecutan por el acceso único
    Entonces cada uno tiene el mismo veredicto que en la fase 0
    """
    then_verdicts_equal_before(w, SCENARIO_IDS)


def test_S12a_compile(w):
    """S12a. Compilación.

    Dado una máquina con las dependencias
    Cuando se ejecuta `malariasim abm --compile`
    Entonces el módulo `mal_abm_state` queda importable desde Python
    """
    then_exit_code(when_compile(w), 0)
    then_module_importable(w)


@pytest.mark.parametrize("missing,fragment", [("pybind11", "pybind11"), ("python", "3.12")])
def test_S12b_compile_without_a_dependency(w, missing, fragment):
    """S12b. Compilación sin una dependencia.

    Dado una máquina sin `pybind11`, o con una versión de Python distinta de 3.12
    Cuando se ejecuta `malariasim abm --compile`
    Entonces el código es distinto de 0 y el mensaje contiene `pybind11` o `3.12`
    """
    then_failed_and_message_has(when_compile(w, missing=missing), fragment)


def test_S14_different_constants_in_the_same_process(w):
    """S14. Constantes distintas en el mismo proceso.

    Dado tres ejecuciones seguidas de 8 días, semilla 7, en el mismo proceso: valor por defecto de
      `thermal.larva_development_scale`, luego 0.0 desde antes del primer día, luego el valor por defecto
    Cuando se ejecutan
    Entonces el estado final de la segunda difiere del de la primera, y el de la tercera es igual al de la primera
    """
    default = given_scenario("reference_field", seed=7, days=8)
    zero = given_scenario("reference_field", seed=7, days=8, constants=(("thermal.larva_development_scale", 0.0),))
    states = []
    for inp in (default, zero, default):
        e = given_engine(w, inp)
        when_advance_to(w, e, 8)
        states.append(w.sut.read_state(e))
        w.sut.close(e)
    then_final_states_differ(states[0], states[1])
    assert states[2] == states[0], "the third run kept the constant of the second"
