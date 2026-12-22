# Paso 2d — Movilidad cotidiana con rutinas predefinidas, por fase y por sexo

Borrador EGM, versión 6 (ronda 3 más la revisión EGM del 2026-12-06: cinco revisores —exactitud técnica, preparación para implementar, diseño, comprensión y alcance— y sus correcciones). Decisiones D-1 a D-5 y D-7 a D-15 cerradas por el autor; el plan madre es `individualization-and-movement.md` (§15.3 y "Paso 2d"). **Estado: borrador completo; no queda ninguna decisión abierta (§ 9, D-12 a D-15 cerradas).** Las rutas `abm/...` de este plan cuelgan de `mal-core/src/mal_core/`; los números de línea son de la base `611d256` y se desplazan tras la calibración de picaduras y el modelo de conducta. (No existe D-6: la numeración se hereda del plan madre.)

Leyenda de tiers: **[M]** medido en este repo; **[P]** publicado (fuente citada; el número está en el texto del artículo o leído de su figura, y se dice cuál); **[A]** ajuste de ingeniería, sin fuente; **[EP]** estimación propia o supuesto sin fuente; **[I]** inferencia (aritmética o geometría sobre datos [P]).

---

## Glosario

* **Hembra**: mosquito adulto hembra (`MosquitoSoA`). **Persona**: agente humano individual (`HumanSoA`, Paso 2a).
* **Fase**: tramo del día: DAY 06–18 h, EVENING 18–22 h, NIGHT 22–04 h, DAWN 04–06 h.
* **Rutina**: desplazamiento `(dx, dy)` en metros relativo a la casa, fijo para cada persona (no cambia de un día a otro), calculado por persona con una función pura (D-15 B, sin biblioteca).
* **Fuera en la fase `p`**: la persona está en `casa + rutina` durante la fase `p`; si no está fuera, está en casa. Qué personas están fuera en cada fase lo decide una función pura de `(semilla, human_id, fase, día, sexo)` (§ 4.1, D-12 B).
* **Plan madre**: `individualization-and-movement.md`. **Cascada**: la percepción de la hembra (CO₂, olor, bloqueo de una persona) en `host_cascade.cpp`. **AOI**: área de interés de la corrida (Accra, 61 × 56 km). **SoA**: estructura de arrays (un vector por campo). **RIC**: rango intercuartílico. **σ binomial**: desviación típica de una proporción, `sqrt(p(1−p)/n)`.
* **`p`** (en § 4.4): la fracción de hombres de la celda, `human_male_fraction`.
* **Índice de bins**: rejilla de celdas de 25 m (`HumanCompartmentGrid`) que usa la cascada para hallar personas cerca de un punto.
* **Concentración `s`**: fracción de picaduras humanas sobre las 10 personas más picadas.
* **Corrida de referencia**: Paso 2b con `--debug`, Accra, 60 días, semilla 42 (`runs/step5-2b/accra-coastal/`, repo principal).

---

## Resumen

Cada persona tiene un **sexo** (tomado de WorldPop) y una **rutina** fija (un desplazamiento calculado por persona). En cada una de las cuatro fases de cada día, una fracción de las personas, distinta para cada fase, está en `casa + rutina`; el resto está en casa y, según la fase, dentro o fuera de la vivienda (`indoor_mask`, § 4.3). El sexo cambia esa fracción sólo en DAY y EVENING (en NIGHT y DAWN no hay diferencia medible). Las fracciones salen de estudios publicados (§ 4.4 y § 5.1). Es un mecanismo de dos estados por persona y fase (casa / fuera), sin caminos.

Cinco hallazgos condicionan el paso:

1. **Los valores por fase salen de la figura 2 de Odero 2024, no de su texto.** El texto dice «10 % de noche» y «40 % entre 05:00 y 07:00». La figura da 5–7 % de noche y 9 % entre 05:00 y 06:00; el 40 % es la franja 06:00–07:00, que el modelo cuenta como DAY (§ 5.1). El borrador anterior usó el texto y sobreestimaba NIGHT y DAWN (0,10 y 0,25 frente a 0,06 y 0,07).
2. **El sexo importa y los datos existen.** En Odero, de 18 a 22 h hay un 31 % de hombres y un 23 % de mujeres fuera; en Hast, los hombres pasan 6,4 h al día fuera frente a 3,8 las mujeres (§ 5.1). `HumanSoA` no guarda sexo hoy; WorldPop publica la población de Ghana por sexo y grupo de edad a 100 m (§ 4.6).
3. **No se modula por clase urbana**: ningún estudio da fracción fuera ni radio por clase (§ 5.2). La clave queda sin implementar.
4. **La máscara de salida cambia cada día (D-12 B, decidida)**: cada día la fracción publicada de personas está fuera, pero no siempre las mismas, y el destino de cada persona es fijo (D-2 a). Así la persona más cercana a un punto cambia de un día a otro, que es lo que debería repartir las picaduras (§ 7.3). Si `s` baja o no se mide en E27; no es criterio de aceptación: el criterio es que la movilidad reproduzca lo publicado y que el mecanismo apagado sea idéntico a la referencia.
5. **La población de la corrida de referencia es N = 5 640 276** [M], no 148 ni 155 (esas cifras eran de un escenario sintético). Con D-15 B no hay `routine_id` ni biblioteca; el plan madre §15.3 («2 B», «`K × fases × 2` valores») queda superado.

---

## 1. Problema y mediciones

Fuente: `runs/step5-2b/accra-coastal/accra-coastal-test_abm_seed0042_{bites,transmission}.json/parquet`, repo principal. Filtro `host == 'HUMAN'`. El procedimiento de medida está en el Anexo C (reproducible con pandas sobre esos ficheros).

| Magnitud | Valor [M] | Nota |
|---|---|---|
| Población `N` | **5 640 276** | `transmission.json: total_human_population`; coherente con los `slot` de `human_id` (hasta 8 754 en la celda 2843). |
| Picaduras humanas | 2 696 | |
| Personas con ≥ 1 picadura | 155 (0,003 % de N) | |
| `s_0` | **57,9 %** | Coincide con el 58 % del plan madre. |
| Persona más picada | 202 picaduras (7,5 %), de 132 hembras distintas | Las 10 primeras: 86–132 hembras distintas cada una. |
| Celdas de 1 km con alguna picadura humana | 20 | Las 10 personas más picadas están en 10 celdas distintas. |
| Celda más picada (46, 37) | 220 picaduras, 5 personas, a ≤ 50 m entre sí | La persona más picada de la celda recibe 160 (73 % de la celda); la segunda, 56. |
| Hembras con ≥ 2 picaduras | 481 | 268 de ellas picaron a más de una persona. |
| Pares de picaduras consecutivas de una misma hembra | 761; 51,5 % sobre la misma persona | Mediana de 7 días entre ellas. 392 de los 761 pares (51,5 %) repiten persona. |
| Picaduras por fase | EVENING 2 476 (91,8 %), NIGHT 169, DAWN 51, DAY 0 | |

Lectura: la concentración no viene de unas pocas hembras que repiten persona (392 de 761 pares repiten persona), viene de **muchas hembras distintas** (hasta 132) que acaban sobre la misma persona. Es lo que se espera si las hembras parten de un mismo punto y bloquean a la persona más cercana. No se ha verificado dónde parten (medición F, § 7.4); el dato es coherente con ello, no lo prueba.

Causa en el código: personas fijas (`cur_x = home_x`, `human_state.hpp:52-53`); detección con `nearest_to_segment` (`host_cascade.cpp:129`, `:355`) que, en caso de empate, devuelve el último índice (`human_state.cpp:257`, `d2 <= best_d2`).

**Qué se espera del movimiento** (intención del autor): que las personas no estén siempre en el mismo sitio, de modo que una hembra pueda perder a su persona, buscar más tiempo o picar a otra, y que las personas vuelvan a casa. Esto es lo que mide el escenario E27 (§ 7.3); no se promete un descenso de `s`.

---

## 2. Objetivos y no objetivos

### Criterios de aceptación

1. **Mecanismo apagado** (`out_radius_person_m = 0` o todas las `out_fraction` en 0): la corrida es idéntica bit a bit a la de referencia. Se conserva la ruta de código actual (un solo índice, sin reconstrucciones).
2. **Mecanismo activo**: la posición de cada persona en cada fase es `casa` o `casa + rutina` según su máscara de salida; la cascada usa el índice de la fase; las infecciones e incidencia siguen en la celda de casa (§ 7.2).
3. **Las fracciones de la corrida reproducen la tabla de § 4.4** (las de entrada) dentro de ±3σ binomial (caso H, § 7.2). Esto comprueba la implementación, no el realismo: el realismo viene de que los valores de la tabla salen de los estudios (§ 5.1) y no hay validación externa en este paso.
4. **El sexo de las personas sigue la fracción de hombres configurada** (por celda de WorldPop, D-13 A) dentro de ±3σ (caso M, § 7.2).
5. **Coste medido** (§ 7.4, A) y dentro del umbral provisional [EP]: las posiciones por fase y las reconstrucciones del índice añaden como máximo 60 s a una corrida de Accra de 60 días (el tiempo de pared de la referencia no está registrado, por eso el umbral es absoluto), y los campos nuevos y el pico transitorio como máximo 100 MB de RSS. Si se superan, se evalúa la alternativa C de D-8 antes de continuar. **Medido sobre el código real (§ 7.4 A): ≈ 17 s y ≈ 0 MB de pico adicional.**

5b. **`indoor_mask` coherente con el movimiento y con la tabla** (caso S, § 7.2): quien está fuera tiene 0; entre los que están en casa la proporción dentro es `indoor_fraction[p]` ± 3σ.

### Métrica informativa (no es criterio)

`s` en E27 y en Accra, contra la predicción de § 7.3.

### No objetivos

* Caminos o trayectorias: una posición por fase, salto instantáneo.
* Rotación diaria del **destino** (D-2 a: la rutina es fija; es un prior a calibrar). Que **quién sale** cambie cada día sí se hace (D-12 B).
* Modulación por clase urbana (§ 5.2: sin datos).
* Modulación por edad (Hast 2019: sin diferencia significativa) o por estación (Hast 2019: sin diferencia significativa en horas fuera; Searle 2017: sólo varían los viajes largos).
* Radio distinto por sexo o fase (§ 5.1, nota sobre el radio).
* Movilidad entre días, pernoctas fuera, viajes largos, tipos "retornador/explorador", memoria de lugares, destinos con ley de potencias (§ 5.3).
* Cambiar la cascada o la regla de elección (D-4, otro paso).
* Protección por vivienda o mallas (D-5 B sólo deja el hueco).
* Ganado: ya no hay ganado individual; este paso es sólo de personas.

---

## 3. Decisiones del autor

| Id | Decisión | Fecha | Consecuencia en este plan |
|---|---|---|---|
| D-1 | Tamaño de la biblioteca `K = 0,10·N` | 2026-12-03 | `K = max(1, llround(x·N))`; `routine_id` `uint32`; clave `mobility.library_fraction`. Sustituida por D-15 B: sin biblioteca. |
| D-2 | Salida con rutina fija; **«este comportamiento es un prior a calibrar en el futuro»** | 2026-12-03 | Destino fijo, sin rotación del destino (quién sale sí cambia cada día: D-12 B). Marcado [A, prior a calibrar] en el plan y en la documentación al implementar. Ya no hay una «fase de salida» única: son cuatro fases con su fracción (D-9). |
| D-3 | Radio de salida `R = 1 000 m`, único | 2026-12-06 | Opción A. Clave `mobility.out_radius_person_m` (§ 4.4, § 5.1). |
| D-4 | Regla de elección de la hembra | de otro paso | Dependencia (§ 4.1). |
| D-5 | Hueco dentro/fuera de vivienda: opción B | 2026-12-03 | Contrato en § 4.3; el campo se reserva, nadie lo lee. Ampliada en D-14: el campo se rellena. |
| D-7 | Claves nuevas: `version: 4 → 5` | 2026-12-03 | Bloque `mobility:` nuevo. |
| D-8 | Posiciones por fase: **un índice reconstruido en cada cambio de fase** (opción A) | 2026-12-06 | § 4.1 y § 7.4 A. |
| D-9 | Fracción de personas fuera: **por fase y por sexo, tomada de estudios** | 2026-12-06 | Tabla de § 4.4; derivación en § 5.1. Valores confirmados por el autor; corregidos con la figura 2 de Odero (§ Resumen 1). |
| D-10 | Sexo de las personas, a partir de WorldPop | 2026-12-06 | `HumanSoA.male`, variable `human_male_fraction` por celda (D-13 A, § 4.6). |
| D-14 | **`indoor_mask` definido con datos** (opción A, ampliada) | 2026-12-06 | Bit por fase = en casa y dentro de la vivienda, con `indoor_fraction` por fase de Odero 2024 (§ 4.3, § 5.1 E); quien está fuera cuenta 0. |
| D-15 | **Desplazamiento por persona, sin biblioteca** (opción B) | 2026-12-06 | La biblioteca era una optimización de coste; el microbenchmark (§ 7.4 A) dice que no ahorra: 0,22 s/día en Accra y 2 s/día a 50 M de personas frente a 2,3 s con biblioteca. |
| D-11 | Sin modulación por clase urbana | 2026-12-06 | No hay clave ni mapa de clases. |
| D-12 | **Quién sale cambia cada día** (opción B) | 2026-12-06 | `is_out` incluye el día en el hash (§ 4.1); el destino de cada persona sigue fijo. |
| D-13 | **Sexo por celda**, asignado de forma estocástica con la fracción de hombres de la celda | 2026-12-06 | Un `float` por celda en `host_static.nc`; cargador de WorldPop (§ 4.6). |

---

## 4. Diseño

### 4.1 Mecanismo

* **Función hash común** `u01(seed, human_id, salt, k)`: `st = seed ⊕ (uint64(human_id) · 0x9E3779B97F4A7C15) ⊕ salt ⊕ (uint64(k + 1) · 0xBF58476D1CE4E5B9)`; `u01 = (splitmix64(st) >> 11) · 2⁻⁵³` (`splitmix64` recibe el estado por referencia, `prng.hpp:55`; mismo mezclador que `uniform_in_cell`, `human_state.cpp:31-37`). Una extracción por llamada; es función pura de sus argumentos. Constantes fijadas: `SALT_ROUTINE = 0x524F5554494E4531`, `SALT_SEX = 0x5345585F30303031`, `SALT_OUT = 0x4F55544D41534B31`, `SALT_INDOOR = 0x494E444F4F523031` (ASCII `ROUTINE1`, `SEX_0001`, `OUTMASK1`, `INDOOR01`). No hay flujo `Prng` aparte: todo sale de `u01`. `seed` es la semilla que recibe `HumanCompartmentGrid::init` (hoy derivada de `micro_seed` con la etiqueta `human_positions`, `engine.cpp:111`).
* **Sexo.** `male[i] ∈ {0, 1}` (`uint8_t`; 1 = hombre; el campo se llama `male` porque en los mosquitos `sex == 1` significa hembra, `mosquito_submodel.cpp:862`). `male(i) = 1` si `u01(seed, human_id, SALT_SEX, 0) < human_male_fraction[cell_id(i)]`. Función pura de `human_id` y de la celda. `human_male_fraction` es un valor por celda que viene de WorldPop (§ 4.6, D-13 A); si la rejilla no existe, vale `mobility.male_fraction_default` (0,50, [EP]). Un escenario con `humans[]` declarados puede traer el sexo en cada persona; si no lo trae, se asigna con la misma función.
* **Desplazamiento por persona** (D-15 B, decidida; sin biblioteca): `o_i = (ρ cos θ, ρ sin θ)` con `ρ = R·sqrt(u₁)`, `θ = 2π·u₂`, `u₁ = u01(seed, human_id, SALT_ROUTINE, 0)`, `u₂ = u01(seed, human_id, SALT_ROUTINE, 1)` [A: disco uniforme]. Se calcula cuando hace falta; no se guarda nada por persona. Medición (§ 7.4 A): la biblioteca no era más rápida.
* **Destino fijo**: el mismo `o_i` sirve en todas las fases y días en que la persona está fuera (D-2 a). No hay `routine_id` ni `K`.
* **Salida en la fase `p` y el día `d`** `is_out(i, p, d)`: verdadero si `u01(seed, human_id, SALT_OUT, p + 4·d) < out_fraction[p][male(i)]` (D-12 B; `d` es el índice de día de la corrida). La fracción publicada se cumple cada día y cambia quién sale; el destino no cambia. No se guarda: se calcula al construir las posiciones de la fase y en `position()` (un hash por persona, fase y día). Las fases son independientes entre sí: una persona fuera de noche no está más o menos probablemente fuera de día [EP, sin dato].
* **Posición**: `pos(i, p, d) = reflejo(casa_i + o_i)` si `is_out(i, p, d)`; si no, `casa_i`. El reflejo en el borde del AOI (`x' = L − |L − (x mod 2L)|`, con módulo positivo, para cada eje de longitud `L`) en lugar de un recorte: el recorte dejaría a todas las personas del borde en la misma coordenada y el desempate `d2 <= best_d2` (`human_state.cpp:257`, gana el índice mayor) las sesgaría por identificador. Sin máscara de agua (R-4).
* **Un índice, reconstruido por fase (D-8 A), moviendo `cur_x/cur_y`**: la cascada ya lee la posición de las personas sólo de `cur_x/cur_y` (`human_state.cpp:219-220`, `:251-252`, `:265-266`, `host_cascade.cpp:183`). Con el mecanismo activo, `HumanCompartmentGrid::set_phase(p, d)` escribe `cur_x/cur_y = pos(i, p, d)` para todas las personas y reconstruye el índice (`build_spatial_index`, `human_state.cpp:207`). Así `nearest_to_segment`, `track_step` y `Flight` **no cambian**. El bucle de vuelo pasa a ser fase-mayor: para cada fase DAY, EVENING, NIGHT, DAWN, se llama a `set_phase(p, d)` (serial) y luego vuelan las hembras de esa fase (en paralelo, sólo leen: hoy ya se llama a `wind_field_->wind_at` en paralelo). Son 4 reconstrucciones al día.
* **Estado de cada hembra entre fases.** Hoy `fly` (`mosquito_submodel.cpp:733-768`) recorre las 4 fases de una hembra de seguido y su `FlightState` (posición, bloqueo) vive en `Flown`. El bucle fase-mayor exige conservar el `FlightState` de todas las hembras entre fases (≈ 3,5 MB para 34 756 hembras [EP]) y no puede partirse en lotes de 100 000 (`kBatch`) sin repetir las 4 reconstrucciones en cada lote (R-11).
* **El resultado no depende del orden del bucle**: cada hembra saca sus números de un flujo propio `(uid, día, fase)` (`stream_of`, `:726-731`), y las picaduras, que usan el generador compartido `rng_` para la transmisión, se aplican después en un pase serial en orden SoA (`apply`, `:771`). El caso P lo comprueba con dos órdenes de hembras y el caso A con la corrida de referencia.
* **Evento de picadura**: `apply` corre tras todas las fases, cuando `cur_x/cur_y` ya no es la posición de la fase de aterrizaje. El evento (`:836-837`) escribe `pos(pi, f.phase, d)` en lugar de `cur_x/cur_y[pi]`. Al terminar el vuelo del día se restablece `cur_x/cur_y = casa` con `set_phase(HOME)`, que **no** reconstruye el índice sino que lo marca obsoleto (`index_phase_ = HOME`); el siguiente `set_phase(DAY)` lo reconstruye, y en compilación de depuración `nearest_to_segment` comprueba que el índice no está obsoleto. Así el volcado de depuración (`debug_parquet_writer.cpp:165-166`), `viz_tx.cpp:546-548` y el test `test_human_state.cpp:111` siguen viendo la casa.
* La hembra sigue picando como mucho una vez al día (`break`, `:766`). `fs.locked_person` cruza fases (R-10).

### 4.2 Qué fases actúan y con qué datos

| Fase | Peso de actividad del modelo, gambiae_ss [A] (`model_constants.yaml:93`) | Picaduras humanas de la referencia [M] | Fuera de casa (media, `p = 0,5`) [P]/[I] | Fuente |
|---|---|---|---|---|
| DAY (06–18) | 2 % | 0 % | 0,20 | Searle y Hast; sin dato horario directo [I] |
| EVENING (18–22) | 10 % | 91,8 % | 0,27 | Odero, figura 2 [P] |
| NIGHT (22–04) | 80 % | 6,3 % | 0,06 | Odero, figura 2 [P] |
| DAWN (04–06) | 8 % | 1,9 % | 0,07 | Odero, figura 2 [P] |

El 91,8 % de picaduras en EVENING frente al 25,5 % de *An. coluzzii* en Ghana (Akuoko 2024, HLC) puede ser un artefacto de la cascada (la hembra pica en la primera fase con hospedero detectado); no está establecido (P-2). La franja 06:00–07:00, en la que Odero mide un 40 % de personas fuera, cae en DAY (peso 2 %): el modelo no la separa; limitación de las fases, no de este paso.

### 4.3 Contrato de exposición dentro/fuera de vivienda (D-5 B, D-14 A: definido con datos)

Para el plan de calibración de picaduras (`individualization-calibracion-picaduras.md`, de otro agente), este paso ofrece:

1. **`position(i, fase)`**: coordenadas en metros de la persona en cada fase (§ 4.1).
2. **`is_away(i, fase, día)`** = `is_out(i, fase, día)` (§ 4.1). Si es verdadero, la persona **no está en su vivienda** (y `indoor = 0`: no se le atribuye la protección de su vivienda). Si es falso, está en su casa y el bit siguiente dice si está dentro o fuera de la vivienda.
3. **`indoor_mask[i]`** (`uint8_t`, 1 B por persona, D-14 A): el bit `p` es 1 si, en la fase `p` del día en curso, la persona **está en casa y dentro de la vivienda**. Función pura `is_indoor(i, p, d) = !is_out(i, p, d) && u01(seed, human_id, SALT_INDOOR, p + 4·d) < indoor_fraction[p]`. `set_phase`/inicio de día rellenan el byte (4 hashes por persona y día). Depende del movimiento: quien está fuera no cuenta como dentro, y quien está en casa lo está con la probabilidad de la fase. Valores de `indoor_fraction[p]` (§ 4.4, derivación en § 5.1 E): DAY 0,53 [I], EVENING 0,76 [P], NIGHT 0,99 [P], DAWN 0,97 [P], de la figura 5 de Odero 2024 (proporción de personas en casa que están fuera de la vivienda, por hora). Nadie los lee todavía (los factores de protección: mosquiteros, paredes, no se implementan aquí), pero el campo contiene datos con sentido y no ceros.
4. **Celda de exposición**: la celda que contiene `position(i, fase)`; la de infección sigue siendo la celda de casa (`cell_id`).

**Ajuste con `individualization-calibracion-picaduras.md`.** Ese plan usa la movilidad como un escalar por fase: ι(c, F_out) × (1 − x), con `x` la fracción con rutina de salida; no lee `position`, `is_away` ni `indoor_mask`. Con este plan, `x` pasa a ser **una fracción por fase y por sexo**: la calibración debe leer la tabla de § 4.4 (media ponderada por `human_male_fraction` de la celda) en lugar de un único `out_fraction`, y garantizar que la asignación es función pura de `human_id`. `indoor_mask` queda disponible para quien aplique factores de protección. (No se ha podido verificar esa lectura del plan de calibración desde esta rama: § 10.) Su estimación de que la movilidad mueve el HBI menos de 1 punto es coherente con que este paso sea de bajo efecto.

No se implementa ningún factor de protección. Riesgo: contar dos veces la endofilia (`indoor_fraction_urban`, `host_landscape.cpp:111-117`) si la calibración y la cascada la aplican a la vez.

### 4.4 Claves nuevas y de dónde sale cada valor (D-7 A: `version: 4 → 5`)

Todas van en `model_constants.yaml` bajo `mobility:` y en las **seis superficies**: (1) el YAML; (2) el modelo pydantic de `config_validation.py` (clase `Mobility` sobre `_StrictModel`, campo `mobility` en `ModelConfig`, `:411`; el test `test_config_validation.py:354-368` exige que los campos del YAML y del modelo coincidan); (3) la `struct` de `config.hpp`; (4) el enlace por nombre de `config.cc` (`Loader::key()`); (5) el volcado de `config_dump.cpp`; (6) `habitat/config.py` (`dump_raw`, `:89-142`: añadir la sección `mobility` a la lista explícita de secciones y aplanar `out_fraction[fase][sexo]` para la paridad). Los rangos se validan **sólo en Python** (`test_config_validation.py:477-483` prohíbe validar en `config.cc`). Cada entrada del YAML lleva en su comentario: unidad, tier, fuente y el apartado de este plan que la deriva. La clave `out_phase` y la `q = 0,34` única eran del borrador v4 de este plan y nunca estuvieron en el YAML.

**Tipos y rangos**: `out_radius_person_m` float ≥ 0; `male_fraction_default` float en [0, 1]; `indoor_fraction` mapa `{DAY, EVENING, NIGHT, DAWN} → float` en [0, 1]; `out_fraction` mapa `{DAY, EVENING, NIGHT, DAWN} → {female, male} → float` en [0, 1] (en C++, `out_fraction[fase][sexo]` con fase 0 = DAY, 1 = EVENING, 2 = NIGHT, 3 = DAWN y sexo 0 = mujer, 1 = hombre, el orden de `activity_weights`, `model_constants.yaml:93`).

| Clave | Valor | Unidad | Tier | De dónde sale |
|---|---|---|---|---|
| `mobility.indoor_fraction` | DAY 0,53 / EVENING 0,76 / NIGHT 0,99 / DAWN 0,97 | fracción de personas en casa que están dentro de la vivienda | DAY [I]; resto [P] | Figura 5 de Odero 2024 (§ 5.1 E). |
| `mobility.out_radius_person_m` | 1 000 | m | [A]/[EP], orden de magnitud respaldado por [P] | Decisión del autor (D-3 A). Orden de magnitud: Hast 2019 mide 1,4–2,4 km recorridos por noche (18–06), es decir un desplazamiento de 0,7–1,2 km si es ida y vuelta [I]; Vazquez-Prokopec 2013: 81 % de los movimientos a < 1 km. § 5.1. |
| `mobility.male_fraction_default` | 0,50 | fracción | [EP] | Sólo si no hay dato de WorldPop para la celda. |
| `mobility.out_fraction.DAY.female` | 0,17 | fracción de mujeres | [I] | Punto medio 0,20 entre Searle (0,15) y Hast (0,25), repartido por sexo con el cociente 3,5 h / 2,5 h de Hast. § 5.1, derivación D. |
| `mobility.out_fraction.DAY.male` | 0,23 | fracción de hombres | [I] | Ídem. |
| `mobility.out_fraction.EVENING.female` | 0,23 | fracción de mujeres | [P], lectura de figura | Odero 2024, fig. 2, media de las franjas 18–19, 19–20, 20–21 y 21–22 h: (48,1 + 21,9 + 13,8 + 7,0)/4 = 22,7 %. |
| `mobility.out_fraction.EVENING.male` | 0,31 | fracción de hombres | [P], lectura de figura | Idem: (63,5 + 31,7 + 21,1 + 9,5)/4 = 31,4 %. |
| `mobility.out_fraction.NIGHT.female` | 0,06 | fracción de mujeres | [P], lectura de figura | Odero fig. 2, media de 22–04 h, ambos sexos 5,7 %. No se separa por sexo: las mujeres (6,7 %) y los hombres (4,7 %) difieren menos de lo que se puede leer en la figura, y Hast da el signo contrario. |
| `mobility.out_fraction.NIGHT.male` | 0,06 | fracción de hombres | [P], lectura de figura | Ídem. |
| `mobility.out_fraction.DAWN.female` | 0,07 | fracción de mujeres | [P], lectura de figura | Odero fig. 2, media de las franjas 04–05 y 05–06 h, ambos sexos 7,2 %. Sin diferencia por sexo (7,8 % y 6,6 %). |
| `mobility.out_fraction.DAWN.male` | 0,07 | fracción de hombres | [P], lectura de figura | Ídem. |

Apagado: `out_radius_person_m = 0`, o las ocho `out_fraction` en 0, apaga el mecanismo.

Con `human_male_fraction = 0,5`, las medias por fase son DAY 0,20, EVENING 0,27, NIGHT 0,06, DAWN 0,07: son las de § 4.2.

### 4.5 Invariante de celda de casa

El evento de picadura guarda `(row, col)` de la celda de casa y `(x, y)` de la posición en la fase: fuera de casa pueden discrepar. Los análisis de `bites.parquet` deben saberlo; se documenta al implementar.

Infección, incidencia, `pick_person(row, col)` y `expose` usan la celda de casa (`cell_begin_`, `human_state.cpp:283-287`; `pick_person` `:507`; `expose` `:519`). Sin cambio. P-5 sigue abierta.

### 4.6 Sexo: de dónde viene el dato y cómo llega al ABM

* **Fuente**: WorldPop, estructuras de edad y sexo de Ghana 2020, 100 m, constrained (R2024B v1). Comprobado el 2026-12-06 en `data.worldpop.org/GIS/AgeSex_structures/Global_2015_2030/R2024B/2020/GHA/v1/100m/constrained/`: un ráster por sexo y grupo de edad (`gha_f_00_2020_CN_100m_R2024B_v1.tif`, `gha_m_00_…`, grupos 00, 01, 05, …, 90; unos 33 MB cada uno). Es una ruta nueva: la plantilla `_R2025A_URL_TEMPLATE` de `worldpop.py:84-93` sigue el mismo esquema de nombre pero su comentario dice que esa versión aún no se sirve por país, y no sirve de plantilla de descarga.
* **Cálculo**: `human_male_fraction[c] = Σ_edades M[c] / (Σ_edades M[c] + Σ_edades F[c])`, con agregación que conserva la suma, como el cargador actual (`_sum_preserving_axis_aligned`). Sólo se usa la fracción, no los totales: la población total sigue viniendo del producto actual (Global1, 2019), así que no se mezclan totales de dos versiones.
* **Granularidad (D-13 A, decidida): un valor por celda.** El ABM no guarda nada por persona que venga de WorldPop: guarda **un `float` por celda** (`human_male_fraction`, ≈ 3 400 celdas en Accra) y asigna el sexo de cada persona de forma estocástica con la fracción de su celda (30 % de hombres en la celda → cada persona es hombre con probabilidad 0,30). Los ≈ 1,3 GB son otra cosa: la **descarga única** de los ráster de origen (un fichero de ≈ 33 MB por sexo y grupo de edad, unos 40 en total para Ghana), que se procesa una vez para obtener la fracción por celda y se puede borrar; no entran en el ABM. Cargador: `mal_commonlib/data/loaders/worldpop_agesex.py` con su `DOWNLOADER` (`name`, `outputs`, `manifest_keys`), que escribe `host_static.nc:human_male_fraction`. El registro es **automático** (`download/registry.py:13-71`); el nombre no puede ser `worldpop` (ya existe en `profile_defaults`, `:84`) y los nombres y claves deben ser únicos (`test_download_contract.py:65-76`); se usa `worldpop_agesex`. `required_for_abm` es estático en el `DOWNLOADER`, así que el dataset **no es obligatorio** (`False`) y el ABM usa el valor por defecto si falta. La única memoria por persona es el campo `male` (1 B, 5,6 MB en Accra), que podría calcularse al vuelo con la misma función pura; se guarda porque los escenarios con `humans[]` pueden declarar el sexo.
* **Comprobación** (medición S, § 7.4): la dispersión de `human_male_fraction` entre celdas de Accra. Si es casi constante, la documentación lo dice; no cambia el diseño.
* **Camino del dato hasta el ABM** (verificado en el código): `host_landscape.cpp:230` lee las variables de `host_static.nc` con `read_float_var`, que **devuelve ceros si la variable no existe** (`:171-176`): para `human_male_fraction` se usa un lector que rellena con `male_fraction_default` (o `HostCell::male_fraction = 0.5f` como `humans_present = 1.0f`, `host_landscape.hpp:26`), de modo que los `host_static.nc` ya generados, sin la variable, no dejen a toda la población como mujeres (caso Q). Se añade `male_fraction` a `HostCell` y `Engine::residential_male_fraction_grid()` junto a `residential_human_grid()` (`engine.cpp:502`). `HumanCompartmentGrid::init` (`human_state.cpp:69`) recibe además esa rejilla, **como parámetro con valor por defecto** (una rejilla vacía = `male_fraction_default`) para no romper a los llamadores existentes, que son: `engine.cpp:109`, `transmission.cpp:77-85` (`TransmissionModel::init`, `:53`) y las pruebas `people_fixture.hpp`, `test_exploration.cpp`, `test_host_cascade.cpp`, `test_human_state.cpp`, `test_transmission.cpp`, `test_transmission_chain.cpp` y `test_transmission_output.cpp`. `HumanSoA.male` (`uint8_t`); `set_individuals` acepta el sexo opcional en `HumanSeed` (los escenarios sintéticos de `engine.cpp:117-128` no lo traen y lo reciben de la función pura).

### 4.7 Firmas, regla de bloqueo, pruebas y fases

* **API (C++)** (propuesta; los nombres exactos se fijan en F1): `MobilityConfig {float out_radius_person_m; float male_fraction_default; float out_fraction[4][2]; float indoor_fraction[4];}` (fase × sexo, § 4.4). `bool is_out(size_t i, int phase, int64_t day) const` (= `is_away`); `std::pair<float,float> position(size_t i, int phase, int64_t day) const` (función pura); `void set_phase(int phase, int64_t day)` (F2); `bool is_indoor(size_t i, int phase, int64_t day) const`. `nearest_to_segment` **sin cambio**.
* **R-10, regla adoptada: no se añade ninguna.** Rige la regla actual de la cascada: `track_step` sigue a la persona bloqueada en su nueva posición de `cur_x/cur_y` y suelta el bloqueo si queda a más de `olfactory_radius_m` (`host_cascade.cpp:201`). Con desplazamientos de 0,7–1 km (§ 5.1) casi todo cambio de posición de una persona bloqueada la suelta; la medición F cuenta cuántos casos son. El caso K fija la expectativa: hembra bloqueada en la fase `p` a una persona que en `p+1` está a más de `olfactory_radius_m` → al primer `track_step` de `p+1` el estado vuelve a «activación» (bloqueo suelto).
* **Caso A, artefactos**: se compara `bites.parquet` y `transmission.json` de la corrida de referencia con los de la rama (misma semilla y comando del Anexo C), no el volcado de configuración (su golden sube de versión). Como el mecanismo apagado conserva la ruta actual, la identidad es por construcción; el caso lo comprueba. **En CI**: F2 empieza generando el hash dorado de `bites.parquet` de un escenario pequeño del catálogo (E00, una hembra con hambre) en la rama base `611d256`, lo guarda junto a las pruebas y lo compara con la rama; la corrida de Accra es manual. **Nota (2026-12-22)**: el hash dorado de E00 (`golden/e00_mobility_off_*.json`) y su prueba se retiraron del repositorio: dependen de la plataforma (no corren fuera de macOS arm64) y se rompen con cualquier cambio legítimo del motor. La regresión de salida completa la cubre `tools/abm_regression.py`.
* **Fases y puertas**:
  * **F1** (puede empezar en paralelo con la calibración de picaduras; si ya subieron `version` a 5, F1 añade sus claves a ese esquema): claves en las seis superficies, `MobilityConfig`, función `u01`, sexo (`male`, `HumanSeed`, `host_landscape`, camino del dato, valor por defecto), `indoor_mask` y `is_indoor`, `is_out` y `position`, y el cargador de WorldPop (D-13 A). Casos B, C, D, E, F, G, H, L, M, O, Q y R.
  * **F2** (empieza **después** de que se integre la calibración de picaduras, § 8): `set_phase`, bucle de vuelo fase-mayor, evento con `pos(pi, f.phase)`, `set_phase(HOME)`, hash dorado de CI. Casos A, I, J, K, N y P.
  * **F3**: E27 (§ 7.3), corrida de Accra y mediciones A, F y C.
* Fuera del alcance: la corrección del plan madre §15.3 (anotada en § 10) y la documentación (`abm.pdf`, y los documentos de `docs/concepts/{download,ingest,abm}/` que cambian de forma: contrato del cargador, claves de `mobility`, `HumanSoA`), que sigue la regla de AGENTS.md al implementar.

---

## 5. Evidencia

### 5.1 Fracción fuera por fase y por sexo, y radio (D-3, D-9)

**Fuentes leídas completas** (los cinco PDF entregados el 2026-12-06; resúmenes por estudio en `papers/abm-geospatial/`):

| Estudio | Qué mide | Lugar y muestra |
|---|---|---|
| Odero 2024, *Malar J* 23:66, doi:10.1186/s12936-024-04893-3 | Observación directa cada hora de 17:00 a 07:00: persona en casa o fuera del recinto, dentro o fuera, dormida o despierta. Figura 2: % de la población fuera de casa por hora, total, mujeres y hombres | Busia, Kenia; 328 personas, 47 recintos, agosto de 2021 |
| Hast 2019, *Int J Health Geogr* 18:19, doi:10.1186/s12942-019-0183-y | GPS un mes: horas al día a más de 50 m de casa, distancia diaria; «horas pico de picadura» = 18:00–06:00 (nota a de la tabla 3) | Nchelenge, Zambia; 82 personas ≥ 13 años |
| Searle 2017, *R Soc Open Sci* 4:170046, doi:10.1098/rsos.170046 | GPS un mes: % del tiempo fuera del recinto; «horas pico» = 19:00–06:00 | Choma, Zambia; 62 personas |
| Monroe 2020, *Malar J* 19:207 (método) | Indicadores de exposición humana; no aporta datos propios | — |
| Nairobi y Kisumu, *J Transp Geogr* 2023 | Encuestas de viaje de un día | Nairobi (N = 16 793) y Kisumu (N = 5 790) |

**Figura 2 de Odero 2024, leída píxel a píxel** (página 7 del PDF a 300 ppp; la figura no da cifras y el error de lectura es de ± 1 punto):

| Franja | Total | Mujeres | Hombres |
|---|---|---|---|
| 17–18 | 57,5 | 55,6 | 59,6 |
| 18–19 | 55,3 | 48,1 | 63,5 |
| 19–20 | 26,5 | 21,9 | 31,7 |
| 20–21 | 17,3 | 13,8 | 21,1 |
| 21–22 | 8,2 | 7,0 | 9,5 |
| 22–23 | 7,0 | 8,0 | 5,7 |
| 23–00 | 6,0 | 6,5 | 5,6 |
| 00–01 | 5,4 | 6,5 | 4,3 |
| 01–02 | 5,4 | 6,3 | 4,5 |
| 02–03 | 5,2 | 6,5 | 3,6 |
| 03–04 | 5,4 | 6,5 | 4,3 |
| 04–05 | 5,2 | 6,5 | 3,6 |
| 05–06 | 9,2 | 9,0 | 9,6 |
| 06–07 | 40,4 | 40,5 | 40,2 |

**Discrepancia texto-figura.** El texto dice «58 % a las 17:00, 25 % a las 20:00, 10 % a las 22:00 y se mantiene hasta las 05:00, luego sube a 40 % entre las 05:00 y las 07:00». La figura coincide en 58 % y en ≈ 25 %, pero da 5–7 % (no 10 %) de 22 a 05 h, y el 40 % sólo en la franja 06:00–07:00 (05:00–06:00 es 9 %). Se usa la figura porque es el dato primario; el texto se toma como redondeo. Si se prefiriera el texto, NIGHT sería 0,10 y DAWN ≈ 0,25 (sensibilidad, no recomendada).

**Derivaciones** (cada una reproducible con las tablas de arriba):

* **A. EVENING (18–22 h).** Media de las franjas 18–19 a 21–22: total 26,8 %, mujeres 22,7 %, hombres 31,4 % → 0,27 / 0,23 / 0,31 [P, lectura de figura]. Cociente hombres/mujeres 1,38.
* **B. NIGHT (22–04 h).** Media de las seis franjas 22–23 a 03–04: total 5,7 % → 0,06 [P]. Mujeres 6,7 %, hombres 4,7 %: se ponen iguales porque la diferencia es de 2 puntos, dentro del error de lectura, y Hast mide lo contrario (en horas pico, hombres 2,9 h frente a mujeres 1,3 h, p = 0,06). Odero dice que de 22 a 07 h los patrones son parecidos.
* **C. DAWN (04–06 h).** Media de 04–05 y 05–06: total 7,2 % → 0,07 [P]; mujeres 7,8 %, hombres 6,6 %: iguales.
* **D. DAY (06–18 h).** Sin dato horario directo: Odero sólo observa 17:00–07:00. Se estima con dos estudios GPS, con las medianas de tiempo fuera restando las horas pico:
  * Hast 2019 (Tabla 3): horas fuera al día, hombres 6,4, mujeres 3,8; por noche (18–06, 12 h), hombres 2,9, mujeres 1,3. Horas de día fuera: hombres 6,4 − 2,9 = 3,5; mujeres 3,8 − 1,3 = 2,5. Fracción de las 12 h de día: hombres 0,29, mujeres 0,21; media (p = 0,5) **0,25** [I].
  * Searle 2017: 10,6 % del tiempo fuera en 24 h; 5,6 % de 19 a 06 (11 h). Resto (13 h, de 06 a 19): (10,6·24 − 5,6·11)/13 = **0,148** ≈ 0,15 [I]. La ventana de Searle llega a las 19 h y DAY a las 18 h: la hora 18–19, con mucha más gente fuera (55 % en Odero), infla ese 0,15 en unos 3 puntos como máximo y el punto medio en ≤ 1,5; no se corrige y se declara como sensibilidad (0,19–0,20).
  * Punto medio: **0,20**. Reparto por sexo con el cociente de Hast, 3,5/2,5 = 1,4: mujeres 0,20/(0,5·1,4 + 0,5) = 0,167, hombres 1,4 · 0,167 = 0,233 → **0,17 / 0,23** [I].
  * Debilidades: restar medianas no es exacto (la mediana de una diferencia no es la diferencia de medianas); los dos estudios son de Zambia, no de Ghana; «fuera» es a más de 50 m de casa (Hast) o fuera del recinto (Searle); y las franjas 06–07 (40 %) y 17–18 (58 %) de Odero muestran que los extremos de DAY están mucho más activos que la media de 0,20. Es el valor más débil del plan.
* **E. Dentro de la vivienda (`indoor_fraction`, D-14).** Odero 2024, figura 5 (barras de «Prop Outside», lectura de píxeles ± 0,02) y texto («≈ 75 % de los presentes en casa estaban fuera entre 17 y 19 h, ≈ 25 % entre 19 y 20 h»): proporción de personas **en casa** que están fuera de la vivienda, por hora: 17–18 0,70; 18–19 0,66; 19–20 0,16; 20–21 0,10; 21–22 0,05; 22–23, 23–00 y 00–01 ≈ 0,01; 01–04 ≈ 0; 04–05 0,02; 05–06 0,04; 06–07 0,24. Medias por fase: EVENING (18–22) 0,24 → dentro **0,76** [P]; NIGHT (22–04) 0,005 → **0,99** [P]; DAWN (04–06) 0,03 → **0,97** [P]. DAY (06–18): sólo hay 06–07 (0,24) y 17–18 (0,70); media 0,47 → dentro **0,53** [I, débil: el resto del día no se observó]. Debilidades: una aldea de Kenia (Busia), sin dato por sexo; la media horaria uniforme no pondera por picaduras (en EVENING las horas más expuestas fuera son las de 18–19).
* **Contraste entre estudios** (sin ajustar nada): Odero, media de 18 a 06 h = (4·26,8 + 6·5,7 + 2·7,2)/12 = **13,0 %**; Hast, 18–06 h: hombres 2,9/12 = 24 %, mujeres 1,3/12 = 11 % (media 17,5 %); Searle, 19–06 h: 5,6 %. Odero cae entre los dos estudios GPS. Los tres miden «fuera de casa», pero con umbrales distintos.
* **Criterio de separación por sexo.** Se separa una fase por sexo cuando una fuente publicada da una diferencia significativa o de ≥ 4 puntos y otra fuente apunta en el mismo sentido: DAY (Hast: 6,4 frente a 3,8 h al día, p = 0,02) y EVENING (Odero: 31,4 % frente a 22,7 %; Hast: más horas fuera por noche en hombres, 2,9 frente a 1,3). No se separa NIGHT ni DAWN: las diferencias de Odero son de 1–2 puntos, dentro del error de lectura de la figura, y Hast da el signo contrario en NIGHT.
* **Radio.** Hast 2019 (Tabla 3, 18–06 h): distancia recorrida por noche, hombres 2,4 km (RIC 1,3–3,1), mujeres 1,4 km (RIC 0,6–2,2); por día, hombres 5,9 km, mujeres 2,4 km. Es distancia recorrida, no desplazamiento: si fuera ida y vuelta, el desplazamiento nocturno es 0,7–1,2 km [I], coherente con R = 1 000 m (desplazamiento medio de un disco uniforme: 667 m). De día, la distancia recorrida restando la nocturna es 3,5 km (hombres) y 1,0 km (mujeres), un desplazamiento de 1,7 y 0,5 km si fuera ida y vuelta [I]. **No se adopta un radio por sexo ni por fase**: la medida es de distancia recorrida y no hay dato de desplazamiento máximo; queda como calibración futura. Otras referencias del plan anterior: Mutasa (Hast 2022, resumen) 2,8 km/día; Vazquez-Prokopec 2013, Iquitos, 81,0 % de los movimientos a < 1 km.
* **Sexo y edad.** Hast 2019: los hombres recorren más distancia y pasan más horas fuera (p = 0,003 y 0,02); sin diferencia significativa por edad (< 18 frente a ≥ 18) ni por estación en horas fuera. Searle 2017: la estación sólo cambia los viajes largos. Se modula por sexo y no por edad ni estación.

### 5.2 Por qué no se modula por clase urbana (D-11)

* Ningún estudio de los leídos da fracción fuera o radio por clase urbana en África subsahariana, y el estudio de movilidad del autor lo reconoce («no existe ningún estudio que compare las cinco categorías»); sus parámetros C1–C5 son todos [I].
* **El 47 % sin viajes en Kisumu frente al 5 % en Nairobi no es una diferencia fiable.** El propio artículo la atribuye probablemente a «rechazo blando» de la encuesta (viajes cortos omitidos en Kisumu) y dice que los 5 % de Nairobi pueden ser exclusión de las personas sin viajes. Las dos encuestas son de organismos, años y propósitos distintos. Por eso no se usa como dato de movilidad rural/urbana.
* Hast 2019 tiene dos zonas (a menos y a más de 3 km del lago), pero no da fracciones por zona.
* Lección del módulo antiguo borrado el 2026-11-19: movía la densidad por celda con datos externos, no a las personas; no se reintroduce (`git show 9a77e07^`).

### 5.3 El estudio del autor y lo que se descarta

Se usa el principio «lo que importa para *Anopheles* es dónde duerme la persona» (Huho 2013: 79–100 % de la exposición en interiores) y el orden de magnitud de 1 km. **Se descarta por no ser necesario**: la tipología C1–C5 con DEGURBA, la Bernoulli diaria de salir, la binomial negativa de destinos, el ancla de trabajo, lognormal más ley de potencias (Gonzalez 2008, Song 2010, Schläpfer 2021), la memoria de 25 lugares, retornadores y exploradores, la pernocta fuera (1–3 % por noche, [I]), la ley de visitación y la estacionalidad. **Señal de alerta**: el estudio afirma que la gente pasa «85–90 % del tiempo en el recinto», pero Nchelenge y Mutasa (4,6–4,7 h/día fuera) equivalen a ≈ 19 % del día fuera. Sólo Choma da 89 % en casa. **No verificado**: ρ = 0,6 y γ = 0,21 del modelo EPR.

### 5.4 Ganado

Sin objeto: ya no hay ganado individual (el 2c pasó a calibración de picaduras no humanas).

### 5.5 Literatura a citar al implementar

Odero 2024; Hast 2019; Searle 2017; Monroe 2020; Nairobi y Kisumu 2023 (sólo como dato descartado); Vazquez-Prokopec 2013; Huho 2013; Hast 2022 (resumen); Akuoko 2024; WorldPop (estructuras de edad y sexo, R2024B). Resúmenes por estudio en `papers/abm-geospatial/` y, para Akuoko, en `papers/anopheles-dynamics/`.

---

## 6. Archivos que toca

Las rutas `abm/...` cuelgan de `mal-core/src/mal_core/`. Verificado sobre la base `611d256`; los números de línea se desplazan tras la calibración de picaduras.

| Archivo | Acción | Motivo |
|---|---|---|
| `abm/include/mal_abm_fast/human_state.hpp` | modifica | `HumanSoA` (`:47-61`): `male` y `indoor_mask` (`uint8` cada uno). `position`, `is_out`, `set_phase`, `index_phase_`; `init` con la rejilla de fracción de hombres (parámetro con valor por defecto); comentarios de `:52` y `:166-172`. |
| `abm/src/human_state.cpp` | modifica | `clear()`/`reserve()` (`:57-67`); `init`/`set_individuals` asignan `male` e `indoor_mask`; `set_phase` escribe `cur_x/cur_y` y llama a `build_spatial_index` (`:207`); `set_phase(HOME)` marca el índice obsoleto. `nearest_to_segment` (`:231-277`) y la lambda `key` (`:219-220`) **no cambian** (sólo una aserción de depuración). |
| `abm/include/mal_abm_fast/mobility_hash.hpp` | **nuevo** | Función `u01`, `is_out`, `position`, `is_indoor` (funciones puras). |
| `abm/src/host_cascade.cpp` | **sin cambios** | `track_step` (`:183`) y las llamadas a `nearest_to_segment` (`:129`, `:355`) ya leen `cur_x/cur_y`. |
| `abm/src/mosquito_submodel.cpp` | modifica | **Bucle de vuelo fase-mayor** cuando el mecanismo está activo (D-8 A; `fly` y `cascade_feeding_pass`, `:733-768`): estado de vuelo de todas las hembras entre fases y `set_phase` entre fases. Evento de picadura (`:836-837`): `pos(pi, f.phase)`. `set_phase(HOME)` al terminar el vuelo. **Choca con la calibración de picaduras y el modelo de conducta** (R-11). |
| `abm/src/engine.cpp`, `abm/src/transmission.cpp`, `abm/include/mal_abm_fast/transmission.hpp` | modifica | Construyen `male` e `indoor_mask` tras fijar la población (`engine.cpp:139`); `residential_male_fraction_grid()`; `TransmissionModel::init` (`transmission.cpp:53`, llamada en `:77-85`) pasa la rejilla a `HumanCompartmentGrid::init`. |
| `abm/src/host_landscape.cpp`, `abm/include/mal_abm_fast/host_landscape.hpp` | modifica | Lee `human_male_fraction` de `host_static.nc` con relleno por defecto (`:171-176`, `:230`) y la guarda en `HostCell`. |
| `mal-core/config/model_constants.yaml` | modifica | Bloque `mobility:` (§ 4.4) y `version: 4 → 5` (`:6`). |
| `mal-core/src/mal_core/config_validation.py` | modifica | Clase `Mobility` sobre `_StrictModel` (`:106`) y campo `mobility` en `ModelConfig` (`:411`); los rangos de § 4.4 se validan aquí. |
| `mal-core/src/mal_core/habitat/config.py` | modifica | `dump_raw` (`:89-142`): añadir la sección `mobility` y aplanar `out_fraction`. |
| `abm/include/mal_abm_fast/config.hpp`, `abm/src/config.cc`, `abm/src/config_dump.cpp` | modifica | Struct, lectura por nombre y volcado (sin validación de rangos en C++). |
| `mal-commonlib/src/mal_commonlib/data/loaders/worldpop_agesex.py` | **nuevo** | Cargador de estructura por sexo (§ 4.6). El registro es automático (`download/registry.py:13-71`); añadir el nombre a `profile_defaults` (`:74-94`). |
| `mal-core/src/mal_core/ingest/hosts.py` | modifica | Escribe `human_male_fraction` en `host_static.nc`. |
| `mal-core/tests/test_config_validation.py`, `abm/tests/test_config_engine_golden.cpp`, `mal-core/tests/test_download_contract.py` | modifica | Paridad (`:354-368`), golden (excluido del caso A) y contrato del `DOWNLOADER` (`:65-76`). |
| `abm/tests/people_fixture.hpp`, `test_exploration.cpp`, `test_host_cascade.cpp`, `test_human_state.cpp`, `test_transmission.cpp`, `test_transmission_chain.cpp`, `test_transmission_output.cpp` | modifica si hace falta | Llaman a `init`/`build_spatial_index`; con el parámetro por defecto no deberían cambiar, pero se compilan y pasan. |
| `abm/tests/test_human_routines.cpp`, `abm/tests/CMakeLists.txt` | **nuevo**/modifica | Casos de § 7.2. |
| `abm/tests/scenarios/catalog.yaml`, `harness.py`, `E27.json` | modifica/**nuevo** | E27 (el catálogo llega a E26; `catalog.yaml:988`). |
| `papers/abm-geospatial/{odero-2024,hast-2019,searle-2017}-*.md` | modifica | Pasan de resumen de PubMed a texto completo; Odero lleva la tabla leída de la figura 2. Nuevos: `monroe-2020-human-vector-interaction-indicators.md`, `nairobi-kisumu-2023-travel-behaviour.md`. |

---

## 7. Escenario, pruebas y mediciones

### 7.1 Línea base

Con `N = 5 640 276`, el reparto uniforme da `10/N ≈ 1,8·10⁻⁶`: el umbral informativo `10/N + ½(s_0 − 10/N)` queda en **`≈ 0,29`** para `s_0 = 0,579`. Convención [EP], sólo informativa.

### 7.2 Casos de `test_human_routines.cpp`

| Caso | Entrada | Aserción |
|---|---|---|
| A. Apagado | `out_radius_person_m = 0` o fracciones en 0, corrida de referencia y escenario de CI (§ 4.7) | Idéntico bit a bit a la referencia; ninguna llamada a `set_phase` |
| B. Determinismo | misma semilla, dos generaciones | `o_i`, `male`, `is_out` e `is_indoor` idénticos |
| C. Cierre | cualquier persona | `pos(i, fase) = casa` en toda fase con `is_out(i, fase)` falso |
| D. Reflejo | casa en el borde, `R` grande | `pos` dentro del rectángulo; dos personas del borde con rutinas distintas no coinciden; sin RNG extra |
| E. Desplazamiento | N grande | `\|o_i\| ≤ R`; distribución uniforme en el disco (media de `\|o_i\|` ≈ 2R/3 ± 3σ); mismo `o_i` en cualquier fase y día |
| F. Función pura | mismo `human_id`, orden distinto | Mismos `o_i`, `male`, `is_out`, `is_indoor` |
| G. Relleno | `init` y `set_individuals` | `male` e `indoor_mask` tienen el tamaño de `N` y coinciden con las funciones puras |
| H. Fracciones | N grande, fracciones de § 4.4 | Para cada fase y sexo, la proporción de personas fuera es la de la tabla ± 3σ |
| I. Índice por fase | persona fuera en una fase | Está en el índice de esa fase en `pos` distinta de la casa; el orden de empates es determinista (`d2 <= best_d2`) |
| J. Invalidación | `set_individuals` tras construir el índice; `set_phase(HOME)` | El índice se invalida (R-9); `nearest_to_segment` con el índice obsoleto falla en depuración |
| K. Bloqueo | hembra bloqueada en la fase `p` a una persona que en `p+1` queda a más de `olfactory_radius_m` | Al primer `track_step` de `p+1` el bloqueo se suelta (regla actual, `host_cascade.cpp:201`) |
| L. Configuración | rangos de § 4.4 (sólo en Python) | Paridad Python↔C++; rechazo de `out_fraction ∉ [0,1]`, `indoor_fraction ∉ [0,1]`, `out_radius < 0`, `male_fraction_default ∉ [0,1]` |
| M. Sexo | rejilla sintética constante de `human_male_fraction = 0,3` y `0,5` (sin WorldPop) | La fracción de hombres es la dada ± 3σ; `male` es función pura de `human_id` |
| N. Empate | dos personas a la misma posición exacta | Gana el índice mayor (comportamiento existente) |
| P. Orden de hembras | dos órdenes de las hembras en el bucle fase-mayor | `bites.parquet` idéntico |
| R. Rotación diaria | dos días distintos, N grande | Las máscaras de salida difieren entre días y la fracción de cada día es la de la tabla ± 3σ; el destino (`o_i`) no cambia |
| S. Dentro de vivienda | N grande, fracciones de § 4.4 | Quien está fuera tiene `indoor = 0`; entre los que están en casa, la proporción dentro es `indoor_fraction[p]` ± 3σ; función pura de `human_id`, fase y día |
| Q. Variable ausente | `host_static.nc` sin `human_male_fraction` | La fracción vale `male_fraction_default`; la población no sale entera de un sexo |

### 7.3 Escenario E27 (sintético, informativo) y cálculo a mano

* **Definición.** AOI `accra-synth-10x10` (10 km × 10 km = 10⁸ m²) con el esquema de E26 (`catalog.yaml:988`); `N = 100 000` (`d = 10⁻³ /m²`, ≈ 31 personas a ≤ 100 m, el radio de la banda de CO₂, `co2_activation_radius_m`; el de bloqueo es 50 m); una charca fija; 10 réplicas con semillas `20261202 … 20261211` [EP]; brazos: control (mecanismo apagado) y tratamiento (cuatro fases, `R = 1 000 m`). Con `N = 1 500` (`d = 1,5·10⁻⁵ /m²`, 0,47 personas a ≤ 100 m) no hay competencia entre vecinos y no se puede leer `s`.
* **Predicción pre-registrada** (cálculo a mano, orden cero). Con rutinas uniformes y casas uniformes, la densidad de personas cerca de un punto interior es, en cada fase, `(1 − q)d + q·d = d`: igual al control. Cambia **quién** está más cerca, no cuántas personas hay cerca. Con la máscara que cambia cada día (D-12 B), la persona más cercana de una fase cambia de un día a otro.
* **Criterio informativo único** (no es criterio de aceptación): se registran `s_control` y `s_tratamiento` por réplica y se calcula `σ_c` = desviación típica de `s_control` entre las réplicas. Se predice `s_trat < s_control`. Si `|s_trat − s_control| ≤ 2σ_c` (sin descenso), se investiga con la medición F. En ningún caso `s_trat` debe superar `s_control + 2σ_c`. Un resultado fuera de lo previsto no suspende el paso: se investiga (R-1).
* **Lo que sí se espera ver** (medición F): bloqueos soltados por movimiento de la persona, hembras que cambian de persona entre fases y personas picadas fuera de su celda de casa.
* **Validez.** Precondición: `s_control ≥ 0,50`; si no, el informe de F3 marca E27 como no válido y se repite con otra `N`. Las predicciones son de orden cero: en Accra la densidad varía entre celdas y no hay máscara de agua.

### 7.4 Mediciones

Hechas (§ 1): N, `s_0`, concentración por celda, repeticiones por hembra.

Por hacer:

* **A. Coste** (umbral de § 2, criterio 5). **Medido con el código real el 2026-12-06** (`HumanCompartmentGrid::init` y `build_spatial_index` de `human_state.cpp` tal como están en esta rama; población sintética con la `N = 5 640 307` de Accra repartida en 61 × 56 celdas de 1 km, bins de 25 m = 2 440 × 2 240; un hilo, Apple M1 Pro, `-O2`; programa `scratchpad/bench/real.cpp`; fuera de él, sin la cascada ni el resto del motor): reconstrucción del índice con el 20–27 % de la gente desplazada hasta 1 km: **0,025–0,026 s por fase** (el primer índice, con todos en casa, 0,030 s); cálculo de posiciones por fase (hash, desplazamiento, reflejo y escritura de `cur_x/cur_y`): 0,058 s en DAY, 0,076 s en EVENING, 0,026 s en NIGHT, 0,028 s en DAWN. Total **≈ 0,29 s por día, ≈ 17 s por corrida de 60 días** (los 12–24 s previstos eran sólo del índice y eran pesimistas). Memoria: `init` deja 185 MB de RSS y el primer índice sube a 290 MB (+105 MB, índice de casa: 43,7 de `bin_begin_`, 22,6 de `bin_people_` y el vector `fill` transitorio); las 12 reconstrucciones siguientes **no suben el pico** (290 MB). Consulta: 2 M de consultas de punto a 50 m tardan 1,48 s con el índice desplazado y 1,46 s con el de casa; mismas aciertos (≈ 99,6 %): el índice por fase no encarece las consultas. Lo que **no** mide: el coste de los bucles fase-mayor de la cascada (`fly`), que se mide en F2. Cálculo anterior, de referencia: tiempo de cada reconstrucción del índice de Accra (5 465 600 bins; `N + bins` ≈ 11,1 M elementos) y RSS antes y después. Cálculo previo [cálculo]: 4 reconstrucciones al día × 60 días = 240; a 50–100 ms cada una [EP], **≈ 12–24 s por corrida**. RAM nueva: `male` 5,6 MB + `indoor_mask` 5,6 MB = **≈ 11 MB** frente a `HumanSoA` de 34 B × N = 191,8 MB; más el pico transitorio de cada reconstrucción, porque `build_spatial_index` (`human_state.cpp:217-227`) reasigna `bin_begin_` y un vector `fill` de `nb + 1` entradas (≈ 44 MB en Accra) que se puede reutilizar. **Microbenchmark de D-15** (Apple M1 Pro, un hilo, `-O2`, `scratchpad/bench/b.cpp`, 2026-12-06; hashes `splitmix64`, 20 % fuera, reflejo incluido): posiciones de las 4 fases, Accra (N = 5,6 M): sólo casa 0,015 s/día; desplazamiento por persona **0,22 s/día**; biblioteca 0,16 s/día. N = 50 M (país): sólo casa 0,12 s; por persona **1,96 s/día**; biblioteca 2,32 s/día (más lenta por fallos de caché). Reconstrucción ingenua del índice (conteo por bins de 100 m): 0,023 s por fase en Accra, 0,31 s por fase a 50 M (≈ 1,2 s/día). Total a 50 M ≈ 3,2 s/día en un hilo (≈ 20 min por año; la construcción de posiciones se reparte por personas entre hilos). Accra a 60 días: ≈ 19 s [EP, microbenchmark; el valor real se mide con el código]. Se mide también el tiempo de construir un índice **sólo con las personas fuera** (≈ 27 % de N en EVENING; alternativa C de D-8) para decidir si la reconstrucción completa es aceptable.
* **F.** Premisa de D-4: distancia entre el punto de partida de la hembra y la persona bloqueada, en la corrida con `--debug`; fracción de bloqueos a ≤ 50 m ya en el primer instante; número de bloqueos soltados al cambiar de fase (R-10).
* **C.** Corrida de Accra a 60 días con el tratamiento (informativa).
* **S.** Dispersión de `human_male_fraction` entre celdas de Accra: rango intercuartílico entre celdas, en un script de `mal-data-explorer/`, como comprobación de D-13: si el rango intercuartílico es < 2 puntos [EP], la documentación dice que el valor por celda aporta poco sobre el nacional.

---

## 8. Riesgos y conflictos

| Id | Riesgo | Mitigación |
|---|---|---|
| R-1 | Aun con la máscara diaria, `s` puede no bajar si la competencia por la persona más cercana domina (§ 7.3) | Se mide en E27; la palanca restante es la regla de elección (D-4), de otro paso |
| R-2 | El 91,8 % en EVENING puede ser artefacto de la cascada | P-2; no se corrige aquí |
| R-3 | AOI mayores (límite de `3·10⁷` bins en `build_spatial_index`): cada reconstrucción escala | Medición A; bins de 50 m (÷4) o alternativa C de D-8 |
| R-4 | Posición en agua o celda no habitable | Reflejo al AOI; máscara fuera de este paso |
| R-5 | `indoor_mask` sin lector todavía | Contiene datos de Odero (D-14 A); lo leerá quien aplique protección, y § 5.1 E documenta su origen |
| R-7 | Constantes de hash y etiqueta del flujo | Fijadas en § 4.1 |
| R-8 | La misma rutina cada día crea saltos instantáneos en los cambios de fase | No objetivo (sin caminos) |
| R-9 | `rebuild_cell_index_()` vacía el índice de casa (`human_state.cpp:279-281`) | Invalidar también el índice por fase en ese punto (caso J) |
| R-10 | `fs.locked_person` persiste entre fases | Rige la regla actual (§ 4.7); caso K y medición F |
| R-11 | El bucle fase-mayor (D-8 A) reestructura `fly`/`cascade_feeding_pass`, que el plan de calibración de picaduras no humanas (animales) también toca (quita la rama `f.animal` y el `return` temprano de `fly`; el Paso 3 y el modelo de conducta, que también lo tocarían, están aplazados y no se implementan). Exige estado de vuelo de todas las hembras entre fases y que `kBatch` no divida el día | Sólo se activa con el mecanismo encendido; F2 empieza después de la calibración de picaduras (§ 4.7) y reescribe el bucle ya simplificado; los flujos por hembra `(uid, día, fase)` no dependen del orden (verificado); caso P; medición A |
| R-12 | El 91,8 % de picaduras en EVENING significa que DAY, NIGHT y DAWN apenas afectan al resultado hoy | Se modelan igual para que otras especies o calibraciones los usen (D-9) |
| R-13 | Los valores por fase vienen de Kenia y Zambia, no de Ghana (P-4) | Marcados [P]/[I]; son priors a calibrar |
| R-14 | El valor de DAY (0,20) es el más débil (§ 5.1, derivación D) | Marcado [I]; primer candidato a revisar cuando haya dato horario de día (P-8) |
| R-15 | Un `host_static.nc` antiguo sin `human_male_fraction` dejaría a todos como mujeres | Relleno por defecto y caso Q (§ 4.6) |

**Archivos compartidos con otros pasos**: `human_state.*` (la calibración de picaduras sólo toca YAML y pruebas), `model_constants.yaml` y `config_*` (todos, por la versión). `mosquito_submodel.cpp`: bucle de vuelo, no una línea (R-11). Si la calibración y 2d suben `version` a 5 en paralelo, el primero que se integre la fija. **Alcance de implementación decidido por el autor (2026-12-06):** sólo se implementan este plan (movilidad) y `individualization-calibracion-picaduras.md` (animales). El Paso 3 (multipicadura), el modelo de conducta y el Paso 6 no se hacen por ahora: son demasiado grandes para lo que aportan. **Orden de merge:** F1 de este plan en cualquier momento; la calibración de picaduras; luego F2. **Interacción que debe cumplir la calibración:** su heurística y su modo oráculo consultan `nearest_to_segment`; con este plan las personas se mueven, así que deben consultar el índice de la fase en curso (`set_phase`) y no el de casa. Número de escenario: E27 reservado.

---

## 9. Decisiones

### Cerradas: justificación

* **D-3. Radio `R = 1 000 m` único.** Descartadas: dos clases por entorno, porque los dos valores publicados vienen de sitios, países y métricas distintos y no hay dato por clase (§ 5.2); y 200 m, porque no tiene fuente y es 5 veces menor que lo publicado. Es un orden de magnitud [EP] a calibrar; el disco uniforme de 1 km tiene un desplazamiento medio de 667 m.
* **D-8. Un índice reconstruido en cada fase.** Con movimiento en las cuatro fases ya no basta un segundo índice para una fase de salida; replicarlo por fase costaría ≈ 66 MB cada uno en Accra. La reconstrucción cuesta CPU (≈ 17 s por corrida de Accra incluyendo las posiciones, medido con el código real, § 7.4 A) pero no RAM de índice, y se paga sólo con el mecanismo encendido. Su coste es el bucle fase-mayor (R-11). La alternativa C (indexar sólo a quienes salen) se mide en A y es la salida si el coste supera el umbral.
* **D-9. Fracción fuera por fase y sexo, de estudios** (§ 4.4, § 5.1). Sustituye al `q = 0,34` único del borrador v4. EVENING, NIGHT y DAWN son lecturas de la figura 2 de Odero 2024 [P]; DAY, una inferencia de dos estudios GPS [I]. Todos son priors a calibrar.
* **D-10 y D-11.** Sexo desde WorldPop (§ 4.6) y sin modulación por clase urbana (§ 5.2).
* **D-12. Quién sale cambia cada día (opción B).** La fracción publicada (Odero la mide cada hora) se cumple cada día y cambia quién sale, sin coste extra porque las posiciones ya se recalculan en cada fase. Descartadas: máscara fija (siempre las mismas personas, al mismo sitio, la fracción sólo se cumple como media) y rotar también el destino (descartada en D-2, sin datos de persistencia). Falla si en la realidad la gente repite mucho su salida diaria: no hay dato publicado que lo mida.
* **D-14. `indoor_mask` con datos (opción A ampliada).** Se reserva y se rellena con sentido: bit por fase, 1 si la persona está en casa y dentro de la vivienda; la fracción por fase sale de Odero 2024 (§ 5.1 E) y quien está fuera cuenta 0. El valor de DAY es una inferencia débil. Falla si la calibración acaba usando una definición distinta de «dentro» (p. ej. por hora en lugar de por fase).
* **D-15. Desplazamiento por persona (opción B).** El coste que motivaba la biblioteca no existe: microbenchmark en un hilo, posiciones de 4 fases = 0,22 s/día en Accra y 1,96 s/día a 50 M de personas; la biblioteca no mejora (0,16 s y 2,32 s; los fallos de caché del acceso aleatorio se comen la ventaja). Sin biblioteca ni `routine_id` se ahorran ≈ 27 MB en Accra y código. La biblioteca sólo tendría sentido si la rutina pasara a ser un objeto más rico.
* **D-13. Sexo por celda (opción A).** Un `float` por celda y sexo asignado de forma estocástica a cada persona; el cargador procesa una vez ≈ 1,3 GB de ráster de origen que no entran en el ABM (§ 4.6).

### Abiertas

**Ninguna.** (D-12 a D-15 las cerró el autor el 2026-12-06; la justificación está arriba y en § 3.)

---

## 10. Estado de preparación

**Sin decisiones abiertas: F1 puede empezar.** F2 espera a la calibración de picaduras (§ 4.7, § 8). La medición A ya está hecha con el código real y D-8 A es aceptable; queda medir el coste del bucle fase-mayor en F2.

**Preguntas abiertas** (no bloquean)

* **P-2.** ¿Es el 91,8 % en EVENING un artefacto de la cascada? No se corrige aquí.
* **P-3.** El plan madre cita 2 657 picaduras, 148 personas y 211 para la más picada; la corrida de referencia da 2 696, 155 con picaduras y 202, con `N = 5 640 276`. Corregir el plan madre.
* **P-4.** Fracción de gente fuera de casa por hora en Ghana: sin fuente. Un estudio de uso del tiempo o de GPS en África occidental sustituiría los valores de Kenia y Zambia.
* **P-5.** ¿La picadura usa la infectividad de la persona o de la celda?
* **P-7.** Orientación del AOI (61 × 56 o 56 × 61): no cambia el número de bins.
* **P-8.** ¿Se dispone de un dato horario de día (07–17 h)? Mejoraría el valor de DAY, hoy [I].
* **P-9.** Resuelta: el plan de calibración de picaduras (leído en esta rama) no usa `position`, `is_away` ni `indoor_mask`; sí usa `nearest_to_segment`, lo que exige la interacción de § 8.
* **Corrección que debe integrar quien edite el plan madre (§15.3):** no hay biblioteca ni `routine_id` (D-15 B); la movilidad es por fase, día y sexo, no una sola fase.

---

## Anexo A. Tiers

| Magnitud | Valor | Tier |
|---|---|---|
| `N`, `s_0`, picaduras por fase, celdas con picaduras | 5 640 276; 57,9 %; 2 476/169/51/0; 20 | [M] |
| Odero 2024, figura 2 (franjas horarias, por sexo) | § 5.1 | [P], lectura de figura (± 1 punto) |
| Hast 2019: horas fuera y distancia por sexo | Tabla 3 | [P] |
| Searle 2017: 10,6 % / 5,6 % del tiempo fuera | | [P] |
| Mutasa: 2,8 km/día | Hast 2022 (resumen) | [P] |
| Iquitos: 81,0 % < 1 km | Vazquez-Prokopec 2013 | [P] |
| 79–100 % de la exposición en interiores | Huho 2013 | [P] |
| `out_fraction` EVENING, NIGHT, DAWN | 0,27 / 0,06 / 0,07 (por sexo en EVENING: 0,23 / 0,31) | [P] |
| `out_fraction` DAY | 0,20 (0,17 / 0,23) | [I] |
| Desplazamiento ≈ ½ del recorrido | geometría | [I] |
| `R = 1 000 m` | | [A]/[EP], respaldado por [P] |
| `male_fraction_default = 0,50` | | [A]/[EP] |
| `indoor_fraction` EVENING, NIGHT, DAWN / DAY | 0,76 / 0,99 / 0,97 / 0,53 | [P] / [I] |
| Memoria (≈ 11 MB nuevos; 191,8 MB; 66,3 MB por índice; ≈ 44 MB de `fill`) | 2 440 × 2 240 = 5 465 600 bins | cálculo sobre el código |
| Tiempo de posiciones y reconstrucción (≈ 19 s por corrida de Accra, microbenchmark); umbrales de § 2 y S | | [EP] |

## Anexo B. Verificado

**En código** (comprobados el 2026-12-06 sobre la base `611d256`): `fly` y `break` (`mosquito_submodel.cpp:733-768`); pase serial `apply` (`:771`); `stream_of` por `(uid, día, fase)` (`:726-731`), sin dependencia del orden del bucle; `cur_x/cur_y` leídos sólo en `host_cascade.cpp:183`, `human_state.cpp:219-266`, `mosquito_submodel.cpp:836-837`, `debug_parquet_writer.cpp:165-166`, `viz_tx.cpp:546-548` y `test_human_state.cpp:111`; densidad de personas por `read_float_var("human")` (`host_landscape.cpp:230`; devuelve ceros si falta la variable, `:171-176`) → `residential_human_grid()` (`engine.cpp:502`) → `HumanCompartmentGrid::init` (llamado en `engine.cpp:109` y `transmission.cpp:77-85`, más las pruebas de § 6); `build_spatial_index` (`human_state.cpp:207-228`, reasigna `bin_begin_` y `fill`); `splitmix64(uint64_t&)` (`prng.hpp:55`); `derive_substream_seed` (`prng.hpp:62`); `sex == 1` es hembra en los mosquitos (`mosquito_submodel.cpp:862`); `HumanSoA` sin campo de sexo (`human_state.hpp:47-61`); registro automático de `DOWNLOADER` y `profile_defaults` con `"worldpop"` (`download/registry.py:13-94`); `habitat/config.py:51-142`; `ModelConfig` (`config_validation.py:411`); paridad de campos (`test_config_validation.py:354-368`) y prohibición de validar en `config.cc` (`:477-483`); `activity_weights` (`model_constants.yaml:93`).

**En datos**: tablas de § 1 (`bites.parquet`, `transmission.json`).

**En los PDF entregados** (leídos completos el 2026-12-06): Odero 2024 (texto y figura 2), Hast 2019 (Tabla 3 y nota a), Searle 2017, Monroe 2020, Nairobi y Kisumu.

**En el servidor de WorldPop** (2026-12-06): existen `gha_{f,m,t}_{00,01,05,…,90}_2020_CN_100m_R2024B_v1.tif` en `…/R2024B/2020/GHA/v1/100m/constrained/`.

**Revisión EGM** (2026-12-06): exactitud técnica, preparación para implementar, diseño, comprensión y alcance; todas sus correcciones de hecho están integradas y sus propuestas que reabren decisiones del autor se resolvieron con D-12 a D-15 (cerradas).

**No verificado**: Hast 2022 (Mutasa) y Zanzibar (sólo resúmenes); coste del bucle fase-mayor de la cascada (se mide en F2); premisa F; la dispersión de la fracción de hombres entre celdas (medición S).

## Anexo C. Procedimiento de medida de § 1

Sobre `runs/step5-2b/accra-coastal/accra-coastal-test_abm_seed0042_bites.parquet` y `…_transmission.json` (corrida de Paso 2b, Accra, 60 días, semilla 42, con `--debug`; si se regenera, se registra el comando exacto en el informe de F2):

1. Filtrar `host == 'HUMAN'`; `N` = `total_human_population` de `transmission.json`.
2. Contar picaduras por `human_id`: total, personas con ≥ 1 picadura, y `s_0` = suma de las 10 mayores / total.
3. Para la persona más picada y las 10 primeras, contar hembras distintas.
4. Agrupar por celda de 1 km de la casa: celdas con picaduras, y personas y picaduras de la celda más picada.
5. Ordenar las picaduras de cada hembra por día y comparar `human_id` con la siguiente: pares consecutivos y fracción sobre la misma persona.
6. Contar picaduras por fase.

Los nombres exactos de columna son los del esquema de `bites.parquet` (`transmission_output.cpp`). El script de la ronda 2 era temporal; este procedimiento lo sustituye.
