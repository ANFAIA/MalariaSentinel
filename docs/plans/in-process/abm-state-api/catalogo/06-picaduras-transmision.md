# 06 — Catálogo: picaduras y transmisión

Alcance: familia PICADURAS Y TRANSMISIÓN del ABM C++ de solo lectura.
Base de rutas: `mal-core/src/mal_core/abm/` (abreviado `abm/`). Todas las líneas son de `abm/` salvo que se indique otra ruta.
Método: lectura estática de los ficheros de la familia y `grep` de sus llamadas en `src/`, `include/` y `tests/`. No se compiló, no se ejecutó nada, no se modificó ningún fichero (salvo este informe).
Convención: **[H]** = hecho verificado en el código; **[I]** = inferencia a partir del código; **NO ENCONTRADO** = búsqueda sin resultado.

---

## 1. Estructuras y campos

### 1.1 `BiteEventAggregate` — `include/mal_abm_fast/bite_ledger.hpp:19-27` [H]

Agregado por celda × tipo de hospedador × día. Es el contrato de la COG y del log diario.

| Campo | Tipo | Unidad | Significado | Se incrementa en |
|---|---|---|---|---|
| `row`, `col` | int32 | índice de celda | celda del **hospedador** (no del mosquito) | alta del agregado |
| `host` | `HostType` (uint8) | enum | `HUMAN=0, CATTLE=1, GOAT=2, SHEEP=3, OTHER=4` (`gonotrophic_cycle.hpp:43-49`) | alta del agregado |
| `attempts` | int64 | picaduras | "intentos" | `record_attempt` (`bite_ledger.hpp:59-62`); llamado en `mosquito_submodel.cpp:1113` (animal) y `:1181` (humano) |
| `successful_meals` | int64 | picaduras | comidas de sangre exitosas | `record_success` (`:65-68`) y `record_infectious_success` (`:71-75`), ambos vía `record_female_feed` (`mosquito_submodel.cpp:97-99`) |
| `infectious_meals` | int64 | picaduras | comidas exitosas de hembra I_V (independiente del host) | `record_infectious_success` (`:71-75`), `mosquito_submodel.cpp:97` |
| `mosquito_deaths` | int64 | muertes | "ITN/IRS (futuro) o fallo de alimentación" | `record_death` (`:78-81`): **sin llamadas fuera de tests** (`tests/test_gonotrophic.cpp:289`) [H]. Siempre 0 en producción. |

### 1.2 `BiteEvent` — `bite_ledger.hpp:33-47` [H]

Un evento por **comida exitosa** (no por intento). Identifica quién pica a quién.

| Campo | Tipo | Unidad / semántica | Relleno en |
|---|---|---|---|
| `day` | int32 | índice de día (0-based, `day_idx`) | `mosquito_submodel.cpp:1121`, `:1190` |
| `phase` | uint8 | `TimePhase` (0=DAY, 1=EVENING, 2=NIGHT, 3=DAWN) | humano: `f.phase` (`:1191`); animal: **0 fijo** (`:1122`) |
| `mosquito_uid` | int64 | uid estable del mosquito | `:1123`, `:1192` |
| `human_id` | int64 | `(cell_id<<32)\|slot` de `HumanSoA`; -1 si animal | `:1193` (humano) |
| `person_index` | int64 | índice en `HumanSoA`; -1 si animal | `:1194` |
| `host` | `HostType` | tipo de hospedador | `:1124`, `:1195` |
| `row`, `col` | int32 | celda del hospedador | `:1125-1126`, `:1196-1197` |
| `x`, `y` | float | posición del hospedador (m desde SW). Humano en modo móvil: posición en la fase (`hg.position`); si no, `cur_x/cur_y`. Animal: punto de salto o posición del forrajeo | `:1127-1128`, `:1198-1207` |
| `infectious_vector` | bool | la hembra era I_V al picar | **sólo humano** (`:1208`). En animal queda `false` aunque el agregado la cuente como infecciosa (ver §4, R4). |
| `vector_infected` | bool | la picadura expuso a la hembra (S_V→E_V) | sólo humano (`:1209-1210`) |
| `new_infection` | bool | la picadura expuso a la persona | **no se fija al crear**; lo fija `TransmissionModel::advance_human_transmission` (`transmission.cpp:466-467`) |

### 1.3 `BiteLedger` — `bite_ledger.hpp:54-143` [H]

| Elemento | Ubicación | Notas |
|---|---|---|
| `today_` (vector de agregados) | `:127` | orden de primera aparición (lo siguen las salidas) |
| `events_` (vector de eventos) | `:128` | sólo comidas humanas y animales exitosas |
| `index_` (`unordered_map<uint64_t,size_t>`) | `:132`, `find_or_create` `:135-142` | clave `(row<<36) ^ (col<<8) ^ host` (`:136-138`). [I] Inyectiva para fila y columna < 2^28 (los campos no se solapan). |
| `reset_day()` | `:84-88` | vacía `today_`, `index_` y `events_` |
| `events_today()`, `events_today_mutable()` | `:93-94` | acceso a eventos; el segundo permite mutar `new_infection` y `person_index` |
| `today()` | `:97` | sólo lectura de agregados |
| `total_successful_meals()`, `total_infectious_meals()`, `total_attempts()` | `:100-124` | sumas sobre `today_` |

**Ciclo de vida** [H]: el ledger **se vacía cada día**, al inicio de `MosquitoSubmodel::advance_day` (`mosquito_submodel.cpp:385`, `bite_ledger_.reset_day()`), antes del bucle de alimentación. Entre el final de un día (`engine.cpp:416` y `:418`) y el inicio del siguiente, el ledger conserva los datos del día cerrado: es lo que leen la COG, el log de depuración y el parquet (`main.cpp:1287-1290`, `debug_parquet_writer.cpp:183-196`).

**Acceso** [H]: `MosquitoSubmodel::bite_ledger()` y `bite_ledger_mutable()` (`include/mal_abm_fast/mosquito_submodel.hpp:167-168`). `Engine` expone `submodel()` y `transmission()` (`engine.hpp:115`). No hay acceso directo desde la API de estado del ABM a eventos históricos: sólo el día en curso.

**Enlaces de identificadores** [H]:
- Mosquito ↔ picadura: `mosquito_uid` (en `BiteEvent`). No hay mosquito id en el agregado.
- Humano ↔ picadura: `person_index` (índice que sólo vale dentro del día) y `human_id` (persistente, `human_state.hpp:48-50`).
- Animal ↔ picadura: ninguno (`human_id = -1`, sin id de animal; `animal_feeding.hpp:20-24` L2: no hay posición individual de animales).

### 1.4 `TransmissionDailyEventCounters` — `transmission.hpp:33-48` [H]

Dos contadores atómicos compartidos por `shared_ptr` entre `TransmissionParams` y el submodelo (`transmission.hpp:114-135`):

| Contador | Incremento | Drenaje |
|---|---|---|
| `vector_new_exposures` | `record_vector_new_exposure()` en `mosquito_submodel.cpp:130` (S_V→E_V) | `take()` en `record_daily_stats` (`transmission.cpp:563`) |
| `vector_eip_completions` | `record_vector_eip_completion()` en `transmission.cpp:444` (E_V→I_V) | igual |

`take()` usa `exchange(0)` (`:42-47`): la lectura y el reinicio son atómicos. `TransmissionModel::init` crea contadores propios (`transmission.cpp:66`) para que rollouts paralelos no se mezclen.

### 1.5 `TransmissionParams` — `transmission.hpp:56-149` [H]

| Grupo | Campos (líneas) | Origen |
|---|---|---|
| Eficiencias | `beta_hv` (`:60`), `beta_vh` (`:61`) | `transmission:` de `mal-core/config/model_constants.yaml:338-345`: beta_hv 0.40, beta_vh 0.50 |
| Durac. humanas | `human_incubation_days` (12), `human_infectious_days` (20), `immunity_duration_days` (180, `:146`) | mismo yaml |
| Inmunidad | `immunity_enabled = false` (`:67`) → recuperación SIS (I→S) | sólo con `--enable-immunity` (comentario yaml `:343`) |
| Semilla inicial | `initial_human_prevalence` (0.05, yaml `:344`), `initial_vector_infected_frac` (0.0, yaml `:345`) | yaml |
| Foco / brote | `human_seeding_mode`, `human_outbreak_day/foci/cases`, `human_min_cell_pop`, `human_foci_coords`, `human_cluster_radius_km/cells`, `human_outbreak_min_density`, `human_cluster_max_core_pop` (`:75-103`) | **defaults de escenario**, no del yaml (comentario `:52-55`) |
| Diagnóstico | `focus_threshold = 0.01` (`:108`) | sólo salida |
| Contadores | `daily_event_counters` (`:114-115`) | ver §1.4 |

Constructor por defecto (`:140-149`): lee `load_config().transmission` y copia sólo las 7 magnitudes de §1.5 (betas, durations, prevalencias). EIP no está aquí: vive en `eip:`.

### 1.6 `TransmissionModel` — `transmission.hpp:187-291` [H]

| Miembro | Tipo | Qué guarda | Cuándo cambia |
|---|---|---|---|
| `human_grid_` | `HumanCompartmentGrid` | personas, estados, timers, incidencia diaria | `init`, `seed_*`, `advance_day`, `expose` |
| `params_` | `TransmissionParams` | copia | `init` |
| `rng_` | `Prng` | semilla derivada del engine (`engine.cpp:274-276`) | consumido en seeding y en infección |
| `h_`, `w_` | int32 | dimensiones de la malla | `init` |
| `last_day_stats_` | `TransmissionDailyStats` | estadísticas del último día | `record_daily_stats` (`transmission.cpp:567`) |
| `history_` | `vector<TransmissionDailyStats>` | todas las estadísticas diarias | `record_daily_stats` (`:568`); sólo se limpia en `init` (`:69`) |
| `initial_vector_infected_` | int64 | I_V tras la semilla inicial | `seed_vector_infections` (`:106`, `:123`) |
| `outbreak_triggered_` | bool | brote ya sembrado | `check_and_trigger_outbreak` |
| `last_foci_log_` | `vector<FociLogEntry>` | focos sembrados (`:222-229`: fila, col, casos reales, población, densidad de mosquitos, truncado) | `check_and_trigger_outbreak` (`transmission.cpp:297-338`) |

Accesores públicos [H]: `human_grid()` y `human_grid_mutable()` (`:257-258`), `params()` y `params_mutable()` (`:259-260`), `last_day_stats()` y `history()` (`:262-263`), `initial_vector_infected()` (`:269`), `is_enabled()` (`:271`), `infectious_pressure_from_ledger()` (estático, `:275-276`), `last_foci_log()` (`:232`).

Ficheros JSON: `write_foci_log` (`transmission.cpp:571-592`) escribe la lista de focos a un sidecar.

### 1.7 EIP — `eip.hpp:1-38`, `eip.cpp:1-21` [H]

Funciones puras inline, sin estado propio:
- `accumulate_eip(progress, T)` (`eip.hpp:27-31`): si T es NaN devuelve el progreso sin cambios; si no, suma `max(0, T − base_c)`.
- `is_infective(progress)` (`:34-36`): `progress >= threshold_gd`.
- `eip.cpp` sólo fija un ancla de enlazado (`:17-18`).

Valores (`model_constants.yaml:334-336`): `base_c = 16.0 °C`, `threshold_gd = 110.0 grados-día`.

Estado por mosquito (`include/mal_abm_fast/mosquito_state.hpp`) [H]: `parasite_eip_progress` (float, `:40`, sólo hembras adultas) y `vector_state` (uint8, `:48`, `0=S_V, 1=E_V, 2=I_V`; enum en `:26-30`).

### 1.8 Cascada de percepción — `host_cascade.hpp` y `host_cascade.cpp` [H]

| Tipo | Ubicación | Campos clave / semántica |
|---|---|---|
| `CascadeStage` | `host_cascade.hpp:48-56` | `NONE, EXPLORATION, ACTIVATION, PLUME, VISUAL, CONTACT, LANDED` |
| `CascadeParams` | `:62-99` | radios (CO2, olfativo, visual, terminal), velocidad de vuelo, exploración, casting, memoria, anemotaxis, bloqueo por viento, capacidad diaria de vuelo (m), presupuesto de vuelo (h), dt, velocidad de aterrizaje, pesos de actividad por fase. `for_species` (`host_cascade.cpp:452-478`) y `apply_override` con invariante `terminal < visual < olfactory ≤ co2` (`:507-522`) |
| `SwarmStimulus` | `:114-135` | fuente de estímulo de enjambres (Paso 8c): campo, radios, peso, tamaños, ocupación, capacidad, ventana de fase |
| `FlightState` | `:138-148` | estado **de un día** de una hembra: `x, y, heading, path_used_m, flight_used_s, locked_person` (índice `HumanSoA`), `locked_site`, `stage` |
| `PhaseOutcome` | `:150-155` | `landed`, `person` (índice `HumanSoA`), `micro_ticks`, `swarm_site` |
| `fly_phase` | `:163-168` | función principal; implementación en `host_cascade.cpp:531-592` |

Ciclo de vida [H]: `FlightState` se construye al inicio de cada día/fase y se escribe de vuelta al mosquito: `pos_x`, `pos_y`, `cascade_stage`, `row`, `col`, `lon`, `lat` (`mosquito_submodel.cpp:1217-1224`). `cascade_stage` se **sobrescribe cada día**: sólo queda la última etapa alcanzada.

### 1.9 Modelo de ronda humana (phase 1) — `round_model.hpp` y `round_model.cpp` [H]

| Tipo | Ubicación | Qué es |
|---|---|---|
| `HeuristicMode` | `round_model.hpp:43-46` | `APPROX` o `ORACLE` |
| `kCascadeVersion`, `kCascadeVersionMobility` | `:63`, `:67` | `"cascade-paso8c-v1"` y `"…+mobility-2d"`: versión del cascade para validar `q` |
| `RoundContext` | `:72-79` | posición (x,y), especie, `people` (índice de la fase en curso), viento, animales/km² |
| `RoundModel` (abstracta) | `:85-92` | `q(ctx)` → [0,1] |
| `RoundInputs` | `:108-115` | `n[7]` (personas a 50…300 m), `d_nearest_m`, `crowd`, `wind_u/v`, `animals_per_km2` |
| `compute_round_inputs` | `round_model.cpp:19-42` | un barrido del índice de personas |
| `round_feature_value` | `round_model.cpp:66-80` | `ln_n_<r>`, `d_near` (capada a `query_radius`), `crowd`, `wind_*`, `ln_animals` |
| `cascade_params_hash` | `round_model.cpp:82-106` | FNV-1a sobre todos los números de `CascadeParams` |
| `TrainedRoundModel`, `LogisticRoundModel`, `TreeRoundModel` | `round_model.hpp:154-207`, `round_model.cpp:108-273` | carga JSON (`malaria-sentinel.round-model` v1). `q` devuelve **0 si no hay personas** (`round_model.cpp:133`) |
| `RoundRecord` (log de referencia) | `include/mal_abm_fast/mosquito_submodel.hpp:105-115` | uid, día, x, y, truth (oráculo), q, `RoundInputs` |
| `RoundStats` | `mosquito_submodel.hpp:121-132` | contadores acumulados de la ronda (ver §2.3) |

### 1.10 Picaduras a animales (funciones puras) — `animal_feeding.hpp` [H]

| Función | Líneas | Regla |
|---|---|---|
| `kAnimalHeadWeight = 1.0` | `:42` | peso de cada cabeza (S3, L4) |
| `animal_heads(HostCell)` | `:48-53` | suma cattle + goats + sheep + pigs + chickens. **Excluye** `wildlife_present`/proxy (L8) |
| `animal_density_per_m2` | `:56-58` | cabezas / área de celda |
| `animal_encounter_probability(rho, R)` | `:73-77` | `1 − exp(−ρ·π·R²)` (D-F; S1: picadura segura si encuentra) |
| `animal_multiplier(heads, people, ref)` | `:91-95` | `m = (heads/people)/ref`; 0 si no hay animales; 1 si no hay personas |
| `animal_split_probability(p, m)` | `:99-101` | `min(1, p·m)` |
| `animal_jump_offset(u1, u2, R)` | `:112-117` | punto uniforme en disco de radio R |

### 1.11 Salidas de transmisión — `transmission_output.hpp/.cpp` [H]

- `write_transmission_cog` (`transmission_output.cpp:51-154`): GeoTIFF de 4 bandas, `GDT_Float32`, DEFLATE, tiles 128. Bandas (`:74-88`): **1** prevalencia por celda (`I/pop`); **2** incidencia por celda (`inc/max(1,pop)`); **3** `infectious_pressure` = `infectious_meals` por celda del ledger **en el momento de la llamada**; **4** foco activo (`prev ≥ focus_threshold` o `inc > 0`). Llamada desde `Engine::snapshot_transmission` (`engine.cpp:477-512`), invocada por día (`main.cpp:1337`) y al final (`main.cpp:1501`).
- `write_transmission_sidecar` (`:156-205`): JSON junto al TIFF con metadatos y resumen epidemiológico (ver tabla §2.2).
- `write_transmission_log` (`:207-245`): JSON diario con `day, S_H, E_H, I_H, R_H, incidence, prevalence, S_V, E_V, I_V, vector_total, infectious_bites, r_eff_approx`.
- `TransmissionCogMetadata` (`transmission_output.hpp:28-53`): `crs`, `transform`, `aoi_slug`, `scale`, `year/month/day`, `seed`, `n_rollouts`, `rollout_index`, versiones, `band_names`, `nodata`, `h`, `w`, `stats`.

### 1.12 Registro JSONL de depuración — `transmission_debug_log.hpp/.cpp` [H]

- Escribe una línea `metadata` (`transmission_debug_log.cpp:103-123`, esquema `malaria-sentinel.transmission-debug` v1) con parámetros y semántica de bites, y una línea `daily` por día (`record_day`, `:146-218`).
- Cada `daily` contiene: `humans{susceptible, exposed, infectious, recovered, total, incidence, prevalence}`, `vectors{susceptible, exposed, infectious, initial_seeded, new_exposures, eip_completions}`, `bites{human{attempts,successful,infectious}, animal{…}, by_host_type{human,cattle,goat,sheep,other}, events_by_cell[]}` (`:181-208`).
- `events_by_cell` se construye **desde los agregados** (`:157-173`), no desde los `BiteEvent`. Los eventos individuales sólo llegan al parquet (`debug_parquet_writer.cpp:183-196`).
- Errores: se avisan por `stderr` y nunca detienen la simulación (`:234-241`).
- Invocación: `main.cpp:1287-1290`, tras cada `engine.step()`.

---

## 2. Estadísticas diarias

### 2.1 `TransmissionDailyStats` — `transmission.hpp:152-185` [H]

Calculadas en `TransmissionModel::record_daily_stats` (`transmission.cpp:498-569`), que se llama **una vez por día** tras feed, EIP y transmisión humana (`engine.cpp:418-419`).

| # | Campo | Tipo | Qué mide | Cálculo (fuente) |
|---|---|---|---|---|
| 1 | `day` | int64 | índice de día recibido | parámetro `day` (`:504`); el engine pasa `day_index` 0-based (`engine.cpp:418`) |
| 2 | `total_humans` | double | población total | `h_stats.total_population` (`:507`) |
| 3 | `human_s` | double | S_H | suma `susceptible_` (`human_state.cpp:697-712`) |
| 4 | `human_e` | double | E_H | suma `exposed_` |
| 5 | `human_i` | double | I_H | suma `infectious_` |
| 6 | `human_r` | double | R_H | suma `recovered_` |
| 7 | `human_incidence` | double | **nuevos E_H hoy** | suma `daily_incidence_` (`:705`), que se pone a 0 en `advance_day` (`:640`) y se suma en `expose` (`:691`), tanto en la ruta 2a como en la 2b |
| 8 | `human_prevalence` | double | I_H / población total (razón global, **no** media de celdas) | `total_infectious / total_population` (`:708-709`) |
| 9 | `vector_s` | int64 | hembras adultas S_V | cuenta de `vector_state` ≠ E, ≠ I, sobre `stage==1 && sex==1` (`transmission.cpp:515-532`) |
| 10 | `vector_e` | int64 | hembras adultas E_V | ídem |
| 11 | `vector_i` | int64 | hembras adultas I_V | ídem |
| 12 | `vector_total` | int64 | hembras adultas totales | `v_tot` (`:523`) |
| 13 | `vector_seeded_initial` | int64 | I_V de la semilla inicial (línea base, no incidencia) | copia de `initial_vector_infected_` (`:538`); se repite cada día |
| 14 | `vector_new_exposures` | int64 | S_V→E_V de hoy (desde humano infectado) | contador drenado (`:563-564`) |
| 15 | `vector_eip_completions` | int64 | E_V→I_V de hoy (EIP cruzó el umbral) | contador drenado (`:563-565`) |
| 16 | `total_bites_on_humans` | int64 | comidas exitosas sobre humanos hoy | suma `successful_meals` de agregados `HUMAN` (`:540-548`) |
| 17 | `infectious_bites` | int64 | comidas exitosas de I_V sobre humanos hoy | suma `infectious_meals` de agregados `HUMAN` (`:540-549`) |
| 18 | `r_eff_approx` | double | aproximación de R_eff | `(human_incidence / human_i) · human_infectious_days` si I_H > 0, si no 0 (`:552-557`). Comentario: "Approximate" (`:551`) |

### 2.2 Dónde aparece cada campo [H]

| Campo | `write_transmission_log` | sidecar JSON | log depuración JSONL | `last_day_stats()`/`history()` |
|---|---|---|---|---|
| day | sí (`day`) | **no** | sí (`day_index`, `day`) | sí |
| total_humans | **no** | sí (`total_human_population`) | sí (`humans.total`) | sí |
| human_s/e/i/r | sí (S_H,E_H,I_H,R_H) | sí (`total_susceptible`…`total_recovered`) | sí | sí |
| human_incidence | sí (`incidence`) | sí (`total_incidence`) | sí | sí |
| human_prevalence | sí (`prevalence`) | sí (`mean_prevalence`) | sí | sí |
| vector_s/e/i | sí (S_V,E_V,I_V) | sí (`vector_susceptible`…) | sí | sí |
| vector_total | sí | sí | **no** | sí |
| vector_seeded_initial | **no** | **no** | sí (`initial_seeded`) | sí |
| vector_new_exposures | **no** | **no** | sí (`new_exposures`) | sí |
| vector_eip_completions | **no** | **no** | sí (`eip_completions`) | sí |
| total_bites_on_humans | **no** | sí | **no** (sólo por `bites.human`) | sí |
| infectious_bites | sí | sí (`total_infectious_bites`) | sí (`bites.human.infectious`) | sí |
| r_eff_approx | sí | sí | **no** | sí |

### 2.3 Otros contadores de la misma familia (fuera de `TransmissionDailyStats`) [H]

**`RoundStats`** (`mosquito_submodel.hpp:121-132`), acumulados en `round_stats_` (`:343`), sin reinicio encontrado:
`female_days`, `human_rounds`, `no_human_rounds`, `split_animal`, `split_person`, `human_meals`, `df_encounters`, `df_misses`, `oracle_human_rounds`, `jump_distance_sum_m`.

**Contadores diarios del submodelo** (`mosquito_submodel.hpp:76`, `mosquito_submodel.cpp:386-388`, `:469`): `n_feeding_attempts`, `n_successful_feeds`, `n_ovipositions` (en `last_day_stats_`).

**Depuración** `TransmissionDebugStats` (`mosquito_submodel.cpp:~55-72`, `thread_local g_tdbg`, sólo con `MAL_ABM_TRANSMISSION_DEBUG`): `feeds`, `human_feeds`, `human_evaluated`, `human_prev_pos`, `human_infected`, `p_sum`, `p_max`, `grid_null`, `params_null`, `params_disabled`. Salida: NO VERIFICADO (no se leyó el punto de impresión).

**Ledger en memoria** (`bite_ledger.hpp:100-124`): `total_successful_meals`, `total_infectious_meals`, `total_attempts`.

---

## 3. Infección del mosquito y del humano

### 3.1 Mosquito (hembra adulta) — S_V → E_V → I_V [H]

| Transición | Dónde | Condición | Estado / progreso |
|---|---|---|---|
| Inicio | `seed_vector_infections` (`transmission.cpp:91-124`) | fracción `initial_vector_infected_frac` de hembras adultas | I_V directo; `parasite_eip_progress = threshold` (`:116-117`); **no cuenta como incidencia** |
| S_V → E_V | `record_female_feed` (`mosquito_submodel.cpp:80-135`), pasos en `:108-131` | hembra **S_V**, comida humana, `transmission_params->enabled`, `prev > 0` y `U < β_hv · prev` | `vector_state=E`, `parasite_eip_progress=0` (`:128-129`), `record_vector_new_exposure()` (`:130`) |
| `prev` | mismo sitio (`:116-120`) | con persona identificada: 1 si la persona está **INFECTIOUS** al alimentarse, 0 si no; si no hay persona: `prev_at(celda)` | |
| E_V → I_V (EIP) | `advance_vector_eip` (`transmission.cpp:420-447`), llamada en `engine.cpp:414` | cada día: `progress += max(0, T(r,c) − 16)`; cuando `progress ≥ 110` → I_V | `record_vector_eip_completion()` (`:444`) |
| Atributo infeccioso de la picadura | `record_female_feed` `:94-99`, leído en `:1177` | `vector_state == I_V` **en el momento de la picadura** | va a `infectious_meals` y a `BiteEvent.infectious_vector` (humano) |

Notas [H/I]:
- El orden dentro de un día es: alimentación (incluye S_V→E_V) → EIP (`engine.cpp:414`) → transición humana (`:416`) → registro (`:418`). Una hembra expuesta hoy suma GD **el mismo día** (EIP se aplica después de la alimentación). [I] Coherente con el orden del código; si el intervalo debe empezar al día siguiente, habría que revisar.
- No existe ningún camino en el código que devuelva una hembra de I_V a S_V [H: `vector_state[si] =` sólo aparece en `mosquito_submodel.cpp:128` (E) y `transmission.cpp:116, 443` (I); el `swap` de `:159` mueve el estado con el agente]. [I] La infección de una hembra dura toda su vida.
- No se guarda el día de exposición ni la persona que la infectó: sólo `parasite_eip_progress` (acumulado) y el evento del día.

### 3.2 Humano — S_H → E_H → I_H → (R_H o S_H) [H]

| Paso | Dónde | Regla |
|---|---|---|
| Timers | `HumanCompartmentGrid::advance_day` (`human_state.cpp:639-662`) | decrementa `timer` de E/I/R; E→I al agotarse `incubation`; I→R (si `immunity_enabled`) o I→S (SIS); R→S al agotarse la inmunidad |
| Exposición | `HumanCompartmentGrid::expose` (`human_state.cpp:680-695`) | sólo si `state == S` y `susceptible == 1`; `timer = incubation`; `daily_incidence_[celda] += 1` (`:691`) |
| Ruta 2a (identificada) | `advance_human_transmission` (`transmission.cpp:461-469`) | por cada evento `HUMAN` con `infectious_vector` y `person_index ≥ 0`: `U < β_vh` **y** `expose(person)` → `new_infection = true` |
| Ruta 2b (legado por celda) | `transmission.cpp:472-482` | por cada agregado `HUMAN`: `rest = infectious_meals − covered[celda]` personas al azar de la celda (`pick_person`) con `U < β_vh` |
| Orden | `advance_human_transmission`: primero `advance_day()` (`:456`), luego infecciones (`:459-482`) | un humano expuesto hoy tiene `timer = incubation` y su primera decrementación es mañana |

Consecuencias [H/I]:
- No hay presión de infección por celda (comentario `transmission.hpp:242-248`, `human_state.hpp:18-19`): la infección ocurre sólo en la picadura.
- La probabilidad de infectar a una persona en una picadura identificada es `β_vh` (0.50 en el yaml), sin depender del número de personas de la celda.
- `prev` para la infección del mosquito usa el estado **al alimentarse**, que refleja el final del día anterior (inferencia por el orden de `engine.cpp:414-418`).
- Para la ruta 2b, `pick_person` elige al azar entre **todas** las personas de la celda (no sólo las susceptibles); `expose` rechaza las no susceptibles, así que esa picadura se pierde (inferencia).

### 3.3 Semilla de brote humano — `check_and_trigger_outbreak` (`transmission.cpp:145-418`) [H]

- Se dispara en `day_index ≥ human_outbreak_day` (`:150`). Modos: `none` y `uniform-legacy` marcan el brote sin sembrar (`:151-154`); `random-viable` (`:246-312`, `:314-325`); `explicit` (`:340-416`).
- Modo *cluster* (`human_cluster_radius_cells > 0`): un núcleo en la celda con más población entre las viables y satélites en radio (`:253-312`).
- Los casos sembrados son **infecciosos directos** (`FociLogEntry.cases = human_grid_.infectious()[idx]`, `:307`, `:336`). No pasan por E_H.
- Con `human_outbreak_min_density > 0` espera a que alguna celda supere la densidad mínima (`:158-164`).
- La viabilidad mira la celda y sus 8 vecinas (`:176-199`).

### 3.4 Ejemplo de orden completo de un día (todo [H], salvo indicación)

1. `MosquitoSubmodel::advance_day` (`mosquito_submodel.cpp:334`): `bite_ledger_.reset_day()` (`:385`), luego alimentación. Cada comida actualiza ledger y, en humanos, S_V→E_V (`record_female_feed`).
2. `check_and_trigger_outbreak` (`engine.cpp:409`): puede sembrar casos I_H.
3. `advance_vector_eip` (`engine.cpp:414`): E_V→I_V por GD.
4. `advance_human_transmission` (`engine.cpp:416`): timers y nuevas exposiciones humanas (`new_infection`).
5. `record_daily_stats` (`engine.cpp:418`): snapshot y drenaje de contadores.
6. `main.cpp:1287-1290` (depuración) y `:1337` (snapshot diario, condicional) leen el estado de este día.

---

## 4. Invariantes y riesgos

### 4.1 Invariantes que se cumplen hoy [H/I]

| ID | Invariante | Dónde se garantiza | Riesgo si se rompe |
|---|---|---|---|
| I1 | Un agregado tiene `infectious_meals ≤ successful_meals` | `record_infectious_success` incrementa ambos (`bite_ledger.hpp:71-75`) | ninguno hoy; no hay comprobación en `BiteLedger` |
| I2 | Cada `BiteEvent` humano tiene un agregado `HUMAN` en `(row,col)` | `record_attempt`/`record_success` en `:1181`/`:1115` y `record_event` en `:1189-1211` | la ruta 2b (`covered`) se descuadra |
| I3 | `attempts == successful_meals` por agregado | cada `record_attempt` va seguido de `record_female_feed` (`:1113→1115`, `:1181→1183`) | ver R1 |
| I4 | `person_index` es válido durante todo el día de la picadura | `HumanSoA` no se reordena ni se borra (sin `erase`/`insert` en `human_state.cpp`; [I] por ausencia) | si la población cambia de orden (p. ej. nacimientos o muertes de personas), los eventos apuntan a personas erróneas |
| I5 | `reset_day` ocurre antes de alimentar y después del registro del día anterior | `mosquito_submodel.cpp:385` | un reset tardío borraría los eventos antes de la transmisión |
| I6 | `record_daily_stats` se llama **exactamente una vez** por día | `engine.cpp:418` | ver R5 |
| I7 | `vector_state` se mueve junto con el agente en el compactado | `mosquito_submodel.cpp:159` (`swap`) | un fallo rompería la infección de mosquitos |

### 4.2 Riesgos y hallazgos [H salvo indicación]

| ID | Hallazgo | Evidencia |
|---|---|---|
| R1 | **`attempts` no son intentos fallidos**: son exactamente las comidas exitosas. Todo `record_attempt` se empareja con una comida exitosa. | `mosquito_submodel.cpp:1113-1115` (animal), `:1181-1183` (humano). `total_attempts()` = `total_successful_meals()`. |
| R2 | **`mosquito_deaths` siempre vale 0**: el campo existe pero `record_death` no tiene llamadas fuera de tests. | `bite_ledger.hpp:26`, `:78-81`; búsqueda de `record_death` en `src/` vacía. |
| R3 | **`feeding_success_rate` se carga pero no se usa**: `PROBING` nunca falla; toda sonda acaba en comida. | cargado en `config.cc:1087`, expuesto en `config.hpp:412-413`, `gonotrophic_cycle.hpp:57, 71`; sin lectura en `mosquito_submodel.cpp` ni `host_cascade.cpp`. El comentario `gonotrophic_cycle.hpp:128-130` describe la regla no implementada. |
| R4 | **Picadura a animal infecciosa sin marca**: el ledger cuenta `infectious_meals` también para `HostType::OTHER` (`bite_ledger.hpp:71-75` vía `record_female_feed`), pero el `BiteEvent` del animal no fija `infectious_vector` (`mosquito_submodel.cpp:1120-1130`). Un análisis que cruce ambos ve inconsistencia. | comparar `:97` (agregado) con `:1120-1130` (evento). |
| R5 | **Contadores de transmisión: si `record_daily_stats` se salta un día, el siguiente día absorbe ambos.** Si se llama dos veces en un día, la segunda devuelve 0s. | `transmission.cpp:563` (`exchange(0)`). |
| R6 | **Ledger y eventos duplican información sin comprobación**: `successful_meals`/`infectious_meals` y `events_` no se derivan uno del otro. Editar eventos entre `feed` y `advance_human_transmission` cambia la infección por la ruta 2a; editar agregados cambia la ruta 2b (`rest` negativo implica 0 infecciones legadas, `transmission.cpp:475-477`). | `transmission.cpp:461-482`. |
| R7 | **Estadísticas diarias son de sólo salida**: `history_` y `last_day_stats_` no se leen para decidir nada en la simulación. Editarlas entre días no altera la dinámica. | búsqueda de `last_day_stats()`/`history()`: sólo `engine.cpp:~500` (metadatos COG), `main.cpp:1287-1290` y estadísticas de engine. [I] |
| R8 | **Editar el ledger entre días no tiene efecto sobre la dinámica**: `reset_day` lo vacía antes del siguiente feed (`:385`). Sí afecta a lo que lean después la COG (`infectious_pressure_from_ledger`), el log de depuración y el parquet, que se leen tras el día. | `mosquito_submodel.cpp:385`, `engine.cpp:507-512`, `main.cpp:1287-1293`. |
| R9 | **`reference_` (log de ronda) nunca se vacía**: crece una entrada por hembra y día mientras `record_reference_` esté activo. Riesgo de memoria en corridas largas. | `mosquito_submodel.cpp:1148`; sin `clear()` ni en `src/` ni en `include/`. |
| R10 | **`cascade_stage` sólo guarda la última etapa del último día**. | `mosquito_submodel.cpp:1218-1219`. |
| R11 | **Parte de las estadísticas no sale a disco** (ver §2.2): `vector_new_exposures`, `vector_eip_completions` y `vector_seeded_initial` no están en `write_transmission_log` ni en el sidecar; `total_bites_on_humans` y `r_eff_approx` no están en el log diario de depuración. Sólo viven en memoria (`history()`) o en el JSONL de depuración. | `transmission_output.cpp:183-245`, `transmission_debug_log.cpp:181-208`. |
| R12 | **`r_eff_approx` es una aproximación de cociente de incidencia de hoy sobre prevalencia de hoy**, no un R_eff. | `transmission.cpp:551-555`. |
| R13 | **`prevalence` es razón global** (I total / pobl. total), no la media de razones por celda. La banda 1 de la COG sí es por celda. | `human_state.cpp:708-709` frente a `transmission_output.cpp:78`. |
| R14 | **`events_by_cell` del JSONL de depuración viene de agregados, no de eventos**: no permite reconstruir picadura a picadura. | `transmission_debug_log.cpp:157-173`. |
| R15 | **`ev.phase = 0` fijo en las picaduras a animal**: la fase real no se registra. | `mosquito_submodel.cpp:1122`. |
| R16 | **Un evento con celda fuera de malla se ignora sin aviso** en la ruta 2a. | `transmission.cpp:464`. |
| R17 | **Semilla de brote y viabilidad usan la densidad de celdas vecinas** (8-vecindario) sin distinguir hembras de alta densidad. | `transmission.cpp:176-199`. Riesgo de diseño, no de código. |
| R18 | **Clave del ledger**: `(row<<36) ^ (col<<8) ^ host`. Es inyectiva para filas y columnas < 2^28 [I]; con mallas de otro tamaño habría que revisar. | `bite_ledger.hpp:136-138`. |
| R19 | **Contadores compartidos por `shared_ptr`**: una copia de `TransmissionParams` que no pase por `init` comparte contadores con el original. `init` crea propios (`transmission.cpp:66`), pero cualquier copia manual comparte. | `transmission.hpp:114-115`, `transmission.cpp:63-66`. |

---

## 5. Datos que NO existen (verificado con grep)

Búsqueda: `grep -rniE` sobre `abm/src`, `abm/include` (sin `third_party`) y `abm/tests`.

| Dato que se esperaría | Resultado | Estado |
|---|---|---|
| ITN / mosquiteras tratadas | sólo comentarios: `bite_ledger.hpp:26, 53, 77, 91`; `gonotrophic_cycle.hpp:130` | **NO EXISTE** (sin código) |
| IRS / insecticida / repelente | 0 coincidencias | **NO EXISTE** |
| Bednet / cobertura de red | 0 coincidencias | **NO EXISTE** |
| Muertes de mosquito por alimentación o red | campo `mosquito_deaths` sin escritor fuera de tests | **EXISTE el campo, NO se llena** (R2) |
| Intentos fallidos (sondeo fallido) | el estado `PROBING` existe; sin fallo implementado (R3) | **NO EXISTE** |
| Fracción de éxito de alimentación aplicada | `feeding_success_rate` cargado y no usado (R3) | **NO APLICADO** |
| Volumen de sangre por comida | `blood_meal_size_ul`, `meal_size_min_ul` cargados (`config.hpp:194-197`, `config.cc:712-717`) y sólo volcados (`config_dump.cpp:138-141`); comentario `mosquito_submodel.cpp:1111`: "el volumen… llega con la acumulación de sangre (decisión 7)" | **NO EXISTE** en la simulación |
| Intentos fallidos por persona | `HumanSoA` sin campo (`human_state.hpp:48-58`) | **NO EXISTE** |
| Picaduras acumuladas por persona | sin campo; sólo `total_bites_on_humans` por día y agregado | **NO EXISTE** |
| Día de infección por persona | sin campo; sólo `timer` y `state` actuales | **NO EXISTE** (reconstruible en parte por inversión de timers si las duraciones son constantes; [I]) |
| Fuente de infección persistente por persona | sólo el evento del día (`BiteEvent.new_infection`) | **NO EXISTE** a largo plazo |
| Picaduras acumuladas por mosquito | sin campo; `feeding_success` es un flag diario; `gonotrophic_cycles` cuenta ciclos, no picaduras (`mosquito_state.hpp`) | **NO EXISTE** |
| Día de exposición de un mosquito (E_V) | sin campo; sólo `parasite_eip_progress` | **NO EXISTE** |
| Persona que infectó a un mosquito | sin campo; sólo el evento del día | **NO EXISTE** a largo plazo |
| Probabilidad de infección usada en cada picadura | sólo en `g_tdbg.p_sum/p_max` (depuración) | **NO EXISTE** como dato por picadura |
| Especie de hospedador animal (bovino, cabra, oveja) | `HostType::CATTLE/GOAT/SHEEP` existen pero **ninguna picadura los usa**: `feed_animal` siempre usa `OTHER` (`mosquito_submodel.cpp:1113`). Sólo aparecen como nombres en el parquet (`debug_parquet_writer.cpp:58-60`) y el JSONL los imprime a 0. | **NO EXISTE** en datos |
| Identidad o posición individual de un animal | `BiteEvent.human_id = -1` sin id de animal; L2 en `animal_feeding.hpp:20-24` | **NO EXISTE** |
| Recuperación o inmunidad del mosquito | ninguna escritura de `vector_state = SUSCEPTIBLE` después de nacer (§3.1) | **NO EXISTE** |
| Carga parasitaria (gametocitos) | sólo estados binarios y `parasite_eip_progress`; `grep parasite` no muestra más | **NO EXISTE** |
| Viento en el instante de la picadura | `BiteEvent` tiene `x, y`, no viento | **NO EXISTE** en el evento |
| Cadena de transmisión (linaje) | no hay campos de generación ni de padre-hijo | **NO EXISTE** |
| Fase real de la picadura a animal | `ev.phase = 0` fijo (R15) | **NO EXISTE** |
| `infectious_vector` en la picadura a animal | no se fija (R4) | **NO EXISTE** |

---

## 6. Dudas abiertas

1. **Ordenación del EIP**: ¿es intencionado que una hembra expuesta hoy acumule GD el mismo día (`engine.cpp:414` tras alimentar)? El doc de `eip.hpp` no lo dice.
2. **Ruta 2b**: ¿es intencionado que `pick_person` elija entre todas las personas de la celda y no sólo entre las susceptibles? Con `expose` rechazando las no susceptibles, la picadura se pierde. [I]
3. **Frecuencia de `record_daily_stats`**: el código dice que cubre "el intervalo desde su llamada anterior" (`transmission.cpp:559-562`). ¿Hay algún modo de ejecución que no la llame cada día? Hay que revisar `main.cpp` (modos `collect_stats`).
4. **Momento del snapshot diario** (`main.cpp:1337`): su condición no se ha leído; afecta a qué ledger lee la banda 3 de la COG.
5. **Estabilidad de `HumanSoA` con movilidad (Paso 2d)**: el índice `person_index` se asume estable porque no hay `erase`/`insert` en `human_state.cpp`; no se han revisado `set_phase` ni los nacimientos/muertes de personas (si existen).
6. **`climate.temp_at(r,c)`**: se asume temperatura diaria media en °C; no se ha leído `climate.cpp`.
7. **Valor de `animal_search_radius_m` (R_a)**: el yaml no se ha abierto para este catálogo; el comentario de `animal_feeding.hpp:71` dice 50 m.
8. **Impresión de `TransmissionDebugStats` (`g_tdbg`)**: no se ha localizado dónde se escribe.
9. **`set_round_model` / carga del modelo `q`**: se menciona en `round_model.hpp:10-16` pero no se ha localizado en esta pasada.
10. **Huella de `reference_`**: no se ha medido el tamaño real de una corrida; sólo se ha confirmado que no se vacía.
11. **`prev_at(celda)`** (`mosquito_submodel.cpp:~124`): se asume prevalencia de la celda; no se ha leído `human_state.hpp` en detalle.
12. **Pruebas**: no se ha verificado que existan tests de consistencia entre `BiteEvent` y `BiteEventAggregate` (R6).

---

## Resumen (5 líneas)

1. Las picaduras viven en `BiteLedger` (agregados por celda/host y eventos por comida con `mosquito_uid`, `person_index`, `human_id`), se vacían cada día al inicio de `advance_day` y sólo son accesibles por el submodelo y el engine.
2. `TransmissionDailyStats` tiene 18 campos, calculados en `record_daily_stats` (`transmission.cpp:498-569`); cuatro de ellos no salen en el log diario ni en el sidecar.
3. La infección es por picadura: S_V→E_V al alimentarse (β_hv·prev), E_V→I_V por grados-día (base 16 °C, umbral 110), S_H→E_H en la picadura (β_vh=0.50) con timers fijos; no se guarda el día ni la fuente de infección.
4. Hallazgos: `attempts` son sólo comidas exitosas, `mosquito_deaths` y `feeding_success_rate` no se usan, las picaduras a animal no marcan infectividad y `CATTLE/GOAT/SHEEP` nunca se generan.
5. No existen ITN/IRS, bednet, insecticida, volumen de sangre, intentos fallidos por persona/mosquito, día de infección por persona ni cadena de transmisión (confirmado con grep); ver §5 y §6 para dudas abiertas.
