#!/usr/bin/env bash
# Verifies the installers of a release folder (release workflow, job build, step "Verify the bundles").
#
# For each bundle: unpacks it into a scratch folder (nothing is installed), finds the engine library and the app
# executable inside, loads the library with the Python of the runner and calls its ABI version. Loading resolves every
# dependency of the library from the unpacked bundle, so a missing or unrelocated library fails here, not on the user's
# machine. Bundles: .deb, .AppImage, .dmg, .app.tar.gz (macOS), .msi and -setup.exe (Windows).
#
# Usage:   mal-ui/release/verify-bundles.sh <dist-dir>
# Environment (optional):
#   PYTHON  the command that runs the Python which loads the library, may have words (default python3; `python` on
#           Windows; `arch -x86_64 /usr/bin/python3` for the x64 bundles of macOS, loaded under Rosetta)
set -euo pipefail

DIST=${1:?usage: verify-bundles.sh <dist-dir>}
read -r -a PYCMD <<<"${PYTHON:-python3}"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

# Windows tools need native paths (msiexec); elsewhere the path is already native.
to_native() {
  if command -v cygpath >/dev/null 2>&1; then cygpath -w "$1"; else printf '%s' "$1"; fi
}

unpack() { # <bundle> <folder>: unpacks the bundle without installing it
  local f=$1 out=$2
  mkdir -p "$out"
  case "$f" in
    *.deb)
      dpkg-deb -x "$f" "$out" ;;
    *.AppImage)
      cp "$f" "$out/app.AppImage"
      chmod +x "$out/app.AppImage"
      (cd "$out" && ./app.AppImage --appimage-extract >/dev/null) ;;
    *.dmg)
      local mnt="$out/mnt"
      mkdir -p "$mnt"
      hdiutil attach -readonly -nobrowse -noautoopen -mountpoint "$mnt" "$f" >/dev/null
      cp -R "$mnt"/*.app "$out/"
      hdiutil detach "$mnt" -force >/dev/null ;;
    *.app.tar.gz)
      tar -xzf "$f" -C "$out" ;;
    *.msi | *-setup.exe)
      # 7-Zip reads the MSI tables (file names included) and the NSIS payload, without running an installer: an
      # administrative msiexec install hung on the runner (rc-9). Native paths, and a time limit on the call.
      timeout 600 7z x -y -o"$(to_native "$out")" "$(to_native "$f")" >/dev/null ;;
    *)
      echo "no unpacker for $f" >&2
      return 1 ;;
  esac
}

check() { # <bundle name> <folder>: the engine loads from the unpacked bundle and the app executable is there
  local name=$1 dir=$2 lib app abi
  lib=$(find "$dir" -type f \( -name libmal_abm_state_capi.dylib -o -name libmal_abm_state_capi.so \
                              -o -name mal_abm_state_capi.dll \) | head -n 1)
  if [ -z "$lib" ]; then echo "FAIL $name: no engine library inside"; return 1; fi
  app=$(find "$dir" -type f \( -name mal-ui -o -name mal-ui.exe \) | head -n 1)
  if [ -z "$app" ]; then echo "FAIL $name: no mal-ui executable inside"; return 1; fi
  if ! abi=$("${PYCMD[@]}" -I -c 'import ctypes, sys; print(ctypes.CDLL(sys.argv[1]).mal_abm_state_abi_version())' "$lib" 2>"$WORK/load.err"); then
    echo "FAIL $name: the engine library does not load (${lib#"$dir"/}):"
    cat "$WORK/load.err"
    return 1
  fi
  # The embedded Python (stage-python.sh): run from the unpacked bundle, with an empty environment and no workspace. The
  # command answers with JSON on its last line (the engine configuration, or the reason of the refusal, exit 1).
  local py
  py=$(find "$dir" -type f \( -path '*/python/bin/python3.12' -o -path '*/python/python.exe' \) | head -n 1)
  if [ -z "$py" ]; then echo "FAIL $name: no embedded Python inside"; return 1; fi
  local empty="$WORK/empty-data-root" answer
  mkdir -p "$empty"
  answer=$(env -i MAL_MODEL_CONSTANTS="$(dirname "$lib")/model_constants.yaml" PYTHONDONTWRITEBYTECODE=1 \
             "$py" -c 'from mal_core import cli_main; cli_main()' abm --print-engine-config --aoi accra-coastal-test \
             --data-root "$empty" 2>"$WORK/py.err" | tail -n 1) || true
  if ! printf '%s' "$answer" | "${PYCMD[@]}" -I -c 'import json, sys; json.loads(sys.stdin.read())' 2>/dev/null; then
    echo "FAIL $name: the embedded Python (${py#"$dir"/}) did not answer with JSON:"
    cat "$WORK/py.err"
    return 1
  fi
  echo "OK   $name: embedded Python ${py#"$dir"/} answers malariasim abm --print-engine-config with an empty environment"
  # The models q of the calibration package: the default heuristic mode (approx) refuses to run without them, so the
  # embedded Python must find, with an empty environment, one model per species row inside the bundle.
  local models
  models=$(env -i PYTHONDONTWRITEBYTECODE=1 "$py" -c \
    'from mal_core.abm.wrapper import DEFAULT_ROUND_MODEL_DIR as d; print(d if len(list(d.glob("*.json"))) >= 6 else "too few models in " + str(d))' \
    2>"$WORK/py.err" | tail -n 1) || true
  case "$models" in
    "$dir"/*/round_models) ;;
    *) echo "FAIL $name: the embedded Python does not find its models q inside the bundle (found: ${models:-nothing}):"
       cat "$WORK/py.err"
       return 1 ;;
  esac
  echo "OK   $name: embedded Python finds its models q in ${models#"$dir"/}"
  if [ "$(uname -s)" = Darwin ]; then
    # The signature of the whole bundle (resources included) must hold: an unsealed .app is reported as damaged.
    local macapp
    macapp=$(find "$dir" -maxdepth 4 -type d -name '*.app' | head -n 1)
    if [ -z "$macapp" ]; then echo "FAIL $name: no .app inside"; return 1; fi
    if ! codesign --verify --deep --strict --verbose=2 "$macapp" >"$WORK/codesign.log" 2>&1; then
      echo "FAIL $name: the signature of ${macapp#"$dir"/} does not verify:"
      cat "$WORK/codesign.log"
      return 1
    fi
    cat "$WORK/codesign.log"
    echo "OK   $name: codesign --verify --deep --strict passes for ${macapp#"$dir"/}"
  fi
  echo "OK   $name: engine loads from ${lib#"$dir"/} (ABI $abi); app ${app#"$dir"/}"
}

status=0
shopt -s nullglob
for f in "$DIST"/*.deb "$DIST"/*.AppImage "$DIST"/*.dmg "$DIST"/*.app.tar.gz "$DIST"/*.msi "$DIST"/*-setup.exe; do
  name=$(basename "$f")
  out="$WORK/${name//[^A-Za-z0-9]/_}"
  if ! unpack "$f" "$out" >"$WORK/unpack.log" 2>&1; then
    echo "FAIL $name: could not unpack"
    cat "$WORK/unpack.log"
    status=1
    continue
  fi
  check "$name" "$out" || status=1
done
[ -n "$(ls -A "$DIST" 2>/dev/null)" ] || { echo "FAIL no bundle in $DIST"; status=1; }
exit $status
