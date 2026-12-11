# Catálogo 07 — Espacio, celdas, clima y entorno (ABM C++)

Alcance: `mal-core/src/mal_core/abm/` (include/mal_abm_fast, src, tests). Solo lectura; no se modificó ni se ejecutó nada.
Rutas relativas a `mal-core/src/mal_core/abm/` salvo indicación.

Leyenda de tipo: **H** = hecho verificado en código; **I** = inferencia a partir de código; **D** = duda abierta; **NE** = NO ENCONTRADO.

---

## 1. Rejilla y conversiones

### 1.1 Dimensiones

| Concepto | Fórmula | Fichero:línea | Tipo |
|---|---|---|---|
| H (filas) del AOI | `ceil((north-south) * mpd / res)`, mín. 1 | `include/mal_abm_fast/aoi.hpp:37-43` | H |
| W (columnas) del AOI | `ceil((east-west) * mpd * cos(lat_centro) / res)`, mín. 1 | `include/mal_abm_fast/wire.hpp:267-274` | H |
| `mpd` | `geodesy.metres_per_deg_lat` = 111195.08023 m/° | `config/model_constants.yaml:278`; `wire.hpp:86` | H |
| Resolución | `aoi.resolution_m` (int32), por defecto `ingest.cell_size_hint_m` = 1000 m | `wire.hpp:221-222`; `config/model_constants.yaml:295` | H |
| Dimensiones de la rejilla **efectiva** del motor | `climate_->h()`, `climate_->w()` (las del env NC) | `src/engine.cpp:192-193`; `src/climate.cpp:179-180` | H |
| Límite de celdas por lado | 32767 (índices int16) | `src/engine.cpp:194-197` | H |

**Dos fuentes de (H, W) coexisten:**

| Consumidor | Usa | Fichero:línea |
|---|---|---|
| CoordinatorModel (z, adult grid, COG) | dims del NC (`climate_->h/w`) | `src/coordinator.cpp:43-44`, `:94-95`, `:203-204` |
| PoolRuntime / charcas (`Pool::cell`) | dims del NC | `src/engine.cpp:192-198` |
| MosquitoSubmodel `adult_density_by_cell` | dims del AOI | `src/mosquito_submodel.cpp:1711-1712` |
| HostLandscape (`load_from_nc`) | dims del AOI | `src/host_landscape.cpp:127-128` |
| HumanCompartmentGrid (sin transmisión) | dims del AOI | `src/engine.cpp:105-106` |
| Estado COG sidecar | dims del AOI (transform) | `src/coordinator.cpp:246-252` |

- **H** Nada compara ambas fuentes en producción: `GridSpec::validate_compatible` solo aparece en `tests/test_grid_spec.cpp` (ver §6).
- **I** Si el NC y el AOI difieren en H o W, la coordenada (row, col) de un mosquito (calculada con AOI) y el índice de `z`/charcas (calculado con NC) apuntan a celdas distintas o se descartan (`adult_cell_grid` descarta fuera de rango: `coordinator.cpp:218`).
- **NE** Valor concreto de H×W para Ghana: no está en el código; depende del env NC generado.

### 1.2 Índices y orientación

| Convención | Detalle | Fichero:línea | Tipo |
|---|---|---|---|
| Índice plano | `row * W + col` (row-major) | `include/mal_abm_fast/climate.hpp:36-37`; `pool_interfaces.hpp:35`; `human_state.hpp:50`; `src/climate.cpp:32-35` | H |
| Fila 0 | **norte** | `aoi.hpp:47-48`; `pool_runtime.hpp:41`; `climate.hpp` (comentario) | H |
| Columna 0 | oeste | `aoi.hpp:47-48` | H |
| Orientación env NC | `env_reader` invierte verticalmente **cada banda** (incluidas estáticas) para que fila 0 = norte | `src/env_reader.cpp:181` (`FlipVertical`, definido en `:84-92`); las estáticas pasan por `read_variable` (`:150-176`, `:225-228`) | H |
| Orientación `host_static.nc` | **sin** inversión: `ReadBand` directo y sin `Flip` | `src/host_landscape.cpp:192`, `:145-203` (ningún `Flip` en el fichero) | H |
| Orientación wind | fila según `origin_lat` del GeoTransform, sin inversión | `src/wind_field.cpp:115-119`, `:186-190` | H |

- **D** `host_landscape` no invierte y `env_reader` sí. Si `host_static.nc` y el env NC tienen la misma orientación de origen, las celdas de animales/humanos quedarían **volteadas en N-S** respecto a clima/charcas. Nota relacionada: `src/mal_core/ingest/daily_nc.py:741` escribe un artefacto "row 0 = south" (fuera de esta familia). **Verificar con un fichero real** (no ejecutado).

### 1.3 Relación celda ↔ posición métrica ↔ lon/lat

Marco métrico local: origen en la **esquina SW** del AOI, x al este, y al norte (`aoi.hpp:45-50`).
Celda (row, col) cubre `x ∈ [col·res, (col+1)·res)`, `y ∈ [(H-1-row)·res, (H-row)·res)` (`aoi.hpp:47-48`).

| Función | Definición | Fichero:línea | Tipo |
|---|---|---|---|
| `xy_to_lonlat(aoi, x, y)` | `lat = south + y/mpd`; `lon = west + x/(mpd·cos(lat))` (cos del **punto**) | `include/mal_abm_fast/aoi.hpp:55-60` | H |
| `lonlat_to_xy(aoi, lon, lat)` | inversa, cos del punto | `aoi.hpp:62-67` | H |
| `xy_to_cell(aoi, x, y, row, col)` (int32) | `col=floor(x/res)`, `row=H-1-floor(y/res)`, clamp a la rejilla | `aoi.hpp:70-79` | H |
| `xy_to_cell(…, int16&)` | envoltorio para SoA de mosquitos | `aoi.hpp:82-88` | H |
| `GridGeometry::to_local` (DIP) | `x=(lon-lon0)·111320·cos(lat0)`, `y=(lat-lat0)·110574` | `src/pool_registry.cpp:44-48`; `include/mal_abm_fast/pool_registry.hpp:26-27` | H |
| `GridGeometry::cell_of(x,y)` | `col=floor(x/cell)`, `row=H-1-floor(y/cell)`, clamp | `src/pool_registry.cpp:50-57` | H |
| `engine_geometry(aoi,h,w)` | **usado por el motor**: `cos_at_point=true`, `mpd` del YAML; equivale a `aoi.hpp` | `src/pool_runtime.cpp:27-37` | H |
| Centro de celda → lon/lat (interno a coordinador) | `lon = west + (col+0.5)·(east-west)/W`, `lat = north - (row+0.5)·(north-south)/H` (**lineal en grados**) | `src/coordinator.cpp:119-124`, `:189-193` | H |
| `adult_density_by_cell`: celda desde lon/lat | `col=(lon-west)/cellW`, `row=(north-lat)/cellH`, con `cellW=(east-west)/W`, `cellH=(north-south)/H` (**lineal en grados**) | `src/mosquito_submodel.cpp:1715-1716`, `:1731-1734` | H |
| `GridSpec::from_aoi` / `west()`, `north()`… | transform GDAL: `res_x = res/mpd`, origen (west, north) | `include/mal_abm_fast/grid_spec.hpp:76-96` | H (**sin uso en src**, ver §6) |
| Celda → centro (x,y) o lon/lat reutilizable | **NE** como función; solo inline en coordinador | grep `cell_center|cell_to_xy|cell_to_lonlat|center` → sin resultados | H |

**Tres convenciones de conversión conviven (H):**
1. Métrica con `cos(lat del punto)` y `mpd` del YAML (`aoi.hpp`; motor de pools y mosquitos vía `xy_to_cell`).
2. Métrica DIP con `cos(lat0)` y 111320/110574 (`pool_registry.hpp:26-27`, default de `GridGeometry`; el propio header avisa de una diferencia ~0.1 %: `pool_registry.hpp:28-35`).
3. **Lineal en grados** (coordinador: centros de semilla; `adult_density_by_cell`: celda de cada adulto).

- **I** Para Ghana (lat ≈ 5–11°, cos ≈ 0.98–1.0) la diferencia entre (1) y (3) es de orden de una fracción de celda, y crece hacia los bordes. El adulto se cuenta en la celda de (3) para la COG, pero su `row/col` del SoA viene de (1) (`mosquito_submodel.cpp:574-575`, `:748`). **Son inconsistentes** entre sí: la COG (`adult_cell_grid`) y el `row/col` del agente pueden asignar el mismo mosquito a celdas distintas. Verificar con datos reales.

---

## 2. Índices espaciales existentes por entidad

| Entidad | Celda explícita | Posición | Índice por celda | Fichero:línea | Tipo |
|---|---|---|---|---|---|
| **Mosquito (SoA)** | `row`, `col` int16 (**sí**, pero derivados) | `lon`,`lat` float (grados); `pos_x`,`pos_y` float (metros SW) | **NO**. Agregación por barrido completo en cada llamada | `include/mal_abm_fast/mosquito_state.hpp:34-39`, `:50-54`; `src/mosquito_submodel.cpp:1728-1743` | H |
| **Mosquito inmaduro (cohortes)** | NO tiene celda propia; se llega por `pool_id` → `Pool::cell` | — | — | `src/pool_runtime.cpp:100-103`; `src/pool_cohort_bank.cpp` (sin campo cell) | H / I |
| **Charcas (Pool)** | `cell` (flat, `uint32`) (**sí**) | `x`, `y` float (m) | **Sin índice persistente por celda**. Existe un `by_cell` local solo en la siembra | `include/mal_abm_fast/pool_interfaces.hpp:28-36`; `src/pool_runtime.cpp:197-198` (local) | H |
| **Charcas — búsqueda espacial** | — | — | Índice de bins **por x,y** (no por celda) para radio de percepción | `src/pool_search_index.cpp:11-76`; `src/pool_world.cpp:46-50`; uso en `src/pool_oviposition.cpp:78` | H |
| **Charcas — estado** | por pool | — | `wet_` / `streak_` por pool; `is_wet(id)` | `src/pool_world.cpp:28-40`; `include/mal_abm_fast/pool_interfaces.hpp:45` | H |
| **Humanos (personas)** | `cell_id` int32 (**sí**, "home") | `home_x/home_y`, `cur_x/cur_y` float (m) | **Sí**: `cell_begin_` (personas de la celda c = rango contiguo `[cell_begin(c), cell_begin(c+1))`) | `include/mal_abm_fast/human_state.hpp:46-54`, `:262-269`; `src/human_state.cpp:437-448` | H |
| **Humanos — radio/segmento** | — | — | Índice de fase (bins) para `local_people` y `nearest_to_segment`; con asserts de obsolescencia | `include/mal_abm_fast/human_state.hpp:178-187`, `:204`; `src/human_state.cpp:293-326`, `:356`, `:406` | H |
| **Hosts (animales, conteos humanos)** | **sí** (rejilla `HostCell` por (r,c)) | — | Acceso directo O(1) `at(r,c)` | `include/mal_abm_fast/host_landscape.hpp:27-41`, `:69`; `src/host_landscape.cpp:279-285` | H |
| **Enjambres (sitios)** | **NO** (solo `x_m`, `y_m`) | `x_m`, `y_m` double | Hash grid de sitios (bins 64 m por defecto) | `include/mal_abm_fast/swarm_site_field.hpp:39-47`, `:54` | H |
| **Viento** | — | rejilla propia (lon/lat del NC) | Vecino más próximo; no es la rejilla AOI | `src/wind_field.cpp:186-190`; `include/mal_abm_fast/wind_field.hpp:66-68` | H |

**¿Existe "todo lo que hay en la celda"?** **NO** (H). Greps de `inspect_cell|cell_summary|cell_view|CellSnapshot|agents_in_cell|cell_agents|everything_in` → sin resultados. Fragmentos parciales: `adult_cell_grid` (solo adultos, `src/coordinator.cpp:201-226`); `HumanCompartmentGrid` por celda (`population`, `s/e/i/r`, `incidence`, `prevalence`; `human_state.hpp:271-287`); `HostLandscape::at`; `habitat_features_at` (`climate.hpp:54-66`).

---

## 3. Campos por celda

Accesos públicos desde `Engine` (H): `climate()` const (`engine.hpp:107`), `coordinator()` const (`:108`), `submodel()` const (`:109`), `host_landscape()` const (`:113`), `pools()` const (`:118`), `human_population()` const (`:126`), `transmission()` const (`:115`), `transmission_mutable()` **no const** (`:130`). **NE** accessor de viento en `Engine` (`wind_field_` privado, `engine.hpp:202`).

| Campo | Tipo | Unidad | Origen | Acceso desde fuera | Fichero:línea |
|---|---|---|---|---|---|
| `z` (humedad pluvial) | `vector<float>` (H·W) | [0,1] adimensional | Integración causal de la lluvia (`update_z_step`) | Lectura `coordinator().z()` / `z_grid()` | `coordinator.hpp:88-91`; `habitat_availability.hpp:118-126` |
| `rain_daily` (lluvia del día) | `vector<float>` | mm/día (≥ 0 tras `max(0,·)`) | env NC `rainfall` | Lectura `climate().rain_daily()` | `climate.hpp:38`; `coordinator.cpp:104-106` |
| `temp_d` (T aire del día) | `vector<float>` | °C | env NC `air_temp_c`; sentinela < −900 → NaN → imputación | Lectura `climate().temp_d()` | `climate.hpp:39`; `env_reader.cpp:214-216`; `climate.cpp:51-123` |
| `salinity` | `vector<float>` (vacío si NC sin salinidad) | psu | env NC `salinity_ppt`; NaN/neg → 0 | Lectura `climate().salinity()`; `salinity_at` devuelve `salinity_missing_psu` (0.0) | `climate.hpp:40,75`; `env_reader.cpp:266-270`; `climate.cpp:149-159`; `config/model_constants.yaml:445` |
| Fracciones de hábitat (5 planos) | `vector<float>` ∈ [0,1] | fracción de celda | env NC `jrc_persistent`, `lc_built`, `lc_wetland`, `lc_open_plus_water`, `lc_crop` (clamp [0,1]) | `climate().habitat_features_at(r,c)` | `climate.hpp:43-66`; `env_reader.cpp:225-233` |
| `land_frac` | `vector<float>` ∈ [0,1] | fracción | env NC opcional; **solo render** | Lectura `climate().land_frac()` | `climate.hpp:51`; `env_reader.cpp:252` |
| `HostCell.humans_present` | float | personas por celda | `host_static.nc` `human` | `host_landscape()->at(r,c)` | `host_landscape.hpp:28`; `host_landscape.cpp:255` |
| `HostCell.male_fraction` | float ∈ [0,1] | fracción de hombres | `human_male_fraction`; si falta → `mobility.male_fraction_default` (0.5) | idem | `host_landscape.hpp:29`; `host_landscape.cpp:230-240`; `model_constants.yaml:478` |
| `HostCell.cattle/goats/sheep/pigs/chickens_present` | float | animales por celda (conteo) | `host_static.nc` | idem | `host_landscape.hpp:30-34`; `host_landscape.cpp:241-246` |
| `HostCell.wildlife_proxy` | float | proxy (sin unidad explícita) | `wildlife_host_proxy` | idem | `host_landscape.hpp:35`; `host_landscape.cpp:247` |
| `HostCell.building_fraction` | float ∈ [0,1] | fracción | `building_fraction` | idem | `host_landscape.hpp:36`; `host_landscape.cpp:248` |
| `HostCell.indoor_fraction` / `residential_fraction` | float ∈ [0,1] | fracción | derivado de `urban_class` y config | idem | `host_landscape.hpp:37-38`; `host_landscape.cpp:136-138`, `:266-272` |
| `HostCell.urbanicity` / `urban_class` | float 0/1; int GHS-SMOD | — | `urban_class` (≤40 urbano) | idem | `host_landscape.hpp:39-40`; `host_landscape.cpp:97-100`, `:273-274` |
| Personas residentes por celda | int (conteo) / float en `population()` | personas | `HumanCompartmentGrid` (`cell_begin_`) | `human_population()->population()`, `people()` | `human_state.hpp:266-278` |
| S/E/I/R, incidencia, prevalencia por celda | `vector<double>` | personas / fracción | derivados de individuos | `human_population()->susceptible()` … | `human_state.hpp:271-278` |
| Fracción de hombres por celda (dinámica) | privado | fracción | `residential_male_fraction_grid()` | **NO accesible** (`male_fraction_` privado) | `human_state.hpp:321-323`; `engine.cpp:522-531` |
| Sexo por persona | uint8 | 1 = hombre | `HumanSoA.male` | `human_population()->people()` | `human_state.hpp:58` |
| Adultos por celda (COG) | `DensityGrid` (float) | conteo bruto | **calculado** en cada llamada, no almacenado | `coordinator().adult_cell_grid(sub)` (requiere `MosquitoSubmodel`) | `coordinator.cpp:201-226`; `wire.hpp:233-242` |
| Charcas por celda | `Pool::cell` por charca | id plano | — | `pools()->world()` | `pool_interfaces.hpp:35` |

**Defecto peligroso (H):** sin NC de hosts, `cells_` queda con `HostCell` por defecto, `humans_present = 1.0` en **todas** las celdas (`host_landscape.hpp:28`; `host_landscape.cpp:131-133`); fuera de rango `at()` devuelve también `humans_present = 1.0` (`host_landscape.cpp:279-282`). Y sin landscape, el motor pone una persona por celda (`src/engine.cpp:107-110`).

---

## 4. Series de forzamiento diario

| Serie | Dato en NC | Unidad | Carga en memoria | Copia diaria | Editable en ejecución | Fichero:línea |
|---|---|---|---|---|---|---|
| Lluvia | `rainfall` (banda por día) | mm/día | `rain_nc_` (todas las bandas, `shared_ptr` compartido entre clones) | `rain_` (una banda) en `set_day` | **NO**: buffers privados, sin setter | `climate.hpp:112-125`; `climate.cpp:186`, `:259-263`; `env_reader.cpp:204` |
| Temperatura | `air_temp_c` | °C | `air_temp_nc_` | `temp_` en `set_day` | **NO** | `climate.cpp:187`, `:260-261` |
| Salinidad | `salinity_ppt` (opcional) | psu | `salinity_nc_` (o ausente) | `salinity_` | **NO** | `climate.cpp:189-193`, `:262` |
| Viento u100/v100 | subdatasets 6-horarios | m/s | `u100_`, `v100_` completos | — (interpolación al consultar) | **NO**: sin setter; carga una vez | `wind_field.hpp:28-34`, `:72-73`; `wind_field.cpp:40-139`, `:176-230` |
| Calendario del viento | `valid_time` | — | `day_offset_` | — | fijo tras `set_simulation_start` | `wind_field.hpp:47-54`; `wind_field.cpp:179` |
| Overrides de escenario | `rain_series_mm`, `rain_sample_nights`, `salinity_psu`, `z_fixed` | mm, psu, [0,1] | `ScenarioSpec` | — | **Fijos** por escenario | `seeding.hpp:142-145`; `pool_runtime.cpp:116-138`, `:148-149`, `:158-159` |

- **H** Las series son **fijas** (leídas del NC al arranque); solo varían por día (índice de banda) y por escenario.
- **H** `set_day(day)` recalcula la banda desde el NC cada día y **sobrescribe** `rain_`, `temp_`, `salinity_` (`climate.cpp:237-263`). `set_day` se llama al inicio de cada `step()` (`src/engine.cpp:385`).
- **H** `set_base_day` (`climate.hpp:88`) y `warm_up_pluvial` (`coordinator.cpp:72-87`) usan bandas previas (warm-up).
- **H** Valores de borde: lluvia negativa → 0 (`coordinator.cpp:106`; `pool_runtime.cpp:131-133`); T fuera de malla → clamp al borde (`climate.cpp:137-143`); T no finita → 25.0 °C (`climate.cpp:145`).
- **H** Constantes del pluvial: `rain_scale_mm = 2.5`, `dry_memory_days = 5.0`, `delta_days = 1.0` (`config/model_constants.yaml:25-27`).

---

## 5. Riesgos al editar valores de celda o clima entre dos días

Orden de un día en `Engine::step()` (H, `src/engine.cpp:382-400`): `set_climate_day` → `update_habitat_day(rain)` → `pools.begin_day(temp, salinity, z)` → submodelos.

| # | Qué editar | Resultado (H salvo indicación) | Ref |
|---|---|---|---|
| R1 | `rain_`, `temp_`, `salinity_` del clima (si se añadiera setter) | **Se sobrescriben** en el siguiente `set_day` desde el NC; la edición dura un día como mucho (en realidad ni eso si se hace entre pasos) | `climate.cpp:259-263`; `engine.cpp:385` |
| R2 | Buffers `rain_nc_` / `air_temp_nc_` (vía `shared_ptr`) | **Afecta a todos los clones** (rollouts en hilos): buffers compartidos. Riesgo de carrera y de contaminar otros rollouts | `climate.cpp:277-288`; `src/main.cpp:1102` |
| R3 | `z` entre días (en `CoordinatorModel::z_`) | **Persiste**: `z` es estado acumulado (`z_dry = z_prev·exp(-Δ/τ)`), así que la edición influye en días siguientes. Se usa ya en el mismo `step()` por las charcas | `coordinator.cpp:104-108`; `engine.cpp:392`; `habitat_availability.hpp:118-126` |
| R4 | `z` si cambia H o W | `update_habitat_day` **reinicia `z_` a 0** en silencio | `coordinator.cpp:97-102` |
| R5 | `z` con escenario `z_fixed` | **Ignorado**: las charcas usan `z_fixed` | `pool_runtime.cpp:158-159` |
| R6 | Lluvia con escenario `rain_series_mm` / `rain_sample_nights` | **Ignora el clima**: `day_rain` devuelve la serie de escenario; editar `rainfall` **no tiene efecto** | `pool_runtime.cpp:116-127`; `engine.cpp:389` |
| R7 | `wet_` de charcas | Se **recalcula** cada `begin_day` desde `z` y `xi`; la edición se pierde. `streak_` sí persiste | `pool_world.cpp:28-40` |
| R8 | `Pool::cell` | `PoolWorld` valida `cell < n_cells` solo en construcción; `begin_day` lee `cell` cada día. El índice de búsqueda usa **x,y**, no `cell`: mover `cell` sin mover `x,y` deja datos incoherentes | `pool_world.cpp:17-24`, `:32`; `pool_search_index.cpp:26-49` |
| R9 | `mosquito.row/col` sin tocar `pos_x/pos_y` | `row/col` se **recalculan** desde `pos_x/pos_y` (o desde `lon/lat` en el primer día): la edición se pierde o desincroniza `lon/lat` | `mosquito_state.hpp:50-52`; `mosquito_submodel.cpp:574-575`, `:711-715`, `:748` |
| R10 | `HumanSoA.cell_id` sin reconstruir | **Rompe** el invariante de rangos contiguos `[cell_begin(c), cell_begin(c+1))`; hay que llamar `rebuild_cell_index_` y recalcular estadísticas (privadas) | `human_state.hpp:46-47`; `human_state.cpp:161`, `:224`, `:437-448` |
| R11 | `HostLandscape` tras cargar | **Sin mutador** (`cells_` privado). Los copias de residencial (`residential_human_grid`, `residential_male_fraction_grid`) se toman **en la inicialización**, no se actualizan después. `mosquito_submodel` lee `humans_present` en vivo | `host_landscape.hpp:106`; `engine.cpp:522-544`; `mosquito_submodel.cpp:955` |
| R12 | Temperatura para EIP | `advance_vector_eip` lee `climate.temp_at` en vivo (día actual); la **supervivencia** usa la copia `pools_->forcing().temp_c` (copia diaria) → **dos lecturas de T distintas** en el mismo día si se edita a mitad | `transmission.cpp:437`; `mosquito_submodel.cpp:1664-1667`; `pool_runtime.cpp:146`, `:166` |
| R13 | Concurrencia | `Engine::step()` es secuencial por rollout, pero `ClimateEngine` se comparte por `shared_ptr` entre hilos. Editar fuera de `step()` sin sincronizar es inseguro | `main.cpp:1102`; `climate.cpp:277-288` |

---

## 6. Datos que NO existen (confirmado con grep)

| Esperado | Resultado | Evidencia |
|---|---|---|
| Setter de lluvia / T / salinidad por celda o día | **NO** | grep `set_rain|set_temp|set_salin|set_z\b` → solo `set_climate_day`, `set_base_day`, `set_day`, `PoolWorld::set_salinity` (interno) |
| Mutador de `HostLandscape` (animales, humanos) | **NO** | solo `from_cells`, `make_effective` (copia); `cells_` privado (`host_landscape.hpp:54-111`) |
| Mutador de viento | **NO** | `wind_field.hpp:72-85` privado; sin accessor en `Engine` (`engine.hpp:202`) |
| Índice mosquito → celda | **NO** | barrido en `mosquito_submodel.cpp:1728-1743` |
| Índice carga de charcas por celda persistente | **NO** | `by_cell` solo local (`pool_runtime.cpp:197-198`) |
| Índice de enjambres por celda | **NO** | `SwarmSite` solo `x_m, y_m` (`swarm_site_field.hpp:39-44`) |
| Función "todo lo que hay en la celda" | **NO** | greps de §2 |
| Conversión celda → centro (x,y) o lon/lat reutilizable | **NO** (solo inline en `coordinator.cpp:119-124`, `:189-193`) | grep `cell_center|cell_to_xy|cell_to_lonlat` sin resultados |
| Validación de compatibilidad AOI ↔ NC en producción | **NO** (`GridSpec` solo en tests) | `grid_spec.hpp` y `tests/test_grid_spec.cpp`; sin uso en `src/` |
| Fracción de hombres en `ClimateEngine` | **NO** (solo en `HostCell` y `HumanCompartmentGrid` privado) | `climate.hpp:27-129` |
| Estado por celda de mosquitos persistente (conteos) | **NO** (se calcula bajo demanda) | `coordinator.cpp:201-226` |
| Edad o estado de inmaduros con celda explícita | **NO** (se llega por charca) | `pool_cohort_bank.hpp` (sin campo cell) |
| Accessor público de viento en Engine | **NO** | `engine.hpp` |

**Desfase documental (H):**
- `wire.hpp:204` dice que W se calcula con `round`; el código usa `ceil` (`wire.hpp:259`, `:271`; `aoi.hpp:36`).
- `host_landscape.hpp:8-13` lista 5 variables; el código lee 9 (`cattle, goats, sheep, pigs, chickens, wildlife_host_proxy, building_fraction, urban_class, human`) más `human_male_fraction` opcional (`host_landscape.cpp:234-249`).
- `coordinator.hpp:83-84` y `:101-102`: el comentario de `rain_override` y de `build_seed_instructions` no coincide del todo con el código (`coordinator.cpp:89-109`); leve.

---

## 7. Dudas abiertas

| # | Duda | Por qué importa | Cómo resolverla |
|---|---|---|---|
| D1 | ¿`host_static.nc` tiene la misma orientación que el env NC? (`host_landscape` no invierte; `env_reader` sí) | Desplazamiento N-S de humanos/animales frente a clima y charcas | Leer un NC real con GDAL y comparar la latitud de la fila 0 |
| D2 | ¿H×W del env NC coincide con `cells_per_side_h`/`cells_per_side` del AOI? | Si no, los índices de COG, charcas y mosquitos se desalinean | Comparar en un run: `climate().h()/w()` vs `coordinator().aoi()` |
| D3 | Desfase entre conversión lineal-en-grados (COG, semillas) y métrica (SoA, charcas) | Un mosquito puede contarse en una celda y tener `row/col` de otra | Medir discrepancias con un fichero de posiciones; cuantificar en Ghana |
| D4 | ¿La rejilla del viento (su propio GeoTransform) está alineada con la del AOI? | El viento se toma por vecino más próximo sin reproyección | Comparar `origin_lon/lat` y `dlon/dlat` con el AOI |
| D5 | ¿Qué hace `warm_up_pluvial` si `z_` no está dimensionado (`return` silencioso)? | Puede dejar `z` a cero sin error | `coordinator.cpp:80` |
| D6 | ¿Conviene que una edición de clima sea "lo que el NC dice hoy" o "override persistente"? | Define si la API debe escribir en el NC compartido (R2) o en una capa de override por rollout | Decisión de diseño |
| D7 | ¿Cuántas personas por celda en el run final? (sin `--hosts` el default es 1 por celda) | Cambia la semántica de "humanos residentes" | Revisar el flag de `main.cpp` |
| D8 | ¿Se usa `GridSpec` en algún flujo externo (Python)? | Si no, es código muerto | grep en `mal-core/src/mal_core` Python |

---

## Resumen (5 líneas)

1. La rejilla es (H, W) con fila 0 = norte, índice `row*W+col`, origen SW métrico y resolución 1000 m por defecto; las dimensiones del motor salen del env NC, no del AOI, y no hay validación en producción.
2. Mosquitos, charcas y humanos tienen celda explícita (o derivable); solo humanos tienen índice por celda (`cell_begin_`); mosquitos, charcas y enjambres no tienen índice por celda y no existe "contenido de la celda".
3. Los campos por celda (clima, z, hosts, humanos) son accesibles en lectura vía `Engine` const; no hay ningún mutador público; la fracción de hombres dinámica es privada.
4. Forzamiento (lluvia, T, salinidad, viento) es fijo, leído del NC; se recalcula cada día y sobrescribe cualquier edición; los overrides de escenario anulan el clima.
5. Editar entre días exige tocar `z` (persistente) o la capa de posiciones/índices (mosquitos, humanos, charcas) con reconstrucción; las incoherencias N-S y lineal-vs-métrica son las dudas críticas (D1, D3).

Dudas que bloquean el diseño: D1 (orientación de hosts), D2 (dims NC vs AOI), D6 (edición como override o como cambio del NC compartido).
