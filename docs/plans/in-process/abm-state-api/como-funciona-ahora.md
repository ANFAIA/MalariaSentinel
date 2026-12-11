# Cómo funciona hoy el simulador ABM y su API de estado

Documento de referencia para quien no conoce los cambios recientes. Describe el código tal como está hoy en la rama `sim/abm-state-api` (commit `53a41af`, 2026-12-11). Todas las rutas son relativas a la raíz del repositorio `MalariaSentinel-api`. Las afirmaciones se han comprobado leyendo el código; donde no se ha podido comprobar, se dice en la sección final.

## 0. Glosario mínimo

- **ABM** (modelo basado en agentes): simulación en la que cada mosquito, persona o charca es un objeto que avanza día a día.
- **Línea de comandos (CLI)**: el programa `mal_abm_fast run ...`, que escribe ficheros de salida.
- **Binding** (`mal_abm_state`): módulo Python compilado con pybind11 que permite a Python construir un motor, avanzarlo día a día, leerlo y editarlo.
- **Handle**: objeto Python `Engine` que envuelve un motor vivo y su control (parar, continuar, editar). Está definido como `struct Handle` en `src/pybind_module.cpp`.
- **Gancho (hook, `RunHook`)**: interfaz que permite a quien llama a la CLI tomar el control del bucle de días y de las salidas.
- **Constantes**: valores de `model_constants.yaml`, cargados como configuración del proceso.
- **Cohorte** (en este código): grupo de formas acuáticas (huevos, larvas o pupas) dentro de una charca.
- **Sidecar**: fichero JSON que acompaña a cada raster de salida (GeoTIFF, "COG").
- **Escenario**: mundo pequeño y declarado en un JSON (pocos mosquitos, personas y charcas) con comprobaciones esperadas. No es el AOI real.
- **Gherkin**: formato de especificación "Dado / Cuando / Entonces" usado en las cabeceras de los tests de la API.
- **Arnés (harness)**: el conjunto de código que ejecuta los escenarios y recoge sus resultados.

---

## 1. La línea de comandos

Archivos: `mal-core/src/mal_core/abm/src/main.cpp`, `mal-core/src/mal_core/abm/src/run_cli.cpp` (unas 1.550 líneas) y `mal-core/src/mal_core/abm/include/mal_abm_fast/run_cli.hpp`.

**`main.cpp`** (10 líneas) llama a `mal_abm_fast::run_cli(argc, argv, nullptr)`. Captura `RunFailed` y devuelve su código de salida.

**`run_cli.hpp`** define dos cosas:

- `RunHook`: interfaz con un método `drive(engine, days, start, after_day, finish)`. Si se pasa un gancho, `run_cli` construye y configura el motor como siempre, pero entrega el bucle de días (`drive`) a quien lo llamó. `after_day(d)` escribe lo que la CLI escribe tras el día `d` (base 0). `finish()` escribe lo que escribe al final.
- `RunFailed { int code; }`: un fallo que la CLI convierte en código de salida; con gancho se lanza como excepción en lugar de terminar el proceso.

**`run_cli.cpp`** (función `mal_abm_fast::run_cli`, línea 350):

1. Parsea los argumentos con CLI11 (`--aoi`, `--env`, `--days`, `--seed`, `--output`, `--gif`, `--debug`, etc.).
2. Carga el AOI, el entorno (NetCDF), los anfitriones, el viento, el escenario y las salidas solicitadas.
3. Construye un `Engine` por rollout. Sin gancho, los rollouts corren en paralelo con OpenMP (`#pragma omp parallel for`). Con gancho solo se admite uno (`n_rollouts != 1` es error).
4. Define dos lambdas que contienen todo lo que se escribe:
   - `after_day(d)`: tras cada día escribe, según los flags pedidos, el registro de depuración (`--debug`), las estadísticas por día (para el registro de cohortes), los fotogramas del GIF (`--gif`, también el GIF de transmisión si hay transmisión), las instantáneas cada N días (`--snapshot-every`, `--transmission-snapshot-every`) y el registro de depuración de transmisión (`--emit-transmission-log` y su registro `_debug.jsonl`).
   - `finish_rollout()`: al final cierra los GIF, escribe el registro de cohortes (`--emit-cohort-log`), el registro de transmisión (`--emit-transmission-log`), cierra el Parquet de depuración, y escribe la instantánea final.
5. Si hay gancho: llama a `hook->drive(engine, days, start_date, after_day, finish_rollout)` y devuelve. Si no hay gancho: ejecuta el bucle `engine.step(); after_day(d);` para los días, y después `finish_rollout()`.

**Salidas por día** (solo si se piden con su flag):

- `<stem>_dayNNN.tif` + sidecar JSON cada `--snapshot-every` días (estado de los mosquitos en raster).
- Raster de transmisión cada `--transmission-snapshot-every` días.
- Fotogramas GIF cada `--gif-every` días; con transmisión se genera además un GIF de transmisión (sin flag propio).
- Parquet de depuración por día si se pasa `--debug`.
- Registro `_debug.jsonl` de transmisión si la transmisión está activa.

**Salidas al final** (por rollout; con un solo rollout los nombres son los que se pasan):

- Instantánea final del estado: el fichero de `--output` (raster de 2 bandas) con su sidecar JSON.
- `<stem>_pool_metrics.json` si hay charcas.
- `<stem>_run_manifest.json` (modo, modelo, versión de la cascada, semillas, contadores de rondas).
- `<stem>_rounds_reference.jsonl` solo con `--debug`.
- Raster final de transmisión si la transmisión está activa.
- Registro de cohortes JSON (`--emit-cohort-log`) y registro de transmisión (`--emit-transmission-log`), si se pidieron.
- Cierre de los GIF y del Parquet de depuración.

Por la salida estándar la CLI imprime líneas `abm_run: ...` (rollout, AOI, año, semilla, fichero escrito).

---

## 2. El binding Python `mal_abm_state`

Archivo: `mal-core/src/mal_core/abm/src/pybind_module.cpp` (unas 1.470 líneas). Se compila solo si se encuentra pybind11 (`mal-core/src/mal_core/abm/src/CMakeLists.txt`, líneas 103-107), y se define con dos rutas de ficheros de constantes (ver más abajo).

### 2.1 El Handle

El `Handle` (línea 92) es el objeto `Engine` de Python. Contiene:

- el motor (`engine`), la fecha de inicio, el número máximo de días y los hilos;
- la configuración propia de este motor (`cfg`), las ediciones de constantes pendientes (`cfg_dirty`), el registro de ediciones (`log`) y las sobrescrituras de lluvia (`overrides`);
- el estado de ejecución: `running`, `stop_req`, `broken` (motor roto por un fallo), y un hilo de fondo (`worker`) con retención en un día (`hold_day`);
- si el motor viene de la CLI, el gancho (`cli`), `cli_after_day` y `cli_finish`.

### 2.2 Cómo se crea un motor

Hay dos fábricas, con propósitos distintos:

**`create_engine(spec)`** (línea 297). Recibe un diccionario Python. Construye el `Engine` directamente, sin pasar por `run_cli`:

- `bbox`, `slug`, `resolution_m`: el área;
- `seed`, `days`, `year`, `month`, `z_fixed`;
- `pools` (charcas con `x`, `y`, `area_m2`), `aquatic` (cohortes con `stage`, `count`, `pool`), `swarm_sites` (sitios de enjambre con `capacity`), `adults` (mosquitos con `x`/`y` o `lat`/`lon`, `sex`, `state`, `age_days`, `inseminated`, `swarm_site`), `people` (personas con `x`, `y`, `state`, `timer_days`);
- `env_path`, `hosts_path`, `transmission`, `immunity`, `mobility`, `population_limit`, `threads`.

Comprueba la capacidad de los sitios de enjambre (`CAPACITY_EXCEEDED`), fija el modo de heurística en `ORACLE` y no escribe salidas (ver `write_outputs`).

**`create_engine_cli(args)`** (línea 465). Recibe la lista de argumentos que se pasaría a la CLI. Lanza un hilo (`std::thread`) que ejecuta `run_cli(..., hook)` con un `CliHook`. El hilo construye el motor con exactamente el código de la CLI y, en lugar de correr los días, llama a `hook->drive(...)`. Ahí se queda bloqueado hasta que el `Handle` se cierra. El `Handle` toma el puntero al motor, `cli_after_day` y `cli_finish`. Si la construcción falla, lanza `ENGINE_FAILED`.

### 2.3 Avanzar los días

- `run_until(day)`: espera a que no haya un run en curso, rechaza si `day` ya pasó (`DAY_PASSED`), y avanza día a día hasta `min(day, max_days)`. Suelta el GIL de Python durante el cálculo. Si el motor falla, lo marca como roto (`ENGINE_BROKEN` en lecturas posteriores; `POPULATION_MAX` si se superó el máximo de población).
- `stop_in(n)`, `continue_run(until)`: parada programada y reanudación.
- `stop_now()`: pide parar; la parada solo se atiende al borde de día (`run_loop` comprueba `stop_req` antes de cada día).
- `launch(hold_day, until)`: avanza en un hilo de fondo y se detiene en `hold_day` hasta `release_hold()`. `wait_idle()` espera a que termine.
- `release_all()`: para todo y espera al hilo de fondo.

Cada día pasa por `step_locked()` (línea ~155): instala la configuración de este motor en la configuración global del proceso, refresca los campos de la fila de especie que se leen del YAML, aplica las constantes pendientes si `cfg_dirty` (ver 2.5), llama a `engine->step()` y, si el motor viene de la CLI, llama a `cli_after_day(día)`.

### 2.4 Lectura de estado

Todas las lecturas exigen que no haya un día en curso (`RUN_IN_PROGRESS`) y devuelven copias en listas y diccionarios de Python (las pruebas comprueban que lo leído es una copia):

- `read_mosquitos`, `read_people`, `read_bites(day)`, `read_pools`, `read_cohorts`, `read_swarms`, `read_stats`.
- `read_one(kind, id)`, `read_in_cells(kind, cells)` (filtro por celda; fuera del mapa, `OUT_OF_MAP`), `read_mark(kind)` (marca textual: motor roto o estadísticas sin días).
- Campos de mosquito: `id`, `sex`, `pos_x_m`, `pos_y_m`, `cell`, `gonotrophic_state` (estado del ciclo, en vocabulario público: `host_seeking`, `fed`, `resting`, etc.), `days_in_state`, `age_days`, `infection_state`, `inseminated`, `swarm_status`, `swarm_site_id`.
- Constantes: `read_constants()` devuelve cada constante con `path`, `value`, `type` y las marcas `unused` (no la lee nadie), `python_only` (la lee solo el Python), `identity_only` (solo entra en la huella del modelo), `construction_only` (solo se lee al construir) e `initial_condition` (solo cambia algo antes del primer día). Los motivos de rechazo están en `constantes-sin-efecto.md`.
- Forzamiento: `read_forcing(day, cell, "rain_mm")`.
- Vistas de consumo: `debug_view()` (escribe Parquet de depuración en un directorio temporal), `animation_frame()`, `read_density_grid()`, `legacy_consumers()`.
- `read_edit_log()`: registro de ediciones aceptadas.

### 2.5 Edición de entidades

`add_entity(kind, dict)`, `edit_entity(kind, id, changes)`, `remove_entity(kind, id)`. Los tipos (`kind`) son en castellano: `mosquito`, `persona`, `charca`, `cohorte`, `enjambre`. Las lecturas usan además `picadura` y `estadistica`. No existe edición de `constante` mediante `edit_entity` (`NOT_IMPLEMENTED`), y no se admite borrarla (`CONSTANT_NOT_DELETABLE`).

Reglas principales (todas son rechazos con código, no excepciones genéricas):

- `id` no se puede cambiar (`IMMUTABLE_FIELD`); el sexo y `inseminated` solo se fijan al crear.
- Campos derivados que no se escriben (`DERIVED_FIELD`): `cell`, `swarm_status` y `swarm_site_id` en mosquitos; `cell`, `home_x_m` y `home_y_m` en personas; `cell` y `occupancy` en enjambres. En personas, `home_cell` sí se acepta: significa "mover la persona", que se reinserta con un id nuevo.
- Las posiciones deben caer dentro del mapa (`OUT_OF_MAP`; borde oeste y norte incluidos, este y sur excluidos).
- Un macho cuyo sitio de enjambre se quita queda suelto.
- Cada edición aceptada se añade al registro (`log_edit`).

Las ediciones de entidades se aplican de inmediato sobre el motor parado (no hay cola). Como se rechazan mientras hay un día en curso, en la práctica son "entre días".

### 2.6 Edición de constantes

`change_constant(path, value)` (línea ~782):

1. Resuelve el alias `species.active.<clave>` a la especie por defecto.
2. Si la ruta no está en el YAML: `NOT_FOUND`.
3. **Solo lectura**, con `READ_ONLY`. El orden de las comprobaciones es: primero la tabla de motivos fijos (`constants_api_fixed.txt`); después las listas de `mal-core/src/mal_core/abm/src/`: `constants_unused.txt` (no la lee nadie), `constants_python_only.txt` (la lee solo el Python), `constants_identity.txt` (solo entra en la huella del modelo) y `constants_construction.txt` (solo se lee al construir, por ejemplo `ingest.cell_size_hint_m`); después las filas de especie no activas, las constantes de texto y las que dependen de la corrida (charcas dadas una a una, campo de enjambres no generado por la corrida, siembra inicial con el modelo de transmisión apagado, etc.). Cada lista se lee con su ruta fijada en compilación (`MAL_*_FILE`, en `src/CMakeLists.txt`). Lista completa y motivos: `constantes-sin-efecto.md`.
4. Si el tipo no coincide con el del YAML: `WRONG_TYPE`.
5. Reescribe la línea del YAML en memoria (conservando el comentario), lo vuelve a parsear (`WRONG_VALUE` si falla) y guarda el resultado en `cfg`.
6. Marca `cfg_dirty = true`. El cambio se aplica **al borde del siguiente día**: `step_locked` llama a `refresh_constants()`, que vuelve a derivar las estructuras que el motor copió al construirse: parámetros gonotróficos, cascada de percepción (`CascadeParams`), configuración de charcas, parámetros de transmisión (un subconjunto: betas y duraciones), duraciones de estados humanos y movilidad. La fila de especie se relee del YAML en cada día.

Otras operaciones de control:

- `override_forcing(day, cell, "rain_mm", value)`: solo lluvia, solo a partir de un día futuro (`DAY_UNAVAILABLE`), dentro del mapa (`OUT_OF_MAP`).

### 2.7 `write_outputs()`

`write_outputs()` llama a `cli_finish`, es decir, a la misma función `finish_rollout` de la CLI: escribe la instantánea final, el registro de cohortes, el registro de transmisión, el Parquet de depuración y el resto de ficheros finales (sección 1). Solo funciona en motores creados con `create_engine_cli`; para motores de `create_engine` responde `NOT_IMPLEMENTED`. Así, un motor de `create_engine` no puede producir ficheros de salida.

---

## 3. Cómo se relacionan la CLI y el binding

**Qué comparten**: cuando el motor se crea con `create_engine_cli`, la construcción completa del motor, la lectura de datos y todas las escrituras de ficheros son el mismo código de `run_cli.cpp`. Los ficheros que escribe la API son idénticos byte a byte a los de la CLI: lo comprueba la prueba `S0a` (escenario "el binding da las mismas salidas que la línea de comandos"; compara los SHA-256 de los ficheros de ambas ejecuciones, en `cli_outputs_vs_api` del driver de pruebas).

**Qué no comparten**:

- `create_engine` construye su propio `Engine` con un `SeedingConfig` de escenario, sin pasar por `run_cli`. No carga el campo de viento, ni el artefacto de clases de suelo de 100 m, ni el modelo de rondas, ni las opciones de depuración, y fuerza la heurística `ORACLE`. La CLI usa la del YAML salvo que se indique `--heuristic-mode`.
- El bucle de días: la CLI usa su propio `for` (`engine.step(); after_day(d)`); la API usa `step_locked`, que además instala la configuración del motor y refresca las constantes. Ambos caminos invocan las mismas lambdas `after_day` y `finish` definidas en `run_cli`, pero el bucle que las llama es distinto.
- Las ediciones (constantes, entidades, forzamiento) solo existen en la API.

**Hilos**:

- Con `create_engine_cli`, `run_cli` corre en un `std::thread` propio. Ese hilo construye el motor y después espera dentro de `drive()` hasta que el `Handle` se destruye (`CliHook::cv`). Los días los avanza el hilo de Python (`run_until`) o un hilo de fondo (`launch`). Por eso `run_cli` mantiene vivas sus variables locales (el GIF, los escritores) mientras dura el `drive`.
- `create_engine_cli` libera el GIL mientras arranca el hilo y espera a que el motor esté listo.
- Un mutex de proceso (`Handle::cfg_mutex()`) y la configuración global (`mutable_config_for_state_api()`) hacen que solo un motor calcule un día a la vez. Es una solución provisional, según los comentarios del código.
- Dentro de un día, el motor puede usar OpenMP (`set_flight_threads`).

---

## 4. El wrapper Python `mal-core/src/mal_core/abm/wrapper.py`

- **`CppAbmWrapper`**: localiza el binario (primero `bin/mal_abm_fast_<plataforma>`, luego `build/src/mal_abm_fast`) y convierte los argumentos con nombre en flags `--nombre valor`. `run(...)` ejecuta `mal_abm_fast run ...` como subproceso y devuelve `stdout`, `stderr` y `returncode`.
- **`run_abm_from_manifest(aoi, year, month, days, seed, ...)`** (línea 165): valida que el manifiesto del AOI esté completo (`validate_completeness`), resuelve desde el manifiesto las rutas del entorno, de los anfitriones, del viento, del artefacto de clases de suelo y del escenario (`scenario:<id>`), y los sitios de enjambre si existen. El fichero de salida se llama `<aoi>_abm_seed<NNNN>.tif`. Luego llama a `wrapper.run(...)`.
- **`via_api`** (por defecto `False`): si es `True`, `run` no ejecuta la CLI. Ejecuta `_run_through_state_api`, que lanza un **proceso Python hijo nuevo** (el binding enlaza su propio Arrow, incompatible con pyarrow en el mismo proceso, según el comentario del código). En ese hijo: añade `build/src` al `sys.path`, importa `mal_abm_state`, llama a `create_engine_cli(argv)` con los mismos argumentos, avanza los días, llama a `write_outputs()` y devuelve el mismo diccionario `{stdout, stderr, returncode}`.
- **`observe`**: lista de observables que el hijo registra durante la ejecución. Solo se implementa `"emergence"`: lee día a día las posiciones de los mosquitos nuevos y las escribe en `<salida>_api_observed.json`. Con `via_api=False`, o con un nombre distinto de `"emergence"`, `observe` se ignora sin aviso.

---

## 5. Los escenarios del harness

Archivos: `mal-core/src/mal_core/abm/tests/scenarios/` (JSON de cada escenario, `catalog.yaml`, `harness.py`), `test_scenarios.py`, `test_pool_scenarios.py`, `test_bite_scenarios.py`.

**Qué son.** Cada escenario es un JSON pequeño (`E00.json` ... `E42.json`, más `E-DF.json`) con agentes, personas, charcas y cohortes declarados a mano, y con expectativas. `catalog.yaml` describe para cada uno su propósito y lo que debe ocurrir. Algunos ejemplos de lo que comprueban:

- `E00`: una sola hembra sembrada; comprueba que el arnés coloca, cuenta y conserva lo sembrado antes de probar la biología.
- `E07`: una pupa cerca de una hembra; comprueba que el criadero vence al hospedador y que los adultos nacen en la posición de la charca.
- `E18` y `E19`: el mismo viento fuerte bloquea la aproximación y una brisa no la bloquea.
- `E20`–`E26`: charcas, competencia larvaria, pérdida de larvas por lluvia, humedad de charcas y salinidad (escenarios de charcas, `POOL_IDS`).
- `E27`: concentración de las picaduras con la movilidad diaria de las personas (informativo).
- `E28`: ajuste de la probabilidad de picar a animales frente a la fracción humana observada.
- `E-DF`: humo del ciclo con animales y sin personas; comprueba que aparecen huevos y larvas.
- `E40`–`E42`: competencia entre persona y enjambre, primera picadura o cópula, y cola de hembras sin inseminar.

**Datos.** No son datos reales de Accra. El AOI sintético `accra-synth-10x10` se genera con `mal-execution/scripts/make_synthetic_aoi.py`, a partir de la ventana de prueba `data/accra-coastal-test/` (o de `MAL_SYNTHETIC_SRC`), remuestreada a una malla de 10 × 10 celdas de 1 km en `runs/synthetic/accra-synth-10x10/`. El fixture de sesión de `test_scenarios.py` lo regenera. Escribe su propio `manifest.json`.

**Cómo se ejecutan.**

1. `run_scenario(id)` (o `run_pool_scenario(id)` para los de charcas, sesgos y enjambre) recorre las variantes de cada escenario.
2. Para cada variante, `_run_engine_once` escribe la copia del escenario en el AOI, `_declare` reescribe el manifiesto del AOI para declarar solo ese escenario (y el viento solo para E18/E19), y llama a `run_abm_from_manifest(..., via_api=(ROUTE == "api"))`. Al final restaura el fichero del escenario.
3. `_collect` lee los resultados: el registro de cohortes por día (adultos, vivos, nacimientos, muertes, cópulas, etc.), las bandas del raster de adultos, el registro de depuración de transmisión y, en los escenarios de charcas, `*_pool_metrics.json` y el Parquet de picaduras.
4. La ruta por defecto es la API (`MAL_SCENARIO_ROUTE` vale `api` si no se define). Con `MAL_SCENARIO_ROUTE=cli` el mismo escenario lo ejecuta el binario como subproceso.

**Qué observan los tests.**

- `test_scenarios.py` (22 funciones): fidelidad de la siembra (la identidad de conservación de adultos cada día, las pupas emergen, el raster y el registro de cohortes coinciden), fijación de la línea base de la cadena actual, objetivos marcados como fallo esperado (`xfail` estricto: cuando se cumplen, pasan a fallar y hay que promoverlos), y determinismo (misma semilla, mismos bytes; otra semilla, otros bytes).
- `test_pool_scenarios.py`: sin binario. Comprueba el esquema de los JSON, la expansión de generadores, los ficheros de constantes y las funciones de comprobación.
- `test_bite_scenarios.py`: parte sin binario y parte con binario (solo en darwin: sin el binario se omite).

En total, la recolección de los tres ficheros da 120 elementos.

**Por qué deben correr en serie.** El repositorio no lo declara: no hay marcador ni configuración que lo impida, y `pytest-xdist` está en las dependencias. Lo que sí hay en el código es estado compartido y mutable: todos los escenarios reescriben el mismo `manifest.json` y el mismo fichero de escenario del mismo AOI (`_declare`, `_run_engine_once`); el fixture de sesión regenera ese AOI; `_spec_constants` cambia la variable de entorno global `MAL_MODEL_CONSTANTS`; y `_RUNS` es una caché por proceso. Dos procesos a la vez se pisarían. Este es el motivo deducido del código, no una norma escrita.

---

## 6. Los tests de la API (`mal-core/tests/abm_state_api/`)

**Capas.** El diseño sigue un método ATDD (desarrollo guiado por pruebas de aceptación):

1. **Capa 1, escenarios de aceptación en Gherkin.** La especificación está en `docs/plans/in-process/abm-state-api/abm-state-api.md`, sección 6, y se copia como texto Gherkin en las cabeceras de los tests `test_01` a `test_06`. Cada test lleva un identificador (`S0a`, `S1`, ..., `S46`). Según la especificación, la capa 1 está congelada: no se cambia para que un test pase.
2. **Capa 2, DSL** (`abm_state_dsl.py`): funciones `given_*`, `when_*`, `then_*` con el vocabulario del dominio (`given_reference_field`, `when_change_constant`, `then_rejected`). No menciona ninguna tecnología.
3. **Capa 3, drivers** (`abm_state_drivers.py`): la clase `StateApi` define el contrato. `BindingStateApi` lo implementa sobre `mal_abm_state` (importado en el propio proceso de pytest desde `src/mal_core/abm/build/src`). `EmptyStateApi` lanza `NotImplementedError` en todo. `make_sut()` devuelve el primero si el módulo está compilado y el segundo si no.
4. **Binding**: el módulo compilado.

`conftest.py` define la fixture `w` (un `World` sobre `make_sut()`) y libera los motores al terminar cada test.

**Tests.** Hay 106 funciones de prueba en siete ficheros (`test_01` a `test_07`). Al recolectarlas hay 113 elementos, porque `test_07` tiene casos parametrizados.

**Subprocesos.** Hay dos usos:

- Leer Parquet (`_parquet_rows`) se hace en un proceso hijo con `python -I`, porque el binding enlaza su propio Arrow y no puede convivir con pyarrow (comentario del código).
- `cli_outputs_vs_api` compila la CLI con ninja, la ejecuta y ejecuta la API sobre la misma entrada, y compara los SHA-256 de los ficheros de salida. Es la base de `S0a`.

**`red_check.py`.** Ejecuta pytest sobre la carpeta con `-n 6` (paralelo) y lee el informe JUnit. Clasifica cada fallo:

- Fallo por `NotImplementedError` del SUT vacío: "rojo por la razón correcta".
- Fallo por aserción: se marca para revisar.
- Cualquier otra cosa: "razón equivocada".

Termina con código 0 solo si todos los identificadores de `green.txt` pasan, no hay nada inesperado y no hay razones equivocadas. Se ejecuta con `uv run python tests/abm_state_api/red_check.py`, desde `mal-core`.

**`green.txt`.** Lista de lo que debe pasar: la línea `extra` (todos los tests extra) y 102 identificadores `S...`. Las 11 líneas `PASSED ...` que contiene son informativas; `red_check` solo usa el identificador.

**Tests de efecto de constantes (`test_07_constants_take_effect.py`).** Tres funciones que comprueban que una constante editada cambia el estado de un motor en las partes que la copiaron al construirse:

- `test_extra_edited_constant_counts_from_the_next_day`: para 8 constantes (`larva.survival_s0`, `larva.capacity_per_m2`, `gonotrophic.egg_batch_mean`, `thermal.larva_development_scale`, `species.active.male_ratio`, `species.active.flight_speed_ms`, `transmission.beta_hv`, `mobility.out_radius_person_m`), corre dos motores con la misma semilla, edita uno a mitad de la ejecución y comprueba que el estado completo (`dump_state`) es distinto al del control. Son 8 casos.
- `test_extra_edited_duration_counts_for_whoever_enters_the_state`: cambia `transmission.human_infectious_days` y comprueba que la persona que entra después en el estado tiene la nueva duración.
- `test_extra_a_constant_read_only_at_construction_is_refused`: `ingest.cell_size_hint_m` (solo se lee al construir) se rechaza con `READ_ONLY` y su valor no cambia.

Estos tests solo cubren 8 constantes de las muchas del YAML. Ver la sección 9.

---

## 7. Los tests de C++ (ctest)

Se definen en `mal-core/src/mal_core/abm/tests/CMakeLists.txt`: 44 ejecutables de GoogleTest con `gtest_discover_tests`. Con `ctest -N` en `mal-core/src/mal_core/abm/build` aparecen 450 tests. Cubren, por ejemplo:

- configuración (`ConfigParser`, `ConfigBoundDefaults`, `ConfigPaso4`);
- la ejecución de referencia (`ConfigEngineGolden`): ejecuta el binario y comprueba que el raster de estado es idéntico bit a bit al golden;
- lectura de entorno y clima, generador de números aleatorios, incubación del parásito (EIP), submodelo del mosquito, ciclo gonotrófico, búsqueda de sitio de puesta (`GravidSearch`), rondas de anfitrión, estado humano, transmisión, salida de transmisión;
- charcas (registro, mundo, búsqueda, agua, desecación, competencia, salinidad), viento, enjambres (`SwarmSiteField`, `SwarmStimulus`, `MatingNight`, `MaleSearch`) y siembra por escenario (`ScenarioSeeding`).

**Lo que no cubren.** Ningún test de `tests/` referencia `run_cli`, `RunHook` ni `pybind_module`. La CLI y el binding solo se prueban de forma indirecta (golden, `S0a`, escenarios del harness). El módulo `mal_abm_state` no es un ejecutable de ctest.

---

## 8. Diagrama y tabla de dependencias

```
                         ┌────────── run_cli.cpp (CLI, un hilo) ──────────┐
main.cpp ──────────────► │ argv → datos → Engine → after_day / finish      │
  (hook = nulo)          │ sin gancho: bucle propio step() + after_day     │
                         └───────────────────────────▲─────────────────────┘
                                                     │ hook->drive(engine, after_day, finish)
create_engine_cli(args) ── hilo std::thread ─────────┘  (bloquea hasta cerrar el Handle)
        │
        ▼
  Handle (Python: Engine) ── run_until / launch ──► step_locked ──► engine.step() ──► after_day(día)
        │                      (configuración del motor + constantes pendientes)
        ├── lecturas (read_*) y ediciones (add/edit/remove_entity, change_constant, override_forcing)
        └── write_outputs() ──► finish()  (ficheros finales, igual que la CLI)

create_engine(spec dict) ──► Engine propio (sin run_cli, sin finish, ORACLE)

wrapper.run_abm_from_manifest()
   ├── via_api=False ──► subproceso: mal_abm_fast run ...
   └── via_api=True  ──► subproceso Python nuevo: create_engine_cli + run_until + write_outputs
                          └── observe "emergence" ──► <salida>_api_observed.json

harness (scenarios/harness.py) ── reescribe manifiesto y escenario del AOI sintético
   └── run_abm_from_manifest(via_api = MAL_SCENARIO_ROUTE != "cli") ──► _collect ──► tests
tests/abm_state_api ── capas 1-3 ──► BindingStateApi ──► mal_abm_state (in-process)
```

| Si cambias… | Afecta a | Qué lo comprueba |
|---|---|---|
| `src/run_cli.cpp` | CLI, `create_engine_cli`, `wrapper.run`, harness, golden | `ConfigEngineGolden`, `S0a` (`cli_outputs_vs_api`), tests de escenarios |
| `include/mal_abm_fast/run_cli.hpp` (`RunHook`) | `create_engine_cli`, `CliHook` | `S0a`, `S0b` (fallo del motor llega como error) |
| `src/pybind_module.cpp` | módulo `mal_abm_state`, `_run_through_state_api`, `make_sut` | toda `tests/abm_state_api`, `green.txt`, `test_07` |
| `src/config.cc`, `model_constants.yaml` | todo el motor y la configuración del proceso | ctest de configuración, `test_07`, `test_04` |
| `src/constants_*.txt` (cinco listas) | qué constantes se rechazan con `READ_ONLY` | `test_04`, `test_07` (tercer test) |
| `mal_core/abm/wrapper.py` | `run_abm_from_manifest`, `via_api`, `observe` | `test_abm_wrapper.py`, tests de escenarios |
| `scenarios/harness.py`, `*.json`, `catalog.yaml` | escenarios y su comprobación | `test_scenarios.py`, `test_pool_scenarios.py`, `test_bite_scenarios.py` |
| `abm_state_dsl.py`, `abm_state_drivers.py` | cómo se traduce la especificación | toda `tests/abm_state_api` |
| `green.txt` | qué debe pasar | `red_check.py` |
| `mal-execution/scripts/make_synthetic_aoi.py` | el AOI sintético de los escenarios | fixture de sesión de `test_scenarios.py` |

---

## 9. Limitaciones y cosas por resolver

1. **Las constantes no tienen un mecanismo de efecto verificado para todas.** `change_constant` acepta cualquier constante que no esté en las listas de rechazo. Su efecto depende de que `refresh_constants()` o `step_locked()` vuelvan a leerla. Esa lista de refresco es manual: una constante que el motor copie al construirse y que no esté en ella seguirá con el valor antiguo, sin error. `test_07` cubre 8 constantes. El generador `tools/gen_unused_constants.py` lista las que no tienen lector, pero ningún test comprueba que cada constante aceptada tenga efecto. Los propios comentarios del código hablan de solución "interim".
2. **Las listas de solo lectura se generan, pero con reglas a mano.** `tools/gen_unused_constants.py` las escribe desde el código (la lectura de C++ se detecta por palabras, y las excepciones están marcadas a mano en el propio generador). Una constante nueva que el generador no vea como leída se acepta aunque no tenga efecto: hay que regenerar las listas al tocar el motor.
3. **`create_engine` no es la CLI.** No carga viento, ni el artefacto de suelo, ni el modelo de rondas, ni las opciones de depuración, y fuerza `ORACLE`. No puede escribir ficheros de salida. Las pruebas de igualdad (`S0a`) solo comparan la ruta `create_engine_cli` con la CLI, no la ruta `create_engine`.
4. **La configuración es global del proceso.** `mutable_config_for_state_api()` lee el YAML una sola vez (variable `static`), y `pristine_config()` también. `MAL_MODEL_CONSTANTS` solo cuenta en la primera carga de cada proceso. El harness no sufre el problema, porque cada ejecución con `via_api` lanza un proceso hijo nuevo, pero es una trampa para quien use el binding en el mismo proceso con distintas constantes.
5. **Un solo motor a la vez.** El mutex de proceso y la configuración global impiden que dos motores avancen en paralelo en el mismo proceso. Está documentado como solución provisional.
6. **`observe` es casi un no-op.** Solo implementa `"emergence"`, y lo ignora sin aviso si no se usa `via_api`.
7. **Por qué correr en serie no está escrito.** Ver sección 5. Conviene documentarlo o forzarlo: `pytest-xdist` permite agrupar tests con `xdist_group` y `--dist loadgroup`, pero estos tests no lo usan.
8. **Posible condición de carrera en las pruebas de la API.** `_env_with_temperature` crea el fichero temporal `abm_state_api_env_<T>C.nc` con un nombre fijo, y el temporal intermedio `...tmp.nc` tiene el mismo nombre en todos los procesos. `red_check.py` usa `-n 6`. Dos workers que escriban la misma temperatura a la vez pueden corromper el fichero. No lo he reproducido.
9. **Fallo silencioso sin el módulo.** Si `mal_abm_state` no está compilado, `make_sut()` devuelve el SUT vacío y todos los tests fallan con `NotImplementedError`. `red_check` lo interpreta como "rojo correcto", aunque el problema sea la falta de compilación.
10. **Documentación desfasada.**
    - La cabecera de `test_scenarios.py` dice "E00..E18" y "19 scenarios"; `ALL_IDS` tiene 20 (`E00`..`E19`), y el catálogo tiene más (`E24`–`E42`, `E-DF`, sin `E23`).
    - La cabecera de `test_01_binding_and_run.py` dice que cada test "debe fallar con NotImplementedError", lo cual ya no es cierto con el binding compilado.
    - `mal-core/tests/abm_state_api/atdd_progress.md` es del 2026-12-10 (4 verdes, 104 rojos). `green.txt` tiene hoy 102 identificadores `S` más `extra`.
11. **Ediciones "al borde de día" de forma implícita.** Las entidades se editan en el acto sobre el motor parado, sin cola. Solo las constantes esperan al borde del día (`cfg_dirty`). El comportamiento es correcto, pero el nombre sugiere una cola que no existe.
12. **Las pruebas C++ no cubren el puente.** `run_cli`, `RunHook` y el módulo Python no tienen tests de ctest; su cobertura es indirecta.
13. **Escritura de salidas solo desde la CLI.** Un motor de `create_engine` no puede escribir su estado final. Si se quiere usar la API para producir ficheros sin pasar por la CLI, hay que implementarlo.
