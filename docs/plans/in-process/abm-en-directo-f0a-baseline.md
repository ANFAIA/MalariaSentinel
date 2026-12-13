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
