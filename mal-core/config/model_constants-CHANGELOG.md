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

## v4 — charcas individuales (plan `docs/plans/in-process/charcas-individuales.md`)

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
