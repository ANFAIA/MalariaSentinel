# Modelo de conducta del mosquito: propiedades continuas y propensión, sin fases exclusivas

**Estado:** borrador exploratorio (v1, 2026-12-04). **Por decisión del autor (2026-12-06) no se implementa por ahora** (demasiado grande para lo que aporta); sólo se implementan la calibración de picaduras y el plan 2d. **No ha pasado por Goldfish** ni por revisión del autor. No es un plan ejecutable: es el análisis que pidió el autor para decidir si se rediseña la conducta de la hembra y cómo. Nadie ha modificado código para escribirlo.
**Rama de trabajo:** `docs/individualization-remaining-steps` (worktree `MalariaSentinel-wt-individ`).
**Plan madre:** `docs/plans/in-process/individualization-and-movement.md`. **Documentos vecinos:** `individualization-paso-3.md` (aplazado por este motivo), `individualization-calibracion-picaduras.md`, `individualization-paso-2d.md`, `individualization-paso-6.md` (diferido), `poblacion-y-charcas.md`, `criaderos-subcelda-10m.md`.

**Leyenda de tiers:** **[M]** medido en el repositorio o en el código; **[P]** publicado (fuente en el apéndice); **[A]** ajuste de ingeniería; **[EP]** estimación o supuesto propio sin respaldo directo; **[no verificado]** cifra de una fuente que no se pudo abrir. Todo lo que no lleva etiqueta es una afirmación del código leído en esta sesión.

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

Consecuencia ya documentada en el Paso 3 (P-l) y comprobada otra vez: intervalo entre comidas de 5 días en ciclos posteriores y 7 en el primero, más los días de búsqueda de charca. Medido en campo (inferido): 2,65 ± 0,17 d (Charlwood 2012 [P], no medición directa).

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
| `src/bite_ledger.hpp`/`BiteEvent` | `meal_ul` y `blood_ul_after` (el Paso 3 ya lo pedía) | pequeño |
| `tests/test_gonotrophic.cpp` (499 líneas, 50 referencias a estados) | se reescribe como pruebas de funciones puras; `test_scenario_seeding.cpp` (12 referencias), `test_transmission.cpp` (4) | medio |
| `tests/scenarios/*.json`, `catalog.yaml`, `harness.py`, `test_scenarios.py` | E03–E06, E11 (criterios), E07, E12, E01/E02 (siembra) | medio |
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
| Ev15 | Una comida de *An. gambiae* mide 5,7 ± 1,53 µL (hemoglobinometría, laboratorio, cepa G3, membrana); la cifra "3 µL" de la revisión de 2024 es de síntesis, sin base primaria rastreable | Knöckel et al. 2013; Takken, Charlwood y Lindsay 2024 | [P] | Véase el Paso 3, §5.3 |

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

No se asumen sus conclusiones. Lo ya contrastado en el Paso 3 §13.1 se mantiene (la cifra de 3 µL no tiene base primaria; Knöckel confirma 5,7 µL; 2,65 d es un intervalo inferido; los 68 % de Takken son 68 %, no 67 %). Observaciones nuevas para este documento:

1. **Su recomendación central sobre la ventana refractaria** ("suban a ≈ 1,7 días… la reanudación debe completarse hacia las 72 h") toma el olfatómetro de laboratorio como compuerta de campo. Klowden y Briegel 1994 y Beier 1996 la contradicen en parte; el estudio no los usa. Es una razón para el suelo de propensión, no para una compuerta de 40 h.
2. **Los umbrales A y B ("objetivo" de volumen) son umbrales de ciclo, no de búsqueda.** Sirven para decidir cuándo madura un lote; el estudio los usa también para cerrar la búsqueda. Este documento los separa: el objetivo gradúa la saciedad (continuo) y marca la madurez (umbral blando por tiempo).
3. **"Una comida por ciclo en paras" (concordancia)** es compatible con la tabla del estudio, pero Beier 1996 da 60 % de puesta tras una comida y discordancia común; el estudio no lo contrasta.
4. **Sus valores por especie** (techos de lote 180/160/185/90, sonda por especie) no tienen fuente primaria verificada; ya se descartaron en el Paso 3. Siguen descartados.

---

## 5. Alternativas de diseño

Tres diseños, de menor a mayor riqueza, más la opción 0 (no hacer nada) como referencia. Principio rector: simplicidad y eficiencia en CPU y RAM.

### Diseño 0. Mantener la máquina de fases y no tocar la conducta

El Paso 3 tal como está. Barrera dura intacta. **No** responde al autor; se lista sólo como línea base.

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

* **Oviposición.** Cada día, para toda hembra con la etiqueta `GRAVID` (`V >= V*` y `Δ >= M`), `pool_search_` hace lo que hace hoy: una tirada entre las charcas visibles y la opción "ninguna" (`none_weight`, ya blanda), o un paso de exploración, y `timeout_days` = 7 abandona el lote. La condición pasa de "estado == `OVIPOSITION_SEEKING`" a la etiqueta. Se eliminan `GRAVID` → `OVIPOSITION_SEEKING`. Al poner o abandonar: `blood_ul` = 0, `clock_h` = hoy, `days_searched` = 0, `gonotrophic_cycles` no cambia por el abandono (como en el Paso 3). Lote: `min(egg_batch_max, round(blood_ul × eggs_per_ul))` (Paso 3 §5.9).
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

Claves nuevas: 6 (frente a ≥ 9 del Paso 3). Claves retiradas: 6. Las seis superficies (§3.3) y el golden, la versión del esquema (`version: 4 → 5`) y el CHANGELOG, como en el Paso 3 §6.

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

### 7.1 Paso 3 (`individualization-paso-3.md`)

Queda aplazado y este diseño lo sustituye. Se aprovechan las constantes, la regla de volumen, el lote con techo, la retirada de claves térmicas del lote (D-3.3 a, ya recomendada), el reloj de inanición propio (ahora `clock_h`) y la literatura. Se descartan lo listado en §6.8. Los criterios de E03–E06 y E11 se reescriben (§7.6). **Conflicto de fondo:** el Paso 3 asume que `HOST_SEEKING` es la compuerta de la cascada; ese supuesto desaparece. No se puede fusionar el Paso 3 y B: son alternativas.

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
| E05 (lote ∝ sangre) | `HOST_SEEKING` | Igual que el Paso 3 §9.3; lote = min(180, round(36 V)) | Mantener criterio; sembrar V |
| E06 (primer ciclo, 2 comidas) | `TENERAL` | Preset edad 0; con `teneral_days` = 1 la primera noche es g_min | Reescribir con la regla de primera noche |
| E07 (charca antes que hospedador) | `HOST_SEEKING` | Una hembra con hambre no pone: la prueba B (oviposición) requería sembrar `gravid`; con B se siembra V = V*, Δ = M | Cambiar la siembra, mantener la afirmación |
| E08–E10, E18, E19 | `HOST_SEEKING` | Sin cambio hasta la primera picadura | Verificar identidad del prefijo |
| E11 (ventana postprandial) | `HOST_SEEKING` | **Cambia de naturaleza**: ya no es un `gate` de "12 h" sino la **rampa** r(Δ) | Reescribir (véase abajo) |
| E12 (arresto en seca) | `HOST_SEEKING` | Diferido (Paso 6) | Sin cambio |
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

**Documentos del autor:** `~/Downloads/PapersMalaria/Fisiología de la sangre en hembras Anopheles_ valores recomendados para las constantes A–I de MalariaSentinel.md` (42 541 caracteres, leído entero en esta sesión; contrastado en §4.4 y en el Paso 3 §13.1).

## Apéndice B. Simulación de juguete de §6.10 (no es el motor)

Para reproducirla: una hembra por réplica (4 000 por celda), fases EVENING (20 h, peso 0,255), NIGHT (25 h, 0,48) y DAWN (29 h, 0,265); en cada fase aterriza con probabilidad `g × (1 − (1 − l)^w)`; la comida es lognormal (mediana 3,0 µL, σ_log 0,30, mínimo 0,3); objetivo 2,5 µL (5,0 en el primer ciclo); maduración 48 h (96 h en el primer ciclo) desde la última ingesta; cada día a las 06:00, si está madura, pone con probabilidad 0,6 (reduce `blood_ul` a 0); mortalidad 13 % diaria; `r(Δ)` lineal entre 24 y `r_end` h. Se recogen intervalos entre comidas consecutivas, comidas por ciclo de paras y el estado de la hembra en el momento de cada picadura. Limitaciones: sin viento, sin personas, sin cola de `l` por geometría, la tirada de puesta es un Bernoulli diario en lugar de `gravid_search_day`; `l` es un parámetro libre. **Todas las cifras de §6.10 son [EP].** Se repetirá con el motor en B0 y B8.
