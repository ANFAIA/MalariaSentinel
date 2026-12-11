"""S7, S8, S8b, S9: failures, ensembles and the time limit (plan abm-handle-unico §3)."""
from unico_dsl import *  # noqa: F401,F403


def test_S7_an_engine_failure_arrives_as_an_error(w):
    """S7. Un fallo del motor llega como error.

    Dado E07, semilla 1, con un límite de población de 5 (el escenario siembra 21; el motor lo supera el día 1)
    Cuando se ejecuta el ABM
    Entonces el código es distinto de 0 y el mensaje contiene «rollout 1» y «día 1»
    """
    run = when_run_abm(w, given_max_population(given_scenario("E07", seed=1, days=10), 5))
    then_failed_and_message_has(run, "rollout 1", "día 1")


def test_S8_ensemble(w):
    """S8. Ensemble.

    Dado tres rollouts con la semilla base 1 (semillas 1, 2 y 3)
    Cuando se ejecuta el ABM
    Entonces hay los mismos nombres y sidecar que da hoy la CLI para un ensemble de tres, y los datos de cada rollout
      son idénticos a ejecutar esa semilla sola
    """
    std = given_standard_input()
    run = when_run_abm(w, std, rollouts=3)
    then_ensemble_names_follow_reference(w, run, "ensemble3")
    then_rollouts_equal_solo_runs(w, std, run, (1, 2, 3))


def test_S8b_one_rollout_fails(w):
    """S8b. Un rollout falla.

    Dado tres rollouts con la semilla base 1, el rollout 2 (semilla 2) falla (fallo inyectado en el lanzador)
    Cuando se ejecuta el ABM
    Entonces el código es distinto de 0, el mensaje contiene «rollout 2», y los rollouts 1 y 3 son los de una ejecución sin fallo
    """
    std = given_standard_input()
    run = when_run_abm(w, std, rollouts=3, failing_rollout=2)
    then_failed_and_message_has(run, "rollout 2")
    then_rollouts_equal_solo_runs(w, std, run, (1, 3))


def test_S9_time_limit(w):
    """S9. Límite de tiempo.

    Dado una ejecución de 365 días con un límite de 2 s y un reloj falso que avanza 1 s por día completado
    Cuando el límite vence
    Entonces se detiene con 2 días completados, el código de salida es 124 y el mensaje contiene «timeout»;
      el motor puede ejecutarse de nuevo en el mismo proceso
    """
    inp = given_scenario("standard", seed=1, days=365)
    given_fake_clock(w, seconds_per_day=1)
    run = when_run_abm(w, inp, timeout_s=2)
    then_exit_code(run, 124)
    then_failed_and_message_has(run, "timeout")
    then_days_completed(run, 2)
    then_can_run_again(w, given_standard_input())
