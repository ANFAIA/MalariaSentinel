"""The constants of the group 4 (mating, thermal and habitat types): each effective constant takes effect when it is
edited during a run, the swarm size law and the swarm field follow their constants, and the constants that nothing
reads are refused as read-only with the reason (plan abm-state-api, group 4, 2026-12-11).

Three kinds of check:
- an effective constant is edited at day 2 of a run (stopped) and the complete state must differ from the same run
  without the edit (same seed); a scenario gives the females and the males their places so that the constant reaches
  its use (a male in a swarm, a female in the tie of a swarm and a person, a temperature in the thermal window);
- a constant that the swarm field or its size law reads is applied at the day boundary: K(s) is drawn again, and the
  field is generated again before the first day (only for a field the command line generated);
- a constant no reader takes is refused as read-only, with the reason.
"""
from __future__ import annotations

import pytest

from abm_state_dsl import *  # noqa: F401,F403

EDIT_DAY = 2
DAYS = 20
CX, CY = 2100.0, 2400.0     # a point of the reference field (inside its cell grid)
# The activity of the species only in the evening: the swarm is a candidate only in the window phase (evening).
EVENING_ONLY = [0.0, 1.0, 0.0, 0.0]


# ------------------------------------------------------------ helpers ---
def _scenario(w, name, days, **flags):
    """A reference engine whose people and adults are given by the test (no seeded adults or people)."""
    spec = w.sut._spec("reference", 7, days)
    spec.update(flags)
    spec["people"], spec["adults"], spec["swarm_sites"] = [], [], []
    spec["z_fixed"] = None
    return spec


def _register(w, name, spec):
    w.sut._engines[name] = w.sut._call(lambda: w.sut._m.create_engine_cli(w.sut._world_config(spec)))
    w.engines.append(name)
    return name


def _edited_and_control(w, make, path, value, days=DAYS, edit_day=EDIT_DAY, before=()):
    """Two engines from `make(name)`; `before` edits go to both before the run, then the edited one alone takes
    `path` = `value` at `edit_day` (stopped), and both run on to `days`. Returns the complete state of each."""
    a = make("edited")
    b = make("control")
    for name in (a, b):
        for p, v in before:
            when_change_constant(w, p, v, engine=name)
            then_accepted(w)
    for name in (a, b):
        when_run_until(w, edit_day, engine=name)
    when_change_constant(w, path, value, engine=a)
    then_accepted(w)
    for name in (a, b):
        when_run_until(w, days, engine=name)
    return dump_state(w, a), dump_state(w, b)


def _inseminated(w, engine):
    return len(_inseminated_ids(w, engine))


def _inseminated_ids(w, engine):
    """The females inseminated in the engine now (a death takes one away, so the new ones are the difference of ids)."""
    return {m["id"] for m in when_read(w, "mosquitos", engine=engine)["items"]
            if str(m["sex"]).lower() in ("female", "f", "1") and m.get("inseminated")}


def _cluster(n_fem=256, n_male=3, site=(CX, CY)):
    """Females in a 16 x 16 block next to a swarm site, `n_male` males in the site (the mating test of the probes)."""
    adults = [{"x": site[0] + 0.1 * k, "y": site[1], "sex": "male", "swarm_site": 0, "state": "HOST_SEEKING"}
              for k in range(n_male)]
    pts = [(-0.45 + 0.06 * i, -0.45 + 0.06 * j) for i in range(16) for j in range(16)][:n_fem]
    adults += [{"x": site[0] + dx, "y": site[1] + dy, "sex": "female", "inseminated": False, "state": "HOST_SEEKING"}
               for dx, dy in pts]
    return adults


def _mating_engine(w, name, days=DAYS, cap=3, q=0.3, days_run=None):
    spec = _scenario(w, name, days)
    spec["swarm_sites"] = [{"x": CX, "y": CY, "capacity": 100}]
    spec["adults"] = _cluster()
    _register(w, name, spec)
    when_change_constant(w, "mating.male_females_per_night_max", cap, engine=name)
    then_accepted(w)
    when_change_constant(w, "mating.male_detection_q", q, engine=name)
    then_accepted(w)
    return name


def _tie_engine(w, name, days=3, n_male=5, d=20.0, n_fem=120):
    """A tie of the roulette: females between a swarm site and a person, both 20 m away (the swarm's olfactory band
    is 10-30 m, the person's 0,5-50 m); the males (n_male) sit in the site, so its weight is w * (M / ref)^beta."""
    spec = _scenario(w, name, days)
    spec["people"] = [{"x": CX - d, "y": CY, "state": "SUSCEPTIBLE", "timer_days": 0.0}]
    spec["adults"] = [{"x": CX + dx, "y": CY + dy, "sex": "female", "inseminated": False, "state": "HOST_SEEKING"}
                      for dx, dy in [(-0.4 + 0.08 * (i % 10), -0.4 + 0.08 * (i // 10)) for i in range(n_fem)]]
    spec["adults"] += [{"x": CX + d + 0.05 * k, "y": CY, "sex": "male", "swarm_site": 0, "state": "HOST_SEEKING"}
                       for k in range(n_male)]
    spec["swarm_sites"] = [{"x": CX + d, "y": CY, "capacity": 10000}]
    _register(w, name, spec)
    return name


def _tie_before():
    """The tie runs with the evening flight only, and the swarm's law of attraction as the constants give it."""
    return [("species.active.activity_weights", EVENING_ONLY)]


def _tie_mid_run(w, path, value, extra_before=(), days=3, edit_day=1):
    """The tie of `_tie_engine` edited mid-run: the first day's females have gone to the person or to the site, so
    a second cohort of the same females is added to both engines at the edit day (the same in both), and the edit
    of `path` reaches the flights of the cohort after the boundary."""
    edited = _tie_engine(w, "edited", days=days)
    control = _tie_engine(w, "control", days=days)
    for name in (edited, control):
        for p_, v in _tie_before() + list(extra_before):
            when_change_constant(w, p_, v, engine=name)
            then_accepted(w)
    for name in (edited, control):
        when_run_until(w, edit_day, engine=name)
    cohort = [{"sex": "female", "pos_x_m": CX + dx, "pos_y_m": CY + dy, "age_days": 3}
              for dx, dy in [(-0.4 + 0.08 * (i % 10), -0.4 + 0.08 * (i // 10)) for i in range(120)]]
    for name in (edited, control):
        when_add_batch(w, "mosquito", cohort, engine=name)
        then_accepted(w)
    when_change_constant(w, path, value, engine=edited)
    then_accepted(w)
    for name in (edited, control):
        when_run_until(w, days, engine=name)
    return dump_state(w, edited), dump_state(w, control)


def _swarm_field_engine(w, name, days=DAYS):
    """Females 0,4 m from a site with males (they land) and females 20 m away (they see the site only when its
    olfactory and visual reach is larger than 20 m): the swarm's radii matter to both groups."""
    spec = _scenario(w, name, days)
    spec["swarm_sites"] = [{"x": CX, "y": CY, "capacity": 100}]
    near = [{"x": CX + dx, "y": CY + dy, "sex": "female", "inseminated": False, "state": "HOST_SEEKING"}
            for dx, dy in [(0.4, 0.0), (-0.4, 0.0), (0.0, 0.4), (0.0, -0.4)] for _ in range(20)]
    far = [{"x": CX + 20.0 + 0.1 * (i % 8), "y": CY + 0.1 * (i // 8), "sex": "female", "inseminated": False,
            "state": "HOST_SEEKING"} for i in range(60)]
    males = [{"x": CX + 0.1 * k, "y": CY, "sex": "male", "swarm_site": 0, "state": "HOST_SEEKING"} for k in range(4)]
    spec["adults"] = near + far + males
    _register(w, name, spec)
    return name


def _thermal_engine(w, name, temperature=25.0, days=DAYS):
    """The reference field at a constant temperature (25 C is inside every thermal window), with the aquatic stages
    and the females."""
    return given_reference_field(w, seed=7, days=days, name=name, temperature_c=temperature)


# ----------------------------------------------- effective: thermal ---
@pytest.mark.parametrize("path,value", [
    ("thermal.egg_development_scale", 0.0),         # from 0.00062: no egg develops
    ("thermal.egg_development_tmin_c", 26.0),       # from 10: at 25 C the eggs do not develop
    ("thermal.egg_development_tmax_c", 24.0),       # from 40: above 24 C no egg develops
    ("thermal.larva_development_tmin_c", 26.0),     # from 10: the larvae stop at 25 C
    ("thermal.larva_development_tmax_c", 24.0),     # from 40
    ("thermal.pupa_development_scale", 0.0),        # from 0.00066: no pupa develops
    ("thermal.pupa_development_tmin_c", 26.0),      # from 12
    ("thermal.pupa_development_tmax_c", 24.0),      # from 40
    ("thermal.efd_tmin_c", 26.0),                   # from 16: no egg batch at 25 C
    ("thermal.efd_tmax_c", 24.0),                   # from 34: no egg batch above 24 C
    ("thermal.efd_topt_c", 20.0),                   # from 25, at 30 C: the modifier (efd(30) / efd(topt)) changes
], ids=lambda p: p if isinstance(p, str) else str(p))
def test_extra_thermal_constant_counts_when_edited_mid_run(w, path, value):
    """Extra — an edited thermal constant counts from the next day boundary, in the stage it governs

    Dado el campo de referencia a 25 C con estados acuáticos y hembras
    Cuando edito la constante térmica a mitad de la ejecución (día 2) y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    temperature = 30.0 if path == "thermal.efd_topt_c" else 25.0   # the optimum only matters away from its peak
    edited, control = _edited_and_control(w, lambda n: _thermal_engine(w, n, temperature), path, value)
    assert edited != control, f"editing {path} changed nothing"


# The maximum egg production (thermal.efd_max_eggs_per_day) is read live by egg_production_rate. The modifier of a
# batch is efd(T) / efd(topt): the maximum cancels out while it is above 0, and only a zero maximum (the optimum
# then gives 0, and the modifier is 0) changes the dynamics. So the edit counts, and it changes the state only at 0.
@pytest.mark.parametrize("value,changes", [(0.0, True), (0.25, False), (1.0, False)],
                         ids=["zero_changes", "quarter_same", "one_same"])
def test_extra_egg_maximum_counts_and_changes_the_state_only_when_zero(w, value, changes):
    """Extra — the egg maximum is effective, and it matters only at 0 (above 0 the modifier does not depend on it)

    Dado el campo de referencia a 30 C con hembras y estados acuáticos (el óptimo térmico no es el máximo)
    Cuando edito thermal.efd_max_eggs_per_day a mitad de la ejecución (día 2) y continúo
    Entonces con 0 el estado difiere de la ejecución sin editar (no hay puestas); con 0,25 o 1 es el mismo, bit a bit
    """
    edited, control = _edited_and_control(w, lambda n: _thermal_engine(w, n, 30.0), "thermal.efd_max_eggs_per_day", value)
    assert (edited != control) == changes, f"M = {value}: state differs = {edited != control}, expected {changes}"


def test_extra_a_negative_egg_maximum_is_refused_with_the_value_kept(w):
    """Extra — a negative maximum of the egg production is refused, and the value stays

    Dado el campo de referencia
    Cuando edito thermal.efd_max_eggs_per_day a -1
    Entonces se rechaza con WRONG_VALUE, y su valor no cambia
    """
    name = given_reference_field(w, seed=7, days=2, name="ref")
    old = when_read(w, "constantes", {"path": "thermal.efd_max_eggs_per_day"}, engine=name)["value"]
    when_change_constant(w, "thermal.efd_max_eggs_per_day", -1.0, engine=name)
    then_rejected(w, "WRONG_VALUE")
    assert when_read(w, "constantes", {"path": "thermal.efd_max_eggs_per_day"}, engine=name)["value"] == old


# ------------------------------------------------- effective: mating ---
def test_extra_female_cap_per_night_is_read_by_the_night(w):
    """Extra — the cap of females per male per night (male_females_per_night_max) limits the inseminations

    Dado un sitio con 3 machos, 256 hembras buscadoras y la detección de los machos a 0,3
    Cuando la cap es 1, 3 o 6 (la ejecución de una noche)
    Entonces las inseminadas son 2, 6 y 15: la cap de cada noche limita a los machos del sitio
    """
    counts = {}
    for cap in (1, 3, 6):
        name = _mating_engine(w, f"cap{cap}", days=1, cap=cap, q=0.3)
        when_run_until(w, 1, engine=name)
        counts[cap] = _inseminated(w, name)
    assert counts[1] < counts[3] < counts[6], counts


def test_extra_female_cap_edited_mid_run_counts_for_the_next_night(w):
    """Extra — an edited cap counts for the night after the edit

    Dado el sitio con 3 machos y 256 hembras, cap 3, detección 0,3
    Cuando edito la cap a 1 tras el día 1 y continúo un día
    Entonces la noche siguiente se inseminan menos hembras que en la ejecución sin editar
    """
    edited = _mating_engine(w, "edited", days=2, cap=3, q=0.3)
    control = _mating_engine(w, "control", days=2, cap=3, q=0.3)
    for name in (edited, control):
        when_run_until(w, 1, engine=name)
    first = {name: _inseminated_ids(w, name) for name in (edited, control)}
    when_change_constant(w, "mating.male_females_per_night_max", 1, engine=edited)
    then_accepted(w)
    for name in (edited, control):
        when_run_until(w, 2, engine=name)
    second_edited = _inseminated_ids(w, edited) - first[edited]
    second_control = _inseminated_ids(w, control) - first[control]
    assert len(second_edited) < len(second_control), (len(second_edited), len(second_control))


def test_extra_detection_q_zero_means_no_insemination_with_males_in_the_site(w):
    """Extra — with no detection (male_detection_q = 0) the males of a site inseminate no female

    Dado un sitio con 3 machos y 256 hembras buscadoras
    Cuando la detección de los machos es 0 y corro un día
    Entonces no se insemina ninguna hembra; con 0,3 sí
    """
    zero = _mating_engine(w, "q0", days=1, cap=3, q=0.0)
    when_run_until(w, 1, engine=zero)
    assert _inseminated(w, zero) == 0
    some = _mating_engine(w, "q03", days=1, cap=3, q=0.3)
    when_run_until(w, 1, engine=some)
    assert _inseminated(w, some) > 0


def test_extra_detection_q_edited_mid_run_stops_the_inseminations(w):
    """Extra — an edited detection counts for the pairs of the next night

    Dado el sitio con 3 machos, 256 hembras, detección 0,3
    Cuando edito la detección a 0 tras el día 1 y continúo un día
    Entonces la noche siguiente no se insemina ninguna hembra
    """
    edited = _mating_engine(w, "edited", days=2, cap=3, q=0.3)
    control = _mating_engine(w, "control", days=2, cap=3, q=0.3)
    for name in (edited, control):
        when_run_until(w, 1, engine=name)
    before = _inseminated_ids(w, edited)
    when_change_constant(w, "mating.male_detection_q", 0.0, engine=edited)
    then_accepted(w)
    for name in (edited, control):
        when_run_until(w, 2, engine=name)
    assert _inseminated_ids(w, edited) - before == set(), "a female was inseminated after the detection went to 0"
    assert _inseminated_ids(w, control) - before, "the control inseminated no female the second night"


@pytest.mark.parametrize("path,value", [
    ("mating.swarm_capture_radius_m", 0.1),          # from 0.7: the females do not reach the site's contact zone
    ("mating.swarm_olfactory_radius_m", 5.0),        # from 30: the females 20 m away no longer sense the site
    ("mating.swarm_visual_radius_m", 25.0),          # from 10: the females 20 m away see the site
], ids=["capture", "olfactory", "visual"])
def test_extra_swarm_radius_counts_when_edited_mid_run(w, path, value):
    """Extra — an edited swarm radius counts for the females that sense the site after the edit

    Dado un sitio con 4 machos, hembras al lado (0,4 m) y hembras a 20 m
    Cuando edito el radio a mitad de la ejecución (día 2) y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited, control = _edited_and_control(w, lambda n: _swarm_field_engine(w, n), path, value, before=_tie_before())
    assert edited != control, f"editing {path} changed nothing"


def test_extra_swarm_size_exponent_counts_for_the_tie_of_the_roulette(w):
    """Extra — the exponent of the swarm's size (swarm_attraction_size_exponent) weights the swarm in the tie

    With beta = 0 the site weighs w; with beta = 1 and 5 males against a reference of 100 it weighs 0,05 w, and the
    females of the tie go to the person (more bites) instead of to the site.

    Dado el empate de tramo entre un sitio con 5 machos y una persona, hembras solo de tarde
    Cuando edito beta a 1 tras el día 1 y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited, control = _tie_mid_run(w, "mating.swarm_attraction_size_exponent", 1.0)
    assert edited != control, "editing the size exponent changed nothing in the tie"


def test_extra_swarm_attraction_weight_counts_for_the_tie(w):
    """Extra — the attraction weight of the swarm counts in the tie of the roulette (no size exponent)

    Dado el empate de tramo entre el sitio y la persona, hembras solo de tarde
    Cuando edito el peso del enjambre a 100 tras el día 1 (con una segunda cohorte de hembras) y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited, control = _tie_mid_run(w, "mating.swarm_attraction_weight", 100.0)
    assert edited != control, "editing the attraction weight changed nothing in the tie"


def test_extra_male_swarm_reference_size_counts_for_the_tie_with_a_size_exponent(w):
    """Extra — the reference size of the swarm counts in the tie when the size exponent is not 0

    Dado el empate de tramo con beta = 1 y 5 machos en el sitio (weight = w * (5 / ref))
    Cuando edito la referencia a 1 tras el día 1 y continúo
    Entonces el estado completo difiere de la misma ejecución sin editar
    """
    edited, control = _tie_mid_run(w, "mating.male_swarm_reference_size", 1.0,
                                   extra_before=[("mating.swarm_attraction_size_exponent", 1.0)])
    assert edited != control, "editing the reference size changed nothing in the tie with beta = 1"


# -------------------------------------- the swarm size law (K(s)) ---
def _cli(w, name, days=3, **flags):
    return given_cli_field(w, name=name, days=days, **flags)


@pytest.mark.parametrize("path,value", [
    ("mating.swarm_size_peak_mean", 20.0),           # from 240: the capacities fall
    ("mating.swarm_size_peak_sd", 20.0),             # from 188: the spread narrows
    ("mating.swarm_size_peak_max_observed", 300.0),  # from 940: the truncation of the law moves
], ids=["mean", "sd", "max_observed"])
def test_extra_size_law_redraws_the_swarm_capacities_at_the_day_boundary(w, path, value):
    """Extra — an edited size law draws again the capacities K(s) of the swarms of the command line

    Dado el campo de la línea de órdenes (todas las capacidades salen de la ley)
    Cuando edito la ley a mitad de la ejecución (día 2) y continúo
    Entonces las capacidades cambian y el estado completo difiere del de la misma ejecución sin editar
    """
    edited = _cli(w, "edited", days=3)
    control = _cli(w, "control", days=3)
    for name in (edited, control):
        when_run_until(w, EDIT_DAY, engine=name)
    caps_before = [s["capacity"] for s in when_read(w, "enjambres", engine=edited)["items"]]
    when_change_constant(w, path, value, engine=edited)
    then_accepted(w)
    for name in (edited, control):
        when_run_until(w, 3, engine=name)
    caps_after = [s["capacity"] for s in when_read(w, "enjambres", engine=edited)["items"]]
    caps_control = [s["capacity"] for s in when_read(w, "enjambres", engine=control)["items"]]
    assert caps_after != caps_before, "the capacities did not follow the law"
    assert caps_after != caps_control
    assert dump_state(w, edited) != dump_state(w, control)


def test_extra_size_law_at_its_default_value_changes_nothing(w):
    """Extra — the default value of the law gives the same state bit for bit: nothing is drawn again

    Dado el campo de la línea de órdenes
    Cuando edito la media de la ley a su valor por defecto (240) a mitad de la ejecución
    Entonces el estado completo es el mismo que el de la ejecución sin editar
    """
    edited, control = _edited_and_control(w, lambda n: _cli(w, n, days=3), "mating.swarm_size_peak_mean", 240.0,
                                          days=3)
    assert edited == control


def test_extra_invalid_size_law_is_refused_with_the_value_kept(w):
    """Extra — a law that cannot be drawn (sd <= 0) is refused, and the constant keeps its value

    Dado el campo de la línea de órdenes
    Cuando pongo la desviación de la ley a -1
    Entonces se rechaza con WRONG_VALUE y el valor no cambia
    """
    name = _cli(w, "edited", days=3)
    old = when_read(w, "constantes", {"path": "mating.swarm_size_peak_sd"}, engine=name)["value"]
    when_change_constant(w, "mating.swarm_size_peak_sd", -1.0, engine=name)
    then_rejected(w, "WRONG_VALUE")
    assert when_read(w, "constantes", {"path": "mating.swarm_size_peak_sd"}, engine=name)["value"] == old


# -------------------------------------- the swarm field (generated again) ---
def test_extra_markers_density_regenerates_the_field_before_the_first_day(w):
    """Extra — the density of the markers generates the field again before the first day (the command line one)

    Dado el campo de la línea de órdenes, con el campo generado a 775 sitios/km2
    Cuando edito la densidad a 100 antes del día 1 y corro un día
    Entonces hay menos sitios que sin editar (100 sitios/km2 frente a 775) y el estado difiere de la ejecución sin editar
    """
    edited = _cli(w, "edited", days=1)
    control = _cli(w, "control", days=1)
    when_change_constant(w, "mating.swarm_markers_per_km2", 100.0, engine=edited)
    then_accepted(w)
    for name in (edited, control):
        when_run_until(w, 1, engine=name)
    n_edited = len(when_read(w, "enjambres", engine=edited)["items"])
    n_control = len(when_read(w, "enjambres", engine=control)["items"])
    assert n_edited < n_control, (n_edited, n_control)
    assert dump_state(w, edited) != dump_state(w, control)


def test_extra_markers_density_at_its_default_value_changes_nothing(w):
    """Extra — the default density gives the same field and the same state bit for bit

    Dado el campo de la línea de órdenes
    Cuando edito la densidad a su valor por defecto (775) antes del día 1
    Entonces el estado completo es el mismo que el de la ejecución sin editar
    """
    edited = _cli(w, "edited", days=2)
    control = _cli(w, "control", days=2)
    when_change_constant(w, "mating.swarm_markers_per_km2", 775.0, engine=edited)
    then_accepted(w)
    for name in (edited, control):
        when_run_until(w, 2, engine=name)
    assert dump_state(w, edited) == dump_state(w, control)


def test_extra_separation_regenerates_the_field_before_the_first_day(w):
    """Extra — the minimum separation generates the field again (a hard-core process) before the first day

    Dado el campo de la línea de órdenes (separación 0: proceso de Poisson puro)
    Cuando edito la separación mínima a 300 m antes del día 1 y corro un día
    Entonces hay menos sitios que sin editar (los que caben a 300 m)
    """
    edited = _cli(w, "edited", days=1)
    control = _cli(w, "control", days=1)
    when_change_constant(w, "mating.swarm_min_separation_m", 300.0, engine=edited)
    then_accepted(w)
    for name in (edited, control):
        when_run_until(w, 1, engine=name)
    assert len(when_read(w, "enjambres", engine=edited)["items"]) < len(when_read(w, "enjambres", engine=control)["items"])


def test_extra_the_field_is_regenerated_only_before_the_first_day(w):
    """Extra — after the first day the density is refused: the field is fixed for the rest of the run

    Dado el campo de la línea de órdenes detenido tras el día 1
    Cuando edito la densidad de los marcadores
    Entonces se rechaza como solo lectura (condición inicial)
    """
    name = _cli(w, "edited", days=2)
    when_run_until(w, 1, engine=name)
    when_change_constant(w, "mating.swarm_markers_per_km2", 100.0, engine=name)
    then_rejected(w, "READ_ONLY")
    assert "initial condition" in w.error.detail


def test_extra_the_field_is_not_regenerated_when_entities_were_edited(w):
    """Extra — a field is not generated again over the entities edited before the first day

    Dado el campo de la línea de órdenes con un enjambre añadido antes del día 1
    Cuando edito la densidad de los marcadores
    Entonces se rechaza como solo lectura (ediciones de entidades)
    """
    name = _cli(w, "edited", days=2)
    when_add(w, "enjambre", {"pos_x_m": 2500.0, "pos_y_m": 2500.0, "capacity": 10}, engine=name)
    then_accepted(w)
    when_change_constant(w, "mating.swarm_markers_per_km2", 100.0, engine=name)
    then_rejected(w, "READ_ONLY")
    assert "entity edits" in w.error.detail


def test_extra_a_site_added_after_the_density_edit_stays_in_the_regenerated_field(w):
    """Extra — the field is generated at the edit of the density: a site added after it is not lost at the boundary

    Dado el campo de la línea de órdenes con la densidad editada a 100 sitios/km2 antes del día 1 (sin correr)
    Cuando añado un enjambre en 2500,2500 y corro un día
    Entonces el enjambre sigue en el campo, y hay uno más que en la ejecución con la misma densidad sin añadirlo
    """
    edited = _cli(w, "edited", days=1)
    control = _cli(w, "control", days=1)
    default = _cli(w, "default", days=1)
    for name in (edited, control):
        when_change_constant(w, "mating.swarm_markers_per_km2", 100.0, engine=name)
        then_accepted(w)
    n_before = len(when_read(w, "enjambres", engine=edited)["items"])
    # the field is generated in the edit: it is read at once, with the new density (fewer sites than the default)
    assert n_before == len(when_read(w, "enjambres", engine=control)["items"]) < len(when_read(w, "enjambres", engine=default)["items"])
    added = when_add(w, "enjambre", {"pos_x_m": 2500.0, "pos_y_m": 2500.0, "capacity": 10}, engine=edited)
    then_accepted(w)
    for name in (edited, control):
        when_run_until(w, 1, engine=name)
    ids = [s["id"] for s in when_read(w, "enjambres", engine=edited)["items"]]
    assert added["id"] in ids
    assert len(ids) == len(when_read(w, "enjambres", engine=control)["items"]) + 1


def test_extra_a_site_removed_after_the_density_edit_does_not_come_back(w):
    """Extra — a site removed after the density edit is not generated again at the day boundary

    Dado el campo de la línea de órdenes con la densidad editada a 100 sitios/km2 antes del día 1
    Cuando quito el primer enjambre y corro un día
    Entonces el enjambre no vuelve, y hay uno menos que en la ejecución sin quitarlo
    """
    edited = _cli(w, "edited", days=1)
    control = _cli(w, "control", days=1)
    for name in (edited, control):
        when_change_constant(w, "mating.swarm_markers_per_km2", 100.0, engine=name)
        then_accepted(w)
    gone = when_read(w, "enjambres", engine=edited)["items"][0]["id"]
    when_remove(w, "enjambre", gone, engine=edited)
    then_accepted(w)
    for name in (edited, control):
        when_run_until(w, 1, engine=name)
    ids = [s["id"] for s in when_read(w, "enjambres", engine=edited)["items"]]
    assert gone not in ids
    assert len(ids) == len(when_read(w, "enjambres", engine=control)["items"]) - 1


def test_extra_a_field_given_by_a_scenario_is_not_generated_again(w):
    """Extra — a field the scenario gives is not generated: the density is refused

    Dado un escenario con sus propios sitios de enjambre
    Cuando edito la densidad de los marcadores
    Entonces se rechaza como solo lectura (el campo no lo generó esta ejecución)
    """
    name = _mating_engine(w, "scenario", days=2, cap=3, q=0.3)
    when_change_constant(w, "mating.swarm_markers_per_km2", 100.0, engine=name)
    then_rejected(w, "READ_ONLY")
    assert "not generated by this run" in w.error.detail


# -------------------------------------- constants no reader takes ---
VALIDATION_ONLY = ["mating.p_mate_male_fraction", "mating.p_mate_pairs_per_individual",
                   "mating.local_swarm_male_offer_factor", "mating.p_mate_size_exponent", "mating.pairs_intercept",
                   "mating.pairs_per_male_slope", "mating.swarm_radius_m", "mating.male_female_detection_distance_m",
                   "habitat_types.num_persistent"]


@pytest.mark.parametrize("path", VALIDATION_ONLY)
def test_extra_a_constant_only_the_validation_reads_is_refused_with_the_reason(w, path):
    """Extra — a constant that only the configuration validation reads is refused, with the reason that says so

    Dado el campo de referencia
    Cuando edito la constante (el validador de la configuración solo comprueba su rango; el motor no la lee)
    Entonces se rechaza como solo lectura con el motivo de la validación, y su valor no cambia
    """
    name = given_reference_field(w, seed=7, days=2, name="ref")
    old = when_read(w, "constantes", {"path": path}, engine=name)["value"]
    when_change_constant(w, path, old, engine=name)
    then_rejected(w, "READ_ONLY")
    assert w.error.detail == ("only read by the configuration validation: no reader of it reaches the state "
                              "or an output"), w.error.detail
    assert when_read(w, "constantes", {"path": path}, engine=name)["value"] == old


@pytest.mark.parametrize("path,value,reason", [
    ("habitat_types.dynamics.surface_persistent", "pluvial", "read only by the GIF renderer"),
    ("habitat_types.dynamics.crop_pluvial", "persistent", "read only by the GIF renderer"),
    ("habitat_types.types.0", "renamed_zone", "read by the Python pipeline"),
    ("mating.swarm_markers_source", "x", "no reader of it reaches the state or an output"),
    ("habitat_types.dynamics.wetland_pluvial", "persistent", "no reader of it reaches the state or an output"),
], ids=lambda p: p if isinstance(p, str) and "." in p else str(p)[:20])
def test_extra_a_constant_nothing_reads_is_refused_with_its_reason(w, path, value, reason):
    """Extra — a constant that the dynamics does not take is refused as read-only, with the reason

    Dado el campo de referencia
    Cuando edito la constante (que no llega al estado)
    Entonces se rechaza como solo lectura con el motivo, y su valor no cambia
    """
    name = given_reference_field(w, seed=7, days=2, name="ref")
    old = when_read(w, "constantes", {"path": path}, engine=name)["value"]
    when_change_constant(w, path, value, engine=name)
    then_rejected(w, "READ_ONLY")
    assert reason in w.error.detail, w.error.detail
    assert when_read(w, "constantes", {"path": path}, engine=name)["value"] == old
