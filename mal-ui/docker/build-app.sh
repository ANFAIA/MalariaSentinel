#!/bin/bash
# Dentro del contenedor: compila todo lo que la app necesita (build fuera del arbol, cache en volumenes).
#   1) entorno Python del workspace (puente de configuracion `malariasim abm --print-engine-config`)
#   2) frontend (npm ci + build -> mal-ui/frontend/dist)
#   3) libreria C de la ABI (libmal_abm_state_capi.so)
#   4) binario de la app (cargo build --release)
# Uso: docker/run.sh /work/mal-ui/docker/build-app.sh [python|frontend|abi|app]   (sin argumento: todo)
set -eu
steps=${1:-"python frontend abi app"}
for step in $steps; do
  echo "=== $step"; start=$(date +%s)
  case $step in
    python) cd /work && uv sync --python 3.12 --package mal-core --group abm ;;
    frontend) cd /work/mal-ui/frontend && npm ci --no-audit --no-fund && npm run build && npm test ;;
    abi)
      cmake -S /work/mal-core/src/mal_core/abm -B "$CMAKE_BUILD_DIR" -G Ninja -DCMAKE_BUILD_TYPE=Release
      cmake --build "$CMAKE_BUILD_DIR" --target mal_abm_state_capi_shared
      ls -la "$CMAKE_BUILD_DIR"/src/libmal_abm_state_capi.so; ldd "$CMAKE_BUILD_DIR"/src/libmal_abm_state_capi.so | grep -i "not found" || true ;;
    app) cd /work/mal-ui/src-tauri && cargo build --release && ls -la "$CARGO_TARGET_DIR"/release/mal-ui ;;
  esac
  echo "=== $step: $(( $(date +%s) - start )) s"
done
