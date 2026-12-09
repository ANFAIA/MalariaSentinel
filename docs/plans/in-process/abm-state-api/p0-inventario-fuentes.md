# P0 — Inventario de fuentes actuales (borrador)

Base: `main` a3881af. Rutas relativas a `mal-core/src/mal_core/abm/`. Solo lectura de código; nada ejecutado.

## 1. Hallazgos que cambian el plan

1. **La frontera de día ya existe y es limpia.** `Engine::step()` (`src/engine.cpp:382`) avanza un día completo y devuelve; el bucle de días está en `src/main.cpp:1276`. El paralelismo vive dentro de `sub_->advance_day()` (hilos de vuelo, `flight_threads`; `main.cpp:1092`), así que al volver `step()` no hay hilos de trabajo activos. Pausar entre dos llamadas a `step()` cumple "no parar a mitad de día". Falta confirmar que `advance_day` no deja trabajo asíncrono (por ahora no hay indicio de ello).
2. **Ya hay un patrón de observador.** Tras cada `step()`, `main.cpp:1276-1300` llama a cuatro consumidores con `const Engine&`: `TransmissionDebugLog::record_day`, `DebugParquetWriter::record_day`, `gif_viz->observe`, `gif_tx->observe`. Los tres escritores ya leen del mismo sitio (el motor), no de ficheros intermedios. La API de lectura es formalizar y ampliar ese acceso, no crear una vía nueva.
3. **Hay IDs estables para mosquitos, humanos y charcas.** Mosquito: `uid` ("stable for the agent's life", `mosquito_state.hpp:33`). Humano: `human_id = (cell_id << 32) | slot` (`human_state.hpp:49`). Charca: `target_pool_id` en el mosquito y bancos por charca en `PoolCohortBank`. El riesgo E08 (sin IDs de humano ni picaduras por persona) es de **exposición**, no de identidad. Ojo: el SoA se compacta al morir (`mosquito_submodel.cpp:173`), por lo que el **índice** no es estable; la API debe exponer `uid`, nunca el índice.
4. **Los datos están en struct-of-arrays columnar** (`MosquitoSoA`, `HumanSoA`): encaja con lecturas por bloque hacia Python (buffer/numpy) sin copiar objeto a objeto.
5. **Los escenarios no leen el motor.** `tests/scenarios/harness.py` ejecuta el binario como subproceso y lee ficheros (`*_cohort.json`, `*_transmission_debug.jsonl`, `*_run_manifest.json`, métricas de charcas, `*.observed.json`). Por eso no puede ver nada que esos ficheros no escriban. Es la causa raíz de los "datos que faltan" del análisis.

## 2. Mapa de consumidores y de dónde leen

| Consumidor | Dónde | Lee de | Formato de salida |
|---|---|---|---|
| GIF de población | `viz.cpp` (1171 l.) | `engine.submodel().agents()`, `climate()`, `aoi()`, `coordinator()`, `host_landscape()`, `pools()` | GIF |
| GIF de transmisión | `viz_tx.cpp` (856 l.) | `agents()`, `bite_ledger()`, `transmission()`, `current_date()` | GIF |
| Parquet de depuración (`--debug`) | `debug_parquet_writer.cpp` | `agents()` (solo adultos), `human_population()`, picaduras, apareamientos | Parquet: agents, humans, bites, mating |
| Log de transmisión | `transmission_debug_log.cpp` | `transmission()->last_day_stats()`, `bite_ledger()` | `*_transmission_debug.jsonl` |
| Estadísticas diarias | `main.cpp` (cohort log) | `engine.last_day_stats()` | `*_cohort.json` |
| Estado en COG | `Engine::snapshot` | rejilla de adultos del coordinador | COG + sidecar JSON, `*_aquatic.json` |
| Métricas de charcas | `PoolRuntime::write_metrics` | `PoolRuntime` | `*_pool_metrics.json` |
| Manifiesto de ejecución | `Engine::write_run_manifest` | submodelo | `*_run_manifest.json` |
| Harness de escenarios | `tests/scenarios/harness.py` | **solo ficheros** de lo anterior | `*.observed.json`, informes |

## 3. Estado que existe y qué parte se expone hoy

| Entidad | Estructura | Campos | Expuesto hoy |
|---|---|---|---|
| Mosquito | `MosquitoSoA` | uid, row/col, pos_x/y, lon/lat, stage, sex, edad de etapa, estado gonotrófico, timer y ciclos, vector_state, progreso EIP, cascade_stage, target_pool_id, días de búsqueda, rumbo, swarm_site_id, inseminada, noches sin inseminar | Parquet: solo adultos (`stage == 1`) y un subconjunto de campos (no EIP, ciclos, timer, rumbo). Inmaduros: solo agregados. |
| Humano | `HumanSoA` | human_id, cell_id, home/cur x-y, state, timer, susceptible, male, indoor_mask | Parquet: solo E, I, R (los susceptibles se omiten). |
| Picadura | `BiteLedger` / `BiteEvent` | ver `bite_ledger.hpp` | Parquet de picaduras y jsonl (agregado por día). |
| Charca | `PoolRuntime`, `PoolCohortBank`, `IPoolWorld` | estado de agua diario, cohortes acuáticas por charca | Métricas agregadas y `aquatic.json`; no hay volcado por charca y día. |
| Swarm | `swarm_site_field` | sitios, capacidad K(s) | Solo `swarm_site_id` en el mosquito; los sitios no se vuelcan. |
| Clima / z | `ClimateEngine`, `CoordinatorModel` | temperatura, lluvia, salinidad, humedad z | Parcial vía GIF y COG. |
| Constantes | `config.hpp`, `model_constants.yaml` | parámetros del modelo | `config_dump.cpp` vuelca la configuración; no se pueden cambiar en ejecución. |

Lo que el análisis de escenarios echaba en falta cuadra con huecos de esta tabla: humanos susceptibles y picaduras por persona (E08), edad en el Parquet (E42, a verificar), campos gonotróficos y EIP (E12), sitios de swarm (E15/E16), inmaduros individuales y volumen de sangre (E04/E06; este último puede que ni exista como campo: a verificar).

## 4. Puntos de escritura (para P4, no ahora)

- Cambios de constantes: `load_config()` se llama desde dentro del motor (p. ej. `engine.cpp:399`); hay que ver si es un singleton inmutable.
- Añadir o quitar mosquitos: el SoA exige que los vectores mantengan la misma longitud y el prefijo `n_alive`; la compactación ya existe.
- Charcas y swarms: `PoolRuntime` y `swarm_site_field` se construyen desde el `ScenarioSpec`; editarlos en ejecución requiere ver sus índices de búsqueda (`pool_search_index`).
- Aplicar siempre en la frontera de día y registrar en el manifiesto.

## 5. Preguntas abiertas para cerrar P0

1. ¿`advance_day` es síncrono de principio a fin (sin trabajo diferido de otros hilos)? Comprobarlo leyendo `mosquito_submodel.cpp`.
2. ¿Es `load_config()` un singleton global? Condiciona P4 y también la pausa (leer constantes mientras está parado).
3. ¿Qué campos faltantes de los informes son datos que el motor **no calcula** (p. ej. volumen de sangre) frente a datos que calcula y no vuelca? Separarlos: lo primero es cambio de modelo, no de API.
4. Rollouts en paralelo (OpenMP, `main.cpp:1094`): una API de pausa es por `Engine`, no global. Decidir si el control se define por rollout.
5. Tamaño: volcar todos los inmaduros por día puede ser muy grande; la API debe ofrecer filtros y rangos desde el inicio.
6. Ejecutar `git grep` de los accesos a `agents()`/`soa()` fuera de los consumidores listados, para no dejar lecturas laterales.

## 6. Siguiente paso propuesto

Cerrar las preguntas 1–3 leyendo código (sin ejecutar), y con ello fijar la lista de entidades y campos de P1. Después, diseño de la interfaz `StateView` y de la parada (`pause_*`, `run_until`) como un bucle de días reutilizable que sustituya al de `main.cpp`.
