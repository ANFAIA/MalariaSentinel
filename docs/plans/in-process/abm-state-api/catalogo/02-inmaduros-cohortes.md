# Catálogo 02 — Inmaduros (huevos, larvas, pupas) y cohortes

Ámbito: `mal-core/src/mal_core/abm/` (headers `include/mal_abm_fast/`, fuentes `src/`, tests `tests/`). Solo lectura; no se ha compilado ni ejecutado nada.

Convención: `hecho` = leído en el código con fichero:línea. `inferencia` = deducción propia, marcada como tal. `NO ENCONTRADO` = búsqueda negativa.

---

## Respuestas directas

- **¿Individuos o cohortes?** Cohortes. No hay ninguna estructura por individuo para huevos, larvas o pupas. Los inmaduros viven en `PoolCohortBank::cohorts_` (`include/mal_abm_fast/pool_cohort_bank.hpp:105`) como `SubCohort` con un campo `count` (`:33`). Hecho.
- **¿Cómo se identifica una cohorte?** Por la clave `(pool_id, arrival_day, stage, instar)` según el comentario de cabecera (`pool_cohort_bank.hpp:5`) y el orden de `sort_cohorts` (`src/pool_cohort_bank.cpp:111-118`). No tiene id propio. Hecho.
- **¿Qué ids tiene?** Solo `pool_id` (uint32, índice plano de la charca, `pool_interfaces.hpp:26-29`). No hay `cohort_id`, `lot_id` ni `uid` de la hembra que puso el lote. `NO ENCONTRADO` en ningún campo de `SubCohort` (`pool_cohort_bank.hpp:28-40`) ni de `Lot` (`pool_interfaces.hpp:65-72`). Un índice en `cohorts_` no es estable: se reordena en cada `sort_cohorts` (`src/pool_cohort_bank.cpp:182`, `:298`, `:373`) y se reemplaza entero en `merge_cohorts` (`:166`).

---

## 1. Estructuras y campos

### 1.1 `PoolCohortBank::SubCohort` (estructura de estado principal)

Definida en `include/mal_abm_fast/pool_cohort_bank.hpp:28-40`.

| Campo | Tipo | Significado | Unidades / rango | Línea |
|---|---|---|---|---|
| `pool_id` | uint32 | Charca que contiene el lote | índice en `PoolWorld::registry_` | :29 |
| `arrival_day` | int | Día de llegada del lote (se toma el mínimo al fusionar) | día del año de simulación | :30, merge `:158` |
| `stage` | `AquaticStage` (uint8) | EGG=0, LARVA=1, PUPA=2 | enum | :31, `aquatic_stages.hpp:19-23` |
| `instar` | uint8 | 1..4 para larvas; 0 en huevos y pupas | estadio larvario | :32 |
| `count` | int64 | Nº de individuos del lote | individuos | :33 |
| `development` | double | Fracción del estadio/instar actual | [0,1) | :34 |
| `ln_p` | double | log de la supervivencia Beverton-Holt de todo el lote hasta pupa | log (≤0; −∞ si p=0) | :35 |
| `phi` | double | Progreso larvario `(instar−1+development)/n_instars`; 0 huevos, 1 pupas | [0,1] | :36, `larval_phi` `src/pool_cohort_bank.cpp:57-64` |
| `seeded` | bool | Entró ya como larva (L1 o subcohorte larvaria sembrada). Solo para contadores; nunca se fusiona con las nacidas de huevo | flag | :38-39 |

### 1.2 `Lot` (entrada de un lote al día)

`include/mal_abm_fast/pool_interfaces.hpp:64-72`.

| Campo | Tipo | Significado | Línea |
|---|---|---|---|
| `pool_id` | uint32 | Charca destino | :66 |
| `day` | int | Día de llegada | :67 |
| `count` | float | Nº de individuos (huevos o L1) | :68 |
| `is_eggs` | bool | true = huevos (contribuyen `count·(1−egg_daily_mort)^d_egg` a N); false = entra como L1 | :69-71 |

Un `Lot` no tiene id, ni uid de hembra, ni estadio explícito más allá de `is_eggs`.

### 1.3 `Emergence` (salida de adultos)

`pool_interfaces.hpp:74-78`: `pool_id` (uint32), `n` (uint32). Sin día ni sexo: el sexo se sortea después en el submodelo (`src/mosquito_submodel.cpp:585`).

### 1.4 `Pool` (charca, estado de la lámina de agua)

`pool_interfaces.hpp:28-36`: `id`, `x`, `y`, `area_m2` (float), `xi` (umbral de persistencia), `type` (PoolType), `cell` (índice plano 1 km). Inmutable en el código de cohortes; el estado húmedo vive en `PoolWorld` (ver §1.6).

### 1.5 Parámetros de la bandeja (`PoolParams` y sus configs)

`pool_interfaces.hpp:81-89` agrupa `LarvaCfg` (`config.hpp:556-561`: `survival_s0`, `capacity_per_m2`), `RainLossCfg` (`config.hpp:564-~580`), `CohortCfg` (`config.hpp:584-589`: `merge_tolerance`, `merge_lnp_tolerance`), `AquaticStressCfg` (`config.hpp:92-~110`), `AquaticStagesCfg` (`config.hpp:514-528`: `egg_daily_mort`, `pupa_daily_mort`, `last_larval_instar`, `salinity_missing_psu`) y `OvipositionCfg`.

### 1.6 Estado de charca y forzamiento (fuera del banco)

| Estructura | Campos | Línea |
|---|---|---|
| `PoolWorld` | `wet_` (uint8), `streak_` (uint16, días secos consecutivos), `salinity_` (float por celda) | `include/mal_abm_fast/pool_world.hpp:50-52` |
| `DayForcing` | `day`, `n_cells`, punteros `rain_mm`, `temp_c`, `salinity_psu` | `pool_interfaces.hpp:56-62` |
| `PoolRuntime` | `rain_`, `temp_`, `salinity_`, `z_`, `forcing_` | `include/mal_abm_fast/pool_runtime.hpp:106-107` |

### 1.7 Miembros privados del banco (`pool_cohort_bank.hpp:99-117`)

| Miembro | Tipo | Línea | Uso |
|---|---|---|---|
| `options_` | `Options` (`master_seed`, `rate_override`) | :103 | semilla y test seam de tasa de desarrollo |
| `rng_` | `Prng` | :104 | flujo de sorteos binomiales; seed en `src/pool_cohort_bank.cpp:77` |
| `cohorts_` | `vector<SubCohort>` | :105 | estado principal |
| `lots_` | `vector<Lot>` | :106 | cola de lotes del día, vaciada en `resolve_arrivals` (`src/pool_cohort_bank.cpp:302-303`) |
| `last_temp_c_` | `vector<float>` | :107 | temperatura por celda del último `advance_day` (`:172-176`); la usa `resolve_arrivals` (`:329`) |
| `emerged_` | `map<pool, uint64>` | :108 | adultos emergidos; se vacía en `collect_emergence` (`src/pool_cohort_bank.cpp:382`) |
| `last_p_`, `last_n_` | `map<pool, double>` | :109-110 | p y N del último `resolve_arrivals` por charca (`:343-344`) |
| `larvae_entered_`, `pupated_` | uint64 | :111-112 | contadores de semilla; solo se incrementan (`:107`, `:367`, `:290`); `NO ENCONTRADO` ningún reset |
| `day_at_risk_`, `day_deaths_`, `day_rain_at_risk_`, `day_rain_deaths_` | uint64 | :113-116 | contadores diarios; reiniciados al inicio de `advance_day` (`:177-180`) |

### 1.8 Estado del submodelo de mosquitos ligado a inmaduros

| Campo | Tipo | Línea | Observación |
|---|---|---|---|
| `DailyStats::n_eggs`, `n_pupae`, `n_larvae` | int64 | `include/mal_abm_fast/mosquito_submodel.hpp:64`, `:72-73` | Escritos al final de `advance_day` desde `total_by_stage` (`src/mosquito_submodel.cpp:458-463`). Se congelan entre días. |
| `DailyStats::n_emerged` | int64 | `mosquito_submodel.hpp:74` | Igual a `n_emerged` del día (`src/mosquito_submodel.cpp:459`). |
| `MosquitoSoA::stage` | uint8 | `include/mal_abm_fast/mosquito_state.hpp:36` | Comentario dice "0 = immature/aquatic, 1 = adult", pero solo se escribe 1 (`src/mosquito_submodel.cpp:287`, `:546`). Ver §3.4. |
| `MosquitoSoA::target_pool_id` | uint32 | (usado en `src/mosquito_submodel.cpp:11`, `:616`) | Pool elegida por la hembra; se resetea a `kNoPool` al inicio de cada día (`:11`). |

---

## 2. Granularidad e identificadores

| Pregunta | Respuesta | Evidencia |
|---|---|---|
| Granularidad de huevos/larvas/pupas | Cohorte (lote por charca, día de llegada, estadio e instar) con `count` | `pool_cohort_bank.hpp:28-33` |
| Granularidad de la charca | Cada charca es un objeto `Pool` con id estable dentro de una corrida | `pool_interfaces.hpp:26-29`, `pool_world.hpp:39` (`registry_[id]`) |
| Identificador de cohorte | NO ENCONTRADO | `SubCohort` sin campo id |
| Identificador de lote | NO ENCONTRADO | `Lot` sin campo id |
| Identificador de charca | `pool_id` = índice plano en el orden (iy, ix, type, j) | `pool_interfaces.hpp:26-27` |
| Vínculo cohorte → hembra progenitora | NO ENCONTRADO en el banco. Solo existe `record_oviposition(uid, day)`, que guarda uids solo en la ventana temprana de escenarios (`src/pool_runtime.cpp:286-291`), y `soa_.target_pool_id` (`src/debug_parquet_writer.cpp:158-161`) | — |
| Vínculo cohorte → día de puesta | Parcial: `arrival_day` es el día del lote (`lot.day`), no el de puesta física | `src/pool_cohort_bank.cpp:358` |
| Fusión (merge) | Dos cohortes se fusionan si: misma charca, stage, instar, mismo `seeded`, `|Δdevelopment| < merge_tolerance` y `|Δln_p| < merge_lnp_tolerance`. Se suman `count`, se promedian ponderado `development`, `phi`, `ln_p`; `arrival_day` = mínimo | `src/pool_cohort_bank.cpp:139-164` |
| Consecuencia de la fusión | Se pierde el id/edad individual de los componentes; `arrival_day` deja de describir a todos los individuos | inferencia a partir de `:158` |

### Ciclo diario que afecta a los inmaduros (orden real)

Hecho, `src/mosquito_submodel.cpp`:
1. `:362` `bank.advance_day` (pasos 3-6 del TP §8: lluvia, desecación, mortalidad de huevos/pupas, desarrollo, supervivencia larvaria, emergencia, merge; `src/pool_cohort_bank.cpp:170-299`).
2. `:365` `emerge_from_pools_` consume `collect_emergence` y crea adultos (`:580-593`).
3. `:421` `pool_search_` por hembra: puede añadir un `Lot` con `add_lot` (`:621`).
4. `:450` `bank.resolve_arrivals` (paso 8): N, p, creación de subcohortes de huevos o L1 (`src/pool_cohort_bank.cpp:301-374`).
5. `:458-463` estadísticas diarias.

Inferencia: un `Lot` creado en el día d se desarrolla desde el día d+1, porque `resolve_arrivals` (paso 8) corre después del `advance_day` del día d.

---

## 3. Invariantes y riesgos al añadir, quitar o editar

### 3.1 Invariantes que el código sí garantiza

| Invariante | Dónde | Estado |
|---|---|---|
| El `count` de un lote solo baja por muerte (binomial), por emergencia (pasa a 0) o por el redondeo `llround` al entrar. Las transiciones huevo→L1→…→pupa→adulto no crean ni destruyen individuos salvo mortalidad. | `src/pool_cohort_bank.cpp:229-295` | hecho |
| Emergencia: `emerged_[pool] += count` y `count = 0`. Los emergidos salen del banco y entran como adultos. | `:292-295`, `src/mosquito_submodel.cpp:582-590` | hecho |
| La fusión conserva el total: `m.count += c.count`. | `:159` | hecho |
| Los cohortes con `count <= 0` se eliminan solo en el merge final de `advance_day`. | `:138` (merge), `:298` | hecho |
| `lots_` se vacía en `resolve_arrivals`. | `:302-303` | hecho |
| Competencia: N cuenta solo larvas vivas de la charca más lotes del día (huevos descontados por `egg_surv`). Pupas no compiten. | `:310-315`, `:333-340` | hecho |
| p se calcula por charca y se aplica solo a los cohortes nuevos (`ln_p` del lote). Las cohortes existentes conservan su `ln_p`. | `:341`, `:363` | hecho |
| Conservación de contadores de semilla: `larvae_entered_` solo sube. | `:107`, `:367` | hecho |

### 3.2 Qué pasa con cada operación entre dos días

Todas las operaciones de escritura son externas al banco salvo `add_lot`, `add_subcohort`, `advance_day`, `resolve_arrivals`, `collect_emergence`. **No existe API pública para quitar ni editar un cohorte**: `subcohorts()` devuelve `const&` (`pool_cohort_bank.hpp:66`). Lo que sigue describe lo que ocurriría si se añadiera esa API o se modificara el estado sin pasar por el banco.

| Operación | Lo que hace el código hoy | Riesgo al hacerla entre dos días |
|---|---|---|
| **Añadir huevos (lote)** | `add_lot` (`pool_cohort_bank.hpp:53`, `src/pool_cohort_bank.cpp:90`) solo encola. Se materializa en el siguiente `resolve_arrivals` (`:301`). El `Lot.day` que se guarda es el del lote, no el día real de inserción. | Si se encola después del `resolve_arrivals` del día, no afecta a N ni a p hasta el día siguiente, y su `day` puede quedar atrasado. El lote recalcula p de la charca en ese resolve, y así cambia `ln_p` de los cohortes nuevos, no de los viejos. |
| **Añadir larvas o pupas (cohorte)** | `add_subcohort` (`:62`, `src/pool_cohort_bank.cpp:92-109`) inserta directo, sin pasar por `lots_` y sin recalcular p ni N. Las larvas suben `larvae_entered_` (`:107`); las pupas no (`seeded` = false). | No actualiza `last_p_`/`last_n_`. No respeta la competencia del día. Una cohorte larvaria añadida con `ln_p` ad hoc distorsiona la supervivencia. |
| **Quitar un cohorte** | No hay API. Forma indirecta: poner `count=0` y esperar al merge. | `larvae_entered_` y `pupated_` no se decrementan, así que `survival_to_pupa` y `larvae_alive_fraction` (`src/pool_runtime.cpp:295-300`) quedan inconsistentes. `total_by_stage` ya ignora `count<=0` (`:409`), pero `write_diagnostics` también (`:435`). |
| **Editar `count`** | No hay API. Sin cambio en `ln_p` ni en `phi`. | El cohorte cambia de tamaño sin cambiar la supervivencia futura, y los contadores de semilla no se corrigen. Subir `count` sin subir `larvae_entered_` rompe `larvae_alive_fraction` (`pool_runtime.cpp:300`). |
| **Editar `development`** | No hay API. | `phi` es un campo separado, no derivado. Si se cambia `development` sin recalcular `phi`, `dphi = phi_new − phi_old` (`:268-269`) queda mal y la supervivencia `exp(dphi·(ln p + ln s))` (`:283`) usa un progreso falso. |
| **Editar `instar` o `stage`** | No hay API. | `phi` queda desfasado. Cambiar `stage` de LARVA a PUPA sin recalcular `phi`: para la pupa `phi_old` se fuerza a 1.0 (`:245-247`), pero el `phi` guardado no se usa en ese camino, así que solo se rompe la fusión (`:157`). `seeded` tampoco se actualiza y puede impedir o provocar fusiones erróneas (`:149`). |
| **Editar `pool_id`** | No hay API. | `check_pool` lanza `std::out_of_range` si `pool_id >= world.size()` (`:186-189`). Si es válido, el cohorte cambia de charca sin cambiar su `ln_p` (calculado con la antigua área/competencia). |
| **Editar `arrival_day`** | No hay API. | Solo influye en el merge (`:158`) y en el orden de `sort_cohorts`. No hay uso biológico directo (inferencia). |
| **Editar `ln_p`** | No hay API. | Afecta a la supervivencia de todo el tiempo restante del cohorte (`:283`). Un `ln_p` = −∞ mata el lote en el primer paso de larva. |
| **Cambiar la temperatura o el agua fuera del banco** | `last_temp_c_` se fija en `advance_day` (`:172-176`). Si se altera `PoolWorld` (`wet_`, `streak_`) a mitad de día, `advance_day` lo leerá tal cual. | Desarrollo y desecación cambian sin que el banco lo sepa. Ver §3.3. |
| **Emergencia añadida a mano** | `emerged_` solo se llena en `advance_day` (`:293`) y se vacía en `collect_emergence` (`:382`). | Un evento insertado entre `advance_day` y `collect_emergence` se pierde o se duplica. |

### 3.3 Riesgos transversales (inferencia salvo que se indique)

1. **Determinismo**: el orden de los sorteos depende del orden de `cohorts_` (`:111-118`, `:298`). Añadir o quitar un cohorte cambia la secuencia de `rng_` y, con ello, todos los resultados posteriores aunque la semilla sea la misma. Hecho: el orden está fijado por la tupla de `sort_cohorts`; inferencia: cualquier cambio de conjunto cambia el reparto de sorteos.
2. **Contadores de run vs estado**: `larvae_entered_`, `pupated_`, `day_*` y los contadores de `PoolRuntime::write_metrics` (`src/pool_runtime.cpp:293-320`) asumen que el estado solo se modifica por la vía del propio banco. Cualquier edición externa los invalida (hecho: no hay recalculo).
3. **Caches de viz**: `GifViz::Impl::collect_pool_immatures` (`src/viz.cpp:596-605`) solo resetea las charcas tocadas en el frame anterior (`pool_touched`). Una edición que mueva cohortes entre charcas dejaría `pool_flags` sucio (inferencia a partir de `:597-603`).
4. **Stats diarias congeladas**: `DailyStats::n_eggs/n_larvae/n_pupae` (`src/mosquito_submodel.cpp:458-463`) no se actualizan si se edita el banco entre días.
5. **Competencia en la misma charca**: N se calcula con las larvas vivas del momento del resolve. Un cohorte añadido sin pasar por `resolve_arrivals` no entra en N de ese día (hecho: `:310-315` solo lee `cohorts_`; inferencia: afecta a la competencia de los lotes del día siguiente).
6. **Doble descuento de huevos**: `resolve_arrivals` aplica `egg_surv` solo al cálculo de N (`:333-340`), y `advance_day` aplica la mortalidad diaria real a los huevos (`:234-235`). Esto es diseño (N es un estimador), no un error, pero un cambio en `egg_daily_mort` cambia N y la supervivencia (inferencia).

### 3.4 Discrepancias de documentación (hechos)

- `include/mal_abm_fast/pool_cohort_bank.hpp:10` dice "The existing aquatic_cohort_bank.* is untouched". El fichero `aquatic_cohort_bank.*` no existe en el árbol (NO ENCONTRADO). Sí aparece en comentarios de `src/main.cpp:359`, `:370`, `include/mal_abm_fast/gonotrophic_cycle.hpp:9` y en tests (`tests/test_lifecycle.cpp:3`, `:88`; `tests/test_scenario_seeding.cpp:11`), que son referencias obsoletas.
- `include/mal_abm_fast/aquatic_stages.hpp:18` dice "stored as uint8_t in MosquitoSoA::aquatic_stage". Ese campo NO ENCONTRADO en `mosquito_state.hpp`.
- `include/mal_abm_fast/mosquito_state.hpp:36` describe `stage` 0 = immature. Los inmaduros nunca entran en el SoA (`src/mosquito_submodel.cpp:287`, `:546` solo escriben 1).
- `include/mal_abm_fast/pool_interfaces.hpp:68-71` dice que los L1 entran "E20, initial seeding", coherente con `src/pool_runtime.cpp:183-184`.

---

## 4. Datos que NO existen (y uno esperaría)

Búsquedas con grep/lectura sobre `abm/`:

| Dato esperable | Estado | Evidencia |
|---|---|---|
| Id de cohorte (estable a lo largo de merges) | NO ENCONTRADO | `SubCohort` (`pool_cohort_bank.hpp:28-40`) sin id; merge reconstruye el vector (`src/pool_cohort_bank.cpp:166`) |
| Id de lote | NO ENCONTRADO | `Lot` (`pool_interfaces.hpp:65-72`) |
| Individuo huevo / larva / pupa (struct por individuo) | NO ENCONTRADO | grep de `struct …(Egg|Larva|Pupa|Immature|Aquatic)…` solo halla `Lot`, `SubCohort`, `ScenarioAquatic` (`seeding.hpp:86`) y configs |
| Uid de la hembra que puso el lote | NO ENCONTRADO en `Lot` y en el banco | `pool_interfaces.hpp:65-72`; `record_oviposition` (`src/pool_runtime.cpp:286-291`) solo guarda la ventana temprana |
| Edad de un cohorte (días desde la puesta) | Parcial: solo `arrival_day` (`pool_cohort_bank.hpp:30`) | sin campo `age` |
| API pública para quitar, editar o reemplazar cohortes | NO ENCONTRADO | `pool_cohort_bank.hpp:53-94`: solo `add_lot`, `advance_day`, `resolve_arrivals`, `collect_emergence`, `add_subcohort`, consultas const |
| Historial por charca (muertes por día, emergencias acumuladas) | NO ENCONTRADO (solo totales diarios) | `pool_cohort_bank.hpp:113-116` (contadores escalares), `emerged_` se vacía (`:382`) |
| Muertes por estadio y por causa (lluvia vs desecación vs supervivencia) | Parcial: solo totales del día de lluvia y del día; sin desglose por cohorte | `pool_cohort_bank.hpp:113-116`; `src/pool_cohort_bank.cpp:207-209`, `:224`, `:285` |
| Temperatura de cada cohorte | NO ENCONTRADO (solo `last_temp_c_` por celda) | `pool_cohort_bank.hpp:107` |
| Salinidad almacenada por cohorte | NO ENCONTRADO (se consulta en cada día en `world.salinity_psu`) | `src/pool_cohort_bank.cpp:272` |
| Tasa de desarrollo aplicada por día y cohorte | NO ENCONTRADO (se recalcula; no se guarda) | `src/pool_cohort_bank.cpp:244` |
| Lista de cohortes por charca (índice) | NO ENCONTRADO; hay que filtrar `cohorts_` linealmente | `count_by_stage` y `larvae_alive` (`src/pool_cohort_bank.cpp:386-404`) |
| Persistencia del estado del banco entre corridas o checkpoints | NO ENCONTRADO (ni serialización ni snapshot de `cohorts_`) | grep de `serialize|checkpoint|snapshot` en la familia |
| Métricas de lluvia por charca | Solo agregadas (`rain_mean_today_`, `wet_today_`) | `pool_runtime.hpp:111-114`, `src/pool_runtime.cpp:262-284` |
| `aquatic_cohort_bank.*` (banco antiguo) | NO ENCONTRADO como fichero | `find` sobre `abm/` |

---

## 5. Dudas abiertas

1. **¿Quién debe ser la fuente de verdad de un lote, el cohorte o el `Lot`?** El `Lot` se consume en `resolve_arrivals` y desaparece. Si la API de edición necesita apuntar a un lote concreto antes de que se materialice, no hay id donde apoyarse.
2. **¿La edición de cohortes debe respetar `ln_p`?** Un cohorte creado a mano con `ln_p = 0` (como hace `add_subcohort` en escenarios, `src/pool_runtime.cpp:186-187`) tiene supervivencia perfecta. ¿Es un caso de uso aceptado o solo de tests?
3. **¿Debe la API reconstruir `phi` al editar `development`, `instar` o `stage`?** Hoy `phi` es un campo independiente. Ver §3.2.
4. **¿Los contadores de semilla (`larvae_entered_`, `pupated_`) son parte del estado o solo diagnóstico?** El comentario dice "never feed back into the model" (`pool_cohort_bank.hpp:72-73`), pero `write_metrics` los usa para métricas que se publican (`src/pool_runtime.cpp:295-300`). Aclarar antes de permitir edición.
5. **¿Es el orden del RNG un requisito de reproducibilidad?** Ver §3.3.1. Si la API va a editar entre días, habrá que decidir si se acepta la divergencia o se fija un orden de sorteo independiente del conjunto.
6. **¿Se necesita id de cohorte para el visualizador y el debug?** `viz.cpp:599` solo cuenta por charca; `debug_parquet_writer` solo guarda la charca de la hembra. Ninguno exige id, pero una API de lectura/edición sí podría.
7. **Comentarios obsoletos**: `pool_cohort_bank.hpp:10`, `aquatic_stages.hpp:18`, `mosquito_state.hpp:36`, `src/main.cpp:359-375`. Conviene corregirlos antes de documentar la API nueva.
8. **Sin pruebas de conservación global**: los tests de cohortes (`tests/test_cohort_merge.cpp`, `tests/test_competition.cpp`, `tests/test_desiccation.cpp`, `tests/test_rain_loss.cpp`) validan fusión, competencia, desecación y lluvia por separado. `grep -i "conserv|ledger|balance"` en `tests/*.cpp` no halla ningún test de conservación de individuos (`NO ENCONTRADO`; solo aparecen BiteLedger, que no es de este ámbito).
