# Changelog — model_constants.yaml

Registro de los conflictos resueltos y decisiones de la migración de
constantes (plan `.opencode/plan/constants-yaml-plan.md` v1 + v2-doc).
Fecha: 2026-10-20 · agente 3.

## v1 — migración inicial (commits 34f90ac..89b3be8)

- **rain_scale_mm: 2.5** [mm/d] — conflicto py 1.0 / cpp 2.5 → **cpp gana**
  (el motor es la fuente canónica, §1.7).
- **activation_min / candidate floor: 0.01** — cpp 0.01 gana (py 1e-6 era
  otro rol: queda como `ingest.candidate_min_ingest`, roles separados).
- **host_seeking scale/radius: 300/1500** — la fila de especie
  (`species.<name>`) gana sobre la sombra wire 100/300; la sombra BORRADA
  (tests adaptados al canon; review-a3 P1-4 cerró el espejo restante en
  seeding).
- **k_ref: 50.0** [ind·km⁻²·d⁻¹] engine único. El 1.33e6 py muere como
  `K_REF_DAILY_PER_KM2` y RENACE en `habitat/capacity.py` como
  `K_REF_DIAG_PER_KM2` (otro concepto — capacidad diagnóstica py, sin
  conversión entre ellos, §9.1).
- **wetland_pluvial = 0.00** en TODAS las filas C++ pre-transformadas
  (columna muerta del enum; los consumos nombrados la leen por nombre).
- **geodesy.metres_per_deg_lat = 111195.08023353292** (π·R/180 exacto con
  R = 6371008.8; el borrador del plan decía 111194.9 — se adopta el exacto,
  el loader valida la relación metres_per_deg·180/π == earth_radius).
  Divergencia plan-borrador⇄YAML registrada aquí (review-a3 P2-6).
  dispersal.cpp tenía SU PROPIO 111320 (0.11% off) — unificado al exacto
  (review-a3 P1-5).
- **contract_version separada**: `contracts.env_nc = "3.0"` y
  `contracts.cogs_state = "4.0"` (frozen) — una clave cada uno.
- **rng: aquatic_seed_washout 789 · stage_mortality 42 · larva_mort 123**
  (los fixtures de test NO tocan el YAML).
- **num_persistent DERIVADO** del dynamics map (muere la regla 'los
  primeros 3' y kNumPersistent local).
- **Divergencia plan-borrador⇄código-real**: las duraciones de instar
  (ration em-leurs) y la filament fuente `adults` — el plan §2 y el código
  hoy — el YAML trae los literales del motor (review-a3 no marcó ninguna
  de esos contra-verifico).
- **+18 hojas melas/stephensi (v2 incorporadas en v1)**: el gap del
  registry de 6 ids se cerró YA en la migración (weights = fila neutral,
  salinity_hi_tol 38/20, host 300/1500) — decisión documentada aquí y en
  los comentarios del YAML (el plan v2 lo permitía "paso 6-7 del v1 o
  dejarlo a la v2").

## Habilitación

- `habitat/constants.py`: pasarela→tombstone (paso 2 shims → paso 8).
- Anti-hardcode: `tools/check_no_constants.sh` (0 hits; allowlists
  documentadas para el bloque v2-phase en species_params.cpp).
- Golden: `tests/golden/state_seed42_day5.*` (pre-migración 85d5537;
  seed 42, 5 días accra) — test 7 CLI-driven PASS.

## v2 (pasos 10-13) — APLICADOS (commit dfcbfc3)

- activity_weights [DAY, EVENING, NIGHT, DAWN] Σ=1 inline list (4 fases
  reales del código, NO 24 h; el encargo asumía 24 — corrección §0-1).
- pref {human,cattle,goat,sheep,wildlife} = HostType Σ=1, por NOMBRE.
- salinity_opt_ppt (0.0 hoy) + salinity_slope per-species (la misma
  formula opt/hi_tol/slope vive completa en el bloque).
- species_params.cpp: switch in-code BORRADO (v2 §… paso 12); body =
  lookup.
- version 1 → 2 (dual-read prohibido).
- melas/stephensi filas completas; weights = fila neutral (noop hasta
  activar la especie).
- Flaky resuelto: CoordinatorModel.CandidateFloorDropsEmptyCells y
  ClimateEngine.StaticBandsReachAccessor compartían un filename fixed
  en tmp entre PROCESOS ctest -j (nc_create 13/race) — filename único
  por pid (test_coordinator/test_climate/test_env_reader/test_habitat_engine).

## v4 — charcas individuales (plan `docs/plans/completed/charcas-individuales.md`)

- `version` 3 → 4; `contracts.habitat` "4.0" → "5.0" (artefacto de fracciones a 100 m y registro de charcas).
- Claves nuevas, **aditivas** (ninguna retirada en W0; la retirada va en W3): `pools.*`, `larva.*`, `rain_loss.*`, `cohort.*`,
  `oviposition.perception_radius_m`, `oviposition.edge_weight`, `oviposition.none_weight`,
  `aquatic_stress.desicc_late_grace_days`, `aquatic_stress.desicc_late_daily`.
- `pools.enabled = false`: el camino de parches sigue siendo el valor por defecto hasta W3.
- `rain_loss.l_max` 0,6 → **0,922** y `rain_loss.q_ref` 23,7 → **31,3** mm (W2): mejor ajuste de `tools/calibrate_rain_loss.py`
  (`config/calibration/rain_loss_region.json`); la región compatible es [A], el valor por defecto [EP]. Los valores 0,6 / 23,7 de TP §6 eran ilustrativos.
- Rechazo al cargar de `humidity.*`, `soil.*`, `lambda_h`, `s_c`, `s_w` (TP §12).
- Decisión del autor (2026-11-30): `rain_loss.l_max` = 0,49 y `q_ref` = 13,88 mm (par mediano de la región, estable entre semillas) en lugar del mejor ajuste (0,922; 31,3).
- W3 (paso 1 del corte): `pools.enabled = true` por defecto. El camino de parches queda accesible solo con `pools.enabled: false` en una copia de las constantes (`MAL_MODEL_CONSTANTS`) hasta que se retire su código.
- Corrección (2026-11-30, decisión del autor): `rain_loss.q_ref` = 11,98 mm. El par (0,49; 13,88) daba un exceso esperado de 0,161, fuera del objetivo de 0,175; las medianas de cada parámetro dan 0,175 / 0,047.
- Corte W3 (limpieza, 2026-11-30): se retiran las claves sin lector en Python ni en C++: `habitat.activation_min_engine` y `habitat.candidate_min_engine` (sección `habitat`, que desaparece), `aquatic_stress.wash_threshold_mm` y `aquatic_stress.wash_fraction_max`, `species.k_ref`, `capacity.persistent_availability` (sección `capacity`, que desaparece), `ingest.candidate_min_ingest`, `oviposition.scale_m` y `oviposition.step_m`. Se conservan `urban.beta_urban`, `urban.rain_pools_built_damage` y `habitat_types.dynamics`, que aún lee la vista del motor (máscara pluvial de `viz.cpp`). La clave `pools.enabled` deja de existir: la ruta de charcas es la única.
- Retiro (2026-12-01, poblacion-y-charcas §7): se retiran `species.<fila>.probing_success_rate` y `species.<fila>.gonotrophic_arrest_prob_dry`, sin lector en la simulación (solo se leían, volcaban y validaban). `gonotrophic.feeding_success_rate` sí se usa y se conserva. El validador Python las rechaza como claves no reconocidas (`extra=forbid`); el parser C++ no rechaza claves de fila desconocidas (el validador Python es el que las rechaza, R2).
- P1 (2026-12-01, poblacion-y-charcas §8): se añade `pools.shoreline_width_m` = 0,5 m. El área de las charcas permanentes (agua y humedal inundado) pasa de fracción × área del bloque a longitud de orilla × ancho. La orilla se estima con los recuentos de 100 m (no se miden píxeles de 10 m): bloque mixto `L = min(S, 4·(S/10)·√min(n, 100−n))`; bloque lleno, `S` por cada vecino de tierra sin agua. Aproximación no validada.
- Corrección (2026-12-01, poblacion-y-charcas §7): un sorteo de lote de 0 huevos (temperatura fuera del rango EFD) queda en 0; `gonotrophic.egg_batch_min` solo se aplica a sorteos positivos. Dentro de 24–28 °C la probabilidad de un sorteo de 0 es despreciable (p ≈ 0,5 con n = 240), así que la ventana probada no cambia.

## v5 — alcance del macho y densidad del campo (2026-12-08)

- **mating.male_move_capacity_m: 50 → 200 m** [P]. Radio de búsqueda del macho hacia un sitio de enjambre. Fuente: Ageep et al. 2014, Malar J 13:484 (doi:10.1186/1475-2875-13-484): machos liberados a 50, 100 y 200 m de un enjambre se recapturaron en él; 200 m es la distancia máxima probada. MDT global 162 m (Tabla 2). Conflicto interno del paper: el abstract da MDT 118/178/170 m y el cuerpo 89/133/128 m por edad; se usa el cálculo de la Tabla 2. Machos estériles de Sudán: la extrapolación a silvestres es [EP].
- **mating.swarm_markers_per_km2: 1.0 → 775** [P, con generalización EP]. Densidad general del campo de sitios. Fuente: Diabaté et al. 2011, BMC Evol Biol 11:184 (doi:10.1186/1471-2148-11-184), fig. 1: 190 enjambres en la aldea de Sokourani. 190 / 775 = 0,245 km², pero el recuadro de la figura (760 × 340 m = 0,258 km²) da 736/km². Pendiente de verificar el área que se usó para 775. La generalización del núcleo de aldea a todo el AOI es decisión del autor.
- Test `test_config.cpp` actualizado a 200 m.
- **Corrección de la ponderación H[s] (asignación del macho, §8.2).** Antes, H[s] contaba hembras a `male_move_capacity_m` (200 m) del sitio, como si el alcance de vuelo del macho fuera el radio en que la hembra se inseminaba. Es un error: la inseminación ocurre solo entre hembras que llegaron al sitio y machos de ese sitio (apareamiento nocturno), no a 200 m. Ahora H[s] usa `swarm_olfactory_radius_m` (30 m, Lorenz et al. 2013), el radio de atracción de la hembra. `male_move_capacity_m` queda solo para el vuelo del macho hacia el sitio. Tests de `test_mating` ajustados: el macho fuera de alcance pasa a 250 m.
- Nuevas claves declaradas y validadas (sin consumidor en la simulación todavía): `swarm_size_peak_mean/sd/max_observed` (Diabaté 2011, fig. 3A), `pairs_per_male_slope` = 0,072 y `pairs_intercept` = 4,1 (Diabaté 2011, fig. 5A / Table 3). Conectarlas cambia el apareamiento y requiere decisión.
- **Superada la corrección anterior de H[s].** H[s] ya no usa `swarm_olfactory_radius_m` (30 m, que es solo el tramo de la cascada de la hembra). Ahora H[s] cuenta hembras no inseminadas dentro de `swarm_radius_m + male_female_detection_distance_m`:
  - `swarm_radius_m` = 0,5 m [P]: radio del enjambre que contiene al 95 % de los machos. Feugère et al. 2021 (doi:10.1098/rsif.2021.0121), sección 3.5; corroborado por Iacomelli et al. 2026 (doi:10.1038/s41598-026-59111-8), radio de grupo 0,19–0,45 m.
  - `male_female_detection_distance_m` = 0,2 m [P]: distancia de detección macho→hembra. Iacomelli et al. 2026 (10–20 cm, citando a Göpfert & Robert 2000); Feugère et al. 2021 (pocos cm a ~0,1 m).
  - Zona de emparejamiento = 0,7 m. Consecuencia: H[s] es casi siempre 0 (ver nota en el informe; hay que decidir antes de calibrar).
- Fuente contraria no adoptada: Baeshen et al. 2022 (doi:10.1093/jme/tjab157) cita a Charlwood & Jones 1979 con respuesta de machos a tonos de vuelo de hembras a 5–30 m. No es distancia de detección de pareja; original no leído.
- Tests de `test_mating` ajustados: las hembras se colocan dentro de la zona de 0,7 m de su sitio (antes estaban a 3 m, 15 m o 30 m).
- Comprobación cruzada de la densidad 775/km²: Diabaté et al. 2011 fig. 7, distancia al enjambre más cercano (media 11,5 m, mediana 10 m). Bajo Poisson, la media implica ~1 900 enjambres/km². No se ha cambiado el valor; queda como contraste pendiente.
