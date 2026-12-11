# Catálogo de constantes de `ModelConfig` (08-constantes)

Estado: lectura de solo lectura del código (`mal-core`, repo `MalariaSentinel-api`, commit de trabajo actual). No se modificó ningún fichero del repo, no se compiló nada y no se ejecutó el motor ni los tests. Los conteos y cruces de usos se hicieron con búsquedas de texto (grep) y scripts de solo lectura sobre el código y el YAML.

Fuentes principales:
- Cabecera: `mal-core/src/mal_core/abm/include/mal_abm_fast/config.hpp` (756 líneas; structs en 43-735).
- Cargador: `mal-core/src/mal_core/abm/src/config.cc` (1220 líneas).
- Dump: `mal-core/src/mal_core/abm/src/config_dump.cpp` (362 líneas).
- Especies: `mal-core/src/mal_core/abm/include/mal_abm_fast/species_params.hpp` (109 líneas) y `mal-core/src/mal_core/abm/src/species_params.cpp` (121 líneas). Nota: el brief indicaba `species_params.hpp/.cpp` en la raíz de `abm/`; en el repo están en `include/mal_abm_fast/` y `src/`.
- YAML: `mal-core/config/model_constants.yaml` (500 líneas; el brief pedía buscarlo con find, aparece como único resultado en `mal-core/config/`).
- Validador Python (referencia de validación, fuera del brief pero necesario para la columna de validación): `mal-core/src/mal_core/config_validation.py` (1133 líneas).

Convención de citas: `fichero:línea`. "NO ENCONTRADO" = búsqueda sin resultado. Hecho = visto en el código o el YAML. Inferencia = deducción no verificada en ejecución, marcada como tal.

Hallazgo previo que condiciona todo lo demás: **el cargador C++ no valida rangos ni dominios**. Su cabecera lo dice expresamente: "Schema and business invariants are validated ONCE in mal_core/config_validation.py" (config.cc:3-4; config.cc:360-361). El C++ sólo comprueba sintaxis, claves obligatorias y tipos, más dos excepciones (sección 5). Las reglas de dominio viven en Python (pydantic + `_check_*`), y la CLI `malariasim` las ejecuta antes de cada comando (`mal-core/src/mal_core/cli.py:78-95`). Un binario C++ lanzado directamente con un YAML editado no pasa por esa validación (inferencia: no hay llamada al validador Python en el arranque del binario; la búsqueda de `validate_model_config`/`ensure_valid` sólo devuelve `cli.py`, `config_validation.py`, `habitat/config.py`, calibración y tests).

---

## 1. Recuento por tipo

Cifras del catálogo generado a partir de `config.hpp` (miembros de struct sin comentarios) y del YAML por defecto. La tabla completa está en el Anexo A (secciones no-especie) y el Anexo B (campos por especie).

Estructura de `ModelConfig` (`config.hpp:674-735`): 25 miembros de primer nivel (`version` + 24 secciones anidadas). Son contenedores, no constantes.

| Clase | Nº de claves hoja | Desglose |
|---|---:|---|
| Secciones no-especie (Anexo A) | 149 | 116 `double`, 20 `int`, 7 `std::string`, 6 listas/tablas/mapas (incluye `version`) |
| Filas de especie (Anexo B), 6 filas nombradas | 204 valores (34 claves × 6) | 28 `double`, 1 `bool`, 2 `std::string`, 3 listas (`weights`, `activity_weights`, `pref`) por fila |
| Neutral (`species.neutral.weights`) | 1 mapa, 6 entradas (dentro del Anexo A) | Usa 5 de 6 entradas (`wetland_pluvial` se descarta, `config.cc:739-752`) |
| Derivados no almacenados en YAML | 2 (`habitat_types.num_persistent`, `habitat_types.persistent_zone`) | Calculados al cargar (sección 4) |
| Nombre de fila (`SpeciesRow::name`) | 6 | Clave del mapa, no es clave YAML |

Totales de hojas YAML leídas: **353** (149 + 204), de ellas 329 escalares (284 `double`, 20 `int`, 6 `bool`, 19 `string`) y 24 listas/tablas/mapas (6 en secciones no-especie + 18 por especie).

Por tipo C++ (un miembro de struct cuenta una vez, sin expandir por especie):
- Escalares: 143 en secciones no-especie (116 double + 20 int + 7 string).
- Por especie, un solo `SpeciesRow` define 34 claves YAML: 28 double, 1 bool, 2 string, 3 listas.
- Listas, tablas o mapas: 9 miembros distintos (`habitat_types.types`, `habitat_types.dynamics`, `species.rows`, `species.neutral_weights`, `SpeciesRow.weights`, `SpeciesRow.activity_weights`, `SpeciesRow.pref`, `integration.phase_duration_hours`, `mobility.out_fraction`, `mobility.indoor_fraction`, y `HabitatCfg.persistent_zone` derivado).
- Structs anidados: 24 (uno por sección del YAML).

Por especie (`species.<fila>.*`): 34 claves, es decir, **34 constantes distintas × 6 filas = 204 valores**. Es la parte del catálogo con más multiplicidad.

Hecho: el brief habla de "~75 llamadas" a `load_config()`. Las llamadas en código no-test están dispersas en unos 25 ficheros (`include/mal_abm_fast/*.hpp` y `src/*.cpp`), con la mayoría en `wire.hpp` (20 usos). No recontado de forma exacta.

---

## 2. Constantes por sección (tabla resumen)

Columnas: sección, nº de hojas, tipo predominante, cómo se valida en Python, y uso en el motor. La tabla por campo (ruta, tipo, unidad, default, líneas del validador, uso) está en el Anexo A.

| Sección (`config.hpp`) | Hojas | Tipo | Rango/invariante Python | Uso en motor C++ |
|---|---:|---|---|---|
| `contracts` (ContractsCfg, 43-56) | 3 | string | sólo tipo | `cogs_state` (wire.hpp) sí; `env_nc` y `habitat` declarados (`env_nc` sin consumidor C++) |
| `habitat_types` (HabitatCfg, 62-67) | 2 + 2 derivados | lista + mapa | Σ/cardinalidad de persistentes | Sí (viz.cpp:402, habitat_availability) |
| `pluvial` (PluvialCfg, 72-87) | 4 | double | sólo tipo (131-134) | `rain_scale_mm`, `dry_memory_days`, `delta_days` sí; `cold_start_z` sí (`coordinator.cpp:46`; la API lo reaplica en el borde del primer día, `pybind_module.cpp:190-193`) |
| `aquatic_stress` (AquaticStressCfg, 92-114) | 6 | double/int | `desicc_late_*` ≥ 0 (920-922) | Sí (aquatic_stress.hpp, pool_aquatic.cpp) |
| `urban` (UrbanCfg, 118-127) | 2 | double | sólo tipo (149-150) | Sí (habitat_availability.hpp) |
| `species` (SpeciesCfg + SpeciesRow, 129-224) | 3 + 34×6 | ver Anexo B | Σ=1 y radios anidados (sección 5) | Sí, todas las filas usadas por el motor salvo las marcadas en Anexo B |
| `geodesy` (GeodesyCfg, 228-236) | 2 | double | `metres_per_deg_lat` = π·R/180 ±1e-9 (ver 4) | Sí (engine.cpp:63; wire.hpp) |
| `ingest` (IngestCfg, 243-289) | 14 | double/int/string | `nodata_sentinel<0`, `coastline_buffer_m≥0`, `sea_water_floor∈(0,1)` | Mayoría sólo Python (ver Anexo A) |
| `adults` (AdultsCfg, 293-311) | 5 | double | sólo tipo (256-260) | Sí (wire.hpp) |
| `eip` (EipCfg, 315-322) | 2 | double | sólo tipo (265-266) | Sí (eip.hpp) |
| `transmission` (TransmissionCfg, 327-351) | 7 | double/int | probabilidades y días (813-832) | Sí (transmission.hpp:141-151) |
| `thermal` (ThermalCfg, 356-398) | 14 | double | orden tmin<topt<tmax y escalas>0 (843-862) | Sí (thermal_responses.hpp, birth_rate.hpp) |
| `gonotrophic` (GonotrophicCfg, 403-430) | 8 | double/int | cadena de lote 0<min≤mean≤max≤n (866-874) | Sí (gonotrophic_cycle.hpp) |
| `dispersal` (DispersalCfg, 435-457) | 7 | double/int | horas en [0,24), noche no vacía (876-884) | Sí (multirate_scheduler.hpp, engine.cpp) |
| `host_seeking` (HostSeekingCfg, 462-494) | 9 | double/int/string | positivos (586-590), `heuristic_mode` enum | Sí (engine.cpp:583, mosquito_submodel.cpp:797) |
| `oviposition` (OvipositionCfg, 498-510) | 4 | int/double | radio>0, pesos en (0,1] (899-902) | Sí (pool_oviposition.cpp) |
| `integration` (IntegrationCfg, 592-608) | 7 | array/double | Σ fases=24 (593-599), `dt_terminal<dt_olfactory` (606-608) | Parcial: `dt_*`, `landing_*` sí; `plume_memory_s` y `directed_flight_budget_h` NO (sección 4 y 7) |
| `mating` (MatingCfg, 611-656) | 21 | double/int/string | varios (611-647) | Parcial (ver Anexo A) |
| `mobility` (MobilityCfg, 661-670) | 4 miembros (14 hojas YAML) | double/array | fracciones en [0,1] (494-510) | Sí (ver Anexo A) |
| `aquatic_stages` (AquaticStagesCfg, 514-528) | 4 | double/int | sólo tipo (381-384) | Sí (ver Anexo A) |
| `pools` (PoolsCfg, 531-553) | 9 | double | `0<area_min<area_max` y positivos (886-897) | Sí (ver Anexo A) |
| `larva` (LarvaCfg, 556-561) | 2 | double | `s0∈(0,1]`, `capacity>0` (904-907) | Sí (ver Anexo A) |
| `rain_loss` (RainLossCfg, 564-581) | 8 | double | `l_max∈(0,1]`, `q_ref>0`, ratios∈[0,1] (908-916) | Sí (ver Anexo A); `egg_ratio` y `pupa_ratio` valen 0 en el YAML |
| `cohort` (CohortCfg, 584-589) | 2 | double | >0 (917-919) | Sí (pool_cohort_bank.cpp) |

Notas de la tabla:
- "Uso en motor" = acceso directo `.campo` o `->campo` en código C++ fuera de `config.*`, `config_dump.cpp` y tests. Es una aproximación (ver sección 7): un nombre compartido por dos structs puede dar falso positivo.
- Las 21 entradas del Anexo marcadas como SIN USO son las que sólo se cargan, validan o vuelcan.

---

## 3. Listas, tablas y structs (las más delicadas de editar)

| Miembro | Tipo C++ | Forma | Dónde se lee / valida |
|---|---|---|---|
| `habitat_types.types` | `std::vector<std::string>` (config.hpp:63) | 6 nombres, orden fijo ("frozen order (py API)") | config.cc:537-538; validación de cardinalidad en Python. Cambiar el orden rompe el índice de la API Python. |
| `habitat_types.dynamics` | `std::map<std::string, std::string>` (config.hpp:64) | 6 pares hábitat→`persistent`/`pluvial` | config.cc:539-545; Python: `Literal["persistent","pluvial"]` (config_validation.py:126), `1 ≤ n_persistent ≤ len(types)` (676-679). |
| `HabitatCfg.persistent_zone` | `std::array<bool, kNumZoneId>` (config.hpp:66) | DERIVADO (ver 4) | config.cc:1141-1146 |
| `SpeciesRow.weights` | `std::array<double, kNumZoneId>` (config.hpp:135) | 6 zonas (`jrc, urban, wetland, open, crop, forest`); YAML usa 6 nombres de hábitat, `wetland_pluvial` = 0 | config.cc:596-610 (nombre→ZoneId; `wetland_pluvial` se salta, `zone_id_of_habitat` devuelve nullopt, config.cc:484-496). Σ=1 en Python (config_validation.py:698-712). |
| `SpeciesRow.activity_weights` | `std::array<double, 4>` (config.hpp:137) | [DAY, EVENING, NIGHT, DAWN], Σ=1 | config.cc:620-633 (exige lista de 4); Σ en config_validation.py:738-744. |
| `SpeciesRow.pref` | `std::array<double, 5>` (config.hpp:138-139) | [human, cattle, goat, sheep, wildlife→OTHER], Σ=1 | config.cc:637-650 (claves fijas); Σ en config_validation.py:725-731. |
| `SpeciesCfg.rows` | `std::map<std::string, SpeciesRow>` (config.hpp:219) | 6 filas fijas (`kNamedSpecies`, config.cc:364-365) | config.cc:592-736. Si falta una fila el loader la omite (`if (row == nullptr) continue;`, config.cc:594) y el error aparece después al usarla (`species_params.cpp:59-64`). |
| `SpeciesCfg.neutral_weights` | `std::array<double, kNumZoneId>` (config.hpp:223) | Mapa de pesos de la fila neutral | config.cc:739-752 |
| `IntegrationCfg.phase_duration_hours` | `std::array<double, 4>` (config.hpp:595) | [DAY, EVENING, NIGHT, DAWN] en horas, suma 24 | config.cc:758-768 (C++: sólo tamaño 4); suma y positividad en config_validation.py:593-599. |
| `MobilityCfg.out_fraction` | `std::array<std::array<double, 2>, 4>` (config.hpp:667) | `[phase][sex]`, phase = DAY, EVENING, NIGHT, DAWN; sex = 0 female, 1 male | config.cc:1118-1128 |
| `MobilityCfg.indoor_fraction` | `std::array<double, 4>` (config.hpp:669) | Por fase | config.cc:1129-1132 (aprox.) |
| `SpeciesRow.anemotaxis_rule`, `wind_reference`, `name` | `std::string` | Categórico / string / clave | config.cc (lectura de string); `anemotaxis_rule` y `wind_reference` no los usa el motor (Anexo B). |
| `HostSeekingCfg.heuristic_mode` | `std::string` (config.hpp:484) | enum: `approx` o `oracle` | config.cc:965-970 (única comprobación de dominio en C++). |
| `ContractsCfg` (3 strings) | `std::string` | Versiones de contrato | config.cc, lectura al inicio de `parse_config_file` (sin comparación en C++; `config.hpp:43-56`). |

Structs anidados (24, uno por sección): ver 2 y `config.hpp:674-735`. Los structs de sección son copiables por valor (`PoolsCfg cfg = load_config().pools;`, `pools_dump.cpp:68`). El resto de structs son de sólo lectura por la referencia `const`.

Cuidado con las listas: editar `activity_weights`, `phase_duration_hours` o `out_fraction` sin mantener Σ=1 o Σ=24 no lo detecta el C++; sólo el validador Python. Editar `habitat_types.types` (orden) cambia el índice de la API Python sin ningún error en C++ (config.hpp:63).

---

## 4. Constantes derivadas y precomputadas

1. **`habitat_types.num_persistent`** (config.hpp:65). DERIVADO al cargar: cuenta `dynamics == "persistent"` (config.cc:1136-1140). No está en el YAML. Python lo deriva de nuevo (config_validation.py:676-678 y 931-934; `mal_core/habitat/config.py:107`). Editar `dynamics` exige que coincida con este conteo. El consumidor C++ no está trazado línea a línea.
2. **`habitat_types.persistent_zone`** (config.hpp:66). DERIVADO: `ZoneId → (dynamics == persistent)` (config.cc:1141-1146). Usado sólo en `viz.cpp:402` (hecho por grep).
3. **Pre-transformación de pesos por especie** (config.cc:596-610; neutral en 739-752). Los nombres de hábitat se convierten a `ZoneId` una sola vez (tabla `zone_id_of_habitat`, config.cc:484-496). Consecuencia: añadir un hábitat nuevo exige tocar la tabla C++ además del YAML. Hecho: el YAML lo describe en su cabecera (`model_constants.yaml:45-51`).
4. **`SpeciesRow.directed_flight_budget_h`** (config.hpp:188-189). DERIVADO según su comentario y el YAML (línea 80): `daily_move_capacity_m / flight_speed_ms / 3600`. Para `coluzzii`: 590 / 0.3375 / 3600 = 0.48559 y el YAML guarda 0.4856. El validador Python **exige** coincidencia con tolerancia absoluta 1e-3 (config_validation.py, función `_check_movement_blood_male_keys`, líneas ~566-575). El C++ no recalcula: sólo lee el valor (config.cc:703-705). Editar `flight_speed_ms` o `daily_move_capacity_m` sin recalcular este campo rompe la validación Python, no el binario.
5. **`integration.directed_flight_budget_h`** (config.hpp:596-597). Comentario "DERIVADO: 590 m / flight_speed_ms / 3600" (config.hpp:596; YAML 410). Python sólo verifica que sea >0 (config_validation.py:600-605). Ver 6: el motor no lo lee.
6. **`metres_per_deg_lat`** (YAML línea 278). Literal derivado de `earth_radius_m` por `π·R/180`; el validador exige ±1e-9 (config_validation.py:750-755, `geodesy`). El motor lo usa como valor directo (engine.cpp:63).
7. **`mating.swarm_capture_radius_m`** (YAML 623). Literal igual a `swarm_radius_m + male_female_detection_distance_m` (0.5 + 0.2 = 0.7). El validador exige igualdad ±1e-9 (config_validation.py:641-644). El C++ usa sólo `swarm_capture_radius_m` (ver Anexo A para los lugares de uso; no trazado línea a línea).
8. **`SpeciesParams.gonotrophic_days`** (species_params.hpp:84-87). Espejo de `gonotrophic.cycle_duration_days`, marcado "legacy mirror, no runtime consumer" (species_params.cpp:~84-90 y la cabecera del struct). Conserva un valor copiado que puede quedar desalineado.
9. **Redondeos al usar** (no en la config): `gonotrophic.cycle_duration_days` y `first_cycle_days` se redondean hacia arriba y `resting_duration_days` a entero según comentarios del YAML (líneas 363-370). Son reglas de uso, no derivadas almacenadas.
10. **`SpeciesRow.wetland_pluvial`**: el peso wetland de C++ se asigna a `wetland_persistent` en Python (YAML 49-51); en C++ `wetland_pluvial` se descarta (config.cc:600-606).

---

## 5. Invariantes entre constantes

Todas las comprobaciones de dominio que existen están en `config_validation.py` (pydantic, `extra="forbid"`, `strict=True` en cada modelo: config_validation.py:107-109). El C++ sólo comprueba lo que se lista en el último apartado.

Invariantes de orden ("a < b" o similares):
- Radios de la cascada de la especie: `terminal_radius_m < visual_radius_m < olfactory_radius_m < co2_activation_radius_m` (config_validation.py:557-561).
- `exploration_range_m >= co2_activation_radius_m` (562-565).
- `first_cycle_target_ul > blood_meal_target_ul` (574-576).
- `meal_size_min_ul <= blood_meal_size_ul` (577-579).
- `swarm_visual_radius_m < swarm_olfactory_radius_m` (645-648).
- `dt_terminal_s < dt_olfactory_s` (606-608).
- Tiempos térmicos: `efd_tmin_c < efd_topt_c < efd_tmax_c` (843-847) y, por etapa, `tmin < tmax` y `scale > 0` (855-862).
- Lote de huevos: `0 < egg_batch_min <= egg_batch_mean <= egg_batch_max <= egg_batch_n` (869-874).
- Área de charcas: `0 < area_min_m2 < area_max_m2` (889-890).
- Fracción de persistentes: `1 <= n_persistent <= len(types)` (676-678).
- Noche: `night_start_hour != night_end_hour` (882-884); horas en `[0, 24)` (878-881).

Sumas y acotaciones:
- Σ `species.<row>.weights` = 1 ±1e-9 (698-712).
- Σ `species.<row>.pref` = 1 ±1e-9 (725-731).
- Σ `species.<row>.activity_weights` = 1 ±1e-9, 4 fases (738-744).
- Σ `integration.phase_duration_hours` = 24, cada uno > 0 (593-599).
- Σ `wildlife.weights` = 1 (801; sólo Python, sección `wildlife` que no está en `ModelConfig`).
- Probabilidades y fracciones en [0,1]: `p_animal`, `casting_probability`, `male_detection_q`, `mobility.*`, `male_fraction_default`, etc. (533, 612-617, 494-510).
- `exploration_step_correlation ∈ [0,1)` (536-539); `casting_angle_deg ∈ [0,180]` (540-543); `anemotaxis_deviation_deg ∈ [0,90]` (544-547).
- `male_females_per_night_max >= 1` (636-637).
- `swarm_capture_radius_m = swarm_radius_m + male_female_detection_distance_m` (641-644).
- `pools.area_xi_correlation ∈ [0,1]` (887-888); `water_block_min_fraction ∈ (0,1]` (894-895); `shoreline_width_m > 0` (896-897).
- `larva.survival_s0 ∈ (0,1]`, `capacity_per_m2 > 0` (904-907).
- `rain_loss.l_max ∈ (0,1]`, `q_ref > 0` (909-912); `stage_ratio_*`, `egg_ratio`, `pupa_ratio ∈ [0,1]` (913-915).
- `version > 0` (657-658).
- `ingest.nodata_sentinel < 0` y `nodata_sentinel_int < 0` (757-764); `coastline_buffer_m >= 0` (769-772); `sea_water_floor ∈ (0,1)` (773-776).
- Cuencas hidro: `aquatic_stress.desicc_late_grace_days >= 0`, `desicc_late_daily >= 0` (920-922).
- `cohort.*` > 0 (917-919).

Invariantes sólo en C++:
- `host_seeking.heuristic_mode ∈ {approx, oracle}` (config.cc:965-970).
- Claves prohibidas (`humidity`, `soil`, `lambda_h`, `s_c`, `s_w`) en cualquier nivel (config.cc:505-520).
- Listas de tamaño fijo: `activity_weights` y `phase_duration_hours` con 4 elementos (config.cc:625-629, 760-764) y 6 filas de especie (config.cc:364-365).

Invariantes que faltan en C++ pero existen implícitamente en el uso:
- `species.default_species` debe existir en `rows`. El C++ no lo comprueba (config.cc:590-591 sólo lee el string). Al usarla, `s.rows.at(s.default_species)` lanza `std::out_of_range` (species_params.hpp:25-27) y `species_params_for` lanza `std::invalid_argument` (species_params.cpp:59-64). Python sí lo valida (config_validation.py:683-686).

Lo que el C++ acepta sin validar (hecho): cualquier valor numérico finito que parsee (config.cc:181, 196 con `std::isfinite`). No hay rangos.

---

## 6. Cómo se sobrescribe hoy

1. **Estado anterior a la API de estado.** Hoy existe `change_constant` (`pybind_module.cpp`), que aplica las ediciones al borde del día siguiente; las clasificaciones de qué se puede editar están en `constantes-sin-efecto.md`. Lo que sigue describe la situación previa. `load_config()` devuelve `const ModelConfig&` a partir de un `static const` (config.cc:1209-1216; config.hpp:739). Todas las referencias del motor son `const&` o copias. Cambiar una constante en caliente requiere romper esa invariante.
2. **Vía anterior a la API: reescribir el YAML y reiniciar el proceso.** La ruta se resuelve con `MAL_MODEL_CONSTANTS` o por búsqueda hacia arriba desde el ejecutable (config.cc:1183-1202; config.hpp:744-748). La carga ocurre una vez por proceso.
3. **Los scripts de calibración escriben una copia del YAML y apuntan la variable de entorno a ella.** Ejemplos:
   - `mal-core/src/mal_core/abm/calibration/q_package/engine_io.py:196-213`: guarda el valor anterior, fija `MAL_MODEL_CONSTANTS` y lo restaura en `finally`.
   - `calibration/mobility_2d/run_accra.py:47`: `write_pool_constants(a.out / "model_constants.yaml", ov)`.
   - `calibration/swarm_8c/e43_long_run.py:12` y `:95`: escribe una copia y la pasa como `env={"MAL_MODEL_CONSTANTS": ...}`.
   - Patrón: un proceso hijo por configuración. Era la forma de "editar" constantes antes de la API de estado.
4. **Overrides de la CLI del binario, fuera de `ModelConfig`.** Se copian a variables locales de `main.cpp` antes de usarlas:
   - Transmisión: `main.cpp:441-458` copia `TransmissionCfg` a variables locales. Las opciones `--beta-hv`, `--beta-vh`, `--human-incubation-days`, `--human-infectious-days`, `--immunity-duration-days`, `--initial-human-prevalence`, `--initial-vector-infected-frac` (main.cpp:714-800) sobrescriben esas copias, no la configuración. `TransmissionParams` tiene su propia copia (transmission.hpp:141-151).
   - Modo de heurística: `--heuristic-mode` (main.cpp:687) → `engine.set_heuristic_mode(...)` (main.cpp:1126-1127; engine.hpp:148). Sobrescribe `host_seeking.heuristic_mode` sólo para esa corrida.
   - Modelo q: `--round-model` (main.cpp:698) → `engine.load_round_model(...)` (main.cpp:1133-1134).
   - Densidad y separación de enjambres: si no se da el archivo, se usan `mating.swarm_markers_per_km2` y `mating.swarm_min_separation_m` (main.cpp:913-934).
5. **Escenario (`--scenario`, main.cpp:557).** Carga un `ScenarioSpec` (seeding.hpp:70-114) con agentes, charcas, humanos y ganado. No encontré ningún campo del escenario que sobrescriba un campo de `ModelConfig` (búsqueda por nombre en `seeding.hpp` y `main.cpp`; NO ENCONTRADO). Lo que sí hace: si el escenario trae charcas, se usan en lugar del registro generado a partir de `pools.*` (pool_runtime.cpp, constructor, bloque `if (spec_ && !spec_->pools.empty())`). Es decir, sustituye la generación, no la constante.
6. **Selección de especie.** No hay flag `--species` en `main.cpp` (lista de `add_option/add_flag` revisada, líneas 474-809; NO ENCONTRADO). La especie activa es `species.default_species` (YAML 44 = `coluzzii`), que se lee en `engine.hpp:207-208`: `species_params_ = species_params_for(species_id_from_row_name(load_config().species.default_species))`. El engine sobrescribe la especie del submodelo con `set_species` (engine.cpp:231), porque `mosquito_submodel.hpp:357` tiene `ANOPHELES_COLUZZII` como valor por defecto. Mapa id↔fila: `species_params.cpp:23-50` (`yaml_name` y `species_id_from_row_name`). Las cascadas por especie usan `CascadeParams::for_species(species_params_.id)` (engine.cpp:141, 188).
7. **Validación en la CLI Python.** Cada comando `malariasim` valida el YAML antes de ejecutarse (`mal-core/src/mal_core/cli.py:78-95`, decorador `_requires_model_constants`). No aplica a la invocación directa del binario.

---

## 7. Dudas abiertas

Hechos observados que no son error por sí mismos (redactados antes de la API de edición, que ya existe; el estado vigente de cada constante está en `constantes-sin-efecto.md`):

1. **`integration.plume_memory_s` y `integration.directed_flight_budget_h` no se leen.** Las únicas lecturas están en `config_dump.cpp` y en comentarios. La cascada toma ambos valores de la fila de especie ("the species row wins", `host_cascade.cpp:466-470`). Hecho. Decisión pendiente: eliminar o documentar como ruta muerta. Editarlas no cambia nada del motor.
2. **Campos de especie sin consumidor en el motor.** `blood_meal_target_ul`, `first_cycle_target_ul`, `blood_meal_size_ul`, `meal_size_min_ul`, `blood_meal_refractory_days`, `eggs_per_ul`, `arrested_daily_survival`, `aestivation_supported`, `anemotaxis_rule`, `wind_reference`. Hecho: no aparecen fuera de `config.*`, `config_dump.cpp` y la lista de claves de `habitat/config.py`. Inferencia: el motor de sangre y ciclo gonotrófico usa `GonotrophicCfg` y constantes propias. Pendiente de confirmar con el equipo, porque el YAML las marca como [EP] con valor.
3. **`mating.swarm_radius_m` y `male_female_detection_distance_m` sólo sirven de validador.** El C++ usa `swarm_capture_radius_m` (YAML 623). Si se edita el radio del enjambre sin cambiar `swarm_capture_radius_m`, el motor no lo nota y sólo lo detecta Python (config_validation.py:641).
4. **Constantes de apareamiento sin consumidor.** `p_mate_pairs_per_individual`, `p_mate_size_exponent` (marcada RESERVADA en el YAML, línea 616-617), `local_swarm_male_offer_factor`, `pairs_per_male_slope`, `pairs_intercept`. Hecho: sin uso fuera de `config.*`. Inferencia: son referencia de calibración.
5. **Constantes de máscara sin consumidor en todo el repo.** `ingest.min_dilation_radius_cells`, `ingest.ocean_mask_threshold`, `ingest.land_mask_threshold`. Hecho: sólo se cargan y validan (la propia cabecera de `config.hpp:266-278` lo dice para varias de ellas).
6. **Consumidores de ingesta que no están en `mal-core`.** `nodata_sentinel_int`, `valid_count_epsilon` y `coastline_resolution` los lee `mal-commonlib` (`data/loaders/dynamic_world.py:111-112`, `coastline.py:128-129`, `jrc_gsw.py`). Hecho: el YAML los documenta como consumidos por Python. El catálogo los marca "Python".
7. **`pluvial.cold_start_z` lo usan también Python y C++.** Python: `habitat/pools.py:112`, `habitat/availability.py:71`. C++: `coordinator.cpp:46`, que lo toma al construir el motor (corrección de la versión anterior de este punto, que decía que el C++ no lo leía). Pregunta sin verificar: ¿el engine arranca con z=0 de forma implícita en algún otro camino?
8. **El C++ ignora claves desconocidas sin error.** Su cabecera dice que lo son "Python validator (R2)" (config.cc:358-362). Una clave que falta sí da error con la lista completa (config.cc:375-478). Riesgo: una clave nueva añadida al YAML pasa en silencio si el binario no pasa por el validador Python.
9. **Duplicidad del contrato y del validador.** La ruta de validación está en tres sitios: el YAML (`model_constants.yaml:1-5`), `config.cc:3-4` y `config_validation.py:1-40`. Los comentarios del YAML citan en algunos casos a `config_validation.py` como fuente (p. ej. `mobility`, config.hpp:657-659), pero no cuento con una comprobación automática de que todos los campos tengan regla.
10. **Campos sin regla de rango en Python.** Sólo tipo (declaración pydantic): `adults.*`, `eip.*`, `pluvial.*`, `urban.*`, `contracts.*`, `aquatic_stages.*`, `oviposition.timeout_days`, `habitat_types.types` (lista). Ver columna "Validación Python" del Anexo A.
11. **`default_species` sin comprobación en C++.** Ver sección 5. Un valor inexistente no se detecta en el arranque del binario.
12. **Relación de tolerancia del validador.** `directed_flight_budget_h` usa tolerancia absoluta 1e-3 (ver sección 4). La de `metres_per_deg_lat` es relativa 1e-9. No es un error, pero un cambio pequeño de `flight_speed_ms` puede pasar la validación sin recalcular el derivado.
13. **Llamadas `load_config()` en el brief.** El brief dice ~75; no recontado con exactitud.

Método: todas las cifras de los Anexos salen de dos ficheros generados en el scratchpad (`catalog.json` y `annex_rows.json`) con cruce automático contra el YAML y el código. Los usos "motor C++" son por acceso `.campo` y pueden incluir falsos positivos por nombres repetidos (p. ej. `plume_memory_s` aparece en `CascadeParams`).

## Anexo A. Tabla completa de constantes (secciones no-especie)

Una fila por clave hoja de `model_constants.yaml` que lee `ModelConfig` (excluye las secciones contenedoras). Valor = default del YAML (`config/model_constants.yaml`). Validación Python = líneas de `mal-core/src/mal_core/config_validation.py` donde aparece el campo (pydantic: `strict=True`, `extra="forbid"` en todas las secciones). Validación C++: sólo tipo de la clave (`config.cc`); las únicas comprobaciones de dominio en C++ son `host_seeking.heuristic_mode` (config.cc:965-970) y las claves prohibidas (config.cc:505-520). Uso: "motor C++" = acceso por campo (`.campo`/`->campo`) fuera de config.*, config_dump.cpp y tests; "Python" = aparece por nombre en otro módulo Python (ruidoso en nombres genéricos); "SIN USO" = sólo se carga, valida o vuelca.

| Ruta | Tipo C++ | Unidad | Default YAML | Validación Python (líneas) | Uso | Comentario YAML |
|---|---|---|---|---|---|---|
| `contracts.env_nc` | `std::string` | [string] | `"3.0"` | 118,661 | Python: cli.py, coherence_signals.py, daily_nc.py, env.py | [string] contrato del env NC (entrada habitat; daily_nc.py) |
| `contracts.cogs_state` | `std::string` | [string] | `"5.0"` | 119,662 | motor C++ | [string] contrato del state COG + sidecar (wire.hpp): una banda, adult_cell_count |
| `contracts.habitat` | `std::string` | [string] | `"5.0"` | 26,67,117,120,124,130,148,194,242,243,663,797,803,932,938,945 | motor C++ | [string] contrato del artefacto de fracciones por clase a 100 m y del registro de charcas  |
| `habitat_types.types` | `std::vector<std::string>` | — | `["surface_persistent", "wetland_persistent", "urban_persistent", "wetland_pluvial", "open_pluvial", "crop_pluvial"]` | - | motor C++ |  |
| `habitat_types.dynamics` | `std::map<std::string, std::string>` | [categórico] | `{"surface_persistent": "persistent", "wetland_persistent": "persistent", "urban_persistent": "persistent", "wetland_pluvial": "pluvial", "open_pluvial": "pluvial", "crop_pluvial": "pluvial"}` | 26,27,126,655,672,674,676,933,940,947 | motor C++ | [categórico] respuesta temporal k(g): persistent → A=1; pluvial → A=z |
| `pluvial.rain_scale_mm` | `double` | [mm] | `2.5` | 131 | motor C++ | [mm] escala de lluvia del relleno pluvial (valor del motor; alineado con scorers d19/d20) |
| `pluvial.dry_memory_days` | `double` | [días] | `5.0` | 132 | motor C++ | [días] τ_ref de memoria seca (único espejo 1:1 correcto) |
| `pluvial.delta_days` | `double` | [días] | `1.0` | 133 | motor C++ | [días] paso temporal normal |
| `pluvial.cold_start_z` | `double` | [adimensional] | `0.0` | 134 | C++: coordinator.cpp. Python: availability.py, calibrate_persistence.py, pools.py | [adimensional] z inicial de arranque/warm-up |
| `aquatic_stress.desicc_grace_days` | `double` | [días] | `5.0` | 139 | motor C++ | [días] días secos de gracia antes de desecar |
| `aquatic_stress.desicc_base_daily` | `double` | [1/día] | `0.1` | 140 | motor C++ | [1/día] techo diario del ramp de desecación |
| `aquatic_stress.desicc_ramp_decay` | `double` | [1/día] | `0.3` | 141 | motor C++ | [1/día] exponente del ramp de desecación |
| `aquatic_stress.vulnerable_instar_max` | `int` | [instar] | `2` | 142 | motor C++ | [instar] último instar vulnerable a desecación (EGG + L1 + L2) |
| `aquatic_stress.desicc_late_grace_days` | `double` | [días] | `1.0` | 143,920 | motor C++ | [días] días secos de gracia de L3–L4 y pupas [EP] (plan charcas-individuales, TP §5) |
| `aquatic_stress.desicc_late_daily` | `double` | [1/día] | `0.5` | 144,920 | motor C++ | [1/día] mortalidad diaria de L3–L4 y pupas tras la gracia [EP] |
| `urban.beta_urban` | `double` | [adimensional] | `0.75` | 149 | motor C++ | [adimensional] H_urban = beta_urban · lc_built |
| `urban.rain_pools_built_damage` | `double` | [adimensional] | `0.3` | 150 | motor C++ | [adimensional] h[open_pluvial] += valor · lc_built |
| `species.default_species` | `std::string` | [string] | `"coluzzii"` | 28,201,683,685,686 | motor C++ | [string] fila de especie activa por defecto |
| `species.neutral.weights` | `std::array<double, kNumZoneId>` | — | `{"surface_persistent": 0.25, "wetland_persistent": 0.15, "urban_persistent": 0.15, "wetland_pluvial": 0.0, "open_pluvial": 0.4, "crop_pluvial": 0.05}` | - | motor C++ |  |
| `geodesy.earth_radius_m` | `double` | [m] | `6371008.8` | 29,217,748,754 | motor C++ | [m] radio medio WGS84 (el lado vivo es el C++, wire.hpp) |
| `geodesy.metres_per_deg_lat` | `double` | [m/°] | `111195.08023353292` | 29,218,750,753,755 | motor C++ | [m/°] = π·R/180 exacto (el loader valida la |
| `ingest.nodata_sentinel` | `double` | [float] | `-9999.0` | 223,757,759,760 | motor C++ | [float] sentinel NoData congelado (COGs C++ ⇄ relectura py atol=1.0) |
| `ingest.nodata_sentinel_int` | `int` | [int] | `-9999` | 224,761,763,764 | Python: dynamic_world.py, ghsl.py, host_utils.py | [int] mirror int del sentinel (label-mode; dynamic_world.py) |
| `ingest.residential_from_indoor_frac` | `double` | [fracción] | `0.8` | 225,821,822 | motor C++ | [fracción] host_landscape: residential = |
| `ingest.coastline_buffer_m` | `double` | [m] | `2000.0` | 228,769,771,772 | Python: coastline.py, daily_nc.py, gen_concepts_values.py | [m] ancho de la BANDA COSTERA (aguas someras que |
| `ingest.coastline_resolution` | `std::string` | [GSHHG] | `"f"` | 229,765,767,768 | Python: coastline.py, gen_concepts_values.py | [GSHHG] resolución del shapefile: c/l/i/h/f. |
| `ingest.sea_water_floor` | `double` | [fracción] | `0.05` | 230,773,775,776 | Python: coastline.py, daily_nc.py | [fracción] land_frac por debajo de este umbral = agua. |
| `ingest.cell_size_hint_m` | `double` | [m] | `1000.0` | 231 | motor C++ | [m] resolución por defecto del hint de celda |
| `ingest.min_dilation_radius_cells` | `int` | [celdas] | `1` | 232 | SIN USO (solo carga/valida/vuelca) | [celdas] radio mínimo de dilatación de la máscara |
| `ingest.fill_frac_valid_max` | `double` | [fracción] | `0.5` | 233 | Python: daily_nc.py | [fracción] celda válida si su fracción NoData es menor que este tope |
| `ingest.ocean_mask_threshold` | `double` | [fracción] | `0.5` | 234 | SIN USO (solo carga/valida/vuelca) | [fracción] umbral de la máscara de océano |
| `ingest.land_mask_threshold` | `double` | [fracción] | `0.5` | 235 | SIN USO (solo carga/valida/vuelca) | [fracción] umbral de la máscara de tierra |
| `ingest.valid_count_epsilon` | `double` | [cuentas] | `1e-09` | 236 | Python: dynamic_world.py, jrc_gsw.py | [cuentas] tolerancia para considerar cero el conteo válido |
| `ingest.grid_degrees_step_max` | `int` | [°] | `1` | 237 | Python: daily_nc.py | [°] paso máximo implícito al reconstruir rejillas en grados |
| `ingest.nc_compression_level` | `int` | [nivel] | `4` | 238 | Python: daily_nc.py, make_synthetic_aoi.py | [nivel] compresión zlib del NC (config de fichero, no modelo) |
| `adults.daily_mort_basal` | `double` | [prob/día] | `0.87` | 256 | motor C++ | [prob/día] supervivencia basal diaria (nombre histórico `mort`; |
| `adults.opt_c` | `double` | [°C] | `25.0` | 257 | motor C++ | [°C] centro de la gaussiana de supervivencia (Lardeux) |
| `adults.sigma_c` | `double` | [°C] | `15.0` | 258 | motor C++ | [°C] ancho térmico de la gaussiana (Lardeux) |
| `adults.mort_cap` | `double` | [fracción] | `0.93` | 259 | motor C++ | [fracción] cota superior del clamp de p_d (supervivencia) |
| `adults.mort_floor` | `double` | [fracción] | `0.6` | 260 | motor C++ | [fracción] cota inferior del clamp de p_d (supervivencia) |
| `eip.base_c` | `double` | [°C] | `16.0` | 265 | motor C++ | [°C] piso térmico del modelo de grados-día |
| `eip.threshold_gd` | `double` | [grados-día] | `110.0` | 266 | motor C++ | [grados-día] cota de infectividad del EIP |
| `transmission.beta_hv` | `double` | [prob/mordida] | `0.4` | 271,813 | motor C++ | [prob/mordida] humano→vector (infecciosa) |
| `transmission.beta_vh` | `double` | [prob/mordida] | `0.5` | 272,814 | motor C++ | [prob/mordida] vector→humano (infecciosa) |
| `transmission.human_incubation_days` | `int` | [días] | `12` | 273,827,828 | motor C++ | [días] E_H→I_H (periodo intrínseco) |
| `transmission.human_infectious_days` | `int` | [días] | `20` | 274,829,830 | motor C++ | [días] I_H→R_H/S_H |
| `transmission.human_immunity_days` | `int` | [días] | `180` | 275,831,832 | motor C++ | [días] R_H→S_H (solo con --enable-immunity; default off) |
| `transmission.initial_human_prevalence` | `double` | [fracción] | `0.05` | 276,815,816 | motor C++ | [fracción] I_H inicial, modo uniform-legacy |
| `transmission.initial_vector_infected_frac` | `double` | [fracción] | `0.0` | 277,817,818 | motor C++ | [fracción] I_V inicial de hembras adultas |
| `thermal.efd_max_eggs_per_day` | `double` | [huevos·hembra⁻¹·día⁻¹] | `0.5` | 282,848,850,851 | motor C++ | [huevos·hembra⁻¹·día⁻¹] escala máxima de la curva de EFD (forma: Mordecai 2013; el máximo  |
| `thermal.efd_tmin_c` | `double` | [°C] | `16.0` | 283,843,846 | motor C++ | [°C] umbral inferior de reproducción (Mordecai 2013) |
| `thermal.efd_tmax_c` | `double` | [°C] | `34.0` | 284,843,847 | motor C++ | [°C] umbral superior de reproducción (Mordecai 2013) |
| `thermal.efd_topt_c` | `double` | [°C] | `25.0` | 285,843,846 | motor C++ | [°C] óptimo (normalización del modifier) (Mordecai 2013) |
| `thermal.egg_development_tmin_c` | `double` | [°C] | `10.0` | 286 | motor C++ | [°C] Brière-1 umbral inferior (forma: Mordecai 2013; límite de ajuste sobre datos de Bayoh |
| `thermal.egg_development_tmax_c` | `double` | [°C] | `40.0` | 287 | motor C++ | [°C] Brière-1 umbral superior (forma: Mordecai 2013; límite de ajuste sobre datos de Bayoh |
| `thermal.egg_development_scale` | `double` | [escala] | `0.00062` | 288 | motor C++ | [escala] a de rate=a·T·(T−TL)·√(TH−T) (forma: Mordecai 2013; ajuste: Bayoh & Lindsay 2003) |
| `thermal.larva_development_tmin_c` | `double` | [°C] | `10.0` | 289 | motor C++ | [°C] cuadrática umbral inferior (límite de ajuste sobre Bayoh & Lindsay 2003) |
| `thermal.larva_development_tmax_c` | `double` | [°C] | `40.0` | 290 | motor C++ | [°C] cuadrática umbral superior (límite de ajuste sobre Bayoh & Lindsay 2003) |
| `thermal.larva_development_scale` | `double` | [escala] | `0.001` | 291 | motor C++ | [escala] a de rate=a·(T−TL)·(TH−T) (calibrada Bayoh & Lindsay 2003; validada Agyekum 2022, |
| `thermal.pupa_development_tmin_c` | `double` | [°C] | `12.0` | 292 | motor C++ | [°C] Brière-1 umbral inferior (forma: Mordecai 2013; límite de ajuste sobre datos de Bayoh |
| `thermal.pupa_development_tmax_c` | `double` | [°C] | `40.0` | 293 | motor C++ | [°C] Brière-1 umbral superior (forma: Mordecai 2013; límite de ajuste sobre datos de Bayoh |
| `thermal.pupa_development_scale` | `double` | [escala] | `0.00066` | 294 | motor C++ | [escala] a de rate=a·T·(T−TL)·√(TH−T) (forma: Mordecai 2013; ajuste: Bayoh & Lindsay 2003) |
| `gonotrophic.cycle_duration_days` | `double` | [días] | `2.0` | 299,833,834 | motor C++ | [días] maduración tras el primer ciclo (redondeo ceil) |
| `gonotrophic.first_cycle_days` | `double` | [días] | `4.0` | 300,835,836 | motor C++ | [días] maduración del primer ciclo (ceil) |
| `gonotrophic.feeding_success_rate` | `double` | [fracción] | `0.825` | 301,819,820 | motor C++ | [fracción] PROBING→BLOOD_FED |
| `gonotrophic.egg_batch_mean` | `int` | [huevos] | `120` | 302,869,873 | motor C++ | [huevos] media del draw binomial |
| `gonotrophic.egg_batch_n` | `int` | [ensayos] | `240` | 303,866,868,870,874 | motor C++ | [ensayos] n del draw binomial |
| `gonotrophic.egg_batch_min` | `int` | [huevos] | `30` | 304,869,873 | motor C++ | [huevos] cota inferior del lote (solo sorteos positivos; un sorteo de 0 queda en 0) |
| `gonotrophic.egg_batch_max` | `int` | [huevos] | `170` | 305,870,874 | motor C++ | [huevos] cota superior del lote |
| `gonotrophic.resting_duration_days` | `double` | [días] | `0.5` | 306,837,838 | motor C++ | [días] BLOOD_FED→RESTING (redondeo int) |
| `dispersal.wind_migration_prob` | `double` | [1/día] | `0.05` | 311 | motor C++ | [1/día] probabilidad diaria de migración eólica |
| `dispersal.wind_flight_hours` | `double` | [h] | `4.0` | 312 | motor C++ | [h] duración del vuelo eólico (Huestis 2019: transporte nocturno; Faiman 2020: vuelo soste |
| `dispersal.wind_survival` | `double` | [fracción] | `0.85` | 313 | motor C++ | [fracción] supervivencia durante migración eólica (Sanogo 2021: alta supervivencia en ensa |
| `dispersal.wind_self_speed_ms` | `double` | [m/s] | `1.0` | 314 | motor C++ | [m/s] velocidad propia añadida al viento |
| `dispersal.flight_hour` | `int` | [h] | `20` | 315 | motor C++ | [h] hora de set_current_hour para el vuelo |
| `dispersal.night_start_hour` | `int` | [h] | `18` | 316,876,877,882,884 | motor C++ | [h] inicio de la ventana nocturna (dispersión eólica/multirate) |
| `dispersal.night_end_hour` | `int` | [h] | `6` | 317,878,879,882,884 | motor C++ | [h] fin exclusivo; si < start la ventana cruza medianoche |
| `host_seeking.starvation_days` | `int` | [días] | `7` | 322 | motor C++ | [días] inanición máxima sin hospedador antes de morir |
| `host_seeking.indoor_attraction_add` | `double` | [adimensional] | `0.72` | 323 | motor C++ | [adimensional] +(valor·indoor_fraction); engineering prior sin fuente documentada |
| `host_seeking.urbanicity_add` | `double` | [adimensional] | `0.2` | 324 | motor C++ | [adimensional] +(valor·urbanicity); engineering prior |
| `host_seeking.indoor_fraction_urban` | `double` | [fracción] | `0.72` | 325 | motor C++ | [fracción] endofilia urbana (An. gambiae) |
| `host_seeking.indoor_fraction_rural` | `double` | [fracción] | `0.3` | 326 | motor C++ | [fracción] endofilia rural |
| `host_seeking.heuristic_mode` | `std::string` | [categórico] | `"approx"` | 327,582,584,585 | motor C++ | [categórico] modo de la heurística de la fase 1: "approx" (modelo q entrenado) u "oracle"  |
| `host_seeking.animal_search_radius_m` | `double` | [m] | `50.0` | 328,586 | motor C++ | [m] R_a: radio de búsqueda de animal de la hembra sin personas (D-F, λ = ρ·π·R_a²); supues |
| `host_seeking.animal_jump_radius_m` | `double` | [m] | `50.0` | 329,586 | motor C++ | [m] radio del salto hacia el animal en la fase 2 (disco uniforme); sensibilidad 30 m [EP] |
| `host_seeking.animal_ratio_reference` | `double` | [adimensional] | `0.406` | 330,587 | motor C++ | [adimensional] r̄: razón animales/personas de referencia (AOI de calibración, celdas pobla |
| `oviposition.timeout_days` | `int` | [días] | `7` | 335 | motor C++ | [días] timeout de búsqueda de criadero |
| `oviposition.perception_radius_m` | `double` | [m] | `70.0` | 336,899,900 | motor C++ | [m] radio de percepción de charcas de la hembra grávida; techo por analogía con el olor de |
| `oviposition.edge_weight` | `double` | [adimensional] | `0.3` | 337,901 | motor C++ | [adimensional] peso de una charca abierta a distancia r_p respecto de la de distancia 0; f |
| `oviposition.none_weight` | `double` | [adimensional] | `0.3` | 338,901 | motor C++ | [adimensional] peso W_0 de la opción "ninguna", en la escala de w_tipo/w_max [EP] |
| `aquatic_stages.egg_daily_mort` | `double` | [1/día] | `0.08` | 381 | motor C++ | [1/día] mortalidad diaria de huevo; engineering prior (Giglioli no es verificable en paper |
| `aquatic_stages.pupa_daily_mort` | `double` | [1/día] | `0.05` | 382 | motor C++ | [1/día] mortalidad diaria de pupa |
| `aquatic_stages.last_larval_instar` | `int` | [instar] | `4` | 383 | motor C++ | [instar] último instar larvario (L4) |
| `aquatic_stages.salinity_missing_psu` | `double` | [psu] | `0.0` | 384 | motor C++ | [psu] sin datos ⇒ agua dulce (UNA clave para 6 sitios) |
| `pools.n0_per_km2` | `double` | [sitios/km²] | `800.0` | 389,891 | motor C++ | [sitios/km²] densidad de sitios candidatos; Minakawa 2005 (32 charcas en ≈0,04 km²) [P] +  |
| `pools.area_ln_mu` | `double` | [ln m²] | `1.34` | 390 | motor C++ | [ln m²] media de ln A (mediana 3,8 m²); ajuste a Forson 2023 [A] |
| `pools.area_ln_sigma` | `double` | [ln m²] | `1.5` | 391,891 | motor C++ | [ln m²] desviación de ln A; ajuste a Forson 2023 [A] |
| `pools.area_min_m2` | `double` | [m²] | `0.02` | 392,889,890 | motor C++ | [m²] área mínima (recipiente de Ø 16 cm de Paaijmans) [EP] |
| `pools.area_max_m2` | `double` | [m²] | `100.0` | 393,889,890 | motor C++ | [m²] área máxima de una charca aleatoria [EP] |
| `pools.area_xi_correlation` | `double` | [adimensional] | `0.9` | 394,887,888 | motor C++ | [adimensional] ρ_c: correlación gaussiana entre el percentil del área y el umbral ξ [EP] |
| `pools.block_degrees` | `double` | [grados] | `0.0009` | 395,891 | motor C++ | [grados] lado del bloque de generación (≈100 m) [EP] |
| `pools.water_block_min_fraction` | `double` | [fracción] | `0.01` | 396,894,895 | motor C++ | [fracción] fracción mínima de agua o humedal del bloque para crear la charca permanente [E |
| `pools.shoreline_width_m` | `double` | [m] | `0.5` | 397,896,897 | motor C++ | [m] ancho de la franja de orilla que es hábitat de cría en el agua permanente; Kibret 2019 |
| `larva.survival_s0` | `double` | [fracción] | `0.532` | 402,904,905 | motor C++ | [fracción] supervivencia basal hasta pupa de la Beverton-Holt de fase completa; ajuste a M |
| `larva.capacity_per_m2` | `double` | [larvas/m²] | `1605.0` | 403,906,907 | motor C++ | [larvas/m²] κ: capacidad por área; ajuste a Muriu 2013 [A] |
| `rain_loss.l_max` | `double` | [fracción] | `0.49` | 408,909,910 | motor C++ | [fracción] ℓ_max: mediana de la región de tools/calibrate_rain_loss.py (estable entre semi |
| `rain_loss.q_ref` | `double` | [mm] | `11.98` | 409,911,912 | motor C++ | [mm] Q_ref: mediana de la región, como l_max (mediana de cada parámetro; decisión del auto |
| `rain_loss.stage_ratio_l1` | `double` | [adimensional] | `1.0` | 410,913 | motor C++ | [adimensional] pérdida relativa de L1 [A] |
| `rain_loss.stage_ratio_l2` | `double` | [adimensional] | `0.76` | 411,913 | motor C++ | [adimensional] pérdida relativa de L2 (interpolada) [EP] |
| `rain_loss.stage_ratio_l3` | `double` | [adimensional] | `0.51` | 412,913 | motor C++ | [adimensional] pérdida relativa de L3 (interpolada) [EP] |
| `rain_loss.stage_ratio_l4` | `double` | [adimensional] | `0.27` | 413,914 | motor C++ | [adimensional] pérdida relativa de L4 (4,8/17,5, Paaijmans 2007) [A] |
| `rain_loss.egg_ratio` | `double` | [adimensional] | `0.0` | 414,914 | motor C++ | [adimensional] pérdida relativa de huevos (sin datos) [EP] |
| `rain_loss.pupa_ratio` | `double` | [adimensional] | `0.0` | 415,914 | motor C++ | [adimensional] pérdida relativa de pupas (sin datos) [EP] |
| `cohort.merge_tolerance` | `double` | [fracción de etapa] | `0.02` | 420,917 | motor C++ | [fracción de etapa] δ_fus: diferencia máxima de desarrollo para fusionar subcohortes [EP] |
| `cohort.merge_lnp_tolerance` | `double` | [adimensional] | `0.05` | 421,917 | motor C++ | [adimensional] diferencia máxima de ln p para fusionar subcohortes [EP] |
| `integration.phase_duration_hours` | `std::array<double, 4>` | [h] | `[12.0, 4.0, 6.0, 2.0]` | 343,593,594,595,598,599 | motor C++ | [h] duración de las fases [DAY, EVENING, NIGHT, DAWN]; suman 24 h y el día empieza a las 0 |
| `integration.directed_flight_budget_h` | `double` | [h] | `0.4856` | 180,345,522,568,571,573,600 | motor C++ | [h] DERIVADO: 590 m / flight_speed_ms / 3600; valor por defecto, la fila de especie manda  |
| `integration.dt_terminal_s` | `double` | [s] | `0.04` | 346,600,606,608 | motor C++ | [s] paso del micro-integrador terminal (25 Hz, Nyquist sobre el giro de 0,08 s) [EP] |
| `integration.dt_olfactory_s` | `double` | [s] | `0.25` | 347,601,606,608 | motor C++ | [s] paso del micro-integrador en la banda olfativa [EP] |
| `integration.plume_memory_s` | `double` | [s] | `0.7` | 174,348,525,601 | motor C++ | [s] memoria de la pluma por defecto (Cummins 2012); la fila de especie manda [P] |
| `integration.landing_speed_mm_s` | `double` | [mm/s] | `50.0` | 349,601 | motor C++ | [mm/s] velocidad máxima del gate de aterrizaje (Hinze 2021) [P] |
| `integration.landing_speed_hold_s` | `double` | [s] | `3.0` | 350,602 | motor C++ | [s] tiempo que se mantiene el gate de aterrizaje (Hinze 2021) [P] |
| `mating.p_mate_male_fraction` | `double` | [fracción] | `0.072` | 355,615 | Python: sweeps.py | [fracción] RESERVADA: sin consumidor desde la regla de detección (plan §8.1); era la fracc |
| `mating.p_mate_pairs_per_individual` | `double` | [pares/individuo] | `0.167` | 356,615 | SIN USO (solo carga/valida/vuelca) | [pares/individuo] pares por individuo de ambos sexos y enjambre; cota de sensibilidad 0,08 |
| `mating.p_mate_size_exponent` | `double` | [adimensional] | `0.0` | 357,627 | SIN USO (solo carga/valida/vuelca) | [adimensional] RESERVADA: sin consumidor desde la regla de detección; era el exponente del |
| `mating.male_swarm_reference_size` | `double` | [machos/enjambre] | `100.0` | 358,620 | motor C++ | [machos/enjambre] tamaño de referencia de la ley de eficiencia [EP] |
| `mating.male_detection_q` | `double` | [probabilidad por macho y hembra] | `0.00706` | 359,612,614 | motor C++ | [probabilidad por macho y hembra] capacidad de detección del macho sobre una hembra que ll |
| `mating.swarm_min_separation_m` | `double` | [m] | `0.0` | 360,632 | motor C++ | [m] separación mínima entre marcadores. 0 = proceso de Poisson puro, sin núcleo duro (deci |
| `mating.swarm_capture_radius_m` | `double` | [m] | `0.7` | 361,622,641,643,644 | motor C++ | [m] zona de presencia y de aterrizaje del macho y la hembra: Z = swarm_radius_m + male_fem |
| `mating.swarm_olfactory_radius_m` | `double` | [m] | `30.0` | 362,622,645,647 | motor C++ | [m] tramo olfativo del enjambre en la cascada de vuelo de la hembra (§4.1, etapa 8c). Resp |
| `mating.swarm_visual_radius_m` | `double` | [m] | `10.0` | 363,623,645,647 | motor C++ | [m] tramo visual del enjambre en la cascada (§4.1, etapa 8c); banda 1–20 [EP] |
| `mating.swarm_attraction_weight` | `double` | [adimensional] | `1.0` | 364,628 | motor C++ | [adimensional] w_enjambre de la ruleta frente a pref.human en empate de tramo (etapa 8c);  |
| `mating.swarm_attraction_size_exponent` | `double` | [adimensional] | `0.0` | 365,632 | motor C++ | [adimensional] β de (M/male_swarm_reference_size)^β sobre w_enjambre (etapa 8c); banda 0–1 |
| `mating.local_swarm_male_offer_factor` | `double` | [fracción] | `0.0` | 366,616 | SIN USO (solo carga/valida/vuelca) | [fracción] factor de oferta masculina de un enjambre local sin marcador (Kaiser 2021) [EP] |
| `mating.male_females_per_night_max` | `int` | [hembras/macho/noche] | `3` | 367,636,637 | motor C++ | [hembras/macho/noche] máximo de hembras por macho y noche. Ekechukwu & Tripet 2019 (p. 2 y |
| `mating.swarm_markers_per_km2` | `double` | [enjambres/km²] | `775.0` | 368,628 | motor C++ | [enjambres/km²] densidad general del campo de sitios, uniforme en el AOI. [P] Diabaté et a |
| `mating.swarm_markers_source` | `std::string` | [string] | `"engineering prior"` | 369 | motor C++ | [string] procedencia del campo de sitios; la fija el escenario [EP] |
| `mating.swarm_size_peak_mean` | `double` | [machos] | `240.0` | 370,629 | motor C++ | [machos] media del tamaño pico de enjambre. [P] Diabaté et al. 2011, BMC Evol Biol 11:184, |
| `mating.swarm_size_peak_sd` | `double` | [machos] | `188.0` | 371,629 | motor C++ | [machos] desviación típica del tamaño pico de enjambre. [P] Diabaté et al. 2011, fig. 3A ( |
| `mating.swarm_size_peak_max_observed` | `double` | [machos] | `940.0` | 372,630 | motor C++ | [machos] máximo observado del tamaño pico. [P] Diabaté et al. 2011, fig. 3A (lectura visua |
| `mating.pairs_per_male_slope` | `double` | [cópulas/macho/noche] | `0.072` | 373,630 | SIN USO (solo carga/valida/vuelca) | [cópulas/macho/noche] pendiente de cópulas por enjambre frente a machos. [P] Diabaté et al |
| `mating.pairs_intercept` | `double` | [cópulas/enjambre] | `4.1` | 374,631 | SIN USO (solo carga/valida/vuelca) | [cópulas/enjambre] intercepto de la regresión cópulas = 4,1 + 0,072·machos. [P] Diabaté et |
| `mating.swarm_radius_m` | `double` | [m] | `0.5` | 375,621,638,640,643 | SIN USO (solo carga/valida/vuelca) | [m] radio del enjambre que contiene al 95 % de los machos (envolvente, no el radio medio). |
| `mating.male_female_detection_distance_m` | `double` | [m] | `0.2` | 376,621,638,640,644 | SIN USO (solo carga/valida/vuelca) | [m] distancia a la que un macho detecta a una hembra en vuelo (detección auditiva de parej |
| `mobility.out_radius_person_m` | `double` | [m] | `1000.0` | 448,494,496 | motor C++ | [m] radio R del disco uniforme del desplazamiento fijo de cada persona (D-3 A, desplazamie |
| `mobility.male_fraction_default` | `double` | [fracción] | `0.5` | 449,497,499,500 | motor C++ | [fracción] fracción de hombres si la celda no tiene dato de WorldPop (host_static.nc sin h |
| `mobility.out_fraction` | `std::array<std::array<double, 2>, 4>` | — | `{"DAY": {"female": 0.17, "male": 0.23}, "EVENING": {"female": 0.23, "male": 0.31}, "NIGHT": {"female": 0.06, "male": 0.06}, "DAWN": {"female": 0.07, "male": 0.07}}` | 450,507,510 | motor C++ |  |
| `mobility.indoor_fraction` | `std::array<double, 4>` | — | `{"DAY": 0.53, "EVENING": 0.76, "NIGHT": 0.99, "DAWN": 0.97}` | 451,502,505 | motor C++ |  |
| `version` | `int` | int | `7` | 31,67,117,457,657,658 | motor C++ |  |

## Anexo B. Constantes por especie (`species.<fila>.*`)

Una fila por campo de `SpeciesRow` (`config.hpp:131-210`); columnas = valor del YAML en cada una de las 6 filas nombradas (`config.cc:592`, `kNamedSpecies`) y en `neutral`. Todas las filas comparten la misma forma (35 campos C++, 34 claves YAML + `name`, que es la clave del mapa). Uso se evalúa sobre el campo genérico `SpeciesRow.<campo>`.

| Campo | Tipo C++ | Unidad | coluzzii | gambiae_ss | funestus | arabiensis | melas | stephensi | Validación Python (líneas) | Uso |
|---|---|---|---|---|---|---|---|---|---|---|
| `weights` | `std::array<double, kNumZoneId>` | — | surface_persistent=0.4, wetland_persistent=0.1, urban_persistent=0.2, wetland_pluvial=0.0, open_pluvial=0.25, crop_pluvial=0.05 | surface_persistent=0.05, wetland_persistent=0.05, urban_persistent=0.15, wetland_pluvial=0.0, open_pluvial=0.65, crop_pluvial=0.1 | surface_persistent=0.45, wetland_persistent=0.3, urban_persistent=0.1, wetland_pluvial=0.0, open_pluvial=0.1, crop_pluvial=0.05 | surface_persistent=0.1, wetland_persistent=0.1, urban_persistent=0.15, wetland_pluvial=0.0, open_pluvial=0.55, crop_pluvial=0.1 | surface_persistent=0.25, wetland_persistent=0.15, urban_persistent=0.15, wetland_pluvial=0.0, open_pluvial=0.4, crop_pluvial=0.05 | surface_persistent=0.25, wetland_persistent=0.15, urban_persistent=0.15, wetland_pluvial=0.0, open_pluvial=0.4, crop_pluvial=0.05 | 22,37,156,194,196,242,249,251,689,690,692,693,703,706,709,712,714,716,797,798,801,803,804,805,808 | motor C++ |
| `activity_weights` | `std::array<double, 4>` | [fracción] | [0.0, 0.255, 0.48, 0.265] | [0.02, 0.1, 0.8, 0.08] | [0.02, 0.1, 0.8, 0.08] | [0.02, 0.1, 0.8, 0.08] | [0.02, 0.1, 0.8, 0.08] | [0.02, 0.1, 0.8, 0.08] | 25,157,731,734,736,738,742 | motor C++ |
| `pref` | `std::array<double, 5>` | [fracción] | human=0.99, cattle=0.005, goat=0.003, sheep=0.001, wildlife=0.001 | human=0.99, cattle=0.005, goat=0.003, sheep=0.001, wildlife=0.001 | human=0.99, cattle=0.005, goat=0.003, sheep=0.001, wildlife=0.001 | human=0.5, cattle=0.2, goat=0.15, sheep=0.1, wildlife=0.05 | human=0.99, cattle=0.005, goat=0.003, sheep=0.001, wildlife=0.001 | human=0.7, cattle=0.15, goat=0.05, sheep=0.05, wildlife=0.05 | - | motor C++ |
| `p_animal` | `double` | [fracción] | 0.6 | 0.58 | 0.11 | 0.68 | 0.01 | 0.3 | 160,531 | motor C++ |
| `salinity_opt_ppt` | `double` | [psu] | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 161 | motor C++ |
| `salinity_hi_tol_ppt` | `double` | [psu] | 30.0 | 20.0 | 15.0 | 15.0 | 38.0 | 20.0 | 162 | motor C++ |
| `salinity_slope` | `double` | [psu⁻¹] | 0.08 | 0.12 | 0.15 | 0.15 | 0.02 | 0.15 | 163 | motor C++ |
| `co2_activation_radius_m` | `double` | [m] | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 164,518,558,562,565 | motor C++ |
| `olfactory_radius_m` | `double` | [m] | 50.0 | 50.0 | 50.0 | 50.0 | 50.0 | 50.0 | 165,518,558 | motor C++ |
| `visual_radius_m` | `double` | [m] | 0.485 | 0.485 | 0.485 | 0.485 | 0.485 | 0.485 | 166,519,557 | motor C++ |
| `terminal_radius_m` | `double` | [m] | 0.15 | 0.15 | 0.15 | 0.15 | 0.15 | 0.15 | 167,519,557 | motor C++ |
| `flight_speed_ms` | `double` | [m/s] | 0.3375 | 0.3375 | 0.3375 | 0.3375 | 0.3375 | 0.3375 | 168,519,567,572 | motor C++ |
| `exploration_range_m` | `double` | [m] | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 169,520,562,564 | motor C++ |
| `exploration_step_m` | `double` | [m] | 50.0 | 50.0 | 50.0 | 50.0 | 50.0 | 50.0 | 170,520 | motor C++ |
| `exploration_step_correlation` | `double` | [adimensional] | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 171,536,538,539 | motor C++ |
| `casting_probability` | `double` | [1/paso de rastreo] | 0.1 | 0.1 | 0.1 | 0.1 | 0.1 | 0.1 | 172,530 | motor C++ |
| `casting_angle_deg` | `double` | [°] | 90.0 | 90.0 | 90.0 | 90.0 | 90.0 | 90.0 | 173,540,542,543 | motor C++ |
| `plume_memory_s` | `double` | [s] | 0.7 | 0.7 | 0.7 | 0.7 | 0.7 | 0.7 | 174,348,525,601 | motor C++ |
| `anemotaxis_rule` | `std::string` | [categórico] | upwind | upwind | upwind | upwind | upwind | upwind | 175,548,550,551 | SIN USO en motor (C++ y Python sólo la lista NEW_SPECIES_KEYS de habitat/config.py) |
| `anemotaxis_deviation_deg` | `double` | [°] | 30.0 | 30.0 | 30.0 | 30.0 | 30.0 | 30.0 | 176,544,546,547 | motor C++ |
| `wind_reference` | `std::string` | [string] | u100/v100 | u100/v100 | u100/v100 | u100/v100 | u100/v100 | u100/v100 | 177,552,554,555 | SIN USO en motor (C++ y Python sólo la lista NEW_SPECIES_KEYS de habitat/config.py) |
| `wind_block_threshold_ms` | `double` | [m/s] | 0.3375 | 0.3375 | 0.3375 | 0.3375 | 0.3375 | 0.3375 | 178,521 | motor C++ |
| `daily_move_capacity_m` | `double` | [m] | 590.0 | 590.0 | 590.0 | 590.0 | 590.0 | 590.0 | 179,521,567,572 | motor C++ |
| `directed_flight_budget_h` | `double` | [h] | 0.4856 | 0.4856 | 0.4856 | 0.4856 | 0.4856 | 0.4856 | 180,345,522,568,571,573,600 | motor C++ |
| `blood_meal_target_ul` | `double` | [µL] | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 181,522,574,576 | SIN USO en motor (C++ y Python sólo la lista NEW_SPECIES_KEYS de habitat/config.py) |
| `first_cycle_target_ul` | `double` | [µL] | 0.8 | 0.8 | 0.8 | 0.8 | 0.8 | 0.8 | 182,523,574,576 | SIN USO en motor (C++ y Python sólo la lista NEW_SPECIES_KEYS de habitat/config.py) |
| `blood_meal_size_ul` | `double` | [µL] | 0.3 | 0.3 | 0.3 | 0.3 | 0.3 | 0.3 | 183,523,577,579 | SIN USO en motor (C++ y Python sólo la lista NEW_SPECIES_KEYS de habitat/config.py) |
| `meal_size_min_ul` | `double` | [µL] | 0.1 | 0.1 | 0.1 | 0.1 | 0.1 | 0.1 | 184,524,577,579 | SIN USO en motor (C++ y Python sólo la lista NEW_SPECIES_KEYS de habitat/config.py) |
| `blood_meal_refractory_days` | `double` | [días] | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 185,524 | SIN USO en motor (C++ y Python sólo la lista NEW_SPECIES_KEYS de habitat/config.py) |
| `eggs_per_ul` | `double` | [huevos/µL] | 223.0 | 223.0 | 223.0 | 223.0 | 223.0 | 223.0 | 186,525 | SIN USO en motor (C++ y Python sólo la lista NEW_SPECIES_KEYS de habitat/config.py) |
| `arrested_daily_survival` | `double` | [1/día] | 0.986 | 0.986 | 0.986 | 0.986 | 0.986 | 0.986 | 187,531 | SIN USO en motor (C++ y Python sólo la lista NEW_SPECIES_KEYS de habitat/config.py) |
| `aestivation_supported` | `bool` | [booleano] | True | True | False | True | False | False | 188 | SIN USO en motor (C++ y Python sólo la lista NEW_SPECIES_KEYS de habitat/config.py) |
| `male_ratio` | `double` | [fracción] | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 189,530 | motor C++ |
| `male_daily_survival` | `double` | [1/día] | 0.773 | 0.773 | 0.773 | 0.773 | 0.773 | 0.773 | 190,531 | motor C++ |
