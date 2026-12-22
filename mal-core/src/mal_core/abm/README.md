- API on the grid: `set_mobility`, `is_out` (= `is_away`), `position`,
  `displacement`, `is_indoor`, `fill_indoor_mask(day)` and, in F2, `set_phase(phase, day)`:
  it writes `cur_x/cur_y = position(...)` and rebuilds the bin index (`build_spatial_index`),
  so `nearest_to_segment`, `track_step` and the flights are unchanged. `set_phase(kPhaseHome)`
  restores `cur = home` and only marks the index stale (`index_stale()`); a debug build asserts in
  `nearest_to_segment` that it is not. `rebuild_cell_index_()` (population changed) drops the index
  of the phase too (R-9). `index_builds()` counts the rebuilds.
- Phase-major flight loop (`MosquitoSubmodel::cascade_feeding_pass`, only when
  `MobilityConfig::enabled()`): `fill_indoor_mask(day)`, `set_phase(DAY)` (the index `q` and the
  oracle read at the start of the day: `round_people_index()` is the same grid, rebuilt in place),
  then for each phase with flight time `set_phase(p)` and all the pending females fly it in parallel;
  the `FlightState` of every female is kept between phases (no `kBatch` split), the bite event
  carries `position(person, phase, day)` and the cell of the home, and `set_phase(HOME)` ends
  the flight. In `approx` mode only the females that will fly a person round are flown (the two
  streams that decide it are read in a pre-pass). Output with the mechanism off is byte-identical
  (`tools/abm_regression.py check --threads 1 4 8`, cases `plain`, `transmission`, `windy`, `rollouts`
  run with the radius at 0; `mobility` and `mobility_windy` pin the mechanism on).
  The `cascade_version` of the run manifest is `cascade-paso5-v1+mobility-2d` when it is on.
- Tests: `tests/test_human_routines.cpp` (all the cases of the plan, A to S) and, for E27,
  `tests/test_bite_scenarios.py`; the E00 bytes with the mechanism off in `tests/test_scenarios.py`.

# mal-abm-fast — C++ ABM Engine

Fast C++20 agent-based model engine for the **MalariaSentinel Centinela**. It
simulates mosquito population dynamics (aquatic stages, dispersal, host
seeking, oviposition) and malaria transmission (EIP, human infection states,
outbreaks) on the AOI grid, and is bit-compatible with the former M1.5 Python
ABM (~1000× faster per rollout).

**Location**: this directory — `mal-core/src/mal_core/abm/`. The engine was
consolidated here when `scripts/` was merged into `mal-core` (the old
top-level `mal-abm-fast/` package no longer exists).

## Layout

| Path | Purpose |
|---|---|
| `include/mal_abm_fast/*.hpp` | Public C++ headers (params, wire, prng, eip, climate, pool_* (registry, world, search index, cohort bank, oviposition, runtime), mosquito/human state, host_cascade, coordinator, engine, output_contract, env_reader, aoi, species_params…) |
| `include/mal_abm_fast/mobility_hash.hpp` | Daily mobility of people: hash, sex, displacement, away mask, position, indoor bit (pure functions) |
| `src/*.cpp` | Implementations (engine loop, host landscape, aquatic cohorts, transmission, wind field, seeding |
| `tests/test_*.cpp` | GoogleTest suites (climate, coordinator, eip, engine, env_reader, gonotrophic, host_cascade…) |
| `wrapper.py` | The single Python access to the engine: builds the flags and drives the Handle (`mal_abm_state.Engine`) in the same process. No subprocess on the single-run path, no binary |
| `runner.py` | Manifest-driven run orchestration (`run_abm_from_manifest()`) |
| `compile.py` | Build entry point behind `malariasim abm --compile` (also the remote-VM build path, e.g. hetzner-run) |
| `scripts/` | Input overlay / visualization utilities (hosts overlay, state/transmission visualization) |
| `include/mal_abm_fast/pool_*.hpp`, `src/pool_*.cpp`, `exploration.*` | Individual breeding pools (see the section above) |
| `cmake/` | Compiler-warning flags module |
| `mal-core/tests/test_spec_retirement_abm.py` | Output-contract checks (bands, sidecar keys, naming, NoData) |
| `mal_abm_state` (pybind11 module) | The only compiled artefact the Python side loads. `malariasim abm --compile` builds it and copies it to the place `compile.py` sets. Since plan `abm-en-directo` (F0a) it is a thin layer (`src/pybind_module.cpp`, with the Python <-> JSON conversion in `src/pybind_json.hpp`) over the library `mal_abm_state_core` (next section) |

## The state API core (`mal_abm_state_core`, plan `abm-en-directo` F0a)

The logic behind the Python `Engine` is plain C++ with no pybind11: a static library that the binding and, in F0b, a C ABI call. Arguments and results are `nlohmann::json`; every refusal is a `StateError`.

| Files (`include/mal_abm_fast/`, `src/`) | Role |
|---|---|
| `state_api.hpp` | The public header, namespace `mal_abm_fast::state`: `Handle` (the engine, its thread of whole days, hold, pause, `run_until`, `continue_run`, the edit log) and one free function per operation. Conventions of the JSON values are at its top |
| `state_handle.cpp` | `Handle` run control, `create_engine_cli` (the engine of a command-line run from its options), `write_outputs`, the day-boundary re-derivation of the constants, `Handle::log_edit` |
| `state_read.cpp` | The readings: `read_mosquitos`, `read_people`, `read_bites`, `read_pools`, `read_cohorts`, `read_swarms`, `read_stats`, `read_kind`, `read_one`, `read_in_cells`, `read_mark`, `read_density_grid`, `animation_frame`, `debug_view`, `legacy_consumers` |
| `state_constants.cpp` | `read_constants`, `change_constant` (every class of refusal: unused, python-only, identity, construction, initial condition, inactive species row, wrong type or value), `override_forcing`, `read_forcing`. Reads the lists `src/constants_*.txt` (compile definitions of the library) |
| `state_entities.cpp` | `add_entity`, `remove_entity`, `edit_entity` for mosquito, persona, charca, cohorte, enjambre |
| `state_capi.cpp` (`include/mal_abm_state.h`) | The C ABI over this library (next section) |
| `state_error.hpp`, `state_error.cpp` | `StateError{token, message}` (`what()` is `"TOKEN: message"`, as the tests compare) and the stable code of each token |
| `state_internal.hpp` | Helpers shared by the translation units (not public) |

Tokens and their stable codes (the table the C ABI of F0b publishes; numbers are never reused): `RUN_IN_PROGRESS` 1, `ENGINE_BROKEN` 2, `DAY_PASSED` 3, `RUN_ENDED` 4, `DAY_UNAVAILABLE` 5, `NOT_FOUND` 6, `OUT_OF_MAP` 7, `WRONG_TYPE` 8, `WRONG_VALUE` 9, `READ_ONLY` 10, `IMMUTABLE_FIELD` 11, `DERIVED_FIELD` 12, `REMOVE_NOT_SUPPORTED` 13, `CONSTANT_NOT_DELETABLE` 14, `CAPACITY_EXCEEDED` 15, `POPULATION_MAX` 16, `NOT_IMPLEMENTED` 17, `ENGINE_FAILED` 18; 0 is no error and 1000 a token outside the table. `tests/test_state_error.cpp` pins the table.

### The C ABI (`mal_abm_state_capi`, plan `abm-en-directo` F0b)

The door for programs that are not C++ or Python (the Rust crate of F1, a ctypes test). Header: `include/mal_abm_state.h` (the
contract is written there once: envelope, codes, operations, threads, NaN, memory); source: `src/state_capi.cpp`; tests:
`tests/test_state_capi.cpp`. It links `mal_abm_state_core` and nothing of Python. CMake builds it twice from one source:
`mal_abm_state_capi` (static; its link interface carries the engine and its dependencies, for CMake consumers) and
`mal_abm_state_capi_shared` (`libmal_abm_state_capi.dylib` / `.so`, in `build/src/`; the engine is inside it and only the
`mal_abm_state_*` functions are exported). A Rust crate should link the shared one.

| Function | Role |
|---|---|
| `mal_abm_state_create(config_json, &engine, &out_json)` | Engine from the JSON dict `create_engine_cli` takes; returns 0 or the error code |
| `mal_abm_state_call(engine, op, args_json)` | One call by operation name; always a JSON envelope |
| `mal_abm_state_stop_now / _is_running / _completed_days` | The only calls that may overlap a running day, from any thread |
| `mal_abm_state_destroy`, `_free_string`, `_code_table`, `_abi_version` | End the engine; free a returned string; the token -> code table; the ABI version |

Envelope: `{"ok":true,"result":...}` or `{"ok":false,"error":{"code":18,"token":"ENGINE_FAILED","message":"..."}}`; a caller
compares the code, never the message. Operations are those of the Python `Engine` (same names and refusals), plus
`read_summary` (below); a cell is `[row, col]`. No C++ exception crosses the boundary.

- **NaN:** JSON has no NaN; every non-finite number is written as `null` (e.g. `read_forcing`), and input is strict JSON.
- **Threads:** calls through one engine are serialized by a mutex (a read during `run_until` waits, it does not fail with
  `RUN_IN_PROGRESS`); `stop_now` is honoured at a day boundary and is lost if no run is in progress; `destroy` must not overlap
  another call (it sends `stop_now` and waits for the call in progress). Two engines in one process take turns (the global
  `cfg_mutex`, decision D1 interim). Never load torch (another OpenMP runtime) in the same process.
- **Memory:** every returned string is `malloc`'d by the library and freed with `mal_abm_state_free_string`.
- **`read_summary`** (`state_read.cpp`, also in `state_api.hpp`; not a kind of `read_kind`, `read_stats` is unchanged):
  `{day, females, males, infectious, eggs, larvae, pupae, wet_pools, pools, pools_with_immatures}`, computed as the "Now" panel of
  the GIF (`viz.cpp`: `count_frame` of the adult view, `bank.total_by_stage`, the wet and immature pool counts). `day` is the number
  of completed days. A pool removed by an edit is not counted (the GIF has no removal).
- The `[host]` scenario L1 of the plan (`mal-ui/tests/live`) compares this route with the pybind one over 30 days.

`entities_edited` is set only when an order is accepted, so a refused order does not block the later edits of the initial condition (plan abm-en-directo, L43).

## Individual breeding pools (plan `charcas-individuales`)

The engine runs individual breeding pools, which replace the former habitat patches (one candidate cell, a static
potential and a capacity per cell). The engine keeps a
registry of pools, each with a position, an area, a type and a water
threshold; larval competition per pool; a graded loss of larvae to rain; and a
gravid female that chooses a pool within her perception radius and flies to
it the same day. The model is described in
`docs/concepts/abm/odd-2010-malariasentinel.tex` (Section 7.1, 7.2 and 7.4) and
the plan is `docs/plans/completed/charcas-individuales.md`.

### The pool route (the only route)

The engine runs the individual-pool design only. There is no switch: the former
patch route (one candidate cell per GeoPackage point) has been removed. The
daily loop reads the 100 m class-count artefact (`--lc-class-fractions`), builds
the `PoolRegistry`, the `PoolWorld` and the pool cohort bank, and runs the daily
order of the plan (TP section 8).

### New files (one library per package)

| Library | Files (`include/mal_abm_fast/`, `src/`) | Role |
|---|---|---|
| `mal_pool_geo` | `pool_registry`, `pool_search_index`, `pool_world`, `pool_artifact_reader` | Generates the pools per 100 m block with a seed per pool (`mix64` of `prng`); the spatial index with bins of the perception radius, built once; the water state of the day and the dry streak per pool; the reader of the class-count artefact (fails with a clear message if it is missing). |
| `mal_pool_aquatic` | `pool_cohort_bank`, `pool_aquatic` | Sub-cohorts keyed by (pool, day of arrival, stage, instar); competition `p = s0*K/(K+N)` once per batch; loss to rain; desiccation per pool; merging of sub-cohorts. |
| `mal_pool_female` | `pool_oviposition`, `exploration` | The daily choice among pools (weights by type and distance, with a "none" option), the committed flight and the exploration walk. |
| (executable) `pools_dump` | `src/pools_dump.cpp` | Writes `id, type, x, y, area, xi` of the first N pools of a test AOI, for the C++/Python parity test of the pool mirror (`mal_core/habitat/pools.py`). |

The frozen contracts between the three libraries are
`include/mal_abm_fast/pool_interfaces.hpp` (`Pool`, `IPoolWorld`, `IPoolBank`,
`PoolParams`, `DayForcing`, `Lot`, `Emergence`, `PoolContext`); the in-memory
test double is `tests/fake_pool_world.hpp`. A change to a signature there is a
contract change and is made by the integrator, not by a package.

New unit tests: `test_pool_registry`, `test_pool_search_index`,
`test_pool_world`, `test_pool_artifact_reader` (geo); `test_competition`,
`test_rain_loss`, `test_cohort_merge`, `test_desiccation` (aquatic);
`test_gravid_search`, `test_exploration` (female). Scenarios E20-E22 and E24-E26 (there is no E08, E10, E12, E17 or E23: they are retired) live in
`tests/scenarios/` and are described in the plan (TP section 10).

## Non-human bites (plan `individualization-calibracion-picaduras`, stages C1 and C2)

A host-seeking female no longer draws a host class at the start of the day. The day
runs in two phases (`mosquito_submodel.cpp`, `cascade_feeding_pass`; the pure rules
are in `animal_feeding.hpp`, the phase-1 interface and the trained models in `round_model.hpp`):

1. **Phase 1, is there a human round?** `host_seeking.heuristic_mode` (or
   `--heuristic-mode`): `oracle` flies the full cascade and takes "she landed" as the
   human round (and records the truth, with the raw inputs of `q`, in `--debug`'s
   `_rounds_reference.jsonl`); the split of phase 2 is drawn only for the ones that landed.
   `approx` (the default, decision 19) reverses the order (option 4, author's decision 2026-12-07):
   the split to an animal is drawn first, for everyone; a split female reads a trained model `q`
   (`mal_core.abm.calibration.q_package`, `TrainedRoundModel`) only to decide whether that animal
   round exists (`U < q`) and jumps without flying; a female not split flies the full cascade
   (phase-major with the mobility, swarm included) and the landing decides, with no `q`. The
   model is the tree R50+wind chosen by the author (the people within 50 m, the nearest
   distance, the bin density, the local wind); a logistic regression is also loadable. It is read
   from `--round-model <file>` or `--round-model-dir <dir>/<species>.json` (the wrapper passes
   `mal-core/config/round_models/` unless told otherwise) and refused unless trained for this
   species, this cascade version (with or without the daily mobility) and this hash of the cascade
   parameters. `approx` with no model stops the run with an explicit error; a run with the daily
   mobility off has no model and runs the `oracle`.
2. **Phase 2, person or animal?** With a human round, `P_c = min(1, p_animal * m)`
   sends it to an animal (`species.<row>.p_animal`, `m` = animals-per-person ratio of the
   cell over `host_seeking.animal_ratio_reference`): a jump of a uniform disc
   (`host_seeking.animal_jump_radius_m`) and a meal on `HostType::OTHER`.
3. **D-F, no human round.** She bites an animal of her cell with probability
   `1 - exp(-rho * pi * R_a^2)` (`host_seeking.animal_search_radius_m`); assumption S1: finding
   an animal is biting it.

Every run writes `<stem>_run_manifest.json` (mode, model, cascade version and parameter hash, seeds,
counters of the rounds); `--debug` also writes `<stem>_rounds_reference.jsonl`. The scenarios
are E28 (adjustment of `p_animal` against the field human fraction) and E-DF (smoke
gate of the cycle with animals and no people); E27 (mobility, informative) measures the
concentration of the human bites with the daily mobility off and on.

Limitations of the plan (section 8 bis), all of them stated in the ABM document
(`docs/concepts/abm/odd-2010-malariasentinel.tex`) and the ones tied to code in `animal_feeding.hpp`:
L1 (S1, a found animal is bitten), L2 (animals have no position: search by cell),
L3 (static density), L4 (every head weighs one, the chicken dominates; pinned by
`test_animal_feeding.cpp`), L5 (the attraction data are trap captures), L6 (the cycle constants
have no cited source), L7 (no feedback of livestock on the vector), L8 (wildlife is not counted;
the `wildlife` section is not consumed), L9 (licence of Gillies and Wilkes 1972), L10 (one species per
run: `species.default_species`), L11 (no validation against the field; `p_animal` is adjusted,
not validated), L12 (the oracle is expensive: calibration only).

### The male layer (swarm sites, Paso 8)

| File | Role |
|---|---|
| `include/mal_abm_fast/swarm_site_field.hpp`, `src/swarm_site_field.cpp` | The static swarm-site field: hard-core Poisson-disk generator (seed from `--seed`, minimum separation `mating.swarm_min_separation_m` = 0 m, a pure Poisson process (the author's decision; the YAML notes that a value above 0 would give a Poisson disk, citing 11.32 m from Ouédraogo 2025), density `mating.swarm_markers_per_km2`), the spatial index, and the artefact `swarm_sites.json` (a JSON list of `{id, x_m, y_m, marker_type}` in projected metres of the AOI). |
| `src/coordinator.cpp` | `load_swarm_field`: resolves the field once per run (scenario sites, else `--swarm-sites`, else none) and caches it. A state-API edit of `mating.swarm_markers_per_km2` or `mating.swarm_min_separation_m` regenerates it before the first day, when this run generated the field (`regenerate_swarm_field_if_changed`, `state_handle.cpp`). |
| `src/mosquito_submodel.cpp` | `assign_pending_males` (site chosen at birth, weight females in reach x (1 + males assigned), loose option), `swarm_night_pass` (M(s), M_disp(s), quotas, pairing draw, retry without expiry, E43 diagnostics) and the male's own survival (`species.<row>.male_daily_survival`). |

`--swarm-sites <file>` (wrapper: manifest key `swarm_sites`, optional) pins the field of the
AOI; without it the engine generates one per run and writes `swarm_sites.json` beside
`--output`. `register_swarm_sites(aoi, file)` (`mal_core.download.catalog`) declares it in the
manifest. Tests: `test_swarm_site_field`, `test_mating`, `test_swarm_stimulus`; scenarios E13
(report), E40 (gate), E41 and E42 (reports).

The calibration sweeps of E41/E42 and the E43 long run over an AOI are in `calibration/swarm_8c/` (`sweeps.py`, `e43_long_run.py`, results in `results/`).

### The swarm as a source of stimulus (Paso 8c)

| File | Role |
|---|---|
| `include/mal_abm_fast/host_cascade.hpp`, `src/host_cascade.cpp` | `SwarmStimulus` (the site field and the keys `mating.swarm_*`) and its use in `fly_phase`: the swarm is a second source next to the people, with an olfactory band (`swarm_olfactory_radius_m`), a visual band (`swarm_visual_radius_m`) and the capture disc (`swarm_capture_radius_m`), all [EP]. Person and swarm compete by DEPTH of band; on a tie, a roulette `pref.human` against `swarm_attraction_weight x (M/ref)^beta`; the target is kept until the band is lost or something deeper appears. Reaching the capture disc ends the phase (`PhaseOutcome::swarm_site`). |
| `src/mosquito_submodel.cpp` | `cascade_feeding_pass` builds the stimulus once per day and gives it to the females that are not inseminated; the window is the EVENING phase (PLAN-DEVIATION: there is no clock inside a phase). `swarm_night_pass` reads the presence from those arrivals (`swarm_presence_today_`) and counts them in `n_swarm_arrivals` of the cohort log. In `approx` mode a female without a human round flies the window towards the swarm alone. |

`kCascadeVersion` is `cascade-paso8c-v1`: the swarm changes who lands, so a trained model q has
to be run again. Runs with no swarm field, or whose females are all inseminated, fly exactly as
before (the regression golden changed only by the new `n_swarm_arrivals` key and the version
string). A female that is not inseminated and is not host seeking (teneral, mate seeking, blood fed,
resting, egg maturing, gravid) flies the swarm window alone each evening (`swarm_only_pass` in
`cascade_feeding_pass`); the golden of the `mobility` cases was recorded again for it. Not done here:
`MATE_SEEKING` and the gating of oviposition and biting by insemination are untouched.

### Building one package (`build/<pkg>`)

Packages are built in parallel by different agents, so each one has its own
build directory and builds **only its targets**: a half-written file of another
package cannot break the build. Replace `<pkg>` by `C`, `D` or `E` (or any
name) and keep the directory under `build/`; never build in `build/` itself
when another job uses it.

```bash
# configure once
cmake -S mal-core/src/mal_core/abm -B mal-core/src/mal_core/abm/build/<pkg> \
      -G Ninja -DCMAKE_BUILD_TYPE=Release \
      "-DCMAKE_PREFIX_PATH=/opt/homebrew/opt/libomp;/opt/homebrew/opt/gdal;/opt/homebrew/opt/eigen;/opt/homebrew/opt/nlohmann-json;/opt/homebrew/opt/googletest;/opt/homebrew/opt/cli11;/opt/homebrew/opt/apache-arrow"

# build only one package: its library and its tests
cmake --build mal-core/src/mal_core/abm/build/<pkg> -j 8 \
      --target mal_pool_geo test_pool_registry test_pool_search_index test_pool_world test_pool_artifact_reader
cmake --build mal-core/src/mal_core/abm/build/<pkg> -j 8 \
      --target mal_pool_aquatic test_competition test_rain_loss test_cohort_merge test_desiccation
cmake --build mal-core/src/mal_core/abm/build/<pkg> -j 8 \
      --target mal_pool_female test_gravid_search test_exploration

# run the suites of the package
ctest --test-dir mal-core/src/mal_core/abm/build/<pkg> -R 'PoolRegistry|PoolSearchIndex|PoolWorld|PoolArtifactReader'   # package C
```

`cmake --build ... --target pool_all` builds the three libraries, all pool
tests and `pools_dump` at once (the integrator's gate). The Python side of the
pool design is tested with
`uv run --project mal-core pytest mal-core/tests/test_pools_mirror.py`.

## Daily mobility of people (plan `individualization-paso-2d`, steps F1 and F2)

People have a sex and a fixed displacement, and in each phase of each day a
fraction of them is away from home. Everything is a pure function of
`(seed, human_id, phase, day, sex)` through one hash (`include/mal_abm_fast/mobility_hash.hpp`:
`u01`, `male_of`, `displacement_of`, `is_out_of`, `position_of`, `is_indoor_of`), so
nothing depends on insertion order or thread count and nothing is stored per
person except `HumanSoA::male` and `HumanSoA::indoor_mask` (bit `p` = at home and
inside the dwelling in phase `p`).

- Configuration: the `mobility:` block of `mal-core/config/model_constants.yaml`
  (`out_radius_person_m`, `male_fraction_default`, `out_fraction.<PHASE>.<sex>`,
  `indoor_fraction.<PHASE>`), loaded into `ModelConfig::mobility` and, as floats,
  into `MobilityConfig` (`make_mobility_config`). Ranges are validated only in
  Python (`config_validation.py`). With `out_radius_person_m = 0` or all
  `out_fraction` at 0 the mechanism is off: `is_out` is always false.
- Sex: `HumanCompartmentGrid::init(..., seed, male_fraction)` takes the fraction of
  men per cell (`human_male_fraction` of `host_static.nc`, from WorldPop R2024B via
  the `worldpop_agesex` loader; `HostCell::male_fraction`,
  `Engine::residential_male_fraction_grid()`). An empty grid, or a `host_static.nc`
  without the variable, means `mobility.male_fraction_default`.
- API on the grid: `set_mobility`, `is_out` (= `is_away`), `position`,
  `displacement`, `is_indoor`, `fill_indoor_mask(day)`. **Nothing in the engine
  reads them yet**: `cur_x/cur_y` stay at the home, so a run is byte-identical to
  the one without this block. The phase-major flight loop (`set_phase`) is F2.
- Tests: `tests/test_human_routines.cpp` (cases B, C, D, E, F, G, H, L, M, Q, R, S
  of the plan; A, I, J, K, N and P are F2).

## Build

From anywhere in the repo:

```bash
malariasim abm --compile              # configure + build + copy the mal_abm_state module
malariasim abm --compile --clean      # wipe the build dir first
malariasim abm --compile --worktree <path>   # compile inside an isolated gawt worktree
```

> **Module copy pitfall**: Python imports the copy that `--compile` places, not
> the one in `build/`. After any raw cmake build you MUST copy the fresh
> `mal_abm_state` module to that same place, or runs silently use the stale one.
> (There is no engine executable: `mal_abm_fast` is not built any more.)

Manual build (macOS / local dev):

```bash
brew install cmake ninja pkg-config gdal eigen cli11 nlohmann-json googletest apache-arrow
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_PREFIX_PATH="$(brew --prefix gdal);$(brew --prefix eigen);$(brew --prefix nlohmann-json);$(brew --prefix googletest);$(brew --prefix apache-arrow)"
cmake --build build -j
ctest --test-dir build --output-on-failure
```

Apache Arrow and Parquet C++ are required (the `--debug` Parquet files are written with
them): `apache-arrow` on Homebrew, `libarrow-dev libparquet-dev` from the Apache Arrow
APT repository on Ubuntu (see `mal-execution/scripts/hetzner-run/cloud-init.yaml`).

FT3 / CESGA: use `mal-execution/scripts/cesga-run/` (`sbatch run_abm.sh`).

## Run

There is one way to run the engine. The `malariasim abm` wrapper
(`run_abm_from_manifest()`) resolves the manifest at `data/<aoi>/manifest.json`,
validates completeness, resolves paths, and runs the engine **in the same
process** through the Handle. `malariasim validate-detections` and
`malariasim validate-cases` use the same function.

```bash
malariasim abm --aoi ghana --days 30 --seed 1
malariasim abm --worktree .gitagent/worktree --aoi ghana --days 30 --seed 1
```

`malariasim abm ... --print-engine-config` prints that config as JSON on stdout (sorted keys) and exits 0 without
running the engine or creating the output directory: it is the same construction as the run
(`build_engine_flags()` in `wrapper.py`, shared with `run_abm_from_manifest()`), so the live interface and the batch
run hand the engine the same dict. It accepts every flag of `abm` with the same defaults. An option that cannot be
taken exits 1 with `{"error": {"option": "<name>", "message": "..."}}` on stdout; the names are `seeding mode`, `days`
(1..731), `region` (unknown AOI without bbox), `rollouts` (`--n-rollouts` > 1), `gif` (`--gif`) and `data root` (missing
dataset files).

The Handle is the `Engine` object of the `mal_abm_state` module (the `mal_abm_fast::state::Handle` of the core library). It has ONE
constructor, `create_engine_cli(config, rollout_index=0, n_rollouts=1)`. `config` is a dict whose keys are the
flags below in snake_case (`--resolution-m` is `resolution_m`) and whose values are typed:
`bool` for the switches, `int`, `float`, `str` (paths already resolved, as strings). The
Python side resolves the manifest, the catalog grid (`bbox`, `resolution_m`, `scale`) and
the paths; the engine checks the types, the ranges (`days` 1..731, `month` 1..12, ...), the
existence of the files and the artefact contracts, and names the key in its error. A key
whose value is `None` is not sent (the wrapper drops it). `n_rollouts` is not a key: it is
the argument that the ensemble passes to each member. Code that needs
the engine (the wrapper, the scenario harness, the tests) uses the Handle
directly; there is no binary and no child process.

An ensemble (`--n-rollouts N`) runs one Python process per rollout, with seed
`base + i` (i = 0..N-1). Each rollout generates its own swarm-site field from its
own seed.

### Key CLI flags (groups)

These are the flags (the keys of the config, in snake_case) that `create_engine_cli` accepts. Main groups:

- **Grid/inputs**: `--aoi` | `--bbox/--crs/--resolution-m/--scale`, `--env`, `--lc-class-fractions`, `--hosts`, `--wind-field`
- **Run shape**: `--year --month --days(1..731) --seed --n-rollouts --threads --snapshot-every --max-population` (`n_rollouts` is an argument of the constructor, not a key)
- **Threads**: `--threads` (0 = all) is split between the rollouts of an ensemble (one process per rollout, same quota rule as before) and, inside each one, the host-seeking flights. Results do not depend on the number of threads; `tools/abm_regression.py check --threads 1 8` verifies it byte for byte.
- **Mosquito dynamics**: `--disperse-prob/--disperse-sigma-m/--disperse-max-m`, `--larva-bh-alpha`, `--seeding-mode`, `--init-frac`, detection-seeding flags (`--detection-points`, `--n-adults-per-detection`, …)
- **Transmission**: `--beta-hv`, `--beta-vh`, `--human-incubation-days`, `--human-infectious-days`, `--immunity-duration-days`, `--initial-human-prevalence`, outbreak flags (`--human-outbreak-day/--foci/--cases/--min-density`, `--human-foci-coords`, …)
- **Outputs**: `--emit-cohort-log`, `--emit-transmission-log`, `--transmission-snapshot-every`

For multi-year runs, pass all days in one invocation (`--year 2024 --month 1 --days 731`). Do not split by month: a new process re-seeds mosquitoes and loses aquatic cohort and engine state.

### Output artifacts

| File | Description |
|---|---|
| `state.tif` | Final state COG (density + suitability bands) |
| `state.json` | Sidecar JSON for the final snapshot |
| `state_dayNNN.tif` / `.json` | Intermediate snapshots (when `--snapshot-every` > 0) |
| `transmission.tif` | Per-rollout transmission output (when enabled; name derived from the output path) |
| `*_transmission_daily.json` | Daily transmission log (needed by the D25 cases scorer) |
| cohort log JSON | Daily aquatic/adult cohort statistics (`--emit-cohort-log`) |

## Live mode (`malariasim abm --live`)

`malariasim abm --live` does not run the batch. It opens the live app (`mal-ui`, `mal-ui/docs/ui-contract.md`) with its
launch form filled in from the flags the user typed (`--aoi` becomes `region`; flags left out keep the form's
defaults), and returns when the window is closed. Nothing runs until **launch** is pressed in the app.

| Flag | Meaning |
|---|---|
| `--live` | Open the app instead of running the batch (`--compile` is not run either; the app refuses it live by name). |
| `--live-app PATH` | The `mal-ui` binary, or `mal-ui/run-app.sh`. Without it: the variable `MAL_UI_APP_BIN`, then `mal-ui/run-app.sh` of this repository. |

The app receives the options as `--options '<json>'`. The code is `mal_core/abm/live_app.py` (the mapping of the flags to
the options, the search for the app) and the flags are in `mal_core/cli.py` (`abm`). Tests:
`mal-core/tests/test_cli_abm_live.py`.

## Option values: one place (`option_rules.py`)

Every value of every option of `malariasim abm` is checked by `check_option_values` (`mal_core/abm/option_rules.py`)
before any file is read. The batch run, `--print-engine-config` and therefore the live app refuse the same value with the
same message, naming the option with its form label (`{"error":{"option","message"}}` on stdout with `--print-engine-config`;
`Error: <message>` with exit 1 in the batch). `malariasim abm --print-option-rules` prints the rules as JSON;
`mal-ui/frontend/src/option-rules.json` is that output, and the tests of the command and of the form compare it with what
they declare. After changing a rule, regenerate it: `malariasim abm --print-option-rules > mal-ui/frontend/src/option-rules.json`.

The engine (`run_config.cpp`) keeps its own table and still refuses what the rules do not repeat; the rules are the
engine's ranges, except `year` (1900 to 2100, the form's). Tests: `mal-core/tests/test_abm_option_rules.py`.

### What changes for the batch run

Values the batch run used to accept, or to refuse only inside the engine with no option named, are now refused before
the run, by name:

| Option | Before (batch) | Now |
|---|---|---|
| `beta_hv`, `beta_vh`, `initial_human_prevalence`, `initial_vector_infected_frac` | Accepted outside [0, 1], NaN and inf. A bite test with a probability above 1 always succeeds; NaN makes it never succeed, silently. | Refused unless a number from 0 to 1. |
| `human_outbreak_cases` < 0 | Accepted; the outbreak seeds no case and the run goes on with no infection. | Refused (at least 0). |
| `human_outbreak_day`, `human_outbreak_foci`, `human_min_cell_pop`, `human_outbreak_min_density`, `human_cluster_radius_km`, `human_cluster_max_core_pop`, `transmission_snapshot_every` < 0 | Accepted. | Refused. |
| `human_seeding_mode explicit` without `human_foci_coords` | The run completes with no infected human. | Refused: "human foci coords must have at least one focus ...". |
| `human_foci_coords` malformed (`xx`) | The engine drops the malformed foci without a word. | Refused, with the grammar `row,col[:cases];...`. A cell outside the grid is still dropped by the engine (the grid is known only with the data). |
| `seeding_mode explicit` with `--detection-points` | Failed in the engine: the text is not the list of pairs the engine takes. | The text is read as `lat,lon;lat,lon` and reaches the engine as pairs; a malformed text is refused by name. |
| `--n-rollouts 0` | Ran as one rollout. | Refused (at least 1). |
| `--seed` out of 0 to 2147483647, `--month` out of 1 to 12 | Refused by the engine only, at run time (`--print-engine-config` accepted them). | Refused before, by name. |
| `--year` with no data for the year | Named `data root`. | Named `year`. |
| `--scenario` not declared | Named `data root`. | Named `scenario`. |
| `--bbox` malformed (`1,2,3`) | Refused by the engine, `bbox` named in its message. | Refused before, with the grammar. |
| `--output-dir` that cannot be created (a file in its place) | A Python traceback (`NotADirectoryError`). | Named `output dir`. |

New flags, with no change of the default: `--threads` (OpenMP threads, `0` = automatic; not given = the engine's default)
and `--population-limit` (the engine's `max_population`, `0` = no limit; not given = no limit). The live app always sends
its form's values (`threads` 1 by default, as before).

## Tests

```bash
# C++ unit tests (GoogleTest)
ctest --test-dir build --output-on-failure

# Python-side unit tests (wrapper, compile, scoring, pool hydrology)
uv run python -m pytest mal-core/tests -q
```

## See also

- `mal-core/tests/test_spec_retirement_abm.py` — the frozen output contract (shape, sidecar keys, naming, NoData, versioning)
- `mal-execution/scripts/cesga-run/` — CESGA FT3 automation (the live SLURM pipeline)
- `mal-core/README.md` — pipeline stage order and the post-run scoring CLI
