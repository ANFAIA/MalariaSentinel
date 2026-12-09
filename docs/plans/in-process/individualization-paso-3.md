# Paso 3 — Fisiología de la sangre: multipicadura, umbral gonotrófico y reloj de inanición

> **APLAZADO (2026-12-04).** El modelo de fases exclusivas no encaja con la conducta real del mosquito (propensiones continuas, sin barreras duras para picar). Este documento queda como antecedente (constantes y literatura aprovechables) hasta que se decida el rediseño en `individualization-modelo-conducta-mosquito.md`.

*   **Estado:** borrador EGM v2 para revisión del autor. No es un plan ejecutable hasta que las decisiones de la sección 11 se cierren (las marcadas RECOMENDADA vienen de investigación y el autor las revisa). Glosario: `gate` = criterio que hace fallar el escenario; `report` = se publica sin hacer fallar; `fase` = tramo del día de `integration.phase_duration_hours`; `cascada` = `cascade_feeding_pass` (Paso 5); `ledger` = `BiteLedger`; "cinco superficies" = sección 6; "plan madre" = `docs/plans/in-process/individualization-and-movement.md`; "estudio del autor" = `~/Downloads/PapersMalaria/Fisiología de la sangre en hembras Anopheles_ valores recomendados para las constantes A–I de MalariaSentinel.md`.
*   **Fecha:** 2026-12-03 (v1: 2026-12-02).
*   **Rama de trabajo:** `docs/individualization-remaining-steps` (worktree `MalariaSentinel-wt-individ`, parte de `origin/main` 611d256).
*   **Paso del plan madre:** Paso 3 de `individualization-and-movement.md` (§15, orden 7). Este documento lo sustituye como guía de ejecución del Paso 3 y es autocontenido.
*   **Tiers:** `[M]` medido en el proyecto, `[P]` publicado (fuente en `papers/`), `[A]` ajustado, `[EP]` estimación propia sin respaldo directo. `[no verificado]`: la cifra viene de una fuente que no se pudo contrastar con el texto original.

---

## 1. Resumen

El Paso 3 sustituye el "pickup" determinista de la hembra por una sangre acumulada. Hoy cualquier aterrizaje en persona o ganado manda a la hembra a `BLOOD_FED` y arranca el ciclo completo. Tras el Paso 3:

1.  Cada picadura suma un volumen (`blood_volume_ul`, lognormal). Una comida parcial no arranca el ciclo y la hembra puede volver a picar **la misma noche, sin límite de comidas** (decisión del autor D-3.1); el único freno es el presupuesto de vuelo del día.
2.  El ciclo arranca al alcanzar un umbral: `first_cycle_target_ul` en el primer ciclo, `blood_meal_target_ul` en los siguientes.
3.  Tras alcanzar el umbral, la búsqueda de huésped queda inhibida y se reabre según una **curva por especie** (Takken et al. 2001), no una ventana fija de 12 h (D-3.2).
4.  El lote de huevos es proporcional al volumen acumulado, con techo (D-3.3: sin modificador térmico).
5.  El reloj de inanición es propio y no lo reinicia ni lo cuenta el ciclo (D-3.5, recomendada).
6.  Se retira `MATE_SEEKING` y el enum se renumera sin hueco (D-3.4). `ARRESTED` **no se añade** (recomendación D-3.11): el autor difirió el Paso 6 y nada lo usaría.

**Dependencias:** que la curva del punto 3 se ejerza y que "más picaduras sin sitio de oviposición" mejore sobre el comportamiento actual dependen de D-3.8 y D-3.10 (sección 11); con D-3.8 (a) y el ciclo actual de ≈ 5 d la curva sólo actúa como tope. Lo que el autor quiere ganar con el paso (nota textual del autor, 2026-12-03): *«no hay obligación de que deba picar varias veces al día; la ganancia de este plan está en que pica varias veces a lo largo de su vida, y que se aumenta el número de picaduras si no tiene dónde oviponer»*. El diseño de la sección 5.7 se hace para eso, sin forzar picaduras múltiples por noche.

Las constantes de sangre cambian de orden de magnitud respecto al plan madre (umbral 0,5 → 2,5 µL; primer ciclo 0,8 → 5,0 µL; comida 0,3 → 3,0 µL; `eggs_per_ul` 223 → 36), por el estudio del autor contrastado con las fuentes (sección 5.3 y 13).

El Paso 3 no implementa estación seca (Paso 6, diferido por el autor: sólo conceptual), sitio de enjambre ni inseminación (Paso 8), ni ganado individual (Paso 2c).

---

## 2. Decisiones cerradas por el autor (2026-12-03)

| # | Decisión | Fuente | Consecuencia en este documento |
|---|---|---|---|
| D-3.1 | **(a)** La hembra puede volver a picar la misma noche tras una comida parcial, sin límite de comidas. Sin obligación de picar varias veces al día. | autor, 2026-12-03 | 5.6 (segunda ronda de vuelo), R-7, Q-7 |
| D-3.2 | **(b)** Curva de reapertura por especie, a menos que el estudio dé constantes verificables. | autor, 2026-12-03 | 5.4. El estudio **no** da curva por especie: sólo datos de *An. gambiae* s.s. (Takken 2001) con recomendación de usar el mismo valor en todas. Se usa esa curva en las seis filas, marcada `[EP]` fuera de *gambiae* s.s. (13.1, fila 5). |
| D-3.4 | **(a)** Numeración del enum: la del plan madre (retirar `MATE_SEEKING`, `ARRESTED` nuevo), adaptando lo necesario. | autor | 5.1. Los valores se renumeran sin hueco. Como el Paso 6 se difirió, si se añade `ARRESTED` es el último (= 10); si se añade o no es D-3.11. Se adaptan tests y `viz_tx.cpp`. No se renombra `TENERAL`: el primer ciclo se distingue por `cycles_completed == 0` (la "pre-gravídica" del plan). |
| D-3.7 | **(a)** Tamaño de lote de la siembra: clave nueva. | autor | 6 (clave `oviposition.seed_batch_eggs`, nombre propuesto) |

Las decisiones D-3.3, D-3.5 y D-3.6 se resolvieron investigando; **vuelven a la sección 11 con su opción RECOMENDADA** y la literatura citada, para que el autor las revise (excepción autorizada a la regla EGM 13). Hasta que las confirme, las secciones 5.8, 5.9, 6 y 9 las usan **condicionadas** a esa recomendación.

---

## 3. Problema: qué hace hoy el código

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
| P-l | **Duración real del ciclo.** La cascada corre después del bucle diario de hembras. Día F: aterrizaje y `BLOOD_FED`. F+1: →`RESTING`. F+2: →`EGG_MATURING`. F+3 y F+4: `EGG_MATURING` dura `ceil(cycle_duration_days)` = 2 días y pasa a `GRAVID` el F+4. F+5: →`OVIPOSITION_SEEKING`, `pool_search_` pone el lote ese mismo día, la hembra queda en `HOST_SEEKING` y la cascada del mismo día F+5 ya puede hacerla picar. **Intervalo entre comidas = 5 días en ciclos posteriores y 7 en el primero** (`first_cycle_days` = 4), más los días de búsqueda de charca si no la encuentra (hasta 7 más). Medido en campo: 2,3–2,65 d (13.1, filas 3 y 4). Comprobado por lectura del código por dos revisores independientes; falta un test (Q-13). | `gonotrophic_cycle.hpp:133–170`; `mosquito_submodel.cpp:343–382, 573–575` |

---

## 4. Objetivos y no objetivos

**Objetivos**

*   O1. Una hembra acumula sangre en varias picaduras antes de que el ciclo arranque, y puede picar varias veces la misma noche.
*   O2. Umbrales del primer ciclo y de los siguientes distintos, en el YAML, con valores contrastados con la literatura.
*   O3. Una comida parcial no arranca el ciclo y (recomendación D-3.5) reinicia el reloj de inanición propio.
*   O4. El lote de huevos depende del volumen acumulado, con techo.
*   O5. Los escenarios E03–E06 y E11 se publican con **criterios que son afirmaciones de la literatura comprobables**, declarados como `gate` o `report` (sección 9), con cálculo a mano previo.
*   O6. Paridad de las claves nuevas en las cinco superficies (sección 6).

**No objetivos**

*   N1. Estación seca, arresto ovárico y su supervivencia: Paso 6 (diferido por el autor; sólo conceptual en `individualization-paso-6.md`).
*   N2. Machos, enjambres, inseminación: Paso 8.
*   N3. Ganado individual: Paso 2c (aquí el día animal aplica la regla de volumen, 5.5).
*   N4. Rutinas de movilidad: Paso 2d.
*   N5. Cambios en la cascada de percepción: Paso 5, hecho.
*   N6. Dependencia térmica de la duración del ciclo (recomendación de D-3.3 como trabajo futuro).

---

## 5. Diseño

### 5.1 Enum `GonotrophicState` (D-3.4 a)

Se retira `MATE_SEEKING` y el resto se renumera sin hueco. `ARRESTED` sólo se añade si D-3.11 lo decide (recomendación: no).

| Valor nuevo | Estado | Antes |
|---|---|---|
| 0 | `TENERAL` | 0 |
| 1 | `HOST_SEEKING` | 2 |
| 2 | `HOST_APPROACH` | 3 |
| 3 | `PROBING` | 4 |
| 4 | `BLOOD_FED` | 5 |
| 5 | `RESTING` | 6 |
| 6 | `EGG_MATURING` | 7 |
| 7 | `GRAVID` | 8 |
| 8 | `OVIPOSITION_SEEKING` | 9 |
| 9 | `OVIPOSITING` | 10 |
| (10) | `ARRESTED` | sólo si D-3.11 (b); si no, no existe |

*   `TENERAL` pasa a `HOST_SEEKING` en el primer avance diario (la fecundación sigue automática hasta el Paso 8).
*   `HOST_APPROACH` y `PROBING` no los usa ningún camino. Se conservan como reservados (Q-6).
*   `ARRESTED` (sólo con D-3.11 b): valor reservado, caso del `switch` que devuelve sin cambiar el estado. Añadirlo después, cuando exista el Paso 6, no renumera nada (va al final).
*   Consumidores de enteros: sólo `static_cast<uint8_t>(GonotrophicState::X)` en los tests (`test_scenario_seeding.cpp:543–545`); `test_transmission.cpp` empuja `0` (= `TENERAL`, no cambia). El Parquet de depuración escribe nombres (`gono_name`). Se revisa `gono_name` y `viz_tx.cpp:609–623` (quitar `MATE_SEEKING`; `ARRESTED` sólo con D-3.11 b). Los números de línea del plan madre están desfasados.
*   Corrección P-d (cosmética, separable): `ceil(resting_duration_days)` hace cierto el comentario del YAML. Con 0,5 **no cambia el comportamiento** (salida en el primer avance en ambos casos, porque `timer++` ocurre antes de comparar); sólo diferiría con valores > 1. Corrige una afirmación de la v1 del borrador.

### 5.2 Regla de comida

Estado nuevo por hembra: `blood_volume_ul` (float, µL).

```
cada aterrizaje aceptado de una hembra en HOST_SEEKING:
    [si D-3.9 reintroduce la sonda]  p ~ Bernoulli(probing_success_rate); si falla, sigue en HOST_SEEKING
    v ~ lognormal(mediana = blood_meal_size_ul, sigma_log = blood_meal_size_sigma_log), v >= meal_size_min_ul
    blood_volume_ul += v
    days_unfed = 0                                   (5.8)
    registrar BiteEvent con v y blood_volume_ul acumulado
    objetivo = first_cycle_target_ul si cycles_completed == 0, si no blood_meal_target_ul
    si blood_volume_ul >= objetivo:
        reopen_after_min = minuto de la picadura + 60·h, h sorteada de la curva   (5.4)
        estado := BLOOD_FED
    si no:
        sigue en HOST_SEEKING; puede volar otra vez (5.6)
```

*   **Mediana, no media** (esa pregunta queda resuelta): el parámetro es la mediana de la lognormal, `mu = ln(blood_meal_size_ul)`. La media es `mediana × exp(σ²/2)` = 3,14 µL con los valores de 5.3. El truncamiento inferior `meal_size_min_ul` se aplica por reemplazo con el mínimo (no por rechazo), porque con σ = 0,30 afecta a < 1e-6 de los sorteos.
*   **Reset:** al poner (`pool_search_`, rama `Oviposited`) y al abandonar la búsqueda (`Abandoned`): `blood_volume_ul = 0` y `reopen_after_min = 0`. `cycles_completed` no cambia en el Paso 3: hoy se incrementa al pasar a `GRAVID` (`gonotrophic_cycle.hpp:160`) y así queda; el abandono pierde el lote pero no revierte el contador. El objetivo usa `cycles_completed == 0`.
*   Con σ = 0 el sorteo devuelve la mediana exacta (sin pasar por `exp(ln(.))`) y la comparación con el objetivo usa `>=` con tolerancia 1e-6 µL, para que los escenarios mecánicos (9) no dependan del redondeo.
*   Un aterrizaje de una hembra que no está en `HOST_SEEKING` (por ejemplo, ver 5.7) suma volumen pero no cambia el estado.

### 5.3 Constantes A–I: relación con el estudio del autor y valores propuestos

El estudio del autor (`PapersMalaria/Fisiología de la sangre en hembras Anopheles…md`) se contrastó con las fuentes (13.1). Resultado general: **da un valor para *coluzzii* "por defecto" y sólo difiere por especie en el techo de lote, la sonda y las comidas por ciclo**; ninguna cifra por especie está respaldada por una fuente primaria verificada en la tabla de 13.1. Se usa el valor de *coluzzii* en las seis filas y se marca `[EP]` donde se hereda.

**Observación de escala (resuelve R-1).** Sólo importan las **razones** entre `blood_meal_target_ul`, `first_cycle_target_ul`, la mediana de comida y la cifra de huevos: el número de comidas por ciclo depende de las razones umbral/mediana y σ; los huevos, de `eggs_per_ul × mediana`. Por eso el valor absoluto en µL es una convención de unidades. El 223 del plan madre no estaba calibrado contra un volumen medido: era la consecuencia de fijar una comida de 0,3 µL, diez veces menor que cualquier medida publicada (1,7–5,7 µL, 13.1 fila 11).

| Constante del estudio | Clave | Plan madre / YAML hoy | Valor propuesto | Tier y fuente | Estado frente a la verificación |
|---|---|---|---|---|---|
| A | `blood_meal_target_ul` | 0,5 | **2,5** µL | `[EP derivado]`: ≈ 83 % de la mediana de comida; con ello una comida típica basta (P = 73 %) y 27 % necesita una segunda | El estudio la deriva de la cifra de 3 µL (Takken 2024) y de Knöckel 2013. La cifra de 3 µL **no tiene base primaria rastreable** (cita un estudio de termografía); Knöckel 5,7 ± 1,53 µL está confirmado. Sólo la razón importa (arriba). |
| B | `first_cycle_target_ul` | 0,8 | **5,0** µL (≈ 1,7 comidas medianas) | `[EP derivado]`, de Charlwood 2003 (0/32 con una comida, vírgenes de laboratorio) y Charlwood 2012 (comidas los días 2 y 4, Ghana) | Ver E06 (9.4): con 5,0 la fracción que arranca con 2 comidas (83 %) supera la banda de laboratorio de Charlwood (16–50 %); D-3.6 |
| C | `blood_meal_size_ul` (mediana) y `blood_meal_size_sigma_log` | 0,3 (media), σ sin valor | **3,0** µL y **0,30** | `[EP]`: σ = 0,30 ≈ CV 31 %, cercano al CV de laboratorio 27 % (Knöckel 2013, `[P]`, confirmado, *An. gambiae* G3, membrana). En campo el estudio sugiere 0,40–0,45 `[EP]` | Mediana de 3,0 µL: dentro del rango de medidas 1,7–5,7 µL. Campo puede ser mayor dispersión (Q-1) |
| D | `meal_size_min_ul` | 0,1 | **0,3** µL | `[EP]`, sin equivalente publicado | Sin cambio de evidencia |
| E | `blood_meal_refractory_days` | 0,5 | **retirada**; la sustituye la curva (5.4) | `[P]` Takken 2001 (*An. gambiae* s.s.), 0 % a 3 y 24 h; 7 % a 40 h; 27 % a 48 h; 68 % a 72 h | Confirmado en el resumen. El estudio "corrige" 68 a 67 %: error del estudio (67 % es el máximo de los controles). Supresión de Uehara 2026 hasta 72 h: confirmada, **pero el diseño no mide más allá de 72 h**, así que no prueba "≥ 72 h". |
| F | `eggs_per_ul` y techo | 223 | **36** huevos/µL (mediana de comida 3,0 → ≈ 113 huevos con la media 3,14) y `egg_batch_max` **180** | `[EP]` calibrado: 111,67 ± 5,36 huevos/hembra (Nkahe 2020, laboratorio, *coluzzii*, sin medida de volumen) dividido por la media de comida; techo 180 `[P]` de Yaro 2006 (182,5 forma M, 162,0 forma S, 186,3 *arabiensis*; la diferencia **no es significativa** tras corregir por tamaño corporal) | El estudio propone 40 con un umbral V0 = 0,5 µL y techos distintos por especie (180/160/185/90). **No se adopta V0** (su único respaldo es una síntesis secundaria; añade una clave sin valor medido) ni los techos por especie (Yaro: sin diferencia significativa; el 90 de *funestus* no se pudo verificar). Resuelve R-3 (5.9). |
| G | `probing_success_rate` | 0,465–0,99 (plan), **retirada 2026-12-01** | 0,9 (*funestus* 0,7) si se reintroduce | `[EP]`: las cifras publicadas (0,89–0,95, laboratorio) son éxito por oportunidad de alimentación, no por sondeo | Ver D-3.9 |
| H | `meals_per_cycle_mean` | "—" | **no se crea** | Sale de A, B, C (≈ 1,27 en ciclos posteriores, 2,12 en el primero, con los valores de arriba) | Coherente con el estudio ("idealmente emergente") y con el plan madre (línea 3346). Se mide en E03 (9.1) |
| I | `cycle_duration_days`, `first_cycle_days` | 2,0 y 4,0 | **sin cambio** (2,0 y 4,0) | `[A]` heredado. El estudio propone 2,65 (Charlwood 2012); es un **intervalo entre comidas inferido** por correlaciones cruzadas en una muestra mayoritariamente forma M, que incluye búsqueda de charca; el propio estudio dice que la parte fisiológica sería 2,0–2,3 | Hallazgo P-l: con la máquina de estados actual el intervalo real es 5 d (7 d en el primer ciclo); **cambiar la clave no lo corrige**. D-3.10 |

### 5.4 Inhibición postprandial: curva de Takken (D-3.2 b)

Sustituye a `blood_meal_refractory_days`. Al alcanzar el objetivo se **sortea una sola vez** el instante desde el que la hembra puede volver a buscar huésped y se guarda como `reopen_after_min` (int32, minuto absoluto de simulación; 0 = sin restricción). Así no depende de la resolución de las fases ni exige un sorteo por fase (la curva de Takken es la fracción de respondedoras de un ensayo, no un hazard por intento).

*   Curva por especie (claves nuevas, en la fila): `postprandial_reopen_h = [24, 40, 48, 72]` y `postprandial_reopen_p = [0.0, 0.07, 0.27, 0.68]` leídas como **función de distribución** del tiempo de reapertura. Se sortea `u ~ U(0,1)` con el flujo propio (código 9, ver 5.6): si `u ≤ 0,68`, `h` se obtiene invirtiendo la interpolación lineal de la curva (0 → 24 h, 0,07 → 40 h, 0,27 → 48 h, 0,68 → 72 h); si `u > 0,68`, `h = 72 h` (los controles de Takken recuperan el nivel previo a las 72 h; `[EP]`). `reopen_after_min = minuto del aterrizaje + 60·h`.
*   Interpretación `[EP]`: los porcentajes de Takken son fracción de respondedoras en olfactómetro, y los controles respondieron entre 35 % y 67 %; usarlos como probabilidad absoluta por intento es conservador (reabre más despacio que relativo al control). El plan lo mantiene absoluto y lo declara (Q-4).
*   Evaluación: en cada fase de vuelo la hembra sólo entra en la cascada si `minuto de la fase ≥ reopen_after_min` (y está en un estado desde el que vuela, D-3.8). Resolución: la fase.
*   Valores de las seis filas: los de *An. gambiae* s.s. `[P]` en `gambiae_ss`; `coluzzii`, `arabiensis`, `funestus`, `melas`, `stephensi` los heredan, `[EP]` (no hay datos comparativos por especie en el estudio ni en la verificación).
*   **Alcance real de la curva** (consecuencia de D-3.2 b que el autor debe ver): con la máquina actual la hembra pasa 120 h (P-l) en `BLOOD_FED`…`GRAVID`, y `reopen_after_min` (≤ 72 h) ya venció cuando vuelve a `HOST_SEEKING`: con D-3.8 (a) o (b) la curva no restringe nada, sólo se ejerce con D-3.8 (c). Si el autor cierra D-3.8 en (a), `reopen_after_min`, las dos claves de la curva y E11 se pueden retirar sin perder comportamiento (queda como pregunta Q-17).

### 5.5 Día animal

Se aplica la misma regla de volumen (sorteo de `v`, acumulación, umbral). El ganado sigue agregado por celda; no hay vuelo ni curva en esa rama (Paso 2c la rehace). Es un cambio mecánico que el Paso 2c debe heredar (sección 8).

### 5.6 Multipicadura en la cascada (D-3.1 a)

*   Tras un aterrizaje con comida parcial, la hembra vuela de nuevo **en la misma fase** (si le queda `directed_flight_budget_h` y, en esa fase, tiempo), desde la posición y la hora del aterrizaje anterior. Regla de parada: alcanzar el objetivo, agotar el presupuesto diario, o un tope de seguridad de 8 comidas por hembra y día. Q-7: se asume que el aterrizaje no consume presupuesto aparte del vuelo.
*   **R-7 y flujos aleatorios:** `stream_of` mezcla `uid`, `día<<20` y `fase+1` por XOR (`mosquito_submodel.cpp:726–731`). Se añade el código de **ronda**: la ronda 0 conserva exactamente los sorteos actuales (paridad bit a bit con el golden), y las rondas ≥ 1 usan `código + 16·ronda`. Códigos: 0–3 vuelo por fase, 7 clase de huésped del día animal (`:779`; también con ronda), 8 volumen `v`, 9 curva de reapertura. `v` y la curva salen de `stream_of` y no del `rng_` compartido, para no alterar la secuencia de transmisión de los escenarios existentes. Tests: paridad de la ronda 0 contra el golden y reproducibilidad con 1 y N hilos.
*   **Estructura:** la cascada hace `batch/fly/apply`. La segunda ronda es un nuevo ciclo `fly`/`apply` sobre las hembras con comida parcial y presupuesto restante; no una reentrada dentro de `apply`.
*   **Coste de CPU/RAM:** el índice de ronda no añade memoria por hembra; el coste es una pasada adicional sólo sobre las hembras con comida parcial (con los valores de 5.3: 27 % de las hembras en ciclos posteriores y casi todas en el primer ciclo).

### 5.7 Reabrir la búsqueda sin sitio de oviposición (objetivo del autor)

Hoy, sin charca, la hembra explora 7 días y abandona el lote (P-j); entonces vuelve a `HOST_SEEKING` y pica. Es el mecanismo base. Mejorar ese aumento (que pique antes) es la decisión D-3.8; el diseño de este documento no cambia si se elige (a).

### 5.8 Reloj de inanición propio (D-3.5, recomendada)

*   Campo `days_unfed` (int16): días **en `HOST_SEEKING`** desde la última ingesta de sangre, parcial o completa. Los días de `BLOOD_FED`, `RESTING`, `EGG_MATURING`, `GRAVID` y `OVIPOSITION_SEEKING` no cuentan. La ingesta lo pone a 0. Mata a `>= host_seeking.starvation_days` (7), sólo en `HOST_SEEKING`, como hoy. `gonotrophic_timer` queda sólo para las duraciones de estado: se retira su incremento en `HOST_SEEKING` (P-f) y `days_unfed` se incrementa en `advance_day` antes de la comprobación de muerte.
*   Sustituye a `days_since_target_reached` del plan madre (que no se reiniciaba con comidas parciales). La recomendación y su respaldo están en D-3.5.

### 5.9 Lote de huevos y techo (resuelve R-3)

```
huevos = min(egg_batch_max, round(blood_volume_ul × eggs_per_ul))        al ovipositar
```

*   Se elimina `draw_egg_batch` del camino de puesta. Se retiran `egg_batch_n`, `egg_batch_min`, `egg_batch_mean` y `feeding_success_rate` del bloque `gonotrophic`; `egg_batch_max` se conserva y pasa de 170 a **180**.
*   R-3 (clamp 170 frente a 178): el 170 truncaba los lotes que la fórmula del plan madre predecía (178 con 0,8 µL). Con los valores de 5.3, un lote de ciclo posterior (≈ 113) queda lejos del techo, y el del primer ciclo (dos comidas ≈ 6 µL ≈ 216) lo alcanza: el primer lote es 180 salvo comidas pequeñas. El techo es físico, no un artefacto del umbral.
*   Q-9 (comidas después del objetivo) se resuelve con la regla simple: el lote usa `blood_volume_ul` en el momento de la puesta; una ingesta posterior al objetivo (5.7) suma hasta el techo.
*   **Retirada de la dependencia térmica (D-3.3 a, recomendada):** el modificador `birth_rate_modifier(T)` ya no se aplica al lote. Consecuencia: `birth_rate.hpp` y `thermal.efd_max_eggs_per_day`, `efd_tmin_c`, `efd_tmax_c` pierden su único lector (`efd_topt_c` lo sigue leyendo `pool_cohort_bank.cpp:328`); se retiran siguiendo el criterio del CHANGELOG del 2026-12-01 (claves sin lector). Si el autor prefiere conservarlas, no es un cambio del Paso 3.
*   **Efecto sobre los nacimientos (a comprobar):** con el techo en 180, el lote deja de ser unimodal: ≈ 108 con una comida típica y 180 cuando se acumulan ≈ 5 µL o más (primer ciclo y ≈ 27 % de los posteriores); la media por puesta es mayor que los 113 usados para calibrar (≈ 130 estimado a mano, `[EP]`). Antes de fusionar se compara huevos por hembra y día con el motor actual (`tools/equilibrium_check.py`) y se documenta la media simulada del lote. Un tope por rendimientos decrecientes (Roitberg y Gordon 2005) sería una alternativa al clamp duro.
*   La retirada de las claves térmicas va en un **commit propio y revertible**, separado del cambio de comportamiento, para poder atribuir regresiones.
*   `pool_search_` llama hoy a `draw_egg_batch_(temp de la celda de la charca)`; se sustituye por el cálculo de arriba.

### 5.10 Campos nuevos del SoA (`mosquito_state.hpp`)

| Campo | Tipo | Nota |
|---|---|---|
| `blood_volume_ul` | float | Acumulado del ciclo |
| `reopen_after_min` | int32 | Minuto absoluto desde el que la hembra puede volver a buscar huésped (5.4); 0 = sin restricción; se pone a 0 en la siembra, al poner y al abandonar |
| `days_unfed` | int16 | Reloj de inanición (5.8) |

Los tres: `push_back`, `swap_with_last`, `resize`/`trim` en los cuatro sitios que crean adultos (constructor vía `push_adult_`, `seed_scenario`, emergencia desde charcas y el bloque de siembra). `inseminated`, `nights_uninseminated`, `swarm_site_id`, `ovarian_stage`, `gonotrophic_arrest` y `age_days` del plan madre van a los pasos 6 y 8 (sección 7). Memoria: 10 bytes por mosquito (≈ 10 MB por millón).

### 5.11 Orden de ejecución (cada paso deja el código compilando y probado)

1.  Enum y renumeración, con tests, `viz_tx.cpp` y `debug_parquet_writer.cpp`.
2.  Claves en las cinco superficies (versión 5, validación, golden) con los valores de 5.3.
3.  SoA, regla de volumen, `BiteEvent` y reset.
4.  `days_unfed` y `reopen_after_min` (sólo si D-3.8 lo justifica).
5.  Lote con techo (comparación de equilibrio) y, en commit aparte, retirada de las claves térmicas.
6.  Segunda ronda de vuelo con los flujos de 5.6.
7.  Parser de escenarios, Parquet de depuración y E03–E06, E11.

---

## 6. Claves de configuración (cinco superficies, plan §12.1)

Superficies: (1) `mal-core/config/model_constants.yaml`, (2) `mal-core/src/mal_core/config_validation.py`, (3) `mal-core/src/mal_core/abm/include/mal_abm_fast/config.hpp` (`GonotrophicCfg` ~398, `SpeciesRow` ~131), (4) `.../abm/src/config.cc` (~1042–1067), (5) `.../abm/src/config_dump.cpp` (~312–321) más el golden de `test_config_engine_golden.cpp`.

**Estado real.** Las claves de sangre ya existen en **cada una de las seis filas de especie** (`coluzzii`, `gambiae_ss`, `funestus`, `arabiensis`, `melas`, `stephensi`): `blood_meal_target_ul`, `first_cycle_target_ul`, `blood_meal_size_ul`, `meal_size_min_ul`, `blood_meal_refractory_days`, `eggs_per_ul`, `arrested_daily_survival` (líneas 80–86, 115–121, 150–156, 185–191, 221–227, 256–262). No son claves globales nuevas. El plan madre habla de "constante global" en algunas tablas: la fila manda. La validación ya exige `first_cycle_target_ul > blood_meal_target_ul` (`config_validation.py:508`).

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
| `eggs_per_ul` | fila | valor | 36 | EP calibrado (R-1) |
| `probing_success_rate` | fila | **nueva si D-3.9 (a)** | 0,9 (*funestus* 0,7) | EP |
| `gonotrophic.egg_batch_max` | global | valor | 180 | P (Yaro 2006) |
| `gonotrophic.feeding_success_rate`, `egg_batch_n`, `egg_batch_min`, `egg_batch_mean` | global | **retiradas** | — | P-c, P-g, P-h |
| `oviposition.seed_batch_eggs` | `oviposition` (nombre propuesto) | **nueva** (D-3.7 a) | 120 | A (hereda el `egg_batch_mean` actual; sin relación con la sangre) |
| `thermal.efd_max_eggs_per_day`, `efd_tmin_c`, `efd_tmax_c` | `thermal` | **retiradas si D-3.3 a** | — | sin lector |

*   **Versión:** `version: 4` → `5` en el YAML, entrada en `mal-core/config/model_constants-CHANGELOG.md` (retiradas, claves nuevas, la corrección de la línea 84 y la **revocación** de la retirada de `probing_success_rate` si D-3.9 (a)), y regenerar el golden y `docs/concepts/generated/` con `tools/gen_concepts_values.py`.
*   **Validación nueva:** listas `postprandial_reopen_*` de igual longitud, `h` creciente, `p` en [0,1] y no decreciente; `blood_meal_size_sigma_log >= 0`; `egg_batch_max >= 1`. La invariante `min <= mean <= max <= n` se elimina.
*   `meals_per_cycle_mean`: no se crea (H).
*   `mort_cap` (`model_constants.yaml:325`) no interviene en el Paso 3; no se toca.

---

## 7. Límite con el Paso 6 (estación seca) y el Paso 8 (machos)

**Se queda en el Paso 3:** enum (retirar `MATE_SEEKING`; `ARRESTED` sólo con D-3.11 b), volumen, umbrales, reset, curva, reloj `days_unfed`, lote con techo, multipicadura, claves de sangre.

**Pasa al Paso 6 (diferido por el autor, sólo conceptual):** `ARRESTED` y sus transiciones, `gonotrophic_arrest`, `ovarian_stage`, `age_days` (Q-8), `gonotrophic_arrest_prob_dry`, `aestivation_supported` y la curva térmica de supervivencia en arresto. Las claves por fila `arrested_daily_survival` y `aestivation_supported` ya existen en el YAML y no se tocan. El Paso 3 **no depende** del Paso 6.

**Pasa al Paso 8:** `inseminated`, `nights_uninseminated`, `swarm_site_id`, el apareamiento que sustituye a `MATE_SEEKING`, el estado de los machos (hoy `TENERAL`, no se toca).

---

## 8. Archivos que tocan y conflictos con los pasos 6, 2c, 2d y 8

### 8.1 Archivos (verificados contra el código actual)

| Fichero | Cambio |
|---|---|
| `mal-core/src/mal_core/abm/include/mal_abm_fast/gonotrophic_cycle.hpp` | Enum (5.1), `GonotrophicParams`, `ceil` en `BLOOD_FED`, caso `ARRESTED` sólo con D-3.11 b |
| `.../include/mal_abm_fast/mosquito_state.hpp` | Tres campos (5.10) |
| `.../src/mosquito_submodel.cpp` | `cascade_feeding_pass` (regla, ronda extra, día animal), `advance_day` (inanición, reset), `pool_search_` (lote), `push_adult_`/`swap`/`resize`, `stream_of`, retirada de `draw_egg_batch` |
| `.../include/mal_abm_fast/mosquito_submodel.hpp` | Declaraciones (`draw_egg_batch`, `:51,187`) |
| `.../include/mal_abm_fast/species_params.hpp`, `src/species_params.cpp` | Sólo el espejo heredado `gonotrophic_days` (`species_params.hpp:69–73`); no tiene claves de sangre. Las filas se cargan en `config.hpp:185–198`, `config.cc:703–723` y `config_dump.cpp:133–146` |
| `.../include/mal_abm_fast/config.hpp`, `src/config.cc`, `src/config_dump.cpp` | `GonotrophicCfg`, `SpeciesRow`, carga, volcado; retirada de claves |
| `.../include/mal_abm_fast/birth_rate.hpp` y `wire.hpp` (comentario línea 127) | Retirar si D-3.3 a |
| `.../src/pool_runtime.cpp:199` | Lee `oviposition.seed_batch_eggs` |
| `.../src/seeding.cpp:340–344`, `include/mal_abm_fast/seeding.hpp:73` | Parser: `blood_volume_ul`, `cycles_completed` en agentes; sin `ARRESTED` |
| `.../src/viz_tx.cpp:609–625` (`case MATE_SEEKING` en :612), `src/debug_parquet_writer.cpp` (`case MATE_SEEKING` en :25: rompe la compilación con `-Wswitch` si no se quita) | Quitar el caso; campos de volumen en el Parquet de depuración (Q-11) |
| `.../include/mal_abm_fast/bite_ledger.hpp:33` (y su `.cpp` y consumidores) | `BiteEvent` gana volumen de la comida y volumen acumulado (5.2) |
| `mal-core/src/mal_core/habitat/config.py:73` | Lista `blood_meal_refractory_days` como clave de fila: actualizar |
| `mal-core/config/model_constants.yaml`, `model_constants-CHANGELOG.md`, `mal-core/src/mal_core/config_validation.py` | Sección 6 |
| `.../tests/test_gonotrophic.cpp:79–110,127–132,142–148,482–485`, `test_mosquito_submodel.cpp:224–245` (`draw_egg_batch`), `test_scenario_seeding.cpp:380–385` (esperaba que `MATE_SEEKING` se rechazara) y `:543–545`, `test_config.cpp:10,262–270,312–315` (incluye `birth_rate.hpp`, prueba `egg_production_rate`), `test_config_engine_golden.cpp`, `mal-core/tests/test_config_validation.py:120,498,548` | Tests nuevos y ajustes |
| `.../tests/scenarios/E03.json`…`E06.json`, `E11.json`, `catalog.yaml`, `test_scenarios.py`; reescritura de la expectativa de E01 (D-3.5) | Sección 9 |
| `tools/equilibrium_check.py:62–63`, `tools/check_no_constants.sh:93` (`check_absent` sobre `birth_rate.hpp`) y `:98`, `tools/gen_concepts_values.py:67` | Consumen claves o ficheros retirados |
| `mal-core/src/mal_core/config_validation.py:281–283,458,508,745–753,771–776` | Validación `thermal.efd_*`, invariante `egg_batch_*`, claves por fila |
| `.../src/seeding.cpp:713–714` | Segundo parser de estado por nombre |
| `docs/concepts/abm/odd-2010-malariasentinel.tex` (línea 341 y lote de huevos, curva, reloj) y `docs/concepts/generated/` | Mismo PR (AGENTS.md) |

### 8.2 Conflictos

| Fichero | Paso 3 | Paso 6 | Paso 2c | Paso 2d | Paso 8 |
|---|---|---|---|---|---|
| `gonotrophic_cycle.hpp` | enum, parámetros | (diferido) transiciones de `ARRESTED` | — | — | contabilidad |
| `mosquito_state.hpp` | sangre | (diferido) campos de arresto | — | — | apareamiento |
| `mosquito_submodel.cpp` | regla, ronda, lote | `advance_day` (seca) | rama `f.animal` | posición de rutina | `pool_search_`, apareamiento |
| YAML y 4 superficies de configuración | bloque `gonotrophic`, filas | claves de seca | ganado | rutina | `mating:` |

Conflicto principal: Paso 3 y Paso 2c en `cascade_feeding_pass` (rama de aterrizaje humano frente a la rama animal). **Orden de merge propuesto** (no es decisión del autor): Paso 3 → 2c (rebasado sobre 3 en la rama animal) → 2d → 8; el Paso 6 queda fuera mientras esté diferido.

---

## 9. Escenarios y criterios de aceptación

Regla del autor: el criterio de E03–E06 y E11 es una **afirmación de la literatura comprobable**, no un valor interno. Cada uno indica su fuente, el nivel de verificación y qué parte es sólo mecánica. Los cálculos a mano se hicieron con una simulación Monte Carlo (400 000 réplicas) y una comprobación analítica independiente; deben repetirse con el código real.

**Valores de partida para los cálculos:** mediana 3,0 µL, σ_log 0,30, umbral posterior 2,5 µL, umbral del primer ciclo 5,0 µL.

| Fracción acumulada que alcanza el umbral tras k comidas | k = 1 | k = 2 | k = 3 | comidas medias |
|---|---|---|---|---|
| Primer ciclo (5,0 µL) | 4,4 % | 83,1 % | ≈ 100 % | 2,12 |
| Ciclos posteriores (2,5 µL) | 72,9 % | ≈ 100 % | ≈ 100 % | 1,27 |

### 9.1 E03 — Multipicadura

*   **Criterio de la literatura `[P]` (propuesto, recomendada)**: la fracción de hembras con más de una comida humana en un ciclo gonotrófico está entre **11 % y 26 %**. Fuentes: Scott et al. 2006 (11 % *gambiae*, 14 % *funestus*, Kenia); Norris et al. 2010 (18,9 % *arabiensis*, infraestimado 3–5 puntos por el método de tres alelos); Das et al. 2017 (23,2 % *funestus*, 25,7 % *gambiae* s.s., Zambia). Verificado: Norris (resumen); Scott y Das desde los archivos del repo, no reverificados.
*   **Población evaluada:** hembras en ciclos posteriores al primero (`cycles_completed >= 1`), una cuenta por ciclo; el primer ciclo (≈ 96 % con ≥ 2 comidas por diseño) se excluye porque los estudios son de hembras paras.
*   **Qué miden y qué no:** comidas de **distintos humanos** por genotipado; no miden picaduras por noche ni interrupciones. El modelo cuenta cualquier segunda comida, así que su cifra es una cota superior de la medida.
*   **Cálculo con los valores propuestos:** 27,1 % de las hembras de ciclos posteriores necesitan una segunda comida (`k ≥ 2`), 1,1 puntos por encima de 26 %. Con σ_log = 0,45 sería 34 %. **Hallazgo: el criterio falla por poco con los valores del estudio**; el autor decide si ajustar (la razón umbral/mediana) o ampliar la banda con la corrección de Norris (hasta ≈ 29–31 %). Se publica como `report` con la banda hasta que se decida; no se cierra como `gate` (D-3.6).
*   **Parte mecánica (`gate`)**: con `overrides` mediana = 1,0 µL, σ = 0 y `probing_success_rate` = 1 (o sin sonda), toda hembra sembrada en `HOST_SEEKING` con `cycles_completed = 0` hace exactamente **5** picaduras **hasta su primer `BLOOD_FED`** (`1,0 × 5 >= 5,0`); se cuentan sólo los eventos anteriores a ese cambio de estado (el ciclo siguiente queda fuera), y el ledger muestra un evento por picadura con el volumen acumulado: 20 hembras → 100 eventos, condicionado a que el presupuesto de vuelo lo permita en `days: 10` (Q-7). Si D-3.9 mantiene la sonda con `p < 1`, el recuento pasa a negativo-binomial y se fija `p = 1` por `overrides`.

### 9.2 E04 — Una sola comida no arranca el ciclo de una hembra virgen

*   **Criterio `[P]` (recomendada)**: tras **una** comida, ninguna hembra virgen/recién emergida desarrolla huevos: **0/32** (Charlwood 2003, Tabla 5, *An. gambiae* forma M, São Tomé, vírgenes de pupas de campo, disecadas 24–48 h tras la comida; el texto dice que muchas "parecían alimentadas hasta la repleción"). Cota superior unilateral al 95 % para 0/32: 8,9 %. Verificado con el texto completo (PMC161788).
*   **Prueba:** N = 200 hembras sembradas en `HOST_SEEKING` con `cycles_completed = 0` y `blood_volume_ul = 0`; criterio: la fracción cuya **primera** picadura deja `blood_volume_ul >= first_cycle_target_ul` es ≤ 8,9 %.
*   **Cálculo a mano:** `P(una comida ≥ 5,0 µL) = 4,4 %` → esperado 8,8 ± 2,9 de 200; límite 17,8 → `P(≥ 18) ≈ 0,1 %`. Pasa con σ_log = 0,30; con σ_log = 0,5 sería 15 % y fallaría.
*   **Límite del criterio:** son vírgenes de laboratorio; Lyimo y Takken 1993 dan 21 % de pre-grávidas en campo y 92,6 % en vírgenes (resumen, `[P]`). Se redacta "virgen o recién emergida", no "toda hembra".
*   **Parte mecánica**: hembra con `blood_volume_ul` = 1,0 sembrado y comida σ = 0 de 3,0 µL: 4,0 < 5,0, sigue en `HOST_SEEKING` tras la primera picadura (el evento lo registra); con D-3.1 puede volver a picar esa noche y arrancar el ciclo en la segunda (la expectativa v1 "sigue en `HOST_SEEKING` esa noche" ya no vale).

### 9.3 E05 — Lote ligado al volumen, con techo

*   **Criterio `[P]` cualitativo + `[EP]` cuantitativo:** no hay pendiente verificada de huevos por µL (Briegel 1990, Hogg 1996 y Sangaré 2013 sólo con resumen, sin pendiente; Roitberg y Gordon 2005 da rendimientos decrecientes de la fecundidad con el peso de la comida, `[P]` cualitativo). Criterio publicable: el lote medio de hembras que completan el ciclo con una comida está entre **101 y 186 huevos** (Nkahe 2020 laboratorio 111,67; Yaro 2006 campo 162,0–186,3; Yaro 2012 101–173 según estación; los últimos desde archivos del repo, no reverificados).
*   **Cálculo:** `36 × 3,14 = 113` → dentro. Con mediana 3,0 y σ = 0: 108.
*   **Parte mecánica (`gate`)**: dos hembras con σ = 0, mediana 3,0: A sembrada con 2,0 µL (parcial) → 5,0 → lote `min(180, 180) = 180`; B sembrada con 0 y `cycles_completed >= 1` → 3,0 → lote 108; una tercera sembrada con 4,0 µL y `cycles_completed >= 1` pica 3,0 → 7,0 µL → 252 → **180** (techo). Se compara por hembra, `huevos = min(180, round(v × 36))`, sin cociente entre lotes.
*   Riesgo: con proporcionalidad estricta sin techo el primer lote sería ≈ 216; la literatura (Yaro 2006) no lo respalda, de ahí el techo.

### 9.4 E06 — Primer ciclo necesita más de una comida

*   **Criterio `[P]` (recomendada, parcial)**: (i) tras una comida arranca ≤ 8,9 % (0/32); (ii) tras tres comidas arranca ≥ 70 % (10/14 = 71 % en estadio V, 12/14 en ≥ II); y como **`report`** (iii) tras dos comidas, 16 % (≥ III, 8/50) a 50 % (≥ II, 25/50). Fuente: Charlwood 2003, Tabla 5; confirmada con el texto completo. Campo, Ghana: comidas los días 2 y 4 antes de la primera puesta (Charlwood 2012; resumen; inferido por correlaciones, `[P]` de calidad media).
*   **Cálculo con los valores propuestos:** (i) 4,4 % pasa; (ii) ≈ 100 % pasa; (iii) 83 % **queda fuera** de 16–50 %. Con umbral 6,0 µL: 1,1 % / 54 % / 99,3 %; con 6,5 µL: 0,5 % / 39 % / 98 %.
*   **Por qué (iii) es `report` y no `gate`:** la Tabla 5 disecó 24–48 h tras la comida; el estadio ovárico depende del tiempo transcurrido, no sólo del volumen, y Charlwood no define qué estadio equivale al "arranque" del modelo (la correspondencia es una decisión del autor). El modelo no tiene estadios foliculares.
*   Sustituye la expectativa del plan madre ("dos comidas, 0,8 µL"), incompatible con 0,3 µL de comida (necesitaba tres).

### 9.5 E11 — Inhibición tras la comida

*   **Criterio `[P]` (recomendada)**: ninguna hembra busca huésped antes de 24 h tras alcanzar el umbral (0 % a 3 y 24 h, Takken et al. 2001, *An. gambiae* s.s., olfactómetro con olor de mano, 5 días, clase de talla grande; resumen confirmado), y la reapertura crece con el tiempo (7 % a 40 h, 27 % a 48 h, 68 % a 72 h) como **`report`**, porque es una sola fuente de laboratorio y los controles variaron entre 35 y 67 %.
*   **Tensión con la literatura:** Klowden y Briegel 1994 describen búsqueda residual durante la maduración en *Anopheles* (resumen del repo, no reverificado por este documento). Con la curva (0 hasta 24 h) el modelo no reproduce esa búsqueda temprana: límite declarado.
*   **Qué se puede probar:** con `aquatic = []`, la hembra queda en `OVIPOSITION_SEEKING` (D-3.8 b o c) sin lote que depositar; con D-3.8 (a) el escenario se reduce a una prueba unitaria de la función `p(h)` (valores en 24, 40, 48, 72 h) porque la hembra no vuela antes de 5 días (P-l). Con (c) la prueba es poblacional: la primera picadura posterior al objetivo ocurre a `h >= 24` en el 100 % de las hembras (`gate`), y la fracción acumulada por fase se compara con la curva (`report`).
*   La expectativa del plan madre (12 h) y su banda quedan retiradas.

### 9.6 Propiedad "pica varias veces en la vida, más si no hay dónde ovipositar"

*   Varias comidas a lo largo de la vida: `[P]`. Ciclos de ≈ 2,3–2,65 d en campo (Charlwood 2003 y 2012); comidas múltiples en una fracción de ciclos (arriba, 9.1). Se mide con las picaduras por hembra en `days: 10` frente a la expectativa de `cycle_duration`: ver D-3.10 (con el ciclo actual de ≈ 5 d el modelo da menos del doble de lo medido).
*   Más picaduras sin sitio de oviposición: **no hay prueba directa publicada** (búsqueda en PubMed sin resultado; Chisulumi et al. 2022 no mide recebo; la cadena indirecta —el huésped se reabre con huevos maduros, Takken 2001— es `[EP]`). No se fija banda; el criterio es "la propiedad no está contradicha": con `aquatic = []`, el número de picaduras por hembra es mayor que con charcas accesibles (sentido, no magnitud).

---

## 10. Riesgos y contradicciones

| # | Riesgo | Gravedad | Estado |
|---|---|---|---|
| R-1 | Circularidad de `eggs_per_ul` | media | **Resuelto en lo que depende del plan** (5.3; `eggs_per_ul` sigue `[EP]`): el 223 no estaba calibrado con volumen; sólo importan las razones; `eggs_per_ul` = 36 se calibra con Nkahe (`[EP]`, sin volumen medido) y la mediana de comida |
| R-2 | Inanición 7 d frente a "día 3" (E01) | media | Parcialmente resuelto: D-3.5 (recomendada) y Q-14 |
| R-3 | Clamp 170 frente a 178 | alta | **Resuelto** (5.9): techo 180 `[P]` Yaro 2006 |
| R-4 | Ventana 12 h frente a evidencia | alta | **Resuelto** (5.4): curva de Takken; la zona 24–72 h sólo se ejerce con D-3.8 (c) |
| R-5 | Multipicadura la misma noche frente a intervalos de 6–24 h (Briegel y Hörler 1993, *An. albimanus*) y supresión de Takken | media | **Cerrado por el autor (D-3.1 a)**; matiz: la supresión de Takken es posterior a una comida **completa**; la evidencia sobre comidas parciales es de otras especies (Klowden y Lea 1978, *Aedes*, archivo del repo, no reverificado) |
| R-6 | La cascada vuela por fases de inicio fijo | media | Resuelto por la evaluación por fase de 5.4 |
| R-7 | Colisión de sorteos en la segunda ronda | alta | Resuelto en el diseño (5.6) |
| R-8 | `tools/equilibrium_check.py` consume claves retiradas | baja | Incluido en 8.1 |
| R-9 | Reset de volumen | media | Incluido (5.2) |
| R-10 | `ARRESTED` sin caso en un `switch` | baja | Sólo existe si D-3.11 b; con (a) el riesgo desaparece |
| R-11 | **`probing_success_rate` retirada el 2026-12-01** (CHANGELOG línea 84; el validador la rechaza por `extra="forbid"`) | alta | D-3.9: reintroducirla es una revocación explícita |
| R-12 | **Intervalo entre comidas real ≈ 5 d** (P-l) | alta | D-3.10 |
| R-13 | Cifras del estudio no verificadas | media | 13.1: el 3 µL (Takken 2024) sin base primaria; "rango 2–10 µL" no está en Takken 2024; "9–12 µL" es de *An. atroparvus*; 7/27/68 % de Takken confirmados (el 67 % era una confusión); autores de Uehara 2026 confirmados (Uehara, Dong, Duvall); lotes de *funestus* no verificables |
| R-14 | Primer ciclo: 83 % con dos comidas frente a 16–50 % de laboratorio | media | D-3.6 |
| R-16 | Campos y claves de la curva sin efecto con D-3.8 (a) | media | Q-17; D-3.8 debe cerrarse antes de implementar 5.4 |
| R-15 | E03: la fracción de comidas múltiples (27 %) supera la banda 11–26 % por 1,1 puntos | media | D-3.6 |

---

## 11. Decisiones abiertas para el autor

Cada una con hasta tres opciones. Las marcadas **RECOMENDADA** vienen de investigación y se presentan para su revisión; las demás no llevan recomendación (regla EGM 13).

### D-3.3 — ¿Sobrevive el modificador térmico de la EFD en el lote? (investigada)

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

### D-3.5 — ¿Qué reloj mata por inanición? (investigada)

Evidencia (agente de investigación, 2026-12-03):

*   Hembras *An. gambiae* de laboratorio sin sangre ni azúcar, con agua: media 3,8 ± 0,1 d (n = 149, 18–31 °C, mediana 3 d; Manda et al. 2007, texto completo, `[P]`) y 1,8 d (Gary y Foster 2004, resumen, `[P]`). Con azúcar 17–24 d. La literatura da **2–4 d**, no 7, para una hembra sin ninguna ingesta; 7 es un techo.
*   No hay dato para hembras que ya ingirieron sangre y luego pasan hambre (`[no verificado]`).
*   Una hembra que digiere sangre no toma azúcar durante ≈ 2 días (Gary y Foster 2006, resumen); con sangre diaria y sin azúcar la media fue 16,2 d (Straif y Beier 1996, resumen). Una comida parcial aporta energía aunque no cierre el ciclo (Briegel y Hörler 1993; Takken 1998): que la parcial reinicie la inanición es **inferencia** de esos mecanismos, ningún estudio la mide.
*   En campo las hembras alternan sangre y algo de azúcar (Beier 1996; Omondi 2022; Stone 2012): la inanición pura es el caso extremo.

*   **(a)** Reloj con reinicio **sólo por comidas que alcanzan el objetivo** (días en `HOST_SEEKING`, o `gonotrophic_timer` como hoy). Ventaja: menor cambio. Desventaja: ignora la energía de una parcial: una hembra con tres parciales moriría igual; con `gonotrophic_timer` además mezcla duración de estado e inanición. Falla cuando: las parciales son frecuentes (primer ciclo).
*   **(b)** Días desde la última comida que alcanzó el objetivo, **en cualquier estado**. Ventaja: un reloj. Desventaja: cuenta días en que no está limitada de energía; una hembra de ciclo largo (5–7 d, P-l) llega a `HOST_SEEKING` con el reloj casi agotado.
*   **(c) Reloj propio `days_unfed`** — **RECOMENDADA**: cuenta días en `HOST_SEEKING` y se reinicia con **cualquier** ingesta de sangre; `starvation_days` queda en 7 (techo). Ventaja: separa inanición y ciclo; una parcial cuenta como ingesta. Desventaja: el 7 sigue por encima de la media de laboratorio (2–4 d) para una hembra recién emergida sin ingesta; una mortalidad creciente entre los días 2 y 7 sería más fiel y es una decisión de modelado, no un dato (Q-14). Invariante a probar: una hembra que sólo alterna `OVIPOSITION_SEEKING` sin charca no acumula `days_unfed` (hasta el abandono a los 7 d). Falla cuando: se quiera que la inanición de una teneral sin ingesta coincida con 2–4 d.

Consecuencia para E01/E02: la expectativa de E01 ("entrada en inanición el día 3") queda, con (c) y `starvation_days` = 7, sin respaldo en el motor; se propone reescribirla como "sin ingesta, sigue viva el día 3 y muere el día 7". E02 ("no muere antes del día 7") se mantiene.

### D-3.6 — Criterios de E03–E06 y E11 (investigada) y valor del umbral del primer ciclo

Criterios propuestos en la sección 9 (recomendados). Lo que queda para el autor:

*   **(a) Valores del estudio** (primer ciclo 5,0 µL, σ_log 0,30): E04 y la parte (i)–(ii) de E06 pasan; (iii) de E06 (2 comidas: 83 % frente a 16–50 %) y E03 (27 % frente a 11–26 %) quedan en `report` con la brecha declarada. Ventaja: los valores salen del estudio y de Charlwood 2012 (comidas los días 2 y 4). Desventaja: dos criterios de literatura no se cumplen del todo. Falla cuando: el autor exige que los dos pasen como `gate`.
*   **(b) Subir el primer ciclo a 6,0–6,5 µL** (σ_log 0,30): E06 pasa entera (1,1 %/54 %/99,3 % con 6,0; 0,5 %/39 %/98 % con 6,5). Ventaja: cumple la banda de laboratorio. Desventaja: 61 % de los primeros ciclos necesitan tres comidas con 6,5 µL, frente a las dos comidas inferidas en Ghana; la banda de Charlwood confunde tiempo y volumen. Falla cuando: se contrasta con Charlwood 2012.
*   **(c) Criterio "≥ 2 comidas"** sin banda: pierde precisión; no mide el umbral.

Recomendación de la investigación: **(a) con los criterios (i), (ii) como `gate` y (iii), E03 como `report`**, a revisar por el autor.

### D-3.8 — ¿Desde qué estados puede volar la hembra a picar tras alcanzar el umbral? (sin recomendación)

Necesaria para que la curva de 5.4 se ejerza y para el objetivo "más picaduras sin sitio de oviposición".

*   **(a) Sólo desde `HOST_SEEKING`** (como hoy): la hembra vuelve a picar al poner o al abandonar tras 7 días sin charca (P-j). Mecanismo: ninguno nuevo. Ventajas: nada que implementar. Desventajas: la curva no se ejerce (tope 0,68 desde 72 h; la hembra no vuela antes de ≈ 5 d, P-l); el "más picaduras sin sitio" ocurre sólo con 7 días de retraso. Falla cuando: se quiere la curva de D-3.2 b.
*   **(b) Además desde `OVIPOSITION_SEEKING`** (hembra grávida, con `p(h)` de la curva y `h >= 72`). Mecanismo: la cascada incluye a esas hembras; la ingesta suma al lote hasta el techo, sin cambiar de estado. Ventajas: la hembra sin charca vuelve a picar sin esperar al abandono; mecanismo único y pequeño. Desventajas: la zona 24–72 h de la curva sigue sin ejercerse; sin prueba directa publicada (9.6, `[EP]`).
*   **(c) Desde cualquier estado posterior a la comida** (`EGG_MATURING`, `GRAVID`, `OVIPOSITION_SEEKING`) con `p(h)`. Ventajas: ejerce la curva completa; da comidas múltiples dentro del ciclo (Norris 2010). Desventajas: la hembra puede picar con huevos inmaduros; más hembras en la cascada (coste de CPU); riesgo de sobreestimar picaduras si el ciclo es largo (P-l).

### D-3.9 — ¿Se reintroduce `probing_success_rate`? (sin recomendación)

La retiró el CHANGELOG el 2026-12-01 por no tener lector; el validador la rechaza. El Paso 3 le da un lector, pero la literatura no mide éxito por sondeo.

*   **(a) Reintroducir por especie** (0,9; *funestus* 0,7 `[EP]`), con entrada en el CHANGELOG que revoca la retirada y se añade a `SpeciesRow` (no a `GonotrophicParams`). Ventaja: representa aterrizajes sin ingesta (interrupción por defensa del huésped). Desventajas: el valor es `[EP]` (las cifras de laboratorio 0,89–0,95 son éxito por oportunidad, no por sondeo); una clave más en cinco superficies; E03 mecánico exige `p = 1` por `overrides`. Falla cuando: el valor real por sondeo es muy distinto.
*   **(b) No reintroducir**: todo aterrizaje aceptado es una comida y la interrupción queda dentro de la distribución de `v` (los volúmenes pequeños). Ventajas: una clave menos; sin valor inventado. Desventajas: no hay forma de representar la defensa del huésped o ITN (Paso 8/ITN lo requerirá); los ITN del plan madre dependen de un mecanismo aparte. Falla cuando: se introduzca una intervención que bloquea la picadura.
*   **(c) Reintroducir una sola clave global** `gonotrophic.probing_success_rate`. Ventaja: más simple que por fila. Desventaja: el estudio y el plan madre piden valor por especie.

### D-3.10 — Intervalo entre comidas del modelo (≈ 5 d frente a 2,0 d y 2,3–2,65 d medidos) (sin recomendación)

Hallazgo P-l. El Paso 3 no lo causa pero lo hereda: la curva, el reloj y los criterios de 9.6 dependen de él.

*   **(a) No cambiarlo**: `cycle_duration_days` = 2,0 y las transiciones intermedias de un día. Ventaja: no toca el calendario del motor ni los valores calibrados con él (Paso 6 y los escenarios E12). Desventaja: el modelo hace menos del doble de picaduras por hembra y ciclo que el campo.
*   **(b) Colapsar las transiciones de un paso** (`BLOOD_FED`, `RESTING`, `GRAVID` se resuelven en el mismo día) para que el intervalo = `ceil(cycle_duration_days)` + la espera de charca. Ventaja: el intervalo vuelve al orden de lo medido. Desventaja: cambia el motor para todos los pasos, no sólo el 3.
*   **(c) Reinterpretar la clave**: `cycle_duration_days` pasa a ser el intervalo total entre comidas y el motor ajusta la duración de `EGG_MATURING`. Ventaja: valor de campo de Charlwood 2012 (2,65 d, inferido). Desventaja: ese valor incluye la búsqueda de charca, que el motor ya simula aparte (doble conteo).

### D-3.11 — ¿Se añade `ARRESTED` al enum? (con recomendación por el cambio de alcance)

El plan madre lo añadía en el Paso 3 para el Paso 6; el autor difirió el Paso 6. **Esta decisión reabre parcialmente D-3.4** (que el autor cerró con "ARRESTED nuevo"): se pide confirmación.

*   **(a) No añadirlo** — **RECOMENDADA.** Ventajas: sin valor muerto, sin caso en `switch`, `viz_tx.cpp` y parser; el Paso 6 lo añade al final del enum sin renumerar. Desventajas: el Paso 6 toca el enum de nuevo. Falla cuando: otro paso necesita el valor antes.
*   **(b) Añadirlo reservado** (valor 10, caso no-op). Ventaja: el enum queda como el del plan madre. Desventaja: código sin uso y tests de un estado que nada alcanza.

### D-3.12 — ¿Volumen continuo o recuento de comidas? (sin recomendación; propuesta del revisor de diseño)

*   **(a) Volumen continuo** (este documento): lognormal, umbral en µL, lote ∝ volumen. Ventaja: el lote y E05 dependen del volumen; una comida parcial es un valor. Desventaja: 5–6 claves en µL cuyo valor absoluto es convención (R-1); más campos y tests.
*   **(b) Recuento de comidas:** al arrancar el ciclo se sortea `meals_needed` (1 o 2; q distinta en el primer ciclo, de Charlwood 2003 y Norris 2010) y se cuenta `meals_taken` (uint8); lote ∝ comidas, mismo techo. Ventaja: sin lognormal, σ, `meal_size_min_ul` ni float acumulado; mismos criterios de literatura de E03, E04, E06. Desventaja: se pierde la proporcionalidad continua con el volumen (E05) y la comida parcial no tiene tamaño; los umbrales en µL del estudio no se usan.

---

## 12. Preguntas abiertas

*   **Q-1 — σ_log del volumen en campo.** 0,30 sale del CV de laboratorio (27 %, Knöckel 2013); el estudio sugiere 0,40–0,45 en campo `[EP]`. Con 0,45 sube la fracción de comidas múltiples (34 %) y la del primer ciclo con una comida (12,8 %: viola 0/32).
*   **Q-2 — Valor absoluto del volumen.** Medidas primarias verificadas: 5,7 ± 1,53 µL (*An. gambiae* G3, membrana, Knöckel 2013); 1,65–1,84 µL (G3L, Lukenge 2024); 4,2 µL (*An. stephensi*, Graumans 2023); 3–4 µL (*An. coluzzii* en piel humana, Konopka 2026, archivo del repo). `blood_meal_target_ul` y `meal_size_min_ul` siguen `[EP]`.
*   **Q-4 — Interpretación absoluta o relativa de la curva de Takken** (5.4).
*   **Q-5 — Valores por especie:** la curva, `eggs_per_ul`, `egg_batch_max` y las razones de comida se heredan de *coluzzii* o *gambiae* s.s.; el 90 de techo y la sonda 0,7 de *funestus* del estudio no se pudieron verificar (el estudio cita PMC7955623 y un artículo de 2026 de *Parasites & Vectors*, ninguno abierto).
*   **Q-6 — `HOST_APPROACH` y `PROBING`:** ¿eliminar o mantener?
*   **Q-7 — Presupuesto de vuelo:** ¿un aterrizaje consume presupuesto adicional? Define cuántas comidas por noche caben.
*   **Q-8 — `age_days`:** sigue al Paso 6 (diferido); confirmar que no es necesario antes.
*   **Q-10 — Versión del esquema:** 5; confirmar.
*   **Q-11 — Campos del Parquet de depuración** (`blood_volume_ul` acumulado, volumen de la comida, objetivo, evento y `reopen_after_min`): E03–E06 y E11 dependen de ellos.
*   **Q-12 — Parser de escenarios:** `blood_volume_ul`, `cycles_completed` y `overrides` de comida (mediana, σ, sonda) en agentes sembrados.
*   **Q-13 — Test de P-l:** un test que mida los días entre dos comidas de una hembra con `aquatic` inmediato.
*   **Q-14 — Inanición de una teneral:** ¿mortalidad creciente entre los días 2 y 7 en vez de umbral duro? (D-3.5).
*   **Q-15 — Qué estadio ovárico equivale al "arranque"** del modelo, para comparar con Charlwood 2003.
*   **Q-17 — Retirar la curva** (`reopen_after_min`, `postprandial_reopen_*`, E11) si D-3.8 se cierra en (a) (5.4).
*   **Q-16 — Registrar las fuentes nuevas** en `papers/README.md` y `papers/REFERENCES.md` (no se tocaron en este paso) y citarlas en la documentación al implementar; la PR #64 rediseña el corpus.

---

## 13. Literatura y verificación

### 13.1 Verificación de las afirmaciones clave del estudio del autor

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

### 13.2 Archivos de `papers/anopheles-dynamics/` creados para este paso

`knockel-2013-blood-meal-volume-gambiae-hemoglobinometry.md`, `charlwood-2012-feeding-frequency-survival-gambiae-ghana.md`, `yaro-2006-reproductive-output-gambiae-molecular-forms-mali.md`, `roitberg-gordon-2005-blood-meal-fecundity-curve-gambiae.md`, `briegel-1990-fecundity-metabolism-body-size-anopheles.md`, `fernandes-briegel-2005-reproductive-physiology-gambiae-atroparvus.md`, `nouage-2020-funestus-blood-meal-size-metabolic-resistance.md`, `villena-2022-temperature-suitability-gambiae-stephensi-efd.md`, `lyimo-takken-1993-body-size-fecundity-pregravid-gambiae-tanzania.md`, `phasomkusolsil-2011-temperature-fecundity-dirus-sawadwongporni.md`, `afrane-2005-microclimate-gonotrophic-cycle-duration-gambiae-kenya.md`, `beck-johnson-2013-temperature-anopheles-population-dynamics-dde.md`, `shapiro-2017-temperature-mosquito-parasite-traits-stephensi.md`, `manda-2007-plant-sugar-survival-fecundity-anopheles-gambiae.md`, `gary-2004-honeydew-extrafloral-nectar-survival-anopheles-gambiae.md`, `gary-2006-diel-timing-frequency-sugar-feeding-anopheles-gambiae.md`, `straif-beier-1996-sugar-availability-blood-feeding-anopheles-gambiae.md`, `beier-1996-frequent-blood-restrictive-sugar-feeding-western-kenya.md`, `takken-1998-body-size-host-seeking-blood-meal-utilization-anopheles-gambiae.md`, `stone-2009-2012-sugar-deprivation-mesocosm-first-meal-choice.md`, `omondi-2022-natural-sugar-feeding-rates-anopheles-western-kenya.md`. Son resúmenes propios (cita, DOI/PMID, valores) sin texto con derechos. Casi todos se leyeron a nivel de resumen; los textos completos leídos: Charlwood 2003, Knöckel 2013, Uehara 2026, Villena 2022, Manda 2007, Stone 2012 y parcialmente Takken 2024.

Ya existían y se usan: Takken 2001, Uehara 2026, Nkahe 2020, Norris 2010, Charlwood 2003, Briegel y Hörler 1993, Klowden y Briegel 1994, Klowden y Lea 1978, Das 2017, Konopka 2026, Yaro 2012. Se prevé citarlos en la documentación al implementar.

### 13.3 Verificación pendiente

*   No se ha ejecutado ningún test ni escenario: los cálculos de 9 son a mano y por Monte Carlo en Python.
*   P-l (≈ 5 d) es lectura de código.
*   Textos completos no leídos: Takken 2001, Charlwood 2012, Yaro 2006, Briegel 1990, Roitberg y Gordon 2005, Fernandes y Briegel 2005, Mordecai 2013, Takken 1998.
*   Scott 2006, Das 2017, Yaro 2012, Klowden y Lea 1978 y Konopka 2026 se citan desde archivos del repo.
*   No se leyó completo `test_mosquito_submodel.cpp` ni `test_scenarios.py`.
