# Rendimiento del ABM de mosquitos en C++: metas, medición y hoja de ruta

*   **Estado:** propuesta para decisión del autor. No modifica código ni datos.
*   **Fecha:** 2026-12-01.
*   **Commit de referencia:** `1515f5c7a849b90b5f63d7f10a3c9deaa86ca6f2` (rama `sim/charcas-individuales`, árbol `MalariaSentinel-wt-charcas`). Las líneas citadas corresponden a este commit; el árbol puede cambiar.
*   **Ámbito:** `mal-core/src/mal_core/abm` (`src/`, `include/mal_abm_fast/`).
*   **Datos de medición:** (a) un banco sintético (`bench`) con una rejilla de 61 × 56 celdas de 1 km y pools todos húmedos; (b) una muestra de perfil del autor sobre la corrida real de Accra (ventana de 3,6 s); (c) la densidad de charcas, medida en la ventana 4 × 4 km de `accra-coastal-test` (2024).
*   **Máquina:** Apple M1 Pro, 8 núcleos de rendimiento y 2 de eficiencia, 32 GB de memoria unificada, sin CUDA.
*   **Relación con otros planes:** `poblacion-y-charcas.md`. El orden de trabajo entre ambos está al final de este documento.

---

## Para decidir

| # | Decisión | Recomendación | Si no se decide |
|---|---|---|---|
| 1 | ¿Qué velocidad es el objetivo? | No fijar un número hasta medir la línea base limpia (paso 0). Como techo de regresión, usar el límite de DIP §9 (no más de 2× el tiempo base). | No hay criterio de aceptación; el plan no se puede cerrar. |
| 2 | ¿Se aceptan cambios de resultados (no bit a bit) para paralelizar (R5, R6)? | Sí, con invariancia al número de hilos y equivalencia estadística. | Solo las opciones bit a bit (R1 medida: −1,7 % total; R2 y R3 sin medir). Sin paralelismo, la mejora es pequeña. |
| 3 | ¿Se cambia el generador de números aleatorios una sola vez (R4)? | Sí. Hoy las claves se combinan con XOR y hay un límite de 64 bits (≈900 colisiones esperadas en un año de 10⁸ adultos). | Las claves de RNG siguen con colisiones estructurales, y la paralelización (R6) no tiene su prerrequisito. |
| 4 | ¿Cuál es la población de diseño (pico de adultos en Accra)? | La decide el plan de charcas antes del paso 0. | No se puede fijar el presupuesto de memoria; las cifras de §4 son condicionales. |
| 5 | ¿Se usa el GIF y el registro de transmisión en producción? | Medirlo. Si se usan, su coste entra en la meta. | El paso 9 (salida) queda sin prioridad y sin medida. |
| 6 | ¿Se explora la GPU (R11)? | No ahora. Decidir tras el prototipo de R6. | Sin acción. |

---

## Análisis inicial (paso 0) para 10⁹ adultos o más

*2026-12-01. Premisa fijada por el autor: habrá miles de millones de adultos. Sustituye la escala de 10⁸ que suponen las secciones 1 a 9 y la decisión 4. Mediciones sobre la rama tras el cierre de charcas (`bench` con el build `perf`; Accra con una copia instrumentada del motor en la carpeta temporal, no versionada).*

### Línea base

| Medida | Resultado |
|---|---|
| Checksum, 2·10⁵ adultos × 40 días, semillas 42 / 43 / 44 | `eed6f72890dbabb2` / `7d5f7bd0045943bc` / `ebcb584d8ef1342e`; 80,7 a 82,7 s; pico 0,52 GB |
| Coste de un vuelo de búsqueda, sintético (10⁶ y 10⁷ adultos) | ≈49 µs, lineal |
| Pico de memoria, 10⁷ adultos × 4 días | 1,88 GB (incluye charcas y eventos) |
| Accra, AOI de prueba, 180 días | 676 613 vuelos, 90,6 % aterriza; **27,5 µs por vuelo**; 0,122 vuelos por adulto-día |
| Micro-pasos de rastreo por vuelo | 513 de media |
| **Micro-pasos bloqueados por el viento** | **59,4 %** (24,6 % en la fase visual) |
| Personas y charcas formadas en el AOI | 5 640 276 y 1 598 396 |
| Adultos que son machos al final del día 180 | ≈50 % (en su charca natal) |

**Proyección a 10⁹ (calculada, no medida):** 1,2·10⁸ vuelos al día; ≈56 min por día simulado en un núcleo; ≈8 min con 8 núcleos suponiendo 7×; ≈49 h por año. La memoria actual (91 B por adulto como mínimo) serían 91 GB en una máquina de 32 GB: **hoy no cabe**.

### Propuestas

«Exacta» = la misma distribución de resultados del modelo. «Aprox.» = introduce un error que hay que medir.

| # | Propuesta | Qué mejora | Identidad | Evidencia |
|---|---|---|---|---|
| A | Saltar el bucle bloqueado de la fase visual | **−15,4 % del tiempo de vuelo** | Serie diaria idéntica | Medido (prototipo, 2 repeticiones) |
| B | Saltar los rechazos bloqueados de la fase olfativa y de activación (sortear cuántos hubo) | Otro 35 % de los micro-pasos de rastreo son bloqueados | Exacta, cambia la secuencia de sorteos | Estimado |
| C | Ledger con índice denso; no guardar un evento por picadura salvo que se pida; sumar huevos por charca | Evita cuellos seriales que a 10⁹ son ≈5,6 GB al día y búsquedas lineales | Exacta | Código leído; sin medir |
| D | Búsqueda de la persona más cercana con salida temprana | Tiempo y ancho de banda de memoria | Exacta si se conserva el desempate | Sin medir |
| E | **Machos como contadores por charca** | La mitad de los individuos | Exacta (no vuelan ni los arrastra el viento) | Código leído; reparto medido |
| F | Quitar campos que no se usan y empaquetar | 91 B → 14 B (exacto) u 8 B (posición cuantizada) | Exacta / aprox. (≤8 mm) | Presupuesto calculado |
| G | Hembras como contadores por (lugar, estado) | Con 10⁹, ≈8 veces menos registros (≈1,3·10⁸) | Exacta en la charca; aprox. ≤15 cm sobre la persona | Estimado desde la mezcla de estados medida; supone reparto uniforme |
| H | RNG por contador (Philox) y paralelo por teselas | ≈7× en 8 núcleos | Exacta en lógica | Cota de Amdahl |
| I | **GPU Metal** (núcleo de rastreo por oleadas, coordenadas relativas, fp32) | 5 a 15× sobre 8 núcleos | Estadística | Estimado; ancho de banda puede limitar antes |
| J | Macro-paso de rastreo (tabular el vuelo desde la distancia d) | 120 a 700 iteraciones → 1 | Aprox. | Estimado |
| K | NVIDIA alquilada (CUDA) | 4 a 10× sobre Metal | Estadística | Estimado, cifras sin verificar |
| L | Teselas sobre SSD, o varias máquinas | Quita el límite de memoria | Exacta en lógica | Las hembras no interactúan dentro del día |

**Los conteos (E, G) ahorran memoria, casi no tiempo:** el tiempo está en los vuelos, que siguen siendo uno por hembra.

**Rechazos de la sección 6 que hay que revisar a 10⁹:** agregar adultos es exacto para estados intercambiables; procesar por teselas no necesita acceso aleatorio; con contadores hace falta un binomial exacto (el actual aproxima por una normal).

### Orden propuesto

1. A, B, C, D: baratas y exactas.
2. E y F: con ellas 10⁹ caben en 32 GB (7 a 14 GB las hembras).
3. H (pasos 3 a 6 de la sección 9).
4. Prototipo Metal del rastreo, adelantado respecto al paso 10.
5. G, J, K, L según el tiempo objetivo que fije el autor.

### Pendiente de decisión del autor

*   **Viento.** El bloqueo usa ERA5 **a 100 m** (mediana 3,95 m/s; el 99,8 % supera 0,39 m/s) para una hembra que vuela a 0,34 m/s en busca de huésped. Es una cuestión de fidelidad antes que de velocidad: con viento cercano al suelo cambiarían los resultados y el coste. No se ha cambiado.
*   **Aproximaciones** G (≤15 cm) y J: se aceptan o no.
*   **Objetivo de tiempo** por año simulado.

---

## Glosario

*   **Adulto:** mosquito hembra o macho individual en el SoA (`MosquitoSoA`). Cada adulto es un individuo con uid.
*   **Inmaduro:** huevo, larva o pupa. No son individuos: están como subcohortes con un conteo entero en el banco acuático (`PoolCohortBank`).
*   **Cascada de búsqueda:** fase en que cada hembra busca hospedero. Es el 98 % del tiempo en la muestra real `[A]`.
*   **Ledger de mordidas:** registro de picaduras por celda y tipo de hospedero, usado por la transmisión.
*   **SoA:** estructura de vectores paralelos (un vector por campo). Aquí, 25 vectores.
*   **RNG:** generador de números aleatorios. Hoy, un `Prng` por clave derivada de `(semilla, uid, día, fase)`.
*   **Checksum:** FNV-1a del SoA de adultos. Dos corridas con el mismo checksum tienen el mismo estado.
*   **Footprint:** memoria física total que ocupa el proceso (incluye la comprimida y la paginada). Se mide con `footprint <pid>`, no con la RSS.
*   **Paginación:** uso de disco cuando la memoria no alcanza. Infla los tiempos.
*   **Bit a bit:** resultados idénticos al byte. **Estadístico:** resultados distintos pero con la misma distribución.
*   **Invariancia al número de hilos:** el mismo resultado con 1, 2, 4 u 8 hilos.

---

## Etiquetas de evidencia

| Etiqueta | Significado |
|---|---|
| **[M]** | Medido en esta sesión (bench sintético o harness propio). |
| **[A]** | Medido por el autor en la corrida real de Accra y aportado como muestra o cifra. No reproducido aquí. |
| **[K]** | Verificado leyendo el código (archivo y línea). |
| **[C]** | Calculado a partir de cabeceras de código, constantes o de [M] o [A] con la aritmética indicada. |
| **[E]** | Estimado. **No se usa como criterio de aceptación.** Se mide antes. |

---

## Orden de trabajo entre los dos planes

Los dos planes se tocan entre sí. Este orden se aplica a ambos y es idéntico en los dos documentos.

1. **La población de diseño es desconocida hasta decidir el plan de charcas.** La memoria y el tiempo de Accra dependen del número de adultos en el pico. El plan de rendimiento no lo conoce; hasta que el plan de charcas fije el escenario, sus cifras de memoria son condicionales.
2. **Primero el plan de charcas, luego la línea base de rendimiento.** La corrección del lote de huevos (`draw_egg_batch_`) y los contadores nuevos cambian el resultado de la simulación, y con ello el checksum del paso 0 del rendimiento. Si la línea base se toma antes, hay que repetirla.
3. **Archivos compartidos.** Los dos planes tocan `mosquito_submodel.cpp` (lote de huevos, contadores, emergencia), `pool_cohort_bank.cpp` (contador de supervivencia, siembra, ordenaciones) y `pool_runtime.cpp` (métricas, colocación, siembra). Se hacen en una sola rama y en este orden: primero el plan de charcas; el plan de rendimiento se aplica después sobre ese resultado.
4. **Cada cambio que altera el checksum se anota** en el plan que lo causa, con el checksum nuevo, para que la otra línea base pueda compararse.

---

## 0. Cambios respecto a la versión anterior

*   **Colisiones de RNG:** la estimación anterior decía "~1 colisión" para 1,8·10¹¹ claves en 2⁶⁴. La cota del cumpleaños da n²/(2N) ≈ **900 colisiones esperadas** `[C]`.
*   **Criterios de aceptación:** los valores [E] (por ejemplo, ≤ 60 B por adulto o ≥ 4× de velocidad) **ya no son criterios**. Cada paso fija su criterio después de medir (sección 9).
*   **Densidad de charcas:** el 470 por km² de la versión anterior era la densidad **sintética** del bench (1,6·10⁶ charcas en 61 × 56 km² = 468 por km²). La densidad medida en Accra es **≈570 por km²** (9 149 charcas en 16 km²) `[M]`.
*   **Límite "2× de tiempo":** en DIP §9 es un techo de regresión (no más de 2× el tiempo base), no una meta de velocidad. Antes se trataba como si fuera una meta.
*   **Memoria:** las conclusiones dependen de la población que había cuando se midió el footprint, que no se conoce (sección 4).
*   **Línea base de 1,45 µs:** puede estar inflada por paginación (sección 3.1).
*   **"No cambiar la lógica":** significa que las ecuaciones y probabilidades del modelo no cambian. Algunos pasos cambian la secuencia de números aleatorios y por tanto los resultados de cada corrida; se aceptan solo con equivalencia estadística (sección 5.2).
*   **uid:** el uid se asigna al emerger (`next_uid++` en `emerge_from_pools_`). Su orden depende, por tanto, del orden de emergencia (sección 5.3).

---

## 1. Resumen

1.  **El tiempo se va casi todo en la cascada de búsqueda.** En la muestra real del autor, de 3,6 s del hilo principal, el 97,9 % está en `cascade_feeding_pass` `[A]`. En el bench sintético de 40 días es el 89 % `[M]`. La muestra real es una ventana corta, de un momento no identificado.
2.  **La palanca principal es el paralelismo de la cascada.** Pero antes hay que fijar el RNG (claves encadenadas con etiquetas) y el orden canónico de eventos. Con eso, la paralelización cambia la secuencia de números aleatorios (pierde la identidad bit a bit) pero puede conservar la invariancia al número de hilos.
3.  **La memoria es el límite duro, y la cifra depende de la población.** Con 25 vectores y 77 B de carga útil por adulto `[C]`, el layout actual ocupa 91 B por adulto con reserva exacta `[M]`. La corrida del autor ocupó 46,4 GB de footprint en una máquina de 32 GB `[A]`. Si esa corrida tenía 2,9·10⁸ adultos, son 160 B por adulto `[C]`; si tenía otra población, la cifra cambia.
4.  **Un año de 10⁸ adultos en un núcleo cuesta entre 14,7 h (con 1,45 µs) y 51 h (con 5,05 µs)** `[A]`/`[M]`, con la advertencia de paginación. Una hora en CPU no se alcanza con las opciones CPU de este plan, según la cota de Amdahl `[C]`.
5.  **Las optimizaciones bit a bit ya medidas dan poco.** Quitar el `hypot` sin uso, sacar `nextafter` del bucle y cachear el viento por fase conserva el checksum y da −1,7 % total `[M]`.
6.  **Hay costes que empeoran con la escala y no se ven en las muestras actuales:** la búsqueda lineal en el ledger, las ordenaciones dentro de la siembra, los mapas por pool que no se borran y la fusión de cohortes O(G²). Son corregibles sin cambiar resultados (paso 1).

---

## 2. Metas y su origen

| Meta | Valor | Origen | Estado |
|---|---|---|---|
| **M1.** Las corridas tardan demasiado. | Cualitativo. | Autor (encargo). | Hay que cuantificarla con el paso 0. |
| **M2.** Límite de tiempo del subsistema de charcas. | No más de 2× el tiempo base. | DIP §9 (`charcas-individuales.md`, test de escala con 10⁵ hembras). | Techo de regresión, no meta de velocidad. |
| **M3.** Pico de memoria. | ≤ 1 GB. | DIP §9 (mismo test: 10⁵ hembras). | Escala distinta de la de este plan (10⁸ adultos). Confirmar con el autor. |
| **M4.** Un año de 10⁸ adultos en ≤ 1 h. | 1 h. | No consta en el encargo. | Descartada salvo que el autor la confirme. |

**Escala.** DIP §9 mide en **hembras** (10⁵), y este plan habla de **adultos** (10⁸ y más). No son comparables sin una conversión. M2 y M3 se aplican a la escala que el autor fije.

---

## 3. Línea base medida

### 3.1 Corrida real de Accra (muestra del autor) `[A]`

| Dato | Valor |
|---|---|
| Ventana de muestreo | 3,6 s (3 618 muestras del hilo principal) |
| Dentro de `advance_day` | 100 % |
| ↳ `cascade_feeding_pass` | 97,9 % |
| ↳ resto (banco, emergencia, mortalidad, resolución, dispersión) | 2,1 % |
| Cima de pila: `atan2` / `sincos` / `nextafter` / `hypot` | 47 % / 12 % / 11 % / 7 % del hilo principal |
| Hilos de OpenMP ociosos (`psynch_cvwait`) | Sí. Solo un hilo de trabajo activo. |
| Footprint | 46,4 GB (pico igual) |
| Población | **Desconocida en el momento del muestreo.** Solo se conoce la del día 293: 2,9·10⁸ adultos. |
| Coste aportado por el autor | ≈7 min por día simulado |

**Cautela sobre 1,45 µs por adulto-día.** Este coste sale de la corrida de 2,9·10⁸ adultos, con 46,4 GB de footprint en una máquina de 32 GB. El sistema paginaba. **El coste medido incluye la paginación y puede estar inflado.** Hay que repetir la calibración con una población que quepa en memoria.

### 3.2 Bench sintético `[M]`

| Régimen | Medida |
|---|---|
| 40 días, 2·10⁵ adultos, cascada activa | 5,05 µs por adulto-día (78,8 s). |
| Cascada desactivada | 0,08 µs por adulto-día. |
| Tras R1 (optimizaciones bit a bit) | 4,97 µs por adulto-día (−1,7 %), mismo checksum `eed6f72890dbabb2`. |
| 40 días, perfil de muestras | Cascada 89 %, banco 7 %, resto < 3 %. |

**Densidad de charcas.** Medida en la ventana de Accra: 9 149 charcas en 16 km², **≈570 por km²** `[M]`. El bench usa 1,6·10⁶ charcas (todas húmedas) en 3 416 km² (468 por km², sintético).

### 3.3 Medición a tamaño medio `[M]`

Ejecución: 300 000 adultos, 1,6·10⁶ charcas, 12 días, 50 personas por celda, semilla 42. Tiempo total 9,1 s.

| Día | Adultos | Inmaduros (conteo) | Subcohortes | Eventos de mordida | Capacidad del ledger | µs por adulto-día |
|---|---|---|---|---|---|---|
| 2 | 227 441 | 0 | 0 | 120 538 | 131 072 | 25,96 |
| 9 | 86 090 | 4 958 278 | 28 622 | 40 429 | 131 072 | 19,59 |
| 12 | 56 661 | 4 220 242 | 35 578 | 200 | 131 072 | 3,06 |

*   **Subcohortes:** crecen con el número de charcas con inmaduros. Con la densidad de Accra serán más numerosas; el número no se midió.
*   **Eventos de mordida:** picos de ≈0,5 por adulto-día en el día de la cascada. La capacidad de `events_` no se reduce, así que el pico queda como memoria retenida (58,7 MB en la corrida de 40 días).
*   **No medido:** coste de `find_or_create` a escala, coste de siembra de inmaduros (el bench no siembra inmaduros), coste de `resolve_arrivals`, tamaños de `SubCohort` y `Lot`.

---

## 4. Memoria

**Condicional a la población en el momento del footprint.** La cifra de 46,4 GB se tomó en un momento no identificado de la corrida. Por eso, la cifra por adulto es 46,4 GB dividido por esa población:

| Población en el momento del footprint | Bytes por adulto `[C]` |
|---|---|
| 2,9·10⁸ (supuesto: día 293) | 160 |
| 1·10⁸ | 464 |
| 5·10⁷ | 928 |

Solo con 2,9·10⁸ el coste sale en 160 B. Con cualquier otra población, el coste por adulto es distinto, y la conclusión de "no cabe en 32 GB" puede cambiar. **Hay que repetir el footprint con una población registrada.** Hasta entonces, las cifras de esta sección son condicionales.

### 4.1 Bytes por adulto medidos `[M]`

| Medida | Valor |
|---|---|
| Carga útil del SoA: 25 vectores (suma de tamaños de campo) | 77 B por adulto `[C]` |
| RSS tras construir el submodelo, 2·10⁵ → 10⁶ adultos | 91 B por adulto (reserva exacta) |
| RSS con crecimiento por emergencia (día 27) | ≈118 B por adulto nuevo (incluye la duplicación de capacidad) |
| RSS no baja al morir adultos | 518 MB con 0,72 M adultos (la capacidad no se libera) |

**Sobre los 7,5 GB de RSS.** La cifra viene de la revisión anterior y no está en los archivos de medición. La RSS de macOS cuenta solo las páginas residentes; el footprint incluye lo comprimido y lo paginado. Por eso el footprint es la cifra para la capacidad.

### 4.2 Población que cabe en 24 GB útiles `[C]`

Se asumen 24 GB utilizables (32 GB menos sistema y otros procesos). Las filas son condicionales al coste por adulto:

| Bytes por adulto | Fuente | Adultos máximos |
|---|---|---|
| 77 (carga útil, sin holgura) | `[C]` | 3,1·10⁸ (techo teórico) |
| 91 (reserva exacta) | `[M]` | 2,6·10⁸ |
| 118 (crecimiento por emergencia) | `[M]` | 2,0·10⁸ |
| 160 (footprint de la corrida real, si la población era 2,9·10⁸) | `[A]` + `[C]` | 1,5·10⁸ |

Un gigabyte cabe en ≈1,1·10⁷ adultos con el layout actual (91 B). **Cualquier cifra de empaquetado (por ejemplo, ≤ 55 B) es una hipótesis hasta medirla** (paso 2).

---

## 5. Hallazgos de código

### 5.1 Estado de la población

*   `MosquitoSoA` tiene 25 vectores (`mosquito_state.hpp:33–67`) `[K]`.
*   `next_uid` y `BiteEvent::mosquito_uid` son `int64_t` `[K]`.
*   `swap_with_last` (`mosquito_submodel.cpp`, cerca de la línea 137–160) intercambia los 25 vectores; `trim_soa` los recorta.

### 5.2 Dependencias de orden: qué impide paralelizar y cómo se resuelve

| Lugar | Qué comparte o depende del orden | Solución |
|---|---|---|
| `cascade_feeding_pass` y `record_female_feed` (`mosquito_submodel.cpp`) | `rng_` compartido: una tirada de transmisión por picadura | RNG por agente con tag `PICKUP` (paso 3). |
| Mismo bucle | `bite_ledger_.record_*` → `find_or_create` (búsqueda lineal) y `events_` (`push_back`) | Ledger por hilo y fusión ordenada por `(día, uid, fase, seq)` (paso 5). |
| `g_tdbg` (`mosquito_submodel.cpp:68`) | Contadores globales mutables con `MAL_ABM_TRANSMISSION_DEBUG` | Contadores por hilo, o desactivados en modo paralelo. |
| `advance_human_transmission` (`transmission.cpp`) | Gana el primer impacto (`expose` solo tiene éxito la primera vez) y cada evento consume RNG | Orden canónico antes del bucle (paso 4). |
| `adult_mortality` (`mosquito_submodel.cpp`) | Una tirada por adulto y compactación con `swap_with_last` | Tirada por agente con tag `MORTALITY`; compactación estable (paso 6). |
| Bucle gonotrófico (`mosquito_submodel.cpp`) | Cambia estado, compacta y llama a `pool_search_` | Tres fases: transición en paralelo, compactación estable, búsqueda con RNG por agente (paso 6). |
| `emerge_from_pools_` (`mosquito_submodel.cpp`) | `uid = next_uid++` en orden de pool; sexo con `rng_` | Prefijos sobre el número de emergidos por pool; sexo con tag `SEX` (paso 6). |
| `PoolCohortBank` | Una tirada binomial serial sobre subcohortes; `merge_cohorts` promedia `development` en orden | Serial en la primera versión (paso 8 es condicional). |
| `pool_search_` → `add_lot` | Los lotes llegan en orden de agente | **Irrelevante:** `resolve_arrivals` ordena por clave completa (`pool_cohort_bank.cpp:301–375`) `[K]`. |

### 5.3 uid y emergencia

El uid se asigna al emerger (`next_uid++` en `emerge_from_pools_`) `[K]`. Eso tiene dos consecuencias:

*   **El uid depende del orden de emergencia.** Cambiar el orden de visita de los pools cambia los uids, y con ello las claves de RNG que usan el uid.
*   **El uid de 32 bits se desbordaría.** Con una población de 3·10⁸ y una mortalidad basal de 0,13 por día (`daily_mort_basal: 0.87` en `model_constants.yaml`), nacen unos 3,9·10⁷ adultos al día `[C]`. Un `uint32` se desbordaría en ≈110 días `[C]`. Por eso el uid se mantiene `int64` (con `static_assert`).

### 5.4 RNG por agente y colisiones

*   La cascada usa `stream(phase)` = `Prng(splitmix64(micro_seed ^ uid·φ ^ día<<20 ^ (phase+1)))` (`mosquito_submodel.cpp:717–722`) `[K]`. Las claves se combinan con XOR sin encadenar.
*   **Colisiones de cumpleaños:** con 10⁸ adultos, 365 días y 5 tags hay 1,8·10¹¹ claves. Con 64 bits, la cota n²/(2N) da **≈900 colisiones esperadas** en un año `[C]`. Eso es el límite del diseño con 64 bits, no un defecto del XOR.
*   **Colisiones estructurales del XOR:** cuando `uid·φ ⊕ uid'·φ = (día ⊕ día')<<20 ⊕ (tag ⊕ tag')` se produce una coincidencia exacta sin azar. **No está medido cuántas hay.** La versión anterior decía "cientos", pero era una estimación sin medida.
*   **La prueba de muestra del paso 4 no detecta lo que importa.** Con 3·10⁷ claves (10⁵ uid × 60 días × 5 tags), la cota de cumpleaños da ≈2·10⁻⁵ colisiones aleatorias. Una muestra sin colisiones solo prueba que no hay colisiones estructurales grandes; no prueba que no haya colisiones aleatorias.
*   **Para cero colisiones aleatorias:** un generador contador de 128 bits (Philox o Threefry) con clave `seed` y contador `(uid, día, tag)` `[C]`. Es la decisión 3 de la sección "Para decidir".

### 5.5 Banco acuático: costes que crecen más que lineal `[K]`

| Coste | Lugar | Coste | Acción |
|---|---|---|---|
| `sort_cohorts()` en cada inserción | `add_subcohort` (`pool_cohort_bank.cpp:108`), llamado en la siembra (`pool_runtime.cpp`) | I·C·log C | **Crítico en siembra.** Quitarlo de la inserción y ordenar una vez al final (paso 1). No medido: el bench no siembra inmaduros. |
| Ordenaciones diarias | `advance_day` (l. 182), `merge_cohorts` (l. 125, 167), `resolve_arrivals` (l. 373) | C·log C por día | Mantener la primera; quitar las redundantes si el orden se conserva. |
| Ordenación de lotes | `resolve_arrivals` (l. 305) | L·log L | **Necesaria** para la independencia del orden. Mantener. |
| Mapa `alive` | `resolve_arrivals` (l. 310–314) | C·log P por día | Sustituir por vector indexado por pool. |
| `last_p_`, `last_n_` | `resolve_arrivals` (l. 343–344); `pool_cohort_bank.hpp:109–110` | Memoria sin límite | Vector indexado por pool o borrado diario. |
| Búsqueda lineal en `merge_cohorts` | `merge_cohorts` (l. ~145–160) | O(G²) por grupo | Búsqueda por clave dentro del grupo (paso 1). |

**Peso medido del banco:** ≈2 % en la muestra real `[A]` y ≈7 % en el sintético `[M]`. Su coste crece con C (subcohortes), no con N. El riesgo está en la siembra y en los mapas sin límite.

### 5.6 Ledger de mordidas `[K]`

`find_or_create` (`bite_ledger.hpp:129–137`) recorre linealmente `today_` en cada `record_*`. Los agregados son como mucho 3 416 celdas × 5 tipos de hospedero = 17 080 `[C]`. Con millones de picaduras al día, el coste es O(picaduras × agregados). En la muestra real, `record_female_feed` pesa ≈0,8 % `[A]`: hoy es barato, pero crece con las celdas. La corrección es un índice denso `(fila, columna, tipo) → posición` que mantenga el orden de inserción, porque el bucle de transmisión consume RNG en ese orden.

### 5.7 Paralelismo existente

*   `main.cpp:1018` tiene `#pragma omp parallel for` sobre **réplicas** (`--n-rollouts`); `main.cpp:1016` fija `omp_set_num_threads`. **No hay otro `#pragma omp`** en `src/` ni en `include/` `[K]`.
*   Por tanto, `--threads` solo afecta a las réplicas. Con una réplica no tiene efecto. Coincide con la muestra real `[A]`.
*   **OpenMP anidado:** si la cascada usa `omp parallel for` dentro de una réplica que ya corre en paralelo, la región interna queda anidada. Hay que fijar un solo nivel (paso 5).
*   Cada réplica duplica la memoria: las réplicas sirven para incertidumbre, no para acelerar.

---

## 6. Opciones R1 a R11

Las opciones se nombran R1 a R11 solo en este documento. Las del plan de charcas se nombran P1 a P3. Las letras A a K de la versión anterior equivalen a R1 a R11 en el mismo orden.

| Opción | Efecto | Identidad | Estado |
|---|---|---|---|
| **R1.** Optimizaciones bit a bit de la cascada (`nextafter`, viento y ángulo fuera del bucle; quitar `hypot` sin uso) | −1,7 % total `[M]` | Bit a bit (checksum `eed6f72890dbabb2`) | Hecho en prototipo; falta integrar. |
| **R2.** Higiene del banco, ledger, emergencia y mapas (§5.5 y §5.6) | Mejora total no medida `[E]` | Bit a bit | Pendiente. |
| **R3.** Memoria: campos estrechos, política de capacidad, mordidas agregadas en línea | Bytes por adulto: a medir (paso 2) | Bit a bit en valores | Pendiente. |
| **R4.** RNG con claves encadenadas y tags | Ninguno en tiempo; corrige la estructura de colisiones | No (cambia todos los resultados una vez) | Pendiente; prerequisito de R6. |
| **R5.** Orden canónico de eventos de mordida | Ninguno en tiempo | No (cambia quién gana el impacto; la regla se mantiene) | Pendiente; prerequisito de R6. |
| **R6.** Cascada paralela (por agentes), ledger por hilo, reducciones | Speed-up **a medir**. Cota ideal de Amdahl con f = 0,979 `[A]` y 8 hilos: 7,0× `[C]` | No; invariante al número de hilos | Pendiente. |
| **R7.** Gonotrófico, mortalidad y emergencia en paralelo | Quita el último cuello serial (2–3 % en sintético `[M]`) | Sí con las mismas claves (paso 6) | Pendiente. |
| **R8.** Trigonometría y rumbo (un `sincos`; `atan2` aproximado o vector unitario) | Speed-up de la cascada **a medir** | No | Pendiente; estadístico. |
| **R9.** Banco en paralelo por bloques de pools | Solo si el banco supera el 10 % tras R2 | No | Condicional. |
| **R10.** Salida y GIF | Desconocido: `--gif-every` por defecto es 1 y dibuja todos los adultos | Sí para el modelo | Medir antes (decisión 5). |
| **R11.** GPU Metal (fp32) | Incierto: sin fp64 y con divergencia de la cascada | No | Solo tras R6; prototipo acotado. |

**Alternativas rechazadas:** agregar adultos en cohortes (cambia la lógica); reducir `dt` o el paso de exploración (cambia la lógica de vuelo); BTPE exacto (cambia la distribución); `-ffast-math` global (no controlado); MPI por regiones (los adultos migran y el banco es global); memoria fuera de núcleo (destruye el acceso aleatorio); réplicas como aceleración (duplican memoria); radix sort en el banco (cambia el orden de fusión).

---

## 7. Qué es alcanzable (con cotas, no con criterios)

### 7.1 Amdahl `[C]`

`S = 1 / ((1 − f) + f / N)`, con `f` la fracción del **tiempo total** en la parte paralelizada.

| Caso | f | Cota ideal con N = 8 |
|---|---|---|
| Muestra real de Accra `[A]` | 0,979 | 7,0× |
| Sintético de 40 días `[M]` | 0,89 | 4,5× |

La eficiencia real por hilo y el efecto de los 2 núcleos de eficiencia **no están medidos**. Por eso, la cota ideal no es criterio de aceptación.

### 7.2 Un año simulado, sin paralelismo `[A]`/`[M]`

| Población media | 1,45 µs por adulto-día `[A]`, con paginación | 5,05 µs por adulto-día `[M]` |
|---|---|---|
| 10⁶ | 9 min | 31 min |
| 10⁸ | 14,7 h | 51 h |
| 3·10⁸ | 44 h | 154 h |

**Lectura:** una hora por año con 10⁸ adultos requiere ≈14,7× sobre el coste de un núcleo con 1,45 µs. Con las opciones CPU de este plan no se alcanza según la cota de Amdahl; solo R11 podría, y es especulativa.

### 7.3 Metas frente a opciones

*   **M1 (cualitativa):** depende de la medida del paso 0.
*   **M2 (≤ 2× base, techo):** se cumple si R4 a R6 no empeoran el tiempo. Es un techo, no un objetivo de velocidad.
*   **M3 (≤ 1 GB):** depende de la población de diseño y de las cifras de §4, que aún son condicionales.
*   **M4 (1 h por año):** no alcanzable en CPU con este plan (§7.2).

---

## 8. Preguntas abiertas

1.  **Población en el momento del footprint** (46,4 GB): ¿cuántos adultos había? Si se conoce, §4 deja de ser condicional. Se puede repetir el footprint con la población registrada.
2.  **¿Se usa `--gif` en producción, con `--gif-every` por defecto (1)?** Si es así, dibujar cada adulto cada día es parte del coste (R10).
3.  **Binomial aproximado:** el normal para `n·min(p,q) ≥ 30` (`prng.cpp`). ¿Se mantiene o se quiere BTPE? Cambia los resultados, no el rendimiento.
4.  **Identidad bit a bit frente a estadística:** ¿se acepta que R4, R6, R7 y R8 cambien los resultados concretos, siempre que pasen la equivalencia estadística y la invariancia al número de hilos? (Decisión 2.)
5.  **¿Se usa la transmisión (`--enable-transmission`) en producción?** Determina el volumen de `BiteEvent` (56 B por mordida) y las pasadas O(N) diarias.
6.  **Población de diseño:** ¿cuál es el pico de adultos para Accra? (Decisión 4; la decide el plan de charcas.)
7.  **Densidad humana por celda:** la cascada depende de ella. El bench usa 50 personas por celda de 1 km; la ventana de Accra tiene 54 836 personas en 16 km² (≈3 400 por km²) `[M]`. Confirmar que la distribución es uniforme dentro de la ventana.
8.  **Fracción de charcas secas en Accra:** determina el beneficio de la rama de charcas secas del banco. No está en la muestra.
9.  **¿Se acepta fp32 en GPU (R11)?** Apple GPU no tiene fp64.
10. **Versión de referencia:** `pool_cohort_bank.cpp` cambió en disco durante la sesión. Las líneas citadas corresponden al commit de referencia.
11. **Corrida del autor:** ¿qué semilla, cuántos rollouts (`--n-rollouts`) y cuántos hilos (`--threads`) tuvo la corrida de Accra?

---

## 9. Hoja de ruta

### 9.1 Protocolo común de verificación

Todos los pasos usan este protocolo. Un paso no se cierra sin pasar los tests que le corresponden.

1.  **Checksum bit a bit** del SoA de adultos (FNV del bench) en 3 semillas × 40 días, con 1 hilo. Es la prueba de regresión de los pasos que dicen "bit a bit".
2.  **Invariancia al número de hilos:** el mismo checksum con 1, 2, 4 y 8 hilos (pasos que lo prometen).
3.  **Invariancia a la permutación de eventos:** barajar el orden de inserción de mordidas y lotes (10 barajados); el checksum no cambia.
4.  **Estadística** (pasos que cambian la secuencia de RNG): 30 semillas × 40 días. Kolmogorov–Smirnov de dos muestras (p > 0,01) y diferencia de medias dentro de un umbral **fijado antes de medir**, en: adultos diarios, inmaduros, puestas, alimentaciones, aterrizajes, distancia por hembra y día, e infecciones si hay transmisión.
5.  **Concurrencia:** TSAN sin informes con 8 hilos.
6.  **Memoria:** `footprint <pid>` (no RSS), en una corrida con población **registrada**. Bytes por adulto = (footprint − base) / adultos.
7.  **Coste:** µs por adulto-día en la fase de cascada, misma semilla, tres repeticiones por configuración.

### 9.2 Ranking

| Paso (opción) | Por qué aquí | Identidad | Esfuerzo `[E]` |
|---|---|---|---|
| **Paso 1** (R2) higiene del banco, ledger, emergencia y mapas | Evita costes superlineales. Base de la escala. | Bit a bit | S–M |
| **Paso 2** (R3) memoria | Condición de viabilidad de cualquier escala grande. | Bit a bit en valores | M |
| **Paso 3** (R4) RNG encadenado | Prerequisito del paralelismo; corrige la estructura de colisiones. | Rompe la identidad una vez | S + validación |
| **Paso 4** (R5) orden canónico de eventos | Prerequisito de R6. | Regla intacta; resultados no | S |
| **Paso 5** (R6) cascada paralela | Palanca principal; speed-up **a medir**. | Invariante al hilo | M–L |
| **Paso 6** (R7) gonotrófico, mortalidad, emergencia | Quita el último cuello serial. | Sí con las mismas claves | M |
| **Paso 7** (R8) trigonometría y rumbo | Speed-up de la cascada **a medir**. | No | M |
| **Paso 8** (R9) banco en paralelo (condicional) | Solo si el banco supera el 10 % tras el paso 1. | No | M–L |
| **Paso 9** (R10) salida y GIF | Depende de la decisión 5. | Estado sin cambio | S–M |
| **Paso 10** (R11) GPU (condicional) | Solo tras el paso 5, con decisión por prototipo. | No | XL |

### 9.3 Pasos detallados

**Paso 0. Línea base y medida de escala (sin cambios de código).** Empieza cuando el plan de charcas fije su escenario (orden de trabajo, punto 2).
*   Qué: checksums de 3 semillas × 40 días con el binario del commit de referencia. Footprint y coste por adulto-día con **población registrada** a 10⁶ y 10⁷ adultos sintéticos, y en Accra si la población es conocida (leer `data/` sin escribir). Medir subcohortes, tamaño de `today_` y de `events_`.
*   Criterio: el checksum se reproduce. El coste de referencia (que sustituye al 1,45 µs) queda fijado con esa medida. Se publica con su población.

**Paso 1. Higiene del banco, ledger, emergencia y mapas (bit a bit).**
*   Qué: (a) ledger con índice denso que mantiene el orden de inserción; (b) quitar `sort_cohorts()` de `add_subcohort` y ordenar una vez al final de la siembra; (c) `alive`, `last_p_`, `last_n_` como vectores por pool, con reinicio solo de las posiciones tocadas; (d) `merge_cohorts` con `is_sorted` y búsqueda por clave; (e) emergencia con conversión de posición por pool.
*   Verificación: checksum idéntico (protocolo 1); tests de `test_cohort_merge`, `test_competition`, `test_pool_world`, `test_pool_search_index`, `test_desiccation`, `test_rain_loss`; prueba unitaria del ledger contra la versión lineal con un número fijo de llamadas aleatorias.
*   Criterio: checksum idéntico. El tiempo de siembra se **mide antes y después**; la mejora se reporta, sin umbral fijado de antemano.
*   Precaución: si el comparador de `sort_cohorts` no es total, `std::sort` puede desordenar elementos con clave igual. El checksum lo detecta.

**Paso 2. Memoria (valores bit a bit).**
*   Qué: (a) campos de rango pequeño estrechos, con `static_assert` de rango; booleanos a 1 B; `row`/`col`/`lon`/`lat` redundantes solo si se demuestra equivalencia; (b) política de capacidad (reserva por estimación y crecimiento por bloques) para evitar la copia doble del `realloc`; (c) mordidas agregadas en línea si el registro no está activo; (d) `uid` como `int64` con `static_assert`.
*   Verificación: checksum idéntico; `test_mosquito_submodel`, `test_transmission`, `test_transmission_output`; footprint a 10⁶ y 10⁷ adultos con población registrada.
*   Criterio: **se fija tras medir** el bytes por adulto del paso 0 y la población de la decisión 4. No hay umbral previo.

**Paso 3. RNG con claves encadenadas y tags (rompe identidad una vez).**
*   Qué: clave encadenada `s = splitmix64(s ^ componente)` sobre `(semilla, uid, día, tag, fase)`; tags sin reutilizar; mismo xoshiro.
*   Verificación: prueba de unicidad de la clave en una muestra; estadística (protocolo 4) frente a la versión del paso 2; decisión explícita sobre el límite de 64 bits (§5.4): aceptar (≈900 colisiones esperadas en un año de 10⁸) o pasar a un generador contador de 128 bits.
*   Criterio: estadística aprobada; cero colisiones estructurales en la muestra. Las colisiones aleatorias se reportan con su cota.

**Paso 4. Orden canónico de eventos de mordida (regla intacta).**
*   Qué: ordenar `events_` por `(día, uid, fase, seq)` antes de `advance_human_transmission`. El RNG de transmisión sigue serial sobre ese orden. `record_female_feed` pasa a tag `PICKUP` (paso 3).
*   Verificación: invariancia a la permutación (protocolo 3); estadística frente al paso 3.
*   Criterio: invariancia a la permutación; estadística aprobada.

**Paso 5. Cascada paralela (por agentes).**
*   Qué: `omp for` sobre agentes con `schedule(dynamic, 256)` en la fase de vuelo; ledger por hilo con eventos marcados por `(día, uid, fase, seq)` y fusión ordenada; contadores `n_feeds` y `n_attempts` por reducción; contadores de depuración por hilo o desactivados en paralelo; regla de hilos con `--n-rollouts` (un solo nivel de OpenMP, documentado).
*   Verificación: invariancia al número de hilos (1, 2, 4, 8); invariancia a la permutación; TSAN; estadística frente al paso 4.
*   Criterio: invariancia y estadística aprobadas. El speed-up se **mide**; se fija su umbral con esa medida (no antes).
*   Riesgo: carreras si algún campo compartido se escapa. TSAN y la invariancia lo detectan.

**Paso 6. Gonotrófico, mortalidad y emergencia en paralelo.**
*   Qué: transición gonotrófica por agente; compactación estable por prefijos; mortalidad con tag `MORTALITY`; búsqueda de pool con tag `POOL_CHOICE` y lotes por hilo; emergencia con prefijos sobre los emergidos por pool, uid en orden de pool y sexo con tag `SEX`.
*   Verificación: **con las mismas claves, la versión serial y la paralela dan el mismo checksum** (valida que la compactación estable no cambia el resultado); invariancia a hilos y a permutaciones.
*   Criterio: checksum serial = paralelo con las mismas claves.

**Paso 7. Trigonometría y rumbo (estadístico).**
*   Qué: un `sincos` por paso; `atan2` aproximado para `bearing` y `fs.heading`, o estado en vector unitario (cambia `crw_heading`).
*   Verificación: error unitario frente a libm en el rango de uso (tolerancia fijada antes); KS sobre 10⁵ vuelos simulados; protocolo 4.
*   Criterio: estadística aprobada; speed-up de la cascada **medido** (no fijado de antemano).
*   Riesgo: las comparaciones de banda (`d2 <= best_d2`, `d <= radius`) son sensibles al redondeo.

**Paso 8. Banco en paralelo por bloques de pools (condicional).** Solo si el banco supera el 10 % del tiempo total tras el paso 1 en un perfil de Accra. Streams por `(pool, día, tag)`; bloques de pools por hilo. Verificación: invariancia a hilos; estadística.

**Paso 9. Salida y GIF.** Agregación única por día que sirva a `adult_cell_grid`, `adult_density_by_cell`, `record_daily_stats` y el GIF; buffer reutilizable. Medir el GIF a 10⁶ y 10⁷ adultos antes de cambiar nada. Verificación: el estado del modelo no cambia. Criterio: estado idéntico; coste de salida medido.

**Paso 10. Prototipo GPU (condicional).** Un kernel Metal de un paso de vuelo en fp32, frente a 10⁵ vuelos en CPU. Verificación: KS de aterrizajes y distancias. Criterio de decisión: **se fija tras medir el speed-up de R6** y se decide por prototipo; si no alcanza, se descarta.

---

## 10. Riesgos y reglas

*   **Sin cambio de ecuaciones ni probabilidades.** Los pasos que cambian la secuencia de RNG (3, 5, 6, 7) se aprueban por estadística, no por identidad bit a bit. La regla de "primer impacto" se mantiene (paso 4).
*   **Dos cosas distintas que llaman "no cambiar la lógica".** (a) Las reglas del modelo: no cambian. (b) Los resultados de cada corrida: sí cambian en los pasos que alteran el RNG. Cualquier comunicación debe decir cuál de las dos.
*   **Sin medición no hay criterio.** Ningún número [E] es criterio de aceptación. Cada paso que dice "objetivo" tiene su medición previa.
*   **Memoria medida por footprint**, con población registrada.
*   **La calibración sintética no es la de Accra.** Las cifras de la sección 7 usan la muestra real `[A]` y el sintético `[M]` por separado.

---

## Apéndice A. Método y reproducibilidad

*   **Build:** `cmake -S mal-core/src/mal_core/abm -B build/perf -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo`; `ninja -C build/perf mal_abm_fast`. Build propio en `mal-core/src/mal_core/abm/build/perf` (no versionado).
*   **Entorno:** `MAL_MODEL_CONSTANTS=<repo>/mal-core/config/model_constants.yaml`.
*   **Harness:** `scratchpad/perf/bench.cpp`, enlazado con las bibliotecas `libmal_abm_fast_core.a` y `libmal_pool_{geo,aquatic,female}.a`.
*   **Corridas:**
    *   `--adults 200000 --days 40`, semilla 42: `scratchpad/perf/run_base_40d.csv` (checksum `eed6f72890dbabb2`, 78,84 s).
    *   Variante bit a bit (R1): `scratchpad/perf/run_v1_40d.csv` (mismo checksum, 77,49 s).
    *   `--adults 1000000 --days 6` con `sample` en el día 2: `scratchpad/perf/sample_bench.txt`.
    *   `--adults 200000 --days 40` con `sample` durante toda la corrida: `scratchpad/perf/sample_late.txt`.
    *   `--adults 300000 --days 12`: `scratchpad/perf/mid_300k_12d.txt`.
*   **Muestra real del autor:** `scratchpad/sample.txt` (3 618 muestras del hilo principal, ventana de 3,6 s).
*   **Datos de densidad:** ventana 4 × 4 km de `accra-coastal-test` (2024), con 9 149 charcas y 54 836 personas.

## Apéndice B. Limitaciones de la medición

*   Una sola máquina.
*   Sintético: pools todos húmedos, densidad humana uniforme, sin transmisión, sin GIF ni COG.
*   Una semilla para la comparación de tiempo.
*   `sample` tiene resolución de 1 ms. Los porcentajes son de una ventana corta, no del tiempo total del día.
*   La muestra real corresponde a un momento no identificado de la corrida, con paginación activa.
*   No medido: fracción de charcas secas, densidad humana real, coste de `find_or_create` a escala, coste de siembra, tamaño de `SubCohort` y `Lot`, GIF, COG, 2 núcleos de eficiencia, número de colisiones estructurales del XOR.

## Apéndice C. Archivos a tocar, por paso

| Paso | Archivos (relativos a `mal-core/src/mal_core/abm/`) |
|---|---|
| 0 | Ninguno (medición). |
| 1 | `src/pool_cohort_bank.cpp`, `include/mal_abm_fast/pool_cohort_bank.hpp`, `src/pool_runtime.cpp`, `include/mal_abm_fast/bite_ledger.hpp`, `src/mosquito_submodel.cpp` (emergencia). |
| 2 | `include/mal_abm_fast/mosquito_state.hpp`, `src/mosquito_state.cpp`, `src/mosquito_submodel.cpp`, `src/bite_ledger.cpp`, `src/transmission.cpp`, `src/output_contract.cpp`. |
| 3 | `include/mal_abm_fast/prng.hpp`, `src/prng.cpp`, `src/mosquito_submodel.cpp` (claves de `stream`). |
| 4 | `src/transmission.cpp` (`advance_human_transmission`), `src/mosquito_submodel.cpp` (`record_female_feed`). |
| 5 | `src/mosquito_submodel.cpp` (`cascade_feeding_pass`), `src/host_cascade.cpp`, `include/mal_abm_fast/bite_ledger.hpp`, `src/bite_ledger.cpp`, `src/main.cpp` (regla de hilos), `CMakeLists.txt`. |
| 6 | `src/mosquito_submodel.cpp` (`advance_day`, gonotrófico, `adult_mortality`, `emerge_from_pools_`, `pool_search_`). |
| 7 | `src/host_cascade.cpp`, `src/exploration.cpp`, `include/mal_abm_fast/exploration.hpp`. |
| 8 | `src/pool_cohort_bank.cpp`. |
| 9 | `src/viz.cpp`, `src/coordinator.cpp`, `src/mosquito_submodel.cpp`, `src/transmission.cpp`. |
| 10 | Nuevo: `src/gpu/` (Metal) y cambios en `src/host_cascade.cpp`. |
