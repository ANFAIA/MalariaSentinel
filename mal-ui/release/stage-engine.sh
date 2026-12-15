#!/usr/bin/env bash
# Stages the engine for the app bundle (release workflow, .github/workflows/mal-ui-release.yml).
#
# Output: one folder with
#   * the C ABI library (libmal_abm_state_capi.dylib | .so | mal_abm_state_capi.dll),
#   * the shared libraries it needs that are not part of the operating system (GDAL, netCDF, Arrow, Parquet, ...),
#     with their own dependencies, relocated next to the library (@loader_path / $ORIGIN),
#   * model_constants.yaml and the lists of constants (constants/) that the engine reads at run time,
#   * the GDAL and PROJ data folders, when given.
# tauri.release.conf.json copies the folder into the app's resources as `engine/`; src/app.rs finds it there.
#
# Usage:   mal-ui/release/stage-engine.sh <cmake-build-dir> <stage-dir>
# Environment (optional):
#   GDAL_DATA_SRC   the GDAL data folder of the installation (gdal-data in the bundle)
#   PROJ_DATA_SRC   the PROJ data folder of the installation (proj.db, proj-data in the bundle)
#   DEPS_BIN        Windows only: the bin folder of the engine's dependencies (its DLLs are copied)
#   APPLE_SIGNING_IDENTITY  macOS only: signs the bundled dylibs with it; without it they get an ad-hoc signature
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
ABM="$ROOT/mal-core/src/mal_core/abm"
BUILD=${1:?usage: stage-engine.sh <cmake-build-dir> <stage-dir>}
STAGE=${2:?usage: stage-engine.sh <cmake-build-dir> <stage-dir>}

case "$(uname -s)" in
  Darwin) LIB_NAME=libmal_abm_state_capi.dylib ;;
  Linux) LIB_NAME=libmal_abm_state_capi.so ;;
  MINGW* | MSYS* | CYGWIN*) LIB_NAME=mal_abm_state_capi.dll ;;
  *) echo "error: unsupported platform $(uname -s)" >&2; exit 1 ;;
esac
# The Visual Studio generator puts the DLL in a configuration folder (src/Release/), the others in src/.
LIB=$(find "$BUILD/src" -name "$LIB_NAME" -type f 2>/dev/null | head -n 1)
[ -n "$LIB" ] || { echo "error: $LIB_NAME not found under $BUILD/src (build the mal_abm_state_capi_shared target)" >&2; exit 1; }

rm -rf "$STAGE"
mkdir -p "$STAGE/constants"

# 1. Data read at run time (see MAL_MODEL_CONSTANTS and MAL_ABM_CONSTANTS_DIR in src/app.rs).
cp "$ROOT/mal-core/config/model_constants.yaml" "$STAGE/"
cp "$ABM"/src/constants_*.txt "$STAGE/constants/"
for var in GDAL_DATA_SRC PROJ_DATA_SRC; do
  if [ -n "${!var:-}" ] && [ ! -d "${!var}" ]; then echo "error: $var=${!var} is not a folder" >&2; exit 1; fi
done
if [ -n "${GDAL_DATA_SRC:-}" ]; then cp -RL "$GDAL_DATA_SRC" "$STAGE/gdal-data"; fi
if [ -n "${PROJ_DATA_SRC:-}" ]; then cp -RL "$PROJ_DATA_SRC" "$STAGE/proj-data"; fi

# 2. The library and its non-system dependencies.
cp "$LIB" "$STAGE/"

# Libraries every system has (the C library and the loader, the libgcc unwinder): never bundled.
SYSTEM_LIB='^(ld-linux|libc\.so\.|libm\.so\.|libdl\.so\.|libpthread\.so\.|librt\.so\.|libutil\.so\.|libresolv\.so\.|libgcc_s\.so\.|linux-vdso|ld-musl)'

bundle_linux() {
  command -v patchelf >/dev/null || { echo "error: patchelf is needed (apt-get install patchelf)" >&2; exit 1; }
  # Breadth-first over ldd: every library not in the system set is copied under its soname, then the set is relocated.
  local -a todo=("$LIB")
  while [ "${#todo[@]}" -gt 0 ]; do
    local file=${todo[0]}
    todo=("${todo[@]:1}")
    local out
    out=$(ldd "$file")
    if grep -q "not found" <<<"$out"; then
      echo "error: unresolved libraries for $file:" >&2
      grep "not found" <<<"$out" >&2
      exit 1
    fi
    while read -r name path; do
      [[ "$name" =~ $SYSTEM_LIB ]] && continue
      [ -e "$STAGE/$name" ] && continue
      cp -L "$path" "$STAGE/$name"
      todo+=("$path")
    done < <(awk '$2 == "=>" && $3 ~ /^\// { print $1, $3 }' <<<"$out")
  done
  # shellcheck disable=SC2016 # '$ORIGIN' is the loader's token, not a shell variable
  for f in "$STAGE"/*.so*; do patchelf --set-rpath '$ORIGIN' "$f"; done
  # The check the workflow relies on: the library resolves everything from the staged folder.
  if ldd "$STAGE/$LIB_NAME" | grep -q "not found"; then
    echo "error: the staged library cannot resolve its dependencies:" >&2
    ldd "$STAGE/$LIB_NAME" | grep "not found" >&2
    exit 1
  fi
}

bundle_macos() {
  command -v dylibbundler >/dev/null || { echo "error: dylibbundler is needed (brew install dylibbundler)" >&2; exit 1; }
  # Copies the dylibs (recursively) next to the library and rewrites the install names to @loader_path. Homebrew's
  # libraries carry absolute install names; the conda-forge ones (x64 cross build) are @rpath, found in DEPS_LIB.
  local -a search=()
  if [ -n "${DEPS_LIB:-}" ]; then search=(-s "$DEPS_LIB"); fi
  dylibbundler -b -x "$STAGE/$LIB_NAME" -d "$STAGE" -p @loader_path/ -cd ${search[@]+"${search[@]}"} >/dev/null
  # The install name of each bundled library is its own file name in the bundle (@loader_path), not the build path.
  for f in "$STAGE"/*.dylib; do install_name_tool -id "@loader_path/$(basename "$f")" "$f"; done
  # Run-path entries: dyld refuses a library that lists the same one twice (Homebrew's libgdal lists @loader_path/
  # and dylibbundler adds it again), and an absolute entry points at the build machine (/opt, /usr/local, the
  # dependency prefix). The bundled libraries need only @loader_path.
  for f in "$STAGE"/*.dylib; do
    local seen=" " p
    while read -r p; do
      if [[ "$seen" == *" $p "* || "$p" == /* ]]; then
        install_name_tool -delete_rpath "$p" "$f" 2>/dev/null || true
      else
        seen+="$p "
      fi
    done < <(otool -l "$f" | awk '/LC_RPATH/ { getline; getline; print $2 }')
  done
  # Rewriting install names invalidates the signature; arm64 refuses to load an unsigned library.
  local -a sign=(--force --sign "${APPLE_SIGNING_IDENTITY:--}")
  if [ -n "${APPLE_SIGNING_IDENTITY:-}" ]; then sign+=(--options runtime --timestamp); fi
  for f in "$STAGE"/*.dylib; do codesign "${sign[@]}" "$f"; done
  for f in "$STAGE"/*.dylib; do
    if otool -l "$f" | awk '/LC_RPATH/ { getline; getline; print $2 }' | sort | uniq -d | grep -q .; then
      echo "error: $f still has a duplicate LC_RPATH" >&2
      exit 1
    fi
  done
  # The check: every install name is either a system library or a bundled one (@loader_path); nothing is left
  # that points at the build machine or at a library that was not copied.
  for f in "$STAGE"/*.dylib; do
    bad=$(otool -L "$f" | tail -n +2 | awk 'NF { print $1 }' | grep -vE '^(/usr/lib/|/System/|@loader_path/)' || true)
    if [ -n "$bad" ]; then
      echo "error: $f refers to a library outside the system and the bundle:" >&2
      while IFS= read -r line; do echo "  $line" >&2; done <<<"$bad"
      exit 1
    fi
  done
}

bundle_windows() {
  [ -n "${DEPS_BIN:-}" ] && [ -d "$DEPS_BIN" ] || { echo "error: DEPS_BIN must name the bin folder of the dependencies" >&2; exit 1; }
  # Windows searches a DLL's dependencies next to the executable and in PATH; the copies sit next to the library.
  cp "$DEPS_BIN"/*.dll "$STAGE/"
}

case "$(uname -s)" in
  Darwin) bundle_macos ;;
  Linux) bundle_linux ;;
  *) bundle_windows ;;
esac

echo "staged in $STAGE:"
find "$STAGE" -mindepth 1 -maxdepth 1 -print | sort
du -sh "$STAGE"
