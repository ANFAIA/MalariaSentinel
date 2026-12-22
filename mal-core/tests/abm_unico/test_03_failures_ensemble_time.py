"""S7, S8, S8b, S9: failures, ensembles and the time limit (plan abm-handle-unico §3)."""
from unico_dsl import *  # noqa: F401,F403


def test_S7_an_engine_failure_arrives_as_an_error(w):
    """S7. Un fallo del motor llega como error.

    Dado E07, semilla 1, con un límite de población de 5 (el escenario siembra 22; el motor lo supera el día 1)
    Cuando se ejecuta el ABM
    Entonces el código es distinto de 0 y el mensaje contiene «rollout 1» y «día 1»
    """
    run = when_run_abm(w, given_max_population(given_scenario("E07", seed=1, days=10), 5))
    then_failed_and_message_has(run, "rollout 1", "día 1")


def test_S8_ensemble(w):
    """S8. Ensemble.

    Dado el AOI sintético sin escenario, 30 días, y un ensemble de 3 rollouts con la semilla base 1
    Cuando se ejecuta el ABM con 3 rollouts, y en vivo las tres ejecuciones simples de las semillas 1, 2 y 3
    Entonces los nombres siguen la convención de ensemble (sufijo `_seed000k` del rollout k = 0, 1, 2; `swarm_sites.json`
      es el del rollout 0); los sidecars guardan n_rollouts = 3 y rollout_index 0, 1, 2; y los datos de cada rollout k
      (todos menos los .json y `_transmission_debug.jsonl`) son idénticos a los de la ejecución simple de la semilla k
    """
    inp = given_plain_input(seed=1, days=30)
    run = when_run_abm(w, inp, rollouts=3)
    then_ensemble_names_follow_convention(run, 3)
    then_ensemble_sidecars(run, 3)
    solos = [when_run_abm(w, given_plain_input(seed=k, days=30)) for k in (1, 2, 3)]
    then_rollouts_equal_solo_runs(run, solos)


def test_S8b_one_rollout_fails(w):
    """S8b. Un rollout falla.

    Dado el AOI sintético sin escenario, 30 días, y un ensemble de 3 rollouts con la semilla base 1, y la misma
      ejecución sin fallo; en la primera, el rollout 2 (semilla 2) falla (el fallo se inyecta en el lanzador de procesos)
    Cuando se ejecuta el ABM
    Entonces el código es distinto de 0, el mensaje contiene «rollout 2», y los datos de los rollouts 1 y 3 son
      iguales a los de la ejecución sin fallo
    """
    inp = given_plain_input(seed=1, days=30)
    clean = when_run_abm(w, inp, rollouts=3)
    run = when_run_abm(w, inp, rollouts=3, failing_rollout=2)
    then_failed_and_message_has(run, "rollout 2")
    then_rollouts_equal_clean_run(run, clean, (1, 3))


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
