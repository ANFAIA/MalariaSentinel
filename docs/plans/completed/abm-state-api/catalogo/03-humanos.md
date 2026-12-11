# Catálogo 03 — Humanos (ABM de malaria)

Análisis de solo lectura de `mal-core/src/mal_core/abm/` (include/mal_abm_fast, src, tests). Ningún fichero fue modificado ni ejecutado.

Convención de citas: `fichero:línea`. Rutas de cabecera y fuente relativas a `mal-core/src/mal_core/abm/`. "NO ENCONTRADO" = no hay símbolo ni código que lo implemente. **Hecho** = leído en el código. **Inferencia** = deducción a partir del código, no comprobada en ejecución.

---

## 1. Campos

### 1.1 Campos por persona (`HumanSoA`, `include/mal_abm_fast/human_state.hpp:48-64`)

Todos los vectores tienen la misma longitud N = nº de personas, y el índice `i` es la posición en el SoA (ordenado por celda).

| Campo | Tipo | Significado | Unidades | Escribe (fichero:línea) | Lee (fichero:línea) | Acceso externo | Se actualiza en simulación |
|---|---|---|---|---|---|---|---|
| `human_id` | `int64_t` | Identificador: `(cell_id << 32) \| slot` | — | `human_state.cpp:139` (init), `human_state.cpp:200` (set_individuals) | `human_state.cpp:737-741` (validate), `mosquito_submodel.cpp:1194` (BiteEvent), `debug_parquet_writer.cpp:169` | Lectura: `people()` const (`human_state.hpp:266`). No hay escritura pública | **No**. Sólo se asigna al construir |
| `cell_id` | `int32_t` | Celda de origen, `row * W + col` (row 0 = norte) | índice celda | `human_state.cpp:145` (init), `:201` (set_individuals) | `human_state.cpp:446,459`, `mosquito_submodel.cpp:1175`, `human_state.cpp:729` | Lectura (`people()`) | **No** |
| `home_x` | `float` | Posición de la casa, x | m desde SO del AOI | `human_state.cpp:146` (init, uniforme en celda por hash de id), `:202` (declarada) | `mobility_hash.hpp:136-155` (position_of), `human_state.cpp:278-283`, `:744-748` | Lectura | **No** |
| `home_y` | `float` | Posición de la casa, y (crece al norte) | m desde SO | `human_state.cpp:147`, `:203` | `mobility_hash.hpp:153-154`, `human_state.cpp:278-283`, `:745-748` | Lectura | **No** |
| `cur_x` | `float` | Posición en la fase en curso (= home si no hay movilidad o fase home) | m | `human_state.cpp:148`, `:204` (construcción); `:295` (set_phase home, copia de home); `:309` (set_phase fase p) | `human_state.cpp:372,386,421`, `host_cascade.cpp:268,407`, `mosquito_submodel.cpp:1205` | Lectura | **Sí**, con movilidad activa: `mosquito_submodel.cpp:1300,1328,1335` (vía `set_phase`). Con movilidad inactiva permanece en home |
| `cur_y` | `float` | Ídem en y | m | `human_state.cpp:149`, `:205`, `:296`, `:310` | `human_state.cpp:373,387,421-422`, `host_cascade.cpp:268,407`, `mosquito_submodel.cpp:1206` | Lectura | **Sí** (igual que `cur_x`) |
| `state` | `uint8_t` (`HumanState`: 0=S, 1=E, 2=I, 3=R) | Estado SEIR | — | `set_state_` (`human_state.cpp:477`); construcción `:152`, `:156`, `:207` | `human_state.cpp:645,683,487,706,757`, `debug_parquet_writer.cpp:167`, `viz_tx.cpp:550`, `mosquito_submodel.cpp:114-115` | Lectura | **Sí**: `advance_day` (`:650,654,656,660`), `expose` (`:690`), `infect_first_susceptibles_` (`:489`) |
| `timer` | `int32_t` | Días que quedan en `state` (E, I, R). En S es 0 | días | `set_state_` (`:478`); construcción `:154`, `:157`, `:208-218` | `human_state.cpp:647,761` | Lectura | **Sí**: decremento diario `:647` |
| `susceptible` | `uint8_t` | "1 = can be infected" (comentario `human_state.hpp:57`) | flag 0/1 | **Sólo** `human_state.cpp:150` y `:206` (siempre 1) | `human_state.cpp:684` (`expose`) | Lectura | **No. Campo inerte**: nunca vale 0 |
| `male` | `uint8_t` | 1 = varón, 0 = mujer | flag | `refresh_sex_` (`human_state.cpp:239`, hash `male_of`), `set_individuals` (`:222`, declarado); reconstrucción en `set_mobility` (`:248-251`) | `human_state.cpp:269,279,286`, `mobility_hash.hpp` (vía `is_out`/`position`/`is_indoor`) | Lectura | **No** en la simulación; sólo al construir o cambiar la configuración de movilidad |
| `indoor_mask` | `uint8_t`, 4 bits (bit p = en casa y dentro de la vivienda en fase p, DAY..DAWN) | Estar dentro de casa por fase | bits | `fill_indoor_mask` (`human_state.cpp:253-266`); llamadas: `refresh_mobility_fields_` (`:245`), `mosquito_submodel.cpp:1288` (sólo con movilidad activa) | **Ningún lector** (grep: sólo escritura) | Lectura | **Sí** a diario con movilidad activa (`mosquito_submodel.cpp:1288`); con movilidad inactiva sólo se fija al construir |

Notas verificadas:
- `HumanSeed` (`human_state.hpp:68-74`) es sólo entrada de `set_individuals`. Su `male` vale -1 por defecto y el Engine **nunca lo fija** (`engine.cpp:129-135`).
- Los campos de `HumanSoA` son todos `public` (struct), pero la instancia es privada en `HumanCompartmentGrid` (`human_state.hpp:333`). Desde fuera sólo hay `people()` const (`:266`). Las escrituras pasan por los métodos públicos del grid.

### 1.2 Estado por persona NO SoA

| Elemento | Dónde | Tipo | Nota |
|---|---|---|---|
| `HumanSeed` (entrada) | `human_state.hpp:68-74` | struct x, y, state, timer_days, male | Sólo entrada; no se conserva |
| `ScenarioHuman` | `seeding.hpp:106-111` | x, y, state (string), timer_days | Sólo `x,y,state,timer` en JSON (`seeding.cpp:596`) |
| Id de la persona en eventos de picadura | `bite_ledger.hpp:37` (`human_id`), `:38` (`person_index`) | int64 | Válido sólo durante el día (ver 2.4) |

### 1.3 Acumulados por celda (derivados, `human_state.hpp:272-287`, `:351-357`)

Todos son `std::vector<double>` de tamaño h·w, recalculados por `rebuild_cell_index_` (`human_state.cpp:437-465`) y mantenidos por `set_state_` (`:472-480`) y `expose` (`:691`):

| Campo | Significado | Escribe | Lee | Acceso externo |
|---|---|---|---|---|
| `susceptible_` / `s_at` | S en la celda | `set_state_` `:475-476` | `compute_stats` `:700`, `seed_random_viable_foci` `:519` | `susceptible()`, `s_at()` const |
| `exposed_` / `e_at` | E en la celda | ídem | `compute_stats` | `exposed()`, `e_at()` |
| `infectious_` / `i_at` | I en la celda | ídem | `transmission.cpp:307,388` (outbreak log), `compute_stats` | `infectious()`, `i_at()` |
| `recovered_` / `r_at` | R en la celda | ídem | `compute_stats` | `recovered()`, `r_at()` |
| `population_` / `pop_at` | Nº de personas en la celda | `rebuild_cell_index_` `:460` | `transmission.cpp:211,260,304,333,357,385,410`, `transmission_output.cpp:70`, `viz_tx.cpp:716` | `population()`, `pop_at()` |
| `daily_incidence_` / `inc_at` | Nuevos E de hoy | `expose` `:691`; reset en `advance_day` `:640` y `rebuild` `:455` | `transmission_output.cpp:71`, `compute_stats` `:705` | `incidence()`, `inc_at()` |
| `daily_prevalence_` / `prev_at` | I / pop (no es un valor diario sino I/pop actual) | `refresh_prevalence_` `:467-470`, llamado en `set_state_` `:479` y `rebuild` `:464` | `mosquito_submodel.cpp:116` (sólo si `person < 0`), `transmission_output.cpp:72` | `prevalence()`, `prev_at()` |

---

## 2. Rejilla e índices

### 2.1 Geometría
- Dimensiones y tamaño de celda: `h_`, `w_`, `cell_m_` (`human_state.hpp:317-319`).
- Celda de índice `c = row * w + col`, con `row 0` = norte. Posición de celda: `x0 = col·cell_m`, `y0 = (h-1-row)·cell_m` (`human_state.cpp:131-135`). Inversa en `set_individuals`: `col = floor(x/cell_m)`, `row = h-1-floor(y/cell_m)` (`:183-184`).
- Personas por celda en `init`: `round(density)` (`human_state.cpp:122`). Densidad = `humans_present` del host landscape (`engine.cpp:107-108`, `:268`; `residential_human_grid` `engine.cpp:536-547`).

### 2.2 Orden y rango por celda (CSR)
- Las personas se guardan **ordenadas por celda**. Persona `i` de la celda `c` cumple `cell_begin(c) <= i < cell_begin(c+1)` (`human_state.hpp:45-47`, `:268-269`).
- `cell_begin_` tiene tamaño h·w+1 (`human_state.hpp:334`) y se calcula en `rebuild_cell_index_` (`human_state.cpp:443-448`).
- Usos: `pick_person` (`human_state.cpp:672-677`), `infect_first_susceptibles_` (`:484-485`), `validate_invariants` (`:720-721`, `:734`).

### 2.3 Identificación de la persona
- **`human_id` = `(cell_id << 32) | slot`** (`human_state.cpp:139`, `:200`).
  - `init`: `slot` = 0..n-1 dentro de la celda (orden de bucle).
  - `set_individuals`: `stable_sort` por celda, luego `slot` = orden de declaración dentro de la celda (`:187-198`).
  - Invariantes: estrictamente creciente en el orden del SoA y codifica su celda (`human_state.cpp:737-741`).
- Identidad **no** usa un índice tabla id→posición. **NO ENCONTRADO** función `find(human_id)`. Inferencia: con el invariante se podría buscar por bisección dentro del rango de la celda `human_id>>32`, pero no existe código para ello.
- Identificador "volátil": el índice `i` en el SoA. Cualquier reordenación lo cambia. Los eventos de picadura guardan **ambos**: `person_index` (`bite_ledger.hpp:38`) y `human_id` (`:37`).

### 2.4 Índice para rondas de picadura

Hay **dos** estructuras de búsqueda. Ninguna está por persona.

| Estructura | Dónde | Qué guarda | Construcción | Consumo |
|---|---|---|---|---|
| Rejilla de bins espaciales | `human_state.hpp:336-340` (`bin_m_`, `nbx_`, `nby_`, `bin_begin_`, `bin_people_`) | CSR de índices de personas por bin, con posición `cur_x/cur_y` | `build_spatial_index` (`human_state.cpp:319-347`). Llamadas: `engine.cpp:148` (una vez, tamaño `co2_activation_radius_m/4`) y `set_phase` (`human_state.cpp:312-316`, con `bin_target_m_>0`) | `nearest_to_segment` (`host_cascade.cpp:203,418,561`); `local_people` (`round_model.cpp:34-35`, vía `mosquito_submodel.cpp:978`) |
| Pick uniforme de celda | `pick_person` (`human_state.cpp:668-678`) | Índice aleatorio dentro de `cell_begin_` | — | Ruta legacy de picadura sin persona identificada (`transmission.cpp:478`) |

- Bins: tamaño objetivo `target`, ampliado para que el número de bins no supere 3·10⁷ (`human_state.cpp:330-331`).
- Estado del índice: `index_phase_`, `index_day_`, `index_stale_`, `index_builds_` (`human_state.hpp:341-348`). Con movilidad hay 4 reconstrucciones al día (`human_state.hpp:244-246`).
- La picadura identificada se registra en `mosquito_submodel.cpp:1171-1212`: `person_index` (`:1193`), `human_id` (`:1194`), `x,y` (`:1201-1206`).

---

## 3. Estados y transiciones

### 3.1 Máquina de estados

Estados: `SUSCEPTIBLE=0`, `EXPOSED=1`, `INFECTIOUS=2`, `RECOVERED=3` (`human_state.hpp:34-39`). Parseo desde JSON: `human_state.cpp:50-56`.

| Transición | Disparador (quién llama) | Fichero:línea | Timer al entrar | ¿Suma incidencia? |
|---|---|---|---|---|
| (construcción) → I | `init` con `initial_prevalence > 0`; sólo si el modo de siembra es `uniform-legacy` (`transmission.cpp:75-76`) | `human_state.cpp:150-154`; `transmission.cpp:78-87` | `1 + slot % infectious_days` | No |
| (construcción) → E/I/R/S | `set_individuals` desde `humans[]` del escenario (`engine.cpp:126-137`) | `human_state.cpp:207-218` | `timer_days` acotado a [1, duración plena]; si `<=0` → duración plena. S → 0 | No |
| **S → E** (exposición) | Picadura de un vector infeccioso: (a) persona identificada, con prob. `beta_vh` (`transmission.cpp:466`); (b) ruta legacy, persona uniforme de la celda, con prob. `beta_vh` (`transmission.cpp:478-480`). Ambas dentro de `advance_human_transmission` | `expose` `human_state.cpp:680-693` | `incubation_days` (12) | **Sí**, `:691` |
| **S → I** (siembra importada) | `seed_infections` → `infect_first_susceptibles_`: las primeras `round(count)` S de la celda, por orden de slot. Llamadas: `transmission.cpp:127` (seed_human_infections), `:142` (explicit foci), `:284`/`:365` (cluster), `:314` (random viable), `:395` (explicit) | `human_state.cpp:482-502` | `infectious_days` (20) | **No** |
| **E → I** | `advance_day`, al llegar `timer` a 0 | `human_state.cpp:647-650` | `infectious_days` | No |
| **I → R** | `advance_day`, si `immunity_enabled` | `human_state.cpp:652-654` | `immunity_days` (180) | No |
| **I → S** | `advance_day`, si NO `immunity_enabled` | `human_state.cpp:655-656` | 0 | No |
| **R → S** | `advance_day`, al llegar `timer` a 0 (pérdida de inmunidad) | `human_state.cpp:659-660` | 0 | No |

Disparadores del reloj:
- `advance_day` se llama **una vez al día**, desde `advance_human_transmission` (`transmission.cpp:456`), que se llama desde `Engine::step` sólo si la transmisión está activa (`engine.cpp:406-417`).
- En cada día, `advance_day` (timers) va **antes** de las exposiciones de ese día (`transmission.cpp:456` antes de `:466`). Una persona expuesta hoy tiene timer 12 y se decrementa desde mañana, así que pasa a I tras 12 llamadas (cubierto por `tests/test_human_state.cpp:141`).

### 3.2 Lo que NO existe en la máquina de estados
- No hay muerte, nacimiento, migración ni reingreso de personas. Grep de `erase|insert|add_person|remove_person|append` en `human_state.*`: sin resultados fuera del `push_back` de construcción.
- `expose` rechaza E, I o R (`human_state.cpp:683-686`).
- Sin transmisión (`enabled=false`), **no hay transiciones**: `advance_human_transmission` no se llama (`engine.cpp:406`). El grid se construye en `people_only_` (`engine.cpp:112-117`) con parámetros fijos `12, 20, 180, false` (`engine.cpp:113-114`).
- El flag `susceptible` no participa en ninguna transición.

---

## 4. Invariantes y riesgos al AÑADIR, QUITAR o EDITAR una persona entre dos días

### 4.1 Invariantes que comprueba `validate_invariants` (`human_state.cpp:713-776`)

Comprueba: cobertura de `cell_begin_` (`:720-722`); rango de celda de cada persona (`:734`); `human_id` estrictamente creciente (`:737-739`); `(human_id>>32) == cell_id` (`:740-742`); posición dentro de su celda, recalculada en **float** (`:744-750`); `male`/`indoor_mask` con tamaño N (`:751-753`); `male ∈ {0,1}` (`:754-756`); timer > 0 en E/I/R (`:761-763`); contadores S/E/I/R por celda iguales a los derivados y suma = población (`:767-774`).

**No** comprueba: `cur_x/cur_y` (tamaño ni rango); el flag `susceptible`; el tamaño de `timer`/`state`/`cell_id`/`human_id`/`home_*` entre sí (sólo los de `male` e `indoor_mask`); el índice espacial (`bin_*`); `daily_incidence_`; `male_declared_`; el timer de S.

Nota: `validate_invariants` **no se llama** en el código de producción (grep: sólo declaración y tests). Inferencia: el código de producción no verifica invariantes.

### 4.2 Riesgos por operación

**AÑADIR una persona**

| Qué hay que sincronizar | Dónde | Riesgo si no se hace |
|---|---|---|
| Insertar en los 11 vectores de `HumanSoA` en la posición cell-major | `human_state.hpp:48-64` | Rompe el rango CSR de la celda (`cell_begin_`) |
| `cell_begin_[c'] += 1` para todas las celdas posteriores | `rebuild_cell_index_` `:437-448` es privado | Las consultas por celda (`pick_person`, `infect_first_susceptibles_`) leen índices de otras personas |
| `human_id` nuevo: `(c<<32)\|slot` con slot no usado y orden creciente | `human_state.cpp:139`, `:200` | Viola `validate :737-741`. Reusar un id retirado da la misma identidad que la anterior |
| `male_declared_` (tamaño N, índice por posición) | `human_state.hpp:324`; `refresh_sex_` `human_state.cpp:233-239` | Si el tamaño no coincide, `declared=false` y `refresh_sex_` reescribe el sexo de TODOS con el hash (`:233-239`) |
| `male`, `indoor_mask` del nuevo individuo | `refresh_mobility_fields_` `:243-246` | Sexo y bits de casa inconsistentes |
| `cur_x/cur_y` = posición de casa en la fase actual | `human_state.cpp:148-149` | Posición de fase errónea |
| Contadores por celda (`population_`, S/E/I/R, prevalencia) | `set_state_` `:472-480`, `refresh_prevalence_` `:467-470` | Desincronía con `validate :767-774` |
| Índice espacial: `rebuild_cell_index_` lo **vacía** (`:438-439`) | `human_state.cpp:437-442` | `has_spatial_index()` pasa a `false` (`human_state.hpp:181`) y `nearest_to_segment` devuelve `false` **sin error** (`human_state.cpp:353`): el cascada no ve a nadie. Hay que llamar a `build_spatial_index` de nuevo |
| Índice de fase (`index_phase_`, `index_stale_`) | reset en `:441-442` | Queda en estado "home" aunque el día esté en fase |
| Movilidad: el `human_id` entra en el hash de sexo, desplazamiento, salida e interior | `mobility_hash.hpp:93-166` | Un nuevo id no cambia a los demás. Pero **compactar slots** sí cambia el sexo, el desplazamiento y la salida diaria de las personas renumeradas (inferencia directa del hash) |
| `daily_incidence_` | `:455` (reset) | Si se añade a mitad de día, la incidencia del día se pierde. Entre días no afecta (`advance_day` `:640` la resetea) |
| Estadísticos de la transmisión (`total_humans`, `history_`, `r_eff`) | `transmission.cpp:506-513`, `:552-557`; `transmission.hpp:286-287` | Los días pasados no se corrigen; los nuevos usan la población nueva |

**QUITAR una persona**

| Qué hay que sincronizar | Dónde | Riesgo |
|---|---|---|
| Desplazar índices posteriores (todos los `person_index` que se guarden) | `bite_ledger.hpp:38` | Los eventos de picadura guardan índices SoA. Se reinician cada día (`mosquito_submodel.cpp:385`), así que entre días no hay eventos vivos (inferencia de la secuencia) |
| `cell_begin_` decrementado | `:437-448` | Igual que añadir |
| Persona que es I o E: sus `infectious_`/`exposed_` | `set_state_` `:472-480` (privado) | Si se quita por fuera, los contadores quedan mal |
| Celda vacía | `pick_person` `:673` devuelve -1; `transmission.cpp:479` hace `break` | Las picaduras en esa celda se pierden (comportamiento existente, no error) |
| `male_declared_`, `male`, `indoor_mask`, `cur_*`, `home_*`, `human_id`, `cell_id`, `state`, `timer` | Los 11 vectores | Igual que añadir |
| Índice espacial | `rebuild_cell_index_` lo vacía | Igual que añadir |
| Ids: la persona quitada deja un hueco en los slots | `human_id` | Un hueco no rompe el invariante (sólo exige orden creciente). Re-añadir con el mismo slot **reusa** el id |

**EDITAR una persona**

| Cambio | Qué hay que sincronizar | Riesgo |
|---|---|---|
| **Estado S/E/I/R** | Debe pasar por `set_state_` (privado, `:472-480`). No hay método público | Escribir `state[i]` directo rompe los contadores; `validate :767-772` falla |
| **Timer** | Sólo se fija junto con el estado (`set_state_` `:478`). E/I/R necesitan timer > 0 (`validate :761-763`) | Timer 0 en E/I/R: `advance_day` la transiciona el mismo día (`:647-650`) |
| **Posición `home` dentro de la misma celda** | `cur_*` (si no se mueve, cur = home); índice espacial (`build_spatial_index`); `male`/`indoor` no cambian (dependen del id, no de la posición) | Sin reconstruir el índice, `nearest_to_segment` lee bins viejos. Con `set_phase` en la misma (fase, día) hay retorno temprano (`human_state.cpp:304`) y el índice no se actualiza |
| **Posición que cambia de celda** | `cell_id`, `cell_begin_`, bits altos de `human_id`, y el orden del SoA | Validate falla (`:740-748`). En la práctica es **quitar + añadir** |
| **Sexo** | Marcar `male_declared_[i]=1` y `male[i]`; el hash sólo respeta el dato declarado si se marca | `refresh_sex_` (`:233-239`) lo reescribe en el siguiente `set_mobility`. Además, con movilidad activa, `is_out` `position` `is_indoor` leen `male` (`:269,279,286`) |
| **Flag `susceptible`** | Lo lee sólo `expose` (`:684`) | Poner 0 bloquea la infección. Nada lo restablece (no hay escritura en simulación) |
| **Cambiar configuración de movilidad** (`set_mobility`) | Recalcula sexo de no declarados (`:230-241`) e `indoor_mask` con `indoor_day_` (`:253-266`). **No** recalcula `cur_*` ni el índice | `cur_*` e índice siguen en la fase anterior hasta el próximo `set_phase`. Inferencia: un cambio a mitad de día deja posiciones inconsistentes con la configuración nueva |
| **`set_individuals` como reemplazo mid-run** | Reconstruye todo: ids nuevos por orden de declaración, `cur = home`, índice vacío (`:191-225`) | Los ids cambian según el orden; el hash de movilidad y la incidencia del día cambian para todos. Requiere volver a llamar a `build_spatial_index` (`engine.cpp:148` no se ejecuta otra vez) |

### 4.3 Estado de índices y comportamiento durante el día y entre días

- Con movilidad activa, el **último** `set_phase(kPhaseHome)` del día (`mosquito_submodel.cpp:1335`) deja `index_stale_ = true` (`human_state.cpp:298`). **Entre días** el índice está "stale" aunque cur = home.
- `nearest_to_segment` y `local_people` tienen `assert(!index_stale_)` (`human_state.cpp:356,406`). Sólo se comprueba en depuración.
- En release, leer entre días lee los bins de la última fase (DAWN) con posiciones `cur = home`. **Inferencia por lectura del código**: los resultados serían incorrectos (la distancia usa `cur_x`, pero el bin viene de la última fase).
- Un "API de lectura" entre días debe, por tanto, o llamar a `set_phase(DAY, día)` (lo que el día siguiente hace igual), o no usar consultas espaciales.

### 4.4 Estado fuera del SoA que habría que sincronizar (c)

| Elemento | Dónde | Por qué importa |
|---|---|---|
| Punteros del `MosquitoSubmodel` a la rejilla: `human_grid_` (const) y `human_grid_mut_` (no const); `round_people_index()` | `mosquito_submodel.hpp:201`, `:226-229`, `:351-352`; asignados en `engine.cpp:118`, `:288` | Son punteros, no copias. Sirven si el objeto no se reemplaza. Un reemplazo de `TransmissionModel` los invalida |
| `bin_target_m_` (tamaño de bin objetivo) | `human_state.hpp:344`, privado | `set_phase` reconstruye el índice con este valor (`human_state.cpp:312-313`). Un API que reconstruye debe usar el mismo (`engine.cpp:148`: `co2_activation_radius_m/4`) |
| `CascadeParams` | `engine.cpp:141-149` (`sub_->set_cascade`) | Su `co2_activation_radius_m` fija el tamaño de bin |
| **`humans_present` del host landscape** | `host_landscape.hpp:28`. Leído en `mosquito_submodel.cpp:955` (`cell_hosts`), que alimenta `animal_multiplier` (`:981-999`), y en `coordinator.cpp:150` (`build_seed_instructions`, atractivo de celda) | **Fuente paralela de la población**. Editar personas **no** la cambia. Riesgo de desincronía entre el número de personas del SoA y el que usa la ronda humano/animal |
| `male_fraction` de WorldPop (`residential_male_fraction_grid`) | `engine.cpp:522-533`, usado en `init` (`engine.cpp:116`, `:280`) | Sólo se usa al construir; la copia dentro del grid (`human_state.hpp:323`) no se actualiza con el landscape |
| `ScenarioSpec.humans` | `seeding.hpp:127`; leído sólo en `finish_individuals_` (`engine.cpp:126-139`) | El escenario no se reconcilia con las ediciones |
| `TransmissionModel`: `last_day_stats_`, `history_`, `initial_vector_infected_`, `last_foci_log_`, `rng_` | `transmission.hpp:281-290` | `rng_` (usado en picadura y en `pick_person`, `transmission.cpp:478`) depende de N: cambiar N cambia la secuencia de sorteos |
| `BiteLedger`: `today_`, `events_` | `bite_ledger.hpp:84-88`, reset en `mosquito_submodel.cpp:385` | Los eventos guardan `person_index`; se reinician cada día |
| Copia de la configuración de movilidad en el grid (`mobility_`) vs `load_config().mobility` | `human_state.hpp:325`; `engine.cpp:124`, `mosquito_submodel.cpp:811` | Dos copias. El grid usa la suya para `is_out`, la submodel usa la suya para decidir la ronda |
| Salida de depuración | `debug_parquet_writer.cpp:164-170` (per persona E/I/R, con `human_id`); COG de transmisión `engine.cpp:507-514` | Consumen el estado al escribir, no se sincronizan |
| `people_only_` (transmisión desactivada) | `engine.hpp:188`, `engine.cpp:112-117` | Constantes `12, 20, 180, false` escritas a mano en vez de config |

---

## 5. Datos que NO existen (confirmado con grep)

| Dato esperable | ¿Existe? | Evidencia |
|---|---|---|
| **Edad** de la persona | **NO** | Sólo comentarios "age zero" (`human_state.cpp:488`; `human_state.hpp:116`, `:309`). `age_days` existe en el JSON de agentes (`seeding.cpp:518`), no en `humans` (`seeding.cpp:596`: claves `x,y,state,timer`) |
| **Inmunidad individual** (adquirida, contador de infecciones, boost) | **NO** | Inmunidad global: `immunity_enabled_` y `immunity_days_` (`human_state.hpp:330-331`); R es un estado, no un atributo (`human_state.cpp:654`, `:659-660`) |
| **Mosquitero / ITN / IRS** | **NO** | `record_death` no tiene llamadas (grep `record_death\(`); los comentarios lo marcan como "future" (`bite_ledger.hpp:26`, `:77`, `:91`, `:53`) |
| **Ocupación / hogar / lugar de trabajo / ID de hogar** | **NO** | Grep de `household|occupa|workplace|ocupaci` en los ficheros humanos: sin resultados. Sólo posición de casa (`home_x/home_y`) |
| **Sexo declarado en el escenario** | **NO** (en el JSON) | `check_keys` sólo acepta `x,y,state,timer` (`seeding.cpp:596`). `HumanSeed.male` queda en -1 (`engine.cpp:129-135`) |
| **Tratamiento / antimalárico / sintomático / asintomático** | **NO** | Sin campo ni lectura en `human_state.*`, `transmission.*`, `host_cascade.*` |
| **Nacimiento / muerte natural / migración** | **NO** | Sin código de ruta (sólo `advance_day`, que no crea ni borra personas) |
| **Historial de picaduras por persona** | **NO** | `BiteEvent` es diario (`bite_ledger.hpp:33-47`); `events_` se reinicia cada día (`:84-88`) |
| **Índice `human_id → posición`** | **NO ENCONTRADO** | Sin función ni tabla; sólo el invariante de orden (`human_state.cpp:737-739`) |
| **Método público para añadir/quitar/editar persona** | **NO** | Grep `erase|insert|add_person|remove_person` en `human_state.*`: sin resultados |
| **Probabilidad de exposición por persona** | **NO** | `beta_vh` es global (`transmission.cpp:459`), no por persona |
| **Vacunación / profilaxis** | **NO** | Sin código ni campo |

---

## 6. Dudas abiertas

1. **`indoor_mask` con movilidad apagada.** `is_indoor_of` no mira `out_radius_person_m` (`mobility_hash.hpp:160-166`) y el YAML pone `indoor_fraction > 0` (`config/model_constants.yaml:495-499`). Con R = 0 los bits de casa salen distintos de 0, aunque el comentario de `human_state.hpp:212-214` diga que "el valor por defecto es apagado: nadie cuenta como dentro". Como `indoor_mask` no tiene lector, no hay efecto hoy. Hay que decidir la semántica antes de que la API lo exponga.
2. **Comentario obsoleto.** `engine.cpp:122-123` y `human_state.hpp:209-210` dicen que nada en el motor lee la posición ni la máscara de fuera. La fase 2d (F2) ya lo hace (`mosquito_submodel.cpp:1288-1335`, `:1201`).
3. **Movilidad activa por defecto en producción.** Los valores de `model_constants.yaml:477-494` (R = 1000 m, `out_fraction > 0`) la dejan activa. El "defecto apagado" de `MobilityConfig` (`mobility_hash.hpp:44-46`) sólo aplica a fixtures de test.
4. **Dos fuentes de población.** `humans_present` (landscape) y las personas del SoA pueden diferir. Si el escenario declara `humans` vacío, el grid tiene 0 personas pero `humans_present` sigue > 0 (`engine.cpp:108-109`, `:126-137`). ¿Es intencional?
5. **Redondeo float frente a double.** `set_individuals` asigna celda con `double` (`human_state.cpp:183-184`) y `validate` la recalcula con `float` (`:744-745`). Una coordenada muy cercana a un borde puede fallar la validación. Inferencia; no reproducido.
6. **`male_declared_` y el tamaño.** Si el tamaño no coincide con N, todas las declaraciones de sexo se pierden sin error (`human_state.cpp:233-239`). ¿Debe la API validarlo?
7. **Siembra determinista.** `infect_first_susceptibles_` infecta las primeras S por slot (`human_state.cpp:486-491`), así que sesga a los ids bajos de la celda. ¿Intencional?
8. **Semántica de la incidencia en `expose` frente a la siembra.** `expose` cuenta incidencia (`:691`) y `seed_infections` no (`:489`). Un API de edición debe elegir cuál usa.
9. **Recovered sembrado sin inmunidad.** `set_individuals` fija el timer de R a `immunity_days` aunque `immunity_enabled` sea falso (`human_state.cpp:208-218`); luego R → S (`:659-660`). Comportamiento correcto pero poco obvio.
10. **Índice espacial silencioso.** Tras `rebuild_cell_index_` el índice queda vacío y `nearest_to_segment` devuelve `false` sin error (`human_state.cpp:353`). ¿Debe la API forzar la reconstrucción?
11. **Cambio de movilidad a mitad de día.** `set_mobility` no reconstruye posiciones (`human_state.cpp:248-251`), y `set_phase` tiene retorno temprano (`:304`). ¿Debe la API forzar `set_phase`?
12. **Identidad en la edición.** Hace falta decidir si `human_id` debe ser estable tras editar (no reutilizar slots, no compactar). Hoy la compactación cambia el hash de todos los de la celda.
13. **Tests.** `tests/test_human_routines.cpp:375` cubre `set_mobility` tras declarar personas. No he encontrado tests de añadir, quitar o editar a mitad de simulación, porque no existe la operación.

---

## Resumen de hechos clave (verificados)
- Persona = fila de un SoA de 11 vectores (`human_state.hpp:48-64`), ordenada por celda; identidad `human_id = (celda<<32)|slot`.
- Estados S/E/I/R. Transiciones: S→E (picadura), S→I (siembra), E→I, I→R/S, R→S (timers diarios). No hay muerte ni nacimiento.
- No existen edad, inmunidad individual, ITN/IRS, ocupación ni hogar.
- Añadir, quitar o editar a mitad de simulación requiere reconstruir `cell_begin_`, el índice espacial, los contadores y, sobre todo, mantener los ids: el hash de movilidad depende de ellos.
- `humans_present` del landscape es una fuente de población separada que no se actualiza.
