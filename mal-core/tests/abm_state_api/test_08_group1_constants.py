"""Extra checks (not scenarios): nine constants of the aquatic stages, the pool stress, the adults' mortality
cap and the cohort merge take effect when edited during a run (plan abm-state-api §14, 2026-12-11).

Each constant is exercised by a field that really reaches its use. For each one the same run is made with
and without the edit; the complete state must differ from the next day boundary on.
"""
from __future__ import annotations

import pytest

from abm_state_dsl import *  # noqa: F401,F403

DAYS = 20
EDIT_DAY = 2


def _field(w, name, spec):
    """A field built from a spec that the vocabulary does not express yet (dry pools, an environment
    without salinity): the engine is registered with the driver like any other."""
    w.sut._engines[name] = w.sut._call(lambda: w.sut._m.create_engine_cli(w.sut._world_config(spec)))
    w.engines.append(name)
    return name


def _dry_spec(w):
    """Reference field whose pools dry up from the first day and hold larvae and pupae."""
    spec = w.sut._spec("reference", 7, DAYS)
    spec["z_fixed"] = 0.0
    for pool in spec["pools"]:
        pool["xi"] = 0.5
    return spec


def _environment_without_salinity(w, dst) -> str:
    """Copy of the reference climate file with no salinity series: the field has no salinity of its own."""
    import netCDF4

    src = str(w.sut._fx / "tiny_env.nc")
    with netCDF4.Dataset(src) as s, netCDF4.Dataset(dst, "w") as d:
        d.setncatts({a: s.getncattr(a) for a in s.ncattrs()})
        for dim in s.dimensions:
            size = None if s.dimensions[dim].isunlimited() else len(s.dimensions[dim])
            d.createDimension(dim, size)
        for var in s.variables:
            if var == "salinity_ppt":
                continue
            sv = s.variables[var]
            dv = d.createVariable(var, sv.datatype, sv.dimensions)
            dv.setncatts({a: sv.getncattr(a) for a in sv.ncattrs()})
            dv[:] = sv[:]
    return str(dst)


def _edited_and_control(w, make, path, value, before=(), edit_day=EDIT_DAY):
    """Two fields with the same seed; `before` edits go to both before the run, then the edited field
    alone takes `path` = `value` at `edit_day` (0: before the first day), and both run on to the end."""
    a = make("edited")
    b = make("control")
    for engine in (a, b):
        for p, v in before:
            when_change_constant(w, p, v, engine=engine)
            then_accepted(w)
        if edit_day > 0:
            when_run_until(w, edit_day, engine=engine)
    when_change_constant(w, path, value, engine=a)
    then_accepted(w)
    for engine in (a, b):
        when_run_until(w, DAYS, engine=engine)
    return dump_state(w, a), dump_state(w, b)


STRESS = [
    ("aquatic_stress.desicc_base_daily", 0.0),
    ("aquatic_stress.desicc_grace_days", 0.0),
    ("aquatic_stress.desicc_ramp_decay", 0.0),
    ("aquatic_stress.desicc_late_grace_days", 4.0),   # from day 2, 0.0 changes nothing (the run is past it)
    ("aquatic_stress.desicc_late_daily", 0.0),
    ("aquatic_stress.vulnerable_instar_max", 0),
]


@pytest.mark.parametrize("path,value", STRESS, ids=[c[0] for c in STRESS])
def test_extra_pool_desiccation_counts_for_larvae_in_a_dry_pool(w, path, value):
    """Extra — an edited desiccation constant counts for the larvae and pupae of a pool that dries up

    Dado un campo en el que las charcas se secan desde el primer día y tienen larvas y pupas
    Cuando edito la constante de la desecación a mitad de la ejecución (día 2) y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited, control = _edited_and_control(
        w, lambda n: _field(w, n, _dry_spec(w)), path, value)
    assert edited != control, f"editing {path} changed nothing in a dry pool"


def test_extra_adult_mortality_cap_counts_when_it_binds(w):
    """Extra — an edited cap on the daily mortality of adults counts when the cap is below the basal mortality

    Dado el campo de referencia, cuya mortalidad diaria básica de adultos supera el tope
    Cuando bajo el tope de mortalidad a 0.3 a mitad de la ejecución y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited, control = _edited_and_control(
        w, lambda n: given_reference_field(w, seed=7, days=DAYS, name=n), "adults.mort_cap", 0.3)
    assert edited != control, "editing adults.mort_cap changed nothing"


def test_extra_salinity_default_counts_where_the_climate_has_no_salinity(w, tmp_path):
    """Extra — an edited default salinity counts for the pools when the climate file carries no salinity

    Dado un campo cuyo archivo de clima no tiene salinidad
    Cuando subo la salinidad por defecto a 1.0 ppt a mitad de la ejecución y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    env = _environment_without_salinity(w, tmp_path / "env_without_salinity.nc")

    def make(name):
        spec = w.sut._spec("reference", 7, DAYS)
        spec["env_path"] = env
        return _field(w, name, spec)

    edited, control = _edited_and_control(w, make, "aquatic_stages.salinity_missing_psu", 1.0)
    assert edited != control, "editing aquatic_stages.salinity_missing_psu changed nothing"


def test_extra_cohort_merge_lnp_tolerance_counts_when_merge_is_wide(w):
    """Extra — an edited log-population tolerance for merging cohorts counts when the development tolerance is wide

    Dado un campo con la tolerancia de desarrollo de fusión ancha y alta densidad de larvas
    Cuando subo la tolerancia de log-población de fusión a 1.15 a mitad de la ejecución y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    before = [("cohort.merge_tolerance", 1.0), ("larva.capacity_per_m2", 5.0)]
    edited, control = _edited_and_control(
        w, lambda n: given_reference_field(w, seed=7, days=DAYS, name=n), "cohort.merge_lnp_tolerance", 1.15,
        before=before)
    assert edited != control, "editing cohort.merge_lnp_tolerance changed nothing"


def test_extra_adult_mortality_floor_counts_in_a_cold_field(w):
    """Extra — an edited floor on the daily mortality of adults counts when the floor binds (cold field)

    Dado un campo a 10 °C, en el que el piso de mortalidad liga en los machos
    Cuando subo el piso de mortalidad de adultos a 0.7 a mitad de la ejecución y continúo
    Entonces el estado completo difiere del de la misma ejecución sin editar
    """
    edited, control = _edited_and_control(
        w, lambda n: given_reference_field(w, seed=7, days=DAYS, name=n, temperature_c=10.0),
        "adults.mort_floor", 0.7)
    assert edited != control, "editing adults.mort_floor changed nothing at 10 C"


@pytest.mark.parametrize("path,value", [
    ("oviposition.edge_weight", 0.0),
    ("oviposition.none_weight", 0.0),
    ("oviposition.perception_radius_m", 0.0),
    ("oviposition.timeout_days", 0),
], ids=["edge_weight_0", "none_weight_0", "perception_radius_0", "timeout_days_0"])
def test_extra_oviposition_value_the_search_cannot_use_is_refused_on_edit(w, path, value):
    """Extra — an oviposition value that the search cannot be built with is refused when edited, not at the next day

    Dado el campo de referencia detenido
    Cuando edito una constante de oviposición con un valor que el buscador no admite (0 o 0 días)
    Entonces la edición se rechaza con WRONG_VALUE, y el motor sigue corriendo sin error
    """
    given_reference_field(w, seed=7, days=DAYS)
    when_change_constant(w, path, value)
    then_rejected(w, "WRONG_VALUE")
    when_run_until(w, 2)
    assert w.error is None, "the refused edit must not break the run"
