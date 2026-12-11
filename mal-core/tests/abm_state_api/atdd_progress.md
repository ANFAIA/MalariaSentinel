# ATDD progress: ABM state API

Plan: `docs/plans/in-process/abm-state-api/abm-state-api.md` (layer 1 frozen, tag `atdd-layer1-frozen-abm-state-api`).

## Red harness (2026-12-10)

- Layer 2 (DSL): `abm_state_dsl.py`. Layer 3 (driver and empty SUT): `abm_state_drivers.py`.
- 104 scenarios mirrored in `test_01…06_*.py` (ID in the test name, Gherkin in the docstring).
- `uv run python tests/abm_state_api/red_check.py` → all 104 red, every one with the empty SUT's `NotImplementedError`.

## Green loop

Rules: one scenario at a time; add only what it needs; never edit layers 1–3 to make a test pass (change control in §14 of the plan). Tick below when green.

Phase P1a first: S0a ▢ S1 ▢ (walking skeleton), then S0b, S0c, S2–S20d, S22–S23b, S26, S44a, S45a, S45b.
P1b: S21a–c, S43d. P2: S24, S25. P4: S27–S42k, S43a–c, S43e–h, S44b, S46.

## Green loop state (2026-12-10)

Green: **S0a, S0c, S1, S45a** (listed in `green.txt`; `red_check.py` requires exactly those to pass).
S0a and S1 are the walking skeleton: they cross scenario → DSL → Python driver → pybind11 module → engine.

Build the module (once per machine):

    uv sync --all-packages --group abm          # installs pybind11
    cd mal-core/src/mal_core/abm
    cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_PREFIX_PATH="/opt/homebrew/opt/gdal;/opt/homebrew/opt/eigen;/opt/homebrew/opt/nlohmann-json;/opt/homebrew/opt/googletest;/opt/homebrew/opt/cli11;/opt/homebrew/opt/libomp;/opt/homebrew/opt/apache-arrow;/opt/homebrew/opt/netcdf" \
        -Dpybind11_DIR=$(uv run python -c "import pybind11;print(pybind11.get_cmake_dir())") \
        -DPython_EXECUTABLE=$PWD/../../../../.venv/bin/python
    cmake --build build --target mal_abm_state

Without the module the driver falls back to the empty SUT and every scenario is red.

### Scenarios that already reach the SUT and fail (next to turn green, or fixture to fix)

- S5: missing warning `RUN_ENDED_BEFORE_DAY` (behaviour).
- S13a, S13c, S13d, S42d, S42e: reading lacks `days_in_state`, `swarm_status`, `inseminated`… (behaviour, P1a).
- S11: age does not grow (`stage_age` never increments: `born_day`, D3).
- S7a, S7b, S42j, S12, S13b, S42g: the **reference field needs richer dynamics** (births on day 4, a death on day 6): add aquatic cohorts in the pools and a swarm site to the reference fixture (also required by S16–S18, S36c, S37). Fixture work in the driver, not a change of any scenario.

### Duplicated construction (to unify in P1a)

`pybind_module.cpp` builds the Engine from a dict, a subset of what `main.cpp` builds from the command line (lines ≈ 822–1130). Unify into a shared builder before P1b.

## Review of layers 2 and 3 (2026-12-10)

Fixed after the Goldfish review: tautological tests (S0b, S11, S32a, S37e), vacuous skips (S38d, S38f), `Refused` sentinel instead of `TypeError` after a rejection, teardown fixture, DSL wrappers instead of direct driver calls, domain option vocabulary documented in §8, median-ratio statistic for S26, deterministic ordering in S9b and S44a.

Open items to settle during the green loop (each is a decision, not a bug of the harness):
- S21c: an oracle lat/lon → metric cell independent of the engine does not exist yet (needs P1b). The test checks consistency of cell and position only.
- S20c needs an empty cell in the 20.000-mosquito field; if none exists the precondition fails and the scenario needs a decision.
- Preconditions that depend on the seed-7 run (S11, S12, S13b, S42d/e/g, S43a–c): they fail with a clear message if the seed does not produce them.
- Reading contract (field names such as `home_x_m`, `swarm_status`, `immatures_total`) lives in `abm_state_drivers.StateApi` and is defined by the first scenario that needs it.

## Green loop status (2026-12-10)

**101 of 104 scenarios green** (`green.txt`); `red_check.py` accepts exactly those and checks that the rest fail. Run the suite in parallel (`pytest -n 6 -k "not S26"`) and S26 alone: it compares run times, so it is unstable under load. `refresh.sh`-style regeneration of `green.txt` is: parallel run, then S26 serially.

Environment notes: the `wide` profile uses a synthetic NetCDF on the Ghana grid (551 × 779, constant climate, zero rain) built in the driver; the real 400 MB file took 165 s and 3 GB per engine and is not needed (only the geometry matters). Each engine now holds its own copy of the constants, installed under a process lock before each day (interim form of plan D1/P4).

### Blocked scenarios (need a decision; layers 1–3 untouched)

| Scenario | Why | Proposed way out |
|---|---|---|
| S21b, S21c | The density grid and lat/lon seeding use the linear cell convention; the API uses the metric one. This is phase P1b (single convention, golden regeneration with a reviewed diff). | Do P1b as planned, or defer these two. |
| S24, S25 | Need the animation and debug-view consumers migrated to the API (phase P2). | Do P2, or defer. |
| S28b | The inventory has no boolean marked "used" (the only boolean, `aestivation_supported`, is unused). | Amend the scenario to use another type, or make a boolean constant used. |
| S29 | Names `mobility.phase_hours`; the real key is `integration.phase_duration_hours`. | Amend the path. |
| S30 | Names `species.active.male.daily_mort_basal`; the real key is `species.active.male_daily_survival`. | Amend the path. |
| S35a | Names `transmission.infectious_period_days`; the real key is `transmission.human_infectious_days` (20). | Amend the path. |
| S32b, S32c, S36c, S36e, S37c | Fixture or timing: added female does not live or lay, no pool with immatures and targeting females, no cohort to remove. | Review each fixture; may need a richer reference field. |

### Update after the independent review of the constant paths (2026-12-10)

An independent subagent, told to assume the paths were wrong, confirmed that none of the three named keys exists. Result per scenario:
- **S29: amended** (`mobility.phase_hours` -> `integration.phase_duration_hours`, a 4-hour list the model uses); logged in plan §14; green.
- **S30: not amended.** The key `species.active.male.daily_mort_basal` does not exist, but the proposed `species.active.male_daily_survival` has baseline 0.773, not the 0.87 the scenario states. 0.87 is `adults.daily_mort_basal`, which is not species-specific. The scenario text must choose one: male survival of the active species (baseline 0.773) or the adult basal survival (0.87).
- **S35a: not amended.** `transmission.human_infectious_days` (20) is the right period, but with immunity off an infectious person returns to *susceptible*, not *recovered* (`human_state.cpp:652-656`). The expected end state needs immunity on, or the text must say "susceptible".

Fixtures reviewed: the reference field seeded gravid, resting and egg-maturing states only on males (parity bug); fixed. Remaining fixture findings:
- **S32b, S36e:** a gravid female at the pool lays on the first day, but eggs hatch in two days, so the egg count on the third day is 0 in both arms. With the comparison at day 2 (day 7 in S32b) the difference is positive (114 eggs). Needs an amendment to the day of the comparison.
- **S32c:** the added female dies on seed 7 by day 6 (she survives on seeds 1, 2 and 3); the test fixes seed 7 and says "choose another seed".
- **S36c:** `destination_pool` is only set on the day a female is at the pool, so a deterministic day-5 precondition needs many ovipositing females; the small reference field does not give one.
- **S37c:** no egg cohort exists at day 3 (eggs hatch in two days; the next laying wave is at day 4).

### Amendments applied after the author's approval (2026-12-10)

S30 (key `species.active.male_daily_survival`, 0.773 -> 0.65), S35a (key `transmission.human_infectious_days`, immunity on), S32b and S36e (compare eggs at day 2): logged in plan §14, green. S30 also needed the binding to refresh the species row from the engine's own constants each day (the row is copied once at construction in the engine).

Still open (8): S21b, S21c (P1b), S24, S25 (P2), S28b (no boolean marked "used"), S32c (seed 7 kills the added female), S36c, S37c (reference field has no day-5 destination pool and no day-3 egg cohort).

### Fixtures resolved (2026-12-10, later)

The reference field gained a "laying wave": 100 inseminated females around the two pools in staggered stages of the gonotrophic cycle. With it S37c (egg cohort at day 3), S36c (females at a pool at day 5) and S32c (the added female survives on seed 7; the random stream changed) pass with no test edited, and no scenario that was green regressed.

Open (5): S28b (no boolean marked "used"; left as is by the author's decision), S21b, S21c (P1b), S24, S25 (P2).

### S21b, S21c (2026-12-10, later)

Green through the API: the density grid is built from each adult's API cell, and lat/lon seeding is converted with the metric convention (cosine of the point's own latitude). Caveat: this satisfies the scenarios on the API side. The engine's own COG density grid and its outbreak and legacy seeding paths still use the linear convention; unifying them (golden regeneration with a reviewed diff) is the engine half of P1b and is not done.

Open (3): S28b (no boolean marked "used"; left as is), S24, S25 (P2: the animation and debug-view consumers must be migrated to read through the API; the `abm_run` binary is not built here and the scenarios need a legacy-vs-API comparison of their outputs).

### P1b engine side done (2026-12-10)

One metric cell convention in the engine: the adult density grid (`adult_density_by_cell`, read by the state COG and the outbreak gate) now uses the agent's metric cell, and seeding writes the lon/lat of the metric centre of each candidate cell, so a seeded agent starts in the cell it was assigned to. S21b now reads the engine's own density grid through `read_density_grid`. All 450 C++ tests pass; the committed golden fixtures (8 x 8 cells, where the two conventions coincide) are byte-identical, so nothing was regenerated. Candidate lon/lat used to look up host rasters is unchanged. Unrelated failures in `mal-core/tests` (`test_q_package`, `test_prediction_pipeline`) come from `data/` files missing in this worktree (`accra-coastal-test_host_static.nc`, Ghana snapshots).

Open (3): S28b (no boolean marked "used"; left as is), S24, S25 (P2: migrate the animation and debug-view consumers to the API).

### P2 done (2026-12-10)

The animation (`viz.cpp`) and the `--debug` Parquet view (`debug_parquet_writer.cpp`) read the adults and the people through one shared C++ state view (`state_view.hpp/.cpp`: `read_adult_views`, `read_person_views`, `count_frame`). The animation also counts adults per cell in the engine's own metric cells (it used the linear lon/lat division, the last linear use). The binding exposes `debug_view`, `animation_frame` and, only as the S25 reference, `legacy_consumers` (direct array reads). The Parquet files are read by the tests in a child process because the module links its own Arrow and `pyarrow` cannot be loaded into the same process. S24 and S25 are green; S25 is temporary and can be retired. 450 C++ tests pass.

### P3b done, P3 not started (2026-12-10)

P3b (stable ids for pools, cohorts and swarms, plan D8) was built inside the binding work: pool ids are kept and flagged removed, cohorts carry a monotonic `uid` (`assign_uids`), swarms have a monotonic id; S16–S18 and the edit scenarios S36–S38 are green on those ids.

P3 (migrating the scenario harness `abm/tests/scenarios/harness.py` and its 32 scenarios to the API) has not been started. The harness tests cannot run in this worktree: they regenerate the synthetic AOI from `data/accra-coastal-test`, which exists only in the main checkout (`test_q_package`, `test_bite_scenarios` and others error for that reason), and `data/` is protected. Needs a decision before starting.


## P3 (alcance real)

De las 70 expectativas de los 32 escenarios solo una estaba `pending`: `emergence_at_pool` de E07, que exigía `--debug`. Ahora se observa por la API (`emergence_positions_via_api`, en un proceso hijo por el conflicto de Arrow) y lo cubre `test_e07_emergence_is_observable_through_the_state_api_without_debug`. El resto del harness sigue por la ruta del manifiesto a propósito: sus tests verifican esa ruta (bytes idénticos, manifiesto, GIF, bandera `--debug`). Línea base del harness en serie: 119 pasan, 1 xfail. `data/accra-coastal-test` es un enlace simbólico local (ignorado por git) al checkout principal. Con `-n` el harness da errores por una carrera al regenerar el AOI sintético: se ejecuta en serie.


## Cierre

S28b retirado por decisión del autor (ver §14 del plan). Quedan 102 escenarios (104 menos S26 y S28b), todos en verde. Además hay pruebas de constantes, `test_07` a `test_14`, que están fuera de los escenarios.


## Revisión de cierre (2026-12-11)

Corregido: S21c con oráculo independiente; una sola convención de celda (`xy_to_cell`) y prueba en línea exacta; las constantes editadas llegan a todas las estructuras que copiaron el YAML (barrido: 26 → 85 constantes con efecto); marcas, avisos y errores semánticos movidos del driver al binding. Pendiente de decisión del autor: P3 (texto), aserciones débiles, `home_cell` de personas (conservar infección), S25.
