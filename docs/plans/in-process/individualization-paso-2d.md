# Paso 2d — Movilidad cotidiana con rutinas predefinidas

Borrador EGM, versión 4 (ronda 2: con las respuestas del autor del 2026-12-03). No es el plan: el plan madre es `individualization-and-movement.md` (§15.3 y "Paso 2d"). **Estado: borrador para revisión del autor.** Las decisiones D-3, D-8 y D-9 llevan una opción **RECOMENDADA** por investigación, para que el autor la revise; el resto está cerrado.

Leyenda de tiers: **[M]** medido en este repo; **[P]** publicado (fuente citada y comprobada contra PubMed); **[A]** ajuste de ingeniería, sin fuente; **[EP]** estimación propia o supuesto sin fuente; **[I]** inferencia (aritmética o geometría sobre datos [P]).

---

## Glosario

* **Hembra**: mosquito adulto hembra (`MosquitoSoA`). **Persona**: agente humano individual (`HumanSoA`, Paso 2a).
* **Fase**: tramo del día: DAY 06–18 h, EVENING 18–22 h, NIGHT 22–04 h, DAWN 04–06 h.
* **Fase de salida** (`F_out`): la única fase en que una persona que sale está fuera de su casa. Decidida: EVENING.
* **Rutina**: desplazamiento `(dx, dy)` en metros, relativo a la casa, aplicado en `F_out`. Fuera de `F_out` la persona está en su casa.
* **Biblioteca**: las `K` rutinas de una corrida, generadas una vez.
* **Índice de bins**: rejilla de celdas de 25 m (`HumanCompartmentGrid`) que usa la cascada para hallar personas cerca de un punto.
* **Concentración `s`**: fracción de picaduras humanas sobre las 10 personas más picadas.
* **Corrida de referencia**: Paso 2b con `--debug`, Accra, 60 días, semilla 42 (`runs/step5-2b/accra-coastal/`, repo principal).

---

## Resumen

Cada persona recibe una rutina de una biblioteca de `K = 0,10 · N` rutinas; en EVENING una fracción `q` de las personas está en `casa + rutina`, el resto del día en casa. Es un mecanismo de dos estados por persona (casa / fuera), sin caminos.

Cuatro hallazgos de esta ronda condicionan el paso:

1. **Con la rutina fija (D-2 a), el mecanismo no puede bajar `s` en una población uniforme.** Medido en la corrida de referencia: `s_0 = 57,9 %` y las 10 personas más picadas están en 10 celdas distintas; en la celda más picada 5 personas reciben picaduras, a menos de 50 m unas de otras, y una de ellas el 73 % (§ 1). Es la forma de "muchas hembras que parten del mismo sitio eligen la misma persona más cercana". Con densidad `d` de personas por m² y rutinas uniformes, la densidad esperada de personas cerca de un punto interior del AOI en EVENING es `(1−q)d + q·d = d` (supone densidad de casas uniforme en un entorno de 1 km; en Accra la densidad varía entre celdas, el recorte apila gente en el borde y no hay máscara de agua, así que es una predicción de orden cero, no una ley): la misma que sin rutinas (§ 7.3). Cambia **quién** está más cerca, no cuántas personas hay cerca; con rutina fija, cada día gana la misma persona. Para repartir hace falta que la rutina varíe de día en día (rotación, descartada en D-2 a por decisión del autor) o cambiar la regla de elección (D-4, otro paso). Este paso se entrega por su propio valor (posiciones por fase, hueco de exposición), no por mover `s`.
2. **El reordenado fase-mayor del bucle de vuelo no hace falta.** Con la rutina fija y una sola fase de salida, la posición de una persona toma sólo dos valores. Basta un segundo índice de bins, construido una vez, para la fase `F_out` (D-8, RECOMENDADA). El bucle de vuelo por hembra queda como está, el orden de los sorteos no cambia y el caso "mecanismo apagado" es idéntico bit a bit por construcción. Corrección a la v3: la afirmación de que el reordenado cambia el orden de los sorteos de transmisión era errónea, porque las picaduras ya se aplican en un segundo pase serial en orden SoA (`mosquito_submodel.cpp:708-713`, `:771`; el vuelo del pase 1 sólo lee posiciones, así que dos índices de sólo lectura son seguros en paralelo).
3. **La población de la corrida de referencia es N = 5 640 276** [M], no 148 ni 155 (esas cifras eran de un escenario sintético). Por eso `routine_id` es `uint32` (con `K = 10 %·N` = 564 028 > 65 535). El plan madre §15.3 dice "2 B" y "`K × fases × 2` valores": **debe corregirse** a 4 B por persona y `K × 2` valores, porque la biblioteca guarda un solo desplazamiento por rutina.
4. **El radio de 200 m del borrador anterior no tiene fuente y es 5 veces menor que lo publicado.** La recomendación de D-3 es `R = 1 000 m`.

---

## 1. Problema y mediciones

Fuente: `runs/step5-2b/accra-coastal/accra-coastal-test_abm_seed0042_{bites,transmission}.json/parquet`, repo principal. Filtro `host == 'HUMAN'`. Medido en esta ronda con `scratchpad/m2d*.py` (pandas).

| Magnitud | Valor [M] | Nota |
|---|---|---|
| Población `N` | **5 640 276** | `transmission.json: total_human_population`; coherente con los `slot` de `human_id` (hasta 8 754 en la celda 2843). Resuelve P-1. |
| Picaduras humanas | 2 696 | |
| Personas con ≥ 1 picadura | 155 (0,003 % de N) | |
| `s_0` | **57,9 %** | Coincide con el 58 % del plan madre. |
| Persona más picada | 202 picaduras (7,5 %), de 132 hembras distintas | Las 10 primeras: 86–132 hembras distintas cada una. |
| Celdas de 1 km con alguna picadura humana | 20 | Las 10 personas más picadas están en 10 celdas distintas. |
| Celda más picada (46, 37) | 220 picaduras, 5 personas, a ≤ 50 m entre sí | La primera persona recibe 160 (73 %); la segunda 56. |
| Hembras con ≥ 2 picaduras | 481 | 268 de ellas picaron a más de una persona. |
| Pares de picaduras consecutivas de una misma hembra | 761; 51,5 % sobre la misma persona | Mediana de 7 días entre ellas. Sólo 392 de las 2 696 picaduras repiten persona. |
| Picaduras por fase | EVENING 2 476 (91,8 %), NIGHT 169, DAWN 51, DAY 0 | |

Lectura: la concentración no viene de unas pocas hembras que repiten persona (392 repeticiones de 2 696), viene de **muchas hembras distintas** (hasta 132) que acaban sobre la misma persona. Eso es lo que se espera si las hembras parten de un mismo punto y bloquean a la persona más cercana. No se ha verificado dónde parten (medición F, § 7.4); el dato es coherente con ello, no lo prueba.

Causa en el código: personas fijas (`cur_x = home_x`, `human_state.hpp:52-53`); detección con `nearest_to_segment` (`host_cascade.cpp:129`, `:355`) que, en caso de empate, devuelve el último índice (`human_state.cpp:257`, `d2 <= best_d2`).

---

## 2. Objetivos y no objetivos

### Criterios de aceptación

1. **Mecanismo apagado** (`out_radius_person_m = 0` o `out_fraction = 0`): la corrida es idéntica bit a bit a la de referencia. No se construye el segundo índice; la ruta de código es la actual.
2. **Mecanismo activo**: la posición de cada persona es `casa` fuera de `F_out` y `casa + rutina` en `F_out` (o `casa`, si su rutina es la nula); la cascada usa el índice de la fase; las infecciones e incidencia siguen en la celda de casa (casos B–G de § 7.2).
3. **Coste medido** del segundo índice en RAM y CPU (§ 7.4, A).

### Métrica informativa (no es criterio)

`s` en E27 y en Accra, contra la predicción de § 7.3 (sin descenso apreciable con rutina fija).

### No objetivos

* Caminos o trayectorias: una posición por fase, salto instantáneo.
* Rotación diaria de la rutina (D-2 a: fija; es un prior a calibrar).
* Movilidad entre días, pernoctas fuera, viajes largos, tipos "retornador/explorador", memoria de lugares, destinos con ley de potencias (§ 5.2).
* Cambiar la cascada o la regla de elección (D-4, otro paso).
* Protección por vivienda o mallas (D-5 B sólo deja el hueco).
* Ganado: ya no hay ganado individual (el 2c pasó a ser calibración de picaduras no humanas, `individualization-calibracion-picaduras.md`); este paso es sólo de personas.

---

## 3. Decisiones cerradas del autor (2026-12-03)

| Id | Decisión | Opción del borrador v3 | Consecuencia en este plan |
|---|---|---|---|
| D-1 | Tamaño de la biblioteca | **b**: `K = x · N`, `x = 0,10` | `K = max(1, round(x·N))`; `routine_id` `uint32`; clave `mobility.library_fraction`. |
| D-2 | Fase de salida y rotación | **a**: salida en EVENING, rutina fija. **«Este comportamiento es un prior a calibrar en el futuro.»** | `F_out = EVENING`, sin rotación. Marcado [A, prior a calibrar] en todo el plan y en la documentación al implementar. |
| D-5 | Hueco dentro/fuera de vivienda | **B**: un bit "dentro" por fase, 1 B por persona | Contrato en § 4.3; se reserva el campo, nadie lo lee en este paso. |
| D-7 | Claves nuevas frente a §12.4 | **A**: rebanada nueva (v5), se relaja §12.4 para este paso | `version: 4 → 5` con el bloque `mobility:`. |
| D-4 | Regla de elección | de otro paso | Sigue como dependencia (§ 4.1). |

D-3 y D-8 se contestaron con "investigar / elegir lo más eficiente": van a § 9 con la opción recomendada. D-9 (fracción de personas fuera) es nueva y surge de este diseño.

---

## 4. Diseño

### 4.1 Mecanismo

* **Biblioteca** (una vez por corrida, tras fijar la población): para `r` en `0..K−1`, con un flujo de `derive_substream_seed(master, etiqueta_nueva)` (`prng.hpp:62`; `stream_of` es una lambda local de `cascade_feeding_pass`, `mosquito_submodel.cpp:726-731`, no sirve):
  1. Con probabilidad `1 − q` la rutina es nula `(0, 0)`.
  2. Si no: `θ` uniforme en `[0, 2π)`, `ρ = R·sqrt(u)`, `u` uniforme en `(0,1)`; `o_r = (ρ cos θ, ρ sin θ)` [A: disco uniforme].
  Sólo se guarda `o_r` (2 `float`). RAM: `8·K` B = 4,5 MB para Accra [cálculo].
* **`routine_id`**: `splitmix64(seed ⊕ (human_id · 0x9E3779B97F4A7C15) ⊕ SALT_ROUTINE) mod K`, patrón de `uniform_in_cell` (`human_state.cpp:31-37`); función pura, `uint32_t` (4 B) y se rellena en `init`/`set_individuals` (`HumanSoA` no tiene `swap`/`resize`; si alguna vez se compacta, el campo debe viajar con la persona). `SALT_ROUTINE` y la etiqueta se fijan al implementar (R-7).
* **Posición**: `pos(i, fase) = casa_i` si `fase ≠ F_out`; `clamp(casa_i + o_{routine_id(i)})` al rectángulo del AOI si `fase = F_out`. Sin máscara de agua (R-4). `cur_x/cur_y` siguen siendo la casa; no cambian el volcado de debug ni `viz_tx`.
* **Dos índices de bins**: `build_spatial_index` construye el de casa como hoy; si el mecanismo está activo construye un segundo (`bin_begin_out_`, `bin_people_out_`) con las posiciones de `F_out`, una sola vez. `nearest_to_segment(..., bool out)` elige el índice y la posición. La posición del bloqueo (`track_step`, `host_cascade.cpp:183`) y el evento de picadura (`mosquito_submodel.cpp:836-837`) llaman a `pos(i, fase)`. En `fly_phase` la fase ya es argumento (`host_cascade.cpp`): `out = (phase == F_out)`; no cambia la firma ni el bucle de `fly` (`:733-768`).
* La hembra sigue picando como mucho una vez al día (`break`, `:766`). No se añade estado, pero `fs.locked_person` ya cruza fases (R-10): el caso A sigue siendo idéntico porque, apagado, nada cambia de posición.

### 4.2 Qué fase actúa

| Fuente | EVENING (18–22) | NIGHT (22–04) | DAWN (04–06) | DAY (06–18) | Tier |
|---|---|---|---|---|---|
| Peso de actividad del modelo, gambiae_ss | 10 % | 80 % | 8 % | 2 % | [A] `model_constants.yaml:93` |
| Picaduras humanas, corrida de referencia | **91,8 %** | 6,3 % | 1,9 % | 0 % | [M] |
| Picaduras de *An. coluzzii*, Ghana (Akuoko 2024, HLC) | 25,5 % | 48,0 % | 26,5 % | no medido | [P] |
| Personas fuera de casa, Busia, Kenia (Odero 2024) | 58 % a 17–18 h, decrece | 10 % de noche | 40 % a 06–07 h | no medido | [P] |

D-2 a elige EVENING: la fase con 91,8 % de las picaduras del modelo. Ese 91,8 % frente al 25,5 % de Akuoko puede ser un artefacto de la cascada (la hembra pica en la primera fase con hospedero detectado); no está establecido (P-2). Odero (17–18 h) es anterior al inicio de EVENING: el 34 % de D-9 es una media supuesta [EP].

### 4.3 Contrato de exposición dentro/fuera de vivienda (D-5 B)

Para el plan de calibración de picaduras (`individualization-calibracion-picaduras.md`, de otro agente), que calcula la fracción dentro/fuera por celda con el terreno y la movilidad de este plan, este paso ofrece:

1. **`position(i, fase)`**: coordenadas en metros de la persona en cada fase (§ 4.1). En NIGHT, DAWN y DAY la persona está en su casa; en EVENING está en `casa` (si su rutina es nula) o en `casa + rutina`.
2. **`is_away(i, fase)`**: verdadero sólo si `fase = F_out` y la rutina de `i` no es nula. Si es verdadero, la persona **no está en su vivienda**; la calibración debe tratarla como fuera de vivienda. Si es falso, la persona está en su casa, y si está dentro o fuera de la vivienda lo decide el bit siguiente.
3. **`indoor_mask[i]`** (`uint8_t`, 1 B por persona): el bit `p` indica que, en la fase `p`, la persona estando en casa está **dentro de la vivienda**. Este paso reserva y compacta el campo (con `swap`/`resize`) y lo inicializa a 0 ("sin definir"); **nadie lo lee ni lo escribe en este paso**. Lo escribe la calibración.
4. **Celda de exposición**: la celda que contiene `position(i, fase)`; la de infección sigue siendo la celda de casa (`cell_id`). La fracción dentro/fuera por celda se calcula contando personas por celda de `position(i, fase)`.

**Ajuste con `individualization-calibracion-picaduras.md` (leído en esta ronda).** Ese plan usa la movilidad como un escalar por fase: ι(c, F_out) × (1 − x), con `x` la fracción con rutina de salida (aquí `out_fraction = q`) y `F_out` (aquí `out_phase`); no lee `position(i, fase)`, `is_away` ni `indoor_mask`: sus fracciones dentro/fuera son una tabla por fase (`host_seeking.indoor_people_fraction`) y un factor por celda. Contrato mínimo que basta hoy: exponer `q` y `F_out` como constantes de configuración y garantizar que la asignación de rutinas es función pura de `human_id` y reparte por igual entre celdas. `position`, `is_away` e `indoor_mask` quedan como hueco (D-5 B del autor) sin consumidor conocido: si la calibración no los usa al integrarse, eliminar `indoor_mask` (R-5). Su estimación de que la movilidad mueve el HBI menos de 1 punto es coherente con que este paso sea de bajo efecto.

No se implementa ningún factor de protección. Riesgo: contar dos veces la endofilia (`indoor_fraction_urban`, `host_landscape.cpp:111-117`) si la calibración y la cascada la aplican a la vez.

### 4.4 Claves nuevas (D-7 A: `version: 4 → 5`)

| Clave | Tipo | Rango | Valor provisional | Tier |
|---|---|---|---|---|
| `mobility.library_fraction` | float | (0, 1] | 0,10 | [A], autor (D-1 b) |
| `mobility.out_phase` | enum DAY/EVENING/NIGHT | — | `EVENING` | [A, prior a calibrar] (D-2 a) |
| `mobility.out_radius_person_m` | float | ≥ 0 | **1 000** (D-3, recomendado) | [EP] derivado de [P] (§ 5.1): orden de magnitud, no medida |
| `mobility.out_fraction` | float | [0, 1] | **0,34** (D-9, recomendado) | [EP] |

`out_radius_person_m = 0` o `out_fraction = 0` apaga el mecanismo. Las cuatro claves van en las cinco superficies de §12.1.

### 4.5 Invariante de celda de casa

El evento de picadura guarda `(row, col)` de la celda de casa y `(x, y)` de la posición en la fase: en EVENING pueden discrepar. Los análisis de `bites.parquet` deben saberlo; se documenta al implementar.

Infección, incidencia, `pick_person(row, col)` y `expose` usan la celda de casa (`cell_begin_`, `human_state.cpp:283-287`; `pick_person` `:507`; `expose` `:519`). Sin cambio. P-5 sigue abierta (infectividad de la persona o de la celda de la picadura).

### 4.6 Fases de implementación

* **F1 — Biblioteca, `routine_id`, `indoor_mask`, claves**. Casos B, E, F, G de § 7.2.
* **F2 — Segundo índice y posición por fase**, apagado por defecto. Casos A, C, D, H.
* **F3 — E27 y corrida de Accra (informativa)**.

### 4.7 Firmas previstas, regla de bloqueo y pruebas añadidas (ronda 2)

* **API (C++)**: `struct RoutineLibrary { static RoutineLibrary generate(uint64_t master_seed, int64_t n_people, const MobilityConfig&); uint32_t routine_id(int64_t human_id) const; std::pair<float,float> offset(uint32_t r) const; }`, propiedad de `HumanCompartmentGrid`. `HumanCompartmentGrid::position(size_t i, bool out) const -> std::pair<float,float>`; `nearest_to_segment(x0,y0,x1,y1,radius, SegmentHit&, bool out = false) const -> bool` (el valor por defecto conserva todas las llamadas actuales). `is_away(size_t i) const -> bool` (verdadero si el offset de `i` no es nulo; `F_out` único). `MobilityConfig {float library_fraction; Phase out_phase; float out_radius_person_m; float out_fraction;}`. Son una propuesta; los nombres exactos se fijan en F1.
* **`out_phase`**: el enum admite DAY/EVENING/NIGHT en la configuración y el código lo trata con la misma ruta; D-2 a sólo fija el valor por defecto (EVENING).
* **R-10, regla propuesta**: al empezar una fase en la que cambia la posición de la persona bloqueada (`is_away(i)` y la fase es `F_out` o la anterior a ella), el bloqueo se mantiene y `track_step` sigue a la persona en su nueva posición; si queda a más de `olfactory_radius_m`, el bloqueo se suelta como hoy (`host_cascade.cpp:201`). Es la regla más simple (sin estado nuevo); se mide cuántos casos afecta (medición F).
* **Caso A, artefactos**: se compara `bites.parquet` y `transmission.json` de la corrida de referencia con los de la rama (misma semilla y comando de §1), no el volcado de configuración (su golden sube de versión). En CI se usa un escenario sintético pequeño con hash dorado de `bites.parquet`; la corrida de Accra es manual.
* **Pruebas añadidas**: J. `set_individuals` tras construir el índice invalida ambos índices (R-9). K. Bloqueo que cruza a `F_out` (R-10). L. Paridad Python↔C++ y rechazo de `out_fraction ∉ [0,1]`, `out_radius < 0`, `library_fraction ∉ (0,1]`. M. Aserción de R-6 con mensaje de error de configuración al cargar. N. Empate entre dos personas, una con rutina nula y otra desplazada exactamente a la misma posición: gana el índice mayor dentro del índice de la fase.
* **Fases** (corrección): F1 = biblioteca, `routine_id`, `indoor_mask`, `MobilityConfig`, claves en las cinco superficies, `version: 4 → 5`, CMake y cableado en `engine.cpp`; F2 = segundo índice y posición por fase (apagado por defecto); F3 = E27 (N, réplicas y `E27.json` se fijan en F3) y corrida de Accra.
* Fuera del alcance de este plan: la corrección del plan madre §15.3 (anotada en § 10 para quien lo integre) y la documentación (`abm.pdf`), que sigue la regla de AGENTS.md al implementar.

---

## 5. Evidencia

### 5.1 Radio de salida (D-3)

El autor pidió, textual, «Buscar en internet; lo que me convencería más sería usar algún prior tipo según». **La frase llegó cortada.** Se interpretó como «un prior según el entorno» (rural, periurbano, urbano) y se buscó eso, con el estudio del autor como punto de partida.

Verificado contra PubMed (resúmenes):

| Cifra | Fuente | Verificado |
|---|---|---|
| Mediana de **2,8 km/día** recorridos y **4,6 h/día** fuera de casa; 3,5 km/día en seca frente a 2,2 en lluvias; hombres 3,8 frente a mujeres 2,0; hasta 500 km | Hast 2022, Mutasa (Zimbabue, rural), 184 participantes, doi:10.1186/s12879-022-07903-4, PMID 36522643 | Sí |
| El 2,8 km es **distancia recorrida**, no distancia máxima a la casa | misma | Sí (la medida es "km traveled") |
| Mediana de 10,6 % del tiempo fuera del recinto (RIC 5,8–23,8); 5,6 % (RIC 1,7–14,9) en horas de picadura | Searle 2017, Choma (Zambia, rural), doi:10.1098/rsos.170046, PMID 28573009 | Sí |
| 81,0 % de los movimientos a < 1 km de la casa; 582 residentes, 2,3 millones de puntos | Vazquez-Prokopec 2013, Iquitos (Perú, ciudad pobre), doi:10.1371/journal.pone.0058802, PMID 23577059 | Sí |
| 79–100 % de la exposición a *Anopheles* ocurre dentro de la vivienda, seis sitios rurales de África | Huho 2013, doi:10.1093/ije/dys214, PMID 23396849 | Sí |
| 58 % fuera de casa a 17–18 h, 10 % de noche, 40 % a 06–07 h | Odero 2024, Busia (Kenia), doi:10.1186/s12936-024-04893-3, PMID 38438933 | Sí |
| Horas fuera en horas de picadura (1,2 h/noche en Mutasa, 1,6 en Nchelenge); mitad de la gente a < 5 km en un mes; 38 % a > 10 km; 23 % durmió fuera; RIC de 2,8 km | Hast 2022, Hast 2019 (PMID 31426819) | **No verificado**: no figuran en los resúmenes |

**Ningún estudio compara entornos con la misma métrica** en África subsahariana; el estudio del autor lo admite («no existe ningún estudio que compare las cinco categorías»). Los datos por categoría urbana de su tabla (C1–C5) son inferencias del propio estudio [I]. Lo que sí hay son dos puntos: una ciudad pobre (Iquitos, ~1 km) y una zona rural (Mutasa, 2,8 km de recorrido ⇒ unos 1,4 km de desplazamiento si es una ida y vuelta, aritmética [I]).

Opciones en § 9, D-3.

### 5.2 El estudio del autor: qué se usa y qué se descarta

Se verificaron las cifras clave (tabla de § 5.1). Hallazgos del análisis:

* **Usado**: el principio "lo que importa para *Anopheles* es dónde duerme la persona" (Huho: 79–100 % en interiores); la fase de salida corta; el orden de magnitud de 1 km; los dos puntos Iquitos/Mutasa.
* **Señal de alerta**: el estudio afirma que la gente pasa "85–90 % del tiempo en el recinto" y que "la mayoría pasa casi toda la noche en casa", pero sus propias cifras de Mutasa y Nchelenge (4,6–4,7 h/día fuera) equivalen a ~19 % del día fuera. Sólo Choma da 89 % en casa. El resumen de Mutasa por los propios autores es "altamente móviles" (hasta 500 km). La frase del estudio no es una constante.
* **Descartado por no ser necesario** (se mantiene la regla "lo más eficiente, sin complicarse"): la tipología de cinco celdas C1–C5 con DEGURBA (sus parámetros son todos [I]); Bernoulli diaria de salir, binomial negativa de destinos, ancla de trabajo, lognormal más ley de potencias (Gonzalez 2008, Song 2010, Schläpfer 2021); memoria de 25 lugares; retornadores y exploradores; pernocta fuera (1–3 % por noche, [I]); ley de visitación; estacionalidad (3,5 frente a 2,2 km/día). Cada uno exige datos de calibración que no existen para Ghana y sólo cambia la exposición de forma indirecta.
* **No verificado**: los parámetros de EPR (ρ = 0,6, γ = 0,21) y la cifra de conductores de EE. UU. (el propio estudio lo declara).

Lección del módulo antiguo borrado el 2026-11-19: movía la densidad por celda con datos externos, no a las personas; no se reintroduce (`git show 9a77e07^`).

### 5.3 Ganado

Sin objeto: ya no hay ganado individual. (Zeru 2020, PMID 32571402, y Lyimo 2012, PMID 23253167, no daban rangos de pastoreo.)

### 5.4 Literatura a citar al implementar

Hast 2022; Hast 2019; Searle 2017; Vazquez-Prokopec 2013; Huho 2013; Odero 2024; Akuoko 2024. Resúmenes en `papers/abm-geospatial/` (excepto Akuoko, ya en `papers/anopheles-dynamics/`).

---

## 6. Archivos que toca

Verificado en el worktree `docs/individualization-remaining-steps` (base `611d256`; el repo principal está en una rama anterior a charcas).

| Archivo | Acción | Motivo |
|---|---|---|
| `abm/include/mal_abm_fast/human_state.hpp` | modifica | `HumanSoA` (`:47-61`): `routine_id` (`uint32`), `indoor_mask` (`uint8`). Segundo índice (`bin_begin_out_`, `bin_people_out_`); `nearest_to_segment(..., bool out)` (`:179`) y `position(i, out)`; comentarios de `:52` y `:166-172`. |
| `abm/src/human_state.cpp` | modifica | `clear()`/`reserve()` (`:57-67`); `build_spatial_index` (`:219-220`, la lambda `key`) se parametriza por posición para construir el índice de salida; `nearest_to_segment` (`:231-277`) elige índice y lee la posición con `out` en las cuatro lecturas de `cur_x/cur_y` (`:251-252`, `:265-266`); actualizar el comentario de `human_state.hpp:169-171`. |
| `abm/include/mal_abm_fast/routine_library.hpp`, `abm/src/routine_library.cpp` | **nuevos** | Generación de la biblioteca y asignación de `routine_id`. |
| `abm/src/host_cascade.cpp` | modifica | La struct local `Flight` (definida en `:29`, instanciada en `:346`) lleva `out` hasta `explore_step` y `track_step`; `track_step` (`:183`): posición con `out`; llamadas a `nearest_to_segment` (`:129`, `:355`): `out = (fase == F_out)`. Sin cambio de firma. |
| `abm/src/mosquito_submodel.cpp` | modifica (una línea) | Evento de picadura (`:836-837`): `pos(pi, fase)`. **Sin tocar `fly` ni `cascade_feeding_pass`**: no choca con los pasos 3 y 6. |
| `abm/src/engine.cpp` | modifica | Construye biblioteca e índices tras fijar la población (`:139`, `build_spatial_index`). |
| `abm/CMakeLists.txt`, `abm/src/CMakeLists.txt` | modifica | Registrar `routine_library.cpp`. |
| `mal-core/config/model_constants.yaml` | modifica | Bloque `mobility:` y `version: 4 → 5` (`:6`). |
| `mal-core/src/mal_core/config_validation.py` | modifica | Modelo nuevo sobre `_StrictModel` (`:106`); no hay clase `Mobility`. |
| `abm/include/mal_abm_fast/config.hpp`, `abm/src/config.cc`, `abm/src/config_dump.cpp` | modifica | Struct, lectura, volcado. |
| `mal-core/tests/test_config_validation.py`, `abm/tests/test_config_engine_golden.cpp` | modifica | Paridad y golden (excluido del caso A). |
| `abm/tests/test_human_routines.cpp`, `abm/tests/CMakeLists.txt` | **nuevo**/modifica | Casos de § 7.2. |
| `abm/tests/scenarios/catalog.yaml`, `harness.py`, `E27.json` | modifica/**nuevo** | E27 (el catálogo llega a E26; `catalog.yaml:988`). |

Cambios respecto a la v3: `debug_parquet_writer.cpp` y `viz_tx.cpp` ya no se tocan (`cur_x` sigue siendo la casa); `host_cascade.hpp` y `FlightState` no cambian.

---

## 7. Escenario, pruebas y mediciones

### 7.1 Línea base

Con `N = 5 640 276`, el reparto uniforme da `10/N ≈ 1,8·10⁻⁶`: el umbral informativo `10/N + ½(s_0 − 10/N)` queda en **`≈ 0,29`** para `s_0 = 0,579`. Es una convención [EP] y sólo informativa.

### 7.2 Casos de `test_human_routines.cpp`

| Caso | Entrada | Aserción |
|---|---|---|
| A. Apagado | `out_radius_person_m = 0`, corrida de referencia | Idéntica bit a bit a la de referencia; no se asigna el índice de salida |
| B. Determinismo | misma semilla, dos generaciones | `o_r` idénticos |
| C. Cierre | cualquier `r` | `pos(i, fase) = casa` en las fases ≠ `F_out` |
| D. Recorte | casa en el borde, `R` grande | `pos` dentro del rectángulo; sin RNG extra |
| E. `routine_id` | `K = 1` y `K = 564 028` | Todos `0`; valores en `[0, K)`; `uint32` no desborda con `K > 65 535` |
| F. Función pura | mismo `human_id`, orden distinto | Mismo `routine_id` |
| G. Relleno | `init` y `set_individuals` | `routine_id` e `indoor_mask` tienen el tamaño de `N` y `routine_id` coincide con la función pura de `human_id` |
| H. Fracción fuera | `q = 0,34`, `K` grande | La fracción de rutinas nulas es `1 − q` ± 3σ |
| I. Índices | persona con rutina no nula | Está en ambos índices, con `pos` distinta de la casa (salvo recorte); el orden de empates es determinista (`d2 <= best_d2`, último índice gana, dentro de cada índice) |

### 7.3 Escenario E27 (sintético, informativo) y cálculo a mano

* AOI `accra-synth-10x10`, `N` a fijar en F3 para que `s_control ≥ 0,50` (con 1 500 personas no hay competencia y E27 saldría no válido; orden de 10⁵ personas en 100 km², `d ≈ 10⁻³ /m²`) (`d = 1 500 / 10⁸ m² = 1,5·10⁻⁵ /m²`), semilla `20261202` [EP]; una charca fija; brazos: control (`R = 0`) y tratamiento (`R = 1 000 m`, `q = 0,34`, `F_out = EVENING`).
* **Predicción pre-registrada (cálculo a mano)**: con rutinas uniformes y homes uniformes, la densidad de personas fuera cerca de un punto es `q·d`, la de las que están en casa `(1−q)·d`: total `d`, igual al control. Número esperado de personas a ≤ 100 m del punto (radio de la banda de CO₂, `co2_activation_radius_m`; el de bloqueo es 50 m): `d·π·100² ≈ 0,47` (E27) y `≈ 275` (celda de Accra con 8 754 personas, `d ≈ 8,75·10⁻³ /m²`). E27 con `N = 1 500` casi no tiene competencia entre vecinos: se sube a `N` mayor o se usa una celda densa, con ≥ 10 réplicas de semilla e intervalo, antes de leer `s`. La persona más cercana cambia, no la ley de cuántas hay: **`s_tratamiento` dentro de la variación entre semillas del control** (se fija el umbral con la desviación de `s_control` en las réplicas, no un 0,9 arbitrario; se registra también la cota superior: `s` no debe subir). Si `s` baja claramente, hay otro efecto no previsto y se investiga.
* No es criterio de aceptación (§ 2). Precondición: `s_control ≥ 0,50`; si no, E27 se marca no válido.

### 7.4 Mediciones

Hechas (§ 1): N, `s_0`, concentración por celda, repeticiones por hembra (antes B y E de la v3).

Por hacer, baratas:

* **A.** Tiempo de construir el índice de Accra (5 465 600 bins) y RSS antes/después de activar el segundo índice. Cálculo previo: `bin_begin_` 43,7 MB + `bin_people_` 22,6 MB = **66,3 MB**; `routine_id` 22,6 MB; `indoor_mask` 5,6 MB; biblioteca 4,5 MB: **≈ 99 MB** frente a `HumanSoA` de 34 B × N = 191,8 MB (+52 %) [cálculo].
* **F.** Premisa de D-4: distancia entre el punto de partida de la hembra y la persona bloqueada, en la corrida con `--debug`; fracción de bloqueos a ≤ 50 m ya en el primer instante.
* **C.** Corrida de Accra a 60 días con el tratamiento (informativa).

---

## 8. Riesgos y conflictos

| Id | Riesgo | Mitigación |
|---|---|---|
| R-1 | La rutina fija no reparte (§ 1, predicción de § 7.3) | Declarado; D-2 a es del autor; la alternativa es rotación (otro paso) o D-4 |
| R-2 | El 91,8 % en EVENING puede ser artefacto de la cascada | P-2; no se corrige aquí |
| R-3 | +99 MB de RAM en Accra; AOI mayores (límite de `3·10⁷` bins en `build_spatial_index`) escalan `bin_begin_` a 240 MB por índice | Medición A; el índice de salida puede usar bins de 50 m (÷4) |
| R-4 | Posición en agua o celda no habitable | Recorte al AOI; máscara fuera de este paso |
| R-5 | `indoor_mask` sin lector: campo muerto hasta la calibración | Aceptado por D-5 B; se elimina si la calibración no lo usa |
| R-6 | `N < K` o `K ≥ 2³²` | Aserción en carga |
| R-7 | `SALT_ROUTINE` y etiqueta | Se fijan en F1 |
| R-9 | `rebuild_cell_index_()` vacía el índice de casa (`human_state.cpp:280-281`; lo llaman `init` y `set_individuals`) | Invalidar también `bin_begin_out_`/`bin_people_out_` en ese punto |
| R-10 | `fs.locked_person` persiste entre fases (`host_cascade.hpp:103`): una hembra bloqueada en NIGHT vería a la persona saltar a `casa + rutina` en EVENING | Decisión de implementación abierta: reiniciar el bloqueo al cambiar de fase si la posición de la persona cambia; medir cuántos casos afecta |
| R-8 | Aplicar la misma rutina cada día crea un salto instantáneo a las 18:00 y a las 22:00 | No objetivo (sin caminos) |

**Archivos compartidos con otros pasos**: `human_state.*` (2c, ahora calibración de picaduras: sólo YAML y pruebas, sin conflicto en `human_state.*`), `model_constants.yaml` y `config_*` (todos, por la versión). `mosquito_submodel.cpp`: una línea (pasos 3 y 6 tocan otras partes). Si 2c y 2d suben `version` a 5 en paralelo, el primero que se integre la fija. **Orden de merge propuesto**: 3 y 6 en cualquier orden, luego la calibración de picaduras (2c), luego 2d. Número de escenario: E27 reservado.

---

## 9. Decisiones abiertas para el autor

### D-3. Radio de salida `R` (investigado; RECOMENDADA la A)

| Opción | Mecanismo | Ventajas | Desventajas | Cuándo falla |
|---|---|---|---|---|
| **A. 1 000 m, único (RECOMENDADA)** | Disco uniforme de radio 1 km | Aviso (revisión): Iquitos es una distribución de todo el día y Mutasa un recorrido; el disco uniforme de 1 km tiene desplazamiento medio de 667 m y se aplica sólo a 4 h. Es un orden de magnitud [EP], a calibrar. Es el orden de los dos puntos publicados: Iquitos 81 % de los movimientos a < 1 km [P]; Mutasa 2,8 km de recorrido ⇒ ~1,4 km de desplazamiento [I]. Una clave, sin mapa de clases. | No distingue rural de urbano; 1 km es de un día, la salida es de 4 h (sin fuente de qué parte). | Si el desplazamiento nocturno de EVENING es mucho menor |
| B. Según el entorno, dos clases | 1,0 km urbano (Iquitos), 1,4 km rural (Mutasa) con un umbral de densidad por celda | Es la lectura literal del encargo | Los dos valores vienen de sitios, países y métricas distintos; la diferencia no es demostrable; exige umbral de densidad y mapa | Siempre que se pretenda que 1,0 y 1,4 son distintos con significado |
| C. 200 m | Valor del borrador anterior | Simple | Sin fuente; 5 veces menor que lo publicado | Siempre que se compare con Iquitos o Mutasa |

### D-8. Cómo se sirven las posiciones por fase (RECOMENDADA la B)

La opción A de la v3 ("reordenar fase-mayor") se reformula tras la corrección de § Resumen 2: el orden de los sorteos no cambia en ningún caso, porque las picaduras se aplican en un segundo pase serial en orden SoA.

| Opción | Mecanismo | CPU | RAM extra (Accra) | Cuándo falla |
|---|---|---|---|---|
| A. Un índice, reconstruido y bucle fase-mayor | `fly` recorre las 4 fases para todas las hembras; reindexar 2 veces al día | 120 reindexados en 60 días; cada uno recorre `N + bins` ≈ 11,1 M elementos: **≈ 6–12 s** por corrida [EP, 50–100 ms cada uno] | `routine_id` 22,6 MB + estado de vuelo entre fases (≈ 3,5 MB para 34 756 hembras [EP]) | Choca con los pasos 3 y 6 en `mosquito_submodel.cpp`; riesgo de error al partir el bucle |
| **B. Dos índices fijos (RECOMENDADA)** | Un índice para casa y otro para `F_out`, construidos una vez; la fase elige | **Cero** reindexados; una construcción (~11 M elementos, una vez) | `routine_id` 22,6 MB + segundo índice 66,3 MB + biblioteca 4,5 MB ≈ **93 MB** (≈ 99 MB con `indoor_mask`) | **C (no evaluada)**: indexar sólo a las personas que salen (`q·N`) ⇒ ~7,7 MB de índice de salida, pero la consulta debe filtrar el índice de casa por `is_away` y unir; más código en el camino caliente. Medir A decide entre B y C. Si la rutina cambia de día en día (rotación: 60 reconstrucciones) o si la RAM es el límite (R-3) |

Justificación: B no toca el bucle de vuelo, elimina el reindexado y mantiene la identidad con la referencia por construcción; la diferencia es +66 MB de RAM frente a 6–12 s de CPU por corrida, y el coste de RAM es fijo mientras el de A se paga en cada corrida y en cada fusión de ramas.

### D-9. Fracción de personas fuera en la fase de salida (nueva; RECOMENDADA la B)

| Opción | Mecanismo | Ventajas | Desventajas | Cuándo falla |
|---|---|---|---|---|
| A. Todas las personas salen | Sin clave `out_fraction` | Una clave menos | En EVENING Odero da 10–58 % fuera, Searle 5,6 % del tiempo de picadura; sobreestima | Siempre |
| **B. Fracción `q = 0,34` (RECOMENDADA)** | Rutina nula con probabilidad `1 − q` | Costo cero extra (la nula es una entrada de la biblioteca); calibrable | `0,34` es la media supuesta de 58 % → 10 % entre 18 y 22 h [EP]; Ghana sin dato | Si en Ghana la fracción es muy distinta |
| C. `q` fijo en 0,056 | Searle (Zambia, fracción de tiempo, no de personas) | Valor publicado | Es otra magnitud (tiempo mediano, no personas fuera en un instante) | Siempre que se lea como fracción de personas |

---

## 10. Estado de preparación

Falta antes de implementar: confirmar D-3 A, D-8 B y D-9 B (recomendadas); fijar `SALT_ROUTINE` y la etiqueta de `derive_substream_seed`; medir A; decidir la regla del agua si se quiere (R-4).

**Preguntas abiertas**

* **P-2.** ¿Es el 91,8 % en EVENING un artefacto de la cascada? No se corrige aquí.
* **P-3.** El plan madre cita 2 657 picaduras, 148 personas y 211 para la más picada; la corrida de referencia da 2 696, 155 con picaduras y 202, con `N = 5 640 276`. Corregir el plan madre.
* **P-4.** Fracción de gente fuera de casa de noche en Ghana: sin fuente.
* **P-5.** ¿La picadura usa la infectividad de la persona o de la celda?
* **P-7.** Orientación del AOI (61 × 56 o 56 × 61): no cambia el número de bins.
* **Corrección que debe integrar quien edite el plan madre (§15.3):** `routine_id` es `uint32` (4 B), no 2 B; la RAM es `4 B · N + K × 2` valores, no `K × fases × 2`.

---

## Anexo A. Tiers

| Magnitud | Valor | Tier |
|---|---|---|
| `N`, `s_0`, picaduras por fase, celdas con picaduras | 5 640 276; 57,9 %; 2 476/169/51/0; 20 | [M] |
| Mutasa: 2,8 km/día, 4,6 h/día | Hast 2022 | [P] (resumen) |
| Iquitos: 81,0 % < 1 km | Vazquez-Prokopec 2013 | [P] |
| Choma: 10,6 % / 5,6 % del tiempo fuera | Searle 2017 | [P] |
| Odero: 58 % / 10 % / 40 % fuera | Odero 2024 | [P] |
| 79–100 % de la exposición en interiores | Huho 2013 | [P] |
| Desplazamiento ≈ ½ del recorrido (1,4 km) | geometría | [I] |
| `R = 1 000 m`, `q = 0,34`, `x = 0,10` | | [A]/[EP] |
| Bins, memoria (66,3 MB, ≈ 99 MB, 191,8 MB) | 2 440 × 2 240 = 5 465 600 bins | cálculo sobre el código |
| Tiempo de reindexado (6–12 s) | | [EP] |

## Anexo B. Verificado

**En código** (worktree): `fly` y `break` (`mosquito_submodel.cpp:733-768`); pase serial `apply` (`:771`) y su comentario (`:710-714`); `stream_of` local (`:726-731`); evento con `cur_x` (`:836-837`); `nearest_to_segment` (`human_state.cpp:231-277`, `host_cascade.cpp:129`, `:355`); `track_step` (`host_cascade.cpp:183`); `build_spatial_index` (`engine.cpp:139`); `HumanSoA` (`human_state.hpp:47-61`).

**En datos**: tablas de § 1 (`bites.parquet`, `transmission.json`).

**En PubMed (resúmenes)**: Hast 2022, Searle 2017, Hast 2019, Huho 2013, Vazquez-Prokopec 2013, Odero 2024.

**No verificado**: cifras que sólo aparecen en el texto completo (horas fuera en horas de picadura, 38 % a > 10 km, 23 % durmió fuera); tiempo de reindexado e índice (§ 7.4 A); premisa F; la fecha y el contenido del plan de calibración de picaduras (no accesible).
