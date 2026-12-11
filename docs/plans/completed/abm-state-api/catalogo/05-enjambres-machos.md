# Catálogo 05 — Enjambres (swarm sites) y capa de machos / apareamiento

Alcance: `mal-core/src/mal_core/abm/` (`include/mal_abm_fast`, `src`, `tests`), más los puntos de entrada CLI, Python y escenario que crean o leen enjambres. Análisis de solo lectura; no se ha ejecutado nada.

Convenciones: `F:L` = fichero:línea. Rutas relativas a `mal-core/src/mal_core/abm/` salvo indicación. **H** = hecho leído en el código. **I** = inferencia a partir del código. **NO ENCONTRADO** = búsqueda sin resultado.

---

## 1. Campos del enjambre

### 1.1 Registro de sitio (`SwarmSite`)

| Campo | Tipo C++ | Unidades | Significado | Fuente |
|---|---|---|---|---|
| `id` | `int32_t` | — | Identificador único, ≥ 0. Es la clave que usan males (`swarm_site_id`) y eventos. | `include/mal_abm_fast/swarm_site_field.hpp:40`; validación `src/swarm_site_field.cpp:56-58` (negativo), `:57-58` (repetido) |
| `x_m` | `double` | m | Coordenada X proyectada desde la esquina SO del bbox del AOI. | `swarm_site_field.hpp:41`; `:18` (formato) |
| `y_m` | `double` | m | Coordenada Y, mismo origen. | `swarm_site_field.hpp:42` |
| `marker_type` | `std::string` | — | Etiqueta: `firewood_pile`, `refuse_heap`, `well` (sorteo uniforme en la generación). **No la lee ningún cálculo del modelo** (H: `grep marker_type` solo aparece en `src/main.cpp:565`, en el texto de ayuda; el comentario del fichero dice que es "una etiqueta del artefacto, no un parámetro", `src/swarm_site_field.cpp:29-31`). | `swarm_site_field.cpp:32`, `:200-201`, `:243-244` |

**No existe** un tipo "enjambre" con estado propio. El "enjambre" es el agregado implícito: un `SwarmSite` + los machos cuyo `swarm_site_id` es ese `id`. Ni la ocupación ni la capacidad están dentro del registro del sitio.

### 1.2 Índice espacial (`SwarmSiteField`, inmutable)

| Elemento | Dónde | Notas |
|---|---|---|
| `sites_` (vector, orden = índice) | `swarm_site_field.hpp:76` | El **índice** (posición) es el que usan K(s), `occupancy` y `prev_site_occupied_`. |
| `by_id_` (id → índice) | `swarm_site_field.hpp:77`; `index_of()` `:62`, `src/swarm_site_field.cpp:66-69` | Búsqueda por id; devuelve -1 si no existe. |
| `bins_` (rejilla hash, celda 64 m por defecto) | `swarm_site_field.hpp:78-79`, `:54`; construcción `src/swarm_site_field.cpp:60-62` | Consultas `query()` `:66`, `nearest_within()` `:70`, `min_pair_distance()` `:73`. |
| Inmutabilidad | Se guarda como `shared_ptr<const SwarmSiteField>` (`include/mal_abm_fast/mosquito_submodel.hpp:316`, `coordinator.hpp:138`) | **No hay método de alta, baja ni edición** (H). |

### 1.3 Estado de machos en el SoA (`MosquitoSoA`)

| Campo SoA | Tipo | Valores | Fuente |
|---|---|---|---|
| `swarm_site_id` | `vector<int32_t>` | `≥ 0` = id del sitio; `-1` (`kNoSwarmSite`) = suelto/sin sitio; `-2` (`kSwarmSitePending`) = nacido o sembrado hoy, aún sin asignar. **Hembras: siempre -1.** | `include/mal_abm_fast/mosquito_state.hpp:65-73`; constantes `swarm_site_field.hpp:35-36` |
| `inseminated` | `vector<uint8_t>` | Solo hembras; monandria (no vuelve a 0). Machos: siempre 0. | `mosquito_state.hpp:74`; reset de machos `src/mosquito_submodel.cpp:1401` |
| `nights_uninseminated` | `vector<int16_t>` | Noches sin inseminar (solo hembras), saturado en `int16` máx. | `mosquito_state.hpp:75`; `src/mosquito_submodel.cpp:1646-1652` |

El comentario de `mosquito_state.hpp:65-68` distingue "sin sitio al alcance" de "suelto"; **en el código son el mismo valor (-1)**. La distinción no se almacena (H).

### 1.4 Parámetros (`mating:` en `config/model_constants.yaml` y `config.hpp`)

Cargados en `src/config.cc:785-830`; declarados en `include/mal_abm_fast/config.hpp:618-653`. Los que afectan a enjambres:

| Clave | Valor por defecto (yaml) | Uso | F:L yaml |
|---|---|---|---|
| `swarm_markers_per_km2` | 775.0 | Densidad del campo generado | `config/model_constants.yaml:431` |
| `swarm_min_separation_m` | 0.0 (Poisson puro) | 0 = sin núcleo duro | `:423` |
| `swarm_size_peak_mean/sd/max_observed` | 240 / 188 / 940 | Ley de K(s) | `:433-435` |
| `male_swarm_reference_size` | 100.0 | Referencia de diagnóstico y de atracción | `:421` |
| `male_detection_q` | 0.00706 | Probabilidad de detección por macho y hembra | `:422` |
| `male_females_per_night_max` | 3 | Cupo de hembras por macho y noche | `:430` |
| `swarm_capture_radius_m` | 0.7 | Disco de presencia y aterrizaje | `:424` |
| `swarm_olfactory_radius_m` / `swarm_visual_radius_m` | 30.0 / 10.0 | Tramos de la cascada de la hembra | `:425-426` |
| `swarm_attraction_weight` / `swarm_attraction_size_exponent` | 1.0 / 0.0 | Peso de la ruleta; con exponente 0 el tamaño no pesa | `:427-428` |
| `swarm_markers_source` | "engineering prior" | Solo procedencia (texto) | `:432` |

---

## 2. Ocupación y capacidad

### 2.1 Capacidad K(s)

| Aspecto | Hecho | F:L |
|---|---|---|
| Qué es | Máximo de machos que admite cada sitio, entero ≥ 1 | `swarm_site_field.hpp:112-116`; `src/swarm_site_field.cpp:154-173` |
| Distribución | Lognormal con media 240, DE 188, truncada en 940 (rechazo, tope de 1000 intentos y luego recorte) | `src/swarm_site_field.cpp:159-169` |
| Almacenamiento | `std::vector<int64_t> swarm_capacity_`, **indexado por posición** del sitio, no por id | `include/mal_abm_fast/mosquito_submodel.hpp:317` |
| Cuándo se sortea | Una vez, en `set_swarm_field()`, con semilla `seed ^ 0x6B6D6178` ('kmax') | `src/mosquito_submodel.cpp:1381-1391` |
| Quién llama `set_swarm_field` | Solo `Engine` en la construcción | `src/engine.cpp:303` (única llamada de producción; `grep set_swarm_field`) |
| Setter directo | `set_swarm_capacities()`, solo lo usan tests | `mosquito_submodel.hpp:211`; `tests/test_swarm_stimulus.cpp:392` |
| Lectura | `swarm_capacities()` público | `mosquito_submodel.hpp:212` |
| Persistencia | **NO ENCONTRADO** en ningún fichero de salida: `write_swarm_sites_json` escribe solo `id, x_m, y_m, marker_type` (`src/swarm_site_field.cpp:263-275`) | — |

Nota de concordancia: `male_swarm_flight_pass` sale sin hacer nada si `swarm_capacity_.size() != nsites` (`src/mosquito_submodel.cpp:1412`). No hay aviso.

### 2.2 Ocupación M(s)

| Aspecto | Hecho | F:L |
|---|---|---|
| ¿Se almacena como estado? | **No.** Es un vector local recalculado cada noche | `src/mosquito_submodel.cpp:1516` (en `swarm_night_pass`), `:1415-1421` (en `male_swarm_flight_pass`) |
| Cómo se calcula | Cuenta machos vivos de etapa adulta con `swarm_site_id ≥ 0` cuyo id existe en el campo | `:1526-1534` (noche); `:1418-1420` (vuelo) |
| Cómo crece dentro de la noche | `++occupancy[k]` al entrar un macho (`:1471`) | `:1470-1476` |
| Qué sobrevive a la noche | Solo agregados en `DailyStats`: `n_sites_occupied` (`mosquito_submodel.hpp:84`), `n_sites_above_reference` (`:85`), `swarm_size_max` (`:86`), `swarm_gini` (`:87`), `n_sites_turnover` (`:88`) | `mosquito_submodel.hpp:79-89` |
| Estado de turnover | `prev_site_occupied_` (privado) | `mosquito_submodel.hpp:320`; `src/mosquito_submodel.cpp:1576-1581` |
| Lectura pública de M(s) | **NO ENCONTRADO**: ningún getter devuelve M(s) por sitio | — |

### 2.3 Cómo se crea el campo (tres vías)

| Vía | Dónde | Condición | Resultado |
|---|---|---|---|
| **A. Declarado en el AOI** | Clave de manifiesto `swarm_sites` → `wrapper.py:277-283` → `--swarm-sites` (`src/main.cpp:563-568`) → `load_swarm_sites_json` estricto (`src/swarm_site_field.cpp:277-331`) | Existe la clave en `data/<aoi>/manifest.json` | Campo tal cual. Validación: campos exactos, id único, `x_m/y_m` dentro del AOI (`:322-326`). Catálogo: `mal-core/src/mal_core/download/catalog.py:96-109`, `:257-282` |
| **B. Generado por la CLI** | `src/main.cpp:906-934` | Sin `--swarm-sites` y sin sitios en el escenario, y densidad > 0 | `generate_swarm_sites()` con semilla `derive_substream_seed(seed, "swarm_sites")` (`main.cpp:918`), escrito como `swarm_sites.json` junto a la salida (`main.cpp:923-925`) |
| **C. Escenario** | Clave `swarm_sites` (array) en el JSON del escenario: `src/seeding.cpp:740-762`; si el escenario trae sitios, **reemplazan** cualquier campo generado (`src/engine.cpp:299-301`, `include/mal_abm_fast/seeding.hpp:131-132`) | `swarm_sites` presente | Sitios explícitos. Alternativa: `swarm_markers_per_km2` del escenario (`seeding.cpp:765-771`), que excluye `swarm_sites` |

Generación (B): `generate_swarm_sites` (`src/swarm_site_field.cpp:175-257`):
- Con separación 0 (valor por defecto): **Poisson puro**; el número de sitios es una extracción Poisson (`:191-205`). Los ids son 0..n-1 en orden de generación (`:197`).
- Con separación > 0: disco de Poisson con rechazo; `target = round(densidad × área)` (`:207`); si se agota el espacio, `saturated = true` y se corta (`:251-254`).
- Tipo de marcador: uniforme sobre tres valores (`:200-201`).

Creación de machos (dónde se les asigna sitio):
- Nacimiento: `push_mating_fields(soa_, sex == 0 ? kSwarmSitePending : kNoSwarmSite, false)` (`src/mosquito_submodel.cpp:561`).
- Siembra por escenario: `a.swarm_site_id` tal cual para machos, `kNoSwarmSite` para hembras (`src/mosquito_submodel.cpp:304-307`). Parseo: `src/seeding.cpp:541-547` (entero, sin comprobar contra K ni contra el campo si no hay `swarm_sites`).
- Por defecto de la siembra: `kSwarmSitePending` (`include/mal_abm_fast/seeding.hpp:81`).

Acceso a la siembra escenario → validación: `src/seeding.cpp:773-781`. **Solo** comprueba que el id del agente exista **si el escenario declara `swarm_sites`**. Si no los declara, un `swarm_site_id` explícito no se valida (H, leído en ese bloque).

### 2.4 Posición del sitio y del macho

| Dato | Dónde |
|---|---|
| El macho que entra se pone en la posición del sitio | `src/mosquito_submodel.cpp:1474` (`set_position_(si, aoi, site.x_m, site.y_m)`) |
| El macho suelto guarda la posición donde aterrizó o se detuvo | `src/mosquito_submodel.cpp:1478` |
| Los machos ya dentro no vuelan más (no se les actualiza la posición) | Filtro `swarm_site_id != kNoSwarmSite → continue` en `:1447` |
| La presencia de la hembra depende de la posición del sitio en ese momento | `src/mosquito_submodel.cpp:1541-1551` (con cascada: por llegada; sin cascada: `nearest_within` a `swarm_capture_radius_m`, `:1545-1547`) |

---

## 3. Registro de apareamientos

### 3.1 Estructura y ámbito en memoria

| Elemento | Dónde | Contenido |
|---|---|---|
| `struct MatingEvent` | `include/mal_abm_fast/mosquito_submodel.hpp:92-98` | `day` (int32, 1-based), `male_uid`, `female_uid` (int64), `swarm_site_id` (int32) |
| `mating_events_today_` | `mosquito_submodel.hpp:319` (privado) | Se vacía al inicio de cada `swarm_night_pass` (`src/mosquito_submodel.cpp:1505`) |
| Lectura pública | `mating_events_today()` `mosquito_submodel.hpp:214` | Solo los de la última noche |
| Creación | `src/mosquito_submodel.cpp:1634-1639` | Uno por hembra inseminada |
| Sin log acumulado | **NO ENCONTRADO** un vector histórico en la clase ni en el engine | — |

Restricciones que la lógica impone (H):
- Cada hembra aparece como máximo una vez: `arrivals` mapea uid → un único sitio (`src/mosquito_submodel.cpp:1518-1521`), y solo las no inseminadas entran (`:1535`). Una hembra se inseminó como mucho una vez.
- Un macho puede aparecer en varios eventos la misma noche, hasta `male_females_per_night_max` (`:1622-1625`).
- Las hembras presentes que no ganan la tirada **no se registran**. Tampoco los intentos fallidos ni los machos que no emparejan.

### 3.2 Salida: `<stem>_mating.parquet` (solo con `--debug`)

| Elemento | Dónde |
|---|---|
| Cabecera del formato | `include/mal_abm_fast/debug_parquet_writer.hpp:9` |
| Activación | `src/main.cpp:1267-1271` (`debug_files`); escritura diaria `src/main.cpp:1293` (`record_day`) |
| Buffers | `src/debug_parquet_writer.cpp:112-113` |
| Relleno por día | `src/debug_parquet_writer.cpp:177-181` (desde `mating_events_today()`) |
| Esquema | `src/debug_parquet_writer.cpp:269-278` (bloque `mating`): `day` int32, `male_uid` int64, `female_uid` int64, `swarm_site_id` int32, `inseminated` bool |
| Valor de `inseminated` | **Constante `true`** (`all_inseminated(m.m_day.size(), 1)`, `:274`). Redundante. |
| Escritura | `finish()` (`src/debug_parquet_writer.cpp:199`) escribe todo al final, en el bloque de `:269-281` |

Lo que **no** contiene: posición, hora o noche de la llegada, ocupación o K del sitio, hembras presentes sin pareja, intentos.

### 3.3 Otras fuentes de datos por individuo y día

| Fuente | Dónde | Lo que aporta sobre enjambres |
|---|---|---|
| `<stem>_agents.parquet` (cada adulto, cada día) | `src/debug_parquet_writer.cpp:111`, `:155-157`, esquema `:221-222` | `swarm_site_id`, `inseminated`, `nights_uninseminated` por adulto y día. Permite reconstruir la pertenencia de los machos día a día (I: reconstruye M(s) por día sin K). |
| Estadísticas diarias (JSON de la CLI) | `src/main.cpp:1420-1427` | `n_matings`, `n_males_no_site`, `n_males_assigned`, `n_sites_occupied`, `swarm_size_max`, etc. Solo agregados. |
| Snapshot de estado (COG) | `src/engine.cpp:445-476` | Solo la banda `adult_cell_count` (conteos de adultos por celda). **Sin ningún dato de enjambre.** |
| Calibración E43 | `calibration/swarm_8c/e43_long_run.py:56` | Lee del parquet de agentes `day, sex, inseminated, swarm_site_id`. |

---

## 4. Invariantes y riesgos ante alta, baja o edición entre dos días

### 4.1 Invariantes que el código sí mantiene o intenta mantener

| # | Invariante | Cómo se garantiza | Hueco |
|---|---|---|---|
| I1 | Ocupación ≤ K(s) | Solo al **entrar** un macho en la fase de vuelo: `if (occupancy[k] < swarm_capacity_[k])` (`src/mosquito_submodel.cpp:1470`). Y la atracción de un sitio lleno es 0 (`src/host_cascade.cpp:431-434`). | **Los machos sembrados con `swarm_site_id` explícito se añaden sin comprobar K** (`src/mosquito_submodel.cpp:304-307`). Por tanto M(s) puede superar K(s) desde el día 0. (I, por lectura directa del bloque; no hay test que lo cubra.) |
| I2 | Todo macho vivo tiene `swarm_site_id ∈ {-1, id válido}` tras el día | `assign_pending_males()` convierte -2 en -1 al inicio del día (`:1399-1400`, llamada en `:384`) | Un macho con id que ya no existe en el campo cuenta como "sin sitio" (`:1532-1533`) y **no vuelve a volar** (el filtro de vuelo exige -1, `:1447`). Queda fuera de todo indefinidamente (H + I). |
| I3 | Hembras con `swarm_site_id = -1` | `push_mating_fields` en nacimiento (`:561`) y siembra (`:306`) | No se valida en la siembra si el valor de la hembra viene del escenario (en el parseo `seeding.cpp:541` solo se lee para agentes; la siembra fuerza -1 a hembras en `:306`). Cumplido. |
| I4 | Los machos no pierden sitio | No existe transición de salida. Única escritura de un id ≥ 0: `:1473`. Única de -1: `:1400`. | Un macho dentro de un sitio se queda hasta morir (H). |
| I5 | Índice del campo y K/occupancy alineados | Se sortean K con `n = size()` en `set_swarm_field` (`:1388-1390`) | Tanto K como `occupancy` y `prev_site_occupied_` se indexan por **posición**, mientras que los machos guardan **id**. Si la posición cambia, la correspondencia se rompe (ver 4.2). |
| I6 | Tamaños coherentes | Chequeo en `:1412` (sale en silencio si no coincide) | Un desajuste desactiva el vuelo de **todos** los machos durante todo el run, sin error. |
| I7 | Ids únicos y no negativos | Constructor (`src/swarm_site_field.cpp:55-58`) lanza excepción; carga y escenario validan antes | — |
| I8 | Monandria: `inseminated` no vuelve a 0 | `:1633` solo pone 1; reset solo al nacer | — |

### 4.2 Qué pasa al operar entre dos días

Nota previa: **no existe ninguna API de edición.** `set_swarm_field` solo se llama en la construcción (`src/engine.cpp:303`). Lo siguiente es el análisis de lo que ocurriría si se implementara una operación por reconstrucción del campo y `set_swarm_field`.

**AÑADIR un sitio**

| Caso | Efecto | Riesgo |
|---|---|---|
| Añadir al final del vector | `draw_swarm_capacities` consume el mismo flujo de números en orden; los K de los sitios previos no cambian (I, por la secuencia del bucle `src/swarm_site_field.cpp:164-171`). El nuevo K se sortea. | Bajo, siempre que se reutilice la misma semilla. |
| Insertar en medio | Desplaza el índice de todos los posteriores. K, `occupancy` y `prev_site_occupied_` quedan **asignados al sitio equivocado**. Los machos siguen bien porque guardan id. | **Alto**: K de los sitios posteriores cambia de dueño sin aviso. |
| Regenerar el campo completo | Cambia posiciones e ids; todos los machos con id antiguo quedan huérfanos (ver QUITAR). | Alto. |
| Id nuevo | Constructor lo acepta. | Bajo. |
| `prev_site_occupied_` | Si cambia el tamaño, se reinicializa a 0 (`src/mosquito_submodel.cpp:1576`) | Un día de turnover mal contado. |

**QUITAR un sitio**

| Caso | Efecto | Riesgo |
|---|---|---|
| Sin machos dentro | Índices posteriores se desplazan; K debe re-sortearse y realinearse. Si el tamaño no cuadra, el vuelo se desactiva en silencio (`:1412`). | Medio-alto. |
| **Con machos dentro** | Esos machos pasan a contar como "sin sitio" (`:1532-1533`), **quedan excluidos de las parejas** y **no vuelven a volar** (filtro `:1447`). Siguen vivos con un id que no existe. Mueren con la supervivencia normal (`:1680-1683`). | **Alto.** Los machos quedan sin uso pero no se borran. Nada en la salida lo registra salvo el contador `n_males_no_site`. |
| Hembras en vuelo hacia ese sitio | La cascada usa el campo del día; no hay estado residual salvo `swarm_presence_today_`, que es por índice y se vacía cada noche (`:1521`). | Bajo. |

**EDITAR un sitio entre dos días**

| Campo | Efecto | Riesgo |
|---|---|---|
| `x_m`, `y_m` (mover) | Los machos dentro **conservan la posición antigua** (no se mueven, `:1447`). La presencia de las hembras se calcula con el disco nuevo. Los machos no se actualizan al mover, pero las parejas se forman por id, así que el emparejamiento sigue funcionando y la inconsistencia es solo espacial. | Medio (incoherencia de posición, I). |
| `id` (cambiar) | Los machos dentro apuntan a un id que no existe → mismo efecto que QUITAR. Además, K se queda en la misma posición, así que el sitio con id nuevo hereda la K de la posición. | Alto. |
| `marker_type` | Sin efecto sobre la dinámica (ver 1.1). | Ninguno. |
| K(s) (editar capacidad) | Solo mediante `set_swarm_capacities`, que existe pero no tiene uso de producción (`tests/test_swarm_stimulus.cpp:392`). Un K menor que la ocupación actual **no expulsa** a los machos (no hay salida de sitio, ver I4) y sigue cumpliéndose I1 solo en la entrada. | Medio. Ocupación > K persiste. |

---

## 5. Datos que NO existen (verificados)

| Dato esperado | Resultado | Verificación |
|---|---|---|
| K(s) en fichero de salida o en Parquet | **NO ENCONTRADO** | `grep swarm_capacit` solo da `mosquito_submodel.cpp/.hpp`, `host_cascade.cpp`, tests. `write_swarm_sites_json` no escribe K (`src/swarm_site_field.cpp:263-275`) |
| M(s) por sitio y día | **NO ENCONTRADO** (solo agregados en `DailyStats`) | `mosquito_submodel.hpp:79-89` |
| Historial de entradas y salidas de machos | **NO ENCONTRADO**. No hay evento de salida (I4). Las entradas no se registran fuera de la posición actual | `grep` de `swarm_site_id` (solo `:1400`, `:1473`) |
| Número de apareamientos por macho (acumulado) | **NO ENCONTRADO** | Solo `mating_events_today_` por noche (`mosquito_submodel.hpp:319`) |
| Registro de intentos o llegadas de hembras (`swarm_presence_today_`) | **NO ENCONTRADO** en salida (privado, `mosquito_submodel.hpp:323`) | Ningún parquet ni JSON lo escribe |
| Hembras presentes sin pareja | **NO ENCONTRADO** | `winners` solo registra las que ganan (`src/mosquito_submodel.cpp:1617-1632`) |
| Distinción "sin sitio al alcance" vs "suelto" | **NO ENCONTRADO** como estado: ambos son -1 | `mosquito_state.hpp:65-68` vs `:1447` |
| Reinicio de sitio al morir o al cambiar campo | **NO ENCONTRADO** (no hay rutina) | Solo swap de compactación `src/mosquito_submodel.cpp:167-169` |
| Estado de enjambres en snapshot / reanudación | **NO ENCONTRADO**. El snapshot solo guarda la banda `adult_cell_count` (`src/engine.cpp:445-476`) | — |
| Valores de marcador usados por el modelo | **NO ENCONTRADO** (`marker_type` no se lee) | — |
| Bindings Python directos al estado de enjambres | **NO ENCONTRADO** (ningún pybind/nanobind en `abm/`) | `grep pybind\|nanobind` vacío |
| Aviso si el escenario tiene `swarm_site_id` sin declarar `swarm_sites` | **NO ENCONTRADO** | `src/seeding.cpp:773-781` solo valida con `swarm_sites` no vacío |
| Aviso si `swarm_capacity_` no cuadra con el campo | **NO ENCONTRADO**: sale en silencio | `src/mosquito_submodel.cpp:1412` |
| Campo `swarm_sites` en el repositorio de datos de este árbol | **NO ENCONTRADO** en `MalariaSentinel-api` (`find -name "swarm_sites*"` vacío) | — |

---

## 6. Estado asociado externo

| Elemento | Ubicación | Qué declara |
|---|---|---|
| Clave de manifiesto `swarm_sites` | `mal-core/src/mal_core/download/catalog.py:96-109` (registro), `:257-282` (`resolve_swarm_sites`) | Fichero `swarm_sites.json` por AOI; error si la clave existe y el fichero falta |
| Paso del fichero a la CLI | `mal-core/src/mal_core/abm/wrapper.py:150-151`, `:277-283` | `--swarm-sites`; si no hay clave, el binario genera el campo |
| Test del manifiesto | `mal-core/tests/test_swarm_sites_manifest.py` | Existe (no leído en detalle) |
| Escenarios con sitios | `mal-core/src/mal_core/abm/tests/scenarios/E40.json`, `E41.json`, `E42.json`, `E13.json`, `catalog.yaml` | Referencias a `swarm_sites` |
| Generador de escenarios Python | `mal-core/src/mal_core/abm/calibration/q_package/engine_io.py:135-150` | Escribe `swarm_sites` con `marker_type: "firewood_pile"` |
| Constantes de calibración | `mal-core/config/model_constants.yaml:417-439` | Ver 1.4. `swarm_markers_per_km2: 775` con procedencia `"engineering prior"` |
| Volcado de configuración | `src/config_dump.cpp:197-200` | Vuelca densidad y procedencia |
| Golden de regresión | `mal-core/src/mal_core/abm/tests/golden/abm_regression_darwin_arm64.json` | Contiene referencias a `swarm_sites` |
| Pruebas C++ | `tests/test_swarm_site_field.cpp` (generación, JSON estricto), `tests/test_mating.cpp:89-130` (asignación), `:374-412` (supervivencia y compactación del SoA), `:141-260` (noche de apareamiento), `tests/test_swarm_stimulus.cpp:409-428` (búsqueda de machos) | Cobertura de los caminos principales |

---

## 7. Dudas abiertas

1. **Sobreocupación por siembra.** ¿Es intencionado que un escenario pueda sembrar más machos que K(s) en un sitio? Hoy no hay ninguna comprobación (`src/mosquito_submodel.cpp:304-307`).
2. **Machos "atrapados".** Un macho que pierde su sitio queda vivo, sin volar y sin aparearse. ¿Debe volver a suelto (-1) o es un estado válido? El diseño (`mosquito_submodel.hpp:278-284`) no lo contempla.
3. **Permanencia en el enjambre.** Ningún macho sale nunca de su sitio (I4). Eso convierte el enjambre en un agregado fijo hasta la muerte, no en una agrupación nocturna que se renueva. ¿Es el modelo buscado? La documentación de `male_females_per_night_max` (`config/model_constants.yaml:430`) habla de "varias noches consecutivas", que es compatible, pero el diseño de rotación no está.
4. **Posición de machos dentro.** Al mover un sitio, los machos no siguen (`:1447`). ¿Se quiere que sigan al sitio?
5. **K(s) por posición.** Al editar la lista de sitios, ¿se quiere K ligada al id (estable) o a la posición? El código asigna por posición (`mosquito_submodel.hpp:317`), lo que hace frágil cualquier edición.
6. **Procedencia de `swarm_markers_per_km2`.** El comentario dice que la extrapolación de la aldea al AOI completo es una decisión del autor (`config/model_constants.yaml:431`). Es un supuesto, no un dato.
7. **Tamaño del buffer de `_mating.parquet`.** Los buffers de `DebugParquetWriter` crecen durante todo el run y se escriben al final con `finish()` (`src/debug_parquet_writer.cpp:199`). Con runs largos el consumo de memoria puede ser alto. Es una inferencia; no se midió.
8. **Columna `inseminated` constante.** Siempre `true` (`src/debug_parquet_writer.cpp:274`). ¿Se quiere conservar para compatibilidad o eliminar?

---

## Resumen

- Un enjambre es un `SwarmSite` inmutable (id, x_m, y_m, marker_type). Ocupación M(s) y capacidad K(s) no se almacenan como estado de sitio: M(s) se recalcula cada noche y K(s) se sortea una vez y no se exporta.
- Los machos guardan `swarm_site_id` (-1 suelto, -2 pendiente, ≥0 id). No hay salida de un sitio, así que la permanencia es definitiva hasta la muerte.
- El único registro de apareamientos es `_mating.parquet`, solo con `--debug`, con una fila por pareja (día, macho, hembra, sitio); no hay log histórico en memoria ni de llegadas o intentos.
- Alta, baja o edición entre días no tiene API. Quitar un sitio con machos dentro los deja fuera del juego sin aviso. Insertar en medio desalinea K por posición. Siembra escenario puede exceder K sin comprobación.
- No existen en el código: K(s) exportada, M(s) por sitio, historial de entradas y salidas, apareamientos acumulados por macho, estado de enjambres en el snapshot, ni API de edición.
