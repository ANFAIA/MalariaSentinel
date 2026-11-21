# Criaderos a 10 m, agua por poza y estado dinámico en Rust

* **Author:** david-fm
* **Date:** 2026-11-21
* **Status:** brief cerrado para pasar a plan. Todas las decisiones de la ronda están tomadas. Pendiente: solo la revisión posterior de la población entre estaciones (A16). Revisión Goldfish recibida (7 informes); sus hallazgos graves están resueltos en este texto.
* **Relación con el plan vigente:** diverge de `docs/plans/in-process/individualization-and-movement.md`. Lo complementa y sustituye la continuación de sus pasos 7, 8, 9 y 11.

---

## Overview

El plan vigente trabaja con celdas de 1 km². Los criaderos se describen por celda, la competencia se calcula por celda y la capacidad tiene un único `k_ref`.

Este brief cambia la unidad de criadero a la **subcelda de 10 m de lado** (100 m², el píxel de Dynamic World). En cada subcelda se sortean pozas. Cada poza tiene su propio nivel de agua, que sube con la lluvia y baja con la evaporación. Las larvas de una poza compiten entre sí. Las hembras buscan pozas con agua mientras se mueven.

El estado dinámico se calcula por AOI, no se guarda para todo el país. Un proceso de ingest en Rust responde a las peticiones del ABM y deja los resultados en Parquet.

**No hay DEM.** La profundidad máxima de cada poza es un valor sorteado por subcelda, sin fuente.

El AOI es una bbox con máscara de tierra. Las salidas se agregan por unidades administrativas de geoBoundaries.

**Fuera de este plan:** DEM, distancia a cauces, red hidrográfica, competencia urbana y registros de *Aedes* o *Culex*.

---

## Política de evidencia

1. **Una cifra se usa solo si** está verificada (texto completo o resumen de la fuente primaria) **y** sostiene una dinámica que el modelo implementa.
2. **Si una dinámica no tiene cifra verificada,** su parámetro es `[EP]` (estimación propia), sin cifra citada. El comentario del YAML dice qué fuente falta.
3. **Las cifras no accesibles o no corroboradas no se usan como parámetros.**
4. **El modelo es de *Anopheles*.** Los registros de *Aedes* y *Culex* no entran.

### Registro final

| Fuente | Decisión | Qué sostiene |
|---|---|---|
| Paaijmans 2007 (*An. gambiae*, Kenia), texto completo | **Se usa.** Arrastre por lluvia: L1 11,4 % y L4 3,4 % por noche (solo arrastre; las cifras de 17,5 % y 4,8 % incluyen mortalidad y no se usan) | Pérdida de larvas por rebose |
| Gimnig 2002 (*An. gambiae*, Kenia), resumen | **Se usa.** +0,020 días de desarrollo y −0,74 µg de peso por larva adicional | Desarrollo y tamaño adulto por competencia |
| Gimnig 2002, dato no publicado: 0,13 larvas/cm² | **Excepción marcada.** Prior `[EP]` de la capacidad de *gambiae*, con la nota "dato no publicado; no verificable" | Capacidad por poza |
| Bayoh & Lindsay 2003 | Ya está en el motor | Temperatura del desarrollo |
| Mwingira 2020, Kemibala 2026 | En `papers/` | Preferencia de la hembra (cualitativa) |
| Muriu 2013 | **Retirado.** Su texto completo no se pudo leer y su calibración no es posible con Beverton-Holt y `s0` fijo | Nada |
| Tuno 2005, Munga 2006 y 2007, Tchuinkam 2011, HYDREMATS, Niain'ny 2023, Benedum 2018, Seidahmed 2016, y las demás fuentes de *Aedes*, *Culex* o no accesibles | **Retiradas** | — |

**Correcciones aplicadas:** la cifra de Muriu de 0,59 era un derivado mal calculado; no se usa. El registro original tenía 63 entradas y la verificación posterior 58. Los 5 que faltaban eran de *Aedes* o *Culex* y salen del registro.

---

## Analysis

### A1. Resolución

- Dynamic World tiene píxeles de **10 m de lado (100 m²)**. La subcelda es ese píxel, sin remuestreo.
- **Dependencia:** en el repo, el cargador de Dynamic World pide 100 m y agrega a 1 km. No existe un cargador a 10 m. Ver A16.
- **Limitación:** una subcelda puede contener varias pozas pequeñas. El modelo la trata como unidad de **hábitat**, y cada poza sorteada es una unidad de agua.

### A2. Tipos de hábitat

El motor tiene seis tipos en `habitat_types`, con dinámica por tipo:

| Tipo | Dinámica | Clase de Dynamic World |
|---|---|---|
| `surface_persistent` | persistente | `water` |
| `wetland_persistent` | persistente | `flooded_vegetation` (todo el año) |
| `urban_persistent` | persistente | `built` |
| `wetland_pluvial` | pluvial | `flooded_vegetation` (solo en la estación húmeda) |
| `open_pluvial` | pluvial | `grass`, `bare` |
| `crop_pluvial` | pluvial | `crops` |

- **Regla para `flooded_vegetation`:** se mira la clase dominante por año. Si la clase está todo el año, `wetland_persistent`; si solo en la estación húmeda, `wetland_pluvial`. Es una regla `[EP]`.
- **Sombra:** `trees` y `shrub_and_scrub` no son hábitat. Entran como sombra en la supervivencia (A3).
- **Preferencia de la hembra:** `species.<especie>.weights` ya da la afinidad por tipo.

### A3. Pozas: área, número y sorteo

**Área de poza por tipo** (`[EP]`, para empezar):

| Tipo | Área |
|---|---|
| `surface_persistent` | 60 m² |
| `wetland_persistent` | 40 m² |
| `urban_persistent` | 2 m² |
| `wetland_pluvial` | 20 m² |
| `open_pluvial` | 6 m² |
| `crop_pluvial` | 4 m² |

**Número de pozas por subcelda:** binomial negativa con media

> μ(subcelda) = Σ_tipo p_tipo × n_base × f_lluvia(z)

- `p_tipo`: probabilidad del tipo en la subcelda, de Dynamic World.
- `n_base` = 1 (`[EP]`): una poza por subcelda totalmente ocupada por el tipo.
- `f_lluvia(z)` = 0,57 + 0,43 × z. `z` es el estado pluvial del motor (`pluvial`). El rango sale del cociente de Ghana (243 hábitats de 383 en húmeda, frente a 140 en seca; ver A16). Es `[EP]`.
- **Sorteo (decidido):** los sitios se sortean una vez al inicio, con la media de la estación húmeda y la semilla de la subcelda. Cada día, la lluvia decide cuáles tienen agua. No se crean ni destruyen sitios.
- **Posición:** uniforme dentro de la subcelda, con la semilla de la subcelda.
- **Semillas:** una base por corrida (bloque `rng` del motor). La de cada subcelda sale de la base y de su índice de posición en coordenadas proyectadas (UTM 30N). Ghana cruza a la zona 31N, así que el índice debe usar una proyección única o un índice geográfico (ver A16).

### A4. Cuenta de agua por poza

Cada poza tiene su propio nivel, actualizado cada día:

> nivel(t) = min(nivel(t−1) + lluvia(t) − evaporación − filtración, depth_max_mm)
> rebose(t) = si nivel(t−1) + lluvia(t) − evaporación − filtración > depth_max_mm

- **`depth_max_mm` (decidido):** log-uniforme entre 10 y 300 mm, para los tipos pluviales. Un valor por subcelda, sorteado al inicio. Sin fuente. Los tipos persistentes no tienen tope.
- **Evaporación y filtración:** `[EP]`. El plan M14 (retirado del código) usaba 0,07 mm por °C y día, de climatología FAO. Sirve de referencia, marcada como tal.
- **Por qué por poza:** dos pozas de la misma celda tienen profundidades distintas. Con una sola cuenta por celda, esa diferencia se pierde.
- **Memoria:** el nivel no se guarda en disco. Se calcula en memoria por AOI.

### A5. Pérdida por rebose (opción B, decidida)

- **El rebose es un evento.** Cuando el nivel supera `depth_max_mm`, la poza rebosa ese día.
- **La pérdida de larvas es la tasa de Paaijmans por fase:** L1 11,4 %, L4 3,4 %. No depende del volumen que rebosa.
- **Sin tope.** Los persistentes no rebosan.
- **Huevos y pupas:** huevos como parámetro de sensibilidad. Pupas sin pérdida (no hay cifra para *Anopheles*).
- **L2–L3:** interpolados entre L1 y L4 (`[EP]`).
- **Adultos:** no se aplica rebose.
- **Suposición:** Paaijmans mide pérdidas por noche con lluvia. Usarlas por evento de rebose es una suposición marcada `[EP]`.

### A6. Competencia larvaria por poza (Beverton-Holt)

- **Forma:** Beverton-Holt, tomada del contrato de capacidad del plan vigente:

> p = s0 × K / (K + α × N)

donde `K` = `larva_capacity_per_m2[especie]` × área de la poza, `N` = larvas de la poza y `p` = supervivencia.

- **Parámetros:** `s0` = 0,95 y `α` = 0,05 son `[EP]`. Sin calibración por ahora: el único dato de calibración (Muriu) se retiró.
- **Capacidad (decidida):** `larva_capacity_per_m2` por especie. `gambiae_ss`: 1 300 larvas/m² (excepción marcada, A3 del registro). Las otras tres especies: mismo valor `[EP]`, con comentario en el YAML que dice que no hay cifra por área.
- **Unidad:** larvas por m² de agua. Sustituye a `k_ref` (individuos por km² y día), que se retira. Es un cambio de contrato (ver staging).
- **Escala:** una subcelda de 100 m² con la densidad de campo tendría 130 000 larvas. Eso no se ha comprobado y es la razón de que el prior se marque `[EP]`.
- **Efecto robusto:** desarrollo y tamaño adulto (Gimnig 2002). La supervivencia depende del contexto.

### A7. Supervivencia por cobertura (G-b)

> g = factor[tipo] × (1 − sombra_sens[especie] × p_trees)

- `factor[tipo]` en `habitat_types`: `[EP]` por tipo.
- `sombra_sens[especie]` en cada bloque de especie: `[EP]`.
- **Aproximación:** la sombra se aproxima por tipo de terreno mientras no haya datos por especie.
- **La cobertura entra en la supervivencia, no en la capacidad.**
- **La temperatura no entra en la capacidad.** Ya entra en el desarrollo larvario (Bayoh & Lindsay 2003).

### A8. Búsqueda de la hembra

- **Movimiento:** la hembra se mueve de forma más o menos aleatoria hasta percibir una poza con agua. No se le impone un destino.
- **Percepción:** una poza se percibe si su atracción supera el umbral. Atracción = `potencial del tipo × exp(−d/50 m)`, con umbral 0,3. El mecanismo viene de Okal 2013; el valor de 50 m está marcado como prior de ingeniería en el YAML. Con potencial 1, el alcance es unos 60 m.
- **Candidatas:** solo pozas con agua ese día.
- **Cuándo:** en cada micropaso de movimiento, igual que la cascada de percepción del plan vigente.
- **Índice (decidido):** rejilla de bins de 60 m, reconstruida cada día con las pozas que tienen agua.
  - Accra: unos 25 millones de pozas con agua en húmeda y 14 millones en seca.
  - Memoria del índice: 11 MB. Consulta: unos 6 µs. Reconstrucción diaria: unos 10 s.
  - Una rejilla de 10 m ocupa 410 MB y no es más rápida; se descarta.
- **Número de hembras:** no está fijado. Depende del AOI y de cuándo se estabilice la población (A16).

### A9. Ingest en Rust y Parquet

- El ingest responde a peticiones del ABM. La respuesta se escribe en **Parquet**.
- **Reparto Python/Rust (decidido):**
  - **Python:** orquesta la descarga, guarda el manifiesto y hace las exportaciones de Google Earth Engine (la API de GEE es de Python).
  - **Rust:** descarga multihilo (la de Python es monohilo y lenta), una **librería común de soporte** que centraliza el código repetido de la descarga (reintentos, rutas, cabeceras, CRS), las transformaciones del ingest y el servicio de consulta por AOI.
- **Primera pieza de Rust:** capa estática (nibble) y consulta por AOI.
- **El ingest es dueño del contrato Parquet.** El contrato se define antes de cualquier cambio de salidas (ver staging).
- **Riesgos:** tres lenguajes (Python, C++ y Rust). Hay que decidir la biblioteca de Parquet del ABM en C++ (Arrow C++).

### A10. Capa estática por subcelda

- Clase dominante por subcelda, en nibble (4 bits): unos 2,1 GB para la bbox de Ghana y 17 MB para Accra. En disco, con memory-mapping.
- Probabilidades por clase: se calculan de Dynamic World al vuelo. No se guardan para todo el país.
- Máscara de tierra: excluye mar y países vecinos.

### A11. Lluvia: CHIRPS a 5 km (decidido)

- Dato de origen: CHIRPS v2.0 diario, 0,05° (unos 5,5 km).
- El fichero del repo está reproyectado a una rejilla de ~1 km, pero la información real es de 5 km.
- Se usa esa escala: el valor de cada píxel de 5 km se aplica a toda su subrejilla.
- Entra en el refactor de Rust.

### A12. Topografía

- **No hay DEM** en este plan. Ni guardado, ni preprocesado.
- La profundidad máxima es el sorteo de A4.
- Distancia a cauces: fuera.

### A13. Salidas

- **Series:** por unidad administrativa de geoBoundaries, elegida de forma dinámica según el AOI:
  1. Fracción de área del AOI en cada unidad del nivel actual.
  2. Si una sola unidad cubre al menos el 70 % del AOI, bajar al nivel siguiente (más fino).
  3. Repetir hasta el nivel más fino disponible. Para Ghana, ADM2.
  4. Si ningún nivel da varias unidades, usar el AOI completo.
- **Mapas:** por subcelda, en fechas elegidas.
- **Licencias:** ADM0 dominio público; ADM1 CC BY-SA 2.0 (revisar share-alike); ADM2 CC BY 4.0 (citar).

### A14. Memoria y disco

| Concepto | Ghana (bbox, ~427 000 km²) | Accra (3 416 km²) |
|---|---|---|
| Clase dominante, nibble (4 bits), en disco | ~2,1 GB | 17 MB |
| Nibble, instantánea mensual | ~25 GB al año | ~200 MB al año |
| Campo float32 por subcelda | ~17 GB | 137 MB |
| Nivel de agua en memoria (u8 o f16) | — | 34 a 68 MB |
| Índice de búsqueda (60 m) | — | 11 MB |

- Lo estático va a disco. Lo dinámico se calcula en memoria por AOI, no se guarda.
- Ghana entero no cabe en memoria de una vez: las corridas se hacen por AOI.

### A15. AOI como bbox

- El AOI es una bbox. La clase `AOI` ya la usa (`mal-commonlib/src/mal_commonlib/aoi.py`).
- Ghana: `bbox: [-3.5, 4.5, 1.5, 11.5]`, unos 427 000 km². AOI reducido: `accra-coastal-test`, `[-0.45, 5.50, 0.10, 6.00]`, 3 416 celdas de 1 km.
- Máscara de tierra para excluir mar y vecinos.

### A16. Dependencias y decisiones de implementación

- **Dynamic World a 10 m (decidido):** Python exporta las teselas desde Google Earth Engine una vez, a disco. Rust las lee. Hay que escribir el exportador nuevo, porque el actual pide 100 m y agrega a 1 km.
- **Unidad de la capacidad (decidida):** `larva_capacity_per_m2` por especie, en larvas por m². Sustituye a `k_ref`. Cambio de contrato.
- **Número de hembras (decidido):** depende del AOI. La población humana de cada AOI la da el servicio oficial vigente (WorldPop), no este plan. Referencias para dimensionar: prueba de Accra de 30 días con 10⁵ hembras; producción de Accra con 8·10⁵; prueba del país con 10⁶; producción del país con 10⁸ y factor de escala si se simulan individuos. Con la rejilla de 60 m, un núcleo aguanta unas 5 600 hembras en húmeda y 13 800 en seca, con un año simulado en 24 h.
- **Limitación conocida (revisión posterior):** el modelo no mantiene la población entre estaciones. En una corrida de 365 días en Accra, los adultos pasan de 113 a 4. Afecta a cualquier número de hembras que se simule, y se revisará después de cerrar este brief.
- **Estimación de origen:** el número de hembras sale de un informe de estimación (capacidad del motor, `k_ref`). Es un techo teórico, no una observación. El contraste de campo de Costantini (1996) da entre 100 y 1 000 veces más en una aldea, si su área es de 1 a 10 km²; hay que confirmarla.
- **Proyección:** Ghana cruza la zona UTM 30N y 31N. El índice de semilla no debe depender de una sola zona.
- **Dato de lluvia 2024:** el repo solo tiene un año de CHIRPS. Para corridas plurianuales hay que descargar más.

---

## Goals vs. Non-Goals

**Objetivos**
- Subcelda de 10 m como unidad de criadero y de decisión.
- Pozas por subcelda, con número ligado a la lluvia, sorteadas una vez por corrida.
- Cuenta de agua por poza, con rebose por evento.
- Capacidad por poza en larvas por m², por especie.
- Supervivencia por tipo de hábitat y sombra por especie.
- Competencia Beverton-Holt por poza.
- Búsqueda de la hembra con rejilla de 60 m.
- Estado dinámico por AOI, con ingest en Rust y Parquet.
- Descarga multihilo en Rust con librería común.
- Salidas por unidades administrativas dinámicas.

**No objetivos**
- DEM, distancia a cauces, red hidrográfica.
- Competencia urbana específica.
- Washout de adultos.
- Arrastre de huevos con cifra.
- Temperatura en la capacidad.
- *Aedes* y *Culex*.

---

## Alternativas descartadas

- **Celda de 1 km con índice interno:** no separa pozas con agua distinta dentro de una celda.
- **Subcelda de 10 m² con remuestreo:** multiplica la memoria por 10 sin aportar información.
- **Balance de agua por celda (O4a con balance compartido):** dos pozas de una misma celda no pueden tener niveles distintos.
- **Índice de búsqueda de 10 m:** 410 MB y no es más rápido que el de 60 m.
- **Probabilidades por clase guardadas para todo el país:** unos 21 GB.
- **Estado dinámico guardado:** se calcula por AOI.
- **Umbral de lluvia para el washout:** sustituido por el balance con rebose por evento.
- **Tope de 0,6 a la fracción de rebose:** retirado. El rebose es un evento con tasa fija.
- **Distancia a cauces en la elección:** rompe G10.
- **DEM, guardado o preprocesado:** retirado.
- **Temperatura en la capacidad:** duplica el desarrollo.
- **Cobertura en la capacidad:** los efectos publicados son de supervivencia.
- **Capacidad única (K-a) o por tipo sin especie (K-c):** pierden la diferencia entre especies.
- **Log-lineal en lugar de Beverton-Holt:** no aporta forma nueva.
- **Muriu para calibrar:** retirado.
- **YAML de evidencia nuevo:** las constantes van en `model_constants.yaml`.
- **Polígono como AOI:** la bbox ya existe en el código.
- **Registros de *Aedes* y *Culex*:** no sostienen ninguna dinámica del modelo.
- **Descarga totalmente en Python:** lenta y con código repetido.

---

## Decisiones

| # | Decisión |
|---|---|
| Resolución | Subcelda de 10 m de lado (100 m²). |
| Pozas | Áreas por tipo (A3), número con factor de lluvia (A3), sorteo una vez por corrida con la media húmeda. |
| Agua | Cuenta por poza. Rebose por evento con tasa de Paaijmans por fase. |
| Profundidad | Log-uniforme 10–300 mm, pluviales, por subcelda, sin fuente. |
| Capacidad | `larva_capacity_per_m2` por especie, en larvas/m². Retira `k_ref`. |
| Competencia | Beverton-Holt por poza. `s0` y `α` en `[EP]`, sin calibración. |
| Supervivencia | Factor por tipo y sombra por especie. |
| Búsqueda | Rejilla de 60 m, reconstruida cada día. Percepción por atracción con umbral 0,3. |
| Lluvia | CHIRPS a 5 km, aplicada a toda la subrejilla. |
| Dynamic World 10 m | Python exporta de Earth Engine; Rust lee. |
| Rust | Descarga multihilo, librería común, ingest con Parquet. |
| Salidas | Series por unidad administrativa de geoBoundaries; mapas por subcelda. |
| AOI | Bbox con máscara de tierra. |
| Evidencia | Constantes en `model_constants.yaml`. Sin YAML nuevo. |
| Gimnig | Excepción marcada: dato no publicado. |
| Muriu | Retirado. |
| Contrato | Cambio de contrato: bump de `version`. |

---

## Staging

1. **Contrato primero:** bump de `version` y esquema de Parquet, con versión y reglas de error. Sin esto, las corridas antiguas no son comparables.
2. **Política de evidencia en `model_constants.yaml`:** quitar cifras no verificadas, marcar `[EP]` y comentar la fuente que falta.
3. **Dynamic World a 10 m:** exportador en Python, lectura en Rust.
4. **Capa estática (nibble)** y consulta por AOI en Rust. Primera pieza.
5. **Índice de búsqueda de 60 m.**
6. **Cuenta de agua por poza**, con rebose por evento.
7. **Capacidad por poza y Beverton-Holt.**
8. **Búsqueda de la hembra** y reemplazo del paso 9 del plan vigente.
9. **Reemplazo del paso 7** y coherencia con el paso 8.
10. **Salidas** (A13) y recalibración de scorers (paso 11 del plan vigente).
11. **Revisión Goldfish del plan** antes de implementar.

---

## Notas de trazabilidad

- Dynamic World: página oficial de Google Earth Engine (2026-11-20). Bandas a 10 m.
- geoBoundaries: página de la API para Ghana (2026-11-20).
- Lluvia: `ghana_rainfall_daily_2024_2024_daily.nc`, origen CHIRPS 0,05°, con manifiesto `chirps_rainfall_daily`.
- Motor actual: `mal-core/config/model_constants.yaml` y `mal-core/src/mal_core/abm/include/mal_abm_fast/`.
- Búsqueda: `mal-core/src/mal_core/abm/src/oviposition_seeking.cpp`. Atracción = potencial × exp(−d/50 m), umbral `min_attraction` = 0,3.
- AOI: `mal-commonlib/src/mal_commonlib/aoi.py` y `aois.yaml`.
- Verificación de fuentes: `evidencia.yaml` y `corroboracion.md` en el scratchpad de la sesión (fuera del repo). Origen en `.cache/`.
- Coste de búsqueda e índice: subagente, medido con numpy, una pasada, ruido ±30 %.
- Número de hembras: estimación en curso.
