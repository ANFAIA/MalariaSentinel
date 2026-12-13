#!/bin/sh
# Uso (desde el Mac): mal-ui/docker/run.sh <build-engine.sh|spike/minimal-app/run-test.sh|bash>
# Monta el worktree en /work y las builds en ~/.cache/malariasentinel-ui/<worktree>/ (D1=b).
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
NAME=$(basename "$ROOT")
CACHE="$HOME/.cache/malariasentinel-ui/$NAME"
mkdir -p "$CACHE/cargo-target" "$CACHE/cmake-build" "$CACHE/cargo-registry"
exec docker run --rm --platform linux/arm64 \
  -v "$ROOT":/work \
  -v "$CACHE/cargo-target":/cache/cargo-target \
  -v "$CACHE/cmake-build":/cache/cmake-build \
  -v "$CACHE/cargo-registry":/cache/cargo-registry \
  -e CARGO_TARGET_DIR=/cache/cargo-target -e CMAKE_BUILD_DIR=/cache/cmake-build \
  -e CARGO_HOME=/opt/cargo \
  malariasentinel-ui:spike "$@"
