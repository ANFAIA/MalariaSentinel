# mal-ui: live simulation app

`mal-ui` is the desktop window of MalariaSentinel: it launches an agent-based malaria simulation, runs it one day at a
time, shows the map, the population and weather series, and lets you pause, inspect and edit individuals while it runs.

It is a Tauri 2 application with three parts:

- **Backend** (`src-tauri/`, Rust): owns the simulation. It loads the C++ engine as a shared library through the C ABI
  (`libloading`) and asks the Python workspace for the engine configuration once per launch.
- **Frontend** (`frontend/`, TypeScript without a framework): the window content, bundled into `frontend/dist`.
- **Engine** (`mal-core/src/mal_core/abm/`, C++): built as `libmal_abm_state_capi.dylib` (macOS) or `.so` (Linux).

The contract between the three parts is in `docs/ui-contract.md`.

## Open the app (macOS, Apple Silicon)

From the repository root:

```bash
mal-ui/run-app.sh
```

The first run builds everything (Python workspace, C++ engine, frontend, Rust app); this takes several minutes. Later
runs only rebuild what changed and open the window. Stop the app with:

```bash
mal-ui/run-app.sh --stop
```

From the command line, with the launch form filled in (`malariasim abm --live`, see below):

```bash
malariasim abm --live --aoi accra-coastal-test --days 30 --seed 7 --enable-transmission
```

Other modes:

| Command | What it does |
|---|---|
| `mal-ui/run-app.sh --build-only` | Build everything, do not launch. |
| `mal-ui/run-app.sh --check` | Launch, wait 8 s, confirm the process is alive, save a screenshot to `~/.cache/malariasentinel-ui/mac/last-launch.png`, stop. |
| `mal-ui/run-app.sh --stop` | Stop the running instance (pid in `~/.cache/malariasentinel-ui/mac/app.pid`). |
| `mal-ui/run-app.sh --options '<json>'` | Build what is missing, then open the window with the launch form filled in from the JSON object (nothing is launched). It runs in the foreground and returns when the window is closed. |

Logs go to `~/.cache/malariasentinel-ui/mac/app.log`.

### Requirements

- macOS on Apple Silicon. The script expects Homebrew under `/opt/homebrew`.
- Homebrew packages: `cmake ninja node gdal netcdf apache-arrow eigen nlohmann-json cli11 libomp googletest hdf5 proj`.
- Rust through **rustup** (`~/.cargo/bin/cargo`). The script prefers it because Homebrew's `rust` 1.98 aborts on this Mac
  (`dyld: Library not loaded: /opt/homebrew/opt/llvm@22/lib/libLLVM.dylib`: the installed LLVM is 22.1.8, not the path
  the binary was linked against). Reinstalling Homebrew `rust` would also fix it, but was not needed.
- `uv` (creates the Python 3.12 workspace environment).

### Where things are stored

Nothing is written into the repository except the simulation outputs of the run (`runs/`, gitignored).

| Item | Location |
|---|---|
| Python workspace (configuration bridge) | `~/.cache/malariasentinel-ui/mac/venv` |
| C++ engine build | `~/.cache/malariasentinel-ui/mac/cmake-build` |
| Rust build | `~/.cache/malariasentinel-ui/mac/cargo-target/release/mal-ui` |
| Frontend dependencies and bundle | `mal-ui/frontend/node_modules`, `mal-ui/frontend/dist` (gitignored) |

Override the build cache with `MAL_UI_CACHE=<dir>`.

## Data

The simulation reads the data of an area of interest (AOI) from one directory, the **data root**. The default is
`~/.cache/malariasentinel/data`, with one sub-directory per AOI:

```
~/.cache/malariasentinel/data/accra-coastal-test/
  accra-coastal-test_regional_2024_2024_env.nc
  accra-coastal-test_host_static.nc
  accra-coastal-test_land_mask.tif
  ...
```

- `accra-coastal-test` is a small test AOI and the one the scenarios use. Start with it: it is fast.
- `ghana` is the full region; it needs the full download (`malariasim download --aoi ghana ...`).

To read the data from another place, set `MAL_UI_DATA_ROOT` before launching:

```bash
MAL_UI_DATA_ROOT=/path/to/data mal-ui/run-app.sh
```

In the launch form, pick the region `accra-coastal-test` (the default is `ghana`).

## Open the app with options from the command line

The launch form can be filled in from the command line, so that the flags of the batch command become the options of
the window:

```bash
malariasim abm --live --aoi accra-coastal-test --year 2024 --month 1 --days 30 --seed 7
```

The app receives the options as one JSON object, `mal-ui --options '<json>'` (or the variable
`MAL_UI_INITIAL_OPTIONS`). It fills the form and launches nothing: press **launch** to run. Only the flags that were
typed are sent; the others keep the form's defaults. The app is found in this order: `malariasim abm --live-app <path>`,
the variable `MAL_UI_APP_BIN` (the `mal-ui` binary), then `mal-ui/run-app.sh` of the repository, which builds what is
missing and opens the window in the foreground. `--live` returns when the window is closed, with the app's exit code.
Options that the live simulation does not take (for example `--gif` or `--n-rollouts 2`) are refused in the window at
launch, by name, as in the form.

## Run a simulation

1. In the launch form, set `region` to `accra-coastal-test`, `year` 2024, `month` 1, `days` 30, then press **launch**.
2. **continue** runs the simulation to the end or to a pause; **continue until** stops at a given day; **pause** stops
   at the next full day.
3. While it is idle or paused you can add mosquitoes or pools on a cell, remove individuals, change a person's state,
   and set a model constant. The change list records every accepted change.
4. Click a cell of the map to see its individuals (one cell in view).

Only one simulation runs at a time.

## Scenarios (automated checks)

The scenario suite is in `tests/live/` and follows `docs/ui-contract.md`. The layers are: `[host]` tests the engine
through the Python bridge, `[vista]` tests the frontend logic with Node, `[UI]` drives the real window.

| Layer | Where it runs | How |
|---|---|---|
| Frontend unit tests (`[vista]`, and the page) | macOS or container | `cd mal-ui/frontend && npm test` (72 tests) |
| Headless backend | macOS | `sim_host`, see below |
| `[UI]` scenarios through the real window | Linux container only | `mal-ui/docker/run.sh /work/mal-ui/docker/run-scenarios.sh` |

The `[UI]` driver uses `tauri-driver`, which does not support macOS. Those scenarios therefore run in the Linux
container (`mal-ui/docker/`, Xvfb). Build the container image first, as described in `mal-ui/docker/Dockerfile`.

### Closing the window (L2)

L2 (closing with the simulation running, idle or paused) closes the real window when a display is available (the
container, Xvfb). The test starts the application through `tauri-driver`, brings the simulation to the situation
through the page, then sends the window the `WM_DELETE_WINDOW` protocol message (what a window manager sends when the
user clicks close). `xdotool windowclose` would destroy the window instead, and `wmctrl -c` needs a window manager,
which Xvfb does not run, so the message is sent with Xlib (`_send_wm_delete_window` in `tests/live/real_host.py`).
The test then checks that the application and the processes it started (WebKit helpers included) end within 10 s.
The application logs `mal-ui: window close requested` and `mal-ui: advance stopped, engine released`.
Without a display, L2 uses the headless backend (`sim_host`).

```bash
mal-ui/docker/run.sh /work/mal-ui/docker/run-scenarios.sh -s -k "L2_"
```

On close the backend asks the advance to stop (`stop_now`), waits for its thread at most `CLOSE_WAIT` (5 s), and then
releases the engine. The window closes after that, so a close never waits longer than the limit.

### Headless backend on macOS

`sim_host` runs the same backend as the window without a window. It reads JSON commands on stdin:

```bash
export MAL_ABM_CAPI_LIB=~/.cache/malariasentinel-ui/mac/cmake-build/src/libmal_abm_state_capi.dylib
export MAL_MODEL_CONSTANTS=$PWD/mal-core/config/model_constants.yaml
export MAL_UI_MALARIASIM=~/.cache/malariasentinel-ui/mac/venv/bin/malariasim
export MAL_UI_DATA_ROOT=~/.cache/malariasentinel/data
printf '%s\n' \
  '{"cmd":"launch","options":{"region":"accra-coastal-test","year":2024,"month":1,"seed":20261117,"days":5,"threads":1,"population_limit":0}}' \
  '{"cmd":"continue_run"}' \
  '{"cmd":"wait","state":"finished","min_day":5,"timeout_s":300}' \
  '{"cmd":"close"}' \
  | ~/.cache/malariasentinel-ui/mac/cargo-target/release/sim_host
```

The last state event reports `"state":"finished"` at day 5.

## Limitations

- The window is a native macOS app run from the build directory. It is not packaged as a `.app` bundle
  (`bundle.active` is false in `tauri.conf.json`), so there is no Dock icon of its own and no installer.
- Build outputs are not tied to the source files. Every run of the script rebuilds incrementally, so changes are picked
  up, but a clean machine needs the first full build (several minutes: the C++ engine and the Rust dependencies dominate).
- `[UI]` scenarios cannot run on macOS (see above).
- The engine prints GDAL warnings (`ERROR 1: missing [`) on stderr for some datasets; they do not stop the run.
- A relative engine output path (`runs/...`) is resolved from the working directory: the script starts the app from the
  repository root, so outputs land in the worktree's `runs/`. Starting the binary from elsewhere moves them.
- `--check` takes a screenshot with `screencapture`, which needs Screen Recording permission for the terminal. Without
  it the screenshot shows only the desktop, and the check still verifies that the process stays alive.
