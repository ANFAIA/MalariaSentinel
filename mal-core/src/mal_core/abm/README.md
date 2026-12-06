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
| `src/*.cpp` | Implementations (engine loop, host landscape, aquatic cohorts, transmission, wind field, seeding |
| `src/main.cpp` | CLI entry point (CLI11) — `run` subcommand, 50+ flags |
| `tests/test_*.cpp` | GoogleTest suites (climate, coordinator, eip, engine, env_reader, gonotrophic, host_cascade…) |
| `wrapper.py` | `CppAbmWrapper` — binary resolution + subprocess launch from `malariasim abm` |
| `runner.py` | Manifest-driven run orchestration (`run_abm_from_manifest()`) |
| `compile.py` | Build entry point behind `malariasim abm --compile` (also the remote-VM build path, e.g. hetzner-run) |
| `scripts/` | Input overlay / visualization utilities (hosts overlay, state/transmission visualization) |
| `include/mal_abm_fast/pool_*.hpp`, `src/pool_*.cpp`, `exploration.*` | Individual breeding pools (see the section above) |
| `cmake/` | Compiler-warning flags module |
| `mal-core/tests/test_spec_retirement_abm.py` | Output-contract checks (bands, sidecar keys, naming, NoData) |
| `bin/mal_abm_fast_<platform>` | Compiled binary (wrapper prefers this over `build/`) |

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
`test_gravid_search`, `test_exploration` (female). Scenarios E20-E22 and E24-E26 (there is no E23) live in
`tests/scenarios/` and are described in the plan (TP section 10).

### The male layer (swarm sites, Paso 8)

| File | Role |
|---|---|
| `include/mal_abm_fast/swarm_site_field.hpp`, `src/swarm_site_field.cpp` | The static swarm-site field: hard-core Poisson-disk generator (seed from `--seed`, minimum separation `mating.swarm_min_separation_m` = 11 m, density `mating.swarm_markers_per_km2`), the spatial index, and the artefact `swarm_sites.json` (a JSON list of `{id, x_m, y_m, marker_type}` in projected metres of the AOI). |
| `src/coordinator.cpp` | `load_swarm_field`: resolves the field once per run (scenario sites, else `--swarm-sites`, else none) and caches it. |
| `src/mosquito_submodel.cpp` | `assign_pending_males` (site chosen at birth, weight females in reach x (1 + males assigned), loose option), `swarm_night_pass` (M(s), M_disp(s), quotas, pairing draw, retry without expiry, E43 diagnostics) and the male's own survival (`species.<row>.male_daily_survival`). |

`--swarm-sites <file>` (wrapper: manifest key `swarm_sites`, optional) pins the field of the
AOI; without it the binary generates one per run and writes `swarm_sites.json` beside
`--output`. `register_swarm_sites(aoi, file)` (`mal_core.download.catalog`) declares it in the
manifest. Tests: `test_swarm_site_field`, `test_mating`; scenario E13 (report). The females
reach a site by the swarm stimulus of the perception cascade (next step, not here).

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

## Build

From anywhere in the repo:

```bash
malariasim abm --compile              # configure + build + copy binary to bin/
malariasim abm --compile --clean      # wipe the build dir first
malariasim abm --compile --worktree <path>   # compile inside an isolated gawt worktree
```

> **Binary resolution pitfall**: `CppAbmWrapper` resolves
> `bin/mal_abm_fast_<platform>` (e.g. `bin/mal_abm_fast_darwin`) **before**
> `build/src/mal_abm_fast`. After any cmake build you MUST copy the fresh
> binary, or runs silently use the stale one:
>
> ```bash
> cp build/src/mal_abm_fast bin/mal_abm_fast_darwin
> ```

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

Normally you don't invoke the binary directly — the `malariasim abm` wrapper
resolves the manifest at `data/<aoi>/manifest.json`, validates completeness,
resolves paths, and launches the engine:

```bash
malariasim abm --aoi ghana --days 30 --seed 1
malariasim abm --worktree .gitagent/worktree --aoi ghana --days 30 --seed 1
```

Direct binary invocation (matching what the wrapper does):

```bash
./bin/mal_abm_fast_darwin run \
    --aoi ghana --year 2024 --month 6 --seed 1 --days 30 \
    --env    data/ghana/ghana_regional_2024_2025_env.nc \
    --lc-class-fractions data/ghana/ghana_lc_class_fractions_100m.nc \
    --output /tmp/rollout/state.tif
```

### Key CLI flags (groups)

`./bin/mal_abm_fast run --help` documents all of them. Main groups:

- **Grid/inputs**: `--aoi` | `--bbox/--crs/--resolution-m/--scale`, `--env`, `--lc-class-fractions`, `--hosts`, `--wind-field`
- **Run shape**: `--year --month --days(1..731) --seed --n-rollouts --threads --snapshot-every --max-population`
- **Threads**: `--threads` (0 = all) is split between rollouts and, inside each one, the host-seeking flights. Results do not depend on the number of threads; `tools/abm_regression.py check --threads 1 8` verifies it byte for byte.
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
