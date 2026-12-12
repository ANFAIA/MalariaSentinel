# Un único acceso al motor ABM: el Handle de `mal_abm_state`

* **Autor:** david-fm
* **Fecha:** 2026-12-11
* **Rama:** `sim/abm-state-api`
* **Estado:** ejecutado el 2026-12-12. Los escenarios permanentes (S2, S3, S3b, S4, S5, S5b, S6c, S7, S8, S8b, S9, S12a, S12b, S14) quedan como tests en `mal-core/tests/abm_unico/` (19 tests); los transitorios (S1, S6, S6b, S10, S11, S13a, S13b) se borraron con sus referencias. Cambios de la capa 1 durante la ejecución: sección 12.
* **Método:** EGM + ATDD. Los escenarios son la especificación; los ficheros a tocar salen de los tests en rojo, no de este documento.
* **Se apoya en:** `abm-state-api/como-funciona-ahora.md` y continúa `abm-state-api/abm-state-api.md`.

## 1. Contexto y objetivo

Hoy el motor tiene tres formas de acceso: el binario `mal_abm_fast` (CLI de C++), el binding `mal_abm_state` con `create_engine_cli` (mismo código que la CLI, con un gancho) y el binding con `create_engine` (motor propio y mínimo). Hay dos builds, un wrapper que decide entre subproceso e hijo Python (`via_api`), un gancho (`RunHook`, `CliHook`) con un hilo bloqueado en `drive()`, y un harness que por defecto ya pasa por `create_engine_cli`, pero **a través del wrapper y de un proceso hijo**: no puede parar el motor, leer estado ni editarlo durante la ejecución.

**Objetivo.** Un solo acceso: el **Handle** (objeto `Engine` del módulo `mal_abm_state`). «Un solo acceso» significa un solo módulo y una sola clase; el Handle tiene dos constructores (`create_engine_cli(argv)` para AOIs reales y `create_engine(spec)` para mundos pequeños de tests). Todos los consumidores lo usan:

* el wrapper Python único (`run_abm_from_manifest`), que sirve a `malariasim abm`, `validate-detections` y `validate-cases`, y a `runner.run_abm`;
* el harness de escenarios, **directo al Handle** y sin funciones intermedias;
* los tests de `tests/abm_state_api`.

**Qué se gana.**

1. Los escenarios pueden correr «hasta que se cumpla X» en lugar de N días fijos, leer estado intermedio y editarlo.
2. Un solo build y un solo camino de acceso.
3. Desaparecen el binario, `via_api`, `observe`, `MAL_SCENARIO_ROUTE`, el hijo Python, `RunHook`, `CliHook` y `main.cpp`; `run_cli.cpp` queda como biblioteca de construcción y escritura sin bucle.

**Qué se acepta perder** (decisiones del autor, sección 9): un fallo del C++ en una ejecución simple mata el proceso; el límite de tiempo es aproximado (se atiende al borde de día); los rollouts de un ensemble corren en procesos Python separados.

## 2. Hechos comprobados en el código

| Hecho | Dónde |
|---|---|
| `run_cli` es una sola función: parseo CLI11 (350-822), carga de datos (822-1102), lambda `run_rollout` (1102-1538) que contiene `after_day` (1282) y `finish_rollout` (1342-1503). | `mal-core/src/mal_core/abm/src/run_cli.cpp` |
| El gancho existe porque `run_cli` es dueña del bucle y de sus variables locales (GIF, escritores). Por eso `create_engine_cli` lanza un hilo bloqueado en `drive()`. | `run_cli.cpp:1505`, `pybind_module.cpp:492-527` |
| `--n-rollouts > 1` corre con OpenMP dentro de `run_cli`; con gancho solo se admite uno. La semilla del rollout `i` es `--seed + i`. | `run_cli.cpp:256, 1539-1548` |
| El wrapper ya construye el argv (`--nombre valor`) y lo entrega al binario o a `create_engine_cli`. | `wrapper.py:94-165` |
| `run_abm_from_manifest` lo llaman `abm` (`cli.py:350`), `validate_detections` (`cli.py:532`) y `validate_cases` (`cli.py:605`). `score` y `train` **no** lo llaman. | `cli.py` |
| `runner.run_abm` instancia `CppAbmWrapper` directamente. | `mal_core/abm/runner.py:8, 72` |
| El harness usa por defecto la ruta API (`MAL_SCENARIO_ROUTE=api`) vía `run_abm_from_manifest(..., via_api=True)`; los tests lo fijan (`test_scenarios.py:146`). | `harness.py:37, 406` |
| El módulo solo se construye si hay pybind11 y Python 3.12. `--compile` compila todos los targets pero solo copia el binario a `bin/mal_abm_fast_<plataforma>`. | `abm/src/CMakeLists.txt:103`, `compile.py:144-183` |
| El módulo enlaza su propio Arrow (Homebrew). `import mal_core.cli` carga pyarrow (comprobado con `uv run`, por una dependencia transitiva; no hay `import pyarrow` propio a nivel de módulo en `mal_core`). Importar a la vez el módulo y pyarrow funciona; el conflicto al **usar** Parquet en los dos lados **no está reproducido**. | prueba local; `wrapper.py` (comentario) |
| El harness importa `pyarrow.parquet` en tres sitios. | `harness.py:868, 956, 1022` |
| La configuración del motor es global del proceso: `mutable_config_for_state_api()` y `pristine_config()` leen el YAML una sola vez (`static`); `MAL_MODEL_CONSTANTS` solo cuenta en la primera carga. Hoy el hijo Python lo oculta. | `pybind_module.cpp:324-331`, `config.cc:1183`, `como-funciona-ahora.md` limitación 4 |
| `run_cli` nombra la salida de cada rollout con el **índice** (0, 1, …), no con la semilla, sobre un nombre que el wrapper ya acaba en `_seedNNNN` (semilla base); resulta `<aoi>_abm_seed0001_seed0000.tif`. El sidecar guarda `n_rollouts` y `rollout_index`. `training/dataset.py` lee la semilla y el día de esos nombres. | `run_cli.cpp:140-148`, `wrapper.py:263`, `training/dataset.py:145` |
| El árbol de trabajo tiene cambios sin confirmar de otra tarea (`pybind_module.cpp`, `constants_unused.txt`, `gen_unused_constants.py`, `abm_state_drivers.py`). | `git status` |

### 2.1 Usuarios del binario y de la CLI que hay que migrar o actualizar

**Código y scripts.** `tests/abm_state_api/abm_state_drivers.py:582-617` (driver de `S0a`: ejecuta el binario y llama a `_run_through_state_api`), ctest `ConfigEngineGolden` (4 `std::system`, `tests/CMakeLists.txt:12-19`), `tools/abm_regression.py:162`, `hetzner-run/lib/jobs.sh:59-72`, `hetzner-run/cloud-init.yaml:38`, `calibration/q_package/engine_io.py:205`, `calibration/mobility_2d/run_accra.py:56`, `config_dump` y `pools_dump` (`tools/gen_concepts_values.py:237`, `tools/check_no_constants.sh`, `test_pools_mirror.py`, `test_config_loader.py`).

**Tests Python que fijan el comando del binario o lo parchean.** `test_cli_gif.py`, `test_cli_abm_exit.py`, `test_abm_wrapper.py`, `test_scenario_manifest.py:164,203`, `test_abm_catalog_aoi.py:32,80`, `test_abm_runner.py`, `test_config_validation.py:429`, `test_q_package.py:22`.

**Documentación.** `mal-core/src/mal_core/abm/README.md:43-50,238-244`, `CONTRIBUTING.md:69`, `mal-core/README.md:14`, `hetzner-run/README.md:141-142`, `.dockerignore:19`, `scripts/cesga-run/run_abm.sh:86`, `docs/concepts/abm/odd-2010-malariasentinel.tex` (nombre del modelo, sin cambio de contenido), y **`AGENTS.md:234`** («calls C++ binary»), que es un archivo protegido: se edita solo con aprobación explícita del autor.

## 3. Escenarios de aceptación (capa 1)

Lenguaje de dominio. El motor es estocástico: cada ejecución fija la semilla en el «Dado», y se compara con una referencia generada con esa misma semilla.

**Definiciones usadas por todos los escenarios.**
* **Rollout:** una simulación completa con su propia semilla. **Ensemble:** varios rollouts con semillas consecutivas (semilla base, base+1, …). Los rollouts se numeran desde 1 en los mensajes.
* **Ejecuciones cortas a propósito:** todos los escenarios verifican el traspaso o una capacidad del acceso, no el modelo biológico. Usan el AOI sintético y pocos días; ninguno debe exigir una simulación larga ni de coste alto.
* **Entrada estándar:** el AOI sintético `accra-synth-10x10` (malla de 10 × 10 celdas de 1 km generada a partir de datos de la costa de Accra), el escenario E00 (una sola hembra sembrada), la semilla 1 y 10 días.
* **Tres entradas de referencia:** la estándar; una con charcas (escenario E20); y una con transmisión (un escenario del catálogo con transmisión, elegido en la fase 0 y anotado en la referencia).
* **Referencia congelada:** para cada una de las tres entradas (y, solo para S8, para un ensemble de tres rollouts del AOI sintético **sin escenario**, 30 días, llamado `ensemble3`, más una ejecución simple de 30 días por cada semilla 1, 2 y 3, llamadas `solo_seed1..3`; ver el registro de cambios), la lista de ficheros que escribe la CLI actual en su carpeta de salida y el contenido de cada uno, generados con la CLI vieja y guardados con el commit que los generó (sección 5). «Mismos ficheros» significa mismos nombres y mismo contenido, sin ficheros de más ni de menos.
* **Día N:** N días completados. Una edición hecha con el motor parado en el día N entra en el motor al **empezar el día N+1** (el sexto día simulado si se editó en el día 5); nunca altera el estado ya calculado.
* **Adultos vivos:** machos más hembras vivos. **Estado leído:** la lista de mosquitos con `id`, `sex`, `pos_x_m`, `pos_y_m`, `gonotrophic_state`, `age_days`, `infection_state` e `inseminated`; dos estados son iguales si todos esos campos son iguales.

**S1. Mismas salidas que la CLI vieja.**
*Dado* cada una de las tres entradas de referencia y su referencia congelada.
*Cuando* se ejecuta el ABM.
*Entonces* la carpeta de salida tiene los mismos ficheros que la referencia, y el código de salida es 0.

**S2. Determinismo.**
*Dado* la entrada estándar.
*Cuando* se ejecuta dos veces con la semilla 1, y una vez con la semilla 2.
*Entonces* las dos primeras ejecuciones dan los mismos ficheros y el mismo estado leído al final, y la de la semilla 2 da un estado leído final distinto.

**S3. Parar cuando se cumple una condición.**
*Dado* el escenario E07 (20 pupas en una charca y una hembra) con la semilla 1, y una ejecución normal de 10 días en la que se cuentan los adultos vivos cada día. Sea D* el primer día en que hay más adultos vivos que los sembrados (D* sale de esa ejecución, no se fija a mano).
*Cuando* se avanza día a día hasta que haya más adultos vivos que los sembrados, con un máximo de 10 días.
*Entonces* la ejecución se detiene en el día D*, y el estado leído en ese momento es igual al de la ejecución normal en el día D*.

**S3b. La condición nunca se cumple.**
*Dado* el escenario E00 con la semilla 1 (una sola hembra, sin pupas).
*Cuando* se avanza hasta que haya más adultos vivos que los sembrados, con un máximo de 5 días.
*Entonces* la acción informa de que la condición no se cumplió, se han completado exactamente 5 días, y el estado leído es igual al de una ejecución normal de 5 días.

**S4. Leer estado intermedio no altera el resultado.**
*Dado* la entrada estándar.
*Cuando* se lee el estado de los mosquitos en cada día.
*Entonces* los ficheros finales son los mismos que los de la ejecución sin lecturas.

**S5. Editar a mitad de ejecución.**
*Dado* el campo de referencia de los tests de la API (160 mosquitos, 10 personas, 2 charcas) con la semilla 7, dos motores idénticos A y B, ambos con 5 días completados.
*Cuando* se pone la constante `species.active.flight_speed_ms` de A en el doble de su valor, se lee el estado de A y de B, y se avanza A y B un día más (6 días completados).
*Entonces* el estado de A inmediatamente tras la edición es igual al de B; tras el sexto día el estado de A difiere del de B; y a los 10 días el estado de A también difiere del de B.

**S5b. Edición rechazada.**
*Dado* la entrada estándar con 5 días completados.
*Cuando* se intentan estas tres ediciones, cada una por separado:

| Intento | Respuesta esperada |
|---|---|
| `no.existe.constante` = 1 | rechazo `NOT_FOUND` |
| `ingest.cell_size_hint_m` = 1 (constante que solo se lee al construir) | rechazo `READ_ONLY` |
| `species.active.flight_speed_ms` = «rápido» (texto donde va un número) | rechazo `WRONG_TYPE` |

*Entonces* cada intento se rechaza con el código de la tabla y el estado leído no cambia.

**S6. `malariasim abm` usa el acceso único.**
*Dado* la entrada estándar con su manifiesto.
*Cuando* se ejecuta `malariasim abm` con esa entrada.
*Entonces* los ficheros son los de S1 y el código de salida es 0. (La ausencia del ejecutable se comprueba en S13a, no aquí.)
*Nota:* basta con una ejecución corta (la entrada estándar, 10 días). Este escenario comprueba el enlace entre el comando y el acceso único, no el modelo; no hace falta, ni conviene, lanzar una simulación extensa y costosa para darlo por válido.

**S6b. Las demás órdenes usan el mismo acceso.**
*Dado* el código de `malariasim validate-detections` y de `malariasim validate-cases`.
*Cuando* se lee la función de cada orden en `cli.py`.
*Entonces* llama a `run_abm_from_manifest` (la misma función que `abm`) y no nombra el binario ni `via_api`. No se ejecutan: las dos órdenes necesitan datos reales de Ghana (y `--bbox` no existe en ellas), que no están en las máquinas de prueba.

**S6c. Entradas inválidas.**
*Dado* una de estas tres entradas: un manifiesto al que le falta un campo requerido, un AOI que no existe, o `--days 0`.
*Cuando* se ejecuta `malariasim abm`.
*Entonces* el comando termina con código distinto de 0 y el mensaje nombra el elemento inválido: el campo que falta, el AOI pedido o el valor de `--days`.

**S7. Un fallo del motor llega como error.**
*Dado* el escenario E07 con la semilla 1 y un límite de población de 5 (`--max-population 5`). El escenario siembra 21 individuos, así que el motor supera el límite al calcular el día 1. «Fallo del motor» significa que el motor lanza una excepción al calcular un día; no es un error numérico.
*Cuando* se ejecuta el ABM.
*Entonces* el comando termina con código distinto de 0 y el mensaje contiene «rollout 1» y «día 1». (El motor no incluye hoy ese texto en su mensaje: el acceso único lo compone con el rollout y el día del fallo.)

**S8. Ensemble.**
*Dado* tres rollouts con la semilla base 1 (semillas 1, 2 y 3).
*Cuando* se ejecuta el ABM.
*Entonces* hay tres conjuntos de ficheros, uno por rollout, con los mismos nombres que da hoy la CLI para un ensemble de tres (sufijo de índice 0, 1, 2 sobre el nombre con la semilla base) y el mismo sidecar (`n_rollouts` = 3, `rollout_index` = 0, 1, 2); y el contenido de datos de cada rollout es idéntico al de ejecutar solo esa semilla con un único rollout.

**S8b. Un rollout falla.**
*Dado* tres rollouts con la semilla base 1, en los que el rollout 2 (semilla 2) falla (el fallo se inyecta en el lanzador de procesos, sección 5).
*Cuando* se ejecuta el ABM.
*Entonces* el comando termina con código distinto de 0, el mensaje contiene «rollout 2», y los ficheros de los rollouts 1 y 3 son los de una ejecución sin fallo.

**S9. Límite de tiempo.**
*Dado* una ejecución de 365 días con un límite de 2 segundos y un reloj falso que avanza 1 segundo por día completado (sección 5).
*Cuando* el límite vence.
*Entonces* la ejecución se detiene con 2 días completados, el comando termina con código de salida 124 y el mensaje contiene «timeout», y el motor puede ejecutarse de nuevo en el mismo proceso. El límite es aproximado: el motor lo atiende al final de un día.

**S10. Leer Parquet con el módulo cargado.**
*Dado* una ejecución con `--debug` que escribe el Parquet de picaduras, en un proceso donde ya están cargados el módulo y pyarrow.
*Cuando* el harness lee las picaduras.
*Entonces* las filas leídas coinciden con las de una lectura en un proceso limpio, y el proceso no se cae. (Comprobación previa de la fase 0; si falla, la fase 1 añade la lectura en subproceso, decisión 2.)

**S11. Los escenarios del harness no cambian de veredicto.**
*Dado* E00 a E42 (el catálogo no tiene E23) y E-DF, y la lista de veredictos que dieron en la fase 0 (pasa, falla esperado, informativo, omitido).
*Cuando* se ejecutan por el acceso único.
*Entonces* cada escenario tiene el mismo veredicto que en la fase 0.

**S12a. Compilación.**
*Dado* una máquina con las dependencias.
*Cuando* se ejecuta `malariasim abm --compile`.
*Entonces* el módulo `mal_abm_state` queda importable desde Python.

**S12b. Compilación sin una dependencia.**
*Dado* una máquina sin `pybind11`, o con una versión de Python distinta de 3.12.
*Cuando* se ejecuta `malariasim abm --compile`.
*Entonces* el comando termina con código distinto de 0 y el mensaje contiene `pybind11` o `3.12`, según falte una cosa u otra.

**S14. Constantes distintas en el mismo proceso.**
*Dado* tres ejecuciones seguidas de 8 días en el mismo proceso del campo de referencia con la semilla 7: la primera con `thermal.larva_development_scale` en su valor por defecto, la segunda con esa constante en 0.0 desde antes del primer día, y la tercera otra vez con el valor por defecto.
*Cuando* se ejecutan.
*Entonces* el estado final de la segunda difiere del de la primera, y el de la tercera es igual al de la primera.

**S13a. Cierre del segundo camino.**
*Dado* el código y los scripts del repositorio (`mal-core/src`, `tools`, `mal-execution`, `.github`; no `docs/`) al terminar la fase 4.
*Cuando* se buscan: el objetivo de CMake `add_executable(mal_abm_fast`, la opción `via_api`, la opción `observe`, la variable `MAL_SCENARIO_ROUTE`, un subproceso que lance un intérprete Python en el wrapper, y un `import` de `run_abm_from_manifest` o de `wrapper` en `harness.py`.
*Entonces* no aparece ninguno, `runner.run_abm` usa el Handle, y S1 a S12b y S14 pasan.

**S13b. Cierre del gancho.**
*Dado* el mismo ámbito al terminar la fase 5.
*Cuando* se buscan `RunHook`, `CliHook`, el fichero `main.cpp` y la función `int run_cli(`. (El nombre de fichero `run_cli.cpp` está permitido.)
*Entonces* no aparece ninguno, y S1 a S12b y S14 pasan.

### Fuera de escenario
* Rendimiento: se mide con `tools/abm_regression.py` como comprobación, no como escenario.

### Vida útil de los escenarios

Los escenarios que solo comprueban que el traspaso conserva el comportamiento se **borran al cerrar el plan**; los que fijan capacidades nuevas se quedan como tests normales.

| Escenarios | Vida útil | Por qué |
|---|---|---|
| S1, S6, S6b, S11, S13a, S13b | **Transitorios** (marcador `migration`) | Comparan con la CLI vieja o con el estado anterior al traspaso, o comprueban un borrado ya hecho. Sin CLI vieja no tienen contra qué comparar. |
| S10 | Transitorio | Es una comprobación previa; su resultado queda escrito en el plan. |
| S2, S3, S3b, S4, S5, S5b, S7, S8, S8b, S9, S14 | **Permanentes** | Fijan capacidades del acceso único (parar, leer, editar, ensembles, tiempo, aislamiento de constantes) y siguen valiendo sin la CLI. |
| S6c, S12a, S12b | Permanentes | No comparan con la CLI vieja: fijan errores de `malariasim abm` y de compilación. |

Los transitorios llevan en su docstring `TRANSITORIO: borrar al cerrar el plan` y el marcador de pytest `migration`. Con ellos se borran las dos referencias congeladas (`reference_hashes.json` y `data/migration-reference/`), `verdicts_before.json`, el driver `FrozenCliReference` y la parte del DSL que solo ellos usan (ver fase 6).

## 4. Vocabulario del DSL (capa 2)

El vocabulario vive en `mal-core/tests/abm_unico/unico_dsl.py` (acciones `given_*` y `when_*`, aserciones `then_*`); es la fuente, y este documento no la copia para que no se desincronicen. Los nombres no mencionan tecnología: las búsquedas de S13a y S13b (rutas, patrones) están en la capa 3.

## 5. Drivers y simulados (capa 3)

**Driver principal:** `HandleDriver`, sobre `mal_abm_state` (parte del `BindingStateApi` actual). **Referencia:** `FrozenCliReference`, que lee los hashes congelados.

**Forma de la referencia congelada. Decisión del autor (2026-12-11): se guardan las dos, A y B.** La B sirve para depurar (comparar fichero a fichero cuando un hash no coincide) y se borra junto con la A en la fase 6. Se autoriza escribir la B en `data/` (ruta protegida) por esta decisión; se guarda en un subdirectorio propio, `data/migration-reference/`, para borrarlo entero al cerrar.

| Opción | Mecanismo | Falla cuando |
|---|---|---|
| A. Hashes en un fichero versionado | `reference_hashes.json` con el SHA-256 de cada fichero y el commit de la CLI que lo generó. | Cambia una constante legítimamente: hay que regenerar con un comando documentado (la B se regenera con el mismo comando). Si falta o está desactualizada, el test falla con el mensaje «referencia ausente, ejecuta el generador». |
| B. Ficheros completos en `data/` | Se guardan las salidas pequeñas tal cual. | `data/` es protegido y crece con cada escenario. |

**Simulados:** S7 usa un fallo real (límite de población bajo), sin motor falso. S8b inyecta el fallo de un rollout concreto en el lanzador de procesos, porque `--max-population` vale igual para todos los rollouts. S9 usa un reloj falso.

## 5b. Estado final del harness (2026-12-12)

Capas 2 y 3 en `mal-core/tests/abm_unico/` (`unico_dsl.py`, `unico_drivers.py`, `unico_handle_driver.py`, `conftest.py`, cuatro ficheros `test_0N_*.py`): 19 tests permanentes en verde. Se borraron los transitorios, `reference_hashes.json`, `gen_reference.py`, `red_check.py` y el marcador `migration`. No se escribió la copia B de la referencia (`data/migration-reference/`): la comparación con la CLI vieja se hizo con la A (hashes) mientras existió el binario.

## 6. Esqueleto mínimo

S1 con la entrada estándar (10 días): construye el AOI sintético, ejecuta por el Handle desde un test y compara con la referencia. Cruza las cuatro capas: escenario, DSL, driver y módulo real. Se escribe en la fase 0 contra un SUT vacío y debe fallar por la razón correcta.

## 7. Fuera de alcance

* Quitar el estado global de configuración del motor para correr **varios motores a la vez** en un proceso. S14 solo exige que ejecuciones **seguidas** no se contaminen; para eso sí entra cargar la configuración por motor al construir (fase 1).
* Unir los dos constructores del Handle.
* Cambiar el modelo biológico o cualquier constante.
* Pasar de argv a una configuración estructurada: `create_engine_cli(argv)` se queda.
* Hacer que el binding devuelva los datos de Parquet (mejora posterior, tabla a tabla).

## 8. Fases (cada fase termina con sus escenarios en verde; la fase 0 termina con S1 en rojo por diseño)

| Fase | Qué se hace | Cierra |
|---|---|---|
| −1. Punto de partida | Dejar el árbol sin cambios pendientes (confirmar o apartar la otra tarea). Etiquetar el commit de la CLI vieja. | — |
| 0. Red de seguridad | Con la CLI vieja: generar y congelar la referencia (S1, S6c), `verdicts_before.json` (S11). Escribir `HandleDriver` y el esqueleto (sección 6). Ejecutar la comprobación previa de Arrow (S10) y la de estado global (S14), ambas contra el módulo actual. | S10 y S14 resueltos como hallazgo; S1 en rojo |
| 1. Wrapper único en proceso | `run_abm_from_manifest` y `runner.run_abm` construyen con `create_engine_cli(argv)`, avanzan los días y escriben salidas en el mismo proceso. Ensemble: un proceso Python por rollout con semilla `base + i`. Límite de tiempo con `stop_now()`. Si S10 falla, lectura de Parquet en subproceso `python -I`. **`compile.py` y `--compile` construyen y copian el módulo en esta misma fase.** **Cambio mínimo en C++ para S14:** `create_engine_cli` carga la configuración (`MAL_MODEL_CONSTANTS`) en cada construcción en lugar de reutilizar la copia `static` leída una sola vez (`config.cc:1211-1217`, `pybind_module.cpp:416-419, 599`); el mutex y «un motor calcula a la vez» no cambian. El harness hoy pasa sus constantes por esa variable de entorno (`harness.py:337, 361, 1081`). **Mensaje de fallo (S7, S8b):** el wrapper compone «rollout N, día D» a partir del día de fallo que ya guarda el Handle. **Código 124 y «timeout» (S9).** **Parámetros del binding `rollout_index` y `n_rollouts` (decisión 4):** pequeño cambio en C++ en la construcción desde `create_engine_cli`, sin flags nuevos. Cuota de hilos por proceso igual que hoy: total de hilos entre número de rollouts (`run_cli.cpp:1098-1100`). | S1, S2, S6, S6b, S6c, S7, S8, S8b, S9, S12, S14 |
| 2. Harness directo | `harness.py` pasa al Handle. Los escenarios que fijan N días pasan a parar por condición donde corresponda. | S3, S3b, S4, S5, S5b, S11 |
| 3. Resto de usuarios | Migrar los de la sección 2.1: driver de `S0a` (la comparación contra la CLI vieja se sustituye por la referencia congelada), ctest `ConfigEngineGolden`, `abm_regression.py`, `jobs.sh`, `cloud-init.yaml`, `engine_io.py`, `run_accra.py`, `config_dump`/`pools_dump`; reescribir los tests que fijan el comando del binario para que fijen el argv de `create_engine_cli`; actualizar la documentación; el cambio de `AGENTS.md:234` está aprobado por el autor (2026-12-11), pero se hace aquí, en la fase 3, y no antes. | los tests migrados pasan |
| 4. Borrado del segundo camino | Quitar el ejecutable `mal_abm_fast`, `bin/mal_abm_fast_<plataforma>`, `via_api`, `observe`, `MAL_SCENARIO_ROUTE`, `_run_through_state_api`. | S13a |
| 5. Inversión del bucle | Partir `run_cli.cpp`: la parte de construcción y escritura pasa a un objeto de sesión que vive fuera de la función; quitar `main.cpp`, `RunHook`, `CliHook` y el hilo bloqueado. El parseo CLI11 se queda dentro de la construcción. | S13b |
| 6. Cierre | Borrar los tests con marcador `migration`, los ficheros de referencia y el driver de referencia; comprobar que no queda ningún `migration`. Quitar el marcador de la configuración de pytest. Publicar el mapa nuevo (sección 11). Mover este plan a `docs/plans/completed/`. | `pytest -m migration` no recoge nada; el resto en verde |

La fase 5 es la más grande (mueve ~1.200 líneas de variables locales a un objeto) y toca el camino que escribe todas las salidas, por eso va la última y con todo en verde. Está dentro del alcance: sin ella no se cumple el objetivo 3.

## 9. Decisiones tomadas por el autor

| # | Decisión | Elegida | Rechazadas |
|---|---|---|---|
| 1 | Ensembles | Un proceso Python por rollout | Rollouts en serie (pierde paralelismo); quitar el estado global (refactor profundo, plan aparte). |
| 2 | Arrow | Parquet leído en subproceso `python -I`, **solo si la comprobación S10 muestra que hace falta** | Binding que devuelve datos (mejora posterior); enlazar con el Arrow de pyarrow (frágil por versión y ABI). |
| 3 | Aislamiento | Todo en proceso, sin hijo, **para la ejecución simple**; los ensembles usan un proceso por rollout (decisión 1) | Hijo Python para `malariasim abm`; hijo para todo (impide el acceso directo del harness). |
| 4 | Nombres de los ficheros de un ensemble | Se conservan los de hoy. El wrapper pasa a cada proceso su índice y el total como **parámetros del binding** (`create_engine_cli(args, rollout_index=i, n_rollouts=N)`), no como flags de línea de comandos | Renombrar desde Python después (frágil: GIF, registros y sidecar); convención nueva un fichero por semilla (obliga a adaptar `training/dataset.py` y el sidecar). El parseo de argv por una configuración estructurada queda fuera de alcance (sección 7), como posible plan posterior. |

## 10. Riesgos conocidos

1. **Arrow.** Ver S10. Si hay conflicto real, la lectura de Parquet va en subproceso.
2. **Estado global de configuración.** Con todo en proceso, la segunda ejecución con otras constantes puede heredar las de la primera (S14). Es el riesgo que más puede cambiar la fase 1.
3. **Un crash del C++ mata el proceso** en ejecuciones simples (decisión 3). Los ensembles quedan aislados por procesos.
4. **Hilos OpenMP en ensembles.** Hoy `run_cli` reparte los hilos entre los rollouts (`run_cli.cpp:1098-1100`); un proceso con un solo rollout usaría todos. Si el resultado depende del número de hilos, S8 fallaría: la fase 1 lo mide y fija la cuota por proceso como hoy.
5. **Límite de tiempo aproximado.** `stop_now()` se atiende al borde de día.
6. **Fase 5 grande.** Se aísla al final; hasta entonces el hilo del gancho sigue funcionando.
7. **Árbol con cambios ajenos.** La fase −1 lo resuelve antes de empezar.

## 11. Entregable adicional: el mapa nuevo

Al cerrar la fase 5 (en la fase 6) se publica un nuevo artifact que rehace el mapa de `como-funciona-ahora.md`: tests, harness y `malariasim abm` conectados al Handle; eliminada la mitad izquierda (CLI de C++, gancho, hijo Python, `via_api`). Solo queda `create_engine_cli(argv)` como constructor desde argumentos, junto a `create_engine(spec)`. Una versión del mapa «objetivo» puede publicarse ya como apoyo a la revisión. No tiene escenario: se revisa contra el código resultante.

## 12. Registro de cambios de la especificación

| Fecha | Escenario | Antes | Después | Motivo |
|---|---|---|---|---|
| 2026-12-11 | S5 | «Entrada estándar parada en el día 5; el día 10 difiere en la posición de al menos un mosquito.» | Campo de referencia, semilla 7; se afirma que la edición entra al empezar el día 6 y que el estado difiere ya a los 6 y a los 10 días; el estado se compara completo, no solo posiciones. | Comprobado en el código (`step_locked` aplica `cfg_dirty` antes de `engine->step()`) y con una ejecución real. Con E00 (una sola hembra) no hay garantía de diferencia observable en un día. Enmienda anterior al congelado de la capa 1. |
| 2026-12-11 | S6 | Sin nota de duración. | Nota: basta con una ejecución corta. | Petición del autor, para no exigir simulaciones costosas. Anterior al congelado. |
| 2026-12-11 | S7, S8b | Fallo con «motor falso que diverge». | S7 con límite de población real; S8b con fallo inyectado en el lanzador de procesos. | El fallo real existe (`--max-population`); S8b lo necesita por rollout. Anterior al congelado. |
| 2026-12-11 | S1 a S14 | Sin congelar. | **Congelados** por el autor. | Aprobación del autor. |
| 2026-12-11 | S1 a S14 | Aprobados por el autor, con valores y umbrales abiertos. | Segunda revisión Goldfish (3 revisores): se fijan códigos, claves, días, ficheros y patrones de búsqueda. S3 y S3b pasan a una condición con oráculo (D* sale de una ejecución normal). S5b pierde «edición tras el último día» (no verificado). S7 usa E07 con `--max-population 5` (falla el día 1). S9: código 124 y reloj de 1 s por día. S12 se divide en S12a y S12b. S13a/b fijan ámbito y patrones. S6c ya no compara con «lo que da hoy». S14 fija el valor 0.0. | Aclaraciones que no cambian el comportamiento exigido, salvo S5b (se quita una afirmación no comprobada) y S9 (código 124, elección de Claude, revocable). Pendiente: S8 (nombres del ensemble, decisión 4). |
| 2026-12-11 | S8 | Nombres «con la convención de la decisión 4 (pendiente)». | Los mismos nombres y sidecar que da hoy la CLI para un ensemble. | Decisión 4 del autor (opción A, parámetros del binding). |
| 2026-12-11 | S8 | (definición de referencia) | La referencia incluye `ensemble3` (nombres y sidecar de un ensemble de tres) para S8. | Faltaba el comparador de nombres de S8. Aclaración, no cambia el comportamiento. |
| 2026-12-11 | S11 | «E00 a E42 y E-DF». | «E00 a E42 (el catálogo no tiene E23) y E-DF». | Aclaración de un hecho: E23 no existe. No cambia el comportamiento. |
| 2026-12-11 | S1 a S14 | Aprobados con aclaraciones. | **Capa 1 bloqueada** por el autor tras resolver la decisión 4. | A partir de aquí solo cambia por el control de cambios. |
| 2026-12-12 | S8 | Referencia `ensemble3` = ensemble de tres rollouts de la entrada estándar (E00). | `ensemble3` = AOI sintético **sin escenario**, 30 días, semilla base 1, 3 rollouts; el contenido de datos de cada rollout se compara con `solo_seed<k>` (misma entrada, 1 rollout, semilla k). Los nombres y el sidecar se comparan con `ensemble3`. | Hallado en la fase 0: la CLI vieja rechaza `--scenario` con `--n-rollouts` > 1 (`run_cli.cpp:888`), así que no hay ensemble de E00. Aprobado por el autor (2026-12-12), a partir de su sugerencia de usar un ensemble sin escenario. |

### Hallazgo de la fase 0: el campo de enjambres de un ensemble (corregido)

En la CLI vieja el campo de enjambres de un ensemble se generaba una sola vez con la semilla base y lo compartían todos los rollouts, de modo que el rollout k (k ≥ 2) no coincidía con una ejecución simple de la semilla base + k − 1 (en 30 días, 19 y 11 de sus 34 ficheros de datos). Se corrigió en el commit `614d6fe` (`run_cli.cpp`): cada rollout genera su campo con su propia semilla; el rollout 0 conserva `swarm_sites.json` y el rollout i escribe `swarm_sites_seed000i.json`. Una ejecución simple no cambia. Con la corrección, los 34 ficheros de datos de cada rollout coinciden con su ejecución simple, salvo `_transmission_debug.jsonl`, que guarda `n_rollouts` y por eso difiere; **S8 debe excluir ese fichero de la comparación de datos**. La referencia `ensemble3` se regeneró con el binario corregido.
| 2026-12-12 | S5b | Constante de solo lectura: `pools.n0_per_km2`. | `ingest.cell_size_hint_m`. | `pools.n0_per_km2` dejó de ser de solo construcción (el registro de charcas se rederiva en el borde de día, `test_14_pool_user_edits.py`); el binding la acepta. `ingest.cell_size_hint_m` sí devuelve `READ_ONLY` (`test_07_constants_take_effect.py`). Corrección de un dato, no del comportamiento exigido. Aprobado por el autor (2026-12-12). |
| 2026-12-12 | S6b | Las dos órdenes producen los mismos ficheros que su referencia congelada. | Comprobación estructural: las dos funciones de `cli.py` llaman a `run_abm_from_manifest` y no nombran el binario ni `via_api`. | `validate-detections` y `validate-cases` no aceptan `--bbox` ni corren sobre el AOI sintético, y no hay datos de Ghana en las máquinas de prueba; no se pueden congelar. Los comandos se conservan (alimentan D16 y D25). Aprobado por el autor (2026-12-12), junto con S5b y S8. |

### Hallazgo de la fase 3: dos copias de Arrow en el proceso (riesgo 1, confirmado)

El módulo enlaza el Arrow de Homebrew y pyarrow trae el suyo; en un proceso que carga el módulo y ejecuta un motor conviven los dos. Efectos medidos: (1) leer o escribir Parquet por ruta con pyarrow lanza `ArrowKeyError: scheme 'file' already registered`; (2) con pandas 3, las cadenas respaldadas por pyarrow (valores y **nombres de columna**) pueden salir en ceros después de ejecutar el motor. Mitigación aplicada: lectura y escritura de Parquet en un subproceso `python -I` (`mal_core/abm/clean_parquet.py`, `q_package/engine_io.py::write_parquet_clean`) y `pd.set_option("future.infer_string", False)` en `q_package`. Es una mitigación, no una corrección: cualquier código nuevo que use pandas en el mismo proceso tras ejecutar el motor tiene el mismo riesgo. La corrección de fondo (enlazar el módulo con el Arrow de pyarrow, o sin Arrow) fue rechazada en la decisión 2 y queda para un plan aparte.

## 13. Resultado de la ejecución

* Un solo acceso: `create_engine_cli(argv, rollout_index, n_rollouts)` del módulo `mal_abm_state` (y `create_engine(spec)`). Desaparecieron el ejecutable `mal_abm_fast`, `via_api`, `observe`, `MAL_SCENARIO_ROUTE`, `CppAbmWrapper`, el hijo Python, `RunHook`, `CliHook`, el hilo bloqueado, `main.cpp` y `run_cli(`. `run_cli.cpp` conserva el parseo y la escritura dentro de `RunSession`.
* Un ensemble corre un proceso Python por rollout (semilla base + i). Cada rollout genera su propio campo de enjambres (corrección de la CLI vieja, commit `614d6fe`).
* El harness de escenarios habla con el Handle directamente; S11 dio los mismos 32 veredictos que la CLI vieja.
* Pendiente fuera de este plan: `AGENTS.md:234` sigue diciendo «calls C++ binary» (fichero protegido; la edición no se hizo). El mapa nuevo de la sección 11 no se publicó. Riesgo abierto: dos copias de Arrow en el proceso (ver «Hallazgo de la fase 3»); la corrección de fondo queda para un plan aparte.

### Hallazgo de la fase 6: dos runtimes de OpenMP en el proceso

torch trae su propio `libomp` y el módulo `mal_abm_state` enlaza el de Homebrew. En un proceso que importa torch y después usa el motor, Python aborta («Fatal Python error: Aborted»); con `KMP_DUPLICATE_LIB_OK=TRUE` el aborto desaparece pero aparecen segfaults más tarde, así que esa variable **no** es una solución y no se dejó en el repositorio. Con el hijo Python de antes no se veía en el harness, pero la suite `tests/abm_state_api` ya usaba el módulo en proceso, por lo que lo más probable es que ya ocurriera (no se comprobó en el commit anterior). Consecuencia práctica: una sesión de pytest que recoja a la vez los tests de entrenamiento (importan torch) y los del motor no es viable; hay que correrlos en invocaciones separadas (`tests/test_training_pipeline.py` y `tests/test_spec_retirement_training.py` aparte). `malariasim abm` y `malariasim train` son procesos distintos y no lo sufren; la CI no ejecuta pytest. Corrección de fondo (plan aparte, junto con las dos copias de Arrow): que el módulo use el mismo runtime de OpenMP que torch o no dependa del del sistema.
