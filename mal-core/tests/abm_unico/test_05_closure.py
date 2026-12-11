"""S13a, S13b: no second path is left (plan abm-handle-unico §3). Structural searches; they need no engine."""
import pytest

from unico_dsl import *  # noqa: F401,F403


@pytest.mark.migration
def test_S13a_the_second_path_is_gone(w):
    """S13a. Cierre del segundo camino.  TRANSITORIO: borrar al cerrar el plan

    Dado el código y los scripts del repositorio (mal-core/src, tools, mal-execution, .github; no docs/) al terminar la fase 4
    Cuando se busca el objetivo `add_executable(mal_abm_fast`, `via_api`, `observe`, `MAL_SCENARIO_ROUTE`, un
      subproceso que lance Python en el wrapper, y un import del wrapper en el harness
    Entonces no aparece ninguno y `runner.run_abm` usa el Handle
    """
    then_nothing_found(when_search_for_second_path())


@pytest.mark.migration
def test_S13b_the_hook_is_gone(w):
    """S13b. Cierre del gancho.  TRANSITORIO: borrar al cerrar el plan

    Dado el mismo ámbito al terminar la fase 5
    Cuando se busca `RunHook`, `CliHook`, el fichero `main.cpp` y la función `int run_cli(`
    Entonces no aparece ninguno
    """
    then_nothing_found(when_search_for_the_hook())
