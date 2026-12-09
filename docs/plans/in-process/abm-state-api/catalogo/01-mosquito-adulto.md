# 01 — Mosquito adulto (`MosquitoSoA`)

Fuente: informe de un subagente Haiku (solo lectura, nada ejecutado), transcrito por el asistente principal; versión condensada de la tabla de campos. Rutas relativas a `mal-core/src/mal_core/abm/`; las líneas `:NNN` sin fichero son de `src/mosquito_submodel.cpp`.
**Verificado por el asistente:** `soa_mutable()` es público y no-const (`mosquito_submodel.hpp:164`); `stage_age` no se incrementa en ningún sitio (y `catalog.yaml:1328` lo reconoce como hueco); `night_state_` solo aparece declarado (`mosquito_submodel.hpp:333`); `feeding_success` solo se escribe (`:398, :1116, :1184`) y nunca se lee. El resto es del agente, sin verificar.

## 1. Campos (24 vectores + `n_alive` + `next_uid`, `mosquito_state.hpp:33-78`)

Acceso externo: `soa()` y `agents()` son const (`mosquito_submodel.hpp:157, 161`); `soa_mutable()` es público. No hay setter por campo ni comprobación de límites.

| Campo | Tipo | Significado | Alta | Se actualiza a diario |
|---|---|---|---|---|
| `uid` | int64 | id único, monótono, no reutilizado | `:270, :586` (`next_uid++`); escenario `:284` (`uid = size()`) | no |
| `row`, `col` | int16 | celda de la rejilla (derivada de pos) | `set_position_ :572-577`, migración, cascada | sí |
| `stage` | uint8 | 0 inmaduro, 1 adulto; **nunca se escribe 0** (los inmaduros viven en las charcas) | `:287, :546` | no |
| `sex` | uint8 | 0 macho, 1 hembra | solo alta | no |
| `lon`, `lat` | float | grados EPSG:4326 (el comentario "0 = no fijado" no es un centinela real) | `:289-290, :576-577, :686-688` | solo con viento o cascada |
| `pos_x`, `pos_y` | float | metros desde la esquina SO; NaN = no fijado | `:572-573, :712-713, :1215, :1270` | sí |
| `stage_age` | int16 | "días en la etapa" | `:292` (escenario), `:551` (0) | **NO: ningún incremento** |
| `gonotrophic_state` | uint8 | estado del ciclo (`gonotrophic_cycle.hpp:28-40`) | `:400-405` y otros | sí (hembras) |
| `gonotrophic_timer` | int16 | días en el estado; además contador de inanición en HOST_SEEKING (`:409-410`) | varios | sí (hembras) |
| `gonotrophic_cycles` | int16 | ciclos completados (primero = 0) | `:404` | sí, al pasar EGG_MATURING→GRAVID |
| `feeding_success` | uint8 | 1 si se alimentó hoy | `:398, :1116, :1184` | escrito cada día, **nunca leído** |
| `vector_state` | uint8 | 0 S, 1 E, 2 I | `record_female_feed :128`, `transmission.cpp:116, 443` | sí, con transmisión activa |
| `parasite_eip_progress` | float | grados-día de EIP, hembras EXPOSED | `:129`, `transmission.cpp:117, 440` | sí, con transmisión activa |
| `cascade_stage` | uint8 | última etapa de la cascada de percepción | `:1217, :1272` | sí (hembras que buscan) |
| `target_pool_id` | uint32 | charca en la que está HOY por un evento de charca (`kNoPool = 0xFFFFFFFF`) | reset `:360` cada día | sí |
| `days_searched`, `walk_heading`, `has_heading` | int16, float, uint8 | búsqueda de charca de la hembra grávida | `push_pool_fields`, `:607-609` | sí (pool_search) |
| `swarm_site_id` | int32 | -1 suelto, -2 pendiente, ≥ 0 sitio; hembras siempre -1 | `:1400, :1473` | sí (machos) |
| `inseminated` | uint8 | hembra fecundada (monandria, sin retorno) | `:1633` | sí (hembras) |
| `nights_uninseminated` | int16 | noches sin fecundar (tope int16 max) | `:1650` | sí (hembras) |

## 2. Estado fuera del SoA

| Estado | Dependencia | Al editar un mosquito |
|---|---|---|
| `bite_ledger_` | agregado por celda y día | se resetea cada día |
| `swarm_presence_today_`, `mating_events_today_` | uid | se rehacen cada noche |
| `M(s)` (ocupación) | no persistente | se reconstruye cada noche |
| `reference_` (log de rondas), solo si `record_reference_` | uid | un uid borrado queda en el log |
| `oviposited_early_` (`pool_runtime.hpp:114`, `pool_runtime.cpp:286-291`) | asume `uid < n_agents` para agentes de escenario | un agente añadido con uid nuevo no entra bien |
| Lotes de huevos depositados | uid, sin vínculo persistente madre→lote | sobreviven a la madre |
| `last_day_stats_` | no | obsoleto hasta el siguiente día |
| `rng_` | **orden de consumo = orden de índice** | cambiar el orden cambia todos los sorteos posteriores |
| `night_state_` | — | no se usa |
| `initial_vector_infected_` (`transmission.cpp:~108`) | no | foto del día 0 |

## 3. Invariantes y riesgos al añadir, quitar o editar entre dos días

Hechos según el agente:
- **I1** Los 24 vectores tienen la misma longitud; lo mantienen `push_adult_`, la siembra, `trim_soa` y `swap_with_last`.
- **I2** Solo `[0, n_alive)` son vivos; `trim_soa` recorta. Excepción probable (inferencia): `adult_mortality` sale temprano si `n_alive <= 0` (`:1663`) sin recortar; sin test que lo cubra.
- **I3** Compactación por swap-remove: **el índice no es identidad, solo `uid` lo es**. El orden de iteración condiciona el consumo del RNG (`:1683-1695`, un sorteo por adulto vivo, en orden descendente).
- **I4** `uid`: monótono. La siembra usa `uid = size()`, seguro solo sobre un SoA vacío.
- **I5** `operator[]` sin comprobación de límites.
- **I6** Tres representaciones de posición que deben coincidir: (row, col), (pos_x, pos_y) y (lon, lat). La temperatura lee row/col; la densidad lee lon/lat; la cascada lee pos. Editar solo una da resultados incoherentes.
- **I7** Campos condicionados por sexo: gonotróficos, cascada y charcas son de hembra; `inseminated` de hembra; `swarm_site_id` de macho. Cambiar `sex` tras el alta rompe estas tablas.
- **I8** `row/col` son int16: el motor exige H, W ≤ 32767 (`engine.cpp:194`).

Consecuencias (inferencia):
- **Añadir:** hay que escribir las 24 columnas, no un subconjunto; `uid = next_uid++`. Macho con `swarm_site_id = -2` pasa a -1 en `assign_pending_males`. EXPOSED exige EIP = 0; INFECTIOUS exige EIP ≥ umbral. Cambia el orden del RNG: las trayectorias posteriores dejan de coincidir con `tests/golden/*.json`.
- **Quitar:** swap con el último + `--n_alive` + `trim_soa`. Quedan referencias por uid en `reference_`, `oviposited_early_` y los lotes de huevos.
- **Editar:** no hay setter de `sex`, `uid` ni `stage`. `gonotrophic_state` → HOST_SEEKING exige `gonotrophic_timer = 0`. `inseminated` 1→0 rompe la monandria (`tests/test_mating.cpp:207` lo prohíbe). Un `swarm_site_id ≥ 0` en una hembra viola el invariante. Editar posición exige actualizar las tres representaciones a la vez.

## 4. Datos que NO existen (según grep del agente)

Edad desde el nacimiento / día de nacimiento (`stage_age` existe pero no avanza); volumen o cantidad de sangre (solo el flag `feeding_success`, no leído); ovarian stage / paridad (lo más cercano: `gonotrophic_cycles`); especie por mosquito (es global, `species_params_`); esporozoítos, ooquistes o carga parasitaria (solo progreso EIP); esperanza de vida o causa de muerte; historial de posiciones o celda previa; número de cópulas por hembra (solo binario `inseminated`); charca natal persistente (`target_pool_id` se reinicia a diario; el comentario de `mosquito_state.hpp:57-59` es engañoso); hospedador del último picoteo por agente; días desde la última puesta; resistencia o exposición a insecticida o ITN; peso, tamaño o energía.

## 5. Dudas abiertas

1. La siembra de escenario acepta `infective = true` en machos (`seeding.cpp:535-539`, `:297`): ¿lo rechaza algún validador?
2. ¿Es real el caso I2-excepción (`len > n_alive = 0` al cerrar el día)?
3. Comportamiento de `swarm_site_field.index_of` con un id desconocido: sin inspeccionar.
4. `stage_age`: ¿se avanza o se elimina? (D3, decisión del autor.)
5. `night_state_`: ¿código muerto a eliminar?
6. Qué significa `lon = 0` antes de editar (el comentario no es un centinela real).
7. **Orden como identidad del RNG:** ¿la API de edición preserva el orden del SoA (RNG estable para los demás) o se acepta que las trayectorias cambien?
8. Editar solo entre días (fuera de `advance_day`, donde corren los hilos de la cascada). No revisada la capa Python.
9. Sin revisar en detalle: `pool_runtime`, `pool_registry`, `pool_search_index`, `gravid_search_day`.
