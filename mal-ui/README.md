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

The simulation reads the data of an area of interest (AOI) from one directory, the **data root**. The Data screen
prepares it in the data root of the application: `<app data>/data` (`~/Library/Application Support/org.anfaia.malui/data`
on macOS, `~/.local/share/org.anfaia.malui/data` on Linux), which is the default when there is no workspace; with a
workspace (a development checkout) it is `<workspace>/data`. `MAL_DATA_ROOT` sets the default for the command line, the
Data screen's data root wins over all of them. One sub-directory per AOI:

```
~/.cache/malariasentinel/data/accra-coastal-test/
  accra-coastal-test_regional_2024_2024_env.nc
  accra-coastal-test_host_static.nc
  accra-coastal-test_lc_class_fractions_100m.nc   # built by the download stage (land cover, 100 m)
  accra-coastal-test_land_mask.tif
  ...
```

- `accra-coastal-test` is a small test AOI and the one the tests use. Start with it: it is fast.
- `ghana` is the full region; it needs the full download (`malariasim download --aoi ghana --years 2024 ...`).
- The download needs the years (`--years`): its default profile has time series (rainfall, air temperature, wind, land
  cover), which the command refuses without them, before it downloads anything (exit code 2). The Data screen fills the
  years field with the years the region's manifest already registers, else the previous year; an emptied field starts
  no job and the message names `years` (test DA18). `malariasim download --aoi <region> --datasets worldpop --outputs
  population` needs no years: it is static.

To read the data from another place, set `MAL_UI_DATA_ROOT` before launching (or give the data root in the launch form):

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

## The live view: the GIF on a canvas

The maps and the panels are drawn the way `malariasim abm --gif` draws them (`frontend/src/gif.ts`, on a `<canvas>`, no
library, no CDN):

- **Base view**: adults per km² on a fixed log scale (1 to 1 000 000 per km², viridis) beside the share of wet pools per
  cell (a dot where the cell holds immatures); under them the population curves and the weather of the last 90 days.
- **Transmission view** (only with `--enable-transmission`): the human infection per cell (red infectious, yellow
  exposed) beside the density; under them the human SEIR, the bites of the day and the infectious females.
- **Zoom with individuals**: the view of one to 36 cells draws the individuals at their positions: pools (wet or dry,
  with immatures), swarm sites, females by gonotrophic state (host seeking, blood-fed, gravid, with a ring while they
  oviposit), males, infectious females (red ring), the flights of the mosquitoes to their destination pool or swarm,
  and, in the transmission view, the people by SEIR state and the bites of the day. A view of one cell is drawn in
  full; a view of 2 to 36 cells shows the individuals of all its cells (sampled when there are more than 1000 of one
  kind). A larger view draws only the aggregates.
- The grid of cells stays in the page as a transparent layer: keyboard, ARIA names and the `data-*` attributes are the
  contract (`docs/ui-contract.md`, section 4).

The engine supplies these data through two readings added to the C ABI (`mal_abm_state.h`, version 1, additive):
`read_view` (the individuals of a rectangular view, with the position of each inside its cell) and `read_cell_layers`
(the pools and the people of each cell). The backend sends them with each update as `detail` and `layers`
(`docs/ui-contract.md`, section 3). Per day, the cost is one pass over the adults, the pools and the people.

## Tests (automated checks)

The ABM scenarios shown in the Scenarios tab are not these tests: see [docs/tests-vs-scenarios.md](docs/tests-vs-scenarios.md).

The test suite is in `tests/live/` and follows `docs/ui-contract.md`. The layers are: `[host]` tests the engine
through the Python bridge, `[vista]` tests the frontend logic with Node, `[UI]` drives the real window.

| Layer | Where it runs | How |
|---|---|---|
| Frontend unit tests (`[vista]`, and the page) | macOS or container | `cd mal-ui/frontend && npm test` (72 tests) |
| Headless backend | macOS | `sim_host`, see below |
| `[UI]` tests through the real window | Linux container only | `mal-ui/docker/run.sh /work/mal-ui/docker/run-tests.sh` |

The `[UI]` driver uses `tauri-driver`, which does not support macOS. Those tests therefore run in the Linux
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
mal-ui/docker/run.sh /work/mal-ui/docker/run-tests.sh -s -k "L2_"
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

## Release

The release is built by `.github/workflows/mal-ui-release.yml` (MalariaSentinel, the Tauri 2 app with its C++ engine).
The checked-in configuration keeps `bundle.active` false (so `run-app.sh` and `cargo build` stay as they are); the
workflow merges `tauri.release.conf.json` over it, which turns the bundling on and packs the engine into the app.

### How to publish

1. Push a tag `mal-ui-v<version>` (for example `mal-ui-v0.1.0`), or start the workflow by hand (Actions, *mal-ui-release*,
   *Run workflow*, optional `version`; empty means the version of `src-tauri/tauri.conf.json`). The version of a bundle
   must be `X.Y.Z`, or `X.Y.Z-N` with a numeric N: the Windows installer (MSI) rejects any other pre-release.
   A pull request builds every platform when it carries the label `build-bundles` (and rebuilds on each push while
   the label stays); its bundles are run artifacts (14 days) and no release is created for it.
2. The workflow builds every platform in parallel and creates a **draft** release `mal-ui-v<version>` with the bundles
   and `SHA256SUMS.txt`. Review it and publish it by hand. Nothing in the workflow publishes, signs or pushes.

### What is generated

| Platform | Runner | Bundles (version 0.1.0-9, rc-9 run) | Size | Build time | Status |
|---|---|---|---|---|---|
| macOS arm64 | `macos-15` | `.dmg`, `.app.tar.gz` | 69 MB, 67 MB | ~7 min | verified (engine loads from the bundle) |
| macOS x64 | `macos-15` (cross-built, x86_64) | `.dmg`, `.app.tar.gz` | 74 MB, 73 MB | ~9 min | verified (loads under Rosetta) |
| Linux x86_64 | `ubuntu-24.04` | `.deb`, `.AppImage` | 84 MB, 133 MB | ~6 min | verified (engine loads from the package) |
| Linux arm64 | `ubuntu-24.04-arm` | `.deb`, `.AppImage` | 80 MB, 127 MB | ~7 min | verified (engine loads from the package) |
| Windows x64 | `windows-2022` | `.msi`, `-setup.exe` | not produced | hangs | **not produced**: see Limitations |

"Verified" means `mal-ui/release/verify-bundles.sh` unpacked each installer without installing it, found the engine
library and the app executable in it, loaded the library with the platform's Python (`ctypes`, which resolves every
dependency from the unpacked bundle) and called `mal_abm_state_abi_version`. The macOS x64 bundle is verified under
Rosetta (`arch -x86_64 /usr/bin/python3`).

The release job runs whatever the builds produced; a platform that failed has no file in the draft, so check the run
before publishing. The Windows job is best effort: a failure does not stop the release.

### What the bundle contains

- The app (`MalariaSentinel`, binary `mal-ui`) with the frontend embedded. The identifier is `org.anfaia.malui`.
- `engine/` in the resources (on macOS `Contents/Resources/engine/`): the C ABI library `libmal_abm_state_capi`
  (`.dylib`, `.so`) with the shared libraries it needs that are not part of the system, `model_constants.yaml`, the
  lists of constants the engine reads at run time (`constants/`), and the GDAL and PROJ data folders.
  `mal-ui/release/stage-engine.sh` builds that folder; `src/app.rs` finds it through the resource directory and sets
  `MAL_MODEL_CONSTANTS`, `MAL_ABM_CONSTANTS_DIR`, `GDAL_DATA` and `PROJ_DATA` for the engine, unless the user set them.
- The icon is the site's (`docs/android-chrome-512x512.png`, the largest of the site's icons), in `src-tauri/icons/`
  (`.icns`, `.ico` and the desktop PNGs).

The engine's libraries come from conda-forge on every platform (macOS osx-arm64 and osx-64, Linux and Windows from
their own packages): Homebrew's GDAL links nearly all of Homebrew, which makes a bundle of about 950 MB.

The bundle does **not** contain:

- the repository's Python workspace: the bundle carries its own Python with `mal-core` and `mal-commonlib` (see
  "Python embebido" below);
- any dataset (`data/`, `~/.cache/malariasentinel/data`), nor the repository, the papers or the runs.

### What the user needs besides the app

Nothing. The bundle runs `malariasim` with its own Python (section "Python embebido"): the Data screen prepares the
data and the simulation reads the engine configuration with no workspace, no `.venv` and no `PATH`.

Where `malariasim` comes from, in this order (`src-tauri/src/workspace.rs`, `resolve`):

1. `MAL_UI_MALARIASIM` (a command line, split on spaces): a development override.
2. The saved workspace, when it is valid (`<workspace>/.venv/bin/malariasim`): a development override. It is set on the
   Data screen ("Use this folder") and kept in the configuration folder of the application (`workspace.json`) until
   it is removed. The screen asks for it only when the application has no embedded Python (a build without bundle).
3. The embedded Python of the bundle (`resources/python`).
4. `malariasim` on the `PATH` (a Finder launch has only `/usr/bin:/bin`).

The data go to the data root of the application, or to the data root given in the advanced options;
`MAL_UI_DATA_ROOT` is still read by the live simulation.

The model constants (`model_constants.yaml`) come from the app bundle; without it, from the workspace
(`mal-core/config/`).

Environment overrides, all optional: `MAL_UI_MALARIASIM`, `MAL_UI_DATA_ROOT`, `MAL_ABM_CAPI_LIB` (another build of the
engine library; it wins over the bundled one), `MAL_MODEL_CONSTANTS`, `MAL_ABM_CONSTANTS_DIR`, `GDAL_DATA`, `PROJ_DATA`.

### Python embebido

The app runs `malariasim` with a Python of its own, staged by `mal-ui/release/stage-python.sh` into
`src-tauri/target/python-staging` and shipped as the resource `python/` (`tauri.release.conf.json`):

- **Interpreter**: a python-build-standalone build of CPython 3.12 (uv-managed, relocatable: it finds its library from
  its own folder). It is taken from a cache of the build (`UV_PYTHON_INSTALL_DIR`), never from the user's uv
  installations. The standard library is pruned (`test`, IDLE, Tk, the build configuration).
- **Packages**: `mal_core` and `mal_commonlib` (installed without their declared dependencies) and the dependencies
  they run with, listed in `mal-ui/release/python-requirements.in` and pinned by `uv.lock` (the constraints are exported
  from it). Not shipped: pytest and its plugins (declared by mal-core), torch, marimo, polars, jupyter, sympy,
  matplotlib, the test suites, C headers, Cython sources, the `pip` of the interpreter, `fiona` (declared by
  mal-commonlib, imported nowhere; geopandas writes through pyogrio).
- **Measured** (macOS arm64, 2026-12-18, Python 3.12.14): the whole stage 726.6 MB, of which site-packages 673.5 MB;
  216.4 MB as a `tar.gz`. The largest packages: pyarrow (~127 MB), googleapiclient (~111 MB: the discovery documents
  that earthengine-api uses), pyogrio, rasterio, netCDF4, scipy, duckdb, pandas.
- **Resolution** (`workspace.rs`): the embedded Python runs as `python -c "from mal_core import cli_main; cli_main()"
  <args>` (the entry point of `malariasim`), with an environment of its own (`configure_embedded`: no user
  site-packages, no `PYTHONPATH`/`PYTHONHOME` of the shell, no bytecode written into the read-only bundle).
  `MAL_MODEL_CONSTANTS` is set by the application (the engine's `model_constants.yaml`): `mal_core` reads it when it is
  imported, so the embedded Python needs it. The data root is `<app data>/data` (`app_data_dir`); the jobs run in the app
  data folder (the bundle is read-only).
- **Checks**: `stage-python.sh` checks that no library the stage loads points at the build machine (macOS `otool`).
  `verify-bundles.sh` unpacks each installer, runs the embedded Python from it with an empty environment and checks that
  `malariasim abm --print-engine-config` answers with JSON.

Known limits, not solved in this change:

- `pyhdf` (modis loader) is not in the embedded Python: it has no manylinux aarch64 wheel and builds from its source
  distribution, which needs the HDF4 headers. MODIS is retired from the downloads, so the app does not import it; the
  loader names the missing package when it is called (`mal_commonlib.data.loaders.modis`).
- `earthengine-api` is not declared by mal-commonlib; it is listed in `python-requirements.in` until it is declared.
- `download` of a dataset that needs Earth Engine without credentials ends as `failed` (exit 4), and the job fails in the
  step `download` with the cause named (rule of 2026-12-19, test DA17: an item the download does not obtain fails the
  download, and the ingest does not run). Its `[UI]` tests are written and not yet run (no container here).
  The loader's empty product, which the validation rejected without naming the cause, is covered by the runner: a product
  that is not valid after writing names the missing credential when one is missing.
- The `ingest` of `accra-coastal-test` needs the artefact `lc_class_fractions_100m` registered by `download` with Earth
  Engine credentials; the test copy of the data does not have it, so `ingest` and `abm --print-engine-config` were
  checked on a copy whose manifest was given that entry by hand (test only; `data/` untouched).
- Windows and Linux: `stage-python.sh` has the layout of python-build-standalone for both, but only macOS arm64 was run.

### Dependencies of the engine when building the release

The workflow installs them on every runner; the same list applies to a local build of the library.

- macOS: Homebrew gives `cmake ninja dylibbundler`; conda-forge gives `gdal libnetcdf libarrow libparquet eigen
  nlohmann_json gtest llvm-openmp` for the architecture (`CONDA_SUBDIR=osx-arm64` or `osx-64`). The libraries are
  relocated with `dylibbundler` (`@loader_path`) and signed ad hoc (or with `APPLE_SIGNING_IDENTITY`).
- Linux (apt): `libgdal-dev libnetcdf-dev libeigen3-dev nlohmann-json3-dev libgtest-dev patchelf`, Tauri's
  `libwebkit2gtk-4.1-dev libgtk-3-dev libayatana-appindicator3-dev librsvg2-dev libssl-dev libxdo-dev`, and
  Arrow and Parquet (`libarrow-dev libparquet-dev`) from the Apache APT repository. The libraries are relocated with
  `patchelf` (`$ORIGIN`).
- Windows (conda-forge via micromamba): `gdal libnetcdf libarrow libparquet eigen nlohmann_json gtest`; the DLLs of
  `Library/bin` are copied next to the engine library.

The Rust toolchain is pinned to 1.92.0 (as in `docker/Dockerfile`), Node to 24 (the frontend build runs `.ts` files),
and the Tauri CLI to 2.13.1 (the version of the `tauri` crate in `Cargo.lock`).

### Signing and notarization (ad hoc on macOS, not notarized)

No Apple or Windows signing credential exists yet. The macOS `.app` is signed **ad hoc** for the whole bundle
(`bundle.macOS.signingIdentity` set to `"-"` in `tauri.release.conf.json`: the resources and the `engine/` libraries are
sealed, and `codesign --verify --deep --strict` runs on the unpacked bundle in the verification step). It is not
notarized, so Gatekeeper refuses a plain double-click on first launch. Two ways to open it:

- right-click the app and choose **Open**, then confirm; or
- remove the quarantine attribute once: `xattr -cr /Applications/MalariaSentinel.app`.

Without the seal, macOS reports the download as damaged ("está dañado y no se puede abrir"). Windows: SmartScreen warns on
the first launch (unsigned). The build job has the Apple variables commented out, with the secrets they need
(`APPLE_CERTIFICATE`, `APPLE_CERTIFICATE_PASSWORD`, `APPLE_SIGNING_IDENTITY`, `APPLE_ID`, `APPLE_PASSWORD`,
`APPLE_TEAM_ID`). The Windows signing command has no slot yet.

### Limitations

- The bundles are unsigned, and the release is a draft that a person publishes.
- **Windows: no installer in the draft.** The engine compiles and links on `windows-2022` (conda-forge libraries) and
  the app compiles. In the last run (rc-9) Tauri built the MSI, and the job then hung in the verification step: the
  administrative install `msiexec /a` never returned, until the 60-minute timeout cancelled the job (in rc-8, under the old
  150-minute timeout, an `msiexec` process was still running when the job was cancelled). The fix is to unpack the MSI and the NSIS installer with `7z` in `verify-bundles.sh` (not done: the Windows
  iteration was stopped there). The job is best effort, so the draft has the other platforms.
- The Windows engine uses the OpenMP 2.0 runtime of MSVC: the nested-level setting of the flights
  (`omp_set_max_active_levels`, OpenMP 3.0) is not applied there, so the flights run on one level of threads.
- The Linux and macOS bundles are not tested on a real desktop session: the verification loads the engine, it does
  not start the window.
- The app icon is the 512 px icon of the site; the bundle icons are generated from it.
- The conda-forge and apt packages are not pinned: the engine is built against whatever version the channel gives that day.
- Homebrew has no Intel bottles any more (Tier 3): the macOS x64 engine is cross-built on the arm64 runner from the
  osx-64 packages of conda-forge, and `macos-15-intel` is not used.
- The app has no auto-update.
- The Rust tests (`src-tauri/tests`) are not run by the release workflow; the frontend tests are.
- The engine prints GDAL warnings (`ERROR 1: missing [`) on stderr for some datasets; they do not stop the run.
- A relative engine output path (`runs/...`) is resolved from the working directory: the script starts the app from the
  repository root, so outputs land in the worktree's `runs/`. Starting the binary from elsewhere moves them.
