#!/bin/bash
# Dentro del contenedor: cierra la ventana real con una simulacion en marcha y mira que no queden procesos de la app.
export MAL_UI_APP_BIN="$CARGO_TARGET_DIR/release/mal-ui" UV_NO_SYNC=1
Xvfb :99 -screen 0 1280x1024x24 >/dev/null 2>&1 &
export DISPLAY=:99; sleep 1
cd /work/mal-ui/tests/live
dbus-run-session -- python - <<'P'
import subprocess, time, real_ui
u = real_ui.UiDriver()
u.launch(dict(region="accra-coastal-test", year=2024, month=1, seed=20261117, days=30, threads=1, population_limit=0))
u.continue_(); u.wait_until_day_beyond(2)
print("before close:", subprocess.run(["pgrep", "-c", "-f", "release/mal-ui"], capture_output=True, text=True).stdout.strip())
t = time.monotonic(); u._quit_session(); 
for _ in range(100):
    if subprocess.run(["pgrep", "-f", "release/mal-ui"], capture_output=True).returncode: break
    time.sleep(0.1)
print("seconds until no app process:", round(time.monotonic() - t, 2))
print("alive:", subprocess.run(["pgrep", "-fa", "release/mal-ui"], capture_output=True, text=True).stdout.strip() or "none")
u.close()
P
