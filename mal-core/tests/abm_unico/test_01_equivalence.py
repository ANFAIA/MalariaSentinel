"""S2, S6c: determinism and invalid inputs of `malariasim abm` (plan abm-handle-unico §3)."""
import pytest

from unico_dsl import *  # noqa: F401,F403

AOI = "accra-synth-10x10"


def test_S2_determinism(w):
    """S2. Determinismo.

    Dado la entrada estándar
    Cuando se ejecuta dos veces con la semilla 1, y una vez con la semilla 2
    Entonces las dos primeras dan los mismos ficheros y el mismo estado final; la de la semilla 2, un estado final distinto
    """
    std = given_standard_input()
    first, second = when_run_abm(w, std), when_run_abm(w, std)
    other = when_run_abm(w, given_scenario(std.kind, seed=2))
    then_outputs_equal(first, second)
    then_final_states_equal_and_differ_from(first, second, other)


@pytest.mark.parametrize("args,fragment", [
    ({"aoi": AOI, "days": 10, "manifest_missing": "hosts"}, "hosts"),
    ({"aoi": "no-such-aoi", "days": 10}, "no-such-aoi"),
    ({"aoi": AOI, "days": 0}, "--days"),
], ids=["manifest-missing-field", "unknown-aoi", "zero-days"])
def test_S6c_invalid_inputs(w, args, fragment):
    """S6c. Entradas inválidas.

    Dado un manifiesto al que le falta un campo, un AOI que no existe, o `--days 0`
    Cuando se ejecuta `malariasim abm`
    Entonces el código es distinto de 0 y el mensaje nombra el elemento inválido
    """
    run = when_run_command(w, "abm", args)
    then_failed_and_message_has(run, fragment)
