"""S1, S2, S6, S6b, S6c: the single access gives what the old command line gave (plan abm-handle-unico §3)."""
import pytest

from unico_dsl import *  # noqa: F401,F403

AOI = "accra-synth-10x10"


@pytest.mark.migration
@pytest.mark.parametrize("name", ["standard", "pools", "transmission"])
def test_S1_same_outputs_as_the_old_command_line(w, name):
    """S1. Mismas salidas que la CLI vieja.  TRANSITORIO: borrar al cerrar el plan

    Dado cada una de las tres entradas de referencia y su referencia congelada
    Cuando se ejecuta el ABM
    Entonces la carpeta de salida tiene los mismos ficheros que la referencia, y el código de salida es 0
    """
    run = when_run_abm(w, given_reference_input(name))
    then_outputs_equal_reference(w, run, name)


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


@pytest.mark.migration
def test_S6_malariasim_abm_uses_the_single_access(w):
    """S6. `malariasim abm` usa el acceso único.  TRANSITORIO: borrar al cerrar el plan

    Dado la entrada estándar con su manifiesto
    Cuando se ejecuta `malariasim abm` con esa entrada
    Entonces los ficheros son los de S1 y el código de salida es 0
    Nota: basta con una ejecución corta (10 días); no hace falta una simulación extensa.
    """
    run = when_run_command(w, "abm", {"aoi": AOI, "days": 10, "seed": 1})
    then_outputs_equal_reference(w, run, "standard")


@pytest.mark.migration
@pytest.mark.parametrize("command", ["validate-detections", "validate-cases"])
def test_S6b_other_commands_use_the_same_access(w, command):
    """S6b. Las demás órdenes usan el mismo acceso.  TRANSITORIO: borrar al cerrar el plan

    Dado el código de `malariasim validate-detections` y de `malariasim validate-cases`
    Cuando se lee la función de cada orden en cli.py
    Entonces llama a `run_abm_from_manifest` (la misma función que `abm`) y no nombra el binario
      ni `via_api` (decisión del autor, 2026-12-12: no se ejecutan, no hay datos de Ghana en las máquinas de prueba)
    """
    import re
    from pathlib import Path
    src = (Path(__file__).resolve().parents[2] / "src" / "mal_core" / "cli.py").read_text(encoding="utf-8")
    name = command.replace("-", "_")
    m = re.search(rf"def {name}\(.*?(?=\n@app\.command|\Z)", src, re.S)
    assert m, f"no se encontró la función de {command} en cli.py"
    body = m.group(0)
    assert "run_abm_from_manifest(" in body, f"{command} no llama a run_abm_from_manifest"
    assert "CppAbmWrapper" not in body and "via_api" not in body, f"{command} nombra el binario o via_api"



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
