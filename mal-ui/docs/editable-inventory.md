# Inventario de lo editable en la aplicación en directo

* **Fecha:** 2026-12-14. **Rama:** `sim/N-complete`. **Plan:** `docs/plans/completed/abm-en-directo.md`, Grupo I (L47–L55).
* **Qué es:** la lista de lo que el modelo tiene y de lo que la aplicación deja ver y editar. Se mide en el motor, no se
  supone: la columna "¿editable en directo?" viene de una sonda que, en un motor real (región `accra-coastal-test`,
  semilla 20261117, 30 días, 1 hilo, día 0, transmisión apagada), intenta `change_constant` con el valor que cada
  constante ya tiene. Una constante que acepta su propio valor es editable; una que lo rechaza, no, con el motivo del motor.
* **Qué no es:** una lista de rangos del motor. El motor no publica rangos; la columna "rango declarado" solo recoge lo que
  dice el comentario del YAML (fracciones y supervivencias diarias, que el motor valida en [0, 1]).

## 1. Resumen

De los **439** valores de `mal-core/config/model_constants.yaml`:

| Situación | Valores | Dónde está |
|---|---:|---|
| Editable en directo, en reposo (idle) y en pausa (paused) | 140 | el panel de constantes (L49, L50) |
| Editable solo antes del día 0 (condición inicial) | 1 | el panel lo marca (`pluvial.cold_start_z`) |
| Solo de lectura: ningún lector del motor la usa | 69 | el panel, con su motivo (L51) |
| Pesos y preferencias por especie (dentro de una tabla que el motor edita entera) | 61 | el panel muestra la tabla; no se edita por entrada (pendiente) |
| Otra especie que la activa: el motor solo lee la fila de la especie activa | 110 | el panel, con su motivo |
| Textos (identificadores, versiones de contrato): la ABI edita números, booleanos y listas | 25 | el panel, de solo lectura |
| Fauna (`wildlife.*`) y tipos de hábitat: no llegan al motor, las lee el pipeline Python | 13 | no aparecen en el panel (pendiente, ver §4) |
| Solo las lee el pipeline Python | 8 | el panel, con su motivo |
| Solo al construir el motor (no en directo) | 7 | el panel, con su motivo |
| Requiere transmisión activa al lanzar (la sonda mide día 0 sin transmisión) | 2 | el panel: se editan con transmisión (no en directo) |
| Otros motivos del motor (identidad del artefacto, lector del GIF, carga de hosts) | 3 | el panel, con su motivo |

Lectura: **todo valor del YAML que el motor recibe tiene motivo visible**; no se edita nada que el motor ignore en silencio.
El motor rechaza, con motivo, todo cambio que no puede aplicar (`edit_refusal` coincide con `change_constant` en las 416
entradas medidas: 0 discrepancias, ver `mal-core/src/mal_core/abm/tests/test_state_capi.cpp`, `ReadConstantsCarriesTheReason...`).

Antes de este trabajo, la interfaz solo ofrecía dos constantes (`species.active.male_daily_survival` y
`transmission.initial_vector_infected_frac`) mediante un campo de texto con lista de sugerencias. Ahora el panel
muestra las 439 con su sección, su unidad, su tipo y su motivo.

## 2. Constantes del YAML

Columnas: la ruta del motor (la del YAML); el tipo que da `read_constants`; el valor del YAML; la unidad y la
descripción (del comentario del YAML, generadas por `mal-ui/tools/gen_constants_meta.py` a `mal-ui/frontend/src/constants-meta.ts`);
el rango declarado; si la ABI la devuelve; si se puede editar en directo y por qué no; si está en el panel; y los
pruebas que la cubren. Las filas que son valores dentro de una tabla (`species.<fila>.weights.*`, `.pref.*`) dicen
en qué tabla están.

| constante | tipo | valor en el YAML | unidad | rango declarado | descripción (comentario del YAML) | ¿la ABI la devuelve? | ¿editable en directo? | motivo si no | ¿en el panel nuevo? | pruebas |
|---|---|---|---|---|---|---|---|---|---|---|
| `adults.daily_mort_basal` | number | 0.87 | prob/día | — | supervivencia basal diaria (nombre histórico `mort` | sí | sí | — | sí | L47 |
| `adults.mort_cap` | number | 0.93 | fracción | 0 a 1 (fracción) | cota superior del clamp de p_d (supervivencia) | sí | sí | — | sí | L47 |
| `adults.mort_floor` | number | 0.6 | fracción | 0 a 1 (fracción) | cota inferior del clamp de p_d (supervivencia) | sí | sí | — | sí | L47 |
| `adults.opt_c` | number | 25.0 | °C | — | centro de la gaussiana de supervivencia (Lardeux) | sí | sí | — | sí | L47 |
| `adults.sigma_c` | number | 15.0 | °C | — | ancho térmico de la gaussiana (Lardeux) | sí | sí | — | sí | L47 |
| `aquatic_stages.egg_daily_mort` | number | 0.08 | 1/día | — | mortalidad diaria de huevo | sí | sí | — | sí | L47 |
| `aquatic_stages.last_larval_instar` | integer | 4 | instar | — | último instar larvario (L4) | sí | sí | — | sí | L47 |
| `aquatic_stages.pupa_daily_mort` | number | 0.05 | 1/día | — | mortalidad diaria de pupa | sí | sí | — | sí | L47 |
| `aquatic_stages.salinity_missing_psu` | number | 0.0 | psu | — | sin datos ⇒ agua dulce (UNA clave para 6 sitios) | sí | sí | — | sí | L47 |
| `aquatic_stress.desicc_base_daily` | number | 0.1 | 1/día | — | techo diario del ramp de desecación | sí | sí | — | sí | L47 |
| `aquatic_stress.desicc_grace_days` | number | 5.0 | días | — | días secos de gracia antes de desecar | sí | sí | — | sí | L47 |
| `aquatic_stress.desicc_late_daily` | number | 0.5 | 1/día | — | mortalidad diaria de L3–L4 y pupas tras la gracia [EP] | sí | sí | — | sí | L47 |
| `aquatic_stress.desicc_late_grace_days` | number | 1.0 | días | — | días secos de gracia de L3–L4 y pupas [EP] (plan charcas-individuales, TP §5) | sí | sí | — | sí | L47 |
| `aquatic_stress.desicc_ramp_decay` | number | 0.3 | 1/día | — | exponente del ramp de desecación | sí | sí | — | sí | L47 |
| `aquatic_stress.vulnerable_instar_max` | integer | 2 | instar | — | último instar vulnerable a desecación (EGG + L1 + L2) | sí | sí | — | sí | L47 |
| `cohort.merge_lnp_tolerance` | number | 0.05 | adimensional | — | diferencia máxima de ln p para fusionar subcohortes [EP] | sí | sí | — | sí | L47 |
| `cohort.merge_tolerance` | number | 0.02 | fracción de etapa | 0 a 1 (fracción) | δ_fus: diferencia máxima de desarrollo para fusionar subcohortes [EP] | sí | sí | — | sí | L47 |
| `contracts.cogs_state` | string | 5.0 | string | — | contrato del state COG + sidecar (wire.hpp): una banda, adult_cell_count | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `contracts.env_nc` | string | 3.0 | string | — | contrato del env NC (entrada habitat | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `contracts.habitat` | string | 5.0 | string | — | contrato del artefacto de fracciones por clase a 100 m y del registro de charcas (plan charcas-individuales) | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `dispersal.flight_hour` | integer | 20 | h | — | hora de set_current_hour para el vuelo | sí | sí | — | sí | L47 |
| `dispersal.night_end_hour` | integer | 6 | h | — | fin exclusivo | sí | sí | — | sí | L47 |
| `dispersal.night_start_hour` | integer | 18 | h | — | inicio de la ventana nocturna (dispersión eólica/multirate) | sí | sí | — | sí | L47 |
| `dispersal.wind_flight_hours` | number | 4.0 | h | — | duración del vuelo eólico (Huestis 2019: transporte nocturno | sí | sí | — | sí | L47 |
| `dispersal.wind_migration_prob` | number | 0.05 | 1/día | — | probabilidad diaria de migración eólica | sí | sí | — | sí | L47 |
| `dispersal.wind_self_speed_ms` | number | 1.0 | m/s | — | velocidad propia añadida al viento | sí | sí | — | sí | L47 |
| `dispersal.wind_survival` | number | 0.85 | fracción | 0 a 1 (fracción) | supervivencia durante migración eólica (Sanogo 2021: alta supervivencia en ensayo de altitud | sí | sí | — | sí | L47 |
| `eip.base_c` | number | 16.0 | °C | — | piso térmico del modelo de grados-día | sí | sí | — | sí | L47 |
| `eip.threshold_gd` | number | 110.0 | grados-día | — | cota de infectividad del EIP | sí | sí | — | sí | L47 |
| `geodesy.earth_radius_m` | number | 6371008.8 | m | — | radio medio WGS84 (el lado vivo es el C++, wire.hpp) | sí | no | the constant is read only while the engine is built | sí | L47 |
| `geodesy.metres_per_deg_lat` | number | 111195.08023353292 | m/° | — | = π·R/180 exacto (el loader valida la | sí | no | no reader of it reaches the state or an output | sí | L51 (panel); L47 |
| `gonotrophic.cycle_duration_days` | number | 2.0 | días | — | maduración tras el primer ciclo (redondeo ceil) | sí | sí | — | sí | L47 |
| `gonotrophic.egg_batch_max` | integer | 170 | huevos | — | cota superior del lote | sí | sí | — | sí | L47 |
| `gonotrophic.egg_batch_mean` | integer | 120 | huevos | — | media del draw binomial | sí | sí | — | sí | L47 |
| `gonotrophic.egg_batch_min` | integer | 30 | huevos | — | cota inferior del lote (solo sorteos positivos | sí | sí | — | sí | L47 |
| `gonotrophic.egg_batch_n` | integer | 240 | ensayos | — | n del draw binomial | sí | sí | — | sí | L47 |
| `gonotrophic.feeding_success_rate` | number | 0.825 | fracción | 0 a 1 (fracción) | PROBING→BLOOD_FED | sí | no | read by the Python pipeline, not by the engine | sí | L47 |
| `gonotrophic.first_cycle_days` | number | 4.0 | días | — | maduración del primer ciclo (ceil) | sí | sí | — | sí | L47 |
| `gonotrophic.resting_duration_days` | number | 0.5 | días | — | BLOOD_FED→RESTING (redondeo int) | sí | sí | — | sí | L47 |
| `gonotrophic.require_insemination` | boolean | true | — | — | una hembra sin inseminar que se alimenta vuelve a HOST_SEEKING (sin lote de huevos) | sí | sí | — | sí | L47 |
| `habitat_types.dynamics.crop_pluvial` | string | pluvial | categórico | — | cultivo estacional (lluvia) | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `habitat_types.dynamics.open_pluvial` | string | pluvial | categórico | — | agua abierta estacional (lluvia) | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `habitat_types.dynamics.surface_persistent` | string | persistent | categórico | — | agua superficial permanente | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `habitat_types.dynamics.urban_persistent` | string | persistent | categórico | — | superficie construida permanente | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `habitat_types.dynamics.wetland_persistent` | string | persistent | categórico | — | humedal/manglar permanente | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `habitat_types.dynamics.wetland_pluvial` | string | pluvial | categórico | — | humedal estacional (lluvia) | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `habitat_types.types` | no listada | [surface_persistent, wetland_persistent, urban_persistent, wetland_pluvial, open_pluvial, crop_pluvial] | — | — | — | no (no llega al motor) | no | lo lee solo el pipeline Python (validación, mapa de fauna); el motor no recibe esta clave | no | L47 |
| `host_seeking.animal_jump_radius_m` | number | 50.0 | m | — | radio del salto hacia el animal en la fase 2 (disco uniforme) | sí | sí | — | sí | L47 |
| `host_seeking.animal_ratio_reference` | number | 0.406 | adimensional | — | r̄: razón animales/personas de referencia (AOI de calibración, celdas pobladas, sin wildlife_host_proxy) del multiplicador m = r_c/r̄ [EP] | sí | sí | — | sí | L47 |
| `host_seeking.animal_search_radius_m` | number | 50.0 | m | — | R_a: radio de búsqueda de animal de la hembra sin personas (D-F, λ = ρ·π·R_a²) | sí | sí | — | sí | L47 |
| `host_seeking.heuristic_mode` | string | approx | categórico | — | modo de la heurística de la fase 1: "approx" (modelo q entrenado) u "oracle" (cascada completa) | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `host_seeking.indoor_attraction_add` | number | 0.72 | adimensional | — | +(valor·indoor_fraction) | sí | no | only read by the host-weighted seeding (--seeding-mode host-weighted with a hosts landscape), which runs once when the engine is built | sí | L47 |
| `host_seeking.indoor_fraction_rural` | number | 0.3 | fracción | 0 a 1 (fracción) | endofilia rural | sí | no | only read by the host-weighted seeding (--seeding-mode host-weighted with a hosts landscape), which runs once when the engine is built | sí | L47 |
| `host_seeking.indoor_fraction_urban` | number | 0.72 | fracción | 0 a 1 (fracción) | endofilia urbana (An | sí | no | only read by the host-weighted seeding (--seeding-mode host-weighted with a hosts landscape), which runs once when the engine is built | sí | L47 |
| `host_seeking.starvation_days` | integer | 7 | días | — | inanición máxima sin hospedador antes de morir | sí | sí | — | sí | L47 |
| `host_seeking.urbanicity_add` | number | 0.2 | adimensional | — | +(valor·urbanicity) | sí | no | only read by the host-weighted seeding (--seeding-mode host-weighted with a hosts landscape), which runs once when the engine is built | sí | L47 |
| `ingest.cell_size_hint_m` | number | 1000.0 | m | — | resolución por defecto del hint de celda | sí | no | the default cell size of the AOI and the command line: the grid is built with the resolution of the AOI when the engine is built | sí | L47 |
| `ingest.coastline_buffer_m` | number | 2000.0 | m | — | ancho de la BANDA COSTERA (aguas someras que | sí | no | read by the Python pipeline, not by the engine | sí | L47 |
| `ingest.coastline_resolution` | string | f | GSHHG | — | resolución del shapefile: c/l/i/h/f | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `ingest.fill_frac_valid_max` | number | 0.5 | fracción | 0 a 1 (fracción) | celda válida si su fracción NoData es menor que este tope | sí | no | read by the Python pipeline, not by the engine | sí | L47 |
| `ingest.grid_degrees_step_max` | integer | 1 | ° | — | paso máximo implícito al reconstruir rejillas en grados | sí | no | read by the Python pipeline, not by the engine | sí | L47 |
| `ingest.land_mask_threshold` | number | 0.5 | fracción | 0 a 1 (fracción) | umbral de la máscara de tierra | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `ingest.min_dilation_radius_cells` | integer | 1 | celdas | — | radio mínimo de dilatación de la máscara | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `ingest.nc_compression_level` | integer | 4 | nivel | — | compresión zlib del NC (config de fichero, no modelo) | sí | no | read by the Python pipeline, not by the engine | sí | L47 |
| `ingest.nodata_sentinel` | number | -9999.0 | float | — | sentinel NoData congelado (COGs C++ ⇄ relectura py atol=1.0) | sí | sí | — | sí | L47 |
| `ingest.nodata_sentinel_int` | integer | -9999 | int | — | mirror int del sentinel (label-mode | sí | no | read by the Python pipeline, not by the engine | sí | L47 |
| `ingest.ocean_mask_threshold` | number | 0.5 | fracción | 0 a 1 (fracción) | umbral de la máscara de océano | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `ingest.residential_from_indoor_frac` | number | 0.8 | fracción | 0 a 1 (fracción) | host_landscape: residential = | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `ingest.sea_water_floor` | number | 0.05 | fracción | 0 a 1 (fracción) | land_frac por debajo de este umbral = agua | sí | no | read by the Python pipeline, not by the engine | sí | L47 |
| `ingest.valid_count_epsilon` | number | 1e-09 | cuentas | — | tolerancia para considerar cero el conteo válido | sí | no | read by the Python pipeline, not by the engine | sí | L47 |
| `integration.directed_flight_budget_h` | number | 0.4856 | h | — | DERIVADO: 590 m / flight_speed_ms / 3600 | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `integration.dt_olfactory_s` | number | 0.25 | s | — | paso del micro-integrador en la banda olfativa [EP] | sí | sí | — | sí | L47 |
| `integration.dt_terminal_s` | number | 0.04 | s | — | paso del micro-integrador terminal (25 Hz, Nyquist sobre el giro de 0,08 s) [EP] | sí | sí | — | sí | L47 |
| `integration.landing_speed_hold_s` | number | 3.0 | s | — | tiempo que se mantiene el gate de aterrizaje (Hinze 2021) [P] | sí | sí | — | sí | L47 |
| `integration.landing_speed_mm_s` | number | 50.0 | mm/s | — | velocidad máxima del gate de aterrizaje (Hinze 2021) [P] | sí | no | does not drive the dynamics: the speed gate is not implemented; it only enters the cascade parameter hash that validates the loaded round model | sí | L47 |
| `integration.phase_duration_hours` | list | [12.0, 4.0, 6.0, 2.0] | h | — | duración de las fases [DAY, EVENING, NIGHT, DAWN] | sí | sí | — | sí | L47 |
| `integration.plume_memory_s` | number | 0.7 | s | — | memoria de la pluma por defecto (Cummins 2012) | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `larva.capacity_per_m2` | number | 1605.0 | larvas/m² | — | κ: capacidad por área | sí | sí | — | sí | L47 |
| `larva.survival_s0` | number | 0.532 | fracción | 0 a 1 (fracción) | supervivencia basal hasta pupa de la Beverton-Holt de fase completa | sí | sí | — | sí | L47 |
| `mating.local_swarm_male_offer_factor` | number | 0.0 | fracción | 0 a 1 (fracción) | factor de oferta masculina de un enjambre local sin marcador (Kaiser 2021) [EP] | sí | no | only read by the configuration validation: no reader of it reaches the state or an output | sí | L47 |
| `mating.male_detection_q` | number | 0.00706 | probabilidad por macho y hembra | — | capacidad de detección del macho sobre una hembra que llega al enjambre | sí | sí | — | sí | L47 |
| `mating.male_female_detection_distance_m` | number | 0.2 | m | — | distancia a la que un macho detecta a una hembra en vuelo (detección auditiva de pareja, de cerca) | sí | no | only read by the configuration validation: no reader of it reaches the state or an output | sí | L47 |
| `mating.male_females_per_night_max` | integer | 3 | hembras/macho/noche | — | máximo de hembras por macho y noche | sí | sí | — | sí | L47 |
| `mating.male_swarm_reference_size` | number | 100.0 | machos/enjambre | — | tamaño de referencia de la ley de eficiencia [EP] | sí | sí | — | sí | L47 |
| `mating.p_mate_male_fraction` | number | 0.072 | fracción | 0 a 1 (fracción) | RESERVADA: sin consumidor desde la regla de detección (plan §8.1) | sí | no | only read by the configuration validation: no reader of it reaches the state or an output | sí | L47 |
| `mating.p_mate_pairs_per_individual` | number | 0.167 | pares/individuo | — | pares por individuo de ambos sexos y enjambre | sí | no | only read by the configuration validation: no reader of it reaches the state or an output | sí | L47 |
| `mating.p_mate_size_exponent` | number | 0.0 | adimensional | — | RESERVADA: sin consumidor desde la regla de detección | sí | no | only read by the configuration validation: no reader of it reaches the state or an output | sí | L47 |
| `mating.pairs_intercept` | number | 4.1 | cópulas/enjambre | — | intercepto de la regresión cópulas = 4,1 + 0,072·machos | sí | no | only read by the configuration validation: no reader of it reaches the state or an output | sí | L47 |
| `mating.pairs_per_male_slope` | number | 0.072 | cópulas/macho/noche | — | pendiente de cópulas por enjambre frente a machos | sí | no | only read by the configuration validation: no reader of it reaches the state or an output | sí | L47 |
| `mating.swarm_attraction_size_exponent` | number | 0.0 | adimensional | — | β de (M/male_swarm_reference_size)^β sobre w_enjambre (etapa 8c) | sí | sí | — | sí | L47 |
| `mating.swarm_attraction_weight` | number | 1.0 | adimensional | — | w_enjambre de la ruleta frente a pref.human en empate de tramo (etapa 8c) | sí | sí | — | sí | L47 |
| `mating.swarm_capture_radius_m` | number | 0.7 | m | — | zona de presencia y de aterrizaje del macho y la hembra: Z = swarm_radius_m + male_female_detection_distance_m (0,5 + 0,2) | sí | sí | — | sí | L47 |
| `mating.swarm_markers_per_km2` | number | 775.0 | enjambres/km² | — | densidad general del campo de sitios, uniforme en el AOI | sí | sí | — | sí | L47 |
| `mating.swarm_markers_source` | string | engineering prior | string | — | procedencia del campo de sitios | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `mating.swarm_min_separation_m` | number | 0.0 | m | — | separación mínima entre marcadores | sí | sí | — | sí | L47 |
| `mating.swarm_olfactory_radius_m` | number | 30.0 | m | — | tramo olfativo del enjambre en la cascada de vuelo de la hembra (§4.1, etapa 8c) | sí | sí | — | sí | L47 |
| `mating.swarm_radius_m` | number | 0.5 | m | — | radio del enjambre que contiene al 95 % de los machos (envolvente, no el radio medio) | sí | no | only read by the configuration validation: no reader of it reaches the state or an output | sí | L47 |
| `mating.swarm_size_peak_max_observed` | number | 940.0 | machos | — | máximo observado del tamaño pico | sí | sí | — | sí | L47 |
| `mating.swarm_size_peak_mean` | number | 240.0 | machos | — | media del tamaño pico de enjambre | sí | sí | — | sí | L47 |
| `mating.swarm_size_peak_sd` | number | 188.0 | machos | — | desviación típica del tamaño pico de enjambre | sí | sí | — | sí | L47 |
| `mating.swarm_visual_radius_m` | number | 10.0 | m | — | tramo visual del enjambre en la cascada (§4.1, etapa 8c) | sí | sí | — | sí | L47 |
| `mobility.indoor_fraction.DAWN` | number | 0.97 | fracción | 0 a 1 (fracción) | 0,03 fuera de la vivienda (media de 04-06 h) [P] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `mobility.indoor_fraction.DAY` | number | 0.53 | fracción | 0 a 1 (fracción) | sólo se observaron 06-07 h (0,24 fuera) y 17-18 h (0,70 fuera): media 0,47 fuera [I, débil] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `mobility.indoor_fraction.EVENING` | number | 0.76 | fracción | 0 a 1 (fracción) | 0,24 fuera de la vivienda (media de 18-22 h) [P] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `mobility.indoor_fraction.NIGHT` | number | 0.99 | fracción | 0 a 1 (fracción) | 0,005 fuera de la vivienda (media de 22-04 h) [P] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `mobility.male_fraction_default` | number | 0.5 | fracción | 0 a 1 (fracción) | fracción de hombres si la celda no tiene dato de WorldPop (host_static.nc sin human_male_fraction) [EP] | sí | no | with a hosts landscape the sex comes from the landscape | sí | L47 |
| `mobility.out_fraction.DAWN.female` | number | 0.07 | fracción de mujeres | 0 a 1 (fracción) | Odero 2024, fig | sí | sí | — | sí | L47 |
| `mobility.out_fraction.DAWN.male` | number | 0.07 | fracción de hombres | 0 a 1 (fracción) | ídem [P] | sí | sí | — | sí | L47 |
| `mobility.out_fraction.DAY.female` | number | 0.17 | fracción de mujeres | 0 a 1 (fracción) | punto medio 0,20 entre Searle (0,15) y Hast (0,25), repartido por sexo con el cociente 3,5 h / 2,5 h de Hast [I] | sí | sí | — | sí | L47 |
| `mobility.out_fraction.DAY.male` | number | 0.23 | fracción de hombres | 0 a 1 (fracción) | ídem [I] | sí | sí | — | sí | L47 |
| `mobility.out_fraction.EVENING.female` | number | 0.23 | fracción de mujeres | 0 a 1 (fracción) | Odero 2024, fig | sí | sí | — | sí | L47 |
| `mobility.out_fraction.EVENING.male` | number | 0.31 | fracción de hombres | 0 a 1 (fracción) | Odero 2024, fig | sí | sí | — | sí | L47 |
| `mobility.out_fraction.NIGHT.female` | number | 0.06 | fracción de mujeres | 0 a 1 (fracción) | Odero 2024, fig | sí | sí | — | sí | L47 |
| `mobility.out_fraction.NIGHT.male` | number | 0.06 | fracción de hombres | 0 a 1 (fracción) | ídem [P] | sí | sí | — | sí | L47 |
| `mobility.out_radius_person_m` | number | 1000.0 | m | — | radio R del disco uniforme del desplazamiento fijo de cada persona (D-3 A, desplazamiento medio 2R/3 = 667 m) | sí | sí | — | sí | L47 |
| `oviposition.edge_weight` | number | 0.3 | adimensional | — | peso de una charca abierta a distancia r_p respecto de la de distancia 0 | sí | sí | — | sí | L47 |
| `oviposition.none_weight` | number | 0.3 | adimensional | — | peso W_0 de la opción "ninguna", en la escala de w_tipo/w_max [EP] | sí | sí | — | sí | L47 |
| `oviposition.perception_radius_m` | number | 70.0 | m | — | radio de percepción de charcas de la hembra grávida | sí | sí | — | sí | L47 |
| `oviposition.timeout_days` | integer | 7 | días | — | timeout de búsqueda de criadero | sí | sí | — | sí | L47 |
| `pluvial.cold_start_z` | number | 0.0 | adimensional | — | z inicial de arranque/warm-up | sí | sí | solo antes del día 0 (condición inicial) | sí | L47 |
| `pluvial.delta_days` | number | 1.0 | días | — | paso temporal normal | sí | sí | — | sí | L47 |
| `pluvial.dry_memory_days` | number | 5.0 | días | — | τ_ref de memoria seca (único espejo 1:1 correcto) | sí | sí | — | sí | L47 |
| `pluvial.rain_scale_mm` | number | 2.5 | mm | — | escala de lluvia del relleno pluvial (valor del motor | sí | sí | — | sí | L47 |
| `pools.area_ln_mu` | number | 1.34 | ln m² | — | media de ln A (mediana 3,8 m²) | sí | sí | — | sí | L47 |
| `pools.area_ln_sigma` | number | 1.5 | ln m² | — | desviación de ln A | sí | sí | — | sí | L47 |
| `pools.area_max_m2` | number | 100.0 | m² | — | área máxima de una charca aleatoria [EP] | sí | sí | — | sí | L47 |
| `pools.area_min_m2` | number | 0.02 | m² | — | área mínima (recipiente de Ø 16 cm de Paaijmans) [EP] | sí | sí | — | sí | L47 |
| `pools.area_xi_correlation` | number | 0.9 | adimensional | — | ρ_c: correlación gaussiana entre el percentil del área y el umbral ξ [EP] | sí | sí | — | sí | L47 |
| `pools.block_degrees` | number | 0.0009 | grados | — | lado del bloque de generación (≈100 m) [EP] | sí | no | the block size is the identity of the artefact: the pools are generated on its blocks | sí | L47 |
| `pools.n0_per_km2` | number | 800.0 | sitios/km² | — | densidad de sitios candidatos | sí | sí | — | sí | L47 |
| `pools.shoreline_width_m` | number | 0.5 | m | — | ancho de la franja de orilla que es hábitat de cría en el agua permanente | sí | sí | — | sí | L47 |
| `pools.water_block_min_fraction` | number | 0.01 | fracción | 0 a 1 (fracción) | fracción mínima de agua o humedal del bloque para crear la charca permanente [EP] | sí | sí | — | sí | L47 |
| `rain_loss.egg_ratio` | number | 0.0 | adimensional | — | pérdida relativa de huevos (sin datos) [EP] | sí | sí | — | sí | L47 |
| `rain_loss.l_max` | number | 0.49 | fracción | 0 a 1 (fracción) | ℓ_max: mediana de la región de tools/calibrate_rain_loss.py (estable entre semillas) | sí | sí | — | sí | L47 |
| `rain_loss.pupa_ratio` | number | 0.0 | adimensional | — | pérdida relativa de pupas (sin datos) [EP] | sí | sí | — | sí | L47 |
| `rain_loss.q_ref` | number | 11.98 | mm | — | Q_ref: mediana de la región, como l_max (mediana de cada parámetro | sí | sí | — | sí | L47 |
| `rain_loss.stage_ratio_l1` | number | 1.0 | adimensional | — | pérdida relativa de L1 [A] | sí | sí | — | sí | L47 |
| `rain_loss.stage_ratio_l2` | number | 0.76 | adimensional | — | pérdida relativa de L2 (interpolada) [EP] | sí | sí | — | sí | L47 |
| `rain_loss.stage_ratio_l3` | number | 0.51 | adimensional | — | pérdida relativa de L3 (interpolada) [EP] | sí | sí | — | sí | L47 |
| `rain_loss.stage_ratio_l4` | number | 0.27 | adimensional | — | pérdida relativa de L4 (4,8/17,5, Paaijmans 2007) [A] | sí | sí | — | sí | L47 |
| `species.arabiensis.activity_weights` | list | [0.02, 0.1, 0.8, 0.08] | fracción | 0 a 1 (fracción) | actividad por fase DAY/EVENING/NIGHT/DAWN (Σ=1.00) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.aestivation_supported` | boolean | true | booleano | — | la especie estiva (arresto ovárico) | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.arabiensis.anemotaxis_deviation_deg` | number | 30.0 | ° | — | desviación máxima respecto a la dirección contra el viento (± grados) [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.anemotaxis_rule` | string | upwind | categórico | — | regla de orientación respecto al viento (contra el viento) [EP] | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `species.arabiensis.arrested_daily_survival` | number | 0.986 | 1/día | 0 a 1 | supervivencia diaria en arresto ovárico | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.arabiensis.blood_meal_refractory_days` | number | 0.5 | días | — | ventana postprandial tras alcanzar el objetivo [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.arabiensis.blood_meal_size_ul` | number | 0.3 | µL | — | media del volumen tomado por comida [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.arabiensis.blood_meal_target_ul` | number | 0.5 | µL | — | objetivo de una comida completa [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.arabiensis.casting_angle_deg` | number | 90.0 | ° | — | transversalidad del casting respecto al viento (90 ± 30) [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.casting_probability` | number | 0.1 | 1/paso de rastreo | — | probabilidad de perder la pluma y pasar a casting [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.co2_activation_radius_m` | number | 100.0 | m | — | radio de activación por CO₂ (tramo ACTIVACIÓN de la cascada) [P] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.daily_move_capacity_m` | number | 590.0 | m | — | longitud máxima de trayectoria diaria (MDTpD), no desplazamiento neto | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.directed_flight_budget_h` | number | 0.4856 | h | — | DERIVADO: daily_move_capacity_m / flight_speed_ms / 3600 | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.eggs_per_ul` | number | 223.0 | huevos/µL | — | huevos por µL de sangre acumulada | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.arabiensis.exploration_range_m` | number | 100.0 | m | — | radio del disco de exploración (>= co2_activation_radius_m) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.exploration_step_correlation` | number | 0.5 | adimensional | — | correlación paso–paso del paseo de exploración [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.exploration_step_m` | number | 50.0 | m | — | longitud nominal del paso del paseo de exploración [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.first_cycle_target_ul` | number | 0.8 | µL | — | objetivo de la primera comida (> blood_meal_target_ul: hacen falta dos comidas) [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.arabiensis.flight_speed_ms` | number | 0.3375 | m/s | — | velocidad propia de vuelo en busca | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.male_daily_survival` | number | 0.773 | 1/día | 0 a 1 | supervivencia diaria del macho (0,773 ± 0,094, Epopa et al | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.male_ratio` | number | 0.5 | fracción | 0 a 1 (fracción) | fracción de machos al emerger | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.meal_size_min_ul` | number | 0.1 | µL | — | volumen mínimo de una comida válida [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.arabiensis.olfactory_radius_m` | number | 50.0 | m | — | radio de rastreo olfativo de la pluma | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.p_animal` | number | 0.68 | fracción | 0 a 1 (fracción) | P_animal (fase 2) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.plume_memory_s` | number | 0.7 | s | — | memoria de la pluma (segmentos de cast, Cummins 2012) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.pref.cattle` | list | 0.2 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.arabiensis.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.arabiensis.pref.goat` | list | 0.15 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.arabiensis.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.arabiensis.pref.human` | list | 0.5 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.arabiensis.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.arabiensis.pref.sheep` | list | 0.1 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.arabiensis.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.arabiensis.pref.wildlife` | list | 0.05 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.arabiensis.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.arabiensis.salinity_hi_tol_ppt` | number | 15.0 | psu | — | tolerancia máxima | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.salinity_opt_ppt` | number | 0.0 | psu | — | salinidad óptima (factor = 1) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.salinity_slope` | number | 0.15 | psu⁻¹ | — | decaimiento del factor de salinidad | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.terminal_radius_m` | number | 0.15 | m | — | radio terminal (contacto) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.visual_radius_m` | number | 0.485 | m | — | radio de la banda de aproximación visual | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.weights.crop_pluvial` | list | 0.1 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.arabiensis.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.arabiensis.weights.open_pluvial` | list | 0.55 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.arabiensis.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.arabiensis.weights.surface_persistent` | list | 0.1 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.arabiensis.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.arabiensis.weights.urban_persistent` | list | 0.15 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.arabiensis.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.arabiensis.weights.wetland_persistent` | list | 0.1 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.arabiensis.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.arabiensis.weights.wetland_pluvial` | list | 0.0 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.arabiensis.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.arabiensis.wind_block_threshold_ms` | number | 0.3375 | m/s | — | umbral de bloqueo del avance contra el viento | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.arabiensis.wind_reference` | string | u100/v100 | string | — | variables del campo de viento (100 m AGL, ERA5 6-horario) | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `species.coluzzii.activity_weights` | list | [0.0, 0.255, 0.48, 0.265] | fracción | 0 a 1 (fracción) | perfil horario por fase DAY/EVENING/NIGHT/DAWN (Σ=1.00) | sí | sí | — | sí | L47 |
| `species.coluzzii.aestivation_supported` | boolean | true | booleano | — | la especie estiva (arresto ovárico) | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.coluzzii.anemotaxis_deviation_deg` | number | 30.0 | ° | — | desviación máxima respecto a la dirección contra el viento (± grados) [EP] | sí | sí | — | sí | L47 |
| `species.coluzzii.anemotaxis_rule` | string | upwind | categórico | — | regla de orientación respecto al viento (contra el viento) [EP] | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `species.coluzzii.arrested_daily_survival` | number | 0.986 | 1/día | 0 a 1 | supervivencia diaria en arresto ovárico | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.coluzzii.blood_meal_refractory_days` | number | 0.5 | días | — | ventana postprandial tras alcanzar el objetivo [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.coluzzii.blood_meal_size_ul` | number | 0.3 | µL | — | media del volumen tomado por comida [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.coluzzii.blood_meal_target_ul` | number | 0.5 | µL | — | objetivo de una comida completa [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.coluzzii.casting_angle_deg` | number | 90.0 | ° | — | transversalidad del casting respecto al viento (90 ± 30) [EP] | sí | sí | — | sí | L47 |
| `species.coluzzii.casting_probability` | number | 0.1 | 1/paso de rastreo | — | probabilidad de perder la pluma y pasar a casting [EP] | sí | sí | — | sí | L47 |
| `species.coluzzii.co2_activation_radius_m` | number | 100.0 | m | — | radio de activación por CO₂ (tramo ACTIVACIÓN de la cascada) [P] | sí | sí | — | sí | L47 |
| `species.coluzzii.daily_move_capacity_m` | number | 590.0 | m | — | longitud máxima de trayectoria diaria (MDTpD), no desplazamiento neto | sí | sí | — | sí | L47 |
| `species.coluzzii.directed_flight_budget_h` | number | 0.4856 | h | — | DERIVADO: daily_move_capacity_m / flight_speed_ms / 3600 | sí | sí | — | sí | L47 |
| `species.coluzzii.eggs_per_ul` | number | 223.0 | huevos/µL | — | huevos por µL de sangre acumulada | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.coluzzii.exploration_range_m` | number | 100.0 | m | — | radio del disco de exploración (>= co2_activation_radius_m) | sí | sí | — | sí | L47 |
| `species.coluzzii.exploration_step_correlation` | number | 0.5 | adimensional | — | correlación paso–paso del paseo de exploración [EP] | sí | sí | — | sí | L47 |
| `species.coluzzii.exploration_step_m` | number | 50.0 | m | — | longitud nominal del paso del paseo de exploración [EP] | sí | sí | — | sí | L47 |
| `species.coluzzii.first_cycle_target_ul` | number | 0.8 | µL | — | objetivo de la primera comida (> blood_meal_target_ul: hacen falta dos comidas) [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.coluzzii.flight_speed_ms` | number | 0.3375 | m/s | — | velocidad propia de vuelo en busca | sí | sí | — | sí | L47 |
| `species.coluzzii.male_daily_survival` | number | 0.773 | 1/día | 0 a 1 | supervivencia diaria del macho (0,773 ± 0,094, Epopa et al | sí | sí | — | sí | L34, L36, L42 (como `species.active.male_daily_survival`); L49, L50, L55 (panel); L47 |
| `species.coluzzii.male_ratio` | number | 0.5 | fracción | 0 a 1 (fracción) | fracción de machos al emerger | sí | sí | — | sí | L47 |
| `species.coluzzii.meal_size_min_ul` | number | 0.1 | µL | — | volumen mínimo de una comida válida [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.coluzzii.olfactory_radius_m` | number | 50.0 | m | — | radio de rastreo olfativo de la pluma | sí | sí | — | sí | L47 |
| `species.coluzzii.p_animal` | number | 0.6 | fracción | 0 a 1 (fracción) | P_animal: probabilidad de que una ronda humana se reparta a un animal (fase 2, plan calibracion-picaduras §3) | sí | sí | — | sí | L47 |
| `species.coluzzii.plume_memory_s` | number | 0.7 | s | — | memoria de la pluma (segmentos de cast, Cummins 2012) | sí | sí | — | sí | L47 |
| `species.coluzzii.pref.cattle` | list | 0.005 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.coluzzii.pref`) | sí | — | sí (dentro de su tabla) | L47 |
| `species.coluzzii.pref.goat` | list | 0.003 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.coluzzii.pref`) | sí | — | sí (dentro de su tabla) | L47 |
| `species.coluzzii.pref.human` | list | 0.99 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.coluzzii.pref`) | sí | — | sí (dentro de su tabla) | L47 |
| `species.coluzzii.pref.sheep` | list | 0.001 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.coluzzii.pref`) | sí | — | sí (dentro de su tabla) | L47 |
| `species.coluzzii.pref.wildlife` | list | 0.001 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.coluzzii.pref`) | sí | — | sí (dentro de su tabla) | L47 |
| `species.coluzzii.salinity_hi_tol_ppt` | number | 30.0 | psu | — | tolerancia máxima | sí | sí | — | sí | L47 |
| `species.coluzzii.salinity_opt_ppt` | number | 0.0 | psu | — | salinidad óptima (factor = 1) | sí | sí | — | sí | L47 |
| `species.coluzzii.salinity_slope` | number | 0.08 | psu⁻¹ | — | decaimiento del factor de salinidad | sí | sí | — | sí | L47 |
| `species.coluzzii.terminal_radius_m` | number | 0.15 | m | — | radio terminal (contacto) | sí | sí | — | sí | L47 |
| `species.coluzzii.visual_radius_m` | number | 0.485 | m | — | radio de la banda de aproximación visual | sí | sí | — | sí | L47 |
| `species.coluzzii.weights.crop_pluvial` | list | 0.05 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.coluzzii.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.coluzzii.weights.open_pluvial` | list | 0.25 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.coluzzii.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.coluzzii.weights.surface_persistent` | list | 0.4 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.coluzzii.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.coluzzii.weights.urban_persistent` | list | 0.2 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.coluzzii.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.coluzzii.weights.wetland_persistent` | list | 0.1 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.coluzzii.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.coluzzii.weights.wetland_pluvial` | list | 0.0 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.coluzzii.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.coluzzii.wind_block_threshold_ms` | number | 0.3375 | m/s | — | umbral de bloqueo del avance contra el viento | sí | sí | — | sí | L47 |
| `species.coluzzii.wind_reference` | string | u100/v100 | string | — | variables del campo de viento (100 m AGL, ERA5 6-horario) | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `species.default_species` | string | coluzzii | string | — | fila de especie activa por defecto | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `species.funestus.activity_weights` | list | [0.02, 0.1, 0.8, 0.08] | fracción | 0 a 1 (fracción) | actividad por fase DAY/EVENING/NIGHT/DAWN (Σ=1.00) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.aestivation_supported` | boolean | false | booleano | — | la especie estiva (arresto ovárico) | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.funestus.anemotaxis_deviation_deg` | number | 30.0 | ° | — | desviación máxima respecto a la dirección contra el viento (± grados) [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.anemotaxis_rule` | string | upwind | categórico | — | regla de orientación respecto al viento (contra el viento) [EP] | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `species.funestus.arrested_daily_survival` | number | 0.986 | 1/día | 0 a 1 | supervivencia diaria en arresto ovárico | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.funestus.blood_meal_refractory_days` | number | 0.5 | días | — | ventana postprandial tras alcanzar el objetivo [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.funestus.blood_meal_size_ul` | number | 0.3 | µL | — | media del volumen tomado por comida [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.funestus.blood_meal_target_ul` | number | 0.5 | µL | — | objetivo de una comida completa [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.funestus.casting_angle_deg` | number | 90.0 | ° | — | transversalidad del casting respecto al viento (90 ± 30) [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.casting_probability` | number | 0.1 | 1/paso de rastreo | — | probabilidad de perder la pluma y pasar a casting [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.co2_activation_radius_m` | number | 100.0 | m | — | radio de activación por CO₂ (tramo ACTIVACIÓN de la cascada) [P] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.daily_move_capacity_m` | number | 590.0 | m | — | longitud máxima de trayectoria diaria (MDTpD), no desplazamiento neto | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.directed_flight_budget_h` | number | 0.4856 | h | — | DERIVADO: daily_move_capacity_m / flight_speed_ms / 3600 | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.eggs_per_ul` | number | 223.0 | huevos/µL | — | huevos por µL de sangre acumulada | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.funestus.exploration_range_m` | number | 100.0 | m | — | radio del disco de exploración (>= co2_activation_radius_m) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.exploration_step_correlation` | number | 0.5 | adimensional | — | correlación paso–paso del paseo de exploración [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.exploration_step_m` | number | 50.0 | m | — | longitud nominal del paso del paseo de exploración [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.first_cycle_target_ul` | number | 0.8 | µL | — | objetivo de la primera comida (> blood_meal_target_ul: hacen falta dos comidas) [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.funestus.flight_speed_ms` | number | 0.3375 | m/s | — | velocidad propia de vuelo en busca | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.male_daily_survival` | number | 0.773 | 1/día | 0 a 1 | supervivencia diaria del macho (0,773 ± 0,094, Epopa et al | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.male_ratio` | number | 0.5 | fracción | 0 a 1 (fracción) | fracción de machos al emerger | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.meal_size_min_ul` | number | 0.1 | µL | — | volumen mínimo de una comida válida [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.funestus.olfactory_radius_m` | number | 50.0 | m | — | radio de rastreo olfativo de la pluma | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.p_animal` | number | 0.11 | fracción | 0 a 1 (fracción) | P_animal (fase 2) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.plume_memory_s` | number | 0.7 | s | — | memoria de la pluma (segmentos de cast, Cummins 2012) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.pref.cattle` | list | 0.005 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.funestus.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.funestus.pref.goat` | list | 0.003 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.funestus.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.funestus.pref.human` | list | 0.99 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.funestus.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.funestus.pref.sheep` | list | 0.001 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.funestus.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.funestus.pref.wildlife` | list | 0.001 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.funestus.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.funestus.salinity_hi_tol_ppt` | number | 15.0 | psu | — | tolerancia máxima | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.salinity_opt_ppt` | number | 0.0 | psu | — | salinidad óptima (factor = 1) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.salinity_slope` | number | 0.15 | psu⁻¹ | — | decaimiento del factor de salinidad | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.terminal_radius_m` | number | 0.15 | m | — | radio terminal (contacto) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.visual_radius_m` | number | 0.485 | m | — | radio de la banda de aproximación visual | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.weights.crop_pluvial` | list | 0.05 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.funestus.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.funestus.weights.open_pluvial` | list | 0.1 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.funestus.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.funestus.weights.surface_persistent` | list | 0.45 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.funestus.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.funestus.weights.urban_persistent` | list | 0.1 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.funestus.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.funestus.weights.wetland_persistent` | list | 0.3 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.funestus.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.funestus.weights.wetland_pluvial` | list | 0.0 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.funestus.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.funestus.wind_block_threshold_ms` | number | 0.3375 | m/s | — | umbral de bloqueo del avance contra el viento | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.funestus.wind_reference` | string | u100/v100 | string | — | variables del campo de viento (100 m AGL, ERA5 6-horario) | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `species.gambiae_ss.activity_weights` | list | [0.02, 0.1, 0.8, 0.08] | fracción | 0 a 1 (fracción) | actividad por fase DAY/EVENING/NIGHT/DAWN (Σ=1.00) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.aestivation_supported` | boolean | true | booleano | — | la especie estiva (arresto ovárico) | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.gambiae_ss.anemotaxis_deviation_deg` | number | 30.0 | ° | — | desviación máxima respecto a la dirección contra el viento (± grados) [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.anemotaxis_rule` | string | upwind | categórico | — | regla de orientación respecto al viento (contra el viento) [EP] | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `species.gambiae_ss.arrested_daily_survival` | number | 0.986 | 1/día | 0 a 1 | supervivencia diaria en arresto ovárico | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.gambiae_ss.blood_meal_refractory_days` | number | 0.5 | días | — | ventana postprandial tras alcanzar el objetivo [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.gambiae_ss.blood_meal_size_ul` | number | 0.3 | µL | — | media del volumen tomado por comida [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.gambiae_ss.blood_meal_target_ul` | number | 0.5 | µL | — | objetivo de una comida completa [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.gambiae_ss.casting_angle_deg` | number | 90.0 | ° | — | transversalidad del casting respecto al viento (90 ± 30) [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.casting_probability` | number | 0.1 | 1/paso de rastreo | — | probabilidad de perder la pluma y pasar a casting [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.co2_activation_radius_m` | number | 100.0 | m | — | radio de activación por CO₂ (tramo ACTIVACIÓN de la cascada) [P] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.daily_move_capacity_m` | number | 590.0 | m | — | longitud máxima de trayectoria diaria (MDTpD), no desplazamiento neto | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.directed_flight_budget_h` | number | 0.4856 | h | — | DERIVADO: daily_move_capacity_m / flight_speed_ms / 3600 | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.eggs_per_ul` | number | 223.0 | huevos/µL | — | huevos por µL de sangre acumulada | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.gambiae_ss.exploration_range_m` | number | 100.0 | m | — | radio del disco de exploración (>= co2_activation_radius_m) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.exploration_step_correlation` | number | 0.5 | adimensional | — | correlación paso–paso del paseo de exploración [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.exploration_step_m` | number | 50.0 | m | — | longitud nominal del paso del paseo de exploración [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.first_cycle_target_ul` | number | 0.8 | µL | — | objetivo de la primera comida (> blood_meal_target_ul: hacen falta dos comidas) [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.gambiae_ss.flight_speed_ms` | number | 0.3375 | m/s | — | velocidad propia de vuelo en busca | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.male_daily_survival` | number | 0.773 | 1/día | 0 a 1 | supervivencia diaria del macho (0,773 ± 0,094, Epopa et al | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.male_ratio` | number | 0.5 | fracción | 0 a 1 (fracción) | fracción de machos al emerger | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.meal_size_min_ul` | number | 0.1 | µL | — | volumen mínimo de una comida válida [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.gambiae_ss.olfactory_radius_m` | number | 50.0 | m | — | radio de rastreo olfativo de la pluma | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.p_animal` | number | 0.58 | fracción | 0 a 1 (fracción) | P_animal (fase 2) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.plume_memory_s` | number | 0.7 | s | — | memoria de la pluma (segmentos de cast, Cummins 2012) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.pref.cattle` | list | 0.005 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.gambiae_ss.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.gambiae_ss.pref.goat` | list | 0.003 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.gambiae_ss.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.gambiae_ss.pref.human` | list | 0.99 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.gambiae_ss.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.gambiae_ss.pref.sheep` | list | 0.001 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.gambiae_ss.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.gambiae_ss.pref.wildlife` | list | 0.001 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.gambiae_ss.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.gambiae_ss.salinity_hi_tol_ppt` | number | 20.0 | psu | — | tolerancia máxima | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.salinity_opt_ppt` | number | 0.0 | psu | — | salinidad óptima (factor = 1) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.salinity_slope` | number | 0.12 | psu⁻¹ | — | decaimiento del factor de salinidad (más abrupto que coluzzii) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.terminal_radius_m` | number | 0.15 | m | — | radio terminal (contacto) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.visual_radius_m` | number | 0.485 | m | — | radio de la banda de aproximación visual | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.weights.crop_pluvial` | list | 0.1 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.gambiae_ss.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.gambiae_ss.weights.open_pluvial` | list | 0.65 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.gambiae_ss.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.gambiae_ss.weights.surface_persistent` | list | 0.05 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.gambiae_ss.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.gambiae_ss.weights.urban_persistent` | list | 0.15 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.gambiae_ss.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.gambiae_ss.weights.wetland_persistent` | list | 0.05 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.gambiae_ss.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.gambiae_ss.weights.wetland_pluvial` | list | 0.0 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.gambiae_ss.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.gambiae_ss.wind_block_threshold_ms` | number | 0.3375 | m/s | — | umbral de bloqueo del avance contra el viento | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.gambiae_ss.wind_reference` | string | u100/v100 | string | — | variables del campo de viento (100 m AGL, ERA5 6-horario) | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `species.melas.activity_weights` | list | [0.02, 0.1, 0.8, 0.08] | fracción | 0 a 1 (fracción) | actividad por fase DAY/EVENING/NIGHT/DAWN (Σ=1.00) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.aestivation_supported` | boolean | false | booleano | — | la especie estiva (arresto ovárico) | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.melas.anemotaxis_deviation_deg` | number | 30.0 | ° | — | desviación máxima respecto a la dirección contra el viento (± grados) [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.anemotaxis_rule` | string | upwind | categórico | — | regla de orientación respecto al viento (contra el viento) [EP] | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `species.melas.arrested_daily_survival` | number | 0.986 | 1/día | 0 a 1 | supervivencia diaria en arresto ovárico | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.melas.blood_meal_refractory_days` | number | 0.5 | días | — | ventana postprandial tras alcanzar el objetivo [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.melas.blood_meal_size_ul` | number | 0.3 | µL | — | media del volumen tomado por comida [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.melas.blood_meal_target_ul` | number | 0.5 | µL | — | objetivo de una comida completa [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.melas.casting_angle_deg` | number | 90.0 | ° | — | transversalidad del casting respecto al viento (90 ± 30) [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.casting_probability` | number | 0.1 | 1/paso de rastreo | — | probabilidad de perder la pluma y pasar a casting [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.co2_activation_radius_m` | number | 100.0 | m | — | radio de activación por CO₂ (tramo ACTIVACIÓN de la cascada) [P] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.daily_move_capacity_m` | number | 590.0 | m | — | longitud máxima de trayectoria diaria (MDTpD), no desplazamiento neto | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.directed_flight_budget_h` | number | 0.4856 | h | — | DERIVADO: daily_move_capacity_m / flight_speed_ms / 3600 | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.eggs_per_ul` | number | 223.0 | huevos/µL | — | huevos por µL de sangre acumulada | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.melas.exploration_range_m` | number | 100.0 | m | — | radio del disco de exploración (>= co2_activation_radius_m) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.exploration_step_correlation` | number | 0.5 | adimensional | — | correlación paso–paso del paseo de exploración [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.exploration_step_m` | number | 50.0 | m | — | longitud nominal del paso del paseo de exploración [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.first_cycle_target_ul` | number | 0.8 | µL | — | objetivo de la primera comida (> blood_meal_target_ul: hacen falta dos comidas) [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.melas.flight_speed_ms` | number | 0.3375 | m/s | — | velocidad propia de vuelo en busca | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.male_daily_survival` | number | 0.773 | 1/día | 0 a 1 | supervivencia diaria del macho (0,773 ± 0,094, Epopa et al | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.male_ratio` | number | 0.5 | fracción | 0 a 1 (fracción) | fracción de machos al emerger | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.meal_size_min_ul` | number | 0.1 | µL | — | volumen mínimo de una comida válida [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.melas.olfactory_radius_m` | number | 50.0 | m | — | radio de rastreo olfativo de la pluma | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.p_animal` | number | 0.01 | fracción | 0 a 1 (fracción) | P_animal (fase 2) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.plume_memory_s` | number | 0.7 | s | — | memoria de la pluma (segmentos de cast, Cummins 2012) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.pref.cattle` | list | 0.005 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.melas.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.melas.pref.goat` | list | 0.003 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.melas.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.melas.pref.human` | list | 0.99 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.melas.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.melas.pref.sheep` | list | 0.001 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.melas.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.melas.pref.wildlife` | list | 0.001 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.melas.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.melas.salinity_hi_tol_ppt` | number | 38.0 | psu | — | tolerancia máxima (sobre marine PSD) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.salinity_opt_ppt` | number | 0.0 | psu | — | salinidad óptima (factor = 1) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.salinity_slope` | number | 0.02 | psu⁻¹ | — | decaimiento más suave de todas las filas | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.terminal_radius_m` | number | 0.15 | m | — | radio terminal (contacto) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.visual_radius_m` | number | 0.485 | m | — | radio de la banda de aproximación visual | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.weights.crop_pluvial` | list | 0.05 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (= neutral) | sí (dentro de `species.melas.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.melas.weights.open_pluvial` | list | 0.4 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (= neutral) | sí (dentro de `species.melas.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.melas.weights.surface_persistent` | list | 0.25 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (= neutral) | sí (dentro de `species.melas.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.melas.weights.urban_persistent` | list | 0.15 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (= neutral) | sí (dentro de `species.melas.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.melas.weights.wetland_persistent` | list | 0.15 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (= neutral) | sí (dentro de `species.melas.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.melas.weights.wetland_pluvial` | list | 0.0 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (= neutral) | sí (dentro de `species.melas.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.melas.wind_block_threshold_ms` | number | 0.3375 | m/s | — | umbral de bloqueo del avance contra el viento | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.melas.wind_reference` | string | u100/v100 | string | — | variables del campo de viento (100 m AGL, ERA5 6-horario) | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `species.neutral.weights.crop_pluvial` | list | 0.05 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.neutral.weights`) | sí | — | sí (dentro de su tabla) | L47 |
| `species.neutral.weights.open_pluvial` | list | 0.4 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.neutral.weights`) | sí | — | sí (dentro de su tabla) | L47 |
| `species.neutral.weights.surface_persistent` | list | 0.25 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.neutral.weights`) | sí | — | sí (dentro de su tabla) | L47 |
| `species.neutral.weights.urban_persistent` | list | 0.15 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.neutral.weights`) | sí | — | sí (dentro de su tabla) | L47 |
| `species.neutral.weights.wetland_persistent` | list | 0.15 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.neutral.weights`) | sí | — | sí (dentro de su tabla) | L47 |
| `species.neutral.weights.wetland_pluvial` | list | 0.0 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (Σ=1.00) | sí (dentro de `species.neutral.weights`) | sí | — | sí (dentro de su tabla) | L47 |
| `species.stephensi.activity_weights` | list | [0.02, 0.1, 0.8, 0.08] | fracción | 0 a 1 (fracción) | actividad por fase DAY/EVENING/NIGHT/DAWN (Σ=1.00) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.aestivation_supported` | boolean | false | booleano | — | la especie estiva (arresto ovárico) | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.stephensi.anemotaxis_deviation_deg` | number | 30.0 | ° | — | desviación máxima respecto a la dirección contra el viento (± grados) [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.anemotaxis_rule` | string | upwind | categórico | — | regla de orientación respecto al viento (contra el viento) [EP] | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `species.stephensi.arrested_daily_survival` | number | 0.986 | 1/día | 0 a 1 | supervivencia diaria en arresto ovárico | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.stephensi.blood_meal_refractory_days` | number | 0.5 | días | — | ventana postprandial tras alcanzar el objetivo [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.stephensi.blood_meal_size_ul` | number | 0.3 | µL | — | media del volumen tomado por comida [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.stephensi.blood_meal_target_ul` | number | 0.5 | µL | — | objetivo de una comida completa [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.stephensi.casting_angle_deg` | number | 90.0 | ° | — | transversalidad del casting respecto al viento (90 ± 30) [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.casting_probability` | number | 0.1 | 1/paso de rastreo | — | probabilidad de perder la pluma y pasar a casting [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.co2_activation_radius_m` | number | 100.0 | m | — | radio de activación por CO₂ (tramo ACTIVACIÓN de la cascada) [P] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.daily_move_capacity_m` | number | 590.0 | m | — | longitud máxima de trayectoria diaria (MDTpD), no desplazamiento neto | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.directed_flight_budget_h` | number | 0.4856 | h | — | DERIVADO: daily_move_capacity_m / flight_speed_ms / 3600 | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.eggs_per_ul` | number | 223.0 | huevos/µL | — | huevos por µL de sangre acumulada | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.stephensi.exploration_range_m` | number | 100.0 | m | — | radio del disco de exploración (>= co2_activation_radius_m) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.exploration_step_correlation` | number | 0.5 | adimensional | — | correlación paso–paso del paseo de exploración [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.exploration_step_m` | number | 50.0 | m | — | longitud nominal del paso del paseo de exploración [EP] | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.first_cycle_target_ul` | number | 0.8 | µL | — | objetivo de la primera comida (> blood_meal_target_ul: hacen falta dos comidas) [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.stephensi.flight_speed_ms` | number | 0.3375 | m/s | — | velocidad propia de vuelo en busca | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.male_daily_survival` | number | 0.773 | 1/día | 0 a 1 | supervivencia diaria del macho (0,773 ± 0,094, Epopa et al | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.male_ratio` | number | 0.5 | fracción | 0 a 1 (fracción) | fracción de machos al emerger | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.meal_size_min_ul` | number | 0.1 | µL | — | volumen mínimo de una comida válida [EP] | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `species.stephensi.olfactory_radius_m` | number | 50.0 | m | — | radio de rastreo olfativo de la pluma | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.p_animal` | number | 0.3 | fracción | 0 a 1 (fracción) | P_animal (fase 2) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.plume_memory_s` | number | 0.7 | s | — | memoria de la pluma (segmentos de cast, Cummins 2012) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.pref.cattle` | list | 0.15 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.stephensi.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.stephensi.pref.goat` | list | 0.05 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.stephensi.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.stephensi.pref.human` | list | 0.7 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.stephensi.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.stephensi.pref.sheep` | list | 0.05 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.stephensi.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.stephensi.pref.wildlife` | list | 0.05 | fracción | 0 a 1 (fracción) | preferencia por tipo de hospedador (Σ=1.00) | sí (dentro de `species.stephensi.pref`) | no | only the active species is read; this species is not active | sí (dentro de su tabla) | L47 |
| `species.stephensi.salinity_hi_tol_ppt` | number | 20.0 | psu | — | tolerancia máxima | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.salinity_opt_ppt` | number | 0.0 | psu | — | salinidad óptima (factor = 1) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.salinity_slope` | number | 0.15 | psu⁻¹ | — | decaimiento del factor de salinidad | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.terminal_radius_m` | number | 0.15 | m | — | radio terminal (contacto) | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.visual_radius_m` | number | 0.485 | m | — | radio de la banda de aproximación visual | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.weights.crop_pluvial` | list | 0.05 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (= neutral) | sí (dentro de `species.stephensi.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.stephensi.weights.open_pluvial` | list | 0.4 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (= neutral) | sí (dentro de `species.stephensi.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.stephensi.weights.surface_persistent` | list | 0.25 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (= neutral) | sí (dentro de `species.stephensi.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.stephensi.weights.urban_persistent` | list | 0.15 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (= neutral) | sí (dentro de `species.stephensi.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.stephensi.weights.wetland_persistent` | list | 0.15 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (= neutral) | sí (dentro de `species.stephensi.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.stephensi.weights.wetland_pluvial` | list | 0.0 | fracción | 0 a 1 (fracción) | afinidad por tipo de hábitat (= neutral) | sí (dentro de `species.stephensi.weights`) | no | no reader of it reaches the state or an output | sí (dentro de su tabla) | L47 |
| `species.stephensi.wind_block_threshold_ms` | number | 0.3375 | m/s | — | umbral de bloqueo del avance contra el viento | sí | no | only the active species is read; this species is not active | sí | L47 |
| `species.stephensi.wind_reference` | string | u100/v100 | string | — | variables del campo de viento (100 m AGL, ERA5 6-horario) | sí | no | texto: la ABI solo edita números, booleanos y listas de números | sí (solo lectura) | L47 |
| `thermal.efd_max_eggs_per_day` | number | 0.5 | huevos·hembra⁻¹·día⁻¹ | — | escala máxima de la curva de EFD (forma: Mordecai 2013 | sí | sí | — | sí | L47 |
| `thermal.efd_tmax_c` | number | 34.0 | °C | — | umbral superior de reproducción (Mordecai 2013) | sí | sí | — | sí | L47 |
| `thermal.efd_tmin_c` | number | 16.0 | °C | — | umbral inferior de reproducción (Mordecai 2013) | sí | sí | — | sí | L47 |
| `thermal.efd_topt_c` | number | 25.0 | °C | — | óptimo (normalización del modifier) (Mordecai 2013) | sí | sí | — | sí | L47 |
| `thermal.egg_development_scale` | number | 0.00062 | escala | — | a de rate=a·T·(T−TL)·√(TH−T) (forma: Mordecai 2013 | sí | sí | — | sí | L47 |
| `thermal.egg_development_tmax_c` | number | 40.0 | °C | — | Brière-1 umbral superior (forma: Mordecai 2013 | sí | sí | — | sí | L47 |
| `thermal.egg_development_tmin_c` | number | 10.0 | °C | — | Brière-1 umbral inferior (forma: Mordecai 2013 | sí | sí | — | sí | L47 |
| `thermal.larva_development_scale` | number | 0.001 | escala | — | a de rate=a·(T−TL)·(TH−T) (calibrada Bayoh & Lindsay 2003 | sí | sí | — | sí | L47 |
| `thermal.larva_development_tmax_c` | number | 40.0 | °C | — | cuadrática umbral superior (límite de ajuste sobre Bayoh & Lindsay 2003) | sí | sí | — | sí | L47 |
| `thermal.larva_development_tmin_c` | number | 10.0 | °C | — | cuadrática umbral inferior (límite de ajuste sobre Bayoh & Lindsay 2003) | sí | sí | — | sí | L47 |
| `thermal.pupa_development_scale` | number | 0.00066 | escala | — | a de rate=a·T·(T−TL)·√(TH−T) (forma: Mordecai 2013 | sí | sí | — | sí | L47 |
| `thermal.pupa_development_tmax_c` | number | 40.0 | °C | — | Brière-1 umbral superior (forma: Mordecai 2013 | sí | sí | — | sí | L47 |
| `thermal.pupa_development_tmin_c` | number | 12.0 | °C | — | Brière-1 umbral inferior (forma: Mordecai 2013 | sí | sí | — | sí | L47 |
| `transmission.beta_hv` | number | 0.4 | prob/mordida | — | humano→vector (infecciosa) | sí | sí | — | sí | L47 |
| `transmission.beta_vh` | number | 0.5 | prob/mordida | — | vector→humano (infecciosa) | sí | sí | — | sí | L47 |
| `transmission.human_immunity_days` | integer | 180 | días | — | R_H→S_H (solo con --enable-immunity | sí | sí | — | sí | L47 |
| `transmission.human_incubation_days` | integer | 12 | días | — | E_H→I_H (periodo intrínseco) | sí | sí | — | sí | L47 |
| `transmission.human_infectious_days` | integer | 20 | días | — | I_H→R_H/S_H | sí | sí | — | sí | L47 |
| `transmission.initial_human_prevalence` | number | 0.05 | fracción | 0 a 1 (fracción) | I_H inicial, modo uniform-legacy | sí | no | the transmission model is off: nothing seeds it | sí | L47 |
| `transmission.initial_vector_infected_frac` | number | 0.0 | fracción | 0 a 1 (fracción) | I_V inicial de hembras adultas | sí | no | the transmission model is off: nothing seeds it | sí | L43 (con transmisión); L47 |
| `urban.beta_urban` | number | 0.75 | adimensional | — | H_urban = beta_urban · lc_built | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `urban.rain_pools_built_damage` | number | 0.3 | adimensional | — | h[open_pluvial] += valor · lc_built | sí | no | read only by the GIF renderer: its pluvial mask is cached at the first frame | sí | L47 |
| `version` | integer | 7 | int | — | versión del esquema | sí | no | no reader of it reaches the state or an output | sí | L47 |
| `wildlife.class_suitability.bare` | no listada | 0.2 | fracción | 0 a 1 (fracción) | DW 7 | no (no llega al motor) | no | lo lee solo el pipeline Python (validación, mapa de fauna); el motor no recibe esta clave | no | L47 |
| `wildlife.class_suitability.built` | no listada | 0.05 | fracción | 0 a 1 (fracción) | DW 6 | no (no llega al motor) | no | lo lee solo el pipeline Python (validación, mapa de fauna); el motor no recibe esta clave | no | L47 |
| `wildlife.class_suitability.crops` | no listada | 0.3 | fracción | 0 a 1 (fracción) | DW 4 | no (no llega al motor) | no | lo lee solo el pipeline Python (validación, mapa de fauna); el motor no recibe esta clave | no | L47 |
| `wildlife.class_suitability.flooded_vegetation` | no listada | 0.45 | fracción | 0 a 1 (fracción) | DW 3 | no (no llega al motor) | no | lo lee solo el pipeline Python (validación, mapa de fauna); el motor no recibe esta clave | no | L47 |
| `wildlife.class_suitability.grass` | no listada | 0.6 | fracción | 0 a 1 (fracción) | DW 2 | no (no llega al motor) | no | lo lee solo el pipeline Python (validación, mapa de fauna); el motor no recibe esta clave | no | L47 |
| `wildlife.class_suitability.shrub_and_scrub` | no listada | 0.7 | fracción | 0 a 1 (fracción) | DW 5 | no (no llega al motor) | no | lo lee solo el pipeline Python (validación, mapa de fauna); el motor no recibe esta clave | no | L47 |
| `wildlife.class_suitability.snow_and_ice` | no listada | 0.1 | fracción | 0 a 1 (fracción) | DW 8 | no (no llega al motor) | no | lo lee solo el pipeline Python (validación, mapa de fauna); el motor no recibe esta clave | no | L47 |
| `wildlife.class_suitability.trees` | no listada | 0.9 | fracción | 0 a 1 (fracción) | DW 1 | no (no llega al motor) | no | lo lee solo el pipeline Python (validación, mapa de fauna); el motor no recibe esta clave | no | L47 |
| `wildlife.class_suitability.water` | no listada | 0.0 | fracción | 0 a 1 (fracción) | DW 0 | no (no llega al motor) | no | lo lee solo el pipeline Python (validación, mapa de fauna); el motor no recibe esta clave | no | L47 |
| `wildlife.weights.habitat` | no listada | 0.5 | fracción | 0 a 1 (fracción) | peso de class_suitability | no (no llega al motor) | no | lo lee solo el pipeline Python (validación, mapa de fauna); el motor no recibe esta clave | no | L47 |
| `wildlife.weights.remoteness` | no listada | 0.2 | fracción | 0 a 1 (fracción) | peso de 1 − fracción construida | no (no llega al motor) | no | lo lee solo el pipeline Python (validación, mapa de fauna); el motor no recibe esta clave | no | L47 |
| `wildlife.weights.water` | no listada | 0.3 | fracción | 0 a 1 (fracción) | peso de la presencia de agua JRC | no (no llega al motor) | no | lo lee solo el pipeline Python (validación, mapa de fauna); el motor no recibe esta clave | no | L47 |

## 3. Campos de las entidades

Lo que el motor admite (`mal-core/src/mal_core/abm/src/state_entities.cpp`: `add_entity`, `edit_entity`,
`remove_entity`). "Antes" es la interfaz al empezar este trabajo; "Después" es lo que deja el Grupo I.

| entidad | campo | ¿el motor lo edita? | antes en la interfaz | después en la interfaz | prueba |
|---|---|---|---|---|---|
| mosquito | `id`, `sex` | no (inmutables; `sex` solo al añadir) | no | no | — |
| mosquito | `pos_x_m`, `pos_y_m` (posición) | sí (edición y adición) | solo al añadir (con el ratón) | editar: fracción de la celda (`position`) | `entity-editor.test.ts` |
| mosquito | `gonotrophic_state` (11 estados) | sí | no | sí (select) | L52 |
| mosquito | `infection_state` (`susceptible`, `expuesto`, `infeccioso`) | sí | no | sí (select) | `entity-editor.test.ts`, `backend.rs` (plan_edit) |
| mosquito | `age_days` | sí (ajusta `born_day`) | no | sí (entero ≥ 0) | `entity-editor.test.ts`, `backend.rs` |
| mosquito | `inseminated` | solo al añadir | no | no | — |
| mosquito | `cell`, `swarm_status`, `swarm_site_id` | derivados (`DERIVED_FIELD`) | no | no | — |
| mosquito | quitar | sí | sí (fila de la celda) | sí | L38 |
| charca | `pos_x_m`, `pos_y_m` | sí | solo al añadir | editar: fracción de la celda | `entity-editor.test.ts` |
| charca | `area_m2` | sí | no | sí (> 0; la regla de > 0 la pone la interfaz) | L53 |
| charca | `type` | solo al añadir | no | no | — |
| charca | `id`, `cell` | inmutable / derivado | no | no | — |
| charca | quitar | sí | sí | sí | L41 (añadir), quitar: fila de la celda |
| persona | `state` | sí | sí (select) | sí | L39 |
| persona | `home_cell` (mover; id nuevo, plan D15) | sí | no | sí (fila y columna) | L54 |
| persona | `sex`, `home_x_m`, `home_y_m`, `cell` | no (ver §4: el motor ignora las claves que no reconoce) | no | no | — |
| persona | quitar | sí (desde 2026-12-15, enmienda de L40: sin renumerar a las demás) | sí, se rechaza | sí | L40 |
| cohorte | `n` (número de individuos) | sí | no | no (pendiente) | — |
| cohorte | quitar (pone `n` a 0) | sí | no | no (pendiente) | — |
| enjambre | `capacity`, `pos_x_m`, `pos_y_m`, `assign` | sí | no | no (pendiente) | — |
| enjambre | añadir, quitar | sí | no | no (pendiente) | — |

## 4. Lo que queda, y por qué

Por valor, de mayor a menor. Nada de esto está hecho en el Grupo I.

1. **Una entrada de un peso o una preferencia por especie** (61 valores). El motor edita constantes por su ruta, pero
   `species.<fila>.weights` y `.pref` son mapas enteros en el YAML (líneas de flujo `{a: 1, b: 2}`); cambiar una entrada
   exige reescribir la línea de flujo. Hoy el motor rechaza editar la tabla entera (`READ_ONLY`, con su motivo), así que la
   interfaz la muestra y dice por qué no se edita.
2. **Las constantes de fauna y los tipos de hábitat** (13). No llegan al motor: los lee solo el pipeline Python. Para verlas
   en el panel, el puente de configuración (`malariasim abm --print-engine-config`) tendría que pasarlas como
   solo lectura. No se ha tocado el puente.
3. **Editar cohortes y enjambres** (`n`, `capacity`, `assign`, añadir y quitar). El motor sí lo admite; la interfaz no
   lo ofrece. Estaba fuera del alcance del plan (§7) y el encargo prioriza mosquitos, personas y charcas.
4. **Añadir personas** (`add_entity` de `persona`). El motor lo admite; la interfaz no lo ofrece.
5. **Campos de la persona distintos de `state` y `home_cell`**: el motor no los edita, y `edit_entity` de persona **ignora
   en silencio** las claves que no reconoce (no devuelve error). La interfaz manda un campo por llamada y solo los
   que existen, así que no se ve desde la interfaz; el hallazgo queda registrado para el motor.
6. **Constantes que solo cambian con una opción de lanzamiento** (transmisión, especie activa, fauna): hoy se fijan
   al lanzar. Editarlas en directo exige un cambio de configuración del motor, no de la interfaz.
7. **Rangos explícitos**: el motor no publica rangos. El panel solo muestra los que el comentario del YAML declara
   (fracciones y supervivencias diarias). Un valor fuera de un rango que el motor no valida se acepta, como hace el motor.

## 5. Cómo se regenera

* Metadatos (unidad, descripción, rango declarado): `python3 mal-ui/tools/gen_constants_meta.py` (`--check` avisa si están
  desfasados).
* Esta tabla: la sonda se corre en el contenedor con `read_constants` y `change_constant` sobre el motor; la tabla sale
  de `model_constants.yaml`, de los metadatos y de la sonda. Si el motor o el YAML cambian, vuelve a medirse.
