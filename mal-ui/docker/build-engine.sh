#!/bin/bash
# Dentro del contenedor: compila la libreria estatica mal_abm_fast_core (build fuera del arbol).
set -eu
SRC=/work/mal-core/src/mal_core/abm
cmake -S "$SRC" -B "$CMAKE_BUILD_DIR" -G Ninja -DCMAKE_BUILD_TYPE=Release
time cmake --build "$CMAKE_BUILD_DIR" --target mal_abm_fast_core
ls -la "$CMAKE_BUILD_DIR"/src/libmal_abm_fast_core.a
