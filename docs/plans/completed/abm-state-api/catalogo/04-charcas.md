# Catálogo 04 — Charcas (breeding pools)

Análisis de solo lectura de `mal-core/src/mal_core/abm/` (raíz: `/Users/davidflorezmazuera/Downloads/MalariaSentinel-api/mal-core/src/mal_core/abm/`). Todas las rutas son relativas a esa raíz salvo que se indique otra. Convención: `fichero:línea`. "NO ENCONTRADO" = búsqueda sin resultado. **H** = hecho verificado en código; **I** = inferencia a partir del código, pendiente de prueba.

Ficheros de la familia: `include/mal_abm_fast/pool_runtime.hpp`, `src/pool_runtime.cpp`, `include/mal_abm_fast/pool_world.hpp`, `src/pool_world.cpp`, `include/mal_abm_fast/pool_interfaces.hpp`, `include/mal_abm_fast/pool_registry.hpp`, `src/pool_registry.cpp`, `include/mal_abm_fast/pool_search_index.hpp`, `src/pool_search_index.cpp`, `include/mal_abm_fast/pool_artifact_reader.hpp`, `src/pool_artifact_reader.cpp`, `include/mal_abm_fast/habitat_availability.hpp` (ver §2), `include/mal_abm_fast/seeding.hpp`, `src/seeding.cpp`. Relacionados que tocan charcas: `pool_cohort_bank.*`, `pool_oviposition.*`, `pool_aquatic.*`, `mosquito_submodel.*`, `engine.*`, `main.cpp`, `viz.cpp`, `debug_parquet_writer.cpp`.

---

## 1. Campos y estado diario

### 1.1 Campos fijos de una charca (`struct Pool`, `pool_interfaces.hpp:28-36`)

| Campo | Tipo C++ | Unidad | Significado | Fuente / escritura |
|---|---|---|---|---|
| `id` | `uint32_t` | — | Índice en el array plano de charcas; identificador. | Ver §2 |
| `x` | `float` | m | Este, en el marco local del AOI (origen en la esquina SO del AOI). | `pool_interfaces.hpp:30`; `pool_registry.cpp:159-168` (generadas), `pool_runtime.cpp:77` (explícitas) |
| `y` | `float` | m | Norte, mismo marco. | `pool_interfaces.hpp:31` |
| `area_m2` | `float` | m² | Superficie de agua. Solo entra en la supervivencia Beverton-Holt de los lotes nuevos (K = κ·área). | `pool_interfaces.hpp:32`; `pool_cohort_bank.cpp:341`; `pool_aquatic.cpp:45-46` |
| `xi` | `float` | [0,1) | Umbral de persistencia. `z[cell] >= xi` ⇒ húmeda. `xi = 0` ⇒ permanente. | `pool_interfaces.hpp:33`; `pool_world.cpp:32` |
| `type` | `PoolType` (`uint8_t`) | enum | Open=0, Crop=1, Urban=2, Surface=3, Wetland=4. Peso de la búsqueda de la hembra y clase DW de origen. | `pool_interfaces.hpp:24,34`; `pool_oviposition.hpp:51-52` |
| `cell` | `uint32_t` | índice plano | `row * width + col` de la celda de la malla del entorno que contiene la charca. | `pool_interfaces.hpp:35`; `pool_registry.cpp:50-57` (`cell_of`, con clamp) |

H: el tamaño de celda real es `aoi.resolution_m` (`pool_runtime.cpp:35`, `:53-54`), no fijo a 1 km. El comentario de `pool_world.hpp:25` y `pool_registry.hpp:59` (default 1000 m) lo asume como 1 km. Ver §6.

**No existe** en `Pool`: nombre/etiqueta, origen (generada vs. explícita), coordenadas lon/lat (solo métricas locales), profundidad, volumen, nivel de agua, control o intervención, propietario/AOI.

### 1.2 Estado que cambia cada día

| Magnitud | Nivel | Unidad | Cálculo | Dónde (estado / escritura) |
|---|---|---|---|---|
| Húmeda (`is_wet`) | charca | bool | `z[cell] >= xi` cada `begin_day` | `pool_world.cpp:28-33`; `pool_world.hpp:50` (`uint8_t wet_`) |
| Racha de días secos (`dry_streak_days`) | charca | días (`uint16`, saturado en 65535) | +1 si seca; 0 si húmeda | `pool_world.cpp:34-38`; `pool_world.hpp:51` (`streak_`); antes del primer `begin_day`, 0 y seca (`pool_world.hpp:9-10`) |
| Salinidad | **celda** (no charca) | psu | Ver fuentes abajo; se copia a `salinity_[n_cells]` | `pool_runtime.cpp:146-157`; `pool_world.cpp:42-44`; lectura `pool_world.hpp:43` (`salinity_[registry_[id].cell]`) |
| Temperatura | **celda** | °C | `temp_c[cell]` del forzamiento del día | `pool_runtime.cpp:146`; `pool_cohort_bank.cpp:172-176` (`last_temp_c_`), `:241-243` |
| Lluvia | **celda** | mm/día | `rain_mm[cell]`; pérdida por lluvia solo en charcas húmedas | `pool_runtime.cpp:116-138`; `pool_cohort_bank.cpp:193-211` |
| Humedad z | **celda** | [0,1] | Índice pluvial del coordinador, o `z_fixed` del escenario | `pool_runtime.cpp:158-162`; `coordinator.hpp:88` (`z()`); `engine.cpp:389-392` |

**Fuentes del forzamiento diario:**

| Forzamiento | Prioridad | Fichero:línea |
|---|---|---|
| Lluvia | 1) `rain_series_mm` del escenario (mismo valor para todas las celdas); 2) `rain_sample_nights` (una noche por día, elegida con `(run_seed + día) mod n`); 3) `climate_rain` por celda (`climate.hpp:38`) | `pool_runtime.cpp:119-136` |
| Temperatura | `climate_->temp_d()` por celda | `climate.hpp:39`; `engine.cpp:392` |
| Salinidad | 1) `salinity_psu` del escenario (escalar); 2) salinidad por celda del clima (`climate.hpp:40`); 3) `salinity_missing_psu` si falta o no es finita | `pool_runtime.cpp:147-157` |
| Humedad z | `z_fixed` del escenario, o `coord_->z()`, que avanza con la misma lluvia (`update_habitat_day`) | `pool_runtime.cpp:158-162`; `engine.cpp:389`; `coordinator.hpp:141` (`z_`) |

H: el orden diario es `day_rain` → `update_habitat_day` → `begin_day` (`engine.cpp:389-392`), tal como describe `pool_runtime.hpp:7-12`.

**Estado de cohortes por charca** (no es "estado de agua", pero sí diario): `SubCohort` (`pool_cohort_bank.hpp:28-40`): `pool_id`, `arrival_day`, `stage` (EGG/LARVA/PUPA), `instar` (1-4), `count`, `development` [0,1), `ln_p`, `phi`, `seeded`. Lotes pendientes `Lot` (`pool_interfaces.hpp:65-72`) en `lots_` (`pool_cohort_bank.hpp:106`). Emergencias acumuladas `emerged_` (`:108`), `last_p_`/`last_n_` (`:109-110`).

**Métricas acumuladas por charca** (privadas, `pool_runtime.hpp:110-114`): `wet_days_` (uint16), `wet_run_` (uint16), `long_runs_` (uint16), `observed_days_`, `wet_today_`, `rain_mean_today_`, `oviposited_early_` (set de uid). Se actualizan en `end_day` (`pool_runtime.cpp:262-284`).

**No hay** profundidad, volumen, nivel, balance hídrico, evaporación ni historial de agua por charca. El estado de agua es binario (húmeda/seca) más racha.

### 1.3 Métricas que escribe el runtime (`write_metrics`, `pool_runtime.cpp:293-348`)

Nivel **run** (no por charca ni por día). Se escribe `<stem>_pool_metrics.json` solo en el snapshot final de cada réplica (`main.cpp:1473-1479`, `engine.hpp:120-122`).

| Clave | Definición | Líneas |
|---|---|---|
| `survival_to_pupa` | pupados sembrados / larvas sembradas que entraron | `:295-297` |
| `larvae_alive_fraction` | larvas sembradas vivas / entradas | `:298-300` |
| `loss_fraction` | muertes larvales del último día / larvas en riesgo | `:302-306` |
| `rain_loss_fraction` | muertes por lluvia / larvas en riesgo por lluvia (último día) | `:307-311` |
| `rain_mm` | media de la lluvia de todas las celdas del día | `:312`, `:264-265` |
| `wet_fraction` | pools húmedas hoy / **número de charcas** (no área) | `:313-316` |
| `oviposited_fraction_7d` | hembras del escenario que pusieron en los días 0-6 / n_females | `:317-321`, `:286-291` |
| `n_formed_pools` | charcas que estuvieron húmedas ≥1 día observado | `:322-331` |
| `water_fraction_formed_pools` | media de días húmedos / días observados, sobre charcas formadas | `:333-334` |
| `six_day_runs` | media de rachas húmedas ≥6 días por charca formada | `:335` |

Otras salidas por snapshot: `<stem>_aquatic.json` (`pool_cohort_bank.cpp:426-472`, llamada en `engine.cpp:474`): `day`, `total_aquatic`, `by_stage` (egg/larva/pupa), `by_instar` (L1-L4), `top_pools` (10 charcas con más inmaduros, solo conteo total), `mean_development` por etapa. Se escribe en **cada** snapshot, incluidos los intermedios de `--snapshot-every` (`main.cpp:1313-1318`).

Trazas por adulto: `debug_parquet_writer.cpp:158-161` y `:223-226` añaden `pool_id` (charca objetivo de cada adulto) si hay runtime de charcas.

**Qué se pierde al agregar:**

| Dato granular | Estado interno | Exportado |
|---|---|---|
| Días húmedos, rachas y rachas largas por charca | arrays por `id` | No: solo 3 medias/conteos globales |
| Fracción de agua por área | No se calcula; `wet_fraction` cuenta charcas | — |
| Serie diaria de estado (húmeda, racha, salinidad) por charca | Se recalcula cada día | **No existe**: solo snapshots puntuales |
| Inmaduros por charca y etapa | `SubCohort` completo | Solo top-10 por conteo total, en snapshot |
| Cohortes por día de llegada, `ln_p`, desarrollo | `cohorts_` | No (solo medias de desarrollo por etapa) |
| Lluvia y temperatura por celda | `rain_`, `temp_` | No |
| Supervivencia y N por charca en la última llegada | `last_p_`, `last_n_` | No (solo `GravidSearchState`/viz en memoria) |

---

## 2. Identificación y creación

### 2.1 Identificador

- `id` = índice en el array plano (`pool_interfaces.hpp:26`; `pool_registry.hpp:104`: "ids must be 0..n-1"). Validación explícita: `pool_registry.cpp:256-270`; escenario: `seeding.cpp:643-672` (`:670`: "ids must be 0..n-1").
- Charcas generadas: id asignado por `out.size()` en orden de bloque `(iy, ix)` y dentro de bloque tipo Open→Crop→Urban y luego Surface/Wetland permanentes (`pool_registry.hpp:16-17`; `pool_registry.cpp:179-254`, `:212`, `:244`).
- **I:** el id depende del conjunto de bloques del artefacto, no solo de la posición. Dos AOI solapados producen las mismas posiciones (`pool_registry.hpp:7-9`), pero ids distintos. Ver §6.

### 2.2 Creación explícita (escenario)

- `$.pools[]` con claves exactas `id, x, y, area_m2, xi, type` (`seeding.cpp:646-665`). Validaciones: `id` entero ≥0 sin repetir (`:652-657`), `area_m2 > 0` (`:661`), `xi ∈ [0,1]` (`:662`), `type` textual de 5 valores (`:388-394`, `:665`).
- Las cohortes acuáticas se declaran por `pool_id` (`seeding.cpp:563-587`; `pool_runtime.cpp:95-107` valida existencia y rechaza cohortes sin `pool_id`).
- Precedencia: si hay `pools` explícitas, el artefacto **no** se lee (`pool_runtime.hpp:42-43`; `pool_runtime.cpp:71` frente a `:86`).
- Conversión a `Pool`: `pool_runtime.cpp:71-85`; `cell = geo.cell_of(x, y)` con clamp.

### 2.3 Creación generada (AOI)

- Requiere `--lc-class-fractions <artefacto>` (`main.cpp:535`; `pool_runtime.cpp:86-94`, sin artefacto ni `pools` lanza `runtime_error`).
- Artefacto `habitat` 5.0: `class_count (block_y, block_x, 9)`, atributos `block_degrees`, `origin_ix`, `origin_iy` (`pool_artifact_reader.hpp:5-10`, `:36-52`, lector `:58-59`).
- Semilla: `run_seed` (`pool_runtime.hpp:34-36`; `pool_runtime.cpp:57`). Por bloque y tipo: `n ~ Poisson(N0·a_b·f)` (`pool_registry.cpp:189-197`).
- Por charca: posición uniforme en bloque (`:159-168`); área log-normal truncada (`:206-208`); `xi = Φ(−Y)` con `Y` correlacionado con `q` (`:209-216`).
- Permanentes por bloque: Surface (clase agua) y Wetland (clase vegetación inundada) con área de franja de orilla `shoreline_m·shoreline_width_m·f·100/n_wet` (`:222-250`, `:246`). La longitud de orilla "no está validada contra datos de 10 m" (`pool_registry.hpp:86-88`).
- Geometría: se usa el marco del motor, `cos_at_point = true` (`pool_runtime.cpp:27-39`), distinto del marco por defecto del DIP §2 (`pool_registry.hpp:22-35`).
- Celda: `cell_of` **recorta** a la malla sin aviso (`pool_registry.cpp:50-57`). Una charca fuera de la malla se asigna silenciosamente a la celda de borde.
- Se genera una sola vez en el constructor de `PoolRuntime` (`pool_runtime.cpp:69-89`).

### 2.4 Herramienta de volcado

`src/pools_dump.cpp:1-11` y `:74-82` vuelcan `id,type,x,y,area,xi` del registro generado. Solo sirve para paridad con el espejo Python (`mal-core/src/mal_core/habitat/pools.py`, `generate_pools` en `:241`). No participa en el motor.

### 2.5 `habitat_availability.hpp`

H: pertenece a la ruta de parches (cabecera `:1-3`: "Contract v3.0", pools "removed"). Lo incluyen `coordinator.cpp`, `climate.hpp`, `wire.hpp`, `zone_id.hpp` y tests, pero **ningún** `pool_*` lo usa (grep). No define charcas ni estado de charcas.

---

## 3. Accesibilidad actual

| Elemento | Acceso | Mutable | Fichero:línea |
|---|---|---|---|
| `Engine::pools()` | público, `const PoolRuntime*` | No (puntero const) | `engine.hpp:118` |
| `Engine::write_pool_metrics(path)` | público, const | No (solo escribe) | `engine.hpp:120-122` |
| `PoolRuntime::world()` | público, `const IPoolWorld&` | No | `pool_runtime.hpp:74` |
| `PoolRuntime::world_mutable()` | público, `PoolWorld&` | **Sí** (`begin_day`, `set_salinity` públicos) | `pool_runtime.hpp:75`; `pool_world.hpp:31`, `:33` |
| `PoolRuntime::bank()` (const y no const) | público | **Sí** en la versión no const | `pool_runtime.hpp:76-77` |
| `PoolRuntime::context()` | público, no const: `IPoolWorld*`, `IPoolBank*` | **Sí** | `pool_runtime.hpp:78`; usado en `mosquito_submodel.cpp:621` |
| `PoolRuntime::params()`, `search_params()`, `forcing()`, `day()`, `width_m()`, `height_m()`, `grid_h/w()` | público, const | No | `pool_runtime.hpp:71-84` |
| `PoolRuntime::day_rain`, `begin_day`, `end_day`, `record_oviposition`, `set_initial_immatures` | público, **escriben** | Sí (flujo diario) | `pool_runtime.hpp:52-68` |
| `PoolRuntime` privados: `spec_`, `rain_`, `temp_`, `salinity_`, `z_`, `wet_days_`, `long_runs_`, `initial_`, `seeded_`, `seed_rng_` | privado, sin getter | — | `pool_runtime.hpp:89-114` |
| `IPoolWorld::pool/size/is_wet/dry_streak_days/salinity_psu/wet_pools_within` | interfaz pública const | No | `pool_interfaces.hpp:39-53`; `pool_world.hpp:35-44` |
| `PoolWorld::registry()` | público const → `PoolRegistry` | No | `pool_world.hpp:35` |
| `PoolRegistry::pools()`, `operator[]` | público const; sin mutadores | No | `pool_registry.hpp:95-110` |
| `PoolRegistry::generate`, `from_explicit` | estáticos | — | `pool_registry.hpp:101-106` |
| `Pool` (struct) | campos públicos | En memoria sí, pero sin acceso desde `IPoolWorld` | `pool_interfaces.hpp:28-36` |
| `PoolSearchIndex::query`, `n_bins`, `bin_m` | público const | No | `pool_search_index.hpp:28-31` |
| `PoolCohortBank::subcohorts()` | público const → `vector<SubCohort>` | No | `pool_cohort_bank.hpp:66` |
| `PoolCohortBank::add_subcohort`, `add_lot`, `advance_day`, `resolve_arrivals` | públicos | **Sí** | `pool_cohort_bank.hpp:53-63` |
| Contadores (`larvae_entered`, `pupated`, `seeded_larvae_alive`, `last_day_*`, `total_by_stage`, `count_by_stage`, `last_p/last_n`, `larvae_alive`) | públicos const | No | `pool_cohort_bank.hpp:67-92` |
| `PoolCohortBank::write_diagnostics` | público const | No (solo escribe) | `pool_cohort_bank.hpp:94` |
| `MosquitoSubmodel::set_pool_runtime` | público | Sí (enlace) | `mosquito_submodel.hpp:239` |
| Estado de adulto con charca: `target_pool_id`, `days_searched`, `walk_heading`, `has_heading` | `MosquitoSoA` | Sí (interno) | `mosquito_state.hpp:57-62` |
| Visualización (cache `pool_cell`, `pool_flags`, `pool_touched`) | privado de `GifViz::Impl` | Sí (solo viz) | `viz.cpp:436-437`, `:576-606` |

H: el único acceso externo al motor es `const PoolRuntime*` (`engine.hpp:118`). Dentro del motor, `Engine::snapshot` usa `pools_->bank()` no const (`engine.cpp:474`), pero es un método del propio `Engine`.

**Riesgo H:** `world_mutable()` y `bank()` no const son escapes que permiten alterar charcas y cohortes sin pasar por el flujo diario. Hoy solo los usa el código interno (`pools_->` en `engine.cpp` y tests).

---

## 4. Invariantes y riesgos al añadir, quitar o editar una charca entre dos días

### 4.1 Invariantes (H, con fichero:línea)

| # | Invariante | Dónde se apoya |
|---|---|---|
| I1 | `id == índice` en el array del registro, denso 0..n-1. | `pool_registry.hpp:104`; `pool_registry.cpp:256-266` |
| I2 | Estado por id: `wet_`, `streak_` del mundo (`pool_world.cpp:16-17`); `wet_days_`, `wet_run_`, `long_runs_` (`pool_runtime.cpp:111-113`); `pool_flags` de viz (`viz.cpp:581`). Todos con tamaño fijo tras la construcción. | ver columna |
| I3 | `cell < n_cells` se comprueba **solo** en la construcción de `PoolWorld` (`pool_world.cpp:19-25`); después `cell` se usa para lluvia, temperatura, salinidad y z cada día (`pool_cohort_bank.cpp:199`, `:241`; `pool_world.cpp:32`, `:43`). | ver columna |
| I4 | El índice espacial es **una copia** de `x`, `y` hecha en la construcción (`pool_search_index.cpp:11-30`, `px_`/`py_`); `query` no lee el registro (`pool_search_index.cpp:52-76`). | ver columna |
| I5 | `PoolWorld::wet_pools_within` filtra por `wet_` después de consultar el índice (`pool_world.cpp:46-50`); el resultado está ordenado por id (`pool_interfaces.hpp:50-52`). El orden decide el sorteo de la hembra (`pool_oviposition.hpp:99`). | ver columna |
| I6 | `ln_p` de cada cohorte se fija al llegar, con el área y la competencia de ese día (`pool_cohort_bank.cpp:341`, `:363`). Cambiar el área después no afecta a cohortes existentes. | ver columna |
| I7 | Las cohortes (`SubCohort::pool_id`) no tienen índice inverso ni se re-enlazan. Un id dangling se detecta solo en `advance_day` (`pool_cohort_bank.cpp:185-190`) y en `resolve_arrivals` para lotes (`:322-324`). | ver columna |
| I8 | Las cohortes con `count <= 0` se eliminan al fusionar (`pool_cohort_bank.cpp:138`). | ver columna |
| I9 | Las charcas se siembran **una sola vez**, en el primer `begin_day` (`pool_runtime.cpp:170-173`), con `by_cell` construido entonces (`:197-198`). | ver columna |
| I10 | `PoolWorld::pool/is_wet/dry_streak_days/salinity_psu` y `PoolRegistry::operator[]` **no comprueban límites** (`pool_world.hpp:39-44`; `pool_registry.hpp:110`). | ver columna |
| I11 | Contadores de sembrado (`larvae_entered_`, `pupated_`) son acumulativos y no se decrementan (`pool_cohort_bank.hpp:111-112`). | ver columna |
| I12 | `xi = 0` ⇒ siempre húmeda si `z ≥ 0`. `z` está en [0,1] por contrato (`pool_world.hpp:30`). Con `z = NaN`, la comparación es falsa ⇒ seca (I). | ver columna |

### 4.2 Añadir una charca entre dos días

- **No hay API.** `PoolRegistry` no tiene mutadores (`pool_registry.hpp:95-114`); `PoolWorld` tampoco (`pool_world.hpp:23-53`).
- Si se hiciera a mano:
  - Debe ser el id `n` (al final). Cualquier otro id renumera a todos los siguientes (I1).
  - `PoolWorld::wet_` y `streak_` tienen tamaño fijo (`pool_world.cpp:16-17`). `begin_day` recorre `registry_.size()` (`:31`), así que habría escritura fuera de rango.
  - `wet_days_`, `wet_run_`, `long_runs_` tienen tamaño fijo (`pool_runtime.cpp:111-113`). `end_day` recorre `world_->size()` (`:272-283`): escritura fuera de rango.
  - El índice espacial debe reconstruirse (`px_`, `py_`, bins; I4).
  - `pool_flags` de viz tiene tamaño fijo (`viz.cpp:581`).
  - La charca nueva empieza con racha 0 y seca (`pool_world.hpp:9-10`), y **no recibe inmaduros**: la siembra ya se hizo (I9).
- **I:** la charca nueva solo puede participar en la búsqueda de la hembra si entra en el índice y tiene `cell < n_cells`.

### 4.3 Quitar una charca entre dos días

- **Riesgo alto.** Los ids son densos (I1): al quitar la charca *k* todos los *id > k* cambian. Afecta a:
  - `SubCohort::pool_id`, `Lot::pool_id` (`pool_cohort_bank.hpp:29`; `pool_interfaces.hpp:66`).
  - `emerged_`, `last_p_`, `last_n_` (`pool_cohort_bank.hpp:108-110`).
  - `target_pool_id` de los adultos (`mosquito_state.hpp:60`) y `GravidSearchState::target_pool_id` (`pool_oviposition.hpp:68`).
  - `wet_days_`, `wet_run_`, `long_runs_`, `pool_flags`, y el índice (I2, I4).
- **Con huevos o larvas dentro:**
  - Si la cohorte tiene `count > 0` y su id no existe, `advance_day` lanza `std::out_of_range` (`pool_cohort_bank.cpp:185-190`). Si es un lote, `resolve_arrivals` lo lanza (`:322-324`).
  - Hay que **mover** o **descartar** las cohortes. Descartar baja los inmaduros totales sin pasar por muerte, así que `survival_to_pupa` y `larvae_alive_fraction` pierden coherencia (I11, `pool_runtime.cpp:295-300`).
  - Descartar huevos hace que no emerjan adultos de esa charca, sin rastro en los contadores.
- **Único caso sin renumerar:** quitar la última charca (id `n-1`). Aun así quedan cohortes y lotes que apuntan a ella.
- **I:** un id dangling dentro del día provocaría acceso no comprobado en `mosquito_submodel.cpp:614` (`pools_->world().pool(out.target_pool_id)`). Los `target_pool_id` se reinician cada día (`mosquito_submodel.cpp:360`), así que el riesgo se limita al día.
- Quitar una charca cambia el **sorteo** de la hembra aunque la física sea idéntica, porque el orden por id cambia (I5).

### 4.4 Editar una charca entre dos días

| Campo | Efecto inmediato | Efecto diferido | Riesgo |
|---|---|---|---|
| `x`, `y` | Solo la caminata tras elegir charca usa `pool.x/y` del registro (`pool_oviposition.cpp:127-128`). | El índice sigue con la posición vieja (I4). | **Alto**: las consultas de vecindad y la posición de llegada se desalinean. |
| `cell` | Cambia de golpe la lluvia, la temperatura, la salinidad y la z que ve la charca (`pool_cohort_bank.cpp:199`, `:241`; `pool_world.cpp:32`, `:43`). | Sin comprobación de `cell < n_cells` tras la construcción (I3). | **Alto**: fuera de rango posible. |
| `area_m2` | Solo lotes nuevos usan el área nueva (`pool_cohort_bank.cpp:341`). | Cohortes existentes conservan `ln_p` (I6). | Bajo, pero es un salto de supervivencia entre cohortes de la misma charca. |
| `xi` | La húmeda cambia en el próximo `begin_day` (`pool_world.cpp:32`). La racha sigue contando (`:33-38`). Una charca recién seca aplica desecación al día siguiente (`pool_cohort_bank.cpp:216-226`). | Si se cambia a mitad de día, no tiene efecto hasta el siguiente `begin_day`. | Medio: la desecación depende de la racha, que no se reinicia al editar. |
| `type` | Solo el peso de búsqueda (`pool_oviposition.hpp:51-52`). | Ninguno en cohortes. | Bajo. |
| Salinidad de la charca | **No existe**: la salinidad es por celda (I3, §5). | — | — |

### 4.5 Estado externo asociado que hay que sincronizar

| Estado | Dónde | Qué pasa si se edita la charca |
|---|---|---|
| z del coordinador (fuente de la humedad) | `coordinator.hpp:141`; `engine.cpp:389` | Si se edita `z`, el coordinador se desincroniza salvo que se use `z_fixed`. |
| Caché de forzamiento de `PoolRuntime`: `z_`, `temp_`, `salinity_`, `rain_`, y los punteros de `forcing_` | `pool_runtime.hpp:106-107`; `pool_runtime.cpp:163-167` | Los punteros se reasignan cada `begin_day`; si cambia el tamaño de la malla no se revalidan. |
| `PoolWorld`: `wet_`, `streak_`, `salinity_` | `pool_world.hpp:50-52` | Tamaño fijo (I2). |
| `PoolSearchIndex`: `px_`, `py_`, `start_`, `items_`, `min_x_`, `min_y_`, `nx_`, `ny_` | `pool_search_index.hpp:34-39` | Requiere reconstruir (I4). |
| `PoolCohortBank`: `cohorts_`, `lots_`, `emerged_`, `last_p_`, `last_n_`, `larvae_entered_`, `pupated_`, `day_*`, `last_temp_c_`, `rng_` | `pool_cohort_bank.hpp:103-116` | `rng_` es un flujo: cualquier cambio desplaza todas las tiradas posteriores (no solo las de la charca). |
| `PoolRuntime`: `wet_days_`, `wet_run_`, `long_runs_`, `observed_days_`, `oviposited_early_`, `seed_rng_`, `initial_`, `seeded_` | `pool_runtime.hpp:100-114` | Métricas de run dependen de los tamaños (I2). `seed_rng_` también es flujo. |
| Adultos: `target_pool_id`, `days_searched`, `walk_heading`, `has_heading` | `mosquito_state.hpp:57-62`; `push_pool_fields` (`mosquito_submodel.cpp:201-206`) | Ids dangling tras quitar (§4.3). |
| Caché de visualización: `pool_cell`, `pool_flags`, `pool_touched` | `viz.cpp:436-437`, `:576-606` | Se reconstruye si cambia `world.size()`, pero solo de forma parcial: si el id cambia de celda no se detecta. |
| Salidas: `_aquatic.json`, `_pool_metrics.json`, `pool_id` en parquet | `engine.cpp:474`; `main.cpp:1479`; `debug_parquet_writer.cpp:158-161` | Cambian los ids y los conteos. |
| Espejo Python de generación (`mal-core/src/mal_core/habitat/pools.py`) | `generate_pools` (`pools.py:241`) y prueba de paridad `pools_dump.cpp:1-11` | Si se cambia el orden de ids o la geometría, el espejo deja de coincidir. |
| Lista de celdas candidatas de siembra de adultos | `engine.cpp:34-40`, `:199` | Se calcula una vez en el constructor; una charca nueva en otra celda no entra en la siembra. |

---

## 5. Datos que NO existen (confirmado con grep)

| Dato que se esperaría | Estado | Evidencia |
|---|---|---|
| Profundidad, volumen, nivel de agua | **NO ENCONTRADO** | Sin coincidencias en `pool_*` ni `seeding.hpp` con `depth\|volume\|water_level` |
| Evaporación, balance hídrico por charca | **NO ENCONTRADO** | `evapor` sin coincidencias; `habitat_availability.hpp:1-12` dice que el balance en mm fue retirado |
| Salinidad **por charca** | **NO ENCONTRADO** | `salinity_` es `[n_cells]` (`pool_world.hpp:52`; `pool_runtime.cpp:147-157`) |
| Temperatura **por charca** | **NO ENCONTRADO** | Solo `temp_c[cell]` (`pool_interfaces.hpp:60`) |
| Lluvia **por charca** | **NO ENCONTRADO** | `rain_mm[cell]` (`pool_cohort_bank.cpp:203`) |
| Nombre, etiqueta o clave textual de charca | **NO ENCONTRADO** | `Pool` (`pool_interfaces.hpp:28-36`) y `ScenarioPool` (`seeding.hpp:96-103`) solo tienen numéricos y `type` |
| Origen (generada vs. explícita) almacenado | **NO ENCONTRADO** | Ausente en `Pool` y en `ScenarioPool` |
| Coordenadas geográficas (lon/lat) de la charca | **NO ENCONTRADO** en el estado | Solo `x`, `y` métricos (`pool_registry.cpp:159-168`; lon/lat son intermedios) |
| API de añadir, quitar o editar charcas | **NO ENCONTRADO** | Sin mutadores en `PoolRegistry`; grep de `add_pool\|remove_pool\|edit_pool\|set_pool\|update_pool\|erase_pool\|delete_pool\|move_pool` sin resultados en `pool_*` ni engine |
| Persistencia o restauración de charcas/cohortes | **NO ENCONTRADO** | `grep restore\|resume\|load_state\|checkpoint` sin resultados relevantes. `Engine::snapshot` escribe solo el COG de adultos y `_aquatic.json` (`engine.cpp:445-475`) |
| Serie diaria por charca en disco | **NO ENCONTRADO** | Solo snapshots (`main.cpp:1313-1318`, `:1473-1479`) |
| Estado de control (larvicida, manejo de fuentes) por charca | **NO ENCONTRADO** | Sin coincidencias de `larvicid\|insecticid\|control` en pool files |
| Cambio de charca en el tiempo (xi, área, existencia) | **NO ENCONTRADO** | Charca estática tras la construcción (`pool_world.hpp:9-10`) |
| Índice inverso celda→charcas persistente | **NO ENCONTRADO** | `by_cell` es local al primer `begin_day` (`pool_runtime.cpp:197-198`) y `pool_cells` local al engine (`engine.cpp:34-40`) |
| Vecindad o conectividad entre charcas | **NO ENCONTRADO** | El índice solo sirve consultas de radio desde un punto |
| Historial de "último día húmedo" por charca | **NO ENCONTRADO** | Solo racha de secos y contadores agregados (`pool_runtime.hpp:110`) |

---

## 6. Dudas abiertas

1. **Estabilidad de ids entre AOI solapados.** El DIP promete el mismo *conjunto* de charcas en la solapa (`pool_registry.hpp:7-9`), pero el id es `out.size()` sobre el artefacto de cada AOI (`pool_registry.cpp:212`, `:244`). **I:** los ids divergen entre AOI aunque las posiciones coincidan. Confirmar con una prueba.
2. **Tamaño de celda.** Los comentarios hablan de 1 km (`pool_world.hpp:25`, `pool_registry.hpp:59`), pero el motor usa `aoi.resolution_m` (`pool_runtime.cpp:35`, `:53-54`). Confirmar qué valor es canónico y si `aoi.resolution_m` siempre es 1000 en los AOI actuales.
3. **`z_fixed` frente al coordinador.** `z_fixed` sustituye a `z` solo dentro de `PoolRuntime` (`pool_runtime.cpp:158-162`), pero el coordinador sigue avanzando con la lluvia del escenario (`engine.cpp:389`). **I:** otros consumidores de `coord->z()` verían una z distinta. No verificado.
4. **Charcas fuera de la malla.** `cell_of` recorta silenciosamente (`pool_registry.cpp:50-57`). ¿Debe avisarse o rechazarse en escenarios explícitos (`pool_runtime.cpp:82`)?
5. **Uso real de accesos mutables.** `world_mutable()` (`pool_runtime.hpp:75`) y `bank()` no const (`:76`) no tienen uso fuera de tests según grep. Confirmar que no hay usos en `mal-execution` ni otros paquetes.
6. **Frecuencia de `_aquatic.json`.** Se escribe en cada snapshot (`engine.cpp:474`), y el `--snapshot-every` determina su cadencia (`main.cpp:1313`). ¿Es esa la serie temporal que espera el usuario?
7. **Conteo de `wet_fraction`.** Se calcula por número de charcas, no por área (`pool_runtime.cpp:313-316`). ¿Es intencional?
8. **Espejo Python.** No se revisó la paridad de `mal-core/src/mal_core/habitat/pools.py` más allá de la firma de `generate_pools`. Con ids y celdas cambiantes habría que validarla.
9. **Tests de invariantes.** No se leyeron los tests de `tests/test_pool_world.cpp`, `tests/test_pool_registry.cpp` ni `tests/test_pool_search_index.cpp`. Pueden cubrir alguno de los riesgos de §4; no se ha comprobado.
10. **Lectura de `pool_artifact_reader.cpp`.** Solo se revisó el encabezado. El contrato `habitat` 5.0 se cita pero no se verificó la lectura del fichero.

---

## Resumen de hechos clave

- Una charca tiene 7 campos fijos (`id, x, y, area_m2, xi, type, cell`). Su estado diario es binario (húmeda/seca) con racha de secos. No hay profundidad, volumen ni salinidad propia.
- Forzamiento por **celda**: lluvia, temperatura, salinidad y z. La charca hereda su forzamiento de la celda.
- Las métricas son **agregadas por run** (`_pool_metrics.json`) o **snapshots** (`_aquatic.json`, top-10). No hay serie diaria por charca.
- Los ids son densos e índice de vector en registro, mundo, cohortes, adultos y viz. Quitar o editar `x/y/cell` entre días rompe invariantes sin error claro. Añadir exige reconstruir varios arrays de tamaño fijo.
- No existe API de edición, persistencia ni estado de control por charca. El acceso mutable existe solo a través de `world_mutable()` y `bank()` no const en `PoolRuntime`.
