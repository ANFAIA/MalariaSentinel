# Pruebas del driver de interfaz (`real_ui.py`)

Verifican que cada operación de `UiDriver` lee y escribe correctamente el DOM del contrato
(`mal-ui/docs/ui-contract.md`, §4). No son escenarios del plan: usan una página-fixture estática
(`../fixtures/contract_page/index.html`, HTML + JS sin dependencias, con un autómata de estados) cargada en la app
mínima del spike F-1 (el driver navega a la página por `file://` tras arrancar la app; en la app real
`MAL_UI_START_URL` queda sin definir).

Solo corren en el contenedor Linux (tauri-driver + WebKitWebDriver + Xvfb).

## Ejecutar (desde la raíz del worktree)

```bash
# 1. Imagen y motor: ver docs/plans/in-process/abm-en-directo-f-1-spike.md (la imagen malariasentinel-ui:spike debe existir)
# 2. Compila la app mínima (build fuera del árbol) y lanza las pruebas bajo Xvfb:
mal-ui/docker/run.sh /work/mal-ui/tests/live/driver_checks/run-checks.sh
```

Argumentos extra de pytest se pasan al final, p. ej. `... run-checks.sh -k observe`. Duración: ~1 min (la primera vez
añade la compilación de la app mínima, ~1 min 10 s). Variable usada: `MINIMAL_APP_BIN` (la fija `run-checks.sh`).

## Cableado en los escenarios

`real_drivers.composite_sut()` usa el `UiDriver` real solo si `real_ui.available()` (variable `MAL_UI_APP_BIN` definida,
`selenium` importable y `tauri-driver` en el PATH); si no, el SUT vacío, de modo que `red_check.py` en el Mac no cambia.
Dentro del contenedor, con `MAL_UI_APP_BIN=<binario de la app real>`, los escenarios `[UI]` usan el driver real y las
operaciones que el DOM de F1 no ofrece siguen siendo `NotImplementedError: empty SUT`.
