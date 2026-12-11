# 10 — Efecto de editar cada campo entre dos días

Fuente: informe de un subagente Haiku (solo lectura), transcrito y condensado por el asistente principal. **(V)** = el agente dice haberlo verificado en el código en esta pasada; **(C)** = viene de los catálogos 01–09 sin recomprobar. Nada de esto está verificado por el asistente salvo lo anotado en `abm-state-api.md`. Rutas relativas a `mal-core/src/mal_core/abm/`.

Clases: **A** efecto directo · **B** derivado (se recalcula) · **C** inerte · **D** peligroso (rompe un invariante) · **E** sobrescrito por el motor al día siguiente.

## 0. Hallazgos que cambian el diseño

1. Este informe es anterior a la API de estado. Hoy existe `change_constant` (`pybind_module.cpp`): aplica las ediciones de constantes al borde del día siguiente y vuelve a derivar las copias que `refresh_constants()` cubre. Las copias que no están en esa función (§3) siguen sin actualizarse con una edición. Las clasificaciones vigentes están en `constantes-sin-efecto.md`.
2. Quitar una charca sin quitar sus cohortes lanza `std::out_of_range` en `advance_day` (`pool_cohort_bank.cpp:185-190`, C). Confirma que quitar debe limpiar cohortes.
3. Un macho con `swarm_site_id` de un sitio que ya no existe queda **atrapado**: no vuela (filtro `!= kNoSwarmSite`, `mosquito_submodel.cpp:1447`, V) ni aparea; solo muere por mortalidad. Al quitar un sitio hay que poner a sus machos en -1.
4. Un macho suelto (-1) vuela **cada día** (`male_swarm_flight_pass`, `:437`, V); no se rinde. Estimación del agente (sin verificar): esperanza de vida restante ~1,5–3,4 días; P(sobrevivir 10 días) ≤ 0,07.
5. **La oviposición no exige inseminación** (`:420-421, :595-630`, V): una hembra grávida pone aunque no esté inseminada.
6. Si el lote es de 0 huevos (temperatura fuera del rango de fecundidad), el ciclo se pierde en silencio: no se añade lote pero la hembra pasa a HOST_SEEKING (`:615-629`, V).
7. El campo `male` de humanos **no es inerte** (contradice `03-humanos.md`): lo leen las funciones de movilidad (`human_state.cpp:269, 279, 286`, C). Para que una edición persista hay que marcar `male_declared_[i] = 1` o `refresh_sex_` la reescribe (`human_state.cpp:233-239`, C).

## 1. Clasificación por campo

### 1.1 Mosquito adulto

| Campo | Clase | Efecto de editarlo |
|---|---|---|
| `pos_x`, `pos_y` | A | Cambia dónde busca la hembra al día siguiente (`:600-601`, V) y el vuelo del macho (`:1426-1427`, V). Prueba más limpia. |
| `row`, `col` | B | Se recalculan desde pos; editar solo estos se pierde. |
| `lon`, `lat` | D | Solo afectan a la densidad del COG; editar sin pos rompe la coherencia de las tres posiciones. |
| `uid`, `sex`, `stage` | D | Duplicar o cambiar uid rompe trazas; cambiar sexo rompe las tablas por sexo; `stage = 0` deja un fantasma fuera de todos los bucles (V). |
| `stage_age` | C | Solo se escribe y se vuelca al Parquet (V). Inerte. |
| `gonotrophic_state` | A | OVIPOSITION_SEEKING o GRAVID lleva a buscar charca el mismo día (V). HOST_SEEKING sin timer a 0 desfasa el contador de inanición. |
| `gonotrophic_timer`, `gonotrophic_cycles` | A | Cambian cuándo madura el lote (primer ciclo 4 d, siguientes 2 d) o cuándo muere de hambre. |
| `days_searched` | A | ≥ 7 hace que la búsqueda abandone (V). |
| `walk_heading`, `has_heading` | A (menor) | Dirección de la caminata. |
| `target_pool_id`, `cascade_stage` | E | Se reinician a diario (`:360`, V; `:1217`). Solo cambia lo que se lee entre días. |
| `feeding_success` | C | Solo escritura (V). Inerte. |
| `vector_state`, `parasite_eip_progress` | A (solo con transmisión) | Coherencia: expuesto exige progreso < 110; infeccioso ≥ 110. |
| `inseminated` | A + D | Poner 0 reactiva el apareamiento pero rompe la monandria. |
| `nights_uninseminated` | C | Solo se incrementa. |
| `swarm_site_id` (macho) | A | -1 vuela; -2 pasa a -1; ≥ 0 cuenta en ocupación y apareamiento. |
| `swarm_site_id` (hembra) | D si ≥ 0 | Viola el invariante; sin verificar si la hembra lo lee. |

### 1.2 Humanos (sin transmisión no hay transiciones)

| Campo | Clase | Efecto |
|---|---|---|
| `human_id` | D | Invariante de orden; el hash de movilidad depende del id. |
| `cell_id` | D | Rompe el índice por celda; `rebuild_cell_index_` vacía el índice espacial y la cascada deja de ver personas sin error hasta reconstruir. |
| `home_x/y` | A (con movilidad) | Lo lee `position_of` al cambiar de fase; sin movilidad no tiene efecto. |
| `cur_x/y` | E con movilidad / A sin ella | Con movilidad se reescribe cada día. |
| `state`, `timer` | A (con transmisión) | Escribir directo rompe contadores; infectado exige timer > 0; timer 0 en E/I/R pasa de estado el mismo día. |
| `susceptible` | A (bloqueante) | `expose` lo exige; 0 bloquea la infección para siempre. |
| `male` | A (con movilidad) | Ver hallazgo 7. |
| `indoor_mask` | C | Solo se escribe. |
| contadores por celda, prevalencia | B | Se recalculan. |
| `humans_present` del paisaje de anfitriones | D | No se actualiza al editar personas (desincronía). |

### 1.3 Charcas

| Campo | Clase | Efecto |
|---|---|---|
| `id` | D | Densos 0..n-1; renumerar cambia cohortes, adultos, métricas y viz. Recomendación del agente: marca de baja (tombstone). |
| `x`, `y` | A, D si no se reconstruye el índice | El índice de búsqueda guarda copia de x, y: sin reconstruir, la hembra encuentra la charca en la posición vieja. |
| `area_m2` | A (lento) | Solo entra en la supervivencia de lotes nuevos. |
| `xi` | A | `wet_` se recalcula en `begin_day`; 0 = permanente. |
| `type` | A | Peso en la elección de charca. |
| `cell` | A + D | Lluvia, temperatura y salinidad por celda; sin comprobación tras construir. |
| `wet_` | E; `streak_` A | `wet_` se recalcula cada día. |

### 1.4 Cohortes

| Campo | Clase | Efecto |
|---|---|---|
| `pool_id` | D | Excepción si no existe. |
| `count` | A | Mortalidad y competencia; no actualiza `larvae_entered_`, así que las métricas de supervivencia quedan incoherentes. |
| `stage`, `instar`, `development`, `phi` | A + D | Cambiarlas sin recalcular `phi` rompe la supervivencia. |
| `ln_p` | A | `-inf` mata el lote; 0 da supervivencia perfecta. |
| `arrival_day`, `seeded` | B / C | Clave de fusión y contadores. |
| `Lot`, `emerged_` | E | Vacíos entre días. |

### 1.5 Enjambres y machos

| Elemento | Clase | Efecto |
|---|---|---|
| `SwarmSite.id` | D | Los machos apuntan por id; cambiarlo los deja huérfanos. |
| `x_m`, `y_m` | A | Los machos dentro no siguen al sitio. |
| `marker_type` | C | Ningún cálculo lo lee. |
| K(s) | A, indexado por posición | Insertar en medio desplaza K. Solo hay setter de test. |
| M(s) | E | Recalculada cada noche. |

### 1.6 Forzamiento y celdas

Lluvia, temperatura y salinidad del clima: **E** (`set_day` las sobrescribe cada día, `climate.cpp:237-263`). Con `rain_series_mm` de escenario el clima se ignora. `z`: **A persistente**. Viento: no editable (sin mutador). Consecuencia para S39: un forzamiento "de ahí en adelante" exige una capa de sobreescritura persistente nueva.

## 2. Quitar una charca: referencias a limpiar

| Estructura | Qué hacer |
|---|---|
| `SubCohort.pool_id` | Eliminar las cohortes de esa charca (cambia las métricas de supervivencia; propuesta: contador de "retiradas por edición"). |
| `last_p_`, `last_n_` (por charca) | Limpiar (persisten). |
| `target_pool_id` de adultos | Poner a `kNoPool`. |
| `PoolWorld.wet_`, `streak_`; `PoolRuntime.wet_days_`, `wet_run_`, `long_runs_` | Borrar la entrada. |
| `PoolSearchIndex` | Reconstruir. |
| Registro de charcas | Marca de baja o renumeración. |
| Cachés de viz y salidas (`_aquatic.json`, métricas, Parquet `pool_id`) | Reflejan el estado nuevo. |
| Espejo Python (`habitat/pools.py`) | Mantener paridad si importa. |

## 3. Constantes: efecto y copias

Consumo: **L** lectura en vivo por `load_config()`; **K** copia tomada al construir; **X** sin consumidor. Marcas: (T) solo con transmisión, (M) con movilidad, (S) con cascada o enjambres, (P) con charcas, (O) con una opción.

| Sección | Consumo | Nota |
|---|---|---|
| `adults.*` (mortalidad) | A, L | Cambia la supervivencia diaria (V). |
| `eip.*` | A (T), L | |
| `transmission.beta_*`, `human_*_days` | A (T), K | `TransmissionParams` es copia: editar la config no cambia la infección. |
| `transmission.initial_*` | C tras arrancar | Solo la siembra inicial. Con la API, solo se acepta antes del día 1 y con el modelo de transmisión encendido. |
| `gonotrophic.*` (ciclos, lote) | A, K | `GonotrophicParams` es miembro del submodelo (V). |
| `gonotrophic.feeding_success_rate` | C | No se lee. |
| `dispersal.*`, `host_seeking.starvation_days` | A, L | |
| `host_seeking.indoor_*`, `animal_*` | A, K | `CascadeParams` copia. |
| `host_seeking.heuristic_mode` | K (O) | Fijado al arrancar. |
| `oviposition.*` | A, K (P) | `GravidSearchParams` se construye una vez (V). |
| `aquatic_stages`, `larva`, `rain_loss`, `cohort`, `aquatic_stress` | A, K (P) | `PoolParams` copia. |
| `pools.*` (generación) | C tras generar | Con artefacto de charcas, la API regenera el registro al cambiarlos (`pool_runtime.cpp:150-153`). Con charcas dadas una a una, la API lo rechaza. |
| `pluvial.*` | A, L | `cold_start_z` también lo lee el C++ al construir (`coordinator.cpp:46`). |
| `species.*` (34 por fila) | A, K | `SpeciesParams` copia; el macho usa `male_daily_survival` (V). |
| `geodesy.*` | K | `earth_radius_m` también lo lee el movimiento de mosquitos en cada paso (`kMetresPerDegLat()`, `mosquito_submodel.cpp:755-756`). |
| `integration.plume_memory_s`, `directed_flight_budget_h` | X | Ruta muerta. |
| `integration.dt_*`, `landing_*`, `phase_duration_hours` | A (S), K | |
| `mating.male_detection_q`, `swarm_capture_radius_m`, `male_females_per_night_max`, `swarm_attraction_*` | A (S), L | Editable en vivo si hubiera API. |
| `mating.swarm_markers_per_km2`, `swarm_size_peak_*`, `swarm_min_separation_m` | C tras arrancar | El campo se sortea una vez, salvo que la API lo regenere antes del día 1 (`regenerate_swarm_field_if_changed`) al cambiar `swarm_markers_per_km2` o `swarm_min_separation_m`. `swarm_size_peak_*` no se revisó en esta pasada. |
| `mating.p_mate_*`, `pairs_*`, `swarm_radius_m`, `male_female_detection_distance_m`, etc. | X | Solo validación Python. |
| `mobility.*` | A (M), K | **Dos copias** (grid y submodelo) que pueden divergir. |
| `ingest.*`, `contracts.*`, `version` | X para el motor | |
| `habitat_types.*` | B / C | `num_persistent` derivado. |

## 4. Pruebas mínimas de efecto (propuestas por el agente)

| Entidad y operación | Prueba | Medida | Probabilidad |
|---|---|---|---|
| Hembra, añadir | Grávida (o en búsqueda de charca) a 5 m de una charca permanente, con temperatura en rango | Huevos de esa charca el día d o d+1 | Alta (búsqueda el mismo día; p ≈ 0,77 por día de elegir charca, `pool_oviposition.cpp:75-111`) |
| Hembra, añadir sin inseminar | Igual con `inseminated = 0` | Mismo | Alta (no hay compuerta de inseminación) |
| Hembra, editar posición | Mover de charca A (5 m) a charca B (500 m, fuera de los 70 m de percepción) | Charca elegida o ausencia de lote | Alta |
| Hembra, quitar | Quitar una grávida cerca de una charca | Puestas del día bajan | Alta |
| Macho, editar posición | Mover un suelto a 1 km de todo sitio | Posición al día d+1 (vuela cada día) | Alta |
| Macho, `swarm_site_id` a sitio inexistente | Id 999 | No vuela ni aparea (posición fija) | Alta (pero es un estado inválido que la API debe rechazar) |
| Humano, `susceptible = 0` | Persona S | Ninguna infección en esa persona | Alta |
| Humano, estado a I | S → I con transmisión | Contador I del día | Alta |
| Charca, añadir | Charca nueva en la posición de una grávida, con índice reconstruido | Lotes nuevos al día d+1 | Alta si se reconstruye el índice; nula si no |
| Charca, editar `xi` de 0,5 a 0 | | `wet_` pasa a 1 al día siguiente | Alta |
| Charca, quitar | Con cohortes, limpiando todo | Sin excepción; N baja | Alta |
| Cohorte, añadir con `ln_p = 0` | 1.000 larvas | Supervivencia 100 % hasta pupa | Alta |
| Cohorte, editar `count` | 1.000 → 10 | Competencia y emergencia bajan | Alta |
| Enjambre, quitar sitio con machos | 5 machos | Con la API: pasan a sueltos y buscan otro; sin ella: atrapados | Alta |
| Enjambre, insertar en medio | | K de los siguientes cambia de dueño | Alta (peligro) |
| Forzamiento, editar lluvia | Cambiar el NetCDF del día d | Sin efecto (se sobrescribe) | Alta |
| Forzamiento, editar `z` de una celda | `z = 1,0` | `wet_` de las charcas de esa celda pasa a 1 al día siguiente | Alta |

## 5. Verificación pendiente

`thermal` y `dispersal` (lectura en vivo o copia), `swarm_attraction` (copia de `SwarmStimulus`), si la hembra lee su `swarm_site_id`, y todas las citas (C).
