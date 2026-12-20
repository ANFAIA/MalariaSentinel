#!/bin/bash
# Dentro del contenedor: graba escenarios [UI]/[host] (plugin scenario_recorder + CLI record_scenarios.py) contra la app real.
# Como run-scenarios.sh (Xvfb, dbus, binario de la app), pero ejecuta tools/record_scenarios.py, que escribe el informe
# y las grabaciones en --out. Sin --out, escribe en mal-ui/scenarios (el repo montado en /work).
#
# Uso (desde el Mac): mal-ui/docker/run.sh /work/mal-ui/docker/record-scenarios.sh --ids L3,L14 [--out /work/<dir>]
#   Para grabar en paralelo, un contenedor por lote con su propio --out; luego se funden (ver el plan, seccion 10).
set -eu
export MAL_UI_APP_BIN="$CARGO_TARGET_DIR/release/mal-ui"
export UV_NO_SYNC=1 MAL_MODEL_CONSTANTS=/work/mal-core/config/model_constants.yaml
Xvfb :99 -screen 0 1280x1024x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &
export DISPLAY=:99
for _ in $(seq 1 50); do [ -e /tmp/.X11-unix/X99 ] && break; sleep 0.1; done
set +e
dbus-run-session -- python3 /work/mal-ui/tools/record_scenarios.py "$@"
exit $?
