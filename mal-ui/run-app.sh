#!/bin/bash
# Build (if needed) and open the MalariaSentinel live simulation app natively on macOS (Apple Silicon).
#
# Usage:
#   mal-ui/run-app.sh                 build what is missing or stale, then launch the window
#   mal-ui/run-app.sh --build-only    build everything and do not launch
#   mal-ui/run-app.sh --check         launch, wait, confirm the process is alive, save a screenshot, and stop it
#   mal-ui/run-app.sh --stop          stop a running instance
#   mal-ui/run-app.sh --options '<json>'  build what is missing, then open the window with the launch form filled in
#                                     (the options of a JSON object, as `malariasim abm --live` sends them). It runs in
#                                     the foreground and returns when the window is closed; nothing is launched.
#
# Environment overrides (all optional):
#   MAL_UI_DATA_ROOT     directory with the AOI data (default: ~/.cache/malariasentinel/data)
#   MAL_UI_CACHE         build outputs (default: ~/.cache/malariasentinel-ui/mac)
#
# Build outputs live outside the repository (MAL_UI_CACHE), so the worktree stays clean. Every step is incremental:
# re-running the script after editing sources rebuilds only what changed.

set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
MAL_UI_DIR="$ROOT/mal-ui"
CACHE="${MAL_UI_CACHE:-$HOME/.cache/malariasentinel-ui/mac}"
DATA_ROOT="${MAL_UI_DATA_ROOT:-$HOME/.cache/malariasentinel/data}"
ABM_SRC="$ROOT/mal-core/src/mal_core/abm"
CMAKE_BUILD="$CACHE/cmake-build"
CARGO_TARGET="$CACHE/cargo-target"
VENV="$CACHE/venv"
APP_BIN="$CARGO_TARGET/release/mal-ui"
PID_FILE="$CACHE/app.pid"
LOG_FILE="$CACHE/app.log"

# Homebrew's rustc (1.98) needs a libLLVM@22 that is not installed on this Mac, so it aborts. The rustup toolchain
# works, so prefer it when present.
if [ -d "$HOME/.cargo/bin" ]; then export PATH="$HOME/.cargo/bin:$PATH"; fi

# Homebrew prefixes the C++ engine needs (gdal, netcdf, arrow/parquet, eigen, nlohmann-json, cli11, gtest, libomp, ...).
BREW_PREFIXES=$(for p in gdal eigen nlohmann-json cli11 libomp apache-arrow netcdf googletest hdf5 proj; do
  [ -d "/opt/homebrew/opt/$p" ] && printf '/opt/homebrew/opt/%s;' "$p"; done)

say() { printf '==> %s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

check_tools() {
  for t in uv cmake ninja cargo npm; do
    command -v "$t" >/dev/null 2>&1 || die "'$t' is not installed (brew install cmake ninja node; rustup-init; uv)"
  done
}

build_python() {
  # Python workspace for the configuration bridge: `malariasim abm --print-engine-config`.
  say "Python workspace (uv sync)"
  (cd "$ROOT" && UV_PROJECT_ENVIRONMENT="$VENV" UV_CACHE_DIR="$CACHE/uv-cache" \
    uv sync --python 3.12 --package mal-core --group abm)
}

build_abi() {
  # C ABI shared library of the engine, loaded by the app with libloading.
  say "Engine C ABI (libmal_abm_state_capi.dylib)"
  # A cache configured from another checkout (for example a deleted worktree) points at a source dir that is gone
  if [ -f "$CMAKE_BUILD/CMakeCache.txt" ] && ! grep -qx "CMAKE_HOME_DIRECTORY:INTERNAL=$ABM_SRC" "$CMAKE_BUILD/CMakeCache.txt"; then
    rm -rf "$CMAKE_BUILD"
  fi
  if [ ! -f "$CMAKE_BUILD/CMakeCache.txt" ]; then
    cmake -S "$ABM_SRC" -B "$CMAKE_BUILD" -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$BREW_PREFIXES"
  fi
  cmake --build "$CMAKE_BUILD" --target mal_abm_state_capi_shared
}

build_frontend() {
  # The frontend bundle is embedded into the app at compile time (tauri.conf.json: frontendDist).
  say "Frontend (npm)"
  cd "$MAL_UI_DIR/frontend"
  if [ ! -d node_modules ]; then npm ci --no-audit --no-fund; fi
  npm run build
}

build_app() {
  say "Tauri app (cargo build --release)"
  cd "$MAL_UI_DIR/src-tauri"
  CARGO_TARGET_DIR="$CARGO_TARGET" cargo build --release
}

stop_app() {
  if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    kill "$(cat "$PID_FILE")" 2>/dev/null || true
    for _ in $(seq 1 50); do kill -0 "$(cat "$PID_FILE")" 2>/dev/null || break; sleep 0.1; done
    say "stopped the app (pid $(cat "$PID_FILE"))"
  fi
  rm -f "$PID_FILE"
}

app_env() {
  # The app reads these variables: the library path, the model constants, the Python bridge and the data root.
  export MAL_ABM_CAPI_LIB="$CMAKE_BUILD/src/libmal_abm_state_capi.dylib"
  export MAL_MODEL_CONSTANTS="$ROOT/mal-core/config/model_constants.yaml"
  export MAL_UI_MALARIASIM="$VENV/bin/malariasim"
  export MAL_UI_DATA_ROOT="$DATA_ROOT"
}

open_with_options() {
  # The window with its launch form filled in from the JSON object (contract section 3, initial_options). Foreground:
  # the script returns when the window is closed, so `malariasim abm --live` can wait for it.
  # No stop_app here: a window opened from the command line is not the background instance of --check or launch.
  app_env
  cd "$ROOT"
  say "opening the window with the launch form filled in (it returns when the window is closed)"
  "$APP_BIN" --options "$1"
}

launch_app() {
  app_env
  stop_app
  # Start from the repository root so the relative output paths of the engine (runs/...) land in the worktree.
  cd "$ROOT"
  nohup "$APP_BIN" >"$LOG_FILE" 2>&1 &
  echo $! >"$PID_FILE"
  say "app started (pid $(cat "$PID_FILE")), log: $LOG_FILE"
}

main() {
  local mode="${1:-launch}"
  if [ "$mode" = "--stop" ]; then stop_app; exit 0; fi
  if [ "$mode" = "--options" ]; then
    [ $# -eq 2 ] || die "--options takes one JSON object, e.g. --options '{\"region\":\"accra-coastal-test\"}'"
    options_json="$2"
  fi
  check_tools
  build_python
  build_abi
  build_frontend
  build_app
  say "build complete: $APP_BIN"
  if [ "$mode" = "--build-only" ]; then exit 0; fi
  if [ "$mode" = "--options" ]; then open_with_options "$options_json"; exit $?; fi

  launch_app
  if [ "$mode" = "--check" ]; then
    sleep 8
    if kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
      local shot="$CACHE/last-launch.png"
      # Needs Screen Recording permission for the terminal; without it the file is a blank desktop.
      screencapture -x "$shot" && say "screenshot: $shot"
      stop_app
      say "check passed: the window process started and stayed up"
    else
      die "the app exited at startup; see $LOG_FILE"
    fi
  else
    say "the window opens on screen. Stop it with: mal-ui/run-app.sh --stop"
  fi
}

main "$@"
