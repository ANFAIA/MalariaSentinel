#!/usr/bin/env bash
# Stages the embedded Python of the app (release workflow, step "Stage the Python"; mal-ui/README.md, section Release).
#
# Output: one folder <stage-dir>, the Python that runs `malariasim` with no repository, no workspace and no PATH:
#   * bin/python3.12 (Windows: python.exe at the root): a python-build-standalone build, relocatable (it finds its
#     library from its own path), with the standard library pruned (tests, IDLE, Tk, the build configuration);
#   * lib/python3.12/site-packages: mal_core, mal_commonlib and the dependencies they run with
#     (mal-ui/release/python-requirements.in), every version pinned by uv.lock.
#   * lib/python3.12/site-packages/mal_core/round_models: the trained models q of the calibration package (one JSON per
#     species row, mal-core/config/round_models, versioned in the repository, about 24 kB): the default heuristic mode
#     `approx` refuses to run without them, and mal_core.abm.wrapper looks for them there.
# The data the run reads (model_constants.yaml, the AOI catalogue, GDAL and PROJ data) is not staged here: the
# constants go with the engine (stage-engine.sh) and the GDAL and PROJ data come inside the wheels.
#
# Usage:   mal-ui/release/stage-python.sh <stage-dir>
# Environment (optional):
#   UV              the uv command (default: uv)
#   PYTHON_VERSION  the minor version of the interpreter (default: 3.12)
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
STAGE=${1:?usage: stage-python.sh <stage-dir>}
UV=${UV:-uv}
PYVER=${PYTHON_VERSION:-3.12}
case "$STAGE" in /*) ;; *) STAGE="$PWD/$STAGE" ;; esac

command -v "$UV" >/dev/null || { echo "error: uv is needed (https://docs.astral.sh/uv)" >&2; exit 1; }

case "$(uname -s)" in
  MINGW* | MSYS* | CYGWIN*) STAGE_PY="$STAGE/python.exe" ;;
  *) STAGE_PY="$STAGE/bin/python$PYVER" ;;
esac

# The interpreter comes from a cache of this build (next to the stage), never from the user's uv installations: the
# steps below delete and install into the folder they copy, and a copy of a symlink would be a link into the user's.
PYCACHE=${PYTHON_CACHE:-$(dirname "$STAGE")/python-standalone}
export UV_PYTHON_INSTALL_DIR="$PYCACHE"
export UV_PYTHON_BIN_DIR="$PYCACHE/bin"

# 1. The interpreter: a python-build-standalone build (relocatable). A system or Homebrew Python is not relocatable.
"$UV" python install "$PYVER" >&2
PYBIN=$("$UV" python find --managed-python "$PYVER")
# the physical folder (-P): the path uv returns can be a link to the build's folder
SRC=$(cd -P "$(dirname "$PYBIN")/.." && pwd -P)
case "$SRC" in "$PYCACHE"/*) ;; *) echo "error: the interpreter $SRC is not in the cache $PYCACHE" >&2; exit 1 ;; esac
if [ -L "$STAGE" ]; then echo "error: $STAGE is a link: remove it by hand first" >&2; exit 1; fi
rm -rf "$STAGE"
mkdir -p "$(dirname "$STAGE")"
cp -R "$SRC" "$STAGE"
[ -L "$STAGE" ] && { echo "error: the copy of the interpreter is a link" >&2; exit 1; }
chmod -R u+w "$STAGE"

# 2. The standard library: what no run of malariasim imports (the test suite, IDLE, Tk, the build configuration).
PYLIB="$STAGE/lib/python$PYVER"
rm -rf "$PYLIB"/test "$PYLIB"/idlelib "$PYLIB"/tkinter "$PYLIB"/turtledemo "$PYLIB"/ensurepip "$PYLIB"/lib2to3 \
  "$PYLIB"/config-"$PYVER"-* "$STAGE/include" "$STAGE/share" "$STAGE/lib/pkgconfig"
rm -f "$PYLIB"/lib-dynload/_tkinter*.so "$PYLIB"/lib-dynload/_test*.so "$PYLIB"/lib-dynload/_ctypes_test*.so

# 3. The dependencies. The lock file pins every version (the constraints); python-requirements.in names what the code
#    needs. The installs are into the interpreter's own site-packages, with the interpreter of the stage.
SITE=$("$STAGE_PY" -I -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
case "$SITE" in "$STAGE"/*) ;; *) echo "error: the site-packages $SITE is outside the stage $STAGE" >&2; exit 1 ;; esac
CONSTRAINTS=$(mktemp)
trap 'rm -f "$CONSTRAINTS"' EXIT
(cd "$ROOT" && "$UV" export --frozen --no-hashes --no-emit-workspace --no-dev --no-header | sed 's/ *;.*//' >"$CONSTRAINTS")
"$UV" pip install --quiet --python "$STAGE_PY" --target "$SITE" --constraint "$CONSTRAINTS" \
  -r "$ROOT/mal-ui/release/python-requirements.in"
# The two packages themselves, without their declared dependencies (mal-core declares pytest; the list above is the truth).
"$UV" pip install --quiet --python "$STAGE_PY" --target "$SITE" --no-deps "$ROOT/mal-commonlib" "$ROOT/mal-core"

# 3b. The trained models q (only the species files: the reports and the sweep of the calibration are not read by a run).
mkdir -p "$SITE/mal_core/round_models"
for f in "$ROOT"/mal-core/config/round_models/*.json; do
  case "$(basename "$f")" in q-package-*) continue ;; esac
  cp "$f" "$SITE/mal_core/round_models/"
done
[ -n "$(find "$SITE/mal_core/round_models" -name '*.json' -print -quit)" ] \
  || { echo "error: no model q found in $ROOT/mal-core/config/round_models" >&2; exit 1; }

# 4. What a run never reads: the pip of the interpreter, console scripts of the target folder, caches, test suites,
#    C headers and Cython sources of the packages (the compiled modules are what the runs load).
rm -rf "$SITE/bin" "$SITE/pip" "$SITE"/pip-*.dist-info
find "$SITE" -type d \( -name __pycache__ -o -name tests \) -prune -exec rm -rf {} +
find "$SITE" -mindepth 2 -maxdepth 2 -type d -name include -prune -exec rm -rf {} +
find "$SITE" -type f \( -name '*.pyx' -o -name '*.pxd' -o -name '*.pxi' -o -name '*.a' \) -delete
find "$PYLIB" -type d -name __pycache__ -prune -exec rm -rf {} +

# 5. The check: no library the staged files load points at the build machine (an absolute path outside the system:
#    it does not exist on the user's machine). The install names of the wheels from PyPI (`/DLC/...`, `bazel-out/...`)
#    are not build paths: they are listed as warnings, the way the wheels ship them.
if [ "$(uname -s)" = Darwin ]; then
  # A library whose install name is a path of the build (the cache of this build) is named relative to itself, and
  # signed again: an install name does not survive a copy, and the signature covers it.
  while IFS= read -r f; do
    id=$(otool -D "$f" | tail -n +2 | awk '{ print $1 }')
    case "$id" in
      /private/* | /opt/* | /usr/local/* | /Users/* | /home/* | /tmp/*)
        install_name_tool -id "@loader_path/$(basename "$f")" "$f"
        codesign --force --sign - "$f" >/dev/null 2>&1 ;;
    esac
  done < <(find "$STAGE" -type f -name '*.dylib')
  bad=""
  warn=""
  while IFS= read -r f; do
    if file "$f" | grep -q 'Mach-O'; then
      # `otool` prints a header line per architecture (not indented) and the dependencies indented: the tab selects them.
      # The install name of a library is its own id (`otool -D`), not a dependency: it is listed apart and skipped.
      own=$(otool -D "$f" | tail -n +2 | awk '{ print $1 }')
      deps=$(otool -L "$f" | awk '/^\t/ { print $1 }')
      while IFS= read -r dep; do
        case "$dep" in
          "" | "$own" | /usr/lib/* | /System/* | @loader_path/* | @rpath/* | @executable_path/*) ;;
          /opt/* | /usr/local/* | /Users/* | /home/* | /private/* | /tmp/*) bad="$bad\n  $f -> $dep" ;;
          *) warn="$warn\n  $f -> $dep" ;;
        esac
      done <<<"$deps"
    fi
  done < <(find "$STAGE" -type f \( -name '*.so' -o -name '*.dylib' -o -perm -u+x \))
  if [ -n "$warn" ]; then
    echo "warning: install names of the wheels, not build paths (they load as the wheel was built):$(printf '%b' "$warn" | sort -u)" >&2
  fi
  if [ -n "$bad" ]; then
    echo "error: the staged Python loads libraries from the build machine:$(printf '%b' "$bad" | sort -u)" >&2
    exit 1
  fi
fi

if [ "$(uname -s)" = Linux ]; then
  # Linux: each library a staged file loads must be in the stage or in the system's folders. `ldd` names a library it
  # cannot find as "not found"; a path outside the stage and the system (a folder of the build machine) is not on the
  # user's machine. The wheels bundle their own libraries (`*.libs` folders, relative RPATH): those are in the stage.
  bad=""
  while IFS= read -r f; do
    while IFS= read -r line; do
      case "$line" in
        *"=> not found"*)
          # a wheel's own libraries (the `*.libs` folders) are loaded through the RUNPATH of the object that needs them:
          # `ldd` of a single file may not find them, so the name is looked for in the stage itself
          name=${line%%=>*}; name=${name//[[:space:]]/}
          [ -n "$(find "$STAGE" -name "$name" -print -quit)" ] || bad="$bad\n  $f: $name" ;;
        *"=> "*)
          dep=${line#*=> }
          dep=${dep%% (*}
          case "$dep" in
            "$STAGE"/* | /lib/* | /lib64/* | /usr/lib/* | /usr/lib64/*) ;;
            *) bad="$bad\n  $f -> $dep" ;;
          esac ;;
      esac
    done < <(ldd "$f" 2>/dev/null)
  done < <(find "$STAGE" -type f \( -name '*.so' -o -name '*.so.*' -o -perm -u+x \))
  if [ -n "$bad" ]; then
    echo "error: the staged Python loads libraries the user's system may not have:$(printf '%b' "$bad" | sort -u)" >&2
    exit 1
  fi
fi

echo "staged in $STAGE:"
echo "  interpreter: $("$STAGE_PY" -I -c 'import sys; print(sys.version.split()[0])')"
echo "  models q:      $(find "$SITE/mal_core/round_models" -name '*.json' | wc -l | tr -d ' ') files, $(du -sk "$SITE/mal_core/round_models" | awk '{ print $1 }') kB"
echo "  site-packages: $(du -sk "$SITE" | awk '{ printf "%.1f MB", $1 / 1024 }')"
echo "  whole stage:   $(du -sk "$STAGE" | awk '{ printf "%.1f MB", $1 / 1024 }')"
