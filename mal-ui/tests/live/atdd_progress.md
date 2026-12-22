# ATDD progress: ABM en directo

Plan: `docs/plans/completed/abm-en-directo.md` (layer 1 frozen, tag `atdd-layer1-frozen-abm-en-directo`).

## Red harness (2026-12-13)

- Layer 2 (DSL): `dsl.py`. Layer 3 (drivers and empty SUT): `drivers.py`, wired in `conftest.py`.
- 46 acceptance tests (L1-L46) mirrored in `test_01…03_*.py`: ID in the test name, Gherkin in the docstring.
  Parametrised tests (L2, L5, L12, L13, L35) expand to 55 tests.
- `uv run --no-project --with pytest python mal-ui/tests/live/red_check.py` -> all 55 red, each with the
  empty SUT's `NotImplementedError`.

## Open point for change control (plan section 8)

L42 says "add 5 mosquitoes" and expects 2 entries in the list of changes; L37 places each mosquito at a
position chosen with the mouse. The harness reads "add 5 mosquitoes" as ONE change that carries 5 positions.
Resolved: amendment approved 2026-12-13 (one action = one change).

## Green loop

Rules: one test at a time; add only what it needs; never edit layers 1-3 to make a test pass.
Order per the phases of the plan (P0 data -> F-1 spike -> F0a/F0b -> F1 ...). Green so far: L1 (`[host]`, F0b); L2 (`[host]`, F1 backend); L17, L19, L20, L21, L27 (`[vista]`) (`green.txt`).

### [vista] tests green (2026-12-13)

- Logic: `mal-ui/frontend/src/view.ts` (pure TypeScript, no DOM) with `node:test` unit tests
  (`npm test`, `npm run typecheck` in `mal-ui/frontend`; Node runs `.ts` natively, `tsc` only type-checks).
- Layer 3: `real_drivers.py` (`ViewDriver` over `frontend/tools/view_rpc.ts`, JSON lines; `PartialHostDriver.region_size`
  from `AOI.cells_per_side()`, same ceil formula as the engine). `conftest.py` composes real operation or empty SUT.
- Unspecified, to confirm: moving the view clips at the map edge (the window shrinks, it does not keep its size);
  a zoom wholly outside the map holds no cell (mode `aggregates`).

## Second Goldfish review (DSL and drivers only), 2026-12-13

No blockers; 8 majors, all fixed in layers 2-3 (layer 1 untouched):
domain reasons instead of engine codes; tests reach drivers only through the DSL; vacuous assertions
(`then_listed`, `then_state_can_be_read`, `then_equal_series`, `then_equal_cells`, `then_not_listed`) made able to fail;
L8 reads the day after the pause is taken; L35 observes "pausing"; `[vista]` tests run against their own driver;
`EmptyDriver` rejects undeclared operations; `red_check.py` also checks the contract statically.
Three amendments to layer 1 (L1, L37, L42) were approved by the author and recorded in section 8 of the plan.

## F0b (2026-12-13): L1 green, level [host]

- Layer 4: the plain C ABI `mal_abm_state_capi` (`mal-core/src/mal_core/abm/include/mal_abm_state.h`, `src/state_capi.cpp`,
  tests `tests/test_state_capi.cpp`) and the new operation `read_summary` of the state core.
- Layer 3 (partial): `real_host.py` is the real `[host]` driver. Implemented: `run_previous_route` (pybind module
  `mal_abm_state`, `read_stats` + `read_pools`) and `run_embedded` (the C ABI loaded with ctypes). Both run in their own
  process (`engine_worker.py`), take the configuration from `run_abm_from_manifest` (stopped before the engine) and read the
  data of `accra-coastal-test` from `~/.cache/malariasentinel/data` (`MAL_UI_DATA_ROOT` overrides it). The worker runs with
  the workspace `.venv` (`MAL_UI_ENGINE_PYTHON` overrides it), so the red check works from any interpreter. Every other
  `[host]` operation stays the empty SUT's `NotImplementedError`.
- `conftest.py`: one additive line (`wire_real_host`) replaces the empty `[host]` driver. Layers 1 and 2 untouched.
- L1 takes about 2.5 minutes (the previous route reads the pools every day: 132 s; the embedded route: 26 s).
- `red_check.py`: 54 red for the right reason, L1 the only pass.

### [host] L1 green (2026-12-13)

- ABI: `mal_abm_state_capi` (`mal-core/src/mal_core/abm/include/mal_abm_state.h`), `read_summary` in the state core.
- Layer 3: `real_host.py` + `engine_worker.py`: each route in its own process; the embedded route loads the C library with ctypes.
- L1 takes ~2.5 min (the previous route reads the pools every day): it is not a fast CI test.

## F1 backend (2026-12-13): L2 green, level [host]

- Crate `mal-ui/src-tauri` (Tauri 2, own `Cargo.lock`): `abi.rs` (libloading wrapper of the C ABI), `config.rs`
  (`ConfigProvider`: `PythonBridge`, `FixtureConfig`), `backend.rs` (state machine, day-by-day loop, `sim-update`),
  `app.rs` (Tauri commands), `src/bin/sim_host.rs` (the same backend without a window, JSON lines on stdin/stdout).
- `cargo test` in `mal-ui/src-tauri` runs 7 tests against the real ABI (idle after launch, continue until, one event
  per day, pause mid-run, close, population-limit failure). Use the rustup toolchain (`~/.cargo/bin` first in PATH):
  the Homebrew `rustc` does not start on this machine (missing libLLVM). `CARGO_TARGET_DIR=~/.cache/malariasentinel-ui/<worktree>/cargo-target`.
- Layer 3: `real_host.py` implements `start_simulation`, `close_application`, `application_processes_alive` with
  `sim_host` (built on first use); the configuration comes from `engine_worker.py config` (new additive route).

## F1 assembly (2026-12-13): the application runs end to end in the container

Chain exercised: Gherkin -> DSL -> `real_ui.py` (Selenium) -> `tauri-driver` -> WebKitGTK window -> frontend -> Tauri IPC ->
Rust backend -> C ABI (`libmal_abm_state_capi.so`) -> C++ core; the configuration comes from the subprocess
`malariasim abm --print-engine-config`.

- Image `malariasentinel-ui:f1` (`mal-ui/docker/Dockerfile`): system dependencies, Rust 1.92, tauri-driver 2.0.5, uv 0.12.5,
  Node 24.11 (the frontend runs `.ts` natively). Code and caches are volumes (`mal-ui/docker/run.sh`): cargo, cmake, uv
  (cache, Python 3.12, venv), `node_modules`, the pybind build, and the data (`/data`, read-only, `MAL_UI_DATA_ROOT`).
- `mal-ui/docker/build-app.sh [python|frontend|abi|app]`, `mal-ui/docker/run-tests.sh [pytest args]`.
- Frontend: the four edit tools (`add`, `edit`, `remove`, `set constant`) inside `edit tools`, offered in idle/paused, no
  behaviour (F5); `data-failed-day` on the failed status. Contract section 4 updated.
- Driver `real_ui.py` (verified again against the fixture page, 24 checks): waits for the page to be ready after the window
  opens; scrolls an element into view before clicking (the map makes the page taller than the window and a click below the
  fold did nothing).
- `real_host.py`: `run_batch` (`malariasim abm ... --cohort-log`, daily adults; `OMP_NUM_THREADS` stands for the thread count
  because the command has no `--threads`), `population_at`, `limit_that_breaks_on_day`.

### [UI] green in the container

L3, L4, L5 (x5), L6, L7, L8, L9, L10, L11, L12 (x2), L13 (x2). Together with L1, L2, L17, L19, L20, L21, L27.
L11 passes since the layer-1 typo fix (`day=30`, commit e57d520); verified in the container on 2026-12-13.

### Blocked: change control

- L45: the Given cannot be established with a seed alone. The engine fails on the first day whose population exceeds the
  limit, so a limit that makes it fail on day 4 needs days 1-3 at or below the limit and day 4 above it. In the reference runs
  (accra-coastal-test, no transmission, 1 thread, days 1-4) day 1 is 118-134 adults in every seed and the adults fall
  until day 3. Scanned 55 seeds (20261117-20261171): only seed 20261167 grows on day 4 (82 -> 83), and it does not meet the
  condition: with limit 82 the engine aborts on day 1 (`population 126 exceeds --max-population 82`). A different
  seed cannot fix this with the current options; it needs a change in layer 1/2 (options, region or transmission, or the
  definition of the failing day), which needs the author's approval.

## F3 (2026-12-14): map and metrics, green L14, L15, L16, L28-L33 [UI] and [vista] set

- ABI (`mal_abm_state` v1, additive): `read_summary` gains `rain_mm`, `temperature_c` (land means of the day, the GIF's
  land rule), `moisture_z` (mean of the pluvial z) and `transmission` (null without transmission; else human SEIR,
  `vector_i`, `bites`). Header documented; `test_state_capi.cpp` checks the new keys.
- Backend (`backend.rs`): `history` = summaries of the completed days (day 1 on), in `sim-update` and `get_state`.
- Frontend: series blocks `population`, `weather` (last 90 days), and with transmission `SEIR`, `bites per day`,
  `infectious vectors`; log-scaled bars. Contract section 4 and 3 updated (informed change).
- Driver `real_ui.py`: `series` (population, weather) and `series_shown`, `no_days_notice`, `scale_label` read the DOM.
  `DEFAULT_TIMEOUT_S` raised 60 -> 300 s: a 91-day run is longer than a minute (L30).
- Environment, not code: the pybind module `mal_abm_state` must be built for Python 3.12 (the worker's interpreter) and
  copied to `mal-core/src/mal_core/abm/build/src` in the container cache. Without it L1 and L4 fail on import.

Full run of the green set in the container: 34 passed (L1-L10, L12, L13, L14-L17, L19-L21, L27-L33; L2, L5, L12, L13
parametrised). Frontend `npm test`: 42 pass. `cargo test` in `mal-ui/src-tauri`: 7 pass.
- L11: the test asks `then_state_can_be_read(w, day=3)` after finishing at day 30; the Gherkin says "the state at day 30".
  The page shows day 30, so `s["day"] == 3` can never hold: typo in layer 1/2 (`day=3` should be `day=30`).
- L45: the Given cannot be established. In the reference run (accra-coastal-test, seed 20261117, no transmission, 1 thread)
  the adults are 125, 103, 79, 59, 47, 43, 37, 29, 29, 27, 24, 19 for days 1-12: they never grow on day 4, so no limit makes the
  engine fail during day 4 (a limit below 125 fails on day 1). The test needs other options (seed, region or transmission)
  in layer 1/2, or a different definition of the failing day.

## F5 edits (2026-12-14): L34, L35, L37, L44 green, level [UI]

- Engine: `entities_edited` is set only by an accepted edit (`state_entities.cpp`, public functions). Test: `test_state_error`
  and `test_state_capi` green. L43 itself needs the individuals list (F4) to pick the person it removes: not run yet.
- Summary: `read_summary` gains `people` (ABI and pybind; C test checks it against `read_people`).
- Backend: `set_constant` and `add_mosquitoes` (one action = one change; positions checked in the backend); `changes`
  in `get_state`; the cell size is the engine configuration's `resolution_m`.
- Frontend: forms for the constant and for adding, the add mode (the view holds the chosen cell, a placement frame of
  three cells with the cell at its centre; a click outside the cell is refused by the page), the list of changes,
  `data-edits` on the status. Contract section 3 and 4 updated.
- Driver: the click offset of `move_to_element_with_offset` is measured from the element's centre (W3C origin "element").

### Blocked (change control, not changed)

- L36 and L42 (its rejection): the engine accepts `male_daily_survival = 1.7` (`change_constant` only refuses negative
  values of some constants), so the test's rejection cannot happen. Needs a range rule in the engine or a change of the
  test (plan section 8).
- L46: the population limit from the reference run after day 3 (79 adults) is below the population of day 1 (125 adults),
  so the engine fails on day 1 and the live simulation never reaches day 3. Needs other options or a limit rule (section 8).
- L38, L39, L40, L41, L43: need the individuals list and zoom of F4 (merged into this branch), and the breeding pool add (L41).

## F4 zoom and individuals (2026-12-14): L18, L22-L26 green, level [UI]

- Backend (`mal-ui/src-tauri`): `set_view {rows, cols}` keeps the view; each `sim-update` carries only its cells (every cell
  of the view, zeros included: the density grid lists only cells with adults); with one cell in view it carries the
  individuals of that cell (`read_in_cells`: mosquitoes, people, pools), read at each day boundary or when the view is set.
  The view is published once per single-cell change so the driver never reads a list that is about to be re-rendered.
- Frontend: zoom controls, the map of the view, the individuals list, the mosquito detail (contract sections 3 and 4).
- Layer 3: `real_ui.py` zoom, listing, opening an individual, finding cells; `real_host.py` `adults_by_cell_at` (C ABI
  through the `cells` route of `engine_worker.py`, the reference of L18).
- Full list, container, after the last change: 31 passed (`L1 ... L27` with L18, L22-L26), 15m53s. L1 and L4 need the
  pybind module `mal_abm_state`: `malariasim abm --compile` in the container (the cache of a new worktree lacks it).
- `[vista]` L19-L21 and L27: `npm test` in `mal-ui/frontend` (40 tests).
- Not done: moving the view (`move_view`) at UI level (no [UI] test uses it; L19 is [vista]).

## F5b edits (2026-12-14): L38, L39, L40, L41 green, level [UI]

- Backend: `remove_individual` (mosquito, person, pool; one change `target: remove`), `edit_individual` (a person's state,
  translated to the engine's Spanish words; one change `target: state=<estado>`), `add_pools` (one pool per position,
  area 25 m2 fixed in the backend). Commands registered in `app.rs`. The engine ABI is unchanged (`remove_entity`,
  `edit_entity`, `add_entity` already exist). L40's refusal comes from the engine (`REMOVE_NOT_SUPPORTED`).
- Frontend: remove button per listed individual and a state select per person, in idle and paused; the add form offers
  `pool` (no sex field). Mock backend extended. Contract sections 3 and 4 updated.
- Driver `real_ui.py`: `remove`, `edit`, `add` of pools; `listed` reads only the individuals section (the changes list
  also has `li[data-kind]`, which broke L38, L39 and L41 on the first run).
- Container: L38, L39, L40, L41 pass (4 passed, 322.9 s). Frontend `npm test`: 42 pass.

### Blocked: change control

- L43: the Given (live simulation at day 0, default options) has the transmission model off. The initial infectious
  fraction of the mosquitoes (`transmission.initial_vector_infected_frac`) is refused with "the transmission model is
  off" (`state_constants.cpp`), so the final acceptance cannot happen. The rejected removal of a person does work.
  Needs the Given to enable transmission (layer 1/2 change, author's decision).

## F5b rejections (2026-12-14): L36 and L42 green, level [UI]

- Engine rule (`state_constants.cpp`, `change_constant`): a value outside [0, 1] for a `*daily_survival` constant is
  refused with WRONG_VALUE and the configuration stays as it was. This is a rule of the state core, not a change of the
  test. Prueba C++: `StateCapi.ADailySurvivalOutsideZeroAndOneIsRefusedAndTheConstantsStay` (passes; the ABI library
  rebuilt in the container).
- Container: L36 and L42 pass (2 passed, 130 s).
- Green list now: L1-L38-L42 except L43 (blocked, see the section above); L45 and L46 untouched (known blocked).

## F6 launch form (2026-12-14): every option of `malariasim abm`, L5 and L6 [UI]

- Frontend (`options.ts`): one field per flag of `malariasim abm` (48, `--aoi` as `region`) plus `threads` and `population_limit`, with the
  command line's defaults; the advanced box holds the rest. `notLive` marks the options a live run cannot take (plan
  section 7): offered, refused at launch when not at their default (`notLiveFault`, mirrored by the mock backend).
  `days` is 1 to 731 as the command line checks it. No range is invented where the command line has none.
- Backend (`config.rs`): `LIVE_FLAGS` passes every live flag to `--print-engine-config`; `refused_live` refuses
  `rollouts`, `gif` and the `notLive` options not at their default, naming the option. `data_root` of the form wins over
  `MAL_UI_DATA_ROOT`. The bridge passed no `--bbox`, `--enable-immunity` or `--scenario` before: they are passed now.
- Contract: section 5 has the table of options (generated from `options.ts`); sections 2, 3 and 4 updated.
- Tests: `options.test.ts` (flags against the command line's list and defaults, validation, refusal), one DOM case and two
  mock cases, Rust unit tests of the bridge and of the refusal, `tests/bridge.rs` (the real command line takes every live
  option and names an invalid one; skipped without `MAL_UI_MALARIASIM`).
- Checked against the real command line: out-of-range probabilities and negative counts are accepted by
  `--print-engine-config` (the form does not refuse them either); `--seeding-mode banana` is refused naming
  `seeding mode`; `--days 732` names `days`.
- Container: `npm test` 52 pass; `cargo test` 7 + 8 + 2 pass.

## L2 closes the real window (2026-12-14)

- L2 `[host]` (running, idle, paused) closes the application window with the `WM_DELETE_WINDOW` message, not the headless
  `close` command, when a display is available (container). `real_host.py`: `_start_window` (launch and situations
  through the page, `real_ui`), `_close_window` (`_send_wm_delete_window`: Xlib ClientMessage via ctypes, because Xvfb
  has no window manager; `xdotool windowclose` destroys the window and `wmctrl -c` needs a manager). The check: the
  process tree (app + WebKit helpers) ends within 10 s, and `application_processes_alive` counts them again afterwards.
  `sim_host` stays as the fallback without a display. Layers 1-2, the other tests, `dsl.py`, `drivers.py` untouched.
- Backend (layer 4): `close` waits for the advance thread at most `CLOSE_WAIT` (5 s) after `stop_now`, then releases the
  engine; past the limit the thread is left behind (the process ends). `app.rs` logs the window close.
  New Rust test `close_is_harmless_without_a_simulation_and_when_repeated`.
- Build: `build.rs` watches every file of `frontend/dist` (a rebuilt frontend had not been re-embedded: the binary kept the
  empty dist from the first build). Dockerfile: `xdotool procps` layer (step 7).
- Container results: `run-tests.sh -s -k "L2_"` 3 passed (the log shows the close path per case, e.g.
  `processes ended in 2.08 s; still alive: none` for running); `-k "L3_ or L7_"` 2 passed; `cargo test --test backend close_is`
  1 passed. Limitation: the headless fallback path was not run in the container (DISPLAY is always set there).

## L45 and L46 amendment (2026-12-14): green, level [UI]

- Amendment approved by the author (plan section 8, rows L45 and L46, 2026-12-14). Gherkin of both changed; the
  Given of L45 now uses uniform seeding and the largest population of days 1-3 as limit; L46 pauses at day 4.
- Layer 3: `real_host.limit_that_breaks_on_day` returns `max(adults[:day-1])` and checks that day N exceeds it.
- Layer 2: `dsl.then_daily_series_equal_reference(w, days)` compares the page's population series with the embedded
  reference run (the last Then of L45 now reads the series, not the summary or the aborted day).
- Container: `run-tests.sh -k "L45_ or L46_"`: 2 passed (270 s). The python step of `build-app.sh` had to be
  re-run after a disk-full failure left `typer` truncated (`uv sync --all-packages --reinstall-package typer`).
- Goldfish review of the amendment (egm-comprehension, diff of the amendment only): verdict "corregir". Not applied:
  it touches the approved Gherkin, which needs the author's decision. Proposal for the author:
  (a) L45 and L46 state seed 20261117, region accra-coastal-test and adult mosquitoes; "uniform seeding" and
  "population limit" defined in section 1 or in the test's note;
  (b) "more mosquitoes after day 4" says more than what (than the day-3 maximum), made explicit in the Given;
  (c) "daily series" defined as the population series of the page (one point per completed day);
  (d) "cell (4, 6)" with coordinates (row, column, base 0, section 3 of the plan).
  Also: the status line cites L43 as amended on 2026-12-14; its §8 row was already there before this amendment.

## Grupo I: completitud de edición (2026-12-14, extensión aprobada por el autor)

- Engine (`state_constants.cpp`): `read_constants` entries carry `edit_refusal` (same gates as `change_constant`, now in
  `check_editable`). Tables and name lists are refused as READ_ONLY. C++ `StateCapi` 10/10 pass in the container. Probe of
  416 entries: 0 disagreements between `edit_refusal` and `change_constant`.
- Backend (`backend.rs`): `read_constants`, `edit_individual` for mosquito (state, age, position), pool (area, position) and
  person (state, move). `plan_edit` unit tests: `cargo test` 23 + 9 + 2 pass in the container.
- Frontend: `constants-panel.ts`, `entity-editor.ts`, `constants-meta.ts` generated by `mal-ui/tools/gen_constants_meta.py`.
  `npm test` 95 pass (L48 included).
- Tests: L47 [host] and L49-L55 [UI]: `run-tests.sh -k "L47 or L49 or ... or L55"`, 8 passed (last run).
  The amendments of L47 and L54 are proposals pending the author's confirmation (plan section 8).
- Open from the Goldfish review (egm-comprehension, 2026-12-14): L55 checks one constant, not all; L51/L55 check input and
  button together; the cell helper `find_cell_with_mosquitoes` (existing, unchanged) filters by persons, so L52 may pick a
  cell by luck; L49 does not count the change entries; L55 has no explicit "When I continue" (it uses 91 days).
- Engine finding (not fixed): a person's id is positional, `(cell << 32) | slot` (`human_state.cpp`); a move renumbers the
  people left in the cell, so an id can point to another person afterwards. `edit_entity` for persons ignores unknown keys.

## Scenarios tab: acceptance tests V1-V23 (2026-12-21, Scenarios part only)

The tests `test_V<n>_...` in `test_09_scenarios.py` are the acceptance tests OF THE TAB (plan
`docs/plans/in-process/mal-ui-escenarios.md`, section 2, frozen). What the tab lists, searches, runs and replays are the
33 ABM scenarios E00-E42 (E01A and E01B in place of E01), never these tests. Files: `dsl_scenarios.py` (layer 2), `drivers_scenarios.py` (layer 3: the
empty SUT and the wiring), `real_scenarios.py` (the real catalogue, replay, screen and runner), `status_scenarios.py`,
`red_check_scenarios.py`, `green_scenarios.txt`. The names of the last four keep the old `scenarios` name.

Levels (plan section 4): catalog V1-V3, V19; replay V9-V13; screen V4-V8, V14-V16; run V17, V18, V22; app V20, V21, V23.

Host (`status_scenarios.py`): 12 green (V1-V6, V9-V13, V16). Red for the right reason (empty SUT): V17, V18, V20-V23.
Red for the wrong reason: V7, V8, V14, V15, V19, because `frontend/tools/screen_rpc.ts` is stale (see open items).

Open items:
- `frontend/tools/screen_rpc.ts` (outside this suite's files; needs an owner): add the ops `tab_text`,
  `viewer_zoom_inputs`, `failed_checks`, `run_state`; the sidebar reads `aside[aria-label="scenario info"]` with the
  sections of `scenarios-screen.ts` (today, result, failed checks), not `test info`; `notice` returns `not_run` for the "no
  recording yet" text and `no_frames` when a recording has no frames; `viewer_read_only_report` adds `zoom_buttons` and
  `precise_zoom`; `entry_fields` adds the running mark; the bridge's source must offer `run` (V8, V14), or the Run control
  stays hidden.
- Spec conflicts, reported to the author and not changed (the plan is frozen): V8 puts the Run control in the right
  sidebar and says the sidebar shows nothing else; the page puts Run in the viewer column, and the sidebar also shows
  `seeded`, `checks` and `paper references`. V21 says the Run control of every scenario is disabled in the list; the list
  has no Run control. V23 says the control is disabled; the page hides it. V14 says "has not been run"; the page says "no
  recording yet".
- Layer 3 added (2026-12-21, not yet run in the container): `RunDriver.published_frames` and `inject_error_on_day` (the two
  test hooks of `RecordingListener`, env `MAL_RECORDING_PUBLISH_LOG` and `MAL_RECORDING_FAIL_ON_DAY`, documented in
  `ui-contract.md`), the application driver `real_scenarios_app.py` (the container's window through WebDriver; a test
  workspace whose runner is a wrapper over the real one, `--no-tests`, with the failure of the next run on request), and the
  viewer message `The run recorded no frames` (page + `screen_rpc.ts` `notice` -> `no_frames`). Unit tests of the helpers:
  `test_10_scenario_driver_helpers.py`. V17, V18, V20-V23 stay red on the host (no engine, no window).
- `record_available()` asks a subprocess to import `mal_core.abm.state_module`; on the host it is False (`mal_abm_state`
  is not compiled).

Container command (V17, V18, V20-V23 need the engine or the window):
`mal-ui/docker/run.sh /work/mal-ui/docker/run-tests.sh -k "test_V17_ or test_V18_ or test_V20_ or test_V21_ or test_V22_ or test_V23_"`
