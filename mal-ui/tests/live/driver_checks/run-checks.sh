#!/bin/bash
# Dentro del contenedor: compila la app minima del spike (target fuera del arbol) y lanza las pruebas del driver
# de interfaz contra la pagina-fixture del contrato, bajo Xvfb.
set -eu
cd /work/mal-ui/spike/minimal-app/src-tauri
cargo build --release
export MINIMAL_APP_BIN="$CARGO_TARGET_DIR/release/minimal-app"
Xvfb :99 -screen 0 1280x1024x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &
export DISPLAY=:99
for _ in $(seq 1 50); do [ -e /tmp/.X11-unix/X99 ] && break; sleep 0.1; done
cd /work/mal-ui/tests/live/driver_checks
exec dbus-run-session -- pytest -v -p no:cacheprovider --confcutdir=. "$@" .
