#!/bin/bash
# Dentro del contenedor: ejecuta los escenarios [UI] (y los demas) contra la app real con tauri-driver bajo Xvfb.
# Uso: docker/run.sh /work/mal-ui/docker/run-scenarios.sh [argumentos de pytest, p. ej. -k "L3 or L7" o node ids]
#
# El directorio de trabajo del proceso (y por tanto de la app y del motor) es propio de cada contenedor: el motor
# escribe runs/abm/swarm_sites.json relativo a su cwd, y los contenedores paralelos comparten /work.
set -eu
LIVE=/work/mal-ui/tests/live
export MAL_UI_APP_BIN="$CARGO_TARGET_DIR/release/mal-ui"
export UV_NO_SYNC=1 MAL_MODEL_CONSTANTS=/work/mal-core/config/model_constants.yaml
Xvfb :99 -screen 0 1280x1024x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &
export DISPLAY=:99
for _ in $(seq 1 50); do [ -e /tmp/.X11-unix/X99 ] && break; sleep 0.1; done
# sin ruta de tests ni node id: se colecta el directorio de los escenarios
case " $* " in
  *"::"*|*".py"*) ARGS=("$@") ;;
  *) ARGS=("$@" "$LIVE") ;;
esac
WD=$(mktemp -d /tmp/scenarios-wd.XXXXXX)
cd "$WD"
set +e
dbus-run-session -- pytest -v -p no:cacheprovider --confcutdir="$LIVE" "${ARGS[@]}"
RC=$?
rm -rf "$WD"
exit $RC
