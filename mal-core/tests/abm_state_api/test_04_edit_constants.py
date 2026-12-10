"""Layer 1 mirrored as executable scenarios: Editing constants (P4).

Plan: docs/plans/in-process/abm-state-api/abm-state-api.md (layer 1 FROZEN, tag
atdd-layer1-frozen-abm-state-api). Scenario ID in the test name, Gherkin text in
the docstring. Red harness: every test must fail with NotImplementedError from
the empty SUT. Do not edit these files to make a test pass (ATDD rule).
"""
from abm_state_dsl import *  # noqa: F401,F403
from abm_state_dsl import REFERENCE_GRID, SEEDS_20, expected_cell  # noqa: F401


def test_S27_cambiar_una_constante_numerica_estando_detenido(w):
    """S27 — Cambiar una constante numérica estando detenido

    Dado el campo de referencia detenido con 5 días completados, temperatura fija de 25 °C y las 20 semillas
    Cuando bajo la supervivencia diaria base de los adultos de 0,87 a 0,65 y continúo hasta el día 15
    Entonces la lectura de esa constante da 0,65 en todos los días siguientes
      Y el cambio queda anotado en el registro de ediciones con su día
      Y, en media, los adultos vivos al día 15 son menos que sin la edición
    """
    def run(seed, edited):
        e = given_reference_field(w, seed=seed, name=f"s{seed}{edited}", temperature_c=25.0)
        when_run_until(w, 5, engine=e)
        if edited:
            when_change_constant(w, "adults.daily_mort_basal", 0.65, engine=e)
            then_accepted(w)
        for d in range(6, 16):
            when_run_until(w, d, engine=e)
            if edited:
                assert when_read(w, "constantes", {"path": "adults.daily_mort_basal"}, engine=e)["value"] == 0.65
        if edited:
            assert any(x["op"] == "change_constant" and x["day"] == 5 for x in read_edit_log(w, e))
        return len(when_read(w, "mosquitos", engine=e)["items"])
    then_mean_difference_over_seed_pairs(run, sign=-1)


def test_S28a_cambiar_una_constante_entera(w):
    """S28a — Cambiar una constante entera

    Dado el campo de referencia detenido, y una constante entera marcada "usada" en el inventario de P1a
    Cuando la cambio a otro valor y continúo 3 días
    Entonces se lee el valor nuevo, con su tipo entero, en cada uno de esos días
    """
    given_reference_field(w)
    path = next(c["path"] for c in constants_inventory(w) if c["type"] == "integer" and not c["unused"])
    old = when_read(w, "constantes", {"path": path})["value"]
    when_change_constant(w, path, old + 1)
    for d in (1, 2, 3):
        when_run_until(w, d)
        c = when_read(w, "constantes", {"path": path})
        assert c["value"] == old + 1 and c["type"] == "integer"


def test_S28b_cambiar_una_constante_booleana(w):
    """S28b — Cambiar una constante booleana

    Dado el campo de referencia detenido, y una constante booleana marcada "usada" en el inventario de P1a
    Cuando la invierto y continúo 3 días
    Entonces se lee el valor nuevo, con su tipo booleano, en cada uno de esos días
    """
    given_reference_field(w)
    path = next(c["path"] for c in constants_inventory(w) if c["type"] == "boolean" and not c["unused"])
    old = when_read(w, "constantes", {"path": path})["value"]
    when_change_constant(w, path, not old)
    for d in (1, 2, 3):
        when_run_until(w, d)
        c = when_read(w, "constantes", {"path": path})
        assert c["value"] is (not old) and c["type"] == "boolean"


def test_S29_cambiar_una_lista(w):
    """S29 — Cambiar una lista

    Dado el campo de referencia detenido
    Cuando sustituyo la lista de horas de cada fase del día por otra de la misma longitud
    Entonces se lee la lista nueva entera, también tras continuar 3 días
    """
    given_reference_field(w)
    path = "integration.phase_duration_hours"
    old = when_read(w, "constantes", {"path": path})["value"]
    new = different_value(old)
    assert new != old and len(new) == len(old) or len(new) == len(old) + 1
    when_change_constant(w, path, new)
    then_accepted(w)
    assert when_read(w, "constantes", {"path": path})["value"] == new
    when_run_until(w, 3)
    assert when_read(w, "constantes", {"path": path})["value"] == new


def test_S30_cambiar_una_constante_de_una_especie(w):
    """S30 — Cambiar una constante de una especie

    Dado el campo de referencia detenido, temperatura fija de 25 °C y las 20 semillas
    Cuando bajo la supervivencia diaria del macho de la especie activa de 0,87 a 0,65 y continúo hasta el día 15
    Entonces se lee el valor nuevo
      Y, en media, los machos vivos al día 15 son menos que sin la edición
      Y las constantes de otras especies no cambian
    """
    inv = constants_inventory(w)
    others = [c["path"] for c in inv if c["path"].startswith("species.") and ".active." not in c["path"]][:3]
    assert others, "precondition: the inventory lists constants of other species"
    baseline = {p: when_read(w, "constantes", {"path": p}, engine=given_reference_field(w, seed=1, name="b%d" % i))["value"]
                for i, p in enumerate(others)}
    def run(seed, edited):
        e = given_reference_field(w, seed=seed, name=f"m{seed}{edited}", temperature_c=25.0)
        if edited:
            when_change_constant(w, "species.active.male.daily_mort_basal", 0.65, engine=e)
            then_accepted(w)
            assert when_read(w, "constantes", {"path": "species.active.male.daily_mort_basal"}, engine=e)["value"] == 0.65
        when_run_until(w, 15, engine=e)
        if edited:
            for p in others:
                assert when_read(w, "constantes", {"path": p}, engine=e)["value"] == baseline[p]
        return sum(1 for m in when_read(w, "mosquitos", engine=e)["items"] if m["sex"] == "male")
    then_mean_difference_over_seed_pairs(run, sign=-1)


def test_S31_una_constante_sin_uso_no_se_edita(w):
    """S31 — Una constante sin uso no se edita

    Dado una constante marcada "sin uso" en el inventario
    Cuando intento cambiarla
    Entonces se rechaza con el motivo "solo lectura"
      Y el valor no cambia
    """
    given_reference_field(w)
    path = next(c["path"] for c in constants_inventory(w) if c["unused"])
    old = when_read(w, "constantes", {"path": path})["value"]
    when_change_constant(w, path, different_value(old))
    then_rejected(w, "READ_ONLY", "solo lectura")
    assert when_read(w, "constantes", {"path": path})["value"] == old
