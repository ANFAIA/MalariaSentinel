#!/bin/bash
# Dentro del contenedor: compila la app minima (target fuera del arbol) y lanza el test bajo Xvfb.
set -eu
cd /work/mal-ui/spike/minimal-app/src-tauri
cargo build --release
export MINIMAL_APP_BIN="$CARGO_TARGET_DIR/release/minimal-app"
cd ..
# Xvfb a mano: xvfb-run se cuelga como PID 1 en el contenedor (espera una senal USR1 que no llega).
Xvfb :99 -screen 0 1280x1024x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &
export DISPLAY=:99
for _ in $(seq 1 50); do [ -e /tmp/.X11-unix/X99 ] && break; sleep 0.1; done
exec dbus-run-session -- pytest -v tests
