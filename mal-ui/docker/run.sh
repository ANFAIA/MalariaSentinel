#!/bin/sh
# Uso (desde el Mac): mal-ui/docker/run.sh <build-engine.sh|spike/minimal-app/run-test.sh|bash>
# Monta el worktree en /work y las builds en ~/.cache/malariasentinel-ui/<worktree>/ (D1=b).
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
NAME=$(basename "$ROOT")
CACHE="$HOME/.cache/malariasentinel-ui/$NAME"
mkdir -p "$CACHE/cargo-target" "$CACHE/cmake-build" "$CACHE/cargo-registry" "$CACHE/uv-cache" "$CACHE/uv-python" "$CACHE/venv" "$CACHE/node-modules" "$CACHE/abm-build" "$CACHE/python-staging"
exec docker run --rm --platform linux/arm64 \
  -v "$ROOT":/work \
  -v "$CACHE/cargo-target":/cache/cargo-target \
  -v "$CACHE/cmake-build":/cache/cmake-build \
  -v "$CACHE/cargo-registry":/cache/cargo-registry \
  -v "$CACHE/uv-cache":/cache/uv-cache \
  -v "$CACHE/uv-python":/cache/uv-python \
  -v "$CACHE/python-staging":/cache/python-staging \
  -v "$CACHE/node-modules":/work/mal-ui/frontend/node_modules \
  -v "$CACHE/abm-build":/work/mal-core/src/mal_core/abm/build \
  -v "$CACHE/venv":/cache/venv \
  -v "${MAL_UI_DATA_HOST:-$HOME/.cache/malariasentinel/data}":/data:ro \
  -e MAL_UI_DATA_SRC=/data \
  -v "${MAL_UI_SCENARIO_SRC:-$HOME/.cache/malariasentinel/scenario-src}":/scenario-src:ro \
  -e MAL_SYNTHETIC_SRC=/scenario-src/accra-coastal-test \
  -e UV_CACHE_DIR=/cache/uv-cache -e UV_PYTHON_INSTALL_DIR=/cache/uv-python -e UV_PROJECT_ENVIRONMENT=/cache/venv \
  -e MAL_UI_ENGINE_PYTHON=/cache/venv/bin/python \
  -e CARGO_TARGET_DIR=/cache/cargo-target -e CMAKE_BUILD_DIR=/cache/cmake-build \
  -e CARGO_HOME=/opt/cargo -e MAL_MODEL_CONSTANTS=/work/mal-core/config/model_constants.yaml -e MAL_ABM_CAPI_LIB=/cache/cmake-build/src/libmal_abm_state_capi.so \
  malariasentinel-ui:f1 "$@"
