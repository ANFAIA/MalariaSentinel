# Charcas individuales, duración por área y competencia calibrada

*   **Author:** david-fm
*   **Status:** Plan redactado; revisado con los revisores EGM el 2026-11-28 y reescrito después con las decisiones del autor (sin segunda revisión); pendiente de ejecución
*   **Date:** 2026-11-28
*   **Base:** rama `sim/individualization-movement` (`5b2a4a2`); este plan vive en la rama `sim/charcas-individuales`.
*   **Origen:** fusión de dos implementaciones del problema de las charcas (`sim/criaderos-clases` y `worktree-criaderos-escalas-deteccion`, referencias históricas, no dependencias), un plan de charcas individuales, cinco fichas de literatura y los artículos leídos en texto completo que figuran en References. Este plan es autocontenido: las Premisas que cita están resumidas en el Apéndice A.

--------------------------------------------------------------------------------

*Tiers de las magnitudes* (heredados de `individualization-and-movement.md`, con uno añadido): `[M]` medido en esta plataforma; `[P]` publicado, usado en su contexto, con referencia; `[A]` ajustado por este plan a datos publicados; `[EP]` estimación propia sin respaldo directo, que no se "mejora" sin dato. Un número sin tier no entra. Un valor `[P]` o `[A]` transferido a otro contexto (de una maceta a una charca, de Kenia a Ghana) lleva además una fila `[EP]` de transferencia en la sección 11 del Technical Plan.

## Overview

MalariaSentinel simula la transmisión de malaria en Ghana y en áreas concretas del país (AOI). El ABM (`mal_abm_fast`, C++) simula mosquitos *Anopheles* que nacen en agua, se alimentan de personas y ponen huevos.

Este plan sustituye el modelo de agua por celda de 1 km² por **charcas individuales**. Cada charca tiene una posición en metros locales, un tipo de terreno, un área, un umbral de humedad `ξ` (que sale de su área) que decide cuándo tiene agua, y una cohorte acuática propia. La lluvia de la celda y el tamaño de la charca fijan cuánto dura cada una. La hembra grávida elige una charca de forma estocástica entre las que tiene a menos de 70 m y se compromete con un vuelo hacia ella. Las larvas de una charca compiten según su densidad por área, con parámetros ajustados a Muriu et al. 2013. La pérdida de larvas por lluvia se ajusta a Paaijmans et al. 2007 con un algoritmo reproducible. La lluvia se lee de CHIRPS v3.0. La salinidad conserva el comportamiento actual (filtro duro de atracción y factor de supervivencia larvaria de la fila por defecto); el diseño por especie queda en `m7-3-multi-species.md`. El plan está escrito para ejecutarse en paralelo por varios agentes, con archivos de propiedad exclusiva (sección Detailed Implementation).

### Estado actual del agua en el ABM

Además de la rejilla de celdas, el ABM mantiene una capa de **parches** de hábitat. El ingest escribe un GeoPackage de puntos candidatos (`<aoi>_habitat_patches.gpkg`) y `HabitatEngine` lo carga con un `patch_id`, la fila y la columna de su celda y un potencial. Cada día el coordinador produce un `PatchState` por parche con su lluvia, su temperatura, su disponibilidad `S`, su racha de días secos y su capacidad `k_habitat`. Cada mosquito guarda un `patch_id` y `update_patch_id` lo reasigna al parche activo más cercano dentro de `dispersal.snap_radius_m`. El banco de cohortes agrega por `(patch_id, stage, instar)` y aplica la Beverton-Holt por parche, con capacidad `k_ref` por km² y un umbral de lluvia de 40 mm para el lavado. La hembra elige sitio con una atracción `potencial × e^(−d/50 m)`, un radio configurado de 2 000 m y un umbral de aceptación de 0,3. La humedad `z` de cada celda depende solo de la lluvia (`ρ = 2,5 mm`, `τ = 5 d`). Este plan sustituye toda esa capa por un registro de charcas: no queda ningún "parche".

### Relación con los planes vigentes

| Plan o rama | Qué cambia este plan |
|---|---|
| `individualization-and-movement.md`, Pasos 7, 9 y 11 y §9 | **Sustituye** el registro acuático por celda (D4 = b), la clave `(cell_id, mother_id)` que ese plan preveía, la agregación de Beverton-Holt por celda, la elección de sitio por señal y el multi-sitio, y la recalibración de contratos. Mantiene el resto: personas individuales, cascada de movimiento, coordenadas en metros locales, tiers y regla de versionado. |
| `criaderos-subcelda-10m.md` (revisión 2) | **Lo sustituye.** Conserva la idea de charca con posición propia y el índice espacial. Retira el balance de agua en mm, `depth_max`, la binomial negativa, la clase dominante de 10 m y el índice reconstruido cada día. |
| `descarga-http-y-runner.md` | Sin cambio. La descarga de CHIRPS v3.0 usa el mismo registro de descargas. |
| `sim/criaderos-clases` y `worktree-criaderos-escalas-deteccion` | Aportan resultados medidos y piezas reutilizables (la corrección de las fracciones con `reduceResolution`; el registro de pozas, el índice espacial y sus pruebas). Se portan archivo a archivo; no se fusionan las ramas. |

## The Problem

1.  **La charca no es una unidad del modelo.** Una celda de 1 km² tiene un solo nivel de agua y una sola capacidad. La literatura mide la elección de sitio, la competencia y la persistencia a escala de metros. Dos charcas de la misma celda son idénticas para el modelo.
2.  **La búsqueda de criadero no tiene alcance demostrado.** El modelo configura un radio de 2 000 m. Con la escala de 50 m, una charca a 400 m pesa `e^(−8) ≈ 3·10⁻⁴` frente al 0,3 de la opción "ninguna", unas 1 000 veces menos: el alcance efectivo es de decenas de metros y los 2 000 m no actúan. La revisión hecha para este plan (noviembre de 2026) no encontró ningún radio medido de detección de una charca por una grávida; las atracciones medidas en *Anopheles* son de metros para agua (15–20 cm con vapor, "varios metros" con infusión, ≈9,5 m en semi-campo) y de 30 m (campo) a 70 m (túnel de semi-campo) para olor de huésped (Lorenz 2013). El vuelo máximo medido tras emerger es 661 m `[P]`. Con celdas de 1 km, la hembra solo ve su propia celda. Anular la búsqueda (`min_attraction` de 0,3 a 0,01) no cambió nada en el AOI de prueba `[M]`.
3.  **La capacidad no tiene unidad física y la abundancia no tiene ancla.** `k_ref = 50` hunde la población (en el AOI de prueba de Accra, 0 adultos antes del día 90) `[M]`. Con una densidad física de larvas por m², la capacidad deja de limitar (`N/K ≈ 4·10⁻⁴`) y el pico de adultos depende de un parámetro de fracción de agua que lo mueve de 10² a 10⁶ `[M]`.
4.  **La pérdida de larvas por lluvia usa un umbral de 40 mm sin fuente.** El único estudio que mide esta pérdida (Paaijmans 2007) cubre de 0,2 a 39,8 mm por noche y solo da medias y correlaciones. El umbral de 40 mm queda fuera de su rango.
5.  **La duración de las charcas no depende de su tamaño ni se calibra.** `z` depende solo de la lluvia, con una memoria de 5 d, y todas las charcas de una celda reaccionan igual. Los estudios de campo dan duraciones de 16 a 64 d (Himeidan 2009, McCann 2014) y 61,8 ± 10,5 d (media ± error estándar) con agua por charca y año (Minakawa 2005); en Minakawa la estabilidad crece con el tamaño (función potencia, r² = 0,91) `[P]`. El modelo da unos 5 d tras un pulso de 10 mm.
6.  **La fuente de lluvia se retira.** El README del diario de CHIRPS v3.0 dice que v2.0 se retira y que su último mes de operación será diciembre de 2026 (la página de aterrizaje dice que continúa hasta 2026). CHIRPS v3.0 (publicado el 2025-01-01, 0,05°, CC BY 4.0) aplica una corrección de captura de pluviómetro que, según su README, lo hace más húmedo que v2.0; el efecto sobre lo calibrado con v2.0 no se ha cuantificado.
7.  **La salinidad y la desecación no tienen efecto sobre las larvas con base científica.** Este plan conserva el comportamiento actual de la salinidad (filtro duro de atracción y factor de supervivencia larvaria con la fila por defecto); la salinidad por especie se diseña en `m7-3-multi-species.md`. La desecación mata solo huevos y larvas L1–L2, y deja L3–L4 y pupas congeladas sin límite de tiempo, sin evidencia de que sobrevivan así.

## Goals

*   **G1. Charca individual con posición.** Cada charca tiene identificador, posición en metros locales, tipo de terreno, área y umbral `ξ`. Las charcas se generan por **bloques de 100 m** (una retícula geográfica fija, independiente de la bbox): el número de charcas de tipo `g` en el bloque `b` es `Poisson(N_0·a_b·f_b,g)` con `f_b,g` la fracción medida del bloque en cada tipo de terreno (Dynamic World a 10 m) y la misma densidad por área para todos los tipos. No hay pesos de cobertura sin dato (urbano, agrícola, regadío). Las masas de agua y de humedal se representan con **una charca permanente por bloque de 100 m con agua**.
*   **G2. La duración de una charca emerge de la lluvia y de su tamaño.** Cada celda tiene una humedad `z` (de 0 a 1) que sube con la lluvia diaria y se descarga con memoria exponencial los días secos (`ρ` y `τ`). El umbral `ξ_j` de cada charca se sortea a partir de su área con una correlación `ρ_c = 0,9` fija `[EP]` y un residuo aleatorio `ε_j` (sección 3). Tiene agua mientras `z ≥ ξ_j`. El caso de uso E24 calibra `ρ` y `τ` con `ρ_c` fijo contra Minakawa 2005; calibrar `ρ_c` con Minakawa es un paso posterior opcional.
*   **G3. Competencia por charca, por área.**
    *   El área se sortea de una lognormal truncada (sección 3).
    *   La capacidad es `K = κ·A` con `κ = 1 605` larvas/m² `[A]`.
    *   La supervivencia del lote hasta pupa es una Beverton-Holt de toda la fase: `p = s0·K/(K + N)` con `s0 = 0,532` `[A]` y `N` la densidad inicial del lote. Con los tres puntos de Muriu (32 / 128 / 512 larvas por maceta de 0,096 m²) el ajuste de dos parámetros da 0,44 / 0,29 / 0,12 frente a 0,43 / 0,32 / 0,09 observados (SSE 0,0021; el punto de 512 se sobrestima 0,033). E20 debe reproducir esa curva ajustada y reportar la desviación respecto de lo observado.
*   **G4. Pérdida por lluvia ajustada a Paaijmans 2007.** La pérdida de larvas es una función de la cantidad diaria de lluvia con parámetros que salen de un algoritmo versionado sobre los datos del paper.
*   **G5. Elección estocástica de charca con radio de percepción de ≤70 m.** La hembra grávida elige entre las charcas con agua a menos de `R = 70 m` con un peso `A_j = (w_tipo/w_max)·e^(−d/s)` y una opción "ninguna" de peso `A_0 = 0,3`, relativo a la mejor charca a distancia 0. `s = R/ln(1/edge_weight)` con `edge_weight = 0,3`. Una charca con salinidad por encima del tope de la especie tiene peso 0. Más allá de 70 m, la hembra vuela al azar hasta que una charca entra en su radio o hasta el tiempo de expiración de 7 días. Al elegir queda comprometida y llega **ese mismo día**; si la charca no tiene agua, pierde el lote.
*   **G6. Cohortes por charca y día de llegada.** La clave es `(charca, día de llegada, etapa, instar)`. Los huevos de días distintos nunca se mezclan. El adulto emerge en la posición de la charca. Todo el lote de una hembra va a una sola charca.
*   **G7. Abundancia con ancla y con análisis.** `N_0` sale de Minakawa 2005. Antes de ejecutar el motor se corre un análisis de equilibrio que dice qué regula la población; la decisión sobre el ancla de abundancia se toma con su resultado.
*   **G8. Datos de entrada.** CHIRPS v3.0 se lee directamente. Las 9 clases de Dynamic World se agregan a bloques de 100 m con todos los píxeles de 10 m.
*   **G9. Sin diferencias entre subespecies en el comportamiento.** Un comportamiento general (fila `neutral` de pesos; velocidad y salinidad de la fila `default_species`).
*   **G10. Reproducibilidad.** Dos corridas con la misma semilla dan salidas idénticas; la semilla de cada charca depende de su bloque geográfico y no de la bbox.
*   **G11. Cada `[EP]` tiene un plan.** Todo supuesto sin dato tiene una fila en la sección 11 del Technical Plan.
*   **G12. Ejecutable en paralelo por varios agentes.** La implementación se divide en paquetes de trabajo con archivos de propiedad exclusiva, contratos congelados al principio y un integrador único para los archivos compartidos.
*   **G13. Salinidad: base conservada.** La charca hereda la salinidad de su celda. Se conservan el filtro duro de atracción (`salinity_hi_tol_ppt` de la fila `default_species`) y el factor de supervivencia larvaria actual (`salinity_suitability`). La tolerancia por especie, la oviposición graduada, la eclosión y el desarrollo se diseñan en `m7-3-multi-species.md`.
*   **G14. Desecación en todas las etapas.** Una charca sin agua mata las etapas acuáticas en días o semanas, con parámetros de literatura o `[EP]` declarados; ninguna etapa queda congelada sin límite.

## Non-Goals

*   **Señal de larvas conespecíficas en la elección** (Mwingira 2020, Schoelitsz 2020, Munga 2006, Sumba 2008). Mejora futura documentada. Sus umbrales equivalen a `N/K ≈ 3` y `≈16` con la capacidad de este plan y no hay curva dosis-respuesta.
*   **Reparto del lote entre varias charcas** (Odero 2019: ~50 %; Herrera-Varela 2014: ~18 %). Esta versión pone todo el lote en una charca; sobrerrepresenta la competencia entre hermanos.
*   **Humedad del suelo y nivel freático** (ERA5-Land, `S_sup`, `u`, `S_c`, `w`, `λ_h`, percentiles de normalización). Eliminados del plan, no aplazados (sección 12).
*   **`ξ_lo` (desplazamiento del umbral).** No se usa ni se calibra.
*   **Estocasticidad del secado dentro de una charca** (riesgo diario de secarse o ruido por evento sobre `ξ_j`). Un umbral fijo por charca; se declara como limitación.
*   **Pesos de cobertura sobre la oferta de charcas** (urbano `β_urb`, calles selladas `κ_B`, agrícola `c_agr`, regadío `c_irr`). Sin dato: la Premisa 5c y 5d (Apéndice A) no los sostienen. Ciudad, cultivo y terreno abierto heredan la misma densidad `N_0`, medida en terreno abierto.
*   **Profundidad, balance de agua en mm, evaporación y `depth_max`.** La humedad es un estado adimensional.
*   **Intensidad máxima de lluvia y memoria de lluvia acumulada.** CHIRPS no tiene datos sub-diarios, y la intensidad máxima del paper correlaciona 0,95 con la cantidad.
*   **Diferencias entre subespecies en el comportamiento**, y la señal feromonal adulto-adulto en *Anopheles* (sin evidencia).
*   **Resolución de 100 m del forzamiento por celda** (la lluvia sigue a 1 km) y simulación de todo Ghana en una corrida. El trabajo es por AOI.
*   **DEM, TWI, red hidrográfica y distancia a cauces.**
*   **Competencia entre especies dentro de una charca** (`m7-3-multi-species.md`).
*   **Reentrenar el surrogate.** Queda en manos del Paso 11 del plan base y se hace tras esta ejecución, porque los campos de adultos cambian.
*   **Del plan base se sustituye** lo que prevé §9 (registro por celda, clave `(cell_id, mother_id)`, Beverton-Holt por celda, sesgo conspecífico, multi-sitio) y lo que hay hoy en el código (parches, clave `(patch_id, stage, instar)`). **Se mantiene** que los inmaduros no son individuos, que la posición es continua en metros y que el adulto emerge donde puso la madre.

## Open Questions

*   **Duración larval.** El ODD da 17,8 d de fase larval a 25 °C (4 instares de 4,4 d; huevo ≈1,1 d y pupa ≈1 d, ≈20 d de huevo a adulto) y Muriu observa 5–9 d hasta pupa. La competencia de este plan no depende de esa duración (se aplica a toda la fase), pero la duración afecta a cuánto están las larvas expuestas a lluvia, desecación y salinidad. Falta revisar la curva contra Bayoh y Lindsay 2003.
*   **`ρ_c`.** Fijo en 0,9 `[EP]`. Minakawa da una correlación de Mantel parcial de 0,901 entre tamaño y estabilidad y un r² de 0,91 en una función potencia (≈0,95): son estadísticos distintos de la correlación gaussiana que define `ρ_c` (para 0,9, Spearman 0,89), miden volumen y no área, y son 32 charcas de un pueblo. Si el paso opcional de E24 no puede calibrarlo, durante la ejecución se lanza un agente de búsqueda de la mejor cifra estimada, que la deja como `[EP]` citando los estudios y la Premisa 4 de la que sale.
*   **Alcanzar el 0,17 con `ρ` y `τ`.** Con `ξ` uniforme, la fracción de charcas con agua es la media anual de `z`. Con lluvia sintética de ≈1 769 mm al año (media de Mbita según Eneh 2019; distribución inventada) y `ρ = 2,5 mm`, `τ = 5 d` sale ≈0,49, unas 3 veces el 0,17. E24 busca `ρ` y `τ` dentro de `ρ ∈ [1; 100] mm` y `τ ∈ [0,5; 10] d`; si el ajuste no entra en el intervalo 0,11–0,22, se reporta el residuo y la decisión pasa al autor. No hay ningún otro parámetro de reserva.
*   **Qué regula la población.** El análisis de equilibrio (F0) debe responder si la capacidad por área acota la abundancia (estimación inicial: no; ver sección 11, fila 17). La decisión sobre el ancla se registra antes de la ola de motor.
*   **CHIRPS v3.0.** Falta confirmar los nombres de fichero de `daily/` y el sabor (`rnl` desde 1981 o `sat` desde 1998). La serie de Mbita (1999–2000) obliga a `rnl`.
*   **Salinidad por especie.** Diferida a `m7-3-multi-species.md` (estudio de la salinidad en *Anopheles*: tolerancias por especie, oviposición graduada, eclosión y desarrollo). Aquí solo se conserva el comportamiento actual.
*   **Referencia adicional de persistencia en Ghana.** Forson et al. 2023 (59 hábitats, estabilidad estacional) queda como contraste de E24, no como objetivo: sus hábitats son sobre todo pozos y estanques con agua subterránea.
*   **Decisiones sujetas a revisión.** `N_0` de terreno abierto aplicado a todos los tipos; un sorteo de elección por día y hembra; posición uniforme dentro del bloque de 100 m; área de la charca de agua permanente igual a la fracción del bloque.

## Critical User Journeys (CUJs)

### CUJ 1: una charca de lluvia se llena, dura y se seca

*   **Given**: una celda de terreno abierto con charcas generadas al arrancar, cada una con su `ξ_j`; `z` de la celda cerca de 0 tras varios días secos.
*   **When**: caen 10 mm de lluvia el día 1 y no vuelve a llover.
*   **Then**: `z` sube a ≈0,98 y las charcas con `ξ_j ≤ 0,98` tienen agua; cada una se seca el día en que `z` baja de su `ξ_j` (`τ·ln(z₀/ξ_j)` días sin más lluvia); las de `ξ_j` bajo, que son en promedio las de más área, duran más. Una charca que se seca no pierde su `ξ_j` y vuelve a llenarse con la lluvia siguiente.

### CUJ 2: una hembra grávida pone en una charca cercana

*   **Given**: una hembra grávida en búsqueda de sitio, con una charca abierta con agua a 20 m, una urbana con agua a 60 m y una abierta seca a 30 m.
*   **When**: llega la fase en que busca sitio.
*   **Then**: sortea entre las dos charcas con agua y la opción "ninguna" con pesos `A_abierta = 1·e^(−20/58,1) = 0,71`, `A_urbana = 0,375·e^(−60/58,1) = 0,13` y `A_0 = 0,3`, es decir probabilidades de 0,62, 0,12 y 0,26 (la seca no entra). Si elige una, vuela, llega ese mismo día y pone el lote entero como subcohorte nueva con su día de llegada. Si sale "ninguna", explora y repite al día siguiente; a los 7 días sin poner abandona el lote.

### CUJ 3: una hembra sin charcas a la vista las encuentra por vuelo aleatorio

*   **Given**: una hembra grávida a más de 70 m de cualquier charca con agua.
*   **When**: pasan los días de búsqueda.
*   **Then**: se mueve con la exploración estocástica extraída de la cascada de movimiento; cuando una charca con agua entra en su radio de 70 m, sortea. Si no encuentra ninguna en 7 días, abandona el lote y vuelve a buscar huésped.

### CUJ 4: una charca recibe lotes de huevos en días distintos y las larvas compiten

*   **Given**: una charca de 3,8 m² (`K = 1 605 × 3,8 ≈ 6 100` larvas) que ya tiene 3 000 larvas vivas.
*   **When**: una hembra pone 120 huevos hoy y otra pone 120 huevos dentro de tres días.
*   **Then**: el lote de hoy tiene `N = 3 000 + 120` y `p = 0,532·6 100/(6 100 + 3 120) = 0,35`; el de dentro de tres días recibe su propio `p` con las larvas vivas de ese día. Si dos lotes llegan el mismo día a la misma charca, comparten un único `N` y un único `p`. Los huevos de días distintos no se fusionan. Cada lote madura según la temperatura y emerge en la posición de la charca.

### CUJ 5: una lluvia fuerte mata larvas en una charca con agua

*   **Given**: una charca con agua con larvas L1 y L4 en subcohortes distintas.
*   **When**: el día de CHIRPS v3.0 trae 25 mm.
*   **Then**: cada subcohorte pierde `Binomial(n, ℓ(25 mm)·r_etapa)`, con `r` = 1 para L1 y 0,27 para L4; huevos y pupas no pierden por lluvia. Los días sin lluvia no hay esta pérdida.

### CUJ 6: una charca se seca con larvas dentro

*   **Given**: una charca sin agua desde hace 3 días con larvas L4 y pupas.
*   **When**: pasa el día 4 y el 5 sin lluvia.
*   **Then**: L3–L4 y pupas mueren con la tasa de desecación tardía (sección 5); si la charca se vuelve a llenar antes, las supervivientes siguen su desarrollo. Ninguna etapa queda congelada sin límite.

### CUJ 7: una charca con salinidad sobre el tope no atrae

*   **Given**: dos charcas con agua, una bajo el tope de la fila por defecto y otra por encima.
*   **When**: una hembra grávida las evalúa y, aparte, una hembra pone huevos en la de salinidad baja.
*   **Then**: la charca sobre el tope tiene peso 0 y no se elige; las larvas de la otra sobreviven con el factor de salinidad actual, igual que antes de este plan.

## Technical Plan (Architecture)

Este apartado fija **contratos**: qué entra, qué sale, qué invariantes se mantienen y qué prueba lo cubre. El pseudocódigo de referencia está en el Apéndice B.

### 0. Principios e invariantes (heredados y cambiados)

Se mantienen de `individualization-and-movement.md`: la posición es continua, en metros locales del AOI; la celda es un índice de salida y de forzamiento; los inmaduros son cohortes, no individuos; el adulto emerge donde puso la madre; ninguna magnitud entra sin tier y las `[EP]` no se "mejoran". **Cambian:** la competencia ya no se agrega por celda (se calcula por charca) y la unidad de oferta de agua pasa de la celda a la charca. El vocabulario "patch" sale del código acuático; "charca" (`pool`) lo sustituye.

### 1. Flujo de datos

```text
 Descarga (registro de descargas)
   ├─ CHIRPS v3.0 diario (0,05°)         ──┐   Ingest: reproyecta lluvia y temperatura a la
   ├─ ERA5 temperatura (ya existe)        ──┤   rejilla del modelo (1 km) como hoy y escribe el
   │                                        │   env NC diario (contrato env_nc sin cambio)
   └─ Dynamic World (10 m, 9 clases)      ──┘   + artefacto NUEVO: fracciones por clase en bloques
                                               de 100 m (retícula geográfica fija)
                                   │
                                   ▼
 ABM en C++ (mal_abm_fast)
   Al arrancar:
     1. lee el env NC y el artefacto de 100 m
     2. genera el registro de charcas por bloque (posición, tipo, área, ξ) con semilla por (bloque, tipo, índice)
     3. construye UNA vez el índice espacial (bins del tamaño del radio de percepción)
   Cada día (orden único en la sección 8):
     z por celda → estado de agua → pérdidas → desarrollo → emergencia → hembras → llegadas → salidas
```

La charca tiene agua si `z[celda] ≥ ξ_j`. Como las posiciones no cambian y el estado de agua sale de comparar el `z` de la celda con `ξ_j`, **no se reconstruye ningún índice cada día**: la consulta filtra por agua al evaluarla.

### 2. Humedad de lluvia de la celda (`z`)

*   **Terminología.** "Humedad" significa solo `z`: un índice de 0 a 1 de cuánta lluvia reciente hay en la celda. **No es humedad del suelo, ni del aire, ni nivel freático** (sección 12).
*   **Recursión (la que ya tiene el motor, `habitat_availability.hpp`):** `z_dry = z_ayer·e^(−Δ/τ)` y `z_hoy = z_dry + (1 − z_dry)·(1 − e^(−R/ρ))`, con `Δ` = 1 d, `R` la lluvia diaria de CHIRPS v3.0 (mm), `ρ = 2,5 mm` (cuánta lluvia llena la humedad: con `R = ρ`, el 63 %) y `τ = 5 d` (memoria seca: pierde el 18 % cada día seco) `[EP]`. E24 recalibra `ρ` y `τ`.
*   Todas las charcas de la celda ven el mismo `z`; lo que las distingue es su umbral `ξ_j`.

### 3. Registro de charcas

**Unidad de generación: el bloque de 100 m.** Una retícula geográfica fija en grados (paso 0,0009° ≈ 100 m), anclada en 0° de longitud y latitud, no en la bbox del AOI. Un bloque `b` tiene índice entero `(ix, iy)`, área `a_b` en km² y, para cada clase de Dynamic World, una fracción `f_b,c` medida con los píxeles de 10 m (contados 0–100). El ingest guarda estos recuentos (sección 7).

**Charcas aleatorias.** Para cada bloque y tipo `g` ∈ {`open`, `crop`, `urban`}: `n_b,g ~ Poisson(N_0·a_b·f_b,g)`, con `f_open = f₂ + f₅ + f₇` (hierba, matorral, suelo desnudo), `f_crop = f₄` y `f_urban = f₆`. Árboles (1) y nieve (8) no generan charcas. `N_0 = 800` sitios por km² de terreno `[P]` (Minakawa 2005: 32 charcas en ≈0,04 km² en un año; terreno abierto desnudo; `[EP]` de transferencia a todos los tipos y a Ghana). Con `a_b ≈ 0,01 km²`, `λ ≤ 8` por tipo y bloque: el Poisson se muestrea por inversión.

**Masas de agua y humedal.** Para cada bloque con `f₀ ≥ 0,01` (clase agua; un píxel de 10 m es 0,01), una charca permanente de tipo `surface`, con área `f₀·a_b` y `ξ = 0`. Lo mismo con `f₃ ≥ 0,01` (vegetación inundada) para el tipo `wetland`. Posición uniforme en el bloque. Un lago de varios km² son cientos de charcas permanentes de ≤ 10⁴ m², con `K` acotado. Los píxeles de mar quedan fuera por la máscara de costa del ingest.

**Cada charca** tiene: `id` (índice en un arreglo plano ordenado por `(iy, ix, tipo, j)`), posición `(x, y)` en metros locales, área `A_j`, umbral `ξ_j` y tipo.

*   **Área** (charcas aleatorias): `ln A_j ~ Normal(μ₀, σ_A)` truncada en `[A_min, A_max]`, con `μ₀ = 1,34` (mediana 3,8 m²), `σ_A = 1,5`, `A_min = 0,02 m²` y `A_max = 100 m²`, igual para todos los tipos (Premisa 4c). `μ₀` y `σ_A` son un ajuste a las proporciones acumuladas de 435 observaciones en el sur de Ghana (74,3 % ≤ 10 m², 98,6 % ≤ 100 m²; Forson et al. 2023) `[A]` con dos restricciones y dos parámetros, sin grado de libertad para validar. `A_min` es la cuenca más pequeña de Paaijmans (Ø 16 cm) y `A_max` el punto desde el que se solapa con el agua persistente `[EP]`. Límites: son visitas, no hábitats distintos (59 hábitats); dominan pozos (214 de 435) y estanques artificiales (145), no charcas de lluvia, así que `μ₀` probablemente está sobreestimado para charcas pluviales; no hay muestreo bajo ~1 m². Media truncada 8,9 m².
*   **Umbral** (charcas aleatorias), en cuatro pasos:
    1.  `q_j = F_A(A_j)`: el percentil del área entre las charcas.
    2.  `Z_A = Φ⁻¹(q_j)` (`Φ` es la normal estándar).
    3.  `ε_j ~ Normal(0,1)`: un número por charca, fijo, independiente del área. **No es una magnitud física** ni la profundidad (que el modelo no tiene): es el residuo que resume lo que hace que dos charcas del mismo tamaño no duren igual y que el modelo no mide (profundidad, suelo, drenaje, sombra, microrelieve, agua subterránea).
    4.  `Y_j = ρ_c·Z_A + √(1 − ρ_c²)·ε_j` y `ξ_j = 1 − Φ(Y_j)`.

    `ρ_c = 0,9` `[EP]` es la correlación entre tamaño y facilidad para tener agua: con 1, `ξ_j = 1 − q_j`; con 0, son independientes; con 0,9, el área explica el 81 % de la variación de `Y_j` y `ε_j` el 19 %. El `√(1 − ρ_c²)` mantiene `Y_j` como campana estándar, así que `ξ_j` es **uniforme en (0,1)**: la fracción de charcas aleatorias con agua cuando la celda está en `z` es `z`, sea cual sea `ρ_c`; `ρ_c` solo decide cuáles tienen agua. Ejemplo con `ρ_c = 1`, `ρ = 2,5 mm`, `τ = 5 d` y 10 mm sobre celda seca (`z₀ = 0,98`) sin más lluvia: 0,5 m² (`ξ = 0,91`) tiene agua 0,4 d; 3,8 m² (`ξ = 0,49`) 3,4 d; 10 m² (`ξ = 0,25`) 6,8 d; 30 m² (`ξ = 0,07`) 13,1 d; 80 m² (`ξ = 0,007`) 25 d. Con `ρ_c = 0,9`, dos charcas de 3,8 m² tienen `ξ` entre ≈0,33 y ≈0,67 a ±1 desviación de `ε_j`: 5,4 d o 1,9 d en el mismo ejemplo.

*   **Semilla y determinismo.** El bloque `(ix, iy)` es un identificador geográfico (no depende de la bbox). La semilla de una charca es `mix64(semilla_de_corrida, ix, iy, tipo, j)`; el número `n` del Poisson sale de `j = 0`. De cada semilla salen, en orden fijo, cuatro uniformes en (0,1) abierto: `x`, `y`, `q` y `ε`.
*   **Memoria `[EP]` (cálculo, sin medir):** ≈1,9·10⁶ charcas aleatorias en Accra (800/km² × 3 400 km² × fracción media de terreno con hábitat ≈0,7) más ≈2·10⁴ de agua permanente, a ≈40 B cada una ≈ 76 MB; el artefacto de 100 m pesa ≈3 MB. Sin medir.
*   **Estado dinámico** solo para charcas con cohortes: racha de días secos y las subcohortes.

### 4. Elección de charca y vuelo comprometido

Una vez al día, al iniciarse la fase de búsqueda de sitio, la hembra grávida sin destino consulta las charcas con agua a menos de `R = 70 m` (`oviposition.perception_radius_m`, `[EP]`; techo por analogía con el olor de huésped a 30–70 m `[P]`; sensibilidad con 30 m). El índice espacial usa bins de tamaño `R` (así los 3×3 bins vecinos cubren cualquier punto a distancia ≤ `R`).

*   **Peso** de la charca `j`: `A_j = (w_tipo(j)/w_max)·e^(−d_j/s)` con `s = R/ln(1/edge_weight)`, `edge_weight = 0,3` `[EP]` (≈58 m para `R` = 70 m, ≈25 m para 30 m). `w_tipo` sale de `species.neutral.weights` (abierto 0,4; urbano 0,15; cultivo 0,05; superficie 0,25; humedal 0,15) y `w_max = 0,4`, de modo que la mejor charca a distancia 0 pesa 1. No entra en la oferta de charcas, solo aquí. Si la salinidad de la charca (la de su celda) es ≥ `salinity_hi_tol_ppt` de la fila `default_species`, `A_j = 0`.
*   **Opción "ninguna":** peso `A_0 = none_weight = 0,3` `[EP]`, en la misma escala (la mejor charca a distancia 0 es 3,3 veces más atractiva que no poner hoy). `P(j) = A_j/(A_0 + Σ_k A_k)`.
*   **Sin charca elegida:** la hembra sigue la exploración estocástica (paseo aleatorio correlacionado extraído de la cascada de movimiento, `exploration_range_m`, `n` pasos por noche con `n = daily_move_capacity_m/step`) y repite el sorteo al día siguiente. A los 7 días (`oviposition.timeout_days`) abandona el lote y vuelve a buscar huésped.
*   **Vuelo comprometido:** al elegir guarda `target_pool_id` y no reevalúa en ruta. A ≤ 70 m el vuelo cabe en el presupuesto diario (`species.<fila>.daily_move_capacity_m`, `[P]` 486–695 m/día), así que **llega el mismo día**, en el paso de llegadas del orden diario, y el estado de agua de ese día manda. Si la charca no tiene agua, el lote se pierde y la hembra queda libre. Si la hembra muere ese día (mortalidad adulta diaria existente), el lote se pierde con ella.
*   **Un lote por charca:** el lote entero (media 120 huevos, rango 30–170, `[EP]` existente del motor) va a una charca.
*   **Frecuencia del sorteo:** una vez al día es una decisión `[EP]`; sortear en cada micro-paso haría que `A_0` casi no importe (sección 11, fila 4).

### 5. Cohortes, competencia, desecación y salinidad

*   **Clave:** `(pool_id, día de llegada, etapa, instar)`. Cada lote crea una subcohorte con su fracción de desarrollo y las curvas térmicas del ODD. Solo se fusionan subcohortes de la misma charca, etapa e instar con `|Δ desarrollo| < δ_fus` (`δ_fus = 0,02` de la etapa, `[EP]`) y `|Δ ln p| < 0,05` (`[EP]`); el `ln p` fusionado es la media ponderada por número.
*   **Beverton-Holt de toda la fase, una vez por lote:** `p = s0·K/(K + N)` con `K = κ·A_j` (`κ = 1 605` larvas/m², `s0 = 0,532`, `[A]`: ajuste de Muriu con 2 parámetros a 3 puntos). `N` = larvas vivas L1–L4 de la charca tras el paso de desarrollo del día, más **todos los lotes que llegan ese día** a esa charca; todos comparten el mismo `p`. Un lote no se penaliza por los que llegan después. Las larvas que sobreviven en una charca seca cuentan en `N` mientras estén vivas.
*   **Aplicación diaria sin depender de la duración larval:** la supervivencia del lote hasta pupa es `p`, repartida a lo largo del desarrollo larval: `n(φ) = n₀·p^φ`, con `φ = (instar − 1 + desarrollo)/4` (instares de igual duración en el ODD). Así la supervivencia acumulada es `p` aunque la duración cambie con la temperatura (17,8 d a 25 °C en el ODD, 5–9 d en Muriu).
*   **Desecación en charcas sin agua** (todas las etapas acuáticas; el desarrollo se congela mientras la charca está seca):
    *   huevos y L1–L2: `desicc_grace_days = 5`, `desicc_base_daily = 0,10`, `desicc_ramp_decay = 0,3` (valores existentes `[EP]`; compatibles con huevos que sobreviven 2–3 semanas a la desecación, citado de segunda mano);
    *   **L3–L4 y pupas:** `desicc_late_grace_days = 1` y `desicc_late_daily = 0,5` `[EP]` (nuevos). Respaldo: no hay evidencia de diapausa ni hibernación en larvas de *Anopheles*; Gimnig et al. 2003 estiman para L4 una supervivencia máxima de ≈113 h (unos 4,5 d) en sustrato en desecación (resumen y fragmentos, no el artículo completo). Con estas constantes la supervivencia tras 4,5 d seco es ≈9 % y tras 7 d ≈1,6 %. Se barren `grace` ∈ {0, 1, 3} y `daily` ∈ {0,3; 0,5; 0,8}.
*   **Salinidad (base conservada).** Por encima de `salinity_hi_tol_ppt` de la fila `default_species` la charca no atrae (sección 4). Por debajo, el factor `salinity_suitability` actúa como factor independiente sobre la supervivencia larvaria, como hoy; W1-D fija su composición con `p^Δφ` (`s_hat^Δφ`), sin cambiar su valor en agua dulce, donde vale 1. La charca toma la salinidad de su celda (banda `salinity_ppt` del env NC, SMAP mensual de superficie marina a ≈40 km): solo es fiable en celdas costeras. **Diferido:** la tolerancia por especie, la oviposición graduada (el estudio no sostiene un tope duro: las hembras ponen huevos incluso en agua de mar), la eclosión, el desarrollo y la composición iónica van en `m7-3-multi-species.md`, con el estudio y sus fuentes.

*   **Límites declarados:** el lote de hoy no ve a los lotes futuros (asimetría); un lote grande en una charca pequeña domina su propia `N`.

### 6. Pérdida de larvas por lluvia

*   Un día con `R > 0` de CHIRPS v3.0 sobre la celda, cada subcohorte larval de una charca **con agua hoy** pierde `Binomial(n, ℓ(R)·r_etapa)`, con `ℓ(R) = ℓ_max·(1 − e^(−R/Q_ref))`. `r_L1 = 1`, `r_L4 = 0,27` (= 4,8/17,5, Paaijmans) `[A]`; `r_L2` y `r_L3` interpolados linealmente (0,76 y 0,51) `[EP]`; huevos y pupas, 0 (sin datos). No hay umbral de 40 mm.
*   **`ℓ` es el exceso sobre el control seco.** Paaijmans mide una pérdida de 5,5 % (L1) y 4,2 % (L4) en noches secas, que ya es mortalidad de fondo; `ℓ` es el exceso en noches con lluvia (17,5 % y 4,8 %). La supervivencia diaria de una subcohorte con agua es `p^Δφ_eff · (1 − ℓ(R)·r_etapa)`: se combinan de forma multiplicativa.
*   **`(ℓ_max, Q_ref)` salen de un algoritmo versionado** (`tools/calibrate_rain_loss.py`, especificado en la sección Detailed Implementation) sobre las 26 noches con lluvia de la Figura 1 de Paaijmans. Se usa el mejor ajuste y un barrido con 5 pares de la región compatible.
*   **Sin regla de tres entre 16 h y 24 h.** Los experimentos duran 16 h (17:00 a 09:00) y CHIRPS da el total de las 24 h (00:00 a 24:00 UTC; Ghana está en UTC). `ℓ(R)` se evalúa **con el total diario como si fuera la lluvia de la noche del experimento**: no se multiplica `R` por 16/24 ni la pérdida por 24/16. Supone (`[EP]`): (1) la lluvia de día daña a las larvas igual que la nocturna; (2) el total diario es comparable a las `R_noche` de la Figura 1 (para una misma tormenta, `R_día ≥ R_noche`); (3) la pérdida depende de cuánto llueve, no del reloj. **No** supone riesgo constante por hora. Alternativas que se descartan (con `ℓ_max` 0,6, `Q_ref` 23,7 mm, valores ilustrativos, `R_día` = 12 mm): regla de tres sobre la lluvia (`R_eq = 8 mm`): 17,2 %; sobre la pérdida (`1 − (1 − p)^(24/16)`): 33,5 %; tal cual: 23,8 %.
*   **Extrapolación:** `ℓ` se ajustó con cuencas de Ø 16 cm y se aplica a charcas de 0,02–100 m² (sección 11, filas 23 y 24).

### 7. Datos de entrada

*   **CHIRPS v3.0** sustituye a v2.0 como fuente de `R`. El loader lee `data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/` (0,05°, sin autenticación). Valores por defecto: sabor `rnl` (desde 1981; la serie de Mbita de 1999–2000 lo exige); formato, plantilla de URL y caché se fijan al listar el directorio real en la ola de datos. v2.0 se conserva detrás de un parámetro `version` para la comparación de la sección 11 (fila 14). El ingest comprueba el tamaño de cada fichero descargado y reproyecta a 1 km. Límite: 0,05° ≈ 5,5 km, así que todas las celdas de un píxel comparten lluvia y `z`.
*   **Dynamic World → bloques de 100 m.** Dynamic World V1 da, por píxel de 10 m, una etiqueta (la clase de mayor probabilidad) y 9 probabilidades. El loader actual toma la etiqueta modal anual, la **muestrea cada 100 m** y calcula la fracción en el km² (error estándar ≈0,046 para una fracción de 0,3 con ≈100 muestras). Este plan cuenta **todos los píxeles de 10 m** de cada bloque de 100 m con una reducción en Earth Engine (`reduceResolution`, ya probada en la rama `clases` para celdas de 100 m). Salida: un artefacto nuevo `<aoi>_lc_class_fractions_100m.nc` con, por bloque, 9 recuentos `uint8` (0–100); los recuentos suman ≤ 100 (los píxeles de mar y sin dato se excluyen con la máscara de costa del ingest, que se aplica a los 9 planos). Los bloques son **estáticos por AOI y año** (Dynamic World es anual); con varios años se promedia. Los 4 planos de 1 km actuales (`lc_open_plus_water`, `lc_built`, `lc_wetland`, `lc_crop`) se mantienen hasta que los consumidores de Python migren. Plan B si la cuota o el tiempo de Earth Engine a esa escala no alcanzan: muestreo cada 100 m con su error declarado.
*   **Contratos.** `contracts.env_nc` queda en "3.0" (el env NC no cambia). `contracts.habitat` pasa de "4.0" a "5.0": ahora describe el artefacto de 100 m y el registro de charcas. El lector del motor compara la versión del artefacto y falla con un mensaje claro si falta (sin él no se pueden generar charcas). `model_constants.yaml` sube de versión 3 a 4 con regla de rechazo de claves retiradas. `docs/concepts/contracts.yaml` no duplica versiones: las toma de `model_constants.yaml` (`version_from`) y solo se actualizan las listas de artefactos y variables.

### 8. Orden diario en el motor

Fuente única de verdad; las demás secciones la citan.

1.  Forzamiento del día (lluvia `R`, temperatura, salinidad de la celda).
2.  `z` por celda con el `R` de hoy y estado de agua de cada charca (`z ≥ ξ_j`). **El estado de agua de hoy se usa en todo lo que sigue.**
3.  Pérdida por lluvia (subcohortes en charcas **con agua** hoy y `R > 0`).
4.  Desecación (subcohortes en charcas **sin agua** hoy; el desarrollo se congela).
5.  Mortalidades de huevo y pupa; supervivencia larval `p^Δφ` con el factor de salinidad; desarrollo, promoción y fusión de cohortes.
6.  Emergencia: adultos en la posición de la charca.
7.  Movimiento de las hembras; las grávidas buscan, sortean y vuelan; las llegadas del día se acumulan por charca.
8.  **Llegadas:** para cada charca con llegadas hoy, `N = larvas vivas tras el paso 5 + Σ lotes de hoy`; todos los lotes de hoy reciben el mismo `p`. Los lotes no cuentan como larvas hasta el día siguiente.
9.  Salidas.

### 9. Parámetros

| Clave | Valor | Tier | Estado |
|---|---|---|---|
| `pools.n0_per_km2` | 800 | `[P]` (+ fila `[EP]` 16) | nueva |
| `pools.area_ln_mu`, `area_ln_sigma`, `area_min_m2`, `area_max_m2` | 1,34 / 1,5 / 0,02 / 100 | `[A]` / `[EP]` | nuevas |
| `pools.area_xi_correlation` (`ρ_c`) | 0,9 | `[EP]` | nueva |
| `pools.block_degrees` | 0,0009 | `[EP]` | nueva |
| `pools.water_block_min_fraction` | 0,01 | `[EP]` | nueva |
| `oviposition.perception_radius_m` (`R`) | 70 | `[EP]` (techo `[P]`) | nueva |
| `oviposition.edge_weight` | 0,3 | `[EP]` | nueva |
| `oviposition.none_weight` (`A_0`) | 0,3 | `[EP]` | nueva (sustituye a `min_attraction`, que era un umbral sobre otra magnitud) |
| `larva.survival_s0` | 0,532 | `[A]` | nueva (sustituye a `larva_bh_s0` = 0,95 diario) |
| `larva.capacity_per_m2` (`κ`) | 1 605 | `[A]` | nueva (sustituye a `k_ref`) |
| `rain_loss.l_max`, `rain_loss.q_ref` | del algoritmo | `[A]` región, `[EP]` valor por defecto | nuevas (sustituyen a `wash_threshold_mm` y `wash_fraction_max`) |
| `rain_loss.stage_ratio` | L1 1; L2 0,76; L3 0,51; L4 0,27 | `[A]` (L1, L4), `[EP]` (L2, L3) | nueva |
| `aquatic_stress.desicc_late_grace_days`, `desicc_late_daily` | 1 / 0,5 | `[EP]` | nuevas |
| `salinity_*`, `salinity_missing_psu` | se conservan (sección 5) | `[P]` | sin claves nuevas |
| `cohort.merge_tolerance` (`δ_fus`), `cohort.merge_lnp_tolerance` | 0,02 / 0,05 | `[EP]` | nuevas |
| `pluvial.rain_scale_mm` (`ρ`), `pluvial.dry_memory_days` (`τ`) | 2,5 / 5 | `[EP]` | conservadas; E24 las recalibra |
| `oviposition.timeout_days` | 7 | `[EP]` | conservada |
| `aquatic_stress.desicc_*`, `aquatic_stages.egg_daily_mort` (0,08), `pupa_daily_mort` (0,05) | existentes | `[EP]` | conservadas |
| `species.<fila>.daily_move_capacity_m` | 486–695 | `[P]` | conservada |

La tabla completa de migración de claves del YAML (conservar, mover, retirar) está en el Detailed Implementation.

### 10. Casos de uso de calibración y verificación

Los números E20–E26 son definitivos (E20 existe en la rama `escalas` con otro contenido y no en la base, que llega a E19).

| Caso | Qué hace | Objetivo | Clase |
|---|---|---|---|
| E20 | Una charca, cohorte L1 de 32 / 64 / 128 / 256 / 512 larvas en una maceta de 0,096 m², sin lluvia ni desecación | Reproduce la curva ajustada 0,44 / 0,29 / 0,12 (a 32 / 128 / 512) con ±0,02; reporta la desviación respecto de 0,43 / 0,32 / 0,09 (≤ 0,035 por punto); 200 réplicas | calibración |
| E21 | Una charca con agua, 20 L1 o 20 L4 por noche, lluvia sorteada de las 26 noches de Paaijmans | Exceso medio 17,5 % L1 y 4,8 % L4 dentro de 1 error estándar; Spearman con la cantidad > 0; 200 réplicas | calibración |
| E22 | Una celda con `z` fijo | Fracción de charcas aleatorias con agua = `z` ± 0,02 con 10⁴ charcas | prueba unitaria |
| E23 | Charca elegida sin agua el día de llegada | Lote perdido y hembra libre | prueba unitaria |
| E24 | Una celda de Mbita Point (terreno abierto), marzo de 1999 a febrero de 2000, con lluvia real de CHIRPS v3.0; las 32 charcas de Minakawa (`N_0·0,04 km²`) | **Paso 1:** con `ρ_c = 0,9` fijo, ajusta `ρ` y `τ` a la fracción del año con agua de las charcas formadas (≥ 1 día con agua) ≈0,17 (intervalo 0,11–0,22; 61,8 ± 10,5 d), con perfil de identificabilidad. **Paso 2 (opcional):** ajusta `ρ_c` a la correlación entre tamaño y días con agua | calibración |
| E25 | Una hembra grávida y charcas con la densidad de Minakawa | Fracción que pone en 7 días con `R` = 30 y 70 m; se reporta, **sin umbral y fuera de toda puerta** | informe |
| E26 | Charcas con salinidad bajo y sobre el tope de la fila por defecto; charca seca con L3–L4 | Peso 0 sobre el tope; supervivencia con el factor actual bajo el tope; L3–L4 mueren según la desecación tardía | prueba unitaria |

### 11. Registro de supuestos `[EP]`: cómo se explicará o resolverá cada uno

Un `[EP]` no se "mejora" sin dato. Cada uno lleva un plan: "barrido" es una corrida de sensibilidad con el parámetro variado y el resto fijo, que se reporta; "análisis previo" es un cálculo fuera del modelo, antes de la ola de motor. Criterio de promoción: si un barrido mueve la abundancia media de adultos en el AOI de prueba de Accra (días 60–179) más del 10 % frente a la corrida de referencia, el supuesto pasa a pregunta abierta con prioridad y se busca dato.

| # | Supuesto `[EP]` | Por qué no tiene dato | Plan | Qué pasa si es falso |
|---|---|---|---|---|
| 1 | Lluvia de 24 h de CHIRPS tratada como la de la noche del experimento | Paaijmans solo mide noches de 16 h | **Análisis previo:** con precipitación horaria (IMERG) en Accra, fracción de la lluvia diaria entre 17:00 y 09:00; se reporta, sin parámetro nuevo | La pérdida por lluvia queda sobre o subestimada |
| 2 | Radio de percepción de 70 m y `edge_weight` 0,3 | Ningún estudio de la revisión mide el radio de detección de una charca por una grávida | **Barrido** `R` = 30 y 70 m (E25) | La conclusión sobre la búsqueda queda condicionada a `R` |
| 3 | `A_0` = 0,3 en la escala de `w/w_max` | Valor nuevo; sin dato | **Barrido** 0,1 / 0,3 / 1 (E25) | Más o menos hembras no ponen en 7 días |
| 4 | Un sorteo de elección por día y hembra | Decisión de ingeniería | **Barrido:** sorteo por micro-paso frente a diario (E25) | Con sorteo por micro-paso `A_0` casi no importa |
| 5 | Agua y humedal como una charca permanente por bloque de 100 m con `f ≥ 0,01`, área = fracción × `a_b`, `ξ = 0`, posición uniforme | Sin dato de dónde pone la hembra en un cuerpo grande | **Informe:** fracción de puestas en masas de agua frente al total por AOI | El sesgo hacia agua permanente o pluvial cambia |
| 6 | `r_L2` = 0,76, `r_L3` = 0,51 | Paaijmans mide solo L1 y L4 | **Barrido** `r_L2 = r_L3` = 1 y = 0,27 | La pérdida de L2–L3 queda entre los extremos |
| 7 | Huevos y pupas sin pérdida por lluvia | Sin medición en *Anopheles* | **Barrido** con `r` = 0,27 | Pérdida total subestimada |
| 8 | Valor por defecto de `(ℓ_max, Q_ref)` | El paper no identifica `ℓ_max` | Región por el algoritmo; **barrido** con 5 pares | Ver sección 6 |
| 9 | `s0` y `κ` transferidos de una maceta de 0,096 m² a charcas de 0,02–100 m²; la forma BH sobrestima el punto de 512 | Muriu mide en maceta; el ajuste de 2 parámetros a 3 puntos tiene SSE 0,0021 | E20 reproduce la curva ajustada y reporta la desviación. **Contraste:** prior de Gimnig (1 300 larvas/m², no publicado). **Barrido** `κ` ×0,5 y ×2 | La competencia es más o menos intensa |
| 10 | `p^φ` reparte la supervivencia de fase de forma uniforme en el desarrollo | Decisión de ingeniería | **Barrido:** mortalidad concentrada en L1 o al final | Cambia el número de larvas presentes y la `N` de los lotes siguientes |
| 11 | Los lotes de un mismo día comparten `N` y `p`; los lotes tempranos no ven a los posteriores | Consecuencia de usar `N` inicial | **Medida:** distribución de `N/K` en la llegada (E20 ampliado) | Los lotes tempranos quedan sin penalizar |
| 12 | `δ_fus` = 0,02 y `|Δ ln p|` < 0,05 de fusión | Tolerancia de ingeniería para acotar memoria | **Prueba:** retraso máximo de emergencia ≤ `δ_fus` × duración de etapa. **Barrido** `δ_fus` = 0 / 0,02 / 0,1 y memoria | Retraso de emergencia o memoria excesiva |
| 13 | `ρ_c` = 0,9 fijo y `ε_j` normal independiente del área | Minakawa da Mantel 0,901 y r² 0,91, estadísticos distintos, en volumen, con 32 charcas | **E24 paso 2** si es posible; si no, un agente de búsqueda durante la ejecución deja la mejor cifra como `[EP]` citando estudios y la Premisa 4. **Barrido** 0,5 / 0,9 / 1 | Las charcas pequeñas duran más o menos de lo que dice el área |
| 14 | `ρ` y `τ` de `z` | Valores del motor calibrados con CHIRPS v2.0 | **Comparación** v2.0 y v3.0; **E24 paso 1**. Con lluvia sintética `ρ` y `τ` actuales dan una fracción húmeda ≈3 veces la de Minakawa | `z` sesgado por el cambio de fuente |
| 15 | Mismo mapa área → umbral para abierto, cultivo y urbano | Sin evidencia de que difieran (Premisas 4c, 5c) | **Mejora futura** si aparece estudio por tipo | Charcas de distinto tipo duran igual |
| 16 | `N_0` = 800 sitios/km², igual para todos los tipos | Un pueblo del lago Victoria, un año, terreno abierto desnudo | **Barrido** 400 / 800 / 1 600 | La abundancia absoluta queda fuera de rango |
| 17 | La capacidad por área regula la población | Estimación inicial: con 1 210 m² de agua por km² y 1 605 larvas/m², `K` total ≈1,9·10⁶ larvas/km² y la recluta máxima de la BH ≈10⁶ adultos/km² por generación, frente a ≈235 hembras/km² del "techo" del motor y ≈10⁴–3·10⁵/km² de Costantini; la BH solo equilibra con `N/K ≈ 83` | **Análisis de equilibrio** (`tools/equilibrium_check.py`, ola 0) antes de la ola de motor; la decisión se registra en el plan | La abundancia depende del lado adulto y no es interpretable en valor absoluto |
| 18 | Lognormal de tamaños (`μ₀` = 1,34, `σ_A` = 1,5, límites 0,02–100 m²) | 435 visitas dominadas por pozos y estanques; `μ₀` probablemente sobreestimado para charcas de lluvia | **Barrido** `μ₀` = 0,34 y 1,34. **Búsqueda de datos** de tamaños de charcas de lluvia en Ghana | Con charcas más pequeñas, la competencia actúa más |
| 19 | `w_tipo` de `species.neutral.weights` | Fila neutra del YAML, sin dato de preferencia por tipo | **Barrido** con el peso de cultivo subido (Premisa 5d) | La distribución de puestas por tipo cambia |
| 20 | Agrupación de clases de Dynamic World (`open` = 2+5+7) y máscara de mar | Es la del motor; el mar costero comparte clase de agua | **Informe:** bloques costeros con agua y su fracción de mar | Charcas permanentes en el mar |
| 21 | Todo el lote a una sola charca | Odero 2019 y Herrera-Varela 2014 miden reparto | **Barrido** futuro con reparto entre 2 charcas | Competencia entre hermanos sobrerrepresentada |
| 22 | Duración larval de 17,8 d a 25 °C frente a 5–9 d en Muriu | Curva térmica de Bayoh y Lindsay 2003 | **Revisión** de la curva y prueba de que `p` no cambia con la duración | Cambia la exposición a lluvia, desecación y salinidad |
| 23 | `ℓ` independiente del tamaño de la charca | Paaijmans usa cuencas de Ø 16 cm | **Barrido** `ℓ` ×0,5 en charcas > 10 m² | La pérdida en charcas grandes está sobreestimada |
| 24 | La pérdida por lluvia se combina de forma multiplicativa con la BH y la mortalidad de fondo | Decisión de ingeniería | **Verificación** en E21 de la pérdida total de la subcohorte | La pérdida total difiere de la del paper |
| 25 | `desicc_late_*` (1 d de gracia, 0,5/d) y desecación existente de huevos y L1–L2 | No hay estudio de L3–L4 frente a pupas en campo; Gimnig 2003 da ≈113 h para L4 (resumen) | **Barrido** `grace` ∈ {0, 1, 3} y `daily` ∈ {0,3; 0,5; 0,8} | La memoria y la `N` de lotes posteriores cambian |
| 26 | La salinidad de la celda (SMAP, ≈40 km) vale para la charca | Solo informa en celdas costeras | Diferida: el diseño por especie va en `m7-3-multi-species.md`; aquí se conserva el comportamiento actual | La costa de Accra puede quedar mal representada |
| 27 | Posición uniforme dentro del bloque de 100 m | Los 100 m son la resolución de la fracción | **Barrido:** agrupar charcas en la mitad del bloque | La distancia entre charcas queda mal estimada |
| 28 | Exploración de la grávida sin charca (`n` pasos por noche, centro en la posición actual) | La cascada se definió para huésped | **Barrido** de `exploration_range_m` | E25 depende de la regla |

### 12. Decisión de diseño: sin humedad del suelo ni nivel freático

**Qué se descarta.** La humedad volumétrica del suelo de ERA5-Land (`swvl1`, `swvl2`), `S_sup`, `u`, `S_c`, `w`, el peso `λ_h`, la normalización por percentiles y cualquier representación del nivel freático, junto con su descarga, su canal en el env NC y los parámetros que implican.

**Por qué.**
1.  **No hay relación causal aplicable.** Las Premisas 5b y la literatura (Yamana y Eltahir 2013, Hardy 2013, McCann 2014) muestran correlación con la presencia y la duración de las charcas; ninguno da una fórmula de humedad de suelo a duración de charca, y Hardy 2013 dice que los agregados mensuales no explican la abundancia sin separar por tipo de agua.
2.  **La evidencia del nivel freático es de contextos concretos** (simulaciones y comparaciones entre aldeas con profundidades de ≈25 m frente a ≈2,5 m), y el proyecto no tiene dato de profundidad freática de Ghana.
3.  **No es identificable:** cinco parámetros para el objetivo único de E24.
4.  **Sus constantes no se transfieren** (`θ = 0,48` es de un modelo de Etiopía para 25 cm; normalizar por percentil fija la media de `u` en 0,5).
5.  **No resuelve el problema:** el suelo sube `z` y el 0,17 pide lo contrario.
6.  **Cuesta** un dato nuevo (≈9 km), un loader y un canal, y el tamaño explica la estabilidad con un parámetro anclado (`ρ_c`, con las cautelas de la sección 11, fila 13).

**Cómo se evita que se añada sin querer.** `model_constants.yaml` rechaza al cargar `humidity.*`, `soil.*`, `lambda_h`, `s_c` y `s_w`; una prueba comprueba que el env NC no contiene `soil_moisture` ni `swvl*`; en el código y los documentos "humedad" nombra solo `z`; el documento conceptual de la etapa `abm` recoge esta decisión. **Cuándo se reabre:** solo con (1) una serie local de duración de charcas con humedad de suelo medida en el mismo sitio, (2) validación fuera de la muestra o mecanismo causal publicado, y (3) más objetivos de calibración que parámetros nuevos. Una nota de la literatura de desecación: la humedad del suelo tras el secado prolonga la supervivencia larval (Gimnig 2003); esto queda como límite y no como parámetro.

## Alternatives Considered

Cada alternativa lleva sus pros, sus contras y el motivo del descarte, que es técnico y lo decide el autor de este plan.

### Alternativa A: celdas de 1 km con capacidad física y sin búsqueda de criadero (rama `sim/criaderos-clases`)

*   **Pros**: cambio acotado y con medidas. Capacidad con unidad física (`K` = densidad × área de agua), un `z` por tipo pluvial, resolución de celda configurable y `update_patch_id` por radio (de 67 s a 12,6 s). 284 de 284 pruebas de C++ y 448 de Python pasan. Descubrió que `k_ref = 50` hunde la población y que la búsqueda no era la causa.
*   **Cons**: dos charcas del mismo tipo en una celda son idénticas. Sin búsqueda, la hembra pone donde está; el efecto de que las personas vivan lejos del agua no se midió. Con los mismos parámetros, 100 m da un 74 % menos de adultos que 1 km, y la capacidad con el prior de Gimnig deja de limitar (`N/K ≈ 4·10⁻⁴`).
*   **Descartada por el autor**: no representa charcas individuales (el objetivo del plan) y la hembra no puede elegir entre charcas. Se reutilizan sus hallazgos, no su unidad.

### Alternativa B: subceldas de 10 m con balance de agua en mm, `depth_max` y clase dominante (rama `worktree-criaderos-escalas-deteccion`)

*   **Pros**: charcas con posición, registro, índice y pruebas ya escritos. Una corrida de un año en Accra tarda 444 s con 217 MB de pico (mucho menos que la estimación de 34 h para 30 días con 10⁵ hembras).
*   **Cons**: casi todos sus parámetros son `[EP]` sin observable (`depth_max` de 10 a 300 mm, evaporación de M14, binomial negativa del número de pozas, `n_base`, `f_lluvia`). El criterio (a) de su escenario E20 no se cumple como estimación puntual (+3,5 %, con IC que cruza 0). Reconstruye el índice cada día (≈10 s por día en Accra). Salió de un commit anterior a la base y toca ~35 archivos que la base también cambió.
*   **Descartada por el autor**: la profundidad, la evaporación y el reparto por subcelda no tienen dato. Se portan el registro, el índice (que se construye una vez) y las pruebas.

### Alternativa C: lluvia con intensidad máxima y memoria acumulada `Q`

*   **Pros**: Paaijmans reporta cantidad e intensidad máxima por noche; `Q` representa "lluvias fuertes y acumuladas".
*   **Cons**: CHIRPS solo da el total diario. Cantidad e intensidad máxima del paper correlacionan 0,95, así que una función de las dos no se ajusta con lo publicado. Con `τ_Q` = 3 d, `Q` da una pérdida de L1 de ≈16 % al día siguiente de 10 mm, más que la de una noche seca (5,5 %). El paper no probó efectos acumulados.
*   **Descartada por el autor**: la intensidad no existe en el dato disponible y la memoria contradice las noches secas. Se usa una función saturante de la cantidad diaria.

### Alternativa D: radio de detección de 2 000 m

*   **Pros**: es el valor configurado y permite elegir entre charcas lejanas.
*   **Cons**: con la escala de 50 m, una charca a 400 m pesa `3·10⁻⁴` frente a 0,3: los 2 000 m no actúan. Las atracciones medidas son de metros (agua) y de 30–70 m (olor de huésped); el vuelo máximo tras emerger es 661 m. La revisión de este plan no encontró ningún radio medido de detección de charcas.
*   **Descartada por el autor**: no está demostrada la detección a esa distancia. El radio es de 70 m como techo, con sensibilidad a 30 m, y más allá la hembra vuela al azar.

### Alternativa E: pesos de cobertura sobre la oferta de charcas (`β_urb`, `κ_B`, `c_agr`, `c_irr`, `ξ = 0` urbano)

*   **Pros**: recoge la presunción del efecto urbano, agrícola y de regadío (Premisa 5).
*   **Cons**: los cuatro números no tienen fuente (Premisas 5c y 5d). Con `ξ = 0`, el urbano estaría siempre con agua y daría hasta ≈6 veces más agua por km² que el terreno abierto solo por esa elección.
*   **Descartada por el autor**: presumir información del terreno que no se tiene complica el modelo y hace que cualquier estudio dependa de un número inventado. La oferta usa solo fracciones medidas; la preferencia por tipo actúa únicamente en la atracción.

### Alternativa F: señal de larvas conespecíficas en la elección de charca

*   **Pros**: documentada en *An. coluzzii* (Mwingira 2020: L1 atrae, L4 disuade; 50 L1 frente a 50 L4 dan cero huevos en la copa de L4) y en su mecanismo químico (Schoelitsz 2020).
*   **Cons**: los umbrales de Mwingira equivalen a ≈5 100 larvas/m² para L4 y ≈25 500/m² para L1, es decir `N/K ≈ 3` y `≈ 16` con la capacidad de este plan. No hay curva dosis-respuesta. Munga 2006 mide evitación incluso con 5 larvas por litro; el agua condicionada no tiene efecto en Mwingira. Todos son estudios de jaula o semi-campo, algunos con compuestos sintéticos.
*   **Descartada por el autor**: queda como mejora futura. Con esos umbrales solo actuaría en charcas muy sobrepobladas, lo que se medirá con la distribución de `N/K` de E20 ampliado.

### Alternativa G: repartir el lote de huevos entre varias charcas

*   **Pros**: Odero 2019 (≈50 % de las hembras reparte la puesta, microsatélites) y Herrera-Varela 2014 (≈18 %). Diluiría la competencia entre hermanos.
*   **Cons**: contradice el vuelo comprometido a una sola charca. Requiere un parámetro `p_split` sin dato de Ghana y un destino más por hembra.
*   **Descartada por el autor**: todo el lote a una charca en esta versión; limitación declarada.

### Alternativa H: Beverton-Holt aplicada cada día

*   **Pros**: es la forma que el motor ya tiene y maneja llegadas escalonadas sin reglas extra.
*   **Cons**: ajustada a los tres puntos de Muriu da `K ≈ 9 900` larvas/m² (con 8 d de fase larval), unas 6 veces el valor de Gimnig, con el mismo SSE (0,0021) que la de fase completa. Depende de la duración larval: calibrada con 8 d y aplicada a 17,8 d da 0,18 / 0,10 / 0,04 en lugar de 0,43 / 0,32 / 0,09. La rama `escalas` aplicó `K = 1 603` con aplicación diaria, lo que sobrepenaliza la densidad.
*   **Descartada por el autor**: se usa la Beverton-Holt de toda la fase, una vez por lote, con `N` como densidad inicial del lote (como mide Muriu); solo así es independiente de la duración larval.

### Alternativa I: riesgo diario continuo `h₀ + h₁·(N/N_ref)^γ`

*   **Pros**: ajuste exacto a los tres puntos; mortalidad diaria natural.
*   **Cons**: tres parámetros para tres puntos, sin validación. El ajuste exacto exige `γ ≈ 3,5` (cola muy abrupta sin justificación biológica); los valores del plan de origen (`γ ≈ 1,85`, `h₁ ≈ 0,1`) dan 0,122 con 512 larvas. Depende de la duración larval. Sin precedente en el código.
*   **Descartada por el autor**: sobreajusta y no resuelve la dependencia de la duración larval.

### Alternativa J: estocasticidad del secado dentro de una charca

*   **Pros**: permitiría que una charca se seque antes de su umbral y que la duración varíe entre eventos.
*   **Cons**: las dos formas (riesgo diario de secarse que crece cuando `z` baja, o ruido por evento sobre el umbral) añaden un parámetro sin dato y un estado con memoria por charca. Con 32 charcas de Minakawa el ruido por evento no se distingue de la heterogeneidad fija.
*   **Descartada por el autor**: umbral fijo por charca; la heterogeneidad viene del área y de `ε_j`.

### Alternativa K: regla de tres entre las 16 h del experimento y las 24 h del día

*   **Pros**: parece un ajuste directo entre la duración del experimento y la del paso del modelo.
*   **Cons**: sobre la lluvia (`R × 16/24`) da una pérdida de L1 de 17,2 %; sobre la pérdida (`1 − (1 − p)^(24/16)`), 33,5 %; tal cual, 23,8 % (valores ilustrativos). Ninguna tiene un dato que la sostenga, y la segunda supone riesgo constante por hora cuando la pérdida solo ocurre con lluvia.
*   **Descartada por el autor**: una regla de tres toma tres valores y aquí hay una serie temporal. Se evalúa la función ajustada con el total diario y el supuesto declarado (sección 11, fila 1).

### Alternativa L: duración por área sola (recesión por charca)

*   **Pros**: cada charca tiene su propio `τ_j = τ_ref·(A_j/A_ref)^κ` y estado `z_j`; usa directamente la función potencia de Minakawa. Sin dato nuevo.
*   **Cons**: Minakawa mide volumen, no área, y el exponente habría que leerlo de una figura no digitalizada. Cada charca necesita un estado propio actualizado cada día (≈1,9·10⁶ flotantes) y se pierde la comparación barata `z_celda ≥ ξ_j`.
*   **Descartada por el autor**: el mismo vínculo área-duración con un umbral estático conserva la comparación por celda.

### Alternativa M: duración por humedad sola, con el área solo para la capacidad

*   **Pros**: conserva la premisa original de que la humedad indica cuánto dura una charca.
*   **Cons**: sigue habiendo dos sistemas desconectados (área y umbral `Beta` son sorteos independientes) y la estabilidad que Minakawa explica con el tamaño no se reproduce. Necesita ERA5-Land y cinco parámetros de duración frente a un objetivo.
*   **Descartada por el autor**: duplica la representación de la estabilidad sin conectarla.

### Alternativa N: fusión con humedad del suelo (`z = λ_h·u + (1 − λ_h)·z_rain`)

*   **Pros**: conserva `ρ_c` y añade el suelo, que la Premisa 5b señala como determinante.
*   **Cons**: las seis razones de la sección 12.
*   **Descartada por el autor**: el suelo y el nivel freático quedan eliminados del plan, no aplazados.

### Alternativa O: mantener CHIRPS v2.0

*   **Pros**: `ρ` y `τ` están calibrados con esa fuente y el loader ya existe.
*   **Cons**: el README del diario de v3.0 dice que v2.0 se retira (último mes de operación: diciembre de 2026); la página de aterrizaje dice que continúa hasta 2026. v3.0 tiene más estaciones y una corrección de captura de pluviómetro.
*   **Descartada por el autor**: se lee CHIRPS v3.0 y se recalibran `ρ` y `τ` en E24; v2.0 queda detrás de un parámetro para comparar.

### Alternativa P: desplazamiento del umbral `ξ_lo`

*   **Pros**: permitiría bajar la fracción de charcas con agua sin tocar `ρ` y `τ` (la fracción esperada pasaría a `(z − ξ_lo)/(1 − ξ_lo)`).
*   **Cons**: es un parámetro sin dato, sin observable propio, que E24 no puede identificar junto a `ρ` y `τ` con un solo escalar; con lluvia sintética de Mbita haría falta con valores de 0,2–0,4.
*   **Descartada por el autor**: no se usa ni se calibra. Si E24 no alcanza el 0,17 con `ρ` y `τ` en rango, el residuo se reporta y decide el autor.

### Alternativa Q: Ricker o log-logística para la competencia

*   **Pros**: la Ricker de fase completa (`s0·e^(−N/K)`, `s0 = 0,479`, `K = 3 236` larvas/m²) reproduce los tres puntos con 2 parámetros (0,432 / 0,317 / 0,092; SSE 0,00002) y equilibra con `N/K ≈ 4` en lugar de ≈83. La log-logística de 3 parámetros (`b = 1,66`) es exacta.
*   **Cons**: la Ricker sobrecompensa (los autores de Muriu hablan de infra-compensación), su `K` duplica el de Gimnig y cambia el vocabulario del motor (`α`, `K`). La log-logística ajusta 3 puntos con 3 parámetros sin validación.
*   **Descartada por el autor**: se mantiene Beverton-Holt con el ajuste declarado tal cual es (SSE 0,0021) y su tolerancia en E20.

### Alternativa R: elegir sin opción "ninguna" o dejar `w_tipo` y `A_0` sin normalizar

*   **Pros**: sin "ninguna", `A_0` desaparece; sin normalizar, no hay cambio de modelo.
*   **Cons**: sin "ninguna" se pierde el rechazo de charcas lejanas o poco preferidas. Sin normalizar, una charca abierta a 20 m pesa 0,28 frente a `A_0 = 0,3` y el cultivo casi nunca se elige, contra la Premisa 5d.
*   **Descartada por el autor**: se normaliza `w_tipo` a `w_max` y se define `A_0` en esa escala.

### Alternativa S: masas de agua como un punto por celda, o excluidas de la oviposición

*   **Pros**: el punto no necesita datos nuevos; excluirlas es simple.
*   **Cons**: con `R` = 70 m un punto cubre ≈1,5 % de una celda de 1 km² y su `K` enorme anula la competencia; excluirlas pierde la oviposición en cuerpos grandes.
*   **Descartada por el autor**: una charca permanente por bloque de 100 m con agua.

### Alternativa T: posición de las charcas uniforme en la celda de 1 km, o píxeles de 10 m

*   **Pros**: uniforme no necesita datos nuevos; los píxeles de 10 m dan la geometría más fiel.
*   **Cons**: uniforme contradice el motivo central del plan (una charca "urbana" puede caer en el campo); los píxeles de 10 m cuestan ≈4,3·10⁹ píxeles para Ghana.
*   **Descartada por el autor**: generación por bloques de 100 m con la fracción medida de cada clase.

### Alternativa U: congelación indefinida de larvas en charcas secas, o tope de días

*   **Pros**: la congelación es el comportamiento actual; el tope de días es una sola constante.
*   **Cons**: no hay evidencia de diapausa en larvas (Gimnig 2003: L4 ≈113 h como máximo estimado; las L3 y L4 sobreviven mejor que L1–L2, pero no semanas). La congelación infla la memoria y la `N` de lotes posteriores; el tope es un umbral brusco.
*   **Descartada por el autor**: mortalidad diaria en seco para todas las etapas, con constantes propias para L3–L4 y pupas.

### Alternativa V: salinidad como factor sobre el peso de elección, o retirada

*   **Pros**: el factor conserva un gradiente suave en la atracción; retirarla simplifica.
*   **Cons**: el factor añade una dependencia del env NC a la elección y reduce la atracción sin base propia; retirarla pierde el efecto de la salinidad en la costa de Accra.
*   **Descartada por el autor** en este plan: se conserva el comportamiento actual y la salinidad por especie (oviposición graduada, eclosión, desarrollo) se diseña en `m7-3-multi-species.md`.

### Alternativa W: búsqueda aleatoria con kernel propio, o sin movimiento

*   **Pros**: el kernel propio no toca la cascada; sin movimiento es lo más simple.
*   **Cons**: un kernel propio hace inconsistente la dispersión de grávidas y de buscadoras de huésped; sin movimiento, la hembra solo pone si ya está a menos de 70 m y E25 deja de existir.
*   **Descartada por el autor**: se extrae `explore_step` de la cascada como utilidad común.

### Alternativa X: `ρ_c = 1` sin residuo `ε_j`

*   **Pros**: dos parámetros menos; sin el residuo.
*   **Cons**: dos charcas del mismo tamaño serían idénticas (Minakawa da una correlación de ≈0,9, no de 1).
*   **Descartada por el autor**: `ρ_c = 0,9` fijo `[EP]`, con calibración posterior opcional.

## Detailed Implementation Plan

Este plan no contiene código de producción; el pseudocódigo de referencia está en el Apéndice B. **Todas las rutas son relativas a la raíz del repositorio.** La lista de archivos sale de buscar en la base `5b2a4a2` los símbolos retirados (`k_ref`, `wash_*`, `oviposition_seeking`, `update_patch_id`, `PatchState`, `activation_min_engine`, `candidate_min_engine`, `larva_bh_*`, `k_habitat`, `habitat_potential`, `rain_scale_mm`, `dry_memory_days`, `patch_id`, `habitat_patches`) y revisarlos con los revisores EGM.

### 1. Modelo de ejecución en paralelo por varios agentes

**Reglas.**
1.  **Contratos primero.** Una ola 0 serial congela los contratos (interfaces, claves de configuración, esquema del artefacto de 100 m, esquema de escenarios) y deja el árbol compilando con **stubs**. Los demás agentes trabajan contra esos contratos.
2.  **Propiedad exclusiva de archivos.** Cada archivo tiene un solo dueño durante cada ola. Un agente no edita archivos que no son suyos.
3.  **Archivos compartidos, solo el integrador.** Los archivos que varios paquetes necesitan (configuración, `wire.hpp`, `coordinator.*`, `engine.*`, `main.cpp`, `CMakeLists.txt`, goldens) los edita únicamente el integrador. Si un agente necesita un cambio ahí, lo pide en su informe como **petición de cambio de contrato**; el integrador la aplica en la ola siguiente.
4.  **Una rama y un worktree por agente**, desde `sim/charcas-individuales`: `sim/charcas-individuales/<paquete>`. Cada agente hace commit y push de su rama (sin abrir pull request, según `AGENTS.md`). El integrador fusiona en orden.
5.  **Puerta por paquete y por ola.** Un paquete no se da por terminado sin su build y sus pruebas en verde y su informe. Una ola no empieza hasta que la anterior cierra su puerta.
6.  **Informe de cada agente** (plantilla): archivos creados y modificados; pruebas añadidas y su resultado; peticiones de cambio de contrato; supuestos que tomó; qué no pudo verificar.

**Olas.**

| Ola | Qué | Quién | Modo |
|---|---|---|---|
| W0 | Contratos, configuración aditiva, stubs, fixtures mínimos | Integrador `I` | serie |
| W1 | Paquetes A–G | 7 agentes | **paralelo** |
| W2 | Integración y cableado detrás de `pools.enabled`; E20–E26 de extremo a extremo; goldens del modo nuevo | `I` | serie |
| W3 | Cambio del valor por defecto a `pools.enabled = true`, retirada de lo viejo y migración de consumidores | `I` (C++), `F` (Python y scorers), `G` (docs) | paralelo por dueño |
| W4 | Verificación a escala, barridos de la sección 11, agentes de búsqueda y cierre | `A`, `B`, `G`, `I` | paralelo |

```text
W0 ──► W1: A ─┐
           B ─┤
           C ─┤
           D ─┼──► W2 (I) ──► W3 ──► W4
           E ─┤
           F ─┤
           G ─┘            decisión de abundancia (A, análisis de equilibrio) antes de W2
```

**Paquetes de trabajo.** Los archivos de cada paquete son exclusivos.

| Paquete | Agente | Alcance | Depende de |
|---|---|---|---|
| A | Calibración e investigación | Scripts de ajuste, datos, espejo Python de las charcas, análisis de equilibrio, tareas de búsqueda | W0 (claves) |
| B | Datos | CHIRPS v3.0, bloques de 100 m de Dynamic World, ingest, descarga, wrapper | W0 (esquema del artefacto) |
| C | Motor: charcas | Registro, índice espacial, `PoolWorld`, lector del artefacto, `mix64` | W0 (stubs) |
| D | Motor: acuático | Banco de cohortes, competencia, lluvia, desecación | W0 (stubs de `PoolWorld`) |
| E | Motor: hembra | Estado del mosquito, búsqueda, elección, vuelo, exploración, siembra | W0 (stubs de `PoolWorld` y del banco) |
| F | Salidas y escenarios | Salidas, visualización, scorers, escenarios E20–E26, harness | W0 (esquema de escenarios) |
| G | Documentación | Documentos de etapa, ODD, planes, SITEMAP | el plan |

**Contratos que congela la ola 0** (descripción; las firmas exactas las fija `I` en los encabezados con stubs):
*   **Charca:** `id` (índice plano), `x`, `y` (m locales), `area` (m²), `xi`, `tipo`, `celda` (índice de la celda de 1 km que contiene la charca).
*   **`PoolRegistry`:** se construye con los recuentos de 100 m, la configuración y la semilla; expone la lista de charcas. **`PoolSearchIndex`:** se construye una vez con el tamaño de bin `R`; consulta `pools_within(x, y, R)`. **`PoolWorld`:** une ambos con `z` por celda; ofrece `is_wet(id)` y `wet_pools_within(x, y, R)`.
*   **Banco de cohortes:** `add_lot(pool_id, day, count)`, `advance_day(world, forcing)`, `larvae_alive(pool_id)`, `collect_emergence()` que devuelve `(pool_id, n)`. La hembra solo usa `add_lot`; el banco solo usa `PoolWorld`.
*   **Salinidad:** sin interfaz nueva; `salinity_suitability` y el filtro de `salinity_hi_tol_ppt` pasan a leer la salinidad de la celda de la charca.
*   **Estado del mosquito:** `target_pool_id` (−1 sin destino); salen `patch_id`, `days_since_active`, `last_patch_update_row`, `last_patch_update_col` en W3.
*   **Artefacto de 100 m:** `<aoi>_lc_class_fractions_100m.nc`, variable `class_count` (`uint8`, dimensiones `block_y`, `block_x`, `class` = 9), atributos `block_degrees`, `origin_lon`, `origin_lat`, `year`; `contracts.habitat` = "5.0".
*   **Escenarios:** `pools: [{x, y, area, xi}]` y `aquatic[].pool_id`; los E00–E19 se ejecutan con `pools.enabled = false` hasta W3.

**Archivos compartidos y su dueño.**

| Archivo | Dueño | Cuándo |
|---|---|---|
| `mal-core/config/model_constants.yaml`, `model_constants-CHANGELOG.md` | `I` | W0 (aditivo), W3 (retirada) |
| `mal-core/src/mal_core/abm/include/mal_abm_fast/config.hpp`, `src/config.cc`, `src/config_dump.cpp` | `I` | W0, W3 |
| `mal-core/src/mal_core/config_validation.py`, `mal-core/src/mal_core/habitat/config.py`, `habitat/constants.py` | `I` | W0, W3 |
| `include/mal_abm_fast/wire.hpp`, `coordinator.hpp`, `src/coordinator.cpp`, `engine.hpp`, `src/engine.cpp`, `src/main.cpp`, `include/mal_abm_fast/habitat_availability.hpp` | `I` | W2, W3 |
| `src/CMakeLists.txt`, `tests/CMakeLists.txt` | `I` | W0, W2, W3 |
| `tests/golden/*`, `tests/fixtures/make_golden_fixtures.py`, `tests/fixtures/tiny_env.nc` | `I` | W2, W3 |
| `docs/concepts/contracts.yaml` | `I` | W0, W3 |
| `tools/check_no_constants.sh`, `tools/comment_audit_allowlist.txt` | `I` | W3 |

(Las rutas de `include/`, `src/` y `tests/` de esta tabla y de las siguientes cuelgan de `mal-core/src/mal_core/abm/`.)

### 2. Ola 0: contratos y configuración aditiva (`I`)

**Ítems** (todos Modify salvo los marcados Create):
1.  `mal-core/config/model_constants.yaml`: sube `version` de 3 a 4; añade las claves nuevas de la sección 9, **sin retirar ninguna vieja**; `contracts.habitat` → "5.0".
2.  `mal-core/config/model_constants-CHANGELOG.md`: entrada de la versión 4.
3.  `include/mal_abm_fast/config.hpp`, `src/config.cc`, `src/config_dump.cpp`: cargan y vuelcan las claves nuevas; rechazan `humidity.*`, `soil.*`, `lambda_h`, `s_c`, `s_w`.
4.  `mal-core/src/mal_core/config_validation.py`: esquema y rangos de las claves nuevas (`ρ_c` en [0, 1], `A_min < A_max`, `perception_radius_m > 0`, `edge_weight` y `none_weight` en (0, 1], `merge_tolerance` y `merge_lnp_tolerance` > 0, `desicc_late_*` ≥ 0, `water_block_min_fraction` en (0, 1]) y lista de claves prohibidas. `mal-core/src/mal_core/habitat/config.py` y `constants.py`: espejo de Python.
5.  `include/mal_abm_fast/pool_registry.hpp`, `pool_search_index.hpp`, `pool_world.hpp`, `exploration.hpp` (Create): encabezados con los contratos y stubs que compilan; `src/CMakeLists.txt` y `tests/CMakeLists.txt` los incluyen.
6.  `include/mal_abm_fast/mosquito_state.hpp`: añade `target_pool_id` (sin quitar nada aún), con las tres operaciones del SoA (`push_back` en la siembra, `std::swap` en la compactación, `resize`); prueba de ida y vuelta.
7.  `mal-core/src/mal_core/abm/tests/fixtures/make_pool_fixtures.py` (Create): genera `tiny_lc_class_fractions_100m.nc` (un bloque con recuentos conocidos) y escenarios mínimos con charcas; es el fixture de C, E y F.
8.  `docs/concepts/contracts.yaml`: artefacto de 100 m y lista de variables; las versiones no se duplican, salen de `model_constants.yaml` por `version_from`.
9.  Pruebas de configuración (Modify): `mal-core/tests/test_config_loader.py`, `mal-core/tests/test_config_validation.py`, `mal-core/src/mal_core/abm/tests/test_config.cpp`, `test_config_engine_golden.cpp` (cargan las claves nuevas, rechazan las prohibidas; el golden de configuración se regenera).

**Puerta de W0:** `cmake` y `ctest` completos en verde con las claves viejas aún presentes; las pruebas de configuración nuevas pasan.

### 3. Ola 1: paquetes en paralelo

**Paquete A. Calibración e investigación** (`tools/`, `mal-core/config/calibration/`, `mal-core/src/mal_core/habitat/pools.py`, pruebas):

*   `tools/calibrate_competition.py` (Create). Entrada: `muriu2013_density_survival.csv` (columnas `density_per_pot`, `survival`, `pot_area_m2`, `source`). Método: mínimos cuadrados (`scipy.optimize.least_squares`) con `p = s0·K/(K+N)`; puntos de partida y semilla fijos. Salida: `s0`, `K` por maceta y por m², residuos, SSE. **Criterio:** reproduce `s0 = 0,532` y `K = 1 605` larvas/m² con SSE ≤ 0,003 y los residuos impresos (0,44 / 0,29 / 0,12).
*   `tools/calibrate_rain_loss.py` (Create). Priors `ℓ_max ~ U(0,05; 1)`, `Q_ref ~ log-uniforme(1; 100) mm`. Para cada muestra, simula las 26 noches con lluvia con 8 cuencas de 20 larvas por noche y probabilidad de pérdida `p_seca + ℓ(R_i)·r_etapa` (`p_seca` = 5,5 % L1 y 4,2 % L4: el objetivo es el **exceso**). Estadísticos: exceso medio L1 y L4 y Spearman con `R`. Distancia: `|media_L1 − 17,5|/1,2 + |media_L4 − 4,8|/0,5` (errores estándar leídos de la Figura 2, `[EP]`). Aceptación: distancia ≤ 1; 2·10⁵ simulaciones; semilla fija; la región es el conjunto aceptado y el mejor ajuste la muestra de menor distancia. Datos: `paaijmans2007_fig1_nightly_rain.csv` (`doy`, `rain_mm`, `digitization_sd_mm`), digitalizado del PDF (barras vectoriales si existen; si no, WebPlotDigitizer), con una prueba que comprueba que el rango es 0,2–39,8 mm y que hay 26 noches.
*   `tools/calibrate_persistence.py` (Create). Usa `habitat/pools.py`. Escenario: las 32 charcas de Minakawa (`N_0·0,04 km²`) con áreas de la lognormal, un año de la serie de Mbita (`mal-core/config/calibration/mbita_chirps3_1999-03_2000-02.csv`, generado una vez con el loader de CHIRPS v3.0; mientras no exista, con v2.0 y se rehace). "Charca formada" = al menos un día con agua. **Paso 1:** con `ρ_c = 0,9` fijo, ajusta `ρ` ∈ [1; 100] mm y `τ` ∈ [0,5; 10] d a la fracción del año con agua de las formadas (0,169; intervalo 0,11–0,22) con búsqueda en rejilla gruesa y `least_squares`; entrega el perfil de identificabilidad (SSE a lo largo de cada parámetro con el otro reoptimizado). Se reportan, sin ajustar, las ocasiones de 6 d seguidos (8,0 ± 1,7) y el rango. **Paso 2 (opcional):** ajusta `ρ_c` a la correlación de rangos entre área y días con agua de Minakawa (≈0,90–0,95 como orden de magnitud `[EP]`); si no es comparable, se activa la tarea de búsqueda de `ρ_c` (sección 5). No hay otro parámetro: si el paso 1 no entra en el intervalo, se reporta el residuo y decide el autor.
*   `tools/equilibrium_check.py` (Create). Entradas: `N_0`, distribución de áreas, fracción húmeda (de `calibrate_persistence`), forma de competencia, huevos por lote (`gonotrophic.egg_batch_mean`), ciclo gonotrófico, mortalidad adulta (`adults.daily_mort_basal`), fracción de hembras que ponen. Salida: reproducción neta por hembra a densidad baja, `N/K` de equilibrio y abundancia por km² frente al techo del motor (≈235 hembras/km²) y al rango de Costantini (≈10⁴–3·10⁵/km², área de la aldea desconocida). **El resultado se registra en el plan (Open Questions) antes de W2.**
*   `mal-core/src/mal_core/habitat/pools.py` (Create): espejo de Python del registro (área, `ξ`, estado de agua) para los scripts y la prueba E22/E24. Debe coincidir con C++ en la generación (`mix64`, Φ⁻¹); una prueba compara 10⁴ charcas con una salida de C++ de referencia.
*   `mal-core/config/calibration/` (Create): `paaijmans2007_fig1_nightly_rain.csv`, `muriu2013_density_survival.csv`, `minakawa2005_table1.yaml` (Tablas 1 y 2) y las salidas (`rain_loss_region.json`, `persistence_region.json`, `equilibrium_table.csv`).
*   Pruebas (Create): `mal-core/tests/test_calibrate_competition.py`, `test_calibrate_rain_loss.py`, `test_calibrate_persistence.py`, `test_pools_mirror.py`, `test_equilibrium_check.py`.

**Paquete B. Datos** (`mal-commonlib/`, `mal-core/src/mal_core/{ingest,download,prediction}/`, scripts, `mal-core/src/mal_core/abm/wrapper.py`):

*   `mal-commonlib/src/mal_commonlib/data/loaders/chirps.py` y `mal-commonlib/tests/test_chirps.py` (Modify): origen v3.0 con parámetro `version` (v2.0 conservada); sabor `rnl` por defecto; plantilla de URL, formato y caché fijados al listar el directorio real (`data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/`) antes de escribir el patrón; comprobación de tamaño; mm/día.
*   `mal-commonlib/src/mal_commonlib/data/loaders/dynamic_world.py` y `mal-commonlib/tests/test_dynamic_world.py` (Modify): recuentos por clase en bloques de 100 m sobre la retícula geográfica fija con `reduceResolution` de 10 m (contrato del artefacto en la sección 7: máscara de costa aplicada a los 9 planos, píxeles sin dato fuera, recuentos ≤ 100). Plan B documentado: muestreo cada 100 m.
*   `mal-core/src/mal_core/ingest/daily_nc.py` (Modify): escribe el artefacto de 100 m (nuevo contrato `habitat` 5.0); el env NC (`env_nc` "3.0") y sus planos de 1 km no cambian. `mal-core/src/mal_core/ingest/env.py` (Modify): deja de escribir `habitat_patches.gpkg` y su manifiesto (y de usar `candidate_min_ingest`) en W3.
*   `mal-core/src/mal_core/download/catalog.py`, `registry.py`, `manifest.py` (Modify): CHIRPS v3.0 y el artefacto de 100 m obligatorios; el GeoPackage deja de serlo en W3. `mal-core/src/mal_core/abm/wrapper.py` (Modify): pasa la ruta del artefacto y valida que existe y su versión.
*   `mal-core/src/mal_core/prediction/aoi_resolver.py` (`glob("*habitat*.gpkg")`), `mal-core/src/mal_core/cli.py`, `mal-execution/scripts/make_synthetic_aoi.py`, `mal-execution/scripts/cesga-run/prepare_data.sh`, `mal-execution/scripts/hetzner-run/lib/jobs.sh`, `visualize_abm_inputs.py`, `mal-core/src/mal_core/abm/scripts/visualize_inputs.py`, `mal-core/tests/_habitat_fixtures.py`, `mal-core/src/mal_core/abm/tests/test_abm_runner.py` (Modify): dejan de depender del GeoPackage de parches.
*   Pruebas (Modify/Create): `mal-core/tests/test_catalog.py`, `test_manifest.py`, `test_abm_catalog_aoi.py`, `test_spec_retirement_ingest.py`, `test_m12_integration.py`, `test_dominant_class_layer.py` (verifica que los recuentos suman ≤ 100 y que el mar no genera agua).

**Paquete C. Motor: charcas** (`include/mal_abm_fast/{pool_registry,pool_search_index,pool_world,env_reader,prng}.hpp`, `src/…`, pruebas):

*   `pool_registry.hpp/.cpp` (port de `escalas` + modificar). Conserva de `escalas` el muestreo de Poisson por inversión y la estructura en arreglos planos; cambia: sin `depth_max`, sin balance en mm, sin binomial negativa, sin clase dominante; entran `ξ` (con `Φ` por `0,5·erfc(−x/√2)` y `Φ⁻¹` por el algoritmo racional de Acklam, error ≈10⁻⁹), el área lognormal truncada, la generación por bloque de 100 m (semilla `mix64(semilla, ix, iy, tipo, j)`; `n` de `j = 0`; cuatro uniformes `x`, `y`, `q`, `ε` en (0,1) abierto) y las charcas permanentes de agua y humedal por bloque.
*   `pool_search_index.hpp/.cpp` (port): rejilla CSR con bins de tamaño `R`, construida **una vez**; consulta por 3×3 bins con distancia exacta; sin filtro de agua (se aplica en `PoolWorld`).
*   `pool_world.hpp/.cpp` (port): une registro, índice y `z`; `is_wet` y `wet_pools_within`; estado dinámico (racha seca) solo de charcas con cohortes.
*   `env_reader.hpp/.cpp` (Modify): lee el artefacto de 100 m, valida versión y recuentos ≤ 100; el env NC 3.0 sigue igual; falla con mensaje claro si falta el artefacto. `prng.hpp/.cpp` (Modify): añade `mix64(a, b, …)` (encadena `splitmix64(uint64_t& state)` en orden fijo) y el conversor a uniforme abierto.
*   Pruebas (Create/Modify): `tests/test_pool_registry.cpp`, `test_pool_search_index.cpp`, `test_pool_world.cpp`, `test_env_reader.cpp`, `test_prng.cpp`.

**Paquete D. Motor: acuático** (`include/mal_abm_fast/{aquatic_cohort_bank,aquatic_stress,aquatic_stages}.hpp`, `src/aquatic_cohort_bank.cpp`, pruebas):

*   `aquatic_cohort_bank.hpp/.cpp` (Modify): clave `(pool_id, día de llegada, etapa, instar)` (hoy `(patch_id, stage, instar)`); campos `count`, `development`, `ln_p`, `φ`; operaciones del orden diario de la sección 8 (pasos 3 a 5 y 8) con `p = s0·K/(K+N)`, `N` compartido por charca y día, `p^Δφ_eff`, fusión con `δ_fus` y `|Δ ln p|`. RNG derivado de la semilla de corrida (`derive_substream_seed`).
*   `aquatic_stress.hpp` (Modify): sale `washout_fraction` (umbral de 40 mm); entra `rain_loss(R, instar)` con el exceso `ℓ_max·(1 − e^(−R/Q_ref))·stage_ratio`; la desecación pasa a ser por charca con las constantes de huevos y L1–L2 y las tardías (`desicc_late_*`) para L3–L4 y pupas.
*   Pruebas (Create/Modify): `tests/test_competition.cpp` (BH por lote, `N` compartido, permutación de hembras, `p^φ` con 8 y 17,8 d), `test_rain_loss.cpp`, `test_cohort_merge.cpp`, `test_desiccation.cpp`, `test_lifecycle.cpp` (se reescribe), `test_pool_water.cpp` (se reescribe).

**Paquete E. Motor: hembra** (`include/mal_abm_fast/{mosquito_state,mosquito_submodel,host_cascade,exploration,seeding,transmission}.hpp`, `src/…`, pruebas):

*   `mosquito_state.hpp`, `src/mosquito_state.cpp` (Modify): en W3 salen `patch_id`, `days_since_active`, `last_patch_update_*`.
*   `mosquito_submodel.hpp/.cpp` (Modify): sale `update_patch_id`; la emergencia toma la posición de la charca; búsqueda diaria de la grávida (sección 4): consulta de charcas con agua en `R`, pesos, sorteo con "ninguna", `target_pool_id`, llegada el mismo día con `add_lot`, lote perdido si la charca está seca o la hembra muere. Constantes por clave (`daily_move_capacity_m`, `oviposition.timeout_days`), sin literales.
*   `host_cascade.hpp/.cpp` y `exploration.hpp/.cpp` (Modify/Create): extrae `explore_step` (hoy atada a `Flight`, `t_left` y `band_radius`) como función pura `explore_step(pos, rumbo, paso, rng) → (pos', rumbo')`; la búsqueda de huésped la sigue usando sin cambios de comportamiento (las pruebas de la cascada son la red de seguridad).
*   `seeding.hpp`, `src/seeding.cpp` (Modify): la siembra inicial de inmaduros se hace en charcas del registro.
*   `transmission.hpp`, `src/transmission.cpp` (Modify): quitan referencias a `patch_id`.
*   Pruebas (Create/Modify): `tests/test_gravid_search.cpp` (charca a 69 m desde el borde del bin encontrada, a 71 m no; pesos; "ninguna"; llegada con charca seca; timeout de 7 d), `test_exploration.cpp`, `test_mosquito_submodel.cpp`, `test_gonotrophic.cpp`, `test_host_cascade.cpp`, `test_seeding.cpp`, `test_scenario_seeding.cpp`, `test_transmission.cpp`, `test_transmission_chain.cpp`.

**Paquete F. Salidas y escenarios** (`include/mal_abm_fast/{output_contract,viz,viz_tx,debug_parquet_writer,transmission_output}.hpp`, `src/…`, `tests/scenarios/`, `mal-core/src/mal_core/scoring/`, `mal-core/src/mal_core/habitat/` salvo `config.py` y `constants.py`):

*   Salidas (Modify): la banda 1 `adult_patch_count` pasa a `adult_cell_count`; el JSON acuático escribe `top_cells` y `top_pools` en lugar de `top_patches`; `contracts.cogs_state` sube de versión con el cambio de nombre y `docs/concepts/contracts.yaml` (`bands`, `band_names`) se actualiza en el mismo cambio; `debug_parquet_writer` cambia `soa.patch_id` por `pool_id` donde corresponda. `viz.cpp`/`viz_tx.cpp`: el punto de oviposición se dibuja por charca. Pruebas: `tests/test_viz_tx.cpp`, `test_state_cog.cpp`, `test_transmission_output.cpp`.
*   Escenarios (Create/Modify): `tests/scenarios/E20.json` a `E26.json` (duración, réplicas, semillas y tolerancias dentro del JSON); `E07.json` (criadero a una distancia dentro de 70 m y **aserción nueva** de emergencia en la posición de la charca; la actual solo comprueba `0 < emerged <= seeded`); `catalog.yaml`, `harness.py` (esquema con `pools` y `aquatic[].pool_id`; compatible con E00–E19 mientras `pools.enabled = false`), `test_scenarios.py`; `mal-core/tests/test_scenario_manifest.py` (verificar).
*   Scorers (Modify), en W3 sobre el modo de charcas: `d19_pool_persistence.py` (fracción de charcas con agua frente a `z`: celda con `z` fijo 0,5 da 0,5 ± 0,05), `d20_washout_response.py` (se reescribe: `ℓ(0) = 0`, monótona y saturante, y su media sobre las 26 noches de Paaijmans reproduce 17,5 % y 4,8 % dentro de 1 error estándar; casos `R` = 0, 10 y 40 mm), `d15_persistence.py` (lee `top_cells`). `d1_habitat_occupancy.py` no lee el potencial y no cambia. Pruebas: `mal-core/tests/test_scoring_pools.py`, `test_habitat_python_contract.py`.
*   `mal-core/src/mal_core/habitat/` (Modify en W3): `aquatic_stress.py` pasa a contener `rain_loss`; `availability.py` conserva la recursión de `z`; `potential.py` y `capacity.py` se **conservan hasta que no queden importadores** y se borran en W3 (consumidores: `ingest/env.py`, `ingest/daily_nc.py`, `make_synthetic_aoi.py`, `d19_pool_persistence.py`, `test_m12_integration.py`, `test_scoring_pools.py`, `test_habitat_python_contract.py`, `tools/gen_concepts_values.py`, `tools/check_no_constants.sh`); `README.md` y `__init__.py` se actualizan.

**Paquete G. Documentación** (`docs/`, `tools/gen_concepts_values.py`, READMEs):

*   `docs/concepts/abm/odd-2010-malariasentinel.tex` (Modify), en partes: hábitat (la primera frase dice "humedad significa solo `z`"), fase acuática (competencia por lote, pérdida por lluvia, desecación), oviposición (percepción de 70 m, vuelo comprometido), tabla de parámetros, sección de incoherencias (se resuelven las de `k_ref`, umbral de 40 mm), y la decisión de la sección 12 con sus seis razones.
*   `docs/concepts/ingest/ingest.tex`, `ingest/questions.md`, `download/download.tex` (Modify): CHIRPS v3.0, bloques de 100 m, retirada del GeoPackage. `docs/concepts/scoring/scoring.tex`, `scoring/questions.md` (Modify): scorers `d15`, `d19`, `d20`. `docs/concepts/abm/questions.md` (Create si se decide; hoy `ingest/`, `download/` y `scoring/` lo tienen).
*   `tools/gen_concepts_values.py` (Modify; hoy extrae `K_REF_DIAG_PER_KM2` de `capacity.py`) y `docs/concepts/generated/*.tex` (Regenerate); recompilar `abm.pdf`, `ingest.pdf`, `scoring.pdf`, `download.pdf`.
*   `docs/plans/in-process/individualization-and-movement.md` (Modify, al final de W4): marca como sustituidos los Pasos 7, 9 y 11 y la §9. `docs/plans/in-process/criaderos-subcelda-10m.md` (Modify): sustituido por este plan. `docs/plans/in-process/odd-fixes/01-habitat-and-environment.md`, `02-aquatic-phase.md`, `05-parameters-and-calibration.md`, `07-engine-hygiene.md`, `README.md` y `docs/plans/in-process/urgent-fixes.md` (Modify, verificar): citan `k_ref` y `oviposition.scale_m`. `docs/designs/SITEMAP.md` (Modify). `mal-core/src/mal_core/abm/README.md` (Modify; `mal-core/README.md` no contiene referencias y no cambia).

### 4. Ola 2: integración (`I`)

*   `include/mal_abm_fast/wire.hpp`, `coordinator.hpp`, `src/coordinator.cpp`, `engine.hpp`, `src/engine.cpp`, `src/main.cpp`, `habitat_availability.hpp` (Modify): el motor crea el registro al arrancar, llama a las olas de C, D y E en el orden de la sección 8, y expone la opción `pools.enabled` (apagada por defecto). `src/CMakeLists.txt`, `tests/CMakeLists.txt` (Modify): entran las fuentes y pruebas de los paquetes.
*   `tests/test_engine.cpp`, `test_coordinator.cpp`, `test_smoke.cpp`, `test_climate.cpp`, `src/climate.cpp`, `include/mal_abm_fast/climate.hpp` (Modify): se adaptan a la opción. Goldens del modo de charcas nuevos en `tests/golden/` (Create).
*   **Puerta de W2:** con `pools.enabled = false`, E00–E19 idénticas bit a bit a la base; con la opción encendida pasan E20, E21, E22, E23 y E26 y se ejecutan E24 y E25; determinismo (dos corridas con la misma semilla, byte a byte).

### 5. Ola 3: retirada y migración

*   **`I` (C++):** `include/mal_abm_fast/habitat_engine.hpp`, `src/habitat_engine.cpp`, `tests/test_habitat_engine.cpp`, `include/mal_abm_fast/oviposition_seeking.hpp`, `src/oviposition_seeking.cpp` (Delete); quitar de `wire.hpp` `PatchState`, `HabitatPatch`, `k_habitat`, `OVIPOSITION_SCALE_M()`, `LARVA_BH_S0()` y `LARVA_BH_ALPHA()`; limpiar GDAL y GeoPackage de `src/CMakeLists.txt`; cambiar el valor por defecto a `pools.enabled = true`; regenerar `tiny_env.nc` (sin GeoPackage), los goldens y `tests/golden/state_seed42_day5.json` y `golden/README.md`; retirar las claves viejas del YAML y de `config.*`, `config_validation.py` y `habitat/config.py`/`constants.py` según la tabla de migración. `tools/check_no_constants.sh`, `tools/comment_audit_allowlist.txt` (Modify).
*   **`F` (Python):** migración de los consumidores listados en el paquete F, y después el borrado de `potential.py` y `capacity.py`.
*   **`G` (docs):** regeneración de `docs/concepts/generated/` y `docs/reference/` (HTML de Doxygen y pdoc).
*   **Puerta de W3:** build completo, `ctest` y `pytest` en verde y la guarda de referencias retiradas (búsqueda de `k_ref`, `wash_threshold_mm`, `oviposition.scale_m`, `habitat_potential`, `PatchState`, `patch_id`, `larva_bh_*`, `rng.aquatic_seed_*` acotada a `mal-core/`, `mal-commonlib/`, `mal-execution/`, `tools/` y `docs/concepts/`, sin `docs/reference/` generado ni `docs/plans/completed/`).

**Tabla de migración de claves del YAML.**

| Clave | Acción | Destino o motivo |
|---|---|---|
| `version` (3) | Cambia | 4 |
| `contracts.env_nc` ("3.0") | Conserva | El env NC no cambia |
| `contracts.habitat` ("4.0") | Cambia | "5.0" (artefacto de 100 m) |
| `contracts.cogs_state` | Cambia | Sube de versión si cambia `adult_patch_count` (paquete F) |
| `habitat_types.types`, `dynamics` | Cambia | Los tipos generados `open`, `crop`, `urban` mapean a las claves de peso `open_pluvial`, `crop_pluvial`, `urban_persistent`, `surface_persistent`, `wetland_persistent`; la dinámica es pluvial para los tres primeros y permanente para los dos últimos |
| `habitat.activation_min_engine`, `candidate_min_engine` | Retira (W3) | Ya no hay parches |
| `pluvial.rain_scale_mm`, `dry_memory_days`, `delta_days`, `cold_start_z` | Conserva | `ρ`, `τ` (E24 recalibra) |
| `aquatic_stress.desicc_*`, `vulnerable_instar_max` | Conserva | Por charca; `vulnerable_instar_max` se mantiene (L1–L2 usan las constantes existentes) |
| `aquatic_stress.wash_threshold_mm`, `wash_fraction_max` | Retira (W3) | `rain_loss.*` |
| `urban.beta_urban`, `rain_pools_built_damage` | Retira (W3) | Sin pesos de cobertura |
| `species.k_ref` | Retira (W3) | `larva.capacity_per_m2` |
| `species.default_species` | Conserva | Fila para velocidad, presupuesto de vuelo y salinidad |
| `species.<fila>.weights` | Conserva | `species.neutral.weights` da `w_tipo` |
| `species.<fila>.salinity_opt_ppt`, `salinity_hi_tol_ppt`, `salinity_slope` | Conserva | Sin cambio; el rediseño por especie va en `m7-3-multi-species.md` |
| `species.<fila>.daily_move_capacity_m`, `olfactory_radius_m`, `exploration_range_m` | Conserva | Presupuesto y exploración |
| `capacity.persistent_availability` | Retira (W3) | Sin disponibilidad por tipo |
| `ingest.candidate_min_ingest` | Retira (W3) | El censo de candidatos desaparece |
| `oviposition.scale_m`, `detect_range_m`, `step_m`, `min_attraction` | Retira (W3) | `perception_radius_m`, `edge_weight`, `none_weight` |
| `oviposition.timeout_days` | Conserva | 7 d |
| `dispersal.snap_radius_m` | Retira (W3) | Sin afiliación a parche; la dispersión eólica deja de llamar a `update_patch_id` |
| `aquatic_stages.larva_bh_s0`, `larva_bh_alpha` | Retira (W3) | `larva.*` |
| `aquatic_stages.egg_daily_mort`, `pupa_daily_mort`, `last_larval_instar`, `salinity_missing_psu` | Conserva | Sin cambio |
| `rng.aquatic_seed_washout`, `aquatic_seed_stage_mortality`, `aquatic_seed_larva_mortality` | Retira (W3) | Claves muertas: el banco ya usa `derive_substream_seed` |
| `thermal.*`, `gonotrophic.*`, `adults.*` | Conserva | Sin cambio |

### 6. Ola 4: verificación, barridos y búsquedas

*   **Barridos** de la sección 11 (paquete A y `I`): una corrida de referencia y una por barrido, con la métrica "abundancia media de adultos del AOI de prueba de Accra entre los días 60 y 179" frente a la referencia; los que pasen del 10 % se promueven a pregunta abierta.
*   **Escala (paquete B e `I`):** un año de Accra con 10⁵ hembras; mide memoria pico y tiempo.
*   **Agentes de búsqueda** (cada uno recibe un resumen autocontenido y devuelve una cifra con sus fuentes):
    *   **`ρ_c`:** si el paso 2 de E24 no se puede ejecutar, busca estudios que relacionen el tamaño de una charca con su persistencia; devuelve la mejor cifra estimada, que se deja como `[EP]` mencionando los estudios y la Premisa 4.
    *   **CHIRPS v3.0:** lista el directorio `daily/` y confirma nombres, formato y sabor.
*   **Documentación (`G`):** la revisión de coherencia sin diferencias (comando de `docs/concepts/coherence-review.md`) y los documentos de `ingest` y `download` actualizados.

### 7. Lista cerrada de pruebas

| Prueba | Archivo | Ola | Aserción y tolerancia |
|---|---|---|---|
| Poisson por inversión | `tests/test_pool_registry.cpp` | W1-C | Media y varianza de 10⁵ sorteos con λ = 1 y λ = 8 dentro de ±1 % |
| Φ y Φ⁻¹ | `tests/test_pool_registry.cpp` | W1-C | `Φ(Φ⁻¹(q)) = q` con error ≤ 10⁻⁹ para `q` en [10⁻¹², 1 − 10⁻¹²]; `Φ⁻¹` finita para los uniformes del generador |
| Lognormal truncada | `tests/test_pool_registry.cpp` | W1-C | 100 % de las áreas en `[A_min, A_max]`; mediana ±5 % de 3,8 m² con 10⁵ charcas |
| `ξ` desde el área | `tests/test_pool_registry.cpp` | W1-C | Uniforme (Kolmogorov–Smirnov, p > 0,01); correlación de rangos área–`ξ` = −(6/π)·arcsin(ρ_c/2) ± 0,02 para `ρ_c` ∈ {0; 0,9; 1}; con `ρ_c = 1`, `ξ = 1 − q` |
| Invariancia a la bbox | `tests/test_pool_registry.cpp` | W1-C | Dos AOI que se solapan generan las mismas charcas en la zona común |
| Charcas permanentes | `tests/test_pool_registry.cpp` | W1-C | Un bloque con `f₀ ≥ 0,01` genera una charca con `ξ = 0` y área `f₀·a_b`; bloque de mar sin charca |
| Consulta de radio | `tests/test_pool_search_index.cpp` | W1-C | Charca a 69 m desde el borde del bin encontrada; a 71 m no |
| E22 | `tests/test_pool_world.cpp` | W1-C | Fracción con agua = `z` ± 0,02 con 10⁴ charcas aleatorias |
| Compactación del SoA | `tests/test_mosquito_submodel.cpp` | W0/W1-E | Los campos nuevos coinciden con una copia de referencia tras `push_back`, `swap` y `resize` |
| BH por lote | `tests/test_competition.cpp` | W1-D | Dos lotes simultáneos reciben el mismo `p` con cualquier permutación; `p` ± 0,01 con duración larval de 8 y de 17,8 d |
| Fusión de cohortes | `tests/test_cohort_merge.cpp` | W1-D | Retraso máximo de emergencia ≤ `δ_fus` × duración de la etapa; no se fusiona con `|Δ ln p|` ≥ 0,05 |
| Pérdida por lluvia | `tests/test_rain_loss.cpp` | W1-D | `ℓ(0) = 0`; monótona y saturante; media de exceso sobre las 26 noches dentro de 1 error estándar |
| Desecación tardía | `tests/test_desiccation.cpp` | W1-D | Con las constantes por defecto, supervivencia de L3–L4 tras 4,5 d secos = 9 % ± 1 % |
| Búsqueda de la grávida | `tests/test_gravid_search.cpp` | W1-E | Pesos y probabilidades del CUJ 2 (0,62 / 0,12 / 0,26) ± 0,02 con 10⁵ sorteos; charca seca al llegar → lote perdido; timeout de 7 d |
| Exploración | `tests/test_exploration.cpp` | W1-E | La búsqueda de huésped da los mismos resultados que antes de la extracción (E01–E19) |
| Rechazo de claves | `tests/test_config.cpp`, `mal-core/tests/test_config_validation.py` | W0 y W3 | Claves retiradas y prohibidas rechazadas con mensaje; lista exacta |
| Recuentos de 100 m | `mal-core/tests/test_dominant_class_layer.py` | W1-B | Suman ≤ 100 por bloque; mar sin agua |
| CHIRPS v3.0 | `mal-commonlib/tests/test_chirps.py` | W1-B | Plantilla de URL, lectura, recorte y mm/día con un fichero de ejemplo |
| Scripts | `mal-core/tests/test_calibrate_*.py` | W1-A | Reproducen sus salidas con semilla fija |
| E20 | `tests/scenarios/E20.json` | W2 | Curva ajustada ±0,02; desviación respecto de lo observado ≤ 0,035 por punto; 200 réplicas |
| E21 | `tests/scenarios/E21.json` | W2 | Exceso medio 17,5 % L1 y 4,8 % L4 dentro de 1 error estándar; 200 réplicas |
| E23, E26 | `tests/scenarios/E23.json`, `E26.json` | W2 | Según la sección 10 |
| E24, E25 | informes | W4 | Se reportan (E25 sin umbral y fuera de toda puerta) |

### 8. Verificación y umbrales

*   **Compilación:** `cmake` del ABM sin errores y `uv sync --all-packages`.
*   **Pruebas:** `ctest` en el directorio de build del ABM (todas las de la base más las nuevas); `cd mal-core && uv run pytest tests -v` (incluye `-k scoring`) y `uv run pytest` de `mal-commonlib`.
*   **Calidad:** `ruff check` sobre Python y el linter de C++ que use el proyecto sobre el `compile_commands.json` existente.
*   **Reproducibilidad:** dos corridas con la misma semilla byte a byte; el paisaje de charcas no cambia con la bbox.
*   **Escala `[EP]`:** registro ≤ 150 MB; corrida de un año de Accra con 10⁵ hembras ≤ 2× el tiempo de la base y ≤ 1 GB de pico. Si se superan, la corrida se aborta con mensaje y el plan se revisa (el criterio de abandono). Estimación analítica previa de cohortes vivas: ≈ lotes por día × duración del ciclo acuático (≈20 d) × etapas e instares; con 10⁵ hembras y un lote cada 2–3 días, del orden de 10⁵–10⁶ subcohortes `[EP]` (cálculo, sin medir).
*   **Barridos:** los de la sección 11, con la métrica y el umbral de promoción de la sección 11.
*   **Revisión de coherencia:** se corre en local; la revisión agéntica corre en el pull request, que abre el usuario, y no forma parte de ninguna puerta.

### 9. Cierre

Tras W4: mover este plan a `docs/plans/completed/charcas-individuales.md` (Move), actualizar el SITEMAP y borrar los informes temporales (`*_report.md`, borradores) que hayan quedado.

## Risks & Mitigations

La sección 11 del Technical Plan registra cada supuesto `[EP]` con su plan; esta tabla recoge los riesgos de ejecución.

| Riesgo | Impacto | Mitigación |
|---|---|---|
| E24 no alcanza el 0,17 con `ρ` y `τ` en rango | `ρ` y `τ` quedan fuera de lo razonable | Se reporta el residuo y decide el autor; no hay parámetro de reserva (Alternativa P) |
| La capacidad por área no regula la población | Abundancia sin ancla | Análisis de equilibrio (paquete A) antes de la ola de integración; decisión registrada en el plan |
| Cuota o tiempo de Earth Engine para los bloques de 100 m | No hay artefacto de 100 m | Plan B: muestreo cada 100 m con su error declarado (≈0,046 para una fracción de 0,3) |
| Nombres de fichero o sabor de CHIRPS v3.0 | El loader no encuentra datos | Listar el directorio antes de escribir la plantilla; v2.0 disponible detrás de `version` |
| Salinidad de la celda (SMAP, ≈40 km, superficie marina) no es la del agua de una charca | El efecto de la salinidad solo es fiable en celdas costeras | Declarado en la sección 11, fila 26 y diferido a `m7-3-multi-species.md`; `salinity_missing_psu` = 0 en el interior |
| Memoria o tiempo de las cohortes | Corrida inviable | Estimación analítica, criterio de abandono (≤ 2× tiempo, ≤ 1 GB) y fusión con `δ_fus` |
| Conflictos entre agentes en paralelo | Fusiones difíciles | Propiedad exclusiva de archivos, contratos congelados, integrador único |
| Consumidores del código retirado | Build roto | Retirada solo en la ola 3, tras migrar los consumidores, con guarda de referencias |
| Descarga externa (CHIRPS, Earth Engine) | Integridad y disponibilidad | Comprobación de tamaño en el manifiesto; sin credenciales nuevas. Seguridad: no aplica más allá de la integridad de la descarga |
| Reproducibilidad entre el espejo de Python y C++ | Calibraciones que no coinciden con el motor | Prueba que compara 10⁴ charcas de ambos |

## Apéndice A. Evidencia que sustenta las decisiones (Premisas)

Resumen de las cinco hojas de literatura que citan las secciones anteriores (revisión hecha para este plan en noviembre de 2026; abstracts y páginas de acceso abierto, no todos los artículos completos; sesgo hacia *An. gambiae* s.l. de Kenia).

*   **Premisa 1: los mosquitos tienen preferencias entre charcas.** Las hembras grávidas no ponen al azar: discriminan por calidad del agua, edad del hábitat y señales químicas; la preferencia es probabilística. Las señales demostradas actúan a metros, no a cientos. 1c: esquema mixto de movimiento aleatorio de base más orientación cuando el agua está cerca; los desplazamientos medidos son de cientos de metros (máximo 661 m).
*   **Premisa 2: los mosquitos van a charcas.** Tras alimentarse, la hembra busca masas de agua a decenas o cientos de metros; ≈60 % pone tras una ingesta (Beier 1996). Para *An. gambiae* s.l., el sitio típico es una charca pequeña, temporal y soleada.
*   **Premisa 3: competencia.** Hay competencia larvaria (Muriu 2013). La hembra detecta larvas conespecíficas con signo variable (atrae con larvas jóvenes, repele con larvas tardías), sin evitar la competencia de forma fiable.
*   **Premisa 4: tamaño y propiedades por terreno.** 4b: el terreno influye en cuánto dura una charca (cima 16–17 d frente a arroyo 50–64 d, Himeidan 2009). 4c: no hay evidencia directa de que el tamaño varíe con el terreno.
*   **Premisa 5: humedad y cobertura.** 5b: lluvia acumulada, humedad del suelo y nivel freático **se correlacionan** con cuándo hay agua y cuánto dura; los agregados mensuales no bastan sin separar por tipo de agua (Hardy 2013). 5c: en Accra y Sekondi-Takoradi el 74,5 % de los hábitats son artificiales y el mayor rendimiento está en la agricultura de regadío urbana; nadie ha comparado la acumulación de agua en zonas construidas con zonas de pasto. 5d: cultivo, pasto y humedal son las coberturas con más evidencia, casi toda de Kenia occidental; el riego aumenta la probabilidad de hábitat.

**Siglas.** ABC: computación bayesiana aproximada. CSR: formato disperso por filas (índice espacial). JRC: capa de agua superficial del Joint Research Centre. SoA: estructura de arreglos (campos del mosquito). Env NC: NetCDF de entorno del ingest. Goldens: salidas de referencia de las pruebas. Surrogate: modelo entrenado con salidas del ABM. bbox: caja envolvente del AOI. IMERG: precipitación horaria de satélite. `M14`: fórmula de evaporación del plan de pozas de 10 m, que este plan no usa.

## Apéndice B. Pseudocódigo de referencia

```text
# Generación del registro (una vez, al arrancar)
para cada bloque b de 100 m con recuentos c[0..8]:
    a_b = área del bloque (km²) ; f[k] = c[k] / 100
    para cada tipo g en {open (2+5+7), crop (4), urban (6)}:
        s = mix64(semilla, ix, iy, g, 0) ; n = Poisson_inversión(N0 · a_b · f_g, s)
        para j en 1..n:
            s = mix64(semilla, ix, iy, g, j)
            x, y, q, eps = 4 uniformes abiertos de s
            A  = exp(mu + sigma · Φ⁻¹(Φlo + q·(Φhi − Φlo)))        # lognormal truncada
            ZA = Φ⁻¹(q) ; Y = rho_c·ZA + sqrt(1 − rho_c²)·Φ⁻¹(eps)
            xi = 1 − Φ(Y)
    para cada clase de agua k en {0 (surface), 3 (wetland)} con f[k] ≥ 0.01:
        una charca permanente: area = f[k]·a_b, xi = 0, posición uniforme

# Elección de la hembra grávida sin destino (una vez al día)
cand = charcas con agua a ≤ R de la hembra, con salinidad < tope
para j en cand: A_j = (w_tipo(j) / w_max) · exp(−d_j / s)        # s = R / ln(1/edge_weight)
sortear entre cand y "ninguna" con pesos {A_j, A_0}
si elige j*: target_pool_id = j* ; llega hoy ; si la charca está seca: lote perdido
si no: explore_step × n y repetir mañana ; al 7º día abandona el lote

# Llegada de lotes (paso 8 del orden diario)
para cada charca con lotes hoy:
    N = larvas vivas L1–L4 + Σ lotes de hoy ; K = kappa · area
    p = s0 · K / (K + N)  → todos los lotes de hoy ; ln_p = ln(p)
cada día, por subcohorte con avance de fase Δφ y factor de salinidad actual s_hat:
    supervivientes ~ Binomial(count, exp(ln_p · Δφ) · s_hat^Δφ) ; φ = (instar − 1 + desarrollo) / 4

# Pérdida por lluvia (paso 3) y desecación (paso 4)
si R > 0 y la charca tiene agua: perdidas ~ Binomial(n, ℓ_max · (1 − exp(−R/Q_ref)) · stage_ratio[instar])
si la charca no tiene agua: huevos y L1–L2 con (grace 5 d, 0,10, 0,3) ; L3–L4 y pupas con (grace 1 d, 0,5/d)
```

## References

Nivel de lectura: **TC** texto completo leído para este plan; **R** resumen o ficha de literatura; **P** página o referencia citada por otro documento, no abierta.

| Referencia | Usada para | Lectura |
|---|---|---|
| Paaijmans KP, Wandago MO, Githeko AK, Takken W (2007). Unexpected high losses of *Anopheles gambiae* larvae due to rainfall. PLoS ONE 2(11):e1146. doi:10.1371/journal.pone.0001146 | Pérdida por lluvia: 17,5 % L1 y 4,8 % L4 de exceso, 0,2–39,8 mm, 26 noches con lluvia | TC |
| Muriu SM, Coulson T, Mbogo CM, Godfray HCJ (2013). Larval density dependence in *Anopheles gambiae* s.s., the major African vector of malaria. J Anim Ecol 82(1):166–174. doi:10.1111/1365-2656.12002 | Supervivencia a pupa 0,43 / 0,32 / 0,09 con 32 / 128 / 512 larvas por maceta de 0,096 m² | R (cifras de las fichas y del plan de la rama `escalas`; abrir el artículo antes de la ola 1) |
| Minakawa N, Sonye G, Yan G (2005). Relationships between occurrence of *Anopheles gambiae* s.l. and size and stability of larval habitats. J Med Entomol 42(3):295–300 | `N_0` (32 charcas en ≈0,04 km²), 61,8 ± 10,5 d con agua, tamaño y estabilidad | TC |
| Forson AO, Hinne IA, Sraku IK, Afrane YA (2023). Larval habitat stability and productivity in two sites in Southern Ghana. Malar J 22:74. doi:10.1186/s12936-023-04498-2 | Distribución de tamaños de hábitat (323 / 106 / 6 de 435 observaciones) | TC |
| Eneh LK, Fillinger U, Borg-Karlson A-K, Kuttuva Rajarao G, Lindh J (2019). *Anopheles arabiensis* oviposition site selection in response to habitat persistence and associated physicochemical parameters, bacteria and volatile profiles. Med Vet Entomol 33(1):56–67. doi:10.1111/mve.12336 | Clima de Mbita (1 769 mm anuales, 2010–2013) | TC |
| Mwingira VS et al. (2020). J Med Entomol 57(3):657–666. doi:10.1093/jme/tjz172; Schoelitsz B et al. (2020). J Chem Ecol 46(4):397–409. doi:10.1007/s10886-020-01175-5; Munga S et al. (2006). J Med Entomol 43(2):221–224. doi:10.1093/jmedent/43.2.221 | Señal de larvas (Non-Goals) | TC |
| Sumba LA et al. (2008). J Chem Ecol 34(11):1430–1436. doi:10.1007/s10886-008-9549-5 | Señal de larvas (Non-Goals) | R |
| Lorenz LM et al. (2013). Parasit Vectors 6:131 | Atracción por olor de huésped: 30 m (campo), 70 m (túnel de semi-campo) | R (revisión de alcance sensorial del autor, 2026-11-25) |
| Odero JO et al. (2019). Malar J 18:286. doi:10.1186/s12936-019-2917-5; Herrera-Varela M et al. (2014). Malar J 13:133. doi:10.1186/1475-2875-13-133 | Reparto del lote entre charcas | R |
| Midega JT et al. (2007). J Med Entomol 44:923 (PMC2705338) | Distancia máxima de vuelo 661 m | R |
| Himeidan YE et al. (2009). Malar J 8:234; McCann RS et al. (2014). Int J Health Geogr 13:17 | Duración de charcas (16–64 d; 20–40 d) | R / P |
| Gimnig JE et al. (2002). J Med Entomol 39:162–172 | Prior de capacidad (0,13 larvas/cm², dato no publicado en el artículo); desarrollo y tamaño | R |
| Gimnig JE et al. (2003). Egg hatching, larval movement and larval survival of the malaria vector *Anopheles gambiae* in desiccating habitats. Malar J 2:20 | Supervivencia de L4 en desecación (≈113 h como máximo estimado); la humedad del suelo prolonga la supervivencia | R (resumen y fragmentos, según la investigación del autor) |
| Revisión de diapausa en *An. gambiae* s.l. (PMC4257857); Hidalgo et al. (2016), Parasit Vectors 9:565 | No hay evidencia de diapausa en larvas; huevos 2–3 semanas en desecación (de segunda mano) | P |
| Funk C et al. (2026). CHIRPS v3.0, Sci Data 13:718. doi:10.1038/s41597-026-07096-4; conjunto de datos doi:10.15780/G2JQ0P | Lluvia diaria, 0,05°, CC BY 4.0, publicado el 2025-01-01 | R (página y README de CHC) |
| Yamana TK, Eltahir EAB (2013). Parasit Vectors 6:235. doi:10.1186/1756-3305-6-235; Hardy A et al. (2013). PLoS ONE (PMC3849348) | Nivel freático y humedad del suelo: citadas solo para justificar que se descarten (sección 12) | R |
| Bayoh MN, Lindsay SW (2003). Bull Entomol Res 93:375–381 | Curva de desarrollo larval del motor | P (ya citada en el YAML) |
| Costantini C et al. (1996) | Abundancia de hembras en una aldea (150 000–350 000, área desconocida) | R |

--------------------------------------------------------------------------------

*Drafted with EGM*
