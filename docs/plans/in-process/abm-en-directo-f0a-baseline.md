# F0a: línea base de `abm_state_api` (antes de tocar el motor)

Plan: `docs/plans/in-process/abm-en-directo.md`, fase F0a. Rama `sim/handle-core`, partiendo de `sim/abm-state-api` (08ed668).

## Cómo se midió

- Módulo compilado desde cero en el worktree (`uv run --all-packages --group abm malariasim abm --compile`), directorio de build propio (`mal-core/src/mal_core/abm/build`).
- Sesión pytest solo del motor (sin torch): `.venv/bin/python -m pytest tests/abm_state_api -p no:cacheprovider -q -rA`, **en serie** (sin xdist), con S26 incluido.
- Dos ejecuciones seguidas, 2026-12-13, macOS arm64, 10 núcleos.

## Resultado

| Ejecución | Resultado | Tiempo |
|---|---|---|
| 1 | `332 passed, 7 warnings` | 60,9 s |
| 2 | `332 passed, 7 warnings` | 53,7 s |

- 0 fallos, 0 errores, 0 `xfail`, 0 `skip`, 0 `xpass`.
- Los 332 casos de pytest son los 102 escenarios vigentes de `green.txt` (cada uno con sus parametrizaciones, más los casos `extra`).
- Conjunto de casos que pasan: idéntico en las dos ejecuciones (332 identificadores).
- Inestables: ninguno observado. S26 (compara tiempos) pasó en serie las dos veces; el plan avisa de que bajo carga (xdist) es inestable, por eso la puerta se mide en serie.
- Los más lentos: `test_S39_forzamiento_editado` (15,9 s), `test_extra_salinity_default_counts_where_the_climate_has_no_salinity` (5,0 s).

## Puerta de F0a

Tras cada paso y al final: el mismo comando, en serie, debe dar `332 passed` y el mismo conjunto de identificadores.

## Resultado final de F0a (misma orden, en serie, módulo recompilado con `malariasim abm --compile`)

| Momento | Resultado | Conjunto de identificadores |
|---|---|---|
| Línea base (2 ejecuciones) | `332 passed` (60,9 s y 53,7 s) | referencia |
| Tras el paso 1 (Handle y control) | `332 passed` | idéntico |
| Tras el paso 2 (lecturas) | `332 passed` | idéntico |
| Tras el paso 3 (constantes y forzamientos) | `332 passed` | idéntico |
| Tras el paso 4 (entidades) | `332 passed` | idéntico |
| Final (compilación desde `--compile`) | `332 passed, 7 warnings in 54.73s` | idéntico (`diff` vacío) |

`py::` en `pybind_module.cpp`: 165 antes, 20 después; los helpers de conversión (`pybind_json.hpp`) tienen 36. En el resto de `src/` e `include/` no queda ninguna referencia a pybind11 salvo comentarios y el `CMakeLists.txt` que construye el módulo.

Fuera de la puerta: las suites `mal-core/tests/abm_unico`, `mal-core/src/mal_core/abm/tests/*.py` y `tests/test_q_package.py` exigen `runs/synthetic/accra-synth-10x10` (gitignored, se construye con `make_synthetic_aoi.py` desde `accra-coastal-test`); no se pueden ejecutar en un worktree nuevo, ni antes ni después del cambio.
