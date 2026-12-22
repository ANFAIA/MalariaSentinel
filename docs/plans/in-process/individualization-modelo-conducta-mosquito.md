# Modelo de conducta del mosquito: propiedades continuas y propensión, sin fases exclusivas

**Estado:** borrador exploratorio (v1, 2026-12-04). **Por decisión del autor (2026-12-06) no se implementa por ahora** (demasiado grande para lo que aporta); sólo se implementan la calibración de picaduras y el plan 2d. **No ha pasado por Goldfish** ni por revisión del autor. No es un plan ejecutable: es el análisis que pidió el autor para decidir si se rediseña la conducta de la hembra y cómo. Nadie ha modificado código para escribirlo.
**Rama de trabajo:** `docs/individualization-remaining-steps` (worktree `MalariaSentinel-wt-individ`).
**Plan madre:** `docs/plans/in-process/individualization-and-movement.md`. **Documentos vecinos:** `individualization-calibracion-picaduras.md`, `individualization-paso-2d.md`, `individualization-paso-6.md` (diferido), `poblacion-y-charcas.md`, `criaderos-subcelda-10m.md`. **Este es el único documento del Paso 3 y del modelo de conducta:** el antiguo `individualization-paso-3.md` está integrado en el Apéndice C y se eliminó (queda en el historial de git).

**Estructura:** §0 estado y decisión de aplazamiento; §1–§11 diseño propuesto vigente (modelo de conducta, Diseño B, decisiones D-1…D-11 abiertas); Apéndice A referencias; Apéndice B simulación de juguete; Apéndice C el Paso 3 original como antecedente.

**Leyenda de tiers:** **[M]** medido en el repositorio o en el código; **[P]** publicado (fuente en el apéndice); **[A]** ajuste de ingeniería; **[EP]** estimación o supuesto propio sin respaldo directo; **[no verificado]** cifra de una fuente que no se pudo abrir. Todo lo que no lleva etiqueta es una afirmación del código leído en esta sesión.

---

## 0. Estado y decisión de aplazamiento

* **El Paso 3 está APLAZADO desde 2026-12-04.** Su modelo de fases exclusivas (umbrales por estado, ventana postprandial por estado, reloj de inanición que sólo corre en `HOST_SEEKING`) no encaja con la conducta real del mosquito: propensiones continuas, sin barreras duras para picar (§2, §4.1).
* **El rediseño B** (propensiones en un único estado: propiedades continuas `blood_ul` y `clock_h`, etiquetas derivadas y un solo mecanismo de propensión) **está en estudio** y es el contenido de §1–§11. **Por decisión del autor (2026-12-06) no se implementa por ahora**; sólo se implementan la calibración de picaduras y el plan 2d.
* **Qué es cada parte de este documento:**

| Parte | Contenido | Estado |
|---|---|---|
| §1–§11 | Diseño propuesto vigente: modelo de conducta, alternativas 0/A/B/C, Diseño B recomendado, impacto, decisiones abiertas D-1…D-11, plan B0–B8, riesgos | Propuesta; no ejecutable ni revisada por el autor |
| Apéndice A y B | Referencias verificadas y simulación de juguete | Soporte |
| Apéndice C | El Paso 3 original reducido a antecedente: requisitos, constantes y su contraste con la literatura, claves, ficheros, criterios de E03–E06 y E11, decisiones RECOMENDADAS (D-3.3, D-3.5, D-3.6, D-3.12) y literatura (C.13) | **Antecedente**; cada sección lleva la marca [SE CONSERVA], [PARCIAL] o [SUPERADO] |

* **Qué del Paso 3 se conserva y qué queda superado** (detalle en §6.8 y en las marcas del Apéndice C): se conservan las constantes de sangre, la regla de volumen lognormal, el lote proporcional al volumen con techo, el reloj de inanición propio (ahora `clock_h`), los criterios de literatura de E03–E06 y E11 y la literatura; quedan superados el enum renumerado, `reopen_after_min`, la segunda ronda de vuelo, `probing_success_rate` y `ARRESTED`.
* **Plan madre:** `individualization-and-movement.md` marca el Paso 3 como aplazado y apunta a este documento.

---

## 1. Resumen ejecutivo

1. **Qué pidió el autor.** Que una hembra deje de ser un autómata de fases exclusivas y pase a ser un mosquito con propiedades continuas, con "fases" que son etiquetas derivadas, y con propensiones moduladas, nunca prohibiciones.
2. **El código hoy tiene exactamente la barrera dura que el autor describe.** Sólo las hembras en `HOST_SEEKING` entran en la cascada de percepción (`mosquito_submodel.cpp`, filtro en `cascade_feeding_pass`, ~líneas 863–865); una hembra repleta, grávida o en `OVIPOSITION_SEEKING` no puede picar aunque tenga una persona a 1 m. Ninguna otra rama del código decide picar.
3. **La literatura no respalda barreras duras.** Klowden y Briegel 1994 [P]: *An. gambiae*, *albimanus* y *freeborni* muestran "grados variables" de búsqueda mientras maduran los huevos; Beier 1996 [P/EP]: hasta 72 % de las hembras que buscan hospedador tenían ovarios en estadio IV–V; MBITES (Wu 2020) [P]: "si está grávida tiende a poner, pero puede volver a alimentarse igualmente". Pero Takken 2001 [P] mide 0 % de respuesta a 3 y 24 h tras una comida en laboratorio. El suelo de propensión es, pues, una **hipótesis [EP]** respaldada cualitativamente, no un número medido.
4. **Diseño recomendado (B).** Dos propiedades continuas nuevas por hembra, `blood_ul` (sangre acumulada desde la última puesta) y `clock_h` (hora de la última ingesta o puesta), reemplazan a `gonotrophic_state`, `gonotrophic_timer` y `feeding_success`. Un **único** mecanismo de propensión: cada hembra, en cada fase del día, "se pone a buscar hospedador" con probabilidad `g = g_min + (1 − g_min)·(1 − s·(1 − r))`, donde `s = min(1, blood_ul / objetivo)` (saciedad, Klowden y Lea 1978) y `r` es una rampa lineal de recuperación entre 24 h y 72 h tras la última comida (Takken 2001). Con `g_min` > 0 una hembra repleta pica con probabilidad baja pero no nula.
5. **Las fases pasan a etiquetas derivadas** (`TENERAL`, `HOST_SEEKING`, `PARTIAL_MEAL`, `BLOOD_FED`, `EGG_MATURING`, `GRAVID`, y `MATE_SEEKING` = no apareada) calculadas por una función pura de las propiedades, para el Parquet `--debug`, el GIF y los escenarios. La oviposición ya es un peso blando en el código (`none_weight`); se queda como está. El apareamiento queda para el Paso 8 como un bit que no condiciona la picadura.
6. **Coste.** Se pasa de 55 B a 59 B por mosquito (+7 %) [M, suma de los campos de `MosquitoSoA`]; desaparece el `switch` de estados y aparece una función de ~6 operaciones aritméticas por hembra y fase. Cero sorteos nuevos para hembras con hambre (propiedad de determinismo: el prefijo de cada corrida hasta la primera comida es idéntico al actual).
7. **Del Paso 3 se conserva casi todo el trabajo de constantes** (objetivo 2,5 µL, primer ciclo 5,0 µL, mediana 3,0 µL, σ 0,30, `eggs_per_ul` 36, techo 180) y la curva de Takken; se descarta el renumerado del enum, `reopen_after_min`, la segunda ronda de vuelo como pasada aparte, `probing_success_rate` y `ARRESTED`.
8. **Lo que NO hay en la literatura:** el valor del suelo `g_min`; la probabilidad de picar de una hembra repleta en campo; cualquier dato de si una hembra **no apareada** busca hospedador distinto de una apareada (sólo Charlwood 2003: 51 % comió antes de aparearse); el efecto de la edad sobre la propensión; la forma de la función de saciedad más allá de un umbral de *Aedes* (2,5 µL). Todos van como [EP] con un test que los acota.
9. **Decisión que necesita el autor primero:** D-1 (diseño A, B o C) y D-2 (si el suelo de propensión y la rampa se implementan como adelgazamiento Bernoulli, recomendado, o como reducción del presupuesto de vuelo, descartada en §6.4).
10. **Hallazgos del código que cambian el debate** (§3.4): `gonotrophic.feeding_success_rate` no la lee ninguna rama de simulación; `stage_age` de los adultos nunca se incrementa; el apareamiento es una espera fija de 1 día sin estado; la hembra grávida es la única que puede migrar con el viento.

---

## 2. Problema y glosario

**Glosario mínimo.** *Hembra*: adulto `sex == 1` de `MosquitoSoA`. *Fase del día*: DAY 06–18 h, EVENING 18–22 h, NIGHT 22–04 h, DAWN 04–06 h (`integration.phase_duration_hours` = [12, 4, 6, 2]). *Cascada*: `cascade_feeding_pass` y `fly_phase` (`host_cascade.*`): vuelo con bandas de percepción hasta aterrizar en la persona más cercana. *Ledger*: `BiteLedger`. *Propensión*: probabilidad (o tasa) de realizar una conducta dado el estado interno, nunca 0 salvo imposibilidad física. *Etiqueta derivada*: nombre que se calcula a partir de las propiedades y no se guarda. *Presupuesto de vuelo dirigido*: `directed_flight_budget_h` = 0,4856 h por día, repartido entre fases por `activity_weights` ([0, 0,255, 0,48, 0,265] en *coluzzii*). *Calibración de picaduras*: el plan `individualization-calibracion-picaduras.md`. *2d*: `individualization-paso-2d.md`.

**El problema, en las palabras del autor.** Un mosquito no es un robot que pasa de una fase a otra. Está en un estado fisiológico que le da más o menos tendencia a cada conducta, pero en cualquier estado hay probabilidad de que pique si encuentra una presa a mano. El autor no quiere capas de complejidad donde cada estado sea un mundo, sino casi un único estado con propiedades continuas.

**Por qué importa para los planes vigentes.** El Paso 3 se construyó sobre la máquina de fases: umbrales por estado, ventana postprandial por estado, reloj de inanición que sólo corre en `HOST_SEEKING`. Si el motor cambia a propensiones continuas, ese Paso 3 describe un mecanismo que dejaría de existir. Por eso queda aplazado y este documento analiza qué hacer.

---

## 3. Mapa del código actual (lectura, sin cambios)

Rutas bajo `mal-core/src/mal_core/abm/` salvo indicación. Líneas del worktree el 2026-12-04.

### 3.1 Estados y transiciones hoy

`include/mal_abm_fast/gonotrophic_cycle.hpp` define `GonotrophicState` con 11 valores: `TENERAL`, `MATE_SEEKING`, `HOST_SEEKING`, `HOST_APPROACH`, `PROBING`, `BLOOD_FED`, `RESTING`, `EGG_MATURING`, `GRAVID`, `OVIPOSITION_SEEKING`, `OVIPOSITING`. `advance_gonotrophic_one_day` avanza un día:

| Estado | Qué hace el avance diario | Quién lo saca de ahí |
|---|---|---|
| `TENERAL` | pasa a `MATE_SEEKING` | el avance, al día siguiente |
| `MATE_SEEKING` | pasa a `HOST_SEEKING` (apareamiento "instantáneo", sin estado ni macho) | el avance |
| `HOST_SEEKING` | nada | la cascada (aterrizaje: pasa a `BLOOD_FED`) o la inanición (muerte) |
| `HOST_APPROACH`, `PROBING`, `OVIPOSITING` | nada; **ningún camino los escribe** | (reservados) |
| `BLOOD_FED` | `timer++`; con `timer >= int(resting_duration_days = 0,5)` = 0 pasa a `RESTING` | el avance (1 día) |
| `RESTING` | pasa a `EGG_MATURING` | el avance |
| `EGG_MATURING` | `timer++`; con `timer >= ceil(2,0)` (4,0 en el primer ciclo) pasa a `GRAVID` y `cycles++` | el avance |
| `GRAVID` | pasa a `OVIPOSITION_SEEKING` | el avance |
| `OVIPOSITION_SEEKING` | nada | `pool_search_` (pone o abandona: vuelve a `HOST_SEEKING`, `timer = 0`) |

Consecuencia ya documentada en el Paso 3 (P-l, Apéndice C, C.3) y comprobada otra vez: intervalo entre comidas de 5 días en ciclos posteriores y 7 en el primero, más los días de búsqueda de charca. Medido en campo (inferido): 2,65 ± 0,17 d (Charlwood 2012 [P], no medición directa).

### 3.2 Dónde se decide cada conducta

| Conducta | Dónde | Cómo se decide hoy | Barrera dura |
|---|---|---|---|
| Buscar hospedador y picar | `cascade_feeding_pass` (`mosquito_submodel.cpp` ~699–870) | Sólo hembras con `gonotrophic_state == HOST_SEEKING` entran en `batch`. En `fly`: tirada de clase de hospedero (`stream_of(si, 7)` contra `pref_human`), luego `fly_phase` por fase hasta aterrizar; el aterrizaje es siempre comida (no hay probabilidad de éxito: `feeding_success_rate` no se lee) | **Sí: el filtro de estado** |
| Estado tras comer | `apply` (~789, ~820) | `BLOOD_FED`, `timer = 0`, `feeding_success = 1`; no vuelve a volar ese día | **Sí** |
| Inanición | `advance_day` (~360–369) | En `HOST_SEEKING`: `timer += 1` y muerte con `>= HOST_SEEKING_STARVATION_DAYS()` (7). El mismo `gonotrophic_timer` mide las duraciones de `BLOOD_FED` y `EGG_MATURING` | Sólo corre en un estado |
| Oviposición | `pool_search_` (~543–581) y `gravid_search_day` (`pool_oviposition.cpp`) | Sólo con `OVIPOSITION_SEEKING`. Una tirada por día entre las charcas visibles y la opción "ninguna" (`none_weight` = 0,3: peso blando); si no hay charca, un paso de exploración; `timeout_days` = 7 y abandona el lote | La entrada; la elección ya es blanda |
| Migración eólica | `adult_dispersal` (~590–648) | Sólo hembras `GRAVID` u `OVIPOSITION_SEEKING`, con probabilidad `WIND_MIGRATION_PROB` en la estación | **Sí: el filtro de estado** |
| Apareamiento | `MATE_SEEKING` en el avance | Una espera de un día. No hay bit de inseminación, ni machos individuales en el motor, ni efecto de la edad | Estado transitorio sin contenido |
| Mortalidad | `adult_mortality` (~875–915) | Gaussiana térmica sobre `daily_mort_basal` = 0,87, recortada a [0,60; 0,93]. **No depende de sangre, edad, ciclo ni estado** | — |
| Lote de huevos | `draw_egg_batch` | `binomial(240, 120/240 × birth_rate_modifier(T))`, recorte [30, 170] | — |

### 3.3 Constantes, config y contratos que tocan las fases

* **YAML (`mal-core/config/model_constants.yaml`)**: bloque `gonotrophic:` (`cycle_duration_days` 2,0, `first_cycle_days` 4,0, `feeding_success_rate` 0,825 [sin lector en simulación], `egg_batch_mean/n/min/max`, `resting_duration_days` 0,5); `host_seeking.starvation_days` = 7; filas de especie con `blood_meal_target_ul` 0,5, `first_cycle_target_ul` 0,8, `blood_meal_size_ul` 0,3, `meal_size_min_ul`, `blood_meal_refractory_days` 0,5, `eggs_per_ul` 223, `arrested_daily_survival` (el Paso 3 ya trató estas claves; ninguna la lee el motor).
* **Las seis superficies de configuración** (YAML, `config_validation.py`, `config.hpp`, `config.cc`, `config_dump.cpp`, `habitat/config.py`) más el golden `test_config_engine_golden.cpp`.
* **SoA (`mosquito_state.hpp`)**: 21 vectores; `gonotrophic_state`, `gonotrophic_timer`, `gonotrophic_cycles`, `feeding_success`, `cascade_stage`, `target_pool_id`, `days_searched`, `walk_heading`, `has_heading` son los de la conducta.
* **Parquet `--debug`** (`debug_parquet_writer.cpp`): `gono_name()` escribe el nombre del estado en `_agents.gonotrophic_state`; incluye `MATE_SEEKING`. `viz_tx.cpp` (~609–625) colorea por estado con un `switch` sin `default` (rompe con `-Wswitch` si se quita un valor). `seeding.cpp` (líneas ~340 y ~714) tiene **dos** parsers de estado por nombre: `TENERAL`/`HOST_SEEKING`/`BLOOD_FED`/`RESTING`/`GRAVID` y, en minúscula, `gravid`/`host_seeking` (E25, E26).
* **Catálogo (`tests/scenarios/catalog.yaml`, E00–E26)** y `test_scenarios.py`/`harness.py`: E00 afirma `state == "HOST_SEEKING"` tras un día (`test_scenarios.py:166`).

### 3.4 Hallazgos del código que el autor debe ver

1. `gonotrophic.feeding_success_rate` (0,825) **no la consulta ninguna rama de simulación**: sólo `config_dump.cpp:316`, la carga en `config.cc:1050` y `GonotrophicParams`. Un comentario de `poblacion-y-charcas.md` (línea 260) dice lo contrario; el Paso 3 (P-c) y esta lectura coinciden en que no se usa. Todo aterrizaje es comida.
2. `stage_age` (edad del adulto) se inicializa (`push_adult_`, `seed_scenario`) y se escribe en el Parquet, pero **nadie la incrementa**: es siempre 0 o la semilla. La edad no existe en el motor, y el plan madre A15 la dejó "sólo como diagnóstico".
3. El **apareamiento no existe**: `MATE_SEEKING` dura un día y no hay bit de inseminación. Las claves `mating:` del YAML son del Paso 8, no ejecutado.
4. **Sólo la hembra grávida migra con el viento** (otro filtro de estado).
5. `HOST_SEEKING` es a la vez "tengo hambre", "me toca buscar" y "puedo ser picada de muerte por inanición"; el temporizador compartido hace que una hembra que ovipone reinicie su reloj de inanición a 0 (por `pool_search_`).
6. La puesta y la picadura del mismo día ya pueden encadenarse: `pool_search_` corre antes que la cascada (~373 y ~380), de modo que una hembra que pone queda en `HOST_SEEKING` y vuela esa tarde. El orden "charca primero, hospedador después" es una convención del bucle, no una regla biológica.

### 3.5 Qué habría que tocar para pasar a propiedades continuas (mapa honesto)

| Archivo | Cambio | Tamaño |
|---|---|---|
| `include/mal_abm_fast/gonotrophic_cycle.hpp` | El enum pasa a ser sólo etiquetas; `advance_gonotrophic_one_day` desaparece; aparece `derive_phase(props)` y `host_propensity(props)` (funciones puras) | reescritura (184 líneas) |
| `include/mal_abm_fast/mosquito_state.hpp` | quita `gonotrophic_state`, `gonotrophic_timer`, `feeding_success`; añade `blood_ul`, `clock_h` | pequeño |
| `src/mosquito_submodel.cpp` | Quitar el bucle de avance de estados (~336–377); `cascade_feeding_pass` (filtro y adelgazamiento, meal volume y reloj); `pool_search_` (condición por etiqueta `GRAVID`, reset de propiedades, lote); `adult_dispersal` (condición por etiqueta); `push_adult_`, `swap_with_last`, `trim_soa`, `seed_scenario` (los cuatro sitios que crean o mueven adultos) | el cambio grande |
| `src/host_cascade.*` | **Sin cambio** en la variante recomendada (el adelgazamiento ocurre fuera de `fly_phase`) | ninguno |
| `include/mal_abm_fast/config.hpp`, `src/config.cc`, `src/config_dump.cpp`, `config_validation.py`, `habitat/config.py`, YAML, golden | claves (véase §6.9) | medio |
| `src/debug_parquet_writer.cpp`, `src/viz_tx.cpp` | usan la etiqueta derivada; columnas nuevas `blood_ul`, `hours_since_meal`, `g` en `_agents` | pequeño |
| `src/seeding.cpp`, `include/mal_abm_fast/seeding.hpp` | los nombres de estado de los escenarios pasan a ser *presets* de propiedades; claves nuevas opcionales `blood_volume_ul`, `hours_since_meal` | pequeño |
| `src/bite_ledger.hpp`/`BiteEvent` | `meal_ul` y `blood_ul_after` (el Paso 3 ya lo pedía, C.8.1) | pequeño |
| `tests/test_gonotrophic.cpp` (499 líneas, 50 referencias a estados) | se reescribe como pruebas de funciones puras; `test_scenario_seeding.cpp` (12 referencias), `test_transmission.cpp` (4) | medio |
| `tests/scenarios/*.json`, `catalog.yaml`, `harness.py`, `test_scenarios.py` | E03–E06, E11 (criterios), E07, E12 (retirado 2026-12-22), E01/E02 (siembra) | medio |
| `docs/concepts/abm/odd-2010-malariasentinel.tex`, `docs/concepts/generated/`, `tools/gen_concepts_values.py`, `tools/check_no_constants.sh`, `tools/comment_audit_allowlist.txt` | documentación de la etapa (AGENTS.md exige el mismo PR) | medio |

---

## 4. Evidencia

Fuentes con resumen en `papers/anopheles-dynamics/` (leídas en esta sesión; los originales no se reabrieron salvo donde se indica) y las verificadas contra PubMed hoy. Referencias completas en el apéndice A.

### 4.1 Qué respalda "propensión continua, sin barreras duras"

| # | Afirmación | Fuente | Tier | Límite |
|---|---|---|---|---|
| Ev1 | *An. gambiae*, *albimanus* y *freeborni* alimentadas hasta la repleción "mostraron grados variables de búsqueda de hospedador mientras maduraban los huevos"; *Aedes* sí queda inhibido | Klowden y Briegel 1994, *J Med Entomol* | [P] | Laboratorio; resumen leído |
| Ev2 | Hasta 55,4 % de las hembras en reposo con sangre y 72,0 % de las que buscaban hospedador tenían ovarios en estadio IV–V; sólo 60 % pone tras una comida | Beier et al. 1996, *J Med Entomol* | [P] | Resumen; "hasta" = máximo entre sitios |
| Ev3 | "Si está grávida tiende a poner, aunque puede volver a alimentarse igualmente"; la probabilidad de realimentarse es función del tamaño de la comida o del lote previo; energía y mortalidad por hambre opcionales | Wu et al. 2020 (MBITES), *PLoS Comput Biol* | [P] (estructura, no valores) | PDF leído; es un modelo, no una medición |
| Ev4 | Respuesta olfatométrica tras una comida: 0 % a 3 y 24 h; 7 % a 40 h; 27 % a 48 h; 68 % a 72 h (controles 35–67 %); a 72 h 31,2 % de las respondedoras ya había puesto | Takken, van Loon y Adam 2001 | [P] | Laboratorio, una comida, hembras de 5 días, sudor e indol (no CO2); fracción de respondedoras, no probabilidad de picar |
| Ev5 | *An. gambiae* con supresión prolongada de movimiento y sondeo hasta 72 h, mientras otras especies se recuperan antes | Uehara et al. 2026 | [P] | Laboratorio; no mide más allá de 72 h; el propio artículo cita estudios con reanudación antes de 24 h |
| Ev6 | La supresión inmediata se debe a la distensión abdominal; por encima de 2,5 µL cae la tendencia a responder; los mosquitos pequeños tienen umbral menor; las comidas pequeñas permiten alimentación múltiple | Klowden y Lea 1978 | [P] | ***Aedes aegypti***, laboratorio |
| Ev7 | Hasta cinco comidas dentro de un ciclo, a intervalos de 6–24 h; la primera comida inicia una vitelogénesis limitada | Briegel y Hörler 1993 | [P] | Laboratorio, varias especies |
| Ev8 | Hembras nuevas: todas comen la segunda noche tras emerger y sólo son gonotróficamente activas la tercera; 49 % se apareó antes de comer y 51 % comió antes de aparearse; 0/32 desarrolla huevos tras una comida (vírgenes de laboratorio) | Charlwood et al. 2003 | [P] | São Tomé; forma M; vírgenes de laboratorio |
| Ev9 | Pre-grávidas: 21 % en el campo (Tanzania), 92,6 % en vírgenes de laboratorio; el umbral de tamaño para poner con una comida es un ala de 3 mm | Lyimo y Takken 1993 | [P] | Resumen |
| Ev10 | Tras la emergencia, ambos sexos mueren si no se alimentan en la noche 1 (24–36 h, 27 C); esa noche prefieren azúcar sobre olor humano; con azúcar posterior, la hembra responde casi sólo a olor humano; más respuesta al olor humano a final de la noche | Foster y Takken 2004 | [P] | Resumen PubMed; olfatómetro |
| Ev11 | Sólo agua: 1,8 d; con sacarosa al 50 %: 24,3 d (hembras); con sangre diaria sin azúcar: 16,2 d frente a 19,0 d con azúcar; en mesocosmos, supervivencia a 10 d de 51,6 % con azúcar frente a 25,6 % sin ella | Gary y Foster 2004; Straif y Beier 1996; Stone et al. 2009 | [P] | Laboratorio y semicampo; sólo resumen |
| Ev12 | Cinco o más comidas por ciclo no son lo habitual; hembras paras concordantes (una comida por ciclo) en forma M; 11–26 % de los ciclos con más de un hospedador por genotipado | Charlwood 2003; Scott 2006 (11 %, 14 %); Norris 2010 (18,9 %); Das 2017 (23,2 %, 25,7 %) | [P] | Los métodos sólo ven hospedadores **distintos**: es una cota inferior |
| Ev13 | Intervalo de comidas de 2,65 ± 0,17 d entre ciclos, con comidas los días 2 y 4 antes de la primera puesta | Charlwood et al. 2012 | [P, inferido] | Correlaciones cruzadas de una muestra de campo en Ghana; resumen |
| Ev14 | Rendimientos decrecientes de la fecundidad con la carga de sangre | Roitberg y Gordon 2005 | [P] cualitativo | Sólo resumen; sin coeficientes |
| Ev15 | Una comida de *An. gambiae* mide 5,7 ± 1,53 µL (hemoglobinometría, laboratorio, cepa G3, membrana); la cifra "3 µL" de la revisión de 2024 es de síntesis, sin base primaria rastreable | Knöckel et al. 2013; Takken, Charlwood y Lindsay 2024 | [P] | Véase el Apéndice C, C.5.3 |

### 4.2 Modelos existentes con pocos estados o propensiones

| Modelo | Cómo representa la conducta | Fuente | Tier |
|---|---|---|---|
| **MBITES** | Tandas de actividad ("bouts") con estados F, B, R, L, O; la transición depende de características internas del individuo; no hay regla que prohíba alimentarse en un estado; energía, azúcar y apareamiento opcionales; realimentación = Bernoulli con probabilidad función de la comida previa | Wu et al. 2020 | [P] |
| **EMOD (Eckhoff)** | Sin fases: cada paso, una fracción fija `f·Δt` de la cohorte intenta alimentarse (1/f = 2–4 d, tabla 1: 3 d); árbol de decisión (hospedador, interior o exterior, muerte); apareamiento una vez tras emerger; sin azúcar ni edad por defecto | Eckhoff 2011 | [P] |
| **Gu y Novak** | Dos etapas de forrajeo, vuelo aleatorio fuera del rango de percepción y dirigido dentro; el mismo mecanismo para hospedador y para sitio de puesta | Gu y Novak 2009 | [P] |
| Greenwood 2014; Depinay 2004; Arifin 2014 | ABM y modelos con ciclo gonotrófico por estados | resúmenes en el repositorio | [P] (no re-leídos hoy) |
| SkeeterBuster (Magori), MIMOSA (Lutambi), OpenMalaria (Smith, Chitnis), Hancock y Godfray, Garrett-Jones, Ermert | **no consultados**; no se afirma nada sobre su contenido | — | [no verificado] |

Nota: no pude localizar en PubMed ni en la web un artículo de Lutambi llamado MIMOSA de 2013; el Lutambi de PLoS ONE 2014 es otro trabajo (intervenciones agrupadas). La cita de la lista de la tarea queda sin verificar.

### 4.3 Qué NO hay

* **Probabilidad de picar de una hembra con sangre suficiente cuando tiene un hospedador a mano, en campo.** No se mide. Sólo hay evidencia indirecta: Ev1, Ev2, Ev3. Takken 2001 mide cero en el laboratorio durante 24 h, que apoya un suelo bajo o nulo en el primer día.
* **Una función de saciedad para *Anopheles*.** El único umbral cuantificado (2,5 µL) es de *Aedes*, con una caída "brusca" por encima; para *An. gambiae* sólo hay que la supresión es de al menos 40 h.
* **Efecto del apareamiento sobre la búsqueda de hospedador en *Anopheles*.** El único dato (Ev8) dice que comer y aparearse son independientes en orden, no que la propensión sea igual. Para *Aedes* hay literatura de Klowden sobre este punto; **no la he leído** y no se cita como evidencia.
* **Efecto de la edad, de las reservas de azúcar y del número de ciclos sobre la propensión y la supervivencia.** El plan madre A15 ya lo anotó: no hay medición publicada.
* **Valor de `g_min`, `r_start`, `r_end` en campo.** Los dos últimos salen de un olfatómetro de laboratorio con una comida.
* **La probabilidad por noche de comer de una hembra con huevos maduros**, que es lo que el Beier 1996 casi mide: se informa la fracción de las que buscan, no la tasa.

### 4.4 Análisis crítico del estudio del autor ("Fisiología de la sangre en hembras Anopheles_ valores recomendados…")

No se asumen sus conclusiones. Lo ya contrastado en el Apéndice C, C.13.1, se mantiene (la cifra de 3 µL no tiene base primaria; Knöckel confirma 5,7 µL; 2,65 d es un intervalo inferido; los 68 % de Takken son 68 %, no 67 %). Observaciones nuevas para este documento:

1. **Su recomendación central sobre la ventana refractaria** ("suban a ≈ 1,7 días… la reanudación debe completarse hacia las 72 h") toma el olfatómetro de laboratorio como compuerta de campo. Klowden y Briegel 1994 y Beier 1996 la contradicen en parte; el estudio no los usa. Es una razón para el suelo de propensión, no para una compuerta de 40 h.
2. **Los umbrales A y B ("objetivo" de volumen) son umbrales de ciclo, no de búsqueda.** Sirven para decidir cuándo madura un lote; el estudio los usa también para cerrar la búsqueda. Este documento los separa: el objetivo gradúa la saciedad (continuo) y marca la madurez (umbral blando por tiempo).
3. **"Una comida por ciclo en paras" (concordancia)** es compatible con la tabla del estudio, pero Beier 1996 da 60 % de puesta tras una comida y discordancia común; el estudio no lo contrasta.
4. **Sus valores por especie** (techos de lote 180/160/185/90, sonda por especie) no tienen fuente primaria verificada; ya se descartaron en el Paso 3. Siguen descartados.

---

## 5. Alternativas de diseño

Tres diseños, de menor a mayor riqueza, más la opción 0 (no hacer nada) como referencia. Principio rector: simplicidad y eficiencia en CPU y RAM.

### Diseño 0. Mantener la máquina de fases y no tocar la conducta

El Paso 3 tal como está (Apéndice C). Barrera dura intacta. **No** responde al autor; se lista sólo como línea base.

### Diseño A. "Fases blandas": se conserva la máquina, se abre la cascada a todos los estados con un multiplicador por estado

* La cascada admite todas las hembras vivas; un adelgazamiento Bernoulli con probabilidad `g[estado]` ∈ [g_min, 1] (una tabla de seis valores) decide si vuelan esa fase. El avance de estados y las duraciones quedan igual.
* **Coste de código:** el menor (~40 líneas en `cascade_feeding_pass`, 6 claves). Tests de estados casi intactos.
* **Coste de RAM:** 0 B nuevos.
* **Beneficio:** elimina la barrera dura de la picadura con un cambio mínimo.
* **Contra:** no cumple lo que pidió el autor: sigue habiendo 11 estados exclusivos y cada uno tiene su propia constante de propensión ("cada estado es un mundo"). El intervalo de 5 días, `MATE_SEEKING`, la inanición ligada a un estado y la migración sólo de grávidas siguen. Saltos discretos en `g`.

### Diseño B (RECOMENDADO). Dos propiedades continuas, etiquetas derivadas y un único mecanismo de propensión

* Propiedades: `blood_ul` y `clock_h` (más las existentes `gonotrophic_cycles` y `stage_age`).
* Etiquetas: función pura. Propensión: `g(blood_ul, clock_h, gonotrophic_cycles, stage_age)`.
* La máquina de estados y su avance diario desaparecen. La oviposición, la migración eólica y la inanición se gobiernan por las propiedades.
* **Coste de código:** alto una vez (reescritura de `gonotrophic_cycle.hpp`, el bucle de estados, pruebas), pero **menos claves y menos ramas** que la máquina más el Paso 3.
* **Coste de RAM:** +4 B por mosquito neto (59 B frente a 55 B).
* **Beneficio:** cumple el pedido; la cascada se abre a todas las hembras con una sola fórmula; el intervalo entre comidas, la multipicadura, el reintento y el "más picaduras sin sitio de puesta" **emergen** de dos constantes; el Paso 3 pierde su máquina pero conserva sus constantes.
* **Contra:** reescribe tests y escenarios; el ciclo gonotrófico deja de ser un reloj determinista y su duración depende de `l` (la probabilidad diaria de aterrizar de una hembra con plena propensión, hoy 0,3–0,4 [EP]); más difícil de depurar a ojo (hay que leer `blood_ul` y `g`).

### Diseño C. B más reservas de energía, azúcar, edad y apareamiento como propiedades

* Añade `energy` (reserva de azúcar y sangre, con consumo por vuelo), el bit `mated` con `nights_unmated`, edad con senescencia, y tamaño corporal (ala) que escala umbral y reservas (Lyimo y Takken 1993, Takken 1998, Foster y Takken 2004, Stone 2009, Gary 2004/2006).
* **Coste de RAM:** +10 B o más; una docena de constantes [EP].
* **Beneficio:** representa la estación seca, la mortalidad por hambre real y el apareamiento limitante; cubre lo que el Paso 6 y el Paso 8 quieren.
* **Contra:** la mayor parte no tiene datos (§4.3). El autor ya difirió el Paso 6 por "demasiada especificidad". **No se recomienda ahora.** B está construido para que C se añada propiedad a propiedad sin reescribir B.

### Tabla comparativa

| | 0 | A | **B** | C |
|---|---|---|---|---|
| Barrera dura de la picadura | sí | no | no | no |
| Estados exclusivos | 11 | 11 | 0 guardados (etiquetas) | 0 guardados |
| Bytes por mosquito (hoy 55) | 55 | 55 | 59 | ≥ 65 |
| Claves nuevas | 0 | ~6 | 6 | ≥ 15 |
| Claves que se retiran | 0 | 0 | 6 | 6 |
| Sorteos nuevos por hembra y fase | 0 | 1 (cuando g < 1) | 1 (cuando g < 1) | 1–2 |
| Cambio de `host_cascade.*` | no | no | no | posible (energía) |
| Datos que lo sostienen | — | pocos | los del Paso 3 + Ev1–Ev4 | muchos [EP] |
| Esfuerzo | 0 | pequeño | medio-grande | grande |

---

## 6. Diseño recomendado (B) en detalle

### 6.1 Propiedades que se mantienen, añaden y eliminan

| Propiedad | Tipo | Estado | Notas |
|---|---|---|---|
| `blood_ul` | `float` (4 B) | **nueva** | Sangre acumulada desde la última puesta, en µL de sangre completa equivalente. 0 tras poner o abandonar el lote |
| `clock_h` | `int32` (4 B) | **nueva** | Hora absoluta de simulación de la última **ingesta o puesta**. Una sola variable sirve de reloj de inanición y de reloj postprandial: tras poner, `blood_ul` = 0 y la rampa no interviene (§6.3), así que reiniciarlo en la puesta reproduce el comportamiento actual de la inanición (`pool_search_` pone el temporizador a 0). Se puede reducir a `int16` guardando "horas desde" con saturación, a costa de una escritura diaria |
| `gonotrophic_cycles` | `int16` (existe) | se conserva | Paridad: elige el objetivo (`first_cycle_target_ul` si 0) y la maduración. Es el reloj maestro del plan madre (§7, decisión E = d) |
| `stage_age` | `int16` (existe, hoy muerto) | se **activa** | Se incrementa cada día. Sólo se usa para la regla "primera noche" y como diagnóstico (D-4) |
| `days_searched`, `target_pool_id`, `walk_heading`, `has_heading`, `cascade_stage`, `pos_x/y`, `vector_state` | existentes | sin cambio | La búsqueda de charca y la cascada no cambian |
| `gonotrophic_state` | `uint8` | **se elimina** | Pasa a etiqueta derivada |
| `gonotrophic_timer` | `int16` | **se elimina** | Lo sustituye `clock_h` |
| `feeding_success` | `uint8` | **se elimina** | Indicador de "comió hoy": se deriva de `BiteEvent` del día; el ledger ya lo guarda |
| `mated` (bit) | | **Paso 8** | No se crea ahora. Mientras tanto "apareada" es verdadero para toda hembra (el motor ya lo asume) |
| energía/azúcar, edad con senescencia, tamaño | | **diseño C**, no ahora | §5 |

### 6.2 Etiquetas derivadas (función pura, usada por Parquet, GIF, escenarios y filtros de migración y de puesta)

Con `V = blood_ul`, `Δ = horas desde clock_h`, `V* = objetivo(cycles)` (2,5 µL; 5,0 µL si cycles = 0), `M = maduración(cycles)` en horas (48 h; 96 h si cycles = 0, las claves existentes `cycle_duration_days` y `first_cycle_days` pasan a ser horas de maduración **desde la última ingesta**):

```
TENERAL        si stage_age < teneral_days y V = 0
HOST_SEEKING   si V = 0                          (con hambre, o recién puesto)
PARTIAL_MEAL   si 0 < V < V*
BLOOD_FED      si V >= V* y Δ < 24 h             (distendida, sin maduración)
EGG_MATURING   si V >= V* y 24 h <= Δ < M
GRAVID         si V >= V* y Δ >= M               (lote maduro; busca charca)
MATE_SEEKING   (Paso 8) si no apareada; etiqueta paralela, no excluyente
```

Las etiquetas **desaparecen** del estado, pero se mantienen sus nombres para que el Parquet, el GIF y los escenarios sigan funcionando. Las que no tienen ningún camino hoy (`HOST_APPROACH`, `PROBING`, `OVIPOSITING`, `RESTING`) se retiran. Se sustituye `RESTING` por `EGG_MATURING` (hoy `RESTING` dura un avance). Orden de evaluación: de arriba abajo. **Efecto buscado:** una hembra con 1 µL (0 < V < V*) ya no es "HOST_SEEKING con una comida a medias que no existe": es `PARTIAL_MEAL`, y su `g` es alto.

### 6.3 Un único mecanismo de propensión

Una función `g ∈ [g_min, 1]`, calculada por hembra y fase:

```
inh = 1                                         si stage_age < teneral_days    (primera noche)
inh = s · (1 − r)                               en otro caso
s   = min(1, blood_ul / V*)                     saciedad (Klowden y Lea 1978, Ev6)
r   = clamp((Δ − r_start) / (r_end − r_start), 0, 1)     recuperación (Takken 2001, Ev4)
g   = g_min + (1 − g_min) · (1 − inh)
```

* **Hambrienta (V = 0): g = 1**, exactamente la conducta actual. **Repleta de recién (V >= V*, Δ < 24 h): g = g_min.** **Entre 24 y 72 h:** sube linealmente. **Con comida parcial:** g es alto (alimentación múltiple, Ev7, Ev12).
* **Constantes mínimas:** `g_min` = 0,05 [EP], `r_start` = 24 h [P, laboratorio], `r_end` = 72 h [P, laboratorio], `teneral_days` = 1 [P, Charlwood 2003 Ev8; la hembra de primera noche prefiere azúcar, Ev10].
* **Por qué una rampa lineal.** Takken 2001 da cuatro puntos (0, 7, 27, 68 % de respuesta a 24, 40, 48, 72 h) relativos a controles de 35–67 %; la rampa lineal entre 24 y 72 h pasa por 0, 33, 50, 100 % relativos: sobreestima a 40 h (33 % frente a 10–20 % relativo a los controles, calculado con 7 % sobre 35–67 %) y queda dentro del rango a 48 h (50 % frente a 40–77 %), dentro de la incertidumbre de un olfatómetro de una comida. **No se invierte la curva de cuatro puntos del Paso 3** (dos claves con listas y una interpolación inversa): dos escalares dan lo mismo con la información que hay. Si el autor prefiere la curva, la forma `r(Δ)` se sustituye sin tocar el resto (D-3).
* **No hay un segundo mecanismo.** La edad y el apareamiento **no** se suman a `g` salvo el término de primera noche (una comparación). El cierre por oviposición no necesita regla: al poner, `blood_ul` = 0, `s` = 0 y `g` = 1.
* **Forma de la saciedad.** `s = min(1, V/V*)` es la forma más simple; la de *Aedes* es un escalón brusco en 2,5 µL. **No hay dato de la forma en *Anopheles*** (§4.3). El test E04 (§7.6) la acota.

### 6.4 Cómo se decide la picadura oportunista (encaja con la cascada y con la calibración de picaduras)

**Mecanismo recomendado: adelgazamiento Bernoulli por fase.** En `fly` (el paso paralelo de `cascade_feeding_pass`), antes de volar la fase `p`: si `g < 1`, se saca `u` de un flujo propio y se vuela esa fase sólo si `u < g`. Si `g >= 1` **no se saca nada**. Si vuela, lo hace con el presupuesto completo, la misma cascada, el mismo aterrizaje.

* **Qué significa:** la probabilidad de picar a una presa cercana en esa fase es `g × (probabilidad de contacto de una hembra con plena propensión)`. Es exactamente la "probabilidad de picar si encuentra un hospedador a mano" que pidió el autor: baja si está repleta, alta si tiene hambre, nunca cero.
* **Determinismo:** `stream_of(si, 7)` ya existe (código de la tirada de clase de hospedero, que la calibración de picaduras mueve al aterrizaje); el adelgazamiento usa un código nuevo (p. ej. 11) más el índice de fase, derivado de (`uid`, día, fase). El sorteo sólo ocurre si `g < 1`: **el prefijo de cada corrida hasta la primera comida es idéntico al actual** (misma siembra, mismos flujos) y la regresión de E00, E01, E02, E03, E08, E09, E10, E18 y E19 hasta la primera picadura se comprueba bit a bit.
* **Reparto fase a fase:** `g` se calcula al principio de cada fase con la hora media de la fase. Tras una comida el vuelo no se detiene el día entero: la fase siguiente evalúa su nuevo `g`. Esto da la multipicadura nocturna del Paso 3 (D-3.1) sin una segunda pasada.
* **Coste en paralelo:** el volumen de la comida (`v`, flujo código 8) y el nuevo `blood_ul` se calculan **dentro de `fly`** con una copia local de las dos propiedades, de modo que `g` de la fase siguiente no espere a la pasada serie; la pasada serie (`apply`) sólo aplica ledger, transmisión y escritura final, como hoy. Los cálculos de `fly` no leen nada de otras hembras.
* **Calibración de picaduras:** sin cambio de interfaz. La tirada humano/no humano sigue en el aterrizaje; el modelo de robo de comida (`blood_ul += v`) es el mismo para ambas ramas.
* **Alternativa descartada: escalar el presupuesto de vuelo (`g × 0,4856 h`).** Es más barata (sin sorteo), pero convierte `g` en un **radio de alcance**, no en una probabilidad: con `g_min` = 0,05 la hembra recorre 29,5 m al día (7,5 m en EVENING, 14,2 m en NIGHT, 7,8 m en DAWN) y, si hay una presa dentro, **pica con probabilidad ≈ 1** (basta con 3 s de presupuesto para el *gate* de aterrizaje: `g ≥ 0,007`). Eso contradice el 0 % de Takken 2001 en el primer día y no es una propensión. Si el autor prefiere esta variante, se documenta como D-2 opción (b).

### 6.5 Oviposición y apareamiento sin estados

* **Oviposición.** Cada día, para toda hembra con la etiqueta `GRAVID` (`V >= V*` y `Δ >= M`), `pool_search_` hace lo que hace hoy: una tirada entre las charcas visibles y la opción "ninguna" (`none_weight`, ya blanda), o un paso de exploración, y `timeout_days` = 7 abandona el lote. La condición pasa de "estado == `OVIPOSITION_SEEKING`" a la etiqueta. Se eliminan `GRAVID` → `OVIPOSITION_SEEKING`. Al poner o abandonar: `blood_ul` = 0, `clock_h` = hoy, `days_searched` = 0, `gonotrophic_cycles` no cambia por el abandono (como en el Paso 3). Lote: `min(egg_batch_max, round(blood_ul × eggs_per_ul))` (Apéndice C, C.5.9).
* **No hay "umbral duro" de huevos:** `GRAVID` es la etiqueta de `V >= V*` y `Δ >= M`; una hembra con mucha sangre acumulada pone el mismo día que una con la justa. La propensión de poner ya es blanda gracias a `none_weight`. **Estado del `timeout` de 7 días:** queda como barrera dura [A]; no hay medición (Yaro 2012 describe retención de huevos maduros en seca, Paso 6).
* **Apareamiento.** Hoy es una espera de un día sin estado (§3.4). Con B se **quita** la espera (la hembra de primera noche se rige por `teneral_days`) y no se crea `mated` hasta el Paso 8. Cuando exista: bit `mated`; la etiqueta `MATE_SEEKING` = no apareada; **no modula `g`** (Charlwood 2003, Ev8, apoya que comer y aparearse son independientes en orden; **no hay dato de la propensión**); una hembra no apareada pone un lote de 0 huevos viables [EP: Eckhoff 2011 lo asume con "esterilizada" y no hay dato de vírgenes en *Anopheles*]. El efecto de la edad sobre el apareamiento queda en el Paso 8.
* **Migración eólica.** La condición "GRAVID u OVIPOSITION_SEEKING" pasa a ser la etiqueta `GRAVID`. Sigue siendo un filtro por estado derivado (D-7: ¿se mantiene? Es una restricción biológica sin datos, igual de [EP] que antes).

### 6.6 Mortalidad y inanición

* **Mortalidad térmica:** sin cambio (`adult_mortality`). B no la toca (no hay dato de efecto de la sangre, la edad ni el ciclo sobre la supervivencia, A15).
* **Inanición:** `Δ >= starvation_days × 24 h` mata, **para todas las hembras**, sea cual sea la etiqueta. Con `clock_h` reiniciado en la puesta, una hembra con ciclo normal nunca llega (5–7 d). Cambio respecto de hoy: hoy sólo cuenta en `HOST_SEEKING`; el mismo número (7 d) corre ahora **desde la última ingesta o puesta**. Una hembra que come, madura y pone en 3–4 d tiene 3–4 d de margen. Es una decisión [EP] (D-5). Evidencia: hembra recién emergida sin comer muere en 24–36 h (Foster y Takken 2004), 1,8 d sólo con agua (Gary 2004), y con sangre diaria 16–19 d (Straif y Beier 1996): **7 d ya es un compromiso sin respaldo directo**; el modelo no tiene azúcar.
* **Sobrealimentación:** MBITES la deja opcional. No se modela (Ev3).

### 6.7 Coste de CPU y RAM, ramas y determinismo

* **Bytes por mosquito (`MosquitoSoA`, hoy 55 B contando los 21 vectores)**: se quitan `gonotrophic_state` (1), `gonotrophic_timer` (2), `feeding_success` (1); se añaden `blood_ul` (4) y `clock_h` (4): **59 B (+4 B, +7 %)**. Con `clock_h` como `int16` y `blood_ul` en unidades de 0,05 µL como `uint8`: 55 − 4 + 3 = 54 B (menos que hoy), a costa de una escritura diaria. 100 M de hembras = +400 MB si se usan `float`/`int32`. Frente al Paso 3 (+10 B con la máquina), B es 6 B más barato por mosquito.
* **Ramas por paso:** desaparece el `switch` de 11 casos del avance diario (todas las hembras, cada día) y el `if` de `HOST_SEEKING` en el filtro de `batch`. Aparece, por hembra y fase de vuelo (3 fases con peso > 0), `g` = 4 `min`/`clamp` y un sorteo **sólo si `g < 1`**. Aparece también la etiqueta `GRAVID` en `pool_search_` y la migración (2 comparaciones).
* **CPU de la cascada:** hoy sólo las hembras `HOST_SEEKING` (≈ 40 % de las hembras por la espera hasta el aterrizaje: `l` ≈ 0,3–0,4 [EP]) vuelan. Con B, toda hembra entra en `fly` cada fase, y vuela con probabilidad `g`: el coste esperado es `Σ g`, comparable al actual, pero **la cola de hembras con `g` bajo cuesta un sorteo cada una**. Estimación [EP]: el coste de `fly` por día crece ≤ 1,5 veces, no un orden de magnitud. **Hay que medirlo** (Paso B0, §9). La pasada de `batch` sigue en paralelo.
* **Determinismo:** `stream_of(si, p)` se conserva; el adelgazamiento y el volumen salen de flujos de la hembra (`uid`, día, fase, código), **no del `rng_` compartido**, así la secuencia de transmisión de los escenarios sin cambios se conserva. Reproducibilidad con 1 y N hilos: prueba nueva.

### 6.8 Qué se conserva del Paso 3

| Elemento del Paso 3 | Destino en B |
|---|---|
| Constantes: `blood_meal_target_ul` 2,5; `first_cycle_target_ul` 5,0; `blood_meal_size_ul` 3,0 (mediana); `blood_meal_size_sigma_log` 0,30; `meal_size_min_ul` 0,3; `eggs_per_ul` 36; `egg_batch_max` 180 | **Se conservan** tal cual (siguen siendo [EP derivado] salvo los de laboratorio citados). Cambia su **uso**: el objetivo gradúa la saciedad y marca la madurez |
| Curva de reapertura con listas (`postprandial_reopen_h/p`) | **Se simplifica** a `r_start`/`r_end` (24/72 h) |
| Volumen lognormal por comida, lote ∝ volumen con techo, retirada de `draw_egg_batch` y de `egg_batch_n/min/mean`, `oviposition.seed_batch_eggs` (P-h) | **Se conservan** |
| `days_unfed` con inanición propia (D-3.5) | **Se conserva como `clock_h`** (más simple: una variable) |
| Segunda ronda de vuelo con flujos por ronda (`código + 16·ronda`, R-7) | **Se descarta**: el bucle por fase la hace innecesaria |
| Renumerado del enum, `HOST_APPROACH`/`PROBING` reservados, `ARRESTED` | **Se descartan** (el enum ya no se guarda) |
| `reopen_after_min`, `probing_success_rate` (D-3.9) | **Se descartan** |
| Escenarios E03–E06, E11 con criterios de la literatura (Scott/Norris/Das, Charlwood 2003, Nkahe/Yaro, Takken) | **Se conservan los criterios** y se rediseñan las pruebas (§7.6) |
| Hallazgo P-l (intervalo de 5 d) | **Se resuelve por construcción** (§6.10) |

### 6.9 Configuración (claves nuevas, retiradas y cambios de significado)

| Clave | Ubicación | Acción | Valor | Tier |
|---|---|---|---|---|
| `host_propensity_floor` (g_min) | `gonotrophic:` | **nueva** | 0,05 | [EP] |
| `postprandial_start_h` | `gonotrophic:` | **nueva** | 24 | [P] laboratorio |
| `postprandial_end_h` | `gonotrophic:` | **nueva** | 72 | [P] laboratorio |
| `teneral_days` | `gonotrophic:` | **nueva** | 1 | [P] |
| `blood_meal_size_sigma_log` | fila de especie | **nueva** | 0,30 | [EP], σ de laboratorio 27 % CV (Knöckel 2013) |
| `blood_meal_target_ul`, `first_cycle_target_ul`, `blood_meal_size_ul`, `meal_size_min_ul`, `eggs_per_ul`, `egg_batch_max` | fila / `gonotrophic:` | valor (Paso 3) | 2,5; 5,0; 3,0; 0,3; 36; 180 | [EP] |
| `cycle_duration_days` (2,0), `first_cycle_days` (4,0) | `gonotrophic:` | **cambia el significado**: maduración desde la última ingesta, en días | sin cambio | [A] |
| `host_seeking.starvation_days` | `host_seeking:` | **cambia el significado**: desde la última ingesta o puesta | 7 | [EP] |
| `blood_meal_refractory_days`, `resting_duration_days`, `feeding_success_rate`, `egg_batch_n/min/mean` | varias | **se retiran** | — | sin lector o sustituidas |
| `oviposition.seed_batch_eggs` | `oviposition:` | **nueva** (P-h) | 120 | [A] |

Claves nuevas: 6 (frente a ≥ 9 del Paso 3). Claves retiradas: 6. Las seis superficies (§3.3) y el golden, la versión del esquema (`version: 4 → 5`) y el CHANGELOG, como en el Apéndice C, C.6.

### 6.10 Qué pasa con el ciclo y con la multipicadura (emergen, no se programan)

Con los valores de §6.9: una comida de mediana 3,0 µL llega a `V*` el 72,8 % de las veces (cálculo directo, concuerda con el Paso 3); con 27,2 % la hembra queda en `PARTIAL_MEAL` con `g` ≈ 0,4–0,5 y vuelve a comer en horas o pocos días (Briegel y Hörler 1993, Ev7); en el primer ciclo hacen falta dos comidas el 83,1 % de las veces. La hembra con `V >= V*` queda a `g_min` 24 h y se recupera entre 24 y 72 h, de modo que **el intervalo entre comidas ya no es de 5 días por construcción**.

Para ver el orden de magnitud sin tocar el motor se hizo una simulación de juguete (Apéndice B, [EP], no es el motor): una hembra sola, 3 fases por noche, aterrizaje con probabilidad `g × (1 − (1 − l)^w)`, maduración de 48 h (96 h el primer ciclo), puesta con probabilidad 0,6 por día una vez madura, mortalidad 13 % diaria sin efecto sobre la medida de intervalos:

| `l` (prob. diaria de aterrizar con plena propensión) | `g_min` | `r_end` | Intervalo entre comidas (media, mediana) | Comidas por ciclo (paras) | Ciclos con más de una comida | Picaduras de hembras con huevos madurando o maduros |
|---|---|---|---|---|---|---|
| 0,35 | 0,05 | 72 h | 3,2 d; 3,0 d | 1,73 | 50 % | 29 % |
| 0,35 | 0,05 | 120 h | 3,6 d; 3,2 d | 1,52 | 38 % | 19 % |
| 0,70 | 0,05 | 72 h | 2,2 d; 2,0 d | 2,50 | 59 % | 55 % |
| 0,70 | 0,00 | 72 h | 2,4 d; 2,2 d | 1,95 | 47 % | 55 % |

Lectura honesta: (1) el intervalo cae en el rango de 2,65 ± 0,17 d (Charlwood 2012 [P, inferido]) si `l` está entre 0,35 y 0,70; (2) **la fracción de ciclos con más de una comida sale mayor que la banda 11–26 %** (Ev12): una parte es de la propia regla (27 % de comidas parciales) y otra de la recuperación a las 72 h; **Ev12 es una cota inferior** (sólo cuenta hospedadores distintos), así que la comparación no discrimina entre diseños (§7.6); (3) todo depende de `l`, que en el motor es [EP]; (4) la simulación de juguete **no sustituye** la medición con el motor: los pasos B0 y B8 (§9) la repiten con la cascada real.

---

## 7. Impacto sobre los demás planes y los escenarios

### 7.1 Paso 3 (Apéndice C)

Queda aplazado y este diseño lo sustituye; su contenido útil está integrado en el Apéndice C. Se aprovechan las constantes, la regla de volumen, el lote con techo, la retirada de claves térmicas del lote (D-3.3 a, ya recomendada), el reloj de inanición propio (ahora `clock_h`) y la literatura. Se descartan lo listado en §6.8. Los criterios de E03–E06 y E11 se reescriben (§7.6). **Conflicto de fondo:** el Paso 3 asume que `HOST_SEEKING` es la compuerta de la cascada; ese supuesto desaparece. No se puede fusionar el Paso 3 y B: son alternativas.

### 7.2 Calibración de picaduras (`individualization-calibracion-picaduras.md`)

Compatible. Ese plan mueve la tirada humano/no humano al aterrizaje y quita la rama `f.animal` y el `return` temprano de `fly` (~735–741 y ~776–807); B se apoya en ese plan: con la rama animal fuera, `fly` ya no sale antes de volar y es el sitio natural del adelgazamiento. **Orden recomendado: calibración de picaduras primero**, luego B. Puntos a vigilar: (1) la concentración `s` del 2d y del robo con D1-B; B no la cambia sola, pero la realimentación en una misma noche puede aumentar picaduras a las mismas personas (un efecto que E28 debe medir); (2) la decisión del robo "por picadura o por comida" (pregunta 4 de ese plan) se resuelve con B por **comida** (cada aterrizaje es una comida con volumen); (3) el plan no añade claves, B las añade en el mismo esquema `version: 5`: coordinar la versión.

### 7.3 Paso 2d (`individualization-paso-2d.md`)

Sin conflicto de interfaz: el 2d mueve a las **personas** y no toca la hembra, salvo que su fase 2 reestructura el bucle de vuelo (`fly`) en fase-mayor. Con D-8 A del 2d no hay «segundo índice de bins de salida»: hay **un único índice reconstruido en cada fase** (medido: 0,025 s por fase en Accra). Si este plan se retomara, tendría que integrarse sobre ese bucle. Medir la concentración `s` con ambos.

### 7.4 Charcas (`poblacion-y-charcas.md`, `criaderos-subcelda-10m.md`)

La interfaz con el motor es `pool_search_` ⇄ `gravid_search_day(state, walk, eggs, ...)`. B sólo cambia **quién llama** (la etiqueta `GRAVID`) y **de dónde sale `eggs`** (`blood_ul × eggs_per_ul` con techo, en lugar de `draw_egg_batch`). El plan de criaderos en subceldas de 10 m reescribe el índice y la elección de la charca, no la condición de entrada ni el lote. **No hay conflicto.** Atención: el plan de charcas medía "lotes por hembra y día" (F7) con la máquina de 5 días; con B ese número cambia (§6.10), de modo que su calibración de población debe repetirse tras B. El plan de charcas ya señala el sesgo de la búsqueda ciega al área (F8), ortogonal.

### 7.5 Paso 6 y Paso 8

* **Paso 6 (diferido):** `ARRESTED` desaparece del Paso 3; B no lo necesita. Si se retoma, el arresto es una propiedad (`ovarian_arrest`, 1 bit) que impide `GRAVID` y no toca `g`. Sin cambios de B.
* **Paso 8 (machos y enjambres):** `mated` y `nights_unmated` entran como propiedades; la etiqueta `MATE_SEEKING` se activa. No modifican `g`.

### 7.6 Escenarios E00–E26 y criterios de aceptación

Las siembras con nombre de estado (`HOST_SEEKING`, `TENERAL`, `BLOOD_FED`, `RESTING`, `GRAVID`, `gravid`, `host_seeking`) pasan a ser **presets** de las dos propiedades: `HOST_SEEKING` = (V = 0, Δ grande, edad ≥ 1 d); `TENERAL` = edad 0; `BLOOD_FED`/`RESTING` = (V = V*, Δ = 0 / 24 h); `GRAVID` = (V = V*, Δ = M). Se añaden claves opcionales `blood_volume_ul` y `hours_since_meal`.

| Escenario | Estado en el JSON | Efecto de B | Qué hay que hacer |
|---|---|---|---|
| E00 | `HOST_SEEKING` | Un día; etiqueta derivada `HOST_SEEKING`, posición igual | Ninguno; la prueba de `state == "HOST_SEEKING"` sigue pasando por la etiqueta |
| E01, E02 | `HOST_SEEKING` | Hembra con hambre: g = 1; el prefijo hasta la primera picadura es idéntico. Inanición a 7 d desde la siembra (= `clock_h`) | Verificar identidad bit a bit hasta la primera picadura; después de ella el comportamiento cambia (g_min) |
| E03 (multipicadura) | `HOST_SEEKING` | Ahora **emerge**; su criterio mecánico (5 comidas de 1,0 µL hasta `V* = 5,0`) sale de la regla de volumen | Reescribir (véase abajo) |
| E04 (una comida no arranca el ciclo) | `HOST_SEEKING` | Etiqueta `PARTIAL_MEAL` tras una comida < V*; **Charlwood 2003** como puerta | Reescribir (véase abajo) |
| E05 (lote ∝ sangre) | `HOST_SEEKING` | Igual que el Apéndice C, C.9.3; lote = min(180, round(36 V)) | Mantener criterio; sembrar V |
| E06 (primer ciclo, 2 comidas) | `TENERAL` | Preset edad 0; con `teneral_days` = 1 la primera noche es g_min | Reescribir con la regla de primera noche |
| E07 (charca antes que hospedador) | `HOST_SEEKING` | Una hembra con hambre no pone: la prueba B (oviposición) requería sembrar `gravid`; con B se siembra V = V*, Δ = M | Cambiar la siembra, mantener la afirmación |
| E08–E10, E18, E19 | `HOST_SEEKING` | Sin cambio hasta la primera picadura | Verificar identidad del prefijo |
| E11 (ventana postprandial) | `HOST_SEEKING` | **Cambia de naturaleza**: ya no es un `gate` de "12 h" sino la **rampa** r(Δ) | Reescribir (véase abajo) |
| E12 (retirado 2026-12-22) (arresto en seca) | `HOST_SEEKING` | Diferido (Paso 6) | Sin cambio |
| E13–E17 (machos y enjambres) | `HOST_SEEKING` | Paso 8 | Presets; sin otro efecto |
| E20–E22, E24 | sin hembras de estado | — | Ninguno |
| E25, E26 | `gravid` | Preset `V = V*, Δ = M` | Ninguno |
| E27 (2d), E28 (calibración) | pendientes | E28 mide el robo por aterrizaje; con B se mide por comida | Coordinar |

**Pruebas nuevas tipo "compuerta de literatura"** (cada una con su cálculo a mano antes de implementar, como en el Paso 3):

1. **E04 (Charlwood 2003, 0/32 con una comida).** N = 200 hembras sembradas con V = 0, cycles = 0, edad ≥ 1 d; la fracción cuya **primera** comida deja `V >= V*(5,0)` es ≤ 8,9 % (cota unilateral al 95 % de 0/32). Con σ_log = 0,30: P(una comida ≥ 5,0 µL) = 4,4 %; esperado 8,9 ± 2,9 de 200; P(≥ 18) ≈ 0,1 % [EP, MC y analítico]. **Compuerta.**
2. **Rampa de Takken (E11 nuevo).** Hembra con V = V* en Δ = 0; se mide `g` por la fórmula (prueba unitaria de función pura: g(0 h) = g_min; g(24 h) = g_min; g(72 h) = 1; g(48 h) = g_min + (1 − g_min)·0,5) y, en un escenario, la fracción de hembras que vuelan en cada fase a 24, 48 y 72 h con ±3σ. **Compuerta** de la fórmula; **informe** de la comparación con 7/27/68 %, porque son fracciones de respondedoras de laboratorio.
3. **Oportunista "a mano" (nuevo, E29).** Hembra con V = V* y Δ = 0 con una persona a 5 m, 200 réplicas por fase NIGHT: la fracción que pica = `g_min × p_contacto(5 m)`. **Compuerta** de la proporción esperada con binomial; **informe**: no hay dato de campo.
4. **Multipicadura (E03).** Fracción de ciclos de paras con más de una comida: **informe**, comparando con 11–26 % (Scott, Norris, Das); no `gate`, por los tres motivos de §6.10.
5. **Intervalo entre comidas (nuevo).** Mediana entre 2,0 y 3,5 d: **informe**, vs Charlwood 2012 (2,65 ± 0,17 d, inferido).
6. **Picaduras de hembras con huevos (nuevo).** Fracción de picaduras por hembras con etiqueta `EGG_MATURING` o `GRAVID`: **informe** frente a Beier 1996 (hasta 55–72 %, máximo entre sitios) y Takken 2001.
7. **Identidad del prefijo.** Hasta el primer aterrizaje de cada hembra, corrida B idéntica a la actual (mismos eventos y posiciones). **Compuerta de regresión.**
8. **Reproducibilidad con 1 y N hilos.** **Compuerta.**

---

## 8. Decisiones abiertas (el autor decide; la recomendación va marcada)

**D-1. Diseño.** (A) fases blandas con multiplicador por estado; (B) **propiedades continuas, etiquetas derivadas, un mecanismo (RECOMENDADA)**; (C) B + energía, edad, apareamiento y tamaño. (0) no hacer nada. Recomendación B: es lo que describe el autor y el coste de RAM es +4 B.

**D-2. Cómo entra `g` en la cascada.** (a) **Adelgazamiento Bernoulli por fase: con probabilidad `g` la hembra vuela la fase con el presupuesto completo (RECOMENDADA)**; (b) escalar el presupuesto de vuelo por `g` (sin sorteo; convierte la propensión en un radio de alcance y da probabilidad ≈ 1 de picar a lo que esté cerca, §6.4); (c) además, una aceptación `g` en el aterrizaje (dos sitios; descartada por duplicar el mecanismo).

**D-3. Forma de la recuperación `r(Δ)`.** (a) **Rampa lineal entre 24 y 72 h (RECOMENDADA)**; (b) la curva de cuatro puntos de Takken (listas, interpolación inversa) del Paso 3; (c) sin recuperación temporal: la recuperación sólo con la puesta (el suelo `g_min` hasta poner; contradice a Takken 2001 y a Beier 1996).

**D-4. Valor de `g_min`.** 0,05 [EP] (RECOMENDADA como punto de partida); alternativas 0,02 y 0,15. Sin dato; lo acota E29 más la fracción de picaduras de hembras con huevos (§7.6). La literatura no permite fijarlo mejor.

**D-5. Regla de la primera noche.** (a) **Sí, `teneral_days` = 1 con `stage_age` (RECOMENDADA, [P] Charlwood 2003 y Foster y Takken 2004)**; (b) ninguna regla (el delay de dos días del motor actual desaparece y las emergentes buscan desde el primer día). Tensión declarada: A15 del plan madre dejó la edad sólo como diagnóstico; (a) la usa en una comparación.

**D-6. Inanición.** (a) **Reloj desde la última ingesta o puesta, 7 d (RECOMENDADA, preserva E01/E02 y la conducta actual)**; (b) 10–12 d (mantiene el margen efectivo actual de 5 + 7 d desde la comida); (c) hazard suave. La literatura no fija 7 d (§6.6).

**D-7. Migración eólica y puesta por etiqueta.** (a) **Se mantienen como filtros por etiqueta `GRAVID` (RECOMENDADA, sin datos para otra cosa)**; (b) propensión continua de migrar con `V`. Sin dato.

**D-8. Alcance del cambio de enum.** (a) **El enum pasa a ser sólo etiquetas, sin renumerar (RECOMENDADA)**; (b) mantener el enum guardado además de las propiedades (rompe la ganancia de simplicidad).

**D-9. Orden respecto de los demás planes.** (a) **Calibración de picaduras → B → 2d → charcas finas (RECOMENDADA)**; (b) B → calibración; (c) en paralelo con rama propia. Razón de (a): B reutiliza la eliminación de `f.animal` y del `return` temprano de `fly`.

**D-10. Escenarios nuevos.** (a) **E29 (oportunista "a mano") y una prueba de la rampa, más el rediseño de E03–E06 y E11 (RECOMENDADA)**; (b) sólo rediseñar.

**D-11. Qué se hace con `gonotrophic.cycle_duration_days` (2,0) y `first_cycle_days` (4,0).** (a) **Reinterpretar como maduración desde la última ingesta (RECOMENDADA, sin tocar valores)**; (b) 2,65 d de Charlwood 2012 (intervalo entre comidas, no maduración; el Paso 3 ya lo rechazó); (c) ligar la maduración a la temperatura (Paso 3, N6).

---

## 9. Plan por pasos pequeños (cada uno compila y pasa pruebas)

**Pre-condición:** decisiones D-1, D-2 y D-9 cerradas; la calibración de picaduras ejecutada hasta la fase que elimina `f.animal` (F2 de ese plan).

| Paso | Contenido | Compuerta |
|---|---|---|
| B0 | **Medición base en el motor actual:** `l` por día de búsqueda, picaduras por hembra y vida, fracción de hembras que vuelan por día, tiempo de la cascada por día y por fase. Es lo que falta para decidir `g_min` y el coste | Cifras publicadas en el documento; sin cambio de código salvo un contador de depuración |
| B1 | Funciones puras `derive_phase` y `host_propensity` en un fichero nuevo, con pruebas unitarias (§7.6, 2 y 7); **sin conectarlas** | Pruebas unitarias |
| B2 | Propiedades (`blood_ul`, `clock_h`) en `MosquitoSoA` y los cuatro sitios que crean o mueven adultos; los estados antiguos siguen; las propiedades se actualizan en paralelo y se validan contra el estado en un test de consistencia | Identidad del prefijo |
| B3 | Parquet `--debug`: columnas `blood_ul`, `hours_since_meal`, `g`; la etiqueta se escribe desde `derive_phase` | Contrato del Parquet versionado |
| B4 | Siembra: presets de los nombres de estado y claves `blood_volume_ul`, `hours_since_meal`; los dos parsers de `seeding.cpp` | Tests de siembra |
| B5 | Cascada: se abre a todas las hembras, adelgazamiento y regla de volumen dentro de `fly`; **la máquina de estados se desactiva** | Identidad del prefijo (E00–E03, E08–E10, E18, E19), reproducibilidad con 1 y N hilos |
| B6 | Oviposición y migración por etiqueta; inanición por `clock_h`; lote = min(180, round(36 V)); se retira `draw_egg_batch` | Equilibrio (`tools/equilibrium_check.py`) frente al motor actual |
| B7 | Retirada de la máquina (`advance_gonotrophic_one_day`, `GonotrophicState` guardado, `MATE_SEEKING`), de las claves sin lector y del `switch` de `viz_tx.cpp`; esquema `version: 5` en las seis superficies; golden; CHANGELOG | Todo el conjunto de pruebas |
| B8 | Escenarios: rediseño de E03–E07 y E11, E29; criterios de §7.6; documentación (`docs/concepts/abm/`) y `gen_concepts_values.py` en el mismo PR | Catálogo en verde |

El orden de B0–B8 mantiene el motor ejecutable en cada paso; B5 es el único que cambia la conducta.

---

## 10. Riesgos

| # | Riesgo | Mitigación |
|---|---|---|
| R-1 | `g_min` y la forma de la saciedad no tienen dato: el resultado final (picaduras por hembra, concentración, transmisión) depende de [EP] | Informar sensibilidad a `g_min` ∈ {0, 0,05, 0,15} y `r_end` ∈ {72, 96, 120 h} en cada corrida de referencia (B0, B8). No presentarlo como calibrado |
| R-2 | Más picaduras por hembra que hoy (la hembra ya no espera 5 d) e **inflación de la transmisión**: el motor actual puede estar subestimando o sobreestimando; no se sabe hacia dónde | B0 mide la base; la recalibración de la transmisión (Nivel 6) se hace tras B, no antes |
| R-3 | El coste de `fly` sube por la cola de hembras con `g` bajo | B0 mide; si el coste crece más de 1,5×, se evalúa el umbral de omisión (`g × w < ε` → no se vuela) |
| R-4 | Pérdida de la identidad bit a bit con los goldens | Sólo el prefijo es idéntico; los goldens posteriores se regeneran y se anota por qué |
| R-5 | Reescritura de 499 líneas de pruebas de estados (`test_gonotrophic.cpp`) | Se convierten en pruebas de funciones puras; cada transición del avance antiguo se vuelve un caso de `derive_phase` |
| R-6 | La concentración de picaduras en pocas personas (58 % en 10 personas en Accra, 60 d [M]) puede **empeorar** si la hembra repite en la misma noche a la misma persona más cercana | Medir en E27/E28 y en la corrida de Accra; si empeora, el 2d y la regla de elección (D-4 del 2d) |
| R-7 | Una función de saciedad lineal puede ser muy distinta de la real | E04 la acota (cota 8,9 %); si falla, escalón o `s` con exponente |
| R-8 | Dos movimientos por día (paseo de oviposición y cascada) para una hembra grávida: ambos consumen trayectoria y hoy la cascada no descuenta la del paseo de oviposición | Dejar la convención (charca antes que hospedador) y declararla; medirla en B0 |
| R-9 | Cambio de significado de `cycle_duration_days`, `first_cycle_days`, `starvation_days` rompe documentos y comentarios | Regenerar `docs/concepts/generated/` y los comentarios del YAML (`test_yaml_comments.py`) en B7 |
| R-10 | El autor puede considerar que `teneral_days` reintroduce una fase | Es una comparación sobre la edad, no un estado; D-5 lo deja como opción |

---

## 11. Preguntas abiertas

1. ¿Qué fracción de las picaduras ocurre en campo con la hembra ya repleta? No hay medición; el punto más cercano es Beier 1996 (por captura de búsqueda). Se necesita una campaña con disección de las capturadas con CDC o con humano.
2. ¿El valor de `l` (0,3–0,4) del motor es realista? Con `l` ≈ 0,7 el intervalo del toy cae en el rango de Charlwood 2012; con 0,35 queda en 3,2 d. No se sabe cuál es la causa de esa diferencia (el 2,65 es inferido).
3. ¿Se quiere que una hembra repleta pueda picar a un animal además de a una persona? Con B es automático (el aterrizaje ya reparte por `pref.human`); la calibración de picaduras lo fija.
4. ¿Se mantiene el límite de 7 d de la búsqueda de charca?
5. ¿Hay que modelar la sobrealimentación como mortalidad (MBITES la deja opcional)? No hay dato de campo.

---

## Apéndice A. Referencias

**Verificadas hoy contra PubMed o por lectura del texto** (estado de verificación indicado):

| Fuente | Datos | Tier | Verificación hoy |
|---|---|---|---|
| Wu SL et al. 2020. Vector bionomics and vectorial capacity as emergent properties of mosquito behaviors and ecology. *PLoS Comput Biol* 16(4): e1007446. DOI 10.1371/journal.pcbi.1007446. PMID 32320389 | MBITES | [P] | Texto leído (PDF descargado en `papers/anopheles-dynamics/wu-2020-mbites-vector-bionomics-emergent-properties.pdf`; las citas de §4 salen de él y de una lectura parcial de PMC7197866, 100 000 de 181 787 caracteres) |
| Eckhoff PA 2011. A malaria transmission-directed model of mosquito life cycle and ecology. *Malar J* 10: 303. DOI 10.1186/1475-2875-10-303. PMID 21999664 | EMOD | [P] | Resumen PubMed y página de PMC (lectura parcial); PDF no descargable. Resumen en `papers/anopheles-dynamics/eckhoff-2011-malaria-transmission-directed-mosquito-life-cycle.md` |
| Gu W, Novak RJ 2009. Agent-based modelling of mosquito foraging behaviour for malaria control. *Trans R Soc Trop Med Hyg* 103(11): 1105-1112. DOI 10.1016/j.trstmh.2009.01.006. PMID 19200566 | Forrajeo de dos etapas | [P] | Resumen PubMed. `papers/anopheles-dynamics/gu-novak-2009-agent-based-mosquito-foraging-behaviour.md` |
| Foster WA, Takken W 2004. Nectar-related vs. human-related volatiles: behavioural response and choice by female and male *Anopheles gambiae* between emergence and first feeding. *Bull Entomol Res* 94(2): 145-157. DOI 10.1079/ber2003288. PMID 15153297 | Primera noche, azúcar frente a humano | [P] | Resumen PubMed. `papers/anopheles-dynamics/foster-takken-2004-nectar-vs-human-volatiles-gambiae-emergence.md` |

**Con resumen en el repositorio, leídos hoy (no reverificados contra el original):**

* Takken W, van Loon JJ, Adam W 2001. Inhibition of host-seeking response and olfactory responsiveness in *Anopheles gambiae* following blood feeding. *J Insect Physiol* 47(3): 303-310. DOI 10.1016/S0022-1910(00)00107-4. PMID 11119776. [P]
* Klowden MJ, Briegel H 1994. Mosquito gonotrophic cycle and multiple feeding potential: contrasts between *Anopheles* and *Aedes*. *J Med Entomol* 31(4): 618-622. DOI 10.1093/jmedent/31.4.618. [P]
* Klowden MJ, Lea AO 1978. Blood meal size as a factor affecting continued host-seeking by *Aedes aegypti* (L.). *Am J Trop Med Hyg* 27: 827-831. DOI 10.4269/ajtmh.1978.27.827. [P, *Aedes*]
* Beier JC et al. 1996. Frequent blood-feeding and restrictive sugar-feeding behavior enhance the malaria vector potential of *Anopheles gambiae* s.l. and *An. funestus* in western Kenya. *J Med Entomol* 33: 613-618. DOI 10.1093/jmedent/33.4.613. PMID 8699456. [P/EP, resumen]
* Charlwood JD et al. 2003. 'A mate or a meal' - pre-gravid behaviour of female *Anopheles gambiae* from the islands of Sao Tome and Principe, West Africa. *Malar J* 2: 9. DOI 10.1186/1475-2875-2-9. [P]
* Charlwood JD et al. 2012. Feeding frequency and survival of *Anopheles gambiae* in a rice-growing area in Ghana. *Med Vet Entomol* 26(3): 263-270. DOI 10.1111/j.1365-2915.2011.00987.x. PMID 22092441. [P, inferido]
* Lyimo EO, Takken W 1993. Effects of adult body size on fecundity and the pre-gravid rate of *Anopheles gambiae* females in Tanzania. *Med Vet Entomol* 7(4): 328-332. DOI 10.1111/j.1365-2915.1993.tb00700.x. PMID 8268486. [P]
* Briegel H, Hörler E 1993. Multiple blood meals as a reproductive strategy in *Anopheles*. *J Med Entomol* 30(6): 975-985. DOI 10.1093/jmedent/30.6.975. [P]
* Takken W, Klowden MJ, Chambers GM 1998. Effect of body size on host seeking and blood meal utilization in *Anopheles gambiae* s.s. *J Med Entomol* 35: 639-645. DOI 10.1093/jmedent/35.5.639. PMID 9775585. [P, resumen]
* Uehara T, Dong L, Duvall LB 2026. Behavioral heterogeneity in host seeking and post-feeding suppression among disease vector mosquitoes. *Commun Biol* 9: 3495. DOI 10.1038/s42003-026-09987-z. [P]
* Straif SC, Beier JC 1996. Effects of sugar availability on the blood-feeding behavior of *Anopheles gambiae*. *J Med Entomol* 33: 608-612. DOI 10.1093/jmedent/33.4.608. PMID 8699455. [P, resumen]
* Gary RE Jr, Foster WA 2004. *Anopheles gambiae* feeding and survival on honeydew and extra-floral nectar of peridomestic plants. *Med Vet Entomol* 18: 102-107. DOI 10.1111/j.0269-283X.2004.00483.x. PMID 15189234; y 2006, *Med Vet Entomol* 20: 308-316. DOI 10.1111/j.1365-2915.2006.00638.x. PMID 17044882. [P]
* Stone CM et al. 2009. *J Med Entomol* 46(6): 1327-1337. DOI 10.1603/033.046.0611. PMID 19960677; Stone CM, Jackson BT, Foster WA 2012. *Malar J* 11: 3. DOI 10.1186/1475-2875-11-3. [P]
* Roitberg BD, Gordon I 2005. *J Vector Ecol* 30(1): 83-86. PMID 16007959. [P, resumen]
* Knöckel J et al. 2013. *PLoS ONE* 8(5): e63387. DOI 10.1371/journal.pone.0063387. [P]
* Scott TW et al. 2006. *Am J Trop Med Hyg* 75: 231. DOI 10.4269/ajtmh.2006.75.231; Norris LC et al. 2010. *Am J Trop Med Hyg*. DOI 10.4269/ajtmh.2010.09-0296; Das S et al. 2017. *Parasit Vectors*. DOI 10.1186/s13071-017-1993-z; Conway DJ, McBride JS 1991. *Trans R Soc Trop Med Hyg*. DOI 10.1016/0035-9203(91)90217-m. [P, resúmenes]
* Yaro AS et al. 2012. *J Insect Physiol* 58(8): 1050-1059. DOI 10.1016/j.jinsphys.2012.04.002. PMID 22609421; Takken W, Charlwood D, Lindsay SW 2024. *Malar J* 23: 161. DOI 10.1186/s12936-024-04982-3. [P]
* Greenwood et al. 2014. *Malar J* 13: 424. DOI 10.1186/1475-2875-13-424; Depinay JMO et al. 2004. *Malar J* 3: 29. DOI 10.1186/1475-2875-3-29. [P, resúmenes no re-leídos]

**Citadas en la tarea y NO consultadas ([no verificado], no se afirma nada de ellas):** Gillies 1954; Bowen 1991 (*Annu Rev Entomol*); Foster 1995 (*Annu Rev Entomol*); Fernandes y Briegel 2005 (resumen en el repositorio, no usado aquí); Lyimo y Takken (sí usada); Kristan (no localizado); Magori (SkeeterBuster); Lutambi (MIMOSA, no localizado); Pagendam y Garrett-Jones; Ermert; OpenMalaria; Hancock y Godfray; Shapiro 2017 (resumen en el repositorio, trata la temperatura, no la propensión).

**Documentos del autor:** `~/Downloads/PapersMalaria/Fisiología de la sangre en hembras Anopheles_ valores recomendados para las constantes A–I de MalariaSentinel.md` (42 541 caracteres, leído entero en esta sesión; contrastado en §4.4 y en el Apéndice C, C.13.1).

## Apéndice B. Simulación de juguete de §6.10 (no es el motor)

Para reproducirla: una hembra por réplica (4 000 por celda), fases EVENING (20 h, peso 0,255), NIGHT (25 h, 0,48) y DAWN (29 h, 0,265); en cada fase aterriza con probabilidad `g × (1 − (1 − l)^w)`; la comida es lognormal (mediana 3,0 µL, σ_log 0,30, mínimo 0,3); objetivo 2,5 µL (5,0 en el primer ciclo); maduración 48 h (96 h en el primer ciclo) desde la última ingesta; cada día a las 06:00, si está madura, pone con probabilidad 0,6 (reduce `blood_ul` a 0); mortalidad 13 % diaria; `r(Δ)` lineal entre 24 y `r_end` h. Se recogen intervalos entre comidas consecutivas, comidas por ciclo de paras y el estado de la hembra en el momento de cada picadura. Limitaciones: sin viento, sin personas, sin cola de `l` por geometría, la tirada de puesta es un Bernoulli diario en lugar de `gravid_search_day`; `l` es un parámetro libre. **Todas las cifras de §6.10 son [EP].** Se repetirá con el motor en B0 y B8.

---

## Apéndice C. Paso 3 original (antecedente)

*Contenido integrado el 2026-12-07 desde `individualization-paso-3.md` (borrador EGM v2 de 2026-12-03; v1: 2026-12-02), que se eliminó del árbol de trabajo y sigue en el historial de git.* El Paso 3 (fisiología de la sangre: multipicadura, umbral gonotrófico y reloj de inanición) es el paso 3 de `individualization-and-movement.md` (§15, orden 7). Está **APLAZADO desde 2026-12-04**: su modelo de fases exclusivas no encaja con la conducta real del mosquito (propensiones continuas, sin barreras duras para picar). Este apéndice conserva lo que aún aporta (requisitos, constantes, escenarios E03–E06 y E11 que dependen de él, claves, ficheros, decisiones RECOMENDADAS y literatura) y marca de forma explícita qué queda superado por el modelo de conducta (§1–§11) y qué se conserva.

**Marcas.** **[SE CONSERVA]**: el modelo de conducta lo reutiliza (véase §6.8). **[SUPERADO]**: lo sustituye el diseño B o desaparece con él; se resume en una línea o se omite. **[PARCIAL]**: sólo vale una parte, indicada. Las secciones del Paso 3 conservan su numeración original con el prefijo `C.` (C.5.3 = §5.3 del Paso 3); sus riesgos y preguntas se renombran `R3-n` y `Q3-n` para no chocar con los de este documento. Las decisiones conservan los nombres `D-3.x` (las de este documento son `D-1`…`D-11`).

*Glosario del Paso 3.* `gate` = criterio que hace fallar el escenario; `report` = se publica sin hacer fallar; `fase` = tramo del día de `integration.phase_duration_hours`; `cascada` = `cascade_feeding_pass` (Paso 5); `ledger` = `BiteLedger`; «plan madre» = `docs/plans/in-process/individualization-and-movement.md`; «estudio del autor» = `~/Downloads/PapersMalaria/Fisiología de la sangre en hembras Anopheles_ valores recomendados para las constantes A–I de MalariaSentinel.md`. Tiers como en la leyenda de este documento (`[no verificado]`: la cifra viene de una fuente que no se pudo contrastar con el texto original).

### C.1. Resumen del Paso 3
El Paso 3 sustituye el "pickup" determinista de la hembra por una sangre acumulada. Hoy cualquier aterrizaje en persona o ganado manda a la hembra a `BLOOD_FED` y arranca el ciclo completo. Tras el Paso 3:


1.  Cada picadura suma un volumen (`blood_volume_ul`, lognormal). Una comida parcial no arranca el ciclo y la hembra puede volver a picar **la misma noche, sin límite de comidas** (decisión del autor D-3.1); el único freno es el presupuesto de vuelo del día. **[SE CONSERVA]** la regla de volumen; la multipicadura nocturna pasa a emerger del adelgazamiento por fase (§6.4), sin segunda pasada.
2.  El ciclo arranca al alcanzar un umbral: `first_cycle_target_ul` en el primer ciclo, `blood_meal_target_ul` en los siguientes. **[SE CONSERVA]** (en B gradúa además la saciedad, §6.8).
3.  Tras alcanzar el umbral, la búsqueda de huésped queda inhibida y se reabre según una **curva por especie** (Takken et al. 2001), no una ventana fija de 12 h (D-3.2). **[SUPERADO]** por la rampa lineal 24–72 h de §6.3 (el suelo `g_min` sustituye a la inhibición total); la curva de cuatro puntos queda como opción D-3 (b).
4.  El lote de huevos es proporcional al volumen acumulado, con techo (D-3.3: sin modificador térmico). **[SE CONSERVA]** (C.5.9).
5.  El reloj de inanición es propio y no lo reinicia ni lo cuenta el ciclo (D-3.5, recomendada). **[SE CONSERVA]** como `clock_h` (§6.1, §6.6).
6.  Se retira `MATE_SEEKING` y el enum se renumera sin hueco (D-3.4). `ARRESTED` **no se añade** (recomendación D-3.11): el autor difirió el Paso 6 y nada lo usaría. **[SUPERADO]**: el enum deja de guardarse (D-8 (a)); `MATE_SEEKING` pasa a etiqueta del Paso 8.


**Dependencias:** que la curva del punto 3 se ejerza y que "más picaduras sin sitio de oviposición" mejore sobre el comportamiento actual dependen de D-3.8 y D-3.10 (C.11); con D-3.8 (a) y el ciclo actual de ≈ 5 d la curva sólo actúa como tope. Lo que el autor quiere ganar con el paso (nota textual del autor, 2026-12-03): *«no hay obligación de que deba picar varias veces al día; la ganancia de este plan está en que pica varias veces a lo largo de su vida, y que se aumenta el número de picaduras si no tiene dónde oviponer»*. El diseño de la sección C.5.7 se hace para eso, sin forzar picaduras múltiples por noche.

Las constantes de sangre cambian de orden de magnitud respecto al plan madre (umbral 0,5 → 2,5 µL; primer ciclo 0,8 → 5,0 µL; comida 0,3 → 3,0 µL; `eggs_per_ul` 223 → 36), por el estudio del autor contrastado con las fuentes (sección C.5.3 y 13).

El Paso 3 no implementa estación seca (Paso 6, diferido por el autor: sólo conceptual), sitio de enjambre ni inseminación (Paso 8), ni ganado individual (Paso 2c).

*Marca de la dependencia del párrafo anterior:* **[SUPERADO]** la dependencia de D-3.8 y D-3.10: con B el intervalo entre comidas deja de ser ≈ 5 d por construcción y «más picaduras sin sitio de oviposición» emerge de dos constantes (§6.10). **[SE CONSERVA]** la nota textual del autor como objetivo. Las constantes de sangre y el estudio del autor siguen vigentes (C.5.3, C.13).

### C.2. Decisiones cerradas por el autor (2026-12-03)
| # | Decisión | Fuente | Consecuencia en este documento |
|---|---|---|---|
| D-3.1 | **(a)** La hembra puede volver a picar la misma noche tras una comida parcial, sin límite de comidas. Sin obligación de picar varias veces al día. | autor, 2026-12-03 | C.5.6 (segunda ronda de vuelo), R3-7, Q3-7 |
| D-3.2 | **(b)** Curva de reapertura por especie, a menos que el estudio dé constantes verificables. | autor, 2026-12-03 | C.5.4. El estudio **no** da curva por especie: sólo datos de *An. gambiae* s.s. (Takken 2001) con recomendación de usar el mismo valor en todas. Se usa esa curva en las seis filas, marcada `[EP]` fuera de *gambiae* s.s. (C.13.1, fila 5). |
| D-3.4 | **(a)** Numeración del enum: la del plan madre (retirar `MATE_SEEKING`, `ARRESTED` nuevo), adaptando lo necesario. | autor | C.5.1. Los valores se renumeran sin hueco. Como el Paso 6 se difirió, si se añade `ARRESTED` es el último (= 10); si se añade o no es D-3.11. Se adaptan tests y `viz_tx.cpp`. No se renombra `TENERAL`: el primer ciclo se distingue por `cycles_completed == 0` (la "pre-gravídica" del plan). |
| D-3.7 | **(a)** Tamaño de lote de la siembra: clave nueva. | autor | 6 (clave `oviposition.seed_batch_eggs`, nombre propuesto) |

Las decisiones D-3.3, D-3.5 y D-3.6 se resolvieron investigando; **vuelven a la C.11 con su opción RECOMENDADA** y la literatura citada, para que el autor las revise (excepción autorizada a la regla EGM 13). Hasta que las confirme, las secciones C.5.8, C.5.9, 6 y 9 las usan **condicionadas** a esa recomendación.

*Estado frente al modelo de conducta.* D-3.1 **[PARCIAL]** (la multipicadura se conserva como propiedad, no como segunda ronda); D-3.2 **[SUPERADO]** por D-3 (rampa recomendada; la curva de Takken sigue como opción (b)); D-3.4 **[SUPERADO]** (el enum no se guarda); D-3.7 **[SE CONSERVA]** (`oviposition.seed_batch_eggs`, §6.9).

### C.3. Problema: qué hacía el código (2026-12-03)
Referencias al worktree, comprobadas el 2026-12-03 (el código no cambió desde la v1).

| # | Hecho del código actual | Dónde |
|---|---|---|
| P-a | El aterrizaje en persona pone `BLOOD_FED`, `gonotrophic_timer = 0`, `feeding_success = 1`; la hembra no vuelve a volar ese día (`break` tras el aterrizaje). | `mal-core/src/mal_core/abm/src/mosquito_submodel.cpp`: `cascade_feeding_pass`, rama `f.phase >= 0` (~820–822), `break` en `fly` (~766) |
| P-b | El aterrizaje en ganado (día animal, `f.animal`) hace lo mismo, sin vuelo. | `mosquito_submodel.cpp` ~789–791 |
| P-c | `gonotrophic.feeding_success_rate` (0,825) se carga en `GonotrophicParams` y no lo consulta ningún camino de simulación. Sólo lo leen el volcado (`config_dump.cpp:316`), `tools/equilibrium_check.py:63` y la validación. El CHANGELOG (línea 84) dice que "sí se usa": es incorrecto. | `gonotrophic_cycle.hpp:71`; `config_validation.py:300,721` |
| P-d | `BLOOD_FED` → `RESTING` hace `timer++` y compara con `static_cast<int32_t>(resting_duration_days)`. Con 0,5 el cast da 0 y `1 >= 0` se cumple en el primer avance diario; con `ceil` (1) también (`1 >= 1`). El comentario YAML "redondeo int" no es un redondeo, pero el comportamiento con 0,5 es idéntico con cualquiera de las dos formas. | `gonotrophic_cycle.hpp` ~133–140 |
| P-e | El enum tiene `MATE_SEEKING` (valor 1); `TENERAL → MATE_SEEKING → HOST_SEEKING` está en el avance diario. Los tests fijan los valores. | `gonotrophic_cycle.hpp:28–40, 104–113`; `tests/test_gonotrophic.cpp:79–110, 142–148` |
| P-f | La muerte por inanición sólo se decide en `HOST_SEEKING`: `gonotrophic_timer += 1` cada día en ese estado y mata a `>= host_seeking.starvation_days` (7). El timer lo pone a 0 la comida y la salida de `pool_search_` hacia `HOST_SEEKING` (puesta o abandono). Es el mismo timer que mide las duraciones de `BLOOD_FED`/`EGG_MATURING`. | `mosquito_submodel.cpp:360–369, 574–575`; `gonotrophic_cycle.hpp` |
| P-g | El lote es `binomial(240, 120/240 × birth_rate_modifier(T))` con clamp [30, 170] sólo para sorteos positivos. T es la de la celda de la charca elegida. | `mosquito_submodel.cpp:462–480`, llamado desde `pool_search_` (~561) |
| P-h | `pool_runtime.cpp:199` usa `gonotrophic.egg_batch_mean` como tamaño de lote de la **siembra** de larvas. | `src/pool_runtime.cpp:199` |
| P-i | La cascada vuela por lotes (volar en paralelo, aplicar comidas en serie) y `stream_of(si, phase)` deriva el flujo aleatorio de (uid, día, fase). Una segunda ronda en la misma fase reproduce la secuencia. | `mosquito_submodel.cpp` ~720–735 |
| P-j | Una hembra sin charca busca `oviposition.timeout_days` (7) días (`OVIPOSITION_SEEKING`, un paso de exploración por día) y entonces **abandona el lote** y vuelve a `HOST_SEEKING`. Es el mecanismo que hoy da "más picaduras si no hay dónde ovipositar", con un retraso de 7 días. | `pool_oviposition.cpp:160`; `model_constants.yaml:385`; `pool_search_` ~590–596 |
| P-k | E03–E06 y E11 existen (`catalog.yaml`, `E03.json`…`E11.json`) con `"overrides": {}` y `"expectations": []`. El parser no admite `blood_volume_ul` ni `cycles_completed`. | `tests/scenarios/*.json`; `src/seeding.cpp:340–344`; `seeding.hpp:73` |
| P-l | **Duración real del ciclo.** La cascada corre después del bucle diario de hembras. Día F: aterrizaje y `BLOOD_FED`. F+1: →`RESTING`. F+2: →`EGG_MATURING`. F+3 y F+4: `EGG_MATURING` dura `ceil(cycle_duration_days)` = 2 días y pasa a `GRAVID` el F+4. F+5: →`OVIPOSITION_SEEKING`, `pool_search_` pone el lote ese mismo día, la hembra queda en `HOST_SEEKING` y la cascada del mismo día F+5 ya puede hacerla picar. **Intervalo entre comidas = 5 días en ciclos posteriores y 7 en el primero** (`first_cycle_days` = 4), más los días de búsqueda de charca si no la encuentra (hasta 7 más). Medido en campo: 2,3–2,65 d (C.13.1, filas 3 y 4). Comprobado por lectura del código por dos revisores independientes; falta un test (Q3-13). | `gonotrophic_cycle.hpp:133–170`; `mosquito_submodel.cpp:343–382, 573–575` |

*Marcas.* P-a, P-b, P-d, P-e, P-f, P-i, P-j describen la máquina de fases que B retira; P-c, P-g, P-h, P-k y P-l siguen vigentes como diagnóstico. P-c y P-l se repiten en resumen en §3.4 y §3.1; se conservan aquí porque P-l trae el recorrido día a día y los autores del cálculo.

### C.4. Objetivos y no objetivos del Paso 3
**Objetivos**

*   O1. Una hembra acumula sangre en varias picaduras antes de que el ciclo arranque, y puede picar varias veces la misma noche.
*   O2. Umbrales del primer ciclo y de los siguientes distintos, en el YAML, con valores contrastados con la literatura.
*   O3. Una comida parcial no arranca el ciclo y (recomendación D-3.5) reinicia el reloj de inanición propio.
*   O4. El lote de huevos depende del volumen acumulado, con techo.
*   O5. Los escenarios E03–E06 y E11 se publican con **criterios que son afirmaciones de la literatura comprobables**, declarados como `gate` o `report` (C.9), con cálculo a mano previo.
*   O6. Paridad de las claves nuevas en las cinco superficies (C.6).

**No objetivos**

*   N1. Estación seca, arresto ovárico y su supervivencia: Paso 6 (diferido por el autor; sólo conceptual en `individualization-paso-6.md`).
*   N2. Machos, enjambres, inseminación: Paso 8.
*   N3. Ganado individual: Paso 2c (aquí el día animal aplica la regla de volumen, C.5.5).
*   N4. Rutinas de movilidad: Paso 2d.
*   N5. Cambios en la cascada de percepción: Paso 5, hecho.
*   N6. Dependencia térmica de la duración del ciclo (recomendación de D-3.3 como trabajo futuro).

*Marcas.* O1, O2, O4, O5 **[SE CONSERVAN]**; O3 y N6 **[SE CONSERVAN]** (reloj `clock_h`; el ciclo ligado a la temperatura sigue fuera de alcance, D-11 (c)); O6 **[PARCIAL]** (seis superficies en B, §3.3); N3 y N5 **[SUPERADOS]** (el ganado individual se eliminó y la calibración de picaduras ya quitó la rama animal).

### C.5. Diseño del Paso 3
#### C.5.1 Enum `GonotrophicState` (D-3.4 a) — [SUPERADO]
El diseño renumeraba el enum sin hueco (`TENERAL` 0, `HOST_SEEKING` 1, `HOST_APPROACH` 2, `PROBING` 3, `BLOOD_FED` 4, `RESTING` 5, `EGG_MATURING` 6, `GRAVID` 7, `OVIPOSITION_SEEKING` 8, `OVIPOSITING` 9; `ARRESTED` = 10 sólo con D-3.11 b). Con B el enum no se guarda (D-8 (a)). Se conservan dos hechos útiles para B7:

*   Consumidores de enteros: sólo `static_cast<uint8_t>(GonotrophicState::X)` en los tests (`test_scenario_seeding.cpp:543–545`); `test_transmission.cpp` empuja `0` (= `TENERAL`, no cambia). El Parquet de depuración escribe nombres (`gono_name`). Se revisa `gono_name` y `viz_tx.cpp:609–623` (quitar `MATE_SEEKING`; `ARRESTED` sólo con D-3.11 b). Los números de línea del plan madre están desfasados.
*   Corrección P-d (cosmética, separable): `ceil(resting_duration_days)` hace cierto el comentario del YAML. Con 0,5 **no cambia el comportamiento** (salida en el primer avance en ambos casos, porque `timer++` ocurre antes de comparar); sólo diferiría con valores > 1. Corrige una afirmación de la v1 del borrador.

#### C.5.2 Regla de comida — [SE CONSERVA]
Estado nuevo por hembra: `blood_volume_ul` (float, µL).

```
cada aterrizaje aceptado de una hembra en HOST_SEEKING:
    [si D-3.9 reintroduce la sonda]  p ~ Bernoulli(probing_success_rate); si falla, sigue en HOST_SEEKING
    v ~ lognormal(mediana = blood_meal_size_ul, sigma_log = blood_meal_size_sigma_log), v >= meal_size_min_ul
    blood_volume_ul += v
    days_unfed = 0                                   (C.5.8)
    registrar BiteEvent con v y blood_volume_ul acumulado
    objetivo = first_cycle_target_ul si cycles_completed == 0, si no blood_meal_target_ul
    si blood_volume_ul >= objetivo:
        reopen_after_min = minuto de la picadura + 60·h, h sorteada de la curva   (C.5.4)
        estado := BLOOD_FED
    si no:
        sigue en HOST_SEEKING; puede volar otra vez (C.5.6)
```

*   **Mediana, no media** (esa pregunta queda resuelta): el parámetro es la mediana de la lognormal, `mu = ln(blood_meal_size_ul)`. La media es `mediana × exp(σ²/2)` = 3,14 µL con los valores de C.5.3. El truncamiento inferior `meal_size_min_ul` se aplica por reemplazo con el mínimo (no por rechazo), porque con σ = 0,30 afecta a < 1e-6 de los sorteos.
*   **Reset:** al poner (`pool_search_`, rama `Oviposited`) y al abandonar la búsqueda (`Abandoned`): `blood_volume_ul = 0` y `reopen_after_min = 0`. `cycles_completed` no cambia en el Paso 3: hoy se incrementa al pasar a `GRAVID` (`gonotrophic_cycle.hpp:160`) y así queda; el abandono pierde el lote pero no revierte el contador. El objetivo usa `cycles_completed == 0`.
*   Con σ = 0 el sorteo devuelve la mediana exacta (sin pasar por `exp(ln(.))`) y la comparación con el objetivo usa `>=` con tolerancia 1e-6 µL, para que los escenarios mecánicos (9) no dependan del redondeo.
*   Un aterrizaje de una hembra que no está en `HOST_SEEKING` (por ejemplo, ver C.5.7) suma volumen pero no cambia el estado.

*Marcas.* **[SUPERADOS]** dentro del pseudocódigo: `reopen_after_min` (la rampa de §6.3 lo sustituye), la sonda `probing_success_rate` (D-3.9, descartada) y «puede volar otra vez (C.5.6)» (el bucle por fase la hace innecesaria). **[SE CONSERVAN]** la mediana lognormal, el truncamiento por reemplazo, el reset al poner o abandonar, la tolerancia 1e-6 µL con σ = 0 y el objetivo por `cycles_completed`.

#### C.5.3 Constantes A–I: relación con el estudio del autor y valores propuestos — [SE CONSERVA]
El estudio del autor (`PapersMalaria/Fisiología de la sangre en hembras Anopheles…md`) se contrastó con las fuentes (C.13.1). Resultado general: **da un valor para *coluzzii* "por defecto" y sólo difiere por especie en el techo de lote, la sonda y las comidas por ciclo**; ninguna cifra por especie está respaldada por una fuente primaria verificada en la tabla de C.13.1. Se usa el valor de *coluzzii* en las seis filas y se marca `[EP]` donde se hereda.

**Observación de escala (resuelve R3-1).** Sólo importan las **razones** entre `blood_meal_target_ul`, `first_cycle_target_ul`, la mediana de comida y la cifra de huevos: el número de comidas por ciclo depende de las razones umbral/mediana y σ; los huevos, de `eggs_per_ul × mediana`. Por eso el valor absoluto en µL es una convención de unidades. El 223 del plan madre no estaba calibrado contra un volumen medido: era la consecuencia de fijar una comida de 0,3 µL, diez veces menor que cualquier medida publicada (1,7–5,7 µL, C.13.1 fila 11).

| Constante del estudio | Clave | Plan madre / YAML hoy | Valor propuesto | Tier y fuente | Estado frente a la verificación |
|---|---|---|---|---|---|
| A | `blood_meal_target_ul` | 0,5 | **2,5** µL | `[EP derivado]`: ≈ 83 % de la mediana de comida; con ello una comida típica basta (P = 73 %) y 27 % necesita una segunda | El estudio la deriva de la cifra de 3 µL (Takken 2024) y de Knöckel 2013. La cifra de 3 µL **no tiene base primaria rastreable** (cita un estudio de termografía); Knöckel 5,7 ± 1,53 µL está confirmado. Sólo la razón importa (arriba). |
| B | `first_cycle_target_ul` | 0,8 | **5,0** µL (≈ 1,7 comidas medianas) | `[EP derivado]`, de Charlwood 2003 (0/32 con una comida, vírgenes de laboratorio) y Charlwood 2012 (comidas los días 2 y 4, Ghana) | Ver E06 (C.9.4): con 5,0 la fracción que arranca con 2 comidas (83 %) supera la banda de laboratorio de Charlwood (16–50 %); D-3.6 |
| C | `blood_meal_size_ul` (mediana) y `blood_meal_size_sigma_log` | 0,3 (media), σ sin valor | **3,0** µL y **0,30** | `[EP]`: σ = 0,30 ≈ CV 31 %, cercano al CV de laboratorio 27 % (Knöckel 2013, `[P]`, confirmado, *An. gambiae* G3, membrana). En campo el estudio sugiere 0,40–0,45 `[EP]` | Mediana de 3,0 µL: dentro del rango de medidas 1,7–5,7 µL. Campo puede ser mayor dispersión (Q3-1) |
| D | `meal_size_min_ul` | 0,1 | **0,3** µL | `[EP]`, sin equivalente publicado | Sin cambio de evidencia |
| E | `blood_meal_refractory_days` | 0,5 | **retirada**; la sustituye la curva (C.5.4) | `[P]` Takken 2001 (*An. gambiae* s.s.), 0 % a 3 y 24 h; 7 % a 40 h; 27 % a 48 h; 68 % a 72 h | Confirmado en el resumen. El estudio "corrige" 68 a 67 %: error del estudio (67 % es el máximo de los controles). Supresión de Uehara 2026 hasta 72 h: confirmada, **pero el diseño no mide más allá de 72 h**, así que no prueba "≥ 72 h". |
| F | `eggs_per_ul` y techo | 223 | **36** huevos/µL (mediana de comida 3,0 → ≈ 113 huevos con la media 3,14) y `egg_batch_max` **180** | `[EP]` calibrado: 111,67 ± 5,36 huevos/hembra (Nkahe 2020, laboratorio, *coluzzii*, sin medida de volumen) dividido por la media de comida; techo 180 `[P]` de Yaro 2006 (182,5 forma M, 162,0 forma S, 186,3 *arabiensis*; la diferencia **no es significativa** tras corregir por tamaño corporal) | El estudio propone 40 con un umbral V0 = 0,5 µL y techos distintos por especie (180/160/185/90). **No se adopta V0** (su único respaldo es una síntesis secundaria; añade una clave sin valor medido) ni los techos por especie (Yaro: sin diferencia significativa; el 90 de *funestus* no se pudo verificar). Resuelve R3-3 (C.5.9). |
| G | `probing_success_rate` | 0,465–0,99 (plan), **retirada 2026-12-01** | 0,9 (*funestus* 0,7) si se reintroduce | `[EP]`: las cifras publicadas (0,89–0,95, laboratorio) son éxito por oportunidad de alimentación, no por sondeo | Ver D-3.9 |
| H | `meals_per_cycle_mean` | "—" | **no se crea** | Sale de A, B, C (≈ 1,27 en ciclos posteriores, 2,12 en el primero, con los valores de arriba) | Coherente con el estudio ("idealmente emergente") y con el plan madre (línea 3346). Se mide en E03 (C.9.1) |
| I | `cycle_duration_days`, `first_cycle_days` | 2,0 y 4,0 | **sin cambio** (2,0 y 4,0) | `[A]` heredado. El estudio propone 2,65 (Charlwood 2012); es un **intervalo entre comidas inferido** por correlaciones cruzadas en una muestra mayoritariamente forma M, que incluye búsqueda de charca; el propio estudio dice que la parte fisiológica sería 2,0–2,3 | Hallazgo P-l: con la máquina de estados actual el intervalo real es 5 d (7 d en el primer ciclo); **cambiar la clave no lo corrige**. D-3.10 |

*Marcas.* Los valores de A, B, C, D, F y H **[SE CONSERVAN]** (§6.8, §6.9). E **[SUPERADO]**: `blood_meal_refractory_days` se retira y la sustituyen `postprandial_start_h` y `postprandial_end_h` (24 y 72 h). G **[SUPERADO]**: `probing_success_rate` no se reintroduce. I **[SE CONSERVA]** el valor; su significado pasa a ser maduración desde la última ingesta (D-11 (a)) y el intervalo de 5 d se resuelve por construcción (§6.10).

#### C.5.4 Inhibición postprandial: curva de Takken (D-3.2 b) — [SUPERADO] el mecanismo, [SE CONSERVAN] los datos
El Paso 3 sustituía `blood_meal_refractory_days` por una curva por especie: `postprandial_reopen_h = [24, 40, 48, 72]` y `postprandial_reopen_p = [0.0, 0.07, 0.27, 0.68]`, leídas como función de distribución del tiempo de reapertura. Al alcanzar el objetivo se sorteaba una sola vez `u ~ U(0,1)`, se invertía la interpolación lineal de la curva (con `h = 72 h` si `u > 0,68`; los controles de Takken recuperan el nivel previo a las 72 h, `[EP]`) y se guardaba `reopen_after_min = minuto del aterrizaje + 60·h`, que la cascada evaluaba por fase. **[SUPERADO]** por la rampa `r(Δ)` de §6.3 (24–72 h), que da lo mismo con dos escalares; la curva con listas queda como opción D-3 (b). Se conservan:

*   Interpretación `[EP]`: los porcentajes de Takken son fracción de respondedoras en olfactómetro, y los controles respondieron entre 35 % y 67 %; usarlos como probabilidad absoluta por intento es conservador (reabre más despacio que relativo al control). El plan lo mantiene absoluto y lo declara (Q3-4).
*   Valores de las seis filas: los de *An. gambiae* s.s. `[P]` en `gambiae_ss`; `coluzzii`, `arabiensis`, `funestus`, `melas`, `stephensi` los heredan, `[EP]` (no hay datos comparativos por especie en el estudio ni en la verificación).
*   **[SUPERADO]** el «alcance real de la curva» del Paso 3 (con la máquina actual la hembra pasa 120 h en `BLOOD_FED`…`GRAVID`, así que `reopen_after_min` ya vencía al volver a `HOST_SEEKING`): con B no hay máquina que oculte la curva.

#### C.5.5 Día animal — [SUPERADO]
Aplicaba la misma regla de volumen a la rama `f.animal`. El plan de calibración de picaduras quita esa rama (§7.2); cada aterrizaje es una comida con volumen.

#### C.5.6 Multipicadura en la cascada (D-3.1 a) — [SUPERADO] (segunda ronda de vuelo)
La segunda pasada `fly`/`apply` por ronda, la regla de parada (objetivo, presupuesto diario, tope de 8 comidas por hembra y día) y la pregunta del consumo de presupuesto por aterrizaje (Q3-7) quedan superadas por el bucle por fase de §6.4. Se conserva la asignación de códigos de flujo, aprovechable por §6.4 (B usa el código 8 para el volumen `v` y un código nuevo para el adelgazamiento):

*   **R3-7 y flujos aleatorios:** `stream_of` mezcla `uid`, `día<<20` y `fase+1` por XOR (`mosquito_submodel.cpp:726–731`). Se añade el código de **ronda**: la ronda 0 conserva exactamente los sorteos actuales (paridad bit a bit con el golden), y las rondas ≥ 1 usan `código + 16·ronda`. Códigos: 0–3 vuelo por fase, 7 clase de huésped del día animal (`:779`; también con ronda), 8 volumen `v`, 9 curva de reapertura. `v` y la curva salen de `stream_of` y no del `rng_` compartido, para no alterar la secuencia de transmisión de los escenarios existentes. Tests: paridad de la ronda 0 contra el golden y reproducibilidad con 1 y N hilos.

#### C.5.7 Reabrir la búsqueda sin sitio de oviposición — [SUPERADO]
Hoy, sin charca, la hembra explora 7 días y abandona el lote (P-j). La decisión D-3.8 (desde qué estados puede volar la hembra) queda superada por la propensión continua (§6.3–§6.4): el «más picaduras sin sitio de puesta» emerge sin mecanismo aparte.

#### C.5.8 Reloj de inanición propio (D-3.5, recomendada) — [SE CONSERVA] como `clock_h`
*   Campo `days_unfed` (int16): días **en `HOST_SEEKING`** desde la última ingesta de sangre, parcial o completa. Los días de `BLOOD_FED`, `RESTING`, `EGG_MATURING`, `GRAVID` y `OVIPOSITION_SEEKING` no cuentan. La ingesta lo pone a 0. Mata a `>= host_seeking.starvation_days` (7), sólo en `HOST_SEEKING`, como hoy. `gonotrophic_timer` queda sólo para las duraciones de estado: se retira su incremento en `HOST_SEEKING` (P-f) y `days_unfed` se incrementa en `advance_day` antes de la comprobación de muerte.
*   Sustituye a `days_since_target_reached` del plan madre (que no se reiniciaba con comidas parciales). La recomendación y su respaldo están en D-3.5.

*Diferencia en B:* `clock_h` guarda la hora de la última ingesta **o puesta**, y la muerte por inanición se aplica a toda hembra, no sólo en `HOST_SEEKING` (§6.6, D-6).

#### C.5.9 Lote de huevos y techo (resuelve R3-3) — [SE CONSERVA]
```
huevos = min(egg_batch_max, round(blood_volume_ul × eggs_per_ul))        al ovipositar
```

*   Se elimina `draw_egg_batch` del camino de puesta. Se retiran `egg_batch_n`, `egg_batch_min`, `egg_batch_mean` y `feeding_success_rate` del bloque `gonotrophic`; `egg_batch_max` se conserva y pasa de 170 a **180**.
*   R3-3 (clamp 170 frente a 178): el 170 truncaba los lotes que la fórmula del plan madre predecía (178 con 0,8 µL). Con los valores de C.5.3, un lote de ciclo posterior (≈ 113) queda lejos del techo, y el del primer ciclo (dos comidas ≈ 6 µL ≈ 216) lo alcanza: el primer lote es 180 salvo comidas pequeñas. El techo es físico, no un artefacto del umbral.
*   Q3-9 (comidas después del objetivo) se resuelve con la regla simple: el lote usa `blood_volume_ul` en el momento de la puesta; una ingesta posterior al objetivo (C.5.7) suma hasta el techo.
*   **Retirada de la dependencia térmica (D-3.3 a, recomendada):** el modificador `birth_rate_modifier(T)` ya no se aplica al lote. Consecuencia: `birth_rate.hpp` y `thermal.efd_max_eggs_per_day`, `efd_tmin_c`, `efd_tmax_c` pierden su único lector (`efd_topt_c` lo sigue leyendo `pool_cohort_bank.cpp:328`); se retiran siguiendo el criterio del CHANGELOG del 2026-12-01 (claves sin lector). Si el autor prefiere conservarlas, no es un cambio del Paso 3.
*   **Efecto sobre los nacimientos (a comprobar):** con el techo en 180, el lote deja de ser unimodal: ≈ 108 con una comida típica y 180 cuando se acumulan ≈ 5 µL o más (primer ciclo y ≈ 27 % de los posteriores); la media por puesta es mayor que los 113 usados para calibrar (≈ 130 estimado a mano, `[EP]`). Antes de fusionar se compara huevos por hembra y día con el motor actual (`tools/equilibrium_check.py`) y se documenta la media simulada del lote. Un tope por rendimientos decrecientes (Roitberg y Gordon 2005) sería una alternativa al clamp duro.
*   La retirada de las claves térmicas va en un **commit propio y revertible**, separado del cambio de comportamiento, para poder atribuir regresiones.
*   `pool_search_` llama hoy a `draw_egg_batch_(temp de la celda de la charca)`; se sustituye por el cálculo de arriba.
#### C.5.10 Campos nuevos del SoA — [SUPERADO]
Los tres campos del Paso 3 (`blood_volume_ul`, `reopen_after_min`, `days_unfed`; 10 bytes por mosquito) los sustituyen `blood_ul` y `clock_h` (§6.1; +4 B netos, §6.7). Se conserva el recordatorio de qué va a otros pasos y dónde hay que tocar:

Los tres: `push_back`, `swap_with_last`, `resize`/`trim` en los cuatro sitios que crean adultos (constructor vía `push_adult_`, `seed_scenario`, emergencia desde charcas y el bloque de siembra). `inseminated`, `nights_uninseminated`, `swarm_site_id`, `ovarian_stage`, `gonotrophic_arrest` y `age_days` del plan madre van a los pasos 6 y 8 (C.7). Memoria: 10 bytes por mosquito (≈ 10 MB por millón).

#### C.5.11 Orden de ejecución — [SUPERADO]
Lo sustituye el plan por pasos B0–B8 de §9.

### C.6. Claves de configuración — [PARCIAL]
Superficies: (1) `mal-core/config/model_constants.yaml`, (2) `mal-core/src/mal_core/config_validation.py`, (3) `mal-core/src/mal_core/abm/include/mal_abm_fast/config.hpp` (`GonotrophicCfg` ~398, `SpeciesRow` ~131), (4) `.../abm/src/config.cc` (~1042–1067), (5) `.../abm/src/config_dump.cpp` (~312–321) más el golden de `test_config_engine_golden.cpp`.

**Estado real.** Las claves de sangre ya existen en **cada una de las seis filas de especie** (`coluzzii`, `gambiae_ss`, `funestus`, `arabiensis`, `melas`, `stephensi`): `blood_meal_target_ul`, `first_cycle_target_ul`, `blood_meal_size_ul`, `meal_size_min_ul`, `blood_meal_refractory_days`, `eggs_per_ul`, `arrested_daily_survival` (líneas 80–86, 115–121, 150–156, 185–191, 221–227, 256–262). No son claves globales nuevas. El plan madre habla de "constante global" en algunas tablas: la fila manda. La validación ya exige `first_cycle_target_ul > blood_meal_target_ul` (`config_validation.py:508`).

*Estado frente a §6.9.* Se conservan los valores de `blood_meal_target_ul`, `first_cycle_target_ul`, `blood_meal_size_ul`, `blood_meal_size_sigma_log`, `meal_size_min_ul`, `eggs_per_ul`, `egg_batch_max`, `oviposition.seed_batch_eggs`, la retirada de `feeding_success_rate`, `egg_batch_n/min/mean` y de las claves térmicas del lote, y la retirada de `blood_meal_refractory_days`. **[SUPERADAS]** `postprandial_reopen_h/p` (las sustituyen `postprandial_start_h/end_h`) y `probing_success_rate` (no se crea).

| Clave | Ubicación | Acción | Valor | Tier |
|---|---|---|---|---|
| `blood_meal_target_ul` | fila | valor | 2,5 | EP derivado |
| `first_cycle_target_ul` | fila | valor | 5,0 | EP derivado |
| `blood_meal_size_ul` | fila | valor; el comentario pasa a "mediana" | 3,0 | EP |
| `blood_meal_size_sigma_log` | fila | **nueva** | 0,30 | EP (laboratorio 0,27 CV, Knöckel 2013 P) |
| `meal_size_min_ul` | fila | valor | 0,3 | EP |
| `blood_meal_refractory_days` | fila | **retirada** | — | sustituida por la curva |
| `postprandial_reopen_h` | fila | **nueva** (lista de 4) | [24, 40, 48, 72] | P (Takken 2001), EP fuera de *gambiae* s.s. |
| `postprandial_reopen_p` | fila | **nueva** (lista de 4) | [0.0, 0.07, 0.27, 0.68] | idem |
| `eggs_per_ul` | fila | valor | 36 | EP calibrado (R3-1) |
| `probing_success_rate` | fila | **nueva si D-3.9 (a)** | 0,9 (*funestus* 0,7) | EP |
| `gonotrophic.egg_batch_max` | global | valor | 180 | P (Yaro 2006) |
| `gonotrophic.feeding_success_rate`, `egg_batch_n`, `egg_batch_min`, `egg_batch_mean` | global | **retiradas** | — | P-c, P-g, P-h |
| `oviposition.seed_batch_eggs` | `oviposition` (nombre propuesto) | **nueva** (D-3.7 a) | 120 | A (hereda el `egg_batch_mean` actual; sin relación con la sangre) |
| `thermal.efd_max_eggs_per_day`, `efd_tmin_c`, `efd_tmax_c` | `thermal` | **retiradas si D-3.3 a** | — | sin lector |

*   **Versión:** `version: 4` → `5` en el YAML, entrada en `mal-core/config/model_constants-CHANGELOG.md` (retiradas, claves nuevas, la corrección de la línea 84 y la **revocación** de la retirada de `probing_success_rate` si D-3.9 (a)), y regenerar el golden y `docs/concepts/generated/` con `tools/gen_concepts_values.py`.
*   **Validación nueva:** listas `postprandial_reopen_*` de igual longitud, `h` creciente, `p` en [0,1] y no decreciente; `blood_meal_size_sigma_log >= 0`; `egg_batch_max >= 1`. La invariante `min <= mean <= max <= n` se elimina.
*   `meals_per_cycle_mean`: no se crea (H).
*   `mort_cap` (`model_constants.yaml:325`) no interviene en el Paso 3; no se toca.
### C.7. Límite con el Paso 6 (estación seca) y el Paso 8 (machos) — [PARCIAL]
**Se queda en el Paso 3:** enum (retirar `MATE_SEEKING`; `ARRESTED` sólo con D-3.11 b), volumen, umbrales, reset, curva, reloj `days_unfed`, lote con techo, multipicadura, claves de sangre.

**Pasa al Paso 6 (diferido por el autor, sólo conceptual):** `ARRESTED` y sus transiciones, `gonotrophic_arrest`, `ovarian_stage`, `age_days` (Q3-8), `gonotrophic_arrest_prob_dry`, `aestivation_supported` y la curva térmica de supervivencia en arresto. Las claves por fila `arrested_daily_survival` y `aestivation_supported` ya existen en el YAML y no se tocan. El Paso 3 **no depende** del Paso 6.

**Pasa al Paso 8:** `inseminated`, `nights_uninseminated`, `swarm_site_id`, el apareamiento que sustituye a `MATE_SEEKING`, el estado de los machos (hoy `TENERAL`, no se toca).

*Marcas.* **[SUPERADO]** que `ARRESTED` y el retiro de `MATE_SEEKING` sean parte del enum del Paso 3 (§7.5): el arresto sería una propiedad (`ovarian_arrest`) y `MATE_SEEKING` una etiqueta del Paso 8. **[SE CONSERVA]** el reparto: estación seca al Paso 6 (diferido), inseminación y enjambres al Paso 8.

### C.8. Archivos que tocan — [PARCIAL]
#### C.8.1 Archivos (verificados contra el código el 2026-12-03)
Las filas de enum, SoA, `viz_tx.cpp`, `debug_parquet_writer.cpp`, `test_gonotrophic.cpp` y la segunda ronda se sustituyen por el mapa de §3.5; el resto (configuración, lote, parser de escenarios, ledger, `tools/`, documentación) **[SE CONSERVA]**.

| Fichero | Cambio |
|---|---|
| `mal-core/src/mal_core/abm/include/mal_abm_fast/gonotrophic_cycle.hpp` | Enum (C.5.1), `GonotrophicParams`, `ceil` en `BLOOD_FED`, caso `ARRESTED` sólo con D-3.11 b |
| `.../include/mal_abm_fast/mosquito_state.hpp` | Tres campos (C.5.10) |
| `.../src/mosquito_submodel.cpp` | `cascade_feeding_pass` (regla, ronda extra, día animal), `advance_day` (inanición, reset), `pool_search_` (lote), `push_adult_`/`swap`/`resize`, `stream_of`, retirada de `draw_egg_batch` |
| `.../include/mal_abm_fast/mosquito_submodel.hpp` | Declaraciones (`draw_egg_batch`, `:51,187`) |
| `.../include/mal_abm_fast/species_params.hpp`, `src/species_params.cpp` | Sólo el espejo heredado `gonotrophic_days` (`species_params.hpp:69–73`); no tiene claves de sangre. Las filas se cargan en `config.hpp:185–198`, `config.cc:703–723` y `config_dump.cpp:133–146` |
| `.../include/mal_abm_fast/config.hpp`, `src/config.cc`, `src/config_dump.cpp` | `GonotrophicCfg`, `SpeciesRow`, carga, volcado; retirada de claves |
| `.../include/mal_abm_fast/birth_rate.hpp` y `wire.hpp` (comentario línea 127) | Retirar si D-3.3 a |
| `.../src/pool_runtime.cpp:199` | Lee `oviposition.seed_batch_eggs` |
| `.../src/seeding.cpp:340–344`, `include/mal_abm_fast/seeding.hpp:73` | Parser: `blood_volume_ul`, `cycles_completed` en agentes; sin `ARRESTED` |
| `.../src/viz_tx.cpp:609–625` (`case MATE_SEEKING` en :612), `src/debug_parquet_writer.cpp` (`case MATE_SEEKING` en :25: rompe la compilación con `-Wswitch` si no se quita) | Quitar el caso; campos de volumen en el Parquet de depuración (Q3-11) |
| `.../include/mal_abm_fast/bite_ledger.hpp:33` (y su `.cpp` y consumidores) | `BiteEvent` gana volumen de la comida y volumen acumulado (C.5.2) |
| `mal-core/src/mal_core/habitat/config.py:73` | Lista `blood_meal_refractory_days` como clave de fila: actualizar |
| `mal-core/config/model_constants.yaml`, `model_constants-CHANGELOG.md`, `mal-core/src/mal_core/config_validation.py` | Sección 6 |
| `.../tests/test_gonotrophic.cpp:79–110,127–132,142–148,482–485`, `test_mosquito_submodel.cpp:224–245` (`draw_egg_batch`), `test_scenario_seeding.cpp:380–385` (esperaba que `MATE_SEEKING` se rechazara) y `:543–545`, `test_config.cpp:10,262–270,312–315` (incluye `birth_rate.hpp`, prueba `egg_production_rate`), `test_config_engine_golden.cpp`, `mal-core/tests/test_config_validation.py:120,498,548` | Tests nuevos y ajustes |
| `.../tests/scenarios/E03.json`…`E06.json`, `E11.json`, `catalog.yaml`, `test_scenarios.py`; reescritura de la expectativa de E01 (D-3.5) | Sección 9 |
| `tools/equilibrium_check.py:62–63`, `tools/check_no_constants.sh:93` (`check_absent` sobre `birth_rate.hpp`) y `:98`, `tools/gen_concepts_values.py:67` | Consumen claves o ficheros retirados |
| `mal-core/src/mal_core/config_validation.py:281–283,458,508,745–753,771–776` | Validación `thermal.efd_*`, invariante `egg_batch_*`, claves por fila |
| `.../src/seeding.cpp:713–714` | Segundo parser de estado por nombre |
| `docs/concepts/abm/odd-2010-malariasentinel.tex` (línea 341 y lote de huevos, curva, reloj) y `docs/concepts/generated/` | Mismo PR (AGENTS.md) |

#### C.8.2 Conflictos con los pasos 6, 2c, 2d y 8 — [SUPERADO]
La tabla de conflictos y el orden de merge propuesto (Paso 3 → 2c → 2d → 8) quedan superados por D-9 y por §7.2–§7.3: el 2c se reformó como calibración de picaduras y el Paso 3 está aplazado.

### C.9. Escenarios y criterios de aceptación — [SE CONSERVA]
Regla del autor: el criterio de E03–E06 y E11 es una **afirmación de la literatura comprobable**, no un valor interno. Cada uno indica su fuente, el nivel de verificación y qué parte es sólo mecánica. Los cálculos a mano se hicieron con una simulación Monte Carlo (400 000 réplicas) y una comprobación analítica independiente; deben repetirse con el código real.

**Valores de partida para los cálculos:** mediana 3,0 µL, σ_log 0,30, umbral posterior 2,5 µL, umbral del primer ciclo 5,0 µL.

| Fracción acumulada que alcanza el umbral tras k comidas | k = 1 | k = 2 | k = 3 | comidas medias |
|---|---|---|---|---|
| Primer ciclo (5,0 µL) | 4,4 % | 83,1 % | ≈ 100 % | 2,12 |
| Ciclos posteriores (2,5 µL) | 72,9 % | ≈ 100 % | ≈ 100 % | 1,27 |

#### C.9.1 E03 — Multipicadura

*   **Criterio de la literatura `[P]` (propuesto, recomendada)**: la fracción de hembras con más de una comida humana en un ciclo gonotrófico está entre **11 % y 26 %**. Fuentes: Scott et al. 2006 (11 % *gambiae*, 14 % *funestus*, Kenia); Norris et al. 2010 (18,9 % *arabiensis*, infraestimado 3–5 puntos por el método de tres alelos); Das et al. 2017 (23,2 % *funestus*, 25,7 % *gambiae* s.s., Zambia). Verificado: Norris (resumen); Scott y Das desde los archivos del repo, no reverificados.
*   **Población evaluada:** hembras en ciclos posteriores al primero (`cycles_completed >= 1`), una cuenta por ciclo; el primer ciclo (≈ 96 % con ≥ 2 comidas por diseño) se excluye porque los estudios son de hembras paras.
*   **Qué miden y qué no:** comidas de **distintos humanos** por genotipado; no miden picaduras por noche ni interrupciones. El modelo cuenta cualquier segunda comida, así que su cifra es una cota superior de la medida.
*   **Cálculo con los valores propuestos:** 27,1 % de las hembras de ciclos posteriores necesitan una segunda comida (`k ≥ 2`), 1,1 puntos por encima de 26 %. Con σ_log = 0,45 sería 34 %. **Hallazgo: el criterio falla por poco con los valores del estudio**; el autor decide si ajustar (la razón umbral/mediana) o ampliar la banda con la corrección de Norris (hasta ≈ 29–31 %). Se publica como `report` con la banda hasta que se decida; no se cierra como `gate` (D-3.6).
*   **Parte mecánica (`gate`)**: con `overrides` mediana = 1,0 µL, σ = 0 y `probing_success_rate` = 1 (o sin sonda), toda hembra sembrada en `HOST_SEEKING` con `cycles_completed = 0` hace exactamente **5** picaduras **hasta su primer `BLOOD_FED`** (`1,0 × 5 >= 5,0`); se cuentan sólo los eventos anteriores a ese cambio de estado (el ciclo siguiente queda fuera), y el ledger muestra un evento por picadura con el volumen acumulado: 20 hembras → 100 eventos, condicionado a que el presupuesto de vuelo lo permita en `days: 10` (Q3-7). Si D-3.9 mantiene la sonda con `p < 1`, el recuento pasa a negativo-binomial y se fija `p = 1` por `overrides`.

#### C.9.2 E04 — Una sola comida no arranca el ciclo de una hembra virgen

*   **Criterio `[P]` (recomendada)**: tras **una** comida, ninguna hembra virgen/recién emergida desarrolla huevos: **0/32** (Charlwood 2003, Tabla 5, *An. gambiae* forma M, São Tomé, vírgenes de pupas de campo, disecadas 24–48 h tras la comida; el texto dice que muchas "parecían alimentadas hasta la repleción"). Cota superior unilateral al 95 % para 0/32: 8,9 %. Verificado con el texto completo (PMC161788).
*   **Prueba:** N = 200 hembras sembradas en `HOST_SEEKING` con `cycles_completed = 0` y `blood_volume_ul = 0`; criterio: la fracción cuya **primera** picadura deja `blood_volume_ul >= first_cycle_target_ul` es ≤ 8,9 %.
*   **Cálculo a mano:** `P(una comida ≥ 5,0 µL) = 4,4 %` → esperado 8,8 ± 2,9 de 200; límite 17,8 → `P(≥ 18) ≈ 0,1 %`. Pasa con σ_log = 0,30; con σ_log = 0,5 sería 15 % y fallaría.
*   **Límite del criterio:** son vírgenes de laboratorio; Lyimo y Takken 1993 dan 21 % de pre-grávidas en campo y 92,6 % en vírgenes (resumen, `[P]`). Se redacta "virgen o recién emergida", no "toda hembra".
*   **Parte mecánica**: hembra con `blood_volume_ul` = 1,0 sembrado y comida σ = 0 de 3,0 µL: 4,0 < 5,0, sigue en `HOST_SEEKING` tras la primera picadura (el evento lo registra); con D-3.1 puede volver a picar esa noche y arrancar el ciclo en la segunda (la expectativa v1 "sigue en `HOST_SEEKING` esa noche" ya no vale).

#### C.9.3 E05 — Lote ligado al volumen, con techo

*   **Criterio `[P]` cualitativo + `[EP]` cuantitativo:** no hay pendiente verificada de huevos por µL (Briegel 1990, Hogg 1996 y Sangaré 2013 sólo con resumen, sin pendiente; Roitberg y Gordon 2005 da rendimientos decrecientes de la fecundidad con el peso de la comida, `[P]` cualitativo). Criterio publicable: el lote medio de hembras que completan el ciclo con una comida está entre **101 y 186 huevos** (Nkahe 2020 laboratorio 111,67; Yaro 2006 campo 162,0–186,3; Yaro 2012 101–173 según estación; los últimos desde archivos del repo, no reverificados).
*   **Cálculo:** `36 × 3,14 = 113` → dentro. Con mediana 3,0 y σ = 0: 108.
*   **Parte mecánica (`gate`)**: dos hembras con σ = 0, mediana 3,0: A sembrada con 2,0 µL (parcial) → 5,0 → lote `min(180, 180) = 180`; B sembrada con 0 y `cycles_completed >= 1` → 3,0 → lote 108; una tercera sembrada con 4,0 µL y `cycles_completed >= 1` pica 3,0 → 7,0 µL → 252 → **180** (techo). Se compara por hembra, `huevos = min(180, round(v × 36))`, sin cociente entre lotes.
*   Riesgo: con proporcionalidad estricta sin techo el primer lote sería ≈ 216; la literatura (Yaro 2006) no lo respalda, de ahí el techo.

#### C.9.4 E06 — Primer ciclo necesita más de una comida

*   **Criterio `[P]` (recomendada, parcial)**: (i) tras una comida arranca ≤ 8,9 % (0/32); (ii) tras tres comidas arranca ≥ 70 % (10/14 = 71 % en estadio V, 12/14 en ≥ II); y como **`report`** (iii) tras dos comidas, 16 % (≥ III, 8/50) a 50 % (≥ II, 25/50). Fuente: Charlwood 2003, Tabla 5; confirmada con el texto completo. Campo, Ghana: comidas los días 2 y 4 antes de la primera puesta (Charlwood 2012; resumen; inferido por correlaciones, `[P]` de calidad media).
*   **Cálculo con los valores propuestos:** (i) 4,4 % pasa; (ii) ≈ 100 % pasa; (iii) 83 % **queda fuera** de 16–50 %. Con umbral 6,0 µL: 1,1 % / 54 % / 99,3 %; con 6,5 µL: 0,5 % / 39 % / 98 %.
*   **Por qué (iii) es `report` y no `gate`:** la Tabla 5 disecó 24–48 h tras la comida; el estadio ovárico depende del tiempo transcurrido, no sólo del volumen, y Charlwood no define qué estadio equivale al "arranque" del modelo (la correspondencia es una decisión del autor). El modelo no tiene estadios foliculares.
*   Sustituye la expectativa del plan madre ("dos comidas, 0,8 µL"), incompatible con 0,3 µL de comida (necesitaba tres).

#### C.9.5 E11 — Inhibición tras la comida

*   **Criterio `[P]` (recomendada)**: ninguna hembra busca huésped antes de 24 h tras alcanzar el umbral (0 % a 3 y 24 h, Takken et al. 2001, *An. gambiae* s.s., olfactómetro con olor de mano, 5 días, clase de talla grande; resumen confirmado), y la reapertura crece con el tiempo (7 % a 40 h, 27 % a 48 h, 68 % a 72 h) como **`report`**, porque es una sola fuente de laboratorio y los controles variaron entre 35 y 67 %.
*   **Tensión con la literatura:** Klowden y Briegel 1994 describen búsqueda residual durante la maduración en *Anopheles* (resumen del repo, no reverificado por este documento). Con la curva (0 hasta 24 h) el modelo no reproduce esa búsqueda temprana: límite declarado.
*   **Qué se puede probar:** con `aquatic = []`, la hembra queda en `OVIPOSITION_SEEKING` (D-3.8 b o c) sin lote que depositar; con D-3.8 (a) el escenario se reduce a una prueba unitaria de la función `p(h)` (valores en 24, 40, 48, 72 h) porque la hembra no vuela antes de 5 días (P-l). Con (c) la prueba es poblacional: la primera picadura posterior al objetivo ocurre a `h >= 24` en el 100 % de las hembras (`gate`), y la fracción acumulada por fase se compara con la curva (`report`).
*   La expectativa del plan madre (12 h) y su banda quedan retiradas.

#### C.9.6 Propiedad "pica varias veces en la vida, más si no hay dónde ovipositar"

*   Varias comidas a lo largo de la vida: `[P]`. Ciclos de ≈ 2,3–2,65 d en campo (Charlwood 2003 y 2012); comidas múltiples en una fracción de ciclos (arriba, C.9.1). Se mide con las picaduras por hembra en `days: 10` frente a la expectativa de `cycle_duration`: ver D-3.10 (con el ciclo actual de ≈ 5 d el modelo da menos del doble de lo medido).
*   Más picaduras sin sitio de oviposición: **no hay prueba directa publicada** (búsqueda en PubMed sin resultado; Chisulumi et al. 2022 no mide recebo; la cadena indirecta —el huésped se reabre con huevos maduros, Takken 2001— es `[EP]`). No se fija banda; el criterio es "la propiedad no está contradicha": con `aquatic = []`, el número de picaduras por hembra es mayor que con charcas accesibles (sentido, no magnitud).

*Marcas.* **[SE CONSERVAN]** los criterios de literatura de E03, E04, E05 y E06 y sus cálculos a mano (§6.8, §7.6). E11 **[PARCIAL]**: la afirmación de literatura y la tensión con Klowden y Briegel 1994 se conservan; «qué se puede probar» (dependiente de D-3.8) queda superado por la prueba de la rampa de §7.6 (2). Las partes mecánicas que usan `probing_success_rate` o `OVIPOSITION_SEEKING` se reescriben con las propiedades de B.

### C.10. Riesgos del Paso 3
Se conservan los riesgos que siguen vigentes. **[SUPERADOS]**: R3-4 (ventana 12 h frente a la evidencia: la sustituye la rampa), R3-6 (vuelo por fases de inicio fijo), R3-7 (colisión de sorteos en la segunda ronda), R3-8 y R3-9 (claves retiradas y reset: incluidos en §9), R3-10 (`ARRESTED` sin caso en un `switch`), R3-12 (intervalo ≈ 5 d: resuelto por construcción, §6.10) y R3-16 (curva sin efecto con D-3.8 (a)).

| # | Riesgo | Gravedad | Estado |
|---|---|---|---|
| R3-1 | Circularidad de `eggs_per_ul` | media | **Resuelto en lo que depende del plan** (C.5.3; `eggs_per_ul` sigue `[EP]`): el 223 no estaba calibrado con volumen; sólo importan las razones; `eggs_per_ul` = 36 se calibra con Nkahe (`[EP]`, sin volumen medido) y la mediana de comida |
| R3-2 | Inanición 7 d frente a "día 3" (E01) | media | Parcialmente resuelto: D-3.5 (recomendada) y Q3-14 |
| R3-3 | Clamp 170 frente a 178 | alta | **Resuelto** (C.5.9): techo 180 `[P]` Yaro 2006 |
| R3-5 | Multipicadura la misma noche frente a intervalos de 6–24 h (Briegel y Hörler 1993, *An. albimanus*) y supresión de Takken | media | **Cerrado por el autor (D-3.1 a)**; matiz: la supresión de Takken es posterior a una comida **completa**; la evidencia sobre comidas parciales es de otras especies (Klowden y Lea 1978, *Aedes*, archivo del repo, no reverificado) |
| R3-11 | **`probing_success_rate` retirada el 2026-12-01** (CHANGELOG línea 84; el validador la rechaza por `extra="forbid"`) | alta | D-3.9: reintroducirla es una revocación explícita |
| R3-13 | Cifras del estudio no verificadas | media | C.13.1: el 3 µL (Takken 2024) sin base primaria; "rango 2–10 µL" no está en Takken 2024; "9–12 µL" es de *An. atroparvus*; 7/27/68 % de Takken confirmados (el 67 % era una confusión); autores de Uehara 2026 confirmados (Uehara, Dong, Duvall); lotes de *funestus* no verificables |
| R3-14 | Primer ciclo: 83 % con dos comidas frente a 16–50 % de laboratorio | media | D-3.6 |
| R3-15 | E03: la fracción de comidas múltiples (27 %) supera la banda 11–26 % por 1,1 puntos | media | D-3.6 |

### C.11. Decisiones del Paso 3 — [PARCIAL]
Las marcadas **RECOMENDADA** vienen de investigación y se presentan para revisión del autor (regla EGM 13). D-3.3, D-3.5, D-3.6 y D-3.12 siguen **abiertas** y se conservan completas; D-3.8, D-3.9, D-3.10 y D-3.11 están **[SUPERADAS]** y se resumen.

#### D-3.3 — ¿Sobrevive el modificador térmico de la EFD en el lote? (investigada)

Evidencia (agente de investigación, 2026-12-03; fuentes en `papers/anopheles-dynamics/`):

*   EFD es una **tasa** (huevos por hembra por día; Villena et al. 2022, *Ecology*, texto completo, `[M]`), no un tamaño de lote. Shapiro et al. 2017 usan la picadura como inverso del ciclo gonotrófico y encuentran que acorta con T (0,193 d⁻¹ a 21 °C, 0,421 d⁻¹ a 34 °C; *An. stephensi*). Aplicar EFD(T) al lote **cuenta la temperatura dos veces** si el ciclo también depende de T (inferencia `[A]`).
*   La curva de EFD del motor (Mordecai 2013) no es una medida de huevos por oviposición en *Anopheles*: el texto de Mordecai no se pudo leer; Shapiro 2017 atribuye la fecundidad de esa curva a *Aedes albopictus* (cita secundaria). Villena 2022 la rehizo con *An. gambiae* y *An. stephensi* y declara la curva muy incierta por debajo de ≈ 20 °C.
*   El lote lo fija el tamaño corporal y la sangre: Lyimo y Takken 1993 (*An. gambiae*, resumen). Un efecto térmico llegaría vía la temperatura larval, no la de la charca al ovipositar.
*   Evidencia directa de T sobre el lote en *Anopheles*: escasa (Phasomkusolsil 2011, dos temperaturas, *An. dirus*, resumen) y de signo opuesto al de una curva creciente hasta 25 °C.
*   La temperatura sí acorta la duración del ciclo en *An. gambiae* (Afrane et al. 2005, Kenia, resumen).

*   **(a) Sin modificador** — **RECOMENDADA.** `huevos = min(egg_batch_max, round(v × eggs_per_ul))`. Ventajas: coherente con la fisiología (el lote depende de sangre y talla), una sola dependencia térmica posible (el ciclo, trabajo futuro N6), menos claves. Desventajas: el modelo pierde la sensibilidad térmica de la fecundidad; si se quería conservar la caída de población a T extremas (> 30 °C, < 18 °C), habría que sustituirla por mortalidad dependiente de T (Christiansen-Jucht 2014, resumen). Falla cuando: se exige reproducir el efecto térmico observado en poblaciones sin otra vía.
*   **(b) Con modificador** `× birth_rate_modifier(T)` sobre el lote. Ventajas: conserva la dependencia actual. Desventajas: curva que mezcla ciclo y lote, derivada de datos de *Aedes*, incierta a baja T; el lote deja de ser proporcional a `v`. Sólo defendible si el ciclo no depende de T y se declara que EFD(T) es un proxy de toda la dependencia térmica. Falla cuando: se añada T al ciclo (doble conteo).
*   **(c) Efecto térmico en la duración del ciclo.** Mejor vía si se quiere T; respaldo cualitativo en Afrane 2005 y Shapiro 2017, sin función cuantitativa verificada para *An. gambiae* (Shapiro es *An. stephensi*). Fuera del alcance del Paso 3.

No verificado: Mordecai 2013 en primera mano, Bayoh y Lindsay (fecundidad), Lunde 2013, Paaijmans 2013.

#### D-3.5 — ¿Qué reloj mata por inanición? (investigada)

Evidencia (agente de investigación, 2026-12-03):

*   Hembras *An. gambiae* de laboratorio sin sangre ni azúcar, con agua: media 3,8 ± 0,1 d (n = 149, 18–31 °C, mediana 3 d; Manda et al. 2007, texto completo, `[P]`) y 1,8 d (Gary y Foster 2004, resumen, `[P]`). Con azúcar 17–24 d. La literatura da **2–4 d**, no 7, para una hembra sin ninguna ingesta; 7 es un techo.
*   No hay dato para hembras que ya ingirieron sangre y luego pasan hambre (`[no verificado]`).
*   Una hembra que digiere sangre no toma azúcar durante ≈ 2 días (Gary y Foster 2006, resumen); con sangre diaria y sin azúcar la media fue 16,2 d (Straif y Beier 1996, resumen). Una comida parcial aporta energía aunque no cierre el ciclo (Briegel y Hörler 1993; Takken 1998): que la parcial reinicie la inanición es **inferencia** de esos mecanismos, ningún estudio la mide.
*   En campo las hembras alternan sangre y algo de azúcar (Beier 1996; Omondi 2022; Stone 2012): la inanición pura es el caso extremo.

*   **(a)** Reloj con reinicio **sólo por comidas que alcanzan el objetivo** (días en `HOST_SEEKING`, o `gonotrophic_timer` como hoy). Ventaja: menor cambio. Desventaja: ignora la energía de una parcial: una hembra con tres parciales moriría igual; con `gonotrophic_timer` además mezcla duración de estado e inanición. Falla cuando: las parciales son frecuentes (primer ciclo).
*   **(b)** Días desde la última comida que alcanzó el objetivo, **en cualquier estado**. Ventaja: un reloj. Desventaja: cuenta días en que no está limitada de energía; una hembra de ciclo largo (5–7 d, P-l) llega a `HOST_SEEKING` con el reloj casi agotado.
*   **(c) Reloj propio `days_unfed`** — **RECOMENDADA**: cuenta días en `HOST_SEEKING` y se reinicia con **cualquier** ingesta de sangre; `starvation_days` queda en 7 (techo). Ventaja: separa inanición y ciclo; una parcial cuenta como ingesta. Desventaja: el 7 sigue por encima de la media de laboratorio (2–4 d) para una hembra recién emergida sin ingesta; una mortalidad creciente entre los días 2 y 7 sería más fiel y es una decisión de modelado, no un dato (Q3-14). Invariante a probar: una hembra que sólo alterna `OVIPOSITION_SEEKING` sin charca no acumula `days_unfed` (hasta el abandono a los 7 d). Falla cuando: se quiera que la inanición de una teneral sin ingesta coincida con 2–4 d.

Consecuencia para E01/E02: la expectativa de E01 ("entrada en inanición el día 3") queda, con (c) y `starvation_days` = 7, sin respaldo en el motor; se propone reescribirla como "sin ingesta, sigue viva el día 3 y muere el día 7". E02 ("no muere antes del día 7") se mantiene. **Resuelto 2026-12-22:** E01 se sustituyó por E01A y E01B (`individualization-and-movement.md` §13.3.1); ya no hay expectativa de inanición el día 3.

#### D-3.6 — Criterios de E03–E06 y E11 (investigada) y valor del umbral del primer ciclo

Criterios propuestos en la C.9 (recomendados). Lo que queda para el autor:

*   **(a) Valores del estudio** (primer ciclo 5,0 µL, σ_log 0,30): E04 y la parte (i)–(ii) de E06 pasan; (iii) de E06 (2 comidas: 83 % frente a 16–50 %) y E03 (27 % frente a 11–26 %) quedan en `report` con la brecha declarada. Ventaja: los valores salen del estudio y de Charlwood 2012 (comidas los días 2 y 4). Desventaja: dos criterios de literatura no se cumplen del todo. Falla cuando: el autor exige que los dos pasen como `gate`.
*   **(b) Subir el primer ciclo a 6,0–6,5 µL** (σ_log 0,30): E06 pasa entera (1,1 %/54 %/99,3 % con 6,0; 0,5 %/39 %/98 % con 6,5). Ventaja: cumple la banda de laboratorio. Desventaja: 61 % de los primeros ciclos necesitan tres comidas con 6,5 µL, frente a las dos comidas inferidas en Ghana; la banda de Charlwood confunde tiempo y volumen. Falla cuando: se contrasta con Charlwood 2012.
*   **(c) Criterio "≥ 2 comidas"** sin banda: pierde precisión; no mide el umbral.

Recomendación de la investigación: **(a) con los criterios (i), (ii) como `gate` y (iii), E03 como `report`**, a revisar por el autor.

#### D-3.8 — ¿Desde qué estados puede volar la hembra a picar tras alcanzar el umbral? — [SUPERADA]
Opciones: (a) sólo desde `HOST_SEEKING` (como hoy), (b) además desde `OVIPOSITION_SEEKING`, (c) desde cualquier estado posterior a la comida con `p(h)`. La sustituye la propensión continua de §6.3–§6.4, que abre la cascada a toda hembra y modula la probabilidad de volar sin estados.

#### D-3.9 — ¿Se reintroduce `probing_success_rate`? — [SUPERADA]
La retiró el CHANGELOG el 2026-12-01 por no tener lector y el validador la rechaza. Las cifras publicadas (0,89–0,95, laboratorio) son éxito por oportunidad de alimentación, no por sondeo; el valor por especie (0,9; *funestus* 0,7) era `[EP]`. El diseño B no la reintroduce (§6.8). Si una intervención futura bloquea la picadura (ITN), habrá que representar la defensa del huésped por otra vía.

#### D-3.10 — Intervalo entre comidas del modelo (≈ 5 d frente a 2,0 d y 2,3–2,65 d medidos) — [SUPERADA]
Las opciones eran (a) no cambiarlo, (b) colapsar las transiciones de un paso, (c) reinterpretar `cycle_duration_days` como intervalo total (doble conteo con la búsqueda de charca). B lo resuelve por construcción (§6.10); `cycle_duration_days` pasa a ser maduración desde la última ingesta (D-11 (a)). El hallazgo P-l (C.3) sigue siendo el diagnóstico de partida.

#### D-3.11 — ¿Se añade `ARRESTED` al enum? — [SUPERADA]
Se recomendaba no añadirlo (el autor difirió el Paso 6); con B no hay enum guardado.

#### D-3.12 — ¿Volumen continuo o recuento de comidas? (sin recomendación; propuesta del revisor de diseño)

*   **(a) Volumen continuo** (este documento): lognormal, umbral en µL, lote ∝ volumen. Ventaja: el lote y E05 dependen del volumen; una comida parcial es un valor. Desventaja: 5–6 claves en µL cuyo valor absoluto es convención (R3-1); más campos y tests.
*   **(b) Recuento de comidas:** al arrancar el ciclo se sortea `meals_needed` (1 o 2; q distinta en el primer ciclo, de Charlwood 2003 y Norris 2010) y se cuenta `meals_taken` (uint8); lote ∝ comidas, mismo techo. Ventaja: sin lognormal, σ, `meal_size_min_ul` ni float acumulado; mismos criterios de literatura de E03, E04, E06. Desventaja: se pierde la proporcionalidad continua con el volumen (E05) y la comida parcial no tiene tamaño; los umbrales en µL del estudio no se usan.
### C.12. Preguntas abiertas del Paso 3
Se conservan las que siguen vigentes. **[SUPERADAS]**: Q3-6 (`HOST_APPROACH` y `PROBING`), Q3-7 (presupuesto de vuelo por aterrizaje), Q3-8 (`age_days`; B activa `stage_age`, D-5), Q3-10 (versión del esquema: 5, §6.9), Q3-11 y Q3-12 (Parquet y parser: pasos B3 y B4) y Q3-17 (retirar la curva).

*   **Q3-1 — σ_log del volumen en campo.** 0,30 sale del CV de laboratorio (27 %, Knöckel 2013); el estudio sugiere 0,40–0,45 en campo `[EP]`. Con 0,45 sube la fracción de comidas múltiples (34 %) y la del primer ciclo con una comida (12,8 %: viola 0/32).
*   **Q3-2 — Valor absoluto del volumen.** Medidas primarias verificadas: 5,7 ± 1,53 µL (*An. gambiae* G3, membrana, Knöckel 2013); 1,65–1,84 µL (G3L, Lukenge 2024); 4,2 µL (*An. stephensi*, Graumans 2023); 3–4 µL (*An. coluzzii* en piel humana, Konopka 2026, archivo del repo). `blood_meal_target_ul` y `meal_size_min_ul` siguen `[EP]`.
*   **Q3-4 — Interpretación absoluta o relativa de la curva de Takken** (C.5.4).
*   **Q3-5 — Valores por especie:** la curva, `eggs_per_ul`, `egg_batch_max` y las razones de comida se heredan de *coluzzii* o *gambiae* s.s.; el 90 de techo y la sonda 0,7 de *funestus* del estudio no se pudieron verificar (el estudio cita PMC7955623 y un artículo de 2026 de *Parasites & Vectors*, ninguno abierto).
*   **Q3-13 — Test de P-l:** un test que mida los días entre dos comidas de una hembra con `aquatic` inmediato.
*   **Q3-14 — Inanición de una teneral:** ¿mortalidad creciente entre los días 2 y 7 en vez de umbral duro? (D-3.5).
*   **Q3-15 — Qué estadio ovárico equivale al "arranque"** del modelo, para comparar con Charlwood 2003.
*   **Q3-16 — Registrar las fuentes nuevas** en `papers/README.md` y `papers/REFERENCES.md` (no se tocaron en este paso) y citarlas en la documentación al implementar; la PR #64 rediseña el corpus.

### C.13. Literatura y verificación — [SE CONSERVA]
#### C.13.1 Verificación de las afirmaciones clave del estudio del autor

| # | Afirmación | Veredicto | Valor verificado | Fuente (nivel) |
|---|---|---|---|---|
| 1 | "3 µL de media" por comida (Takken, Charlwood y Lindsay 2024, *Malar J* 23:161) | frase confirmada; **cifra sin base primaria**; "rango 2–10 µL" **no está** en esa revisión (viene de Briegel y Rezzonico 1985, *An. stephensi*) | la frase cita un estudio de termografía (Lahondère y Lazzari 2012) cuyo resumen no da volumen | PMC11112813 (texto parcial) |
| 2 | Knöckel 2013: 5,7 ± 1,53 µL | confirmada | *An. gambiae* G3, hemoglobinometría, membrana, hematocrito 40 % | PMC3643899 (texto completo) |
| 3 | Charlwood 2003: 1 comida 0/32; 2 comidas 8/50 (≥ III), 25/50 (≥ II); 3 comidas 10/14 (V) | confirmada, con matiz (vírgenes de laboratorio, disecadas 24–48 h tras comer) | Tabla 5 | PMC161788 (texto completo) |
| 4 | Charlwood 2012: comidas los días 2 y 4, luego cada 2,65 ± 0,17 d | confirmada; **inferida por correlaciones cruzadas**, muestra mayoritariamente forma M, no un ciclo medido | 1 787 disecadas de 15 431 | PMID 22092441 (resumen) |
| 5 | Takken 2001: 0 % a 3 y 24 h, 7 % a 40 h, 27 % a 48 h, 68 % a 72 h | confirmada; el estudio "corrige" a 67 %: **error del estudio** (67 % = máximo de controles; 66,7 % = fracción en estadio V) | controles 35–67 % | PMID 11119776 (resumen) |
| 6 | Uehara 2026: supresión ≥ 72 h | parcial: el diseño sólo mide 24, 48 y 72 h | autores: Uehara, Dong, Duvall | PMC13234290 (texto completo) |
| 7 | Nkahe 2020: 111,67 ± 5,36 huevos, sin volumen | confirmada con el resumen interno del repo | 9 604 huevos | resumen del repo |
| 8 | Yaro 2006: 182,5 / 162,0 / 186,3 | cifras confirmadas; sin diferencia significativa tras corregir por talla; n y método no verificables | | PMID 17017216 (resumen) |
| 9 | Norris 2010: 18,9 % de comidas múltiples, sin tamaño de comida | confirmada | método de tres alelos, infraestima 3–5 puntos | PMID 20595474 (resumen) |
| 10 | Roitberg y Gordon 2005 (curva con rendimientos decrecientes); Briegel 1990; Fernandes y Briegel 2005 | cualitativo confirmado; **ninguna da huevos/µL** en el resumen. "Volúmenes > 9–12 µL" es de *An. atroparvus*, no un umbral de *gambiae* (que es 5–10 µL máximos y ala 2,8 mm) | | resúmenes |
| 11 | Medidas de volumen no citadas por el estudio | 1,65–1,84 µL (Lukenge 2024); 4,2 µL (*An. stephensi*, Graumans 2023); *An. funestus* 3,4 ± 1,3 µL/mg (Nouage 2020, por peso) | | PMC / PLoS |
| 12 | Techos por especie (180/160/185/90) | complejo gambiae: sin diferencia significativa; *funestus*: **no verificable** | | |

#### C.13.2 Archivos de `papers/anopheles-dynamics/` creados para este paso

`knockel-2013-blood-meal-volume-gambiae-hemoglobinometry.md`, `charlwood-2012-feeding-frequency-survival-gambiae-ghana.md`, `yaro-2006-reproductive-output-gambiae-molecular-forms-mali.md`, `roitberg-gordon-2005-blood-meal-fecundity-curve-gambiae.md`, `briegel-1990-fecundity-metabolism-body-size-anopheles.md`, `fernandes-briegel-2005-reproductive-physiology-gambiae-atroparvus.md`, `nouage-2020-funestus-blood-meal-size-metabolic-resistance.md`, `villena-2022-temperature-suitability-gambiae-stephensi-efd.md`, `lyimo-takken-1993-body-size-fecundity-pregravid-gambiae-tanzania.md`, `phasomkusolsil-2011-temperature-fecundity-dirus-sawadwongporni.md`, `afrane-2005-microclimate-gonotrophic-cycle-duration-gambiae-kenya.md`, `beck-johnson-2013-temperature-anopheles-population-dynamics-dde.md`, `shapiro-2017-temperature-mosquito-parasite-traits-stephensi.md`, `manda-2007-plant-sugar-survival-fecundity-anopheles-gambiae.md`, `gary-2004-honeydew-extrafloral-nectar-survival-anopheles-gambiae.md`, `gary-2006-diel-timing-frequency-sugar-feeding-anopheles-gambiae.md`, `straif-beier-1996-sugar-availability-blood-feeding-anopheles-gambiae.md`, `beier-1996-frequent-blood-restrictive-sugar-feeding-western-kenya.md`, `takken-1998-body-size-host-seeking-blood-meal-utilization-anopheles-gambiae.md`, `stone-2009-2012-sugar-deprivation-mesocosm-first-meal-choice.md`, `omondi-2022-natural-sugar-feeding-rates-anopheles-western-kenya.md`. Son resúmenes propios (cita, DOI/PMID, valores) sin texto con derechos. Casi todos se leyeron a nivel de resumen; los textos completos leídos: Charlwood 2003, Knöckel 2013, Uehara 2026, Villena 2022, Manda 2007, Stone 2012 y parcialmente Takken 2024.

Ya existían y se usan: Takken 2001, Uehara 2026, Nkahe 2020, Norris 2010, Charlwood 2003, Briegel y Hörler 1993, Klowden y Briegel 1994, Klowden y Lea 1978, Das 2017, Konopka 2026, Yaro 2012. Se prevé citarlos en la documentación al implementar.

#### C.13.3 Verificación pendiente

*   No se ha ejecutado ningún test ni escenario: los cálculos de 9 son a mano y por Monte Carlo en Python.
*   P-l (≈ 5 d) es lectura de código.
*   Textos completos no leídos: Takken 2001, Charlwood 2012, Yaro 2006, Briegel 1990, Roitberg y Gordon 2005, Fernandes y Briegel 2005, Mordecai 2013, Takken 1998.
*   Scott 2006, Das 2017, Yaro 2012, Klowden y Lea 1978 y Konopka 2026 se citan desde archivos del repo.
*   No se leyó completo `test_mosquito_submodel.cpp` ni `test_scenarios.py`.
