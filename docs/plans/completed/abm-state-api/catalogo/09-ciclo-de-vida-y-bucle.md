# 09 — Ciclo de vida del motor y bucle de días

Fuente: informe de un subagente Haiku (solo lectura, nada ejecutado), transcrito por el asistente principal. Rutas relativas a `mal-core/src/mal_core/abm/`.
**Verificado por el asistente:** no hay pybind11/nanobind ni `POSITION_INDEPENDENT_CODE` en los CMake; `main.cpp` tiene 6 `std::exit`; `micro_rng_` solo se siembra (`engine.cpp:297`) y no se lee. El resto es del agente, sin verificar.
**No leído por el agente:** cascada interna (`mosquito_submodel.cpp` desde la línea 1062), `swarm_night_pass`, `male_swarm_flight_pass`, cuerpo de `transmission.cpp`, `coordinator.cpp`, `pool_cohort_bank.cpp`, `cmake/CompilerWarnings.cmake`.

## 1. Arranque a fin

- `main()` (`main.cpp:343`). `load_config()` se ejecuta **antes** de parsear la CLI (`main.cpp:398, 443`). Singleton `static const` (`config.cc:1209-1210`), una vez por proceso, desde `MAL_MODEL_CONSTANTS` (`config.cc:1183`) o rutas relativas.
- Después: parseo (`:814`), escenario (`:859-891`), sitios de enjambre (`:902-940`), fecha de inicio (`:946-956`), `ClimateEngine` compartido (`:961-966`), config de transmisión (`:1001-1034`).
- Rollouts en paralelo: `#pragma omp parallel for` (`:1094`). Por rollout: `Prng rng(seed + i)` (`:1098`), `clone_for_thread()` del clima (`:1102`), `Engine` construido dentro de `omp critical` porque netCDF no es thread-safe (`:1109-1122`), y bucle de días `for d < days { engine.step(); observadores }` (`:1276`).
- Propiedad: `Engine` posee `ClimateEngine` (shared), `CoordinatorModel`, `MosquitoSubmodel` (SoA y `bite_ledger_`), `PoolRuntime` (`PoolWorld`, `PoolCohortBank`), `TransmissionModel`, `HostLandscape`, `WindField`. El `Prng` del rollout es local y no se guarda.
- Construcción (`engine.cpp:154-306`): coordinador, calentamiento opcional, paisaje de anfitriones, `PoolRuntime`, siembra, submodelo, viento, transmisión, semilla de enjambres, individuos y cascada.

## 2. Orden de fases del día y puntos de pausa

`Engine::step()` (`engine.cpp:382-443`):
1. `set_climate_day`; 2. `update_habitat_day` (avanza z con la lluvia); 3. `pools_->begin_day` (la primera vez siembra inmaduros, `pool_runtime.cpp:170-173`); 4. viento; 5. `sub_->advance_day` (`mosquito_submodel.cpp:334-509`): contador de día y reset de `target_pool_id`, banco acuático (lluvia, desecación, desarrollo, emergencia), `trim_soa`/emergencia, posiciones, machos pendientes, `bite_ledger_.reset_day()` (`:385`), bucle de hembras, cascada de alimentación, dispersión, vuelo de machos y enjambres, mortalidad, llegadas, estadísticas; 6. transmisión (solo si activa); 7. `pools_->end_day` (en el código va **antes** de la transmisión); 8. guardas de población (lanzan excepción **después** de mutar, sin deshacer); 9. avance de fecha (`:441-442`).

**Pausa segura:** solo entre dos `step()`. Dentro de `step()` el estado queda a medias (SoA reordenado por `swap_with_last`, banco a medias).
**Sin rollback:** si `step()` lanza, el estado queda mutado y la fecha sin avanzar; reintentar repetiría el mismo `day_index` (inferencia).

Lecturas tras `step()`:
- `last_day_stats()` → día completado (base 0). Antes del primer `step()` es `DailyStats{}` con ceros, **indistinguible** de un día real.
- `bite_ledger()` → picaduras del día completado; se resetea al inicio del siguiente `advance_day`.
- `pools()->day()` y `coord_->z()` → día completado.
- **Trampa:** `snapshot()` usa `day_index = current_date_ - start_date_` (`engine.cpp:465`): tras `step()` es el número de días completados (índice del día **siguiente**), mientras `last_day_stats().day` es base 0 del completado. Los nombres de fichero de `main` usan `d+1`. Hay que fijar una convención única en la API.
- Datos solo del día: `bite_ledger`, `target_pool_id`, `swarm_presence_today_`, `mating_events_today_`, contadores diarios de transmisión, `forcing_` (punteros crudos válidos hasta el siguiente `begin_day`).

## 3. Reproducibilidad y Prng

- Semilla de rollout `seed + i`. En el motor: `coord_seed`, `sub_seed`, `trans_seed`, `micro_seed` se derivan con `peek[0]` y consumo (`engine.cpp:348-350, 273-274, 295-296`).
- Subflujos: coordinador (solo construcción, inferido), submodelo `rng_` (sexo, emergencia, viento, búsqueda de charca y puesta, tamaño de lote, mortalidad), pools (`derive_substream_seed`), cascada y machos por agente (`stream_of(si, fase)`, derivado de `micro_seed`, `uid` y día), enjambres (`agent_stream`), transmisión (`rng_`, `transmission.cpp:68`).
- `micro_rng_` está sembrado y **no se usa** (flujo muerto).
- Los accesores `const` de `Engine` no consumen aleatorios. Accesores que **pueden** alterar el flujo: `transmission_mutable()` (`engine.hpp:130`), `Coordinator::rng()` no-const (`coordinator.hpp:69`); `soa_mutable()` y `bite_ledger_mutable()` no dibujan pero permiten mutar.
- **Dependencia del orden en el SoA:** el flujo del submodelo depende de la posición del agente (`swap_with_last`, `:144-170`; mortalidad recorre de atrás adelante, `:1663-1700`). Cualquier API que reordene o reconstruya agentes rompe la reproducibilidad byte a byte. Relevante para S4, S8, S9 y S22.

## 4. Estado global y efectos laterales

- `load_config()` singleton: la primera llamada gana; los `config_overrides` de escenario existen solo vía entorno al arrancar (`harness.py:321-340`).
- `thread_local TransmissionDebugStats g_tdbg` (`mosquito_submodel.cpp:73`) y `getenv("MAL_ABM_TRANSMISSION_DEBUG")` (`:76`; `transmission.cpp:201`); `thread_local` en `swarm_site_field.cpp:94`; mutex global de netCDF (`pool_artifact_reader.cpp:63`); `GDALAllRegister` estático; `omp_set_num_threads` y `omp_set_max_active_levels(2)` globales (`main.cpp:1086, 1093`).
- Entorno y ficheros fuera de la CLI: `MAL_PAAIJMANS_NIGHTS` (`seeding.cpp:407`), `MAL_ROUND_MODEL_DIR` (`main.cpp:1138`), `MAL_MODEL_CONSTANTS`.
- Salidas fuera del `Engine`: `std::cout`/`stderr` dispersos (engine, coordinator, climate, pool_runtime, viz_tx, env_reader, submodelo), y escrituras de sidecar, COG, manifiestos, métricas, GIF, Parquet, logs.
- `std::exit(EXIT_FAILURE)` ×6 en `main.cpp` (`:1120, 1147, 1283, 1349, 1460, 1510`), alguno dentro de `omp critical`. Un binding debe usar excepciones. El código de biblioteca ya lanza excepciones.

## 5. Build y librerías

- C++20. Dependencias: Eigen3, GDAL, netCDF, CLI11, nlohmann_json, OpenMP, Arrow, Parquet, GTest.
- `mal_abm_fast_core` es una **estática** con el `Engine` completo (sin `main.cpp`); `mal_abm_fast` (binario) la enlaza; hay librerías estáticas de charcas (`mal_pool_geo`, `mal_pool_aquatic`, `mal_pool_female`) con enlace cíclico permitido.
- **No hay** pybind11/nanobind, ni destino `MODULE`/`SHARED`, ni `POSITION_INDEPENDENT_CODE` (verificado).
- Para enlazar en un `.so` hará falta `-fPIC` y probar que el ciclo entre estáticas enlaza limpio (no verificado). Los tests C++ enlazan `mal_abm_fast_core`.

## 6. Cómo lo lanza hoy Python

- `wrapper.py`: `CppAbmWrapper._resolve_binary` busca el binario en `bin/` o `build/src/`; `run(**flags)` hace `subprocess.run([binary, "run", --flag valor ...])` (`:94-124`). `run_abm_from_manifest` resuelve la entrada desde `data/<aoi>/manifest.json`.
- `harness.py`: llama a `run_abm_from_manifest` (`:389`) y después lee `*_cohort.json`, `*_debug.jsonl`, `*_run_manifest.json`, `*_day*.tif`, `*_pool_metrics.json`. Fija constantes copiando `model_constants.yaml` y exportando `MAL_MODEL_CONSTANTS` (`:321-340, 588-596, 1067-1091`) y modifica temporalmente `manifest.json` y el JSON del escenario.
- Consecuencia: **cada ejecución es un proceso nuevo**; el harness no tiene acceso en proceso al motor.

## 7. Dudas abiertas

1. Comentarios desactualizados (cabecera de `mosquito_submodel.cpp:4-13`, ayuda de `main.cpp:364-381`, cabecera de `engine.hpp:9-12`): usar el código como fuente.
2. `night_state_` (`mosquito_submodel.hpp:333`) y los 12 subpasos nocturnos de `multirate_scheduler.hpp` parecen código muerto (no verificado al 100 %).
3. ¿Consume `transmission` aleatorios en orden fijo? Cuerpo sin leer.
4. Orden de los sorteos dentro de la noche (cascada, enjambres, machos): sin leer.
5. Comportamiento tras una excepción en `step()`: decisión de API pendiente (¿estado "roto", rollback, o prohibir continuar?).
6. Convención de índice de día entre `snapshot()` y `last_day_stats()` (§2).
7. Enlace limpio de `mal_abm_fast_core` en un `.so`.
