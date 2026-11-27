# Charcas individuales, humedad como duración y competencia calibrada

*   **Author:** david-fm
*   **Status:** Plan redactado, pendiente de la revisión EGM y de su ejecución
*   **Date:** 2026-11-27
*   **Base:** rama `sim/individualization-movement` (`5b2a4a2`); este plan vive en la rama `sim/charcas-individuales`.
*   **Origen:** fusión de dos implementaciones del problema de las charcas (`sim/criaderos-clases`, que mantiene la celda y quita la búsqueda de criadero; `worktree-criaderos-escalas-deteccion`, que implementa pozas de 10 m con índice de 60 m) con un plan de charcas individuales, más cinco hojas de evidencia de literatura y siete artículos leídos en texto completo (Paaijmans 2007, Minakawa 2005, Forson 2023, Mwingira 2020, Schoelitsz 2020, Munga 2006, Eneh 2019). Este plan es autocontenido: no depende de esos documentos, de las ramas ni de los borradores intermedios.

--------------------------------------------------------------------------------

*Tiers de las magnitudes* (heredados de `individualization-and-movement.md`): `[M]` medido en esta plataforma; `[P]` publicado, con referencia; `[EP]` estimación propia sin respaldo directo, que no se "mejora" sin dato; `[NR]` no aplica en esta versión. Un número sin tier no entra.

## Overview

MalariaSentinel simula la transmisión de malaria en Ghana y en áreas concretas del país (AOI). El ABM (`mal_abm_fast`, C++) simula mosquitos *Anopheles* que nacen en agua, se alimentan de personas y ponen huevos.

Hoy el agua se describe por celda de 1 km²: un potencial estático por tipo de hábitat, un estado de humedad `z` que depende solo de la lluvia, una capacidad `k_ref` por celda y la competencia de Beverton-Holt por celda. La hembra elige sitio con una atracción `potencial × e^(−d/50 m)`.

Este plan sustituye ese modelo de agua por **charcas individuales**. Cada charca tiene una posición en metros locales, un tipo de terreno, un área, un umbral de humedad `ξ` (que sale de su área) que decide cuándo tiene agua y una cohorte acuática propia. La lluvia de la celda y el tamaño de la charca fijan cuánto dura cada una. La hembra grávida elige una charca de forma estocástica entre las que tiene a su alcance y se compromete con un vuelo hacia ella. Las larvas de una charca compiten según su densidad por área, con parámetros ajustados a Muriu et al. 2013. La pérdida de larvas por lluvia se ajusta a Paaijmans et al. 2007 con un algoritmo reproducible. La lluvia se lee de CHIRPS v3.0.

### Relación con los planes vigentes

| Plan o rama | Qué cambia este plan |
|---|---|
| `individualization-and-movement.md`, Pasos 7, 9 y 11 y §9 | **Sustituye** el registro acuático por celda (D4 = b), la elección de sitio por señal y multi-sitio, y la recalibración de contratos. Mantiene el resto (personas individuales, cascada de movimiento, coordenadas en metros locales, tiers, regla de versionado). El detalle de qué se sustituye de §9 está en Non-Goals. |
| `criaderos-subcelda-10m.md` (revisión 2) | **Lo sustituye.** Conserva la idea de charca con posición propia y el índice de 60 m. Retira el balance de agua en mm, `depth_max`, la binomial negativa, la clase dominante de 10 m y la escala de 50 m como valor único. |
| `descarga-http-y-runner.md` | Sin cambio. Este plan añade una descarga (CHIRPS v3.0) que usa el mismo registro de descargas. |
| `sim/criaderos-clases` | Aporta resultados medidos y piezas reutilizables (rejilla gruesa de forzamiento, corrección de las fracciones a 100 m). No se fusiona la rama. |
| `worktree-criaderos-escalas-deteccion` | Aporta el registro de pozas, el índice de 60 m y las pruebas. Salió de un commit anterior a la base y toca ~35 archivos que la base también cambió: se reaplica, no se fusiona. |

## The Problem

1.  **La charca no es una unidad del modelo.** Una celda de 1 km² tiene un solo nivel de agua y una sola capacidad. La literatura mide la elección de sitio, la competencia y la persistencia a escala de metros. Dos charcas de la misma celda son idénticas para el modelo.
2.  **La búsqueda de criadero no tiene alcance demostrado.** El modelo configura un radio de 2 000 m. Con la escala de 50 m, una charca a 400 m pesa unas 1 000 veces menos que la opción "ninguna", así que el alcance efectivo es de decenas de metros y los 2 000 m no actúan. Las atracciones medidas en *Anopheles* son de metros para agua (15–20 cm con vapor, "varios metros" con infusión, ≈9,5 m en semi-campo) y de hasta 30 m (campo) y 70 m (túnel de semi-campo) para olor de huésped (Lorenz 2013); ningún estudio mide un radio de detección de una charca. El vuelo máximo medido tras emerger es 661 m `[P]`. Con celdas de 1 km, la hembra solo ve su propia celda. Una prueba con la búsqueda anulada (`min_attraction` de 0,3 a 0,01) no cambió nada en el AOI de prueba `[M]`.
3.  **La capacidad no tiene unidad física y la abundancia no tiene ancla.** `k_ref = 50` hunde la población (en el AOI de prueba de Accra, 0 adultos antes del día 90) `[M]`. Con una densidad física de larvas por m², la capacidad deja de limitar (`N/K ≈ 4·10⁻⁴`) y el pico de adultos depende de un parámetro de fracción de agua que lo mueve de 10² a 10⁶ `[M]`.
4.  **La pérdida de larvas por lluvia usa un umbral de 40 mm que no tiene fuente.** El único estudio que mide esta pérdida (Paaijmans 2007) cubre de 0,2 a 39,8 mm por noche y solo da medias y correlaciones. El umbral de 40 mm queda fuera de su rango.
5.  **La duración de las charcas no depende de su tamaño ni se calibra.** `z` depende solo de la lluvia, con una memoria de 5 d, y todas las charcas de una celda reaccionan igual. Los estudios de campo dan duraciones de 16 a 64 d (Himeidan 2009, McCann 2014) y 61,8 ± 10,5 d con agua por charca y año (Minakawa 2005), y en Minakawa la estabilidad crece con el tamaño (función potencia, r² = 0,91) `[P]`. El modelo da unos 5 d tras un pulso de 10 mm.
6.  **La fuente de lluvia se retira.** CHIRPS v2.0 deja de producirse en diciembre de 2026. CHIRPS v3.0 (publicado el 2025-01-01, 0,05°, CC BY 4.0) lo sustituye y es más húmedo por una corrección de captura del pluviómetro, así que lo calibrado con v2.0 cambia.

## Goals

*   **G1. Charca individual con posición.** Cada charca tiene identificador, posición en metros locales, tipo de terreno y umbral `ξ`. La oferta de charcas depende solo de la fracción medida de cada tipo de terreno en la celda (Dynamic World), con la misma densidad por área para todos los tipos: no hay pesos de cobertura sin dato (efecto urbano, agrícola o de regadío). La preferencia de la hembra por tipo de terreno actúa solo en la elección de charca (G5). No se generan charcas aleatorias en las masas de agua permanente (JRC) ni de humedal persistente: cada una ya es una charca grande.
*   **G2. La duración de una charca emerge de la lluvia y de su tamaño.** Cada celda tiene una humedad `z` (de 0 a 1) que sube con la lluvia diaria y se descarga con memoria exponencial los días secos (`ρ` y `τ`). Cada charca tiene un umbral `ξ_j`, sorteado una vez al crearla a partir de su área: las charcas grandes tienen umbral bajo (tienen agua con poca humedad y duran más) y las pequeñas umbral alto. La charca tiene agua mientras `z ≥ ξ_j`. La relación entre área y umbral es una correlación `ρ_c` (≈0,9, de Minakawa 2005: la estabilidad crece con el tamaño, r² = 0,91), de modo que el área explica la mayor parte pero no todo: `ε_j` es un residuo aleatorio por charca (ver sección 3). Una charca no se seca antes de que `z` baje a su umbral y su duración es la misma en cada evento de lluvia. No hay humedad del suelo ni nivel freático (ver Non-Goals). Un caso de uso de persistencia (E24, nombre provisional) calibra `ρ`, `τ` y `ρ_c` contra Minakawa 2005 (fracción del año con agua ≈0,17, con intervalo 0,11–0,22), con la lluvia real de Mbita (marzo de 1999 a febrero de 2000, CHIRPS v3.0) y `N_0 ≈ 800` sitios por km² `[P: Minakawa 2005]`.
*   **G3. Competencia por charca, por área.** El área de cada charca se sortea de una lognormal truncada, `ln A_j ~ Normal(μ₀, σ_A)` en `[A_min, A_max]`, con `μ₀ = 1,34` (mediana 3,8 m²), `σ_A = 1,5`, `A_min = 0,02 m²` y `A_max = 100 m²`, igual para todos los tipos (no hay evidencia de que el tamaño varíe con el terreno, Premisa 4c). `μ₀` y `σ_A` son un ajuste a las proporciones acumuladas de 435 observaciones en el sur de Ghana (74,3 % ≤ 10 m², 98,6 % ≤ 100 m²; Forson et al. 2023) `[P]` con dos restricciones y dos parámetros, sin grado de libertad para validar. `A_min` es la cuenca más pequeña de Paaijmans (Ø 16 cm) y `A_max` es el punto desde el que se solapa con el agua persistente de JRC y humedal `[EP]`. Límites: son visitas, no hábitats distintos (59 hábitats), y por tipo dominan pozos (214 de 435) y estanques artificiales (145), no charcas de lluvia, así que `μ₀` probablemente está sobreestimado para charcas pluviales; no hay muestreo bajo ~1 m². La media truncada es de 8,9 m². Con esa distribución, un lote de 120 huevos supera el 10 % de la capacidad solo en el ≈14 % de las charcas (las de menos de ≈0,75 m²) y la supera por completo en ≈0,4 %. La capacidad es `K = larvas/m² × área de la charca`, con la densidad ajustada a Muriu 2013 (1 603 larvas/m² con Beverton-Holt de dos parámetros, `[P]` con 1 grado de libertad). La competencia es una Beverton-Holt **de toda la fase larval**, aplicada una vez por lote: la supervivencia del lote hasta pupa es `p = s0·K/(K + N)`, con `s0 = 0,532` y `N` la densidad inicial del lote (las larvas vivas L1–L4 de la charca el día en que llega el lote, más el propio lote). Es la forma en que Muriu mide (densidad inicial frente a supervivencia a pupa) y no depende de la duración larval. Un caso de uso de una charca reproduce 0,43 / 0,32 / 0,09 de supervivencia a pupa con 32 / 128 / 512 larvas por maceta de 0,096 m².
*   **G4. Pérdida por lluvia ajustada a Paaijmans 2007.** La pérdida de larvas es una función de la cantidad diaria de lluvia. Los parámetros salen de un algoritmo versionado, con la Figura 1 digitalizada y los estadísticos del artículo (17,5 % L1, 4,8 % L4 de exceso por noche con lluvia). Se usa el mejor ajuste por defecto más un barrido de sensibilidad sobre la región compatible.
*   **G5. Elección estocástica de charca con radio de percepción de ≤70 m.** Una hembra grávida elige entre las charcas con agua a menos de 70 m, con peso `w_tipo · e^(−d/s)` y una opción "ninguna". La escala `s` se fija para que el peso en el borde del radio sea 0,3 (el umbral que ya usa el modelo): `s = R/ln(1/0,3)`, es decir ≈58 m para R = 70 m y ≈25 m para R = 30 m `[EP]`. El movimiento de la hembra es estocástico y las charcas actúan como atractores cuando entran en su radio: más allá de 70 m no hay percepción y la hembra vuela de forma aleatoria hasta que una charca entra en su radio, o hasta el tiempo de expiración de 7 días. Al elegir, queda bloqueada en un vuelo programado hasta la charca elegida (a ≤70 m, el vuelo cabe en un día); si la charca se seca en ruta, pierde el lote. El radio de 70 m es el máximo medido de atracción de *Anopheles* por olor de huésped en semi-campo (Lorenz 2013) `[P]` tomado como techo por analogía: **no hay ningún radio medido de detección de una charca por una grávida** `[EP]`. Para agua, lo medido es de 15–20 cm (vapor, aire quieto) y "varios metros" (infusión). La sensibilidad se prueba con radios de 30 y 70 m.
*   **G6. Cohortes por charca y día de llegada.** La clave de cohorte es `(charca, día de llegada, etapa, instar)`, sin hembra: los huevos puestos en días distintos nunca se mezclan, para que cada lote madure en su tiempo. Solo se fusionan subcohortes de la misma charca, etapa e instar cuyas fracciones de desarrollo difieren menos de `δ_fus` (por defecto 0,02 de la etapa, `[EP]`, tolerancia de ingeniería para acotar memoria); una prueba comprueba que el retraso máximo de emergencia por fusión es ≤ `δ_fus` × la duración de la etapa. El adulto emerge en la posición de la charca. Todo el lote de una hembra va a una sola charca.
*   **G7. Abundancia con ancla.** `N_0` sale de la densidad de charcas de campo de Minakawa 2005 (32 charcas en ≈0,04 km² en un año), con sensibilidad.
*   **G8. Lluvia de CHIRPS v3.0.** El sistema lee CHIRPS v3.0 directamente. No se añade ningún dato de humedad del suelo.
*   **G9. Sin diferencias entre subespecies.** Se usa un comportamiento general: la fila neutra de pesos por tipo de hábitat y una sola capacidad por área.
*   **G11. Cada `[EP]` tiene un plan.** Todo supuesto sin dato tiene una fila en la sección 11 del Technical Plan: por qué no tiene dato, qué se hará para explicarlo (barrido, medida, análisis previo o búsqueda de datos) y qué cambia si resulta falso.
*   **G10. Reproducibilidad.** Dos corridas con la misma semilla dan salidas idénticas, y la semilla de cada charca depende de su posición geográfica y no de la bbox.

## Non-Goals

*   **Señal de larvas conespecíficas en la elección** (Mwingira 2020, Schoelitsz 2020, Munga 2006, Sumba 2008). Queda documentada como mejora futura. Sus umbrales quedan por encima de la capacidad (N/K ≈ 3 y ≈16), y no hay curva dosis-respuesta.
*   **Reparto del lote entre varias charcas** (Odero 2019: ~50 % de las hembras reparte la puesta; Herrera-Varela 2014: ~18 %). Esta versión pone todo el lote en una charca. Se declara como limitación: sobrerrepresenta la competencia entre hermanos.
*   **Humedad del suelo y nivel freático** (ERA5-Land `swvl1`/`swvl2`, `S_sup`, `u`, `S_c`, `w`, `λ_h`, percentiles de normalización). Quedan **eliminados del plan**, no aplazados. La razón completa, la lista de lo que se retira y la regla que impide añadirlos sin querer están en la sección 12.
*   **Estocasticidad del secado dentro de una charca** (riesgo diario de secarse que crece cuando `z` baja, o ruido por evento sobre `ξ_j`). Con el umbral fijo, una charca no se seca antes de su umbral y su duración es la misma en cada evento de lluvia. Se declara como limitación; las dos alternativas añaden un parámetro sin dato (anchura de la transición o varianza del ruido por evento) y un estado por charca, y se pueden añadir sin cambiar el resto.
*   **Pesos de cobertura sobre la oferta de charcas** (urbano `β_urb`, calles selladas `κ_B`, agrícola `c_agr`, regadío `c_irr`). No tienen dato: la Premisa 5c dice que nadie ha comparado la acumulación de agua en zonas construidas con zonas de pasto, y 5d apoya el cultivo y el regadío solo de forma cualitativa y sobre todo en Kenia. Se retiran y se declara como limitación que ciudad, cultivo y terreno abierto heredan la misma densidad `N_0`, medida en terreno abierto.
*   **Profundidad, balance de agua en mm, evaporación y `depth_max`.** La humedad es un estado adimensional.
*   **Intensidad máxima de lluvia y memoria de lluvia acumulada.** CHIRPS no tiene datos sub-diarios, y la intensidad máxima del paper correlaciona 0,95 con la cantidad.
*   **Diferencias entre subespecies** y señal feromonal adulto-adulto en *Anopheles* (sin evidencia).
*   **Resolución de 100 m del forzamiento por celda** y simulación de todo Ghana en una corrida. El trabajo es por AOI.
*   **DEM, TWI, red hidrográfica y distancia a cauces.**
*   **Competencia entre especies dentro de una charca** (`m7-3-multi-species.md`).
*   **Reentrenar el surrogate.** Los campos de adultos cambian y los datos del surrogate actual dejan de ser comparables; el reentrenamiento queda fuera.
*   **De la §9 de `individualization-and-movement.md` se sustituye** el registro por celda, la clave `(cell_id, mother_id)`, la agregación de Beverton-Holt por celda, el sesgo por cohorte conspecífica y el multi-sitio. **Se mantiene** que los inmaduros no son individuos, que la posición es continua en metros y que el adulto emerge donde puso la madre.

## Open Questions

*   **Duración larval.** El ODD da 17,8 d de fase larval a 25 °C (4 instares de 4,4 d; huevo ≈1,1 d y pupa ≈1 d, ≈20 d de huevo a adulto) y Muriu observa 5–9 d hasta pupa. La competencia de este plan no depende de esa duración (se aplica a toda la fase), pero la duración sigue afectando a cuánto tiempo están las larvas expuestas a lluvia, desecación y a la densidad de la charca; falta revisar la curva contra Bayoh y Lindsay 2003.
*   **Opción "ninguna" (`A_0`) y vuelo aleatorio.** El peso por distancia está decidido (exponencial, 0,3 en el borde). Falta el valor de `A_0` y definir el desplazamiento aleatorio de la grávida sin charca a la vista (la cascada de movimiento de la base lo cubre para la búsqueda de huésped; falta ver qué parte reutiliza), y medir cuántas grávidas dejan de poner en 7 días con la densidad de charcas de Minakawa (≈135 con agua por km²; ≈2,1 charcas dentro de 70 m y ≈0,38 dentro de 30 m).
*   **Región de `(ℓ_max, Q_ref)`.** El paper acota `Q_ref` dado `ℓ_max`, no `ℓ_max`. La región compatible la da el algoritmo; el valor por defecto sale de esa región.
*   **Alcanzar el 0,17 con solo lluvia.** Con `Beta(1,1)` implícito (umbrales uniformes), la fracción esperada de charcas con agua es la media anual de `z`. Con lluvia sintética de ≈1 769 mm al año (la media de Mbita según Eneh 2018, 2010–2013; distribución inventada) y `ρ` = 2,5 mm, `τ` = 5 d, sale ≈0,49, unas 3 veces el 0,17; con `τ` = 1 d, ≈0,26. Hay que ver con la lluvia real de CHIRPS v3.0 si E24 lo alcanza moviendo `ρ` y `τ` (a 10–40 mm y 1–3 d) o si hace falta un desplazamiento de umbral `ξ_lo` (el umbral mínimo de humedad de toda charca; sin dato) que haría la fracción esperada `(z − ξ_lo)/(1 − ξ_lo)`.
*   **Objetivo de E24.** El 0,17 es `61,8/365` de la Tabla 1 de Minakawa; su intervalo al 95 % es 0,11–0,22 y solo cuenta charcas que llegaron a formarse. Falta decidir si E24 usa solo la media o también las ocasiones de 6 días seguidos (8,0 ± 1,7), la dispersión (rango 1–258 d) y la correlación entre tamaño y días con agua.
*   **Referencia adicional de persistencia en Ghana.** Forson et al. 2023 (Dodowa y Anyakpor, 59 hábitats, estabilidad estacional) da una referencia de duración en Ghana, pero con hábitats dominados por pozos y estanques alimentados por agua subterránea; queda como contraste de E24, no como objetivo.
*   **CHIRPS v3.0.** Falta confirmar los nombres de fichero de `daily/`, el sabor (`rnl` desde 1981 o `sat` desde 1998) y cuánto mueve `rain_scale_mm` y `dry_memory_days` el ser más húmedo que v2.0.
*   **Anclaje de `ρ_c`.** Minakawa da una correlación de Mantel parcial de 0,901 entre tamaño y estabilidad y un r² de 0,91 en una función potencia (≈0,95); son estadísticos distintos de la correlación de la gaussiana que define `ρ_c` (para 0,9, Spearman 0,89), miden volumen y no área, y son 32 charcas de un pueblo (los seis mayores suman el 98 % del tamaño). `ρ_c ≈ 0,9` es un orden de magnitud `[EP]`.
*   **Nombres de los casos de uso.** E20 existe en la rama `escalas` (oviposición) y no en la base; los casos de este plan (competencia, lluvia, persistencia, vuelo bloqueado) toman E20 a E23 o E24 según se cierre.

## Critical User Journeys (CUJs)

### CUJ 1: una charca de lluvia se llena, dura y se seca

*   **Given**: una celda de terreno abierto con charcas generadas al arrancar, cada una con su `ξ_j`; `z` de la celda cerca de 0 tras varios días secos.
*   **When**: caen 10 mm de lluvia el día 1 y no vuelve a llover.
*   **Then**: `z` sube a ≈0,98 y todas las charcas con `ξ_j ≤ 0,98` tienen agua; cada una se seca el día en que `z` baja de su `ξ_j` (`τ·ln(z₀/ξ_j)` días sin más lluvia); las de `ξ_j` bajo, que son en promedio las de más área, duran más. Una charca que se seca no pierde su `ξ_j` y vuelve a llenarse con la lluvia siguiente.

### CUJ 2: una hembra grávida pone en una charca cercana

*   **Given**: una hembra grávida en el estado de búsqueda de sitio, con dos charcas con agua a 20 m y 60 m y una seca a 30 m.
*   **When**: llega la fase en que busca sitio.
*   **Then**: sortea entre las dos charcas con agua y la opción "ninguna" con pesos `w_tipo·e^(−d/s)` (la seca no entra); si elige una, queda comprometida con ella, vuela, y pone el lote entero como subcohorte nueva con su día de llegada. Si sale "ninguna", explora y repite al día siguiente; a los 7 días sin poner abandona el lote.

### CUJ 3: una hembra sin charcas a la vista las encuentra por vuelo aleatorio

*   **Given**: una hembra grávida a más de 70 m de cualquier charca con agua.
*   **When**: pasan los días de búsqueda.
*   **Then**: se mueve con la exploración estocástica de la cascada de movimiento; cuando una charca con agua entra en su radio de 70 m, sortea. Si no encuentra ninguna en 7 días, abandona el lote y vuelve a buscar huésped.

### CUJ 4: una charca recibe lotes de huevos en días distintos y las larvas compiten

*   **Given**: una charca de 3,8 m² (`K ≈ 6 100` larvas) que ya tiene 3 000 larvas.
*   **When**: dos hembras ponen 120 huevos cada una, una hoy y otra dentro de tres días.
*   **Then**: cada lote queda como subcohorte propia con su `p = s0·K/(K+N)` calculada con las larvas presentes el día de su llegada; el lote de hoy no se penaliza por el de dentro de tres días. Los huevos de días distintos no se fusionan. Cada lote madura según la temperatura y emerge en la posición de la charca.

### CUJ 5: una lluvia fuerte mata larvas en una charca con agua

*   **Given**: una charca con agua con larvas L1 y L4 en subcohortes distintas.
*   **When**: el día de CHIRPS v3.0 trae 25 mm.
*   **Then**: cada subcohorte pierde `Binomial(n, ℓ(25 mm)·r_etapa)`, con `r` = 1 para L1 y 0,27 para L4; los huevos y las pupas no pierden por lluvia. Los días sin lluvia no hay esta pérdida.

## Technical Plan (Architecture)

### 0. Principios e invariantes (heredados y cambiados)

Se mantienen de `individualization-and-movement.md`: la posición es continua, en metros locales del AOI (§1 de ese plan); la celda es un índice de salida y de forzamiento; los inmaduros son cohortes, no individuos; el adulto emerge donde puso la madre; ninguna magnitud entra sin tier y las `[EP]` no se "mejoran". **Cambian:** la competencia ya no se agrega por celda (se calcula por charca), y la unidad de oferta de agua pasa de la celda a la charca. El vocabulario "patch" sale del código acuático; "charca" (`pool`) lo sustituye.

### 1. Flujo de datos

```text
 Descarga (registro de descargas)
   ├─ CHIRPS v3.0 diario (0,05°)         ──┐   Ingest: reproyecta a la rejilla del modelo
   ├─ ERA5 temperatura (ya existe)        ──┤   (1 km) como hoy y escribe el env NC diario
   └─ Dynamic World / JRC (ya existen)    ──┘   (lluvia, temperatura, salinidad) + las 9 fracciones
                                               por clase de Dynamic World por celda
                                   │
                                   ▼
 ABM en C++ (mal_abm_fast)
   Al arrancar:
     1. lee env NC y planos estáticos
     2. genera el registro de charcas (posición, tipo, área, ξ a partir del área) con semilla por (celda, tipo, índice)
     3. construye UNA vez la rejilla espacial de 60 m con todas las charcas (las posiciones no cambian)
   Cada día:
     a. humedad por celda: z
     b. pérdida de larvas por lluvia y desecación en las cohortes de charcas con agua
     c. desarrollo de las cohortes y emergencia (posición = la de la charca)
     d. hembras grávidas: exploración, consulta de charcas con agua, sorteo y vuelo comprometido
     e. llegada: el lote se añade como subcohorte, con su supervivencia BH de toda la fase
     f. salidas agregadas (sin cambio de formato)
```

La charca tiene agua si `z[celda] ≥ ξ_j`. Como las posiciones no cambian y el estado de agua sale de comparar el `z` de la celda con `ξ_j`, **no hay que reconstruir ningún índice cada día**: la consulta filtra por agua al evaluarla. (La rama `escalas` reconstruía el índice cada día, ≈10 s por día en Accra.)

### 2. Humedad de lluvia de la celda (`z`)

*   **Terminología.** En este plan, "humedad" significa solo `z`: un índice de 0 a 1 de cuánta lluvia reciente hay en la celda. **No es humedad del suelo, ni del aire, ni nivel freático.** Ninguna de esas tres entra en el modelo (sección 12).
*   **Humedad de la celda:** `z_i,t = z_dry + (1 − z_dry)·(1 − e^(−R_i,t/ρ))`, con `z_dry = z_i,t−1·e^(−Δ/τ)`, `R` la lluvia diaria de CHIRPS v3.0 (mm), `ρ = 2,5 mm` (`pluvial.rain_scale_mm`, cuánta lluvia llena la humedad: con `R = ρ`, el 63 %) y `τ = 5 d` (`pluvial.dry_memory_days`, memoria seca: la humedad pierde el 18 % cada día seco) `[EP]`. Son los valores actuales del motor, calibrados con CHIRPS v2.0, y E24 los recalibra. Es la recursión que el motor ya tiene (`habitat_availability.hpp`): `z` está entre 0 y 1, sube con la lluvia y se descarga los días secos.
*   **Un solo estado por celda.** Todas las charcas de la celda ven el mismo `z`; lo que las distingue es su umbral `ξ_j`. No hay suelo, ni tratamiento aparte para el regadío.

### 3. Registro de charcas

**Qué se genera.** Por celda `i` y tipo `g` ∈ {`open_pluvial`, `crop_pluvial`, `urban`}, el número de charcas es `n_i,g ~ Poisson(N_0 · a_i · f_i,g)`, con `a_i` el área de la celda en km² y `f_i,g` la **fracción medida** de la celda que es de ese tipo, sin ningún peso de cobertura. Las fracciones salen de las 9 clases de Dynamic World (0 agua, 1 árboles, 2 hierba, 3 vegetación inundada, 4 cultivo, 5 matorral, 6 construido, 7 suelo desnudo, 8 nieve y hielo): `f_open = f₂ + f₅ + f₇`, `f_crop = f₄` y `f_urban = f₆`. Los árboles (1) y la nieve (8) no generan charcas; el agua (0) y la vegetación inundada (3) son masas de agua permanente (abajo). La densidad `N_0` es la misma para todos los tipos.

| Símbolo | Valor | Tier | Fuente |
|---|---|---|---|
| `N_0` | 800 sitios por km² de terreno | `[P]` | Minakawa 2005: 32 charcas en ≈0,04 km² en un año, terreno abierto desnudo, orilla del lago Victoria |

*   **Tipos sin charcas generadas:** `surface_persistent` y `wetland_persistent` (la masa de agua ya es una charca, grande y permanente) y `wetland_pluvial` (peso 0 en todas las filas de especie hoy). En esas celdas la masa de agua entra como **una charca permanente por celda y tipo**, con área = fracción × área de la celda (para el agua, `max(f₀, jrc_persistent)`; para el humedal, `f₃`), `ξ = 0` y posición uniforme en la celda (simplificación `[EP]`: un lago de varios km² es un punto).
*   **Charca individual:** identificador `(celda, tipo, índice)`; posición `(x, y)` uniforme en la celda (metros locales); área `A_j` de la lognormal truncada de G3; y un umbral `ξ_j` que sale del área:
    1.  `q_j = F_A(A_j)`: el percentil del área entre las charcas (0,01 es de las más pequeñas, 0,99 de las más grandes). `F_A` es la distribución acumulada de la lognormal truncada.
    2.  `Z_A = Φ⁻¹(q_j)`: ese percentil pasado a escala de campana de Gauss (`Φ` es la normal estándar).
    3.  `ε_j ~ Normal(0,1)`: un número aleatorio por charca, fijo, independiente del área. **No es una magnitud física** (no es la profundidad, que el modelo no tiene): es el residuo que resume todo lo que hace que dos charcas del mismo tamaño no duren igual y que el modelo no mide (profundidad, suelo, drenaje, sombra, microrelieve, agua subterránea).
    4.  `Y_j = ρ_c·Z_A + √(1 − ρ_c²)·ε_j`, y `ξ_j = 1 − Φ(Y_j)`.

    `ρ_c` es la correlación entre el tamaño y la facilidad para tener agua: con 1, `ξ_j = 1 − q_j` (el área lo decide todo y `ε_j` no interviene); con 0, el umbral es independiente del área; con 0,9, el área explica el 81 % de la variación de `Y_j` y `ε_j` el 19 %. El `√(1 − ρ_c²)` hace que `Y_j` siga siendo una campana estándar, así que **`ξ_j` es uniforme en (0,1)** para el conjunto de charcas: la fracción de charcas con agua cuando la celda está en `z` es `z`, sea cual sea `ρ_c`. `ρ_c` solo decide cuáles tienen agua. Ejemplo con `ρ_c = 1`, `ρ` = 2,5 mm, `τ` = 5 d, una lluvia de 10 mm sobre celda seca (`z₀ = 0,98`) y sin más lluvia: 0,5 m² (`ξ = 0,91`) tiene agua 0,4 d; 3,8 m² (`ξ = 0,49`) 3,4 d; 10 m² (`ξ = 0,25`) 6,8 d; 30 m² (`ξ = 0,07`) 13,1 d; 80 m² (`ξ = 0,007`) 25 d. Con `ρ_c` = 0,9, dos charcas de 3,8 m² tienen `ξ` entre ≈0,33 y ≈0,67 a ±1 desviación de `ε_j`, es decir 5,4 d o 1,9 d en el mismo ejemplo. `ξ_j = 0` solo para las masas de agua permanente. Si E24 no alcanza el 0,17, se añade un desplazamiento `ξ_lo` (Open Questions). Que un tipo sea el urbano o el cultivo no cambia cuándo tiene agua una charca: lo único que distingue los tipos es el peso de preferencia de la hembra.
*   **Semilla:** `splitmix64(semilla_de_corrida, celda, tipo, índice)`, derivada de la posición geográfica de la celda y no de la bbox; de ella salen, en orden fijo, la posición, el área y `ε_j`. Sustituye las semillas fijas de las mortalidades acuáticas (789, 42, 123) que no variaban con el rollout.
*   **Estado estático** (arreglos planos, orden por celda): `id`, `x`, `y`, `area`, `xi`, `tipo`, `celda`. **Estado dinámico** solo para charcas con cohortes: racha de días secos y las subcohortes. La rejilla de 60 m (CSR) se construye una vez.
*   **Memoria `[estimada]`:** unos 1,9·10⁶ sitios en Accra (800/km² × 3 400 km² × fracción media de terreno con hábitat ≈0,7, según `escalas`) a unos 40 B cada uno ≈ 75 MB. Sin medir.

### 4. Elección de charca y vuelo comprometido

Una vez al día, al iniciarse la fase de búsqueda de sitio, la hembra grávida consulta las charcas con agua a menos de `R = 70 m` (`oviposition.perception_radius_m`, `[EP]`; techo por analogía con el olor de huésped a 30–70 m `[P]`; sensibilidad con 30 m). Para cada una:

```text
A_j = w_tipo(j) · exp(−d_j / s),        s = R / ln(1 / 0.3)            # 0.3 en el borde del radio
P(j)    = A_j  / (A_0 + Σ_k A_k)        A_0 = 0.3  (la opción "ninguna")
P(ninguna) = A_0 / (A_0 + Σ_k A_k)
```

*   `w_tipo` es la afinidad de la hembra por tipo (fila neutra del motor: superficie 0,25; humedal 0,15; urbano 0,15; abierto 0,4; cultivo 0,05). **No entra en la oferta de charcas** (sección 3), solo aquí. Sin diferencias entre subespecies (G9).
*   Con "ninguna" o sin charcas dentro de `R`, la hembra sigue la exploración estocástica de la cascada de movimiento (paseo aleatorio correlacionado, `exploration_range_m`) y repite el sorteo al día siguiente. A los 7 días (`oviposition.timeout_days`) abandona el lote y vuelve a buscar huésped.
*   **Vuelo comprometido:** al elegir, guarda `(pool_id, ETA)` y no reevalúa en ruta. A ≤70 m, con un presupuesto de vuelo de 590 m/día, el vuelo cabe en un día, así que `ETA` es de un día. Si al llegar la charca no tiene agua, el lote se pierde y la hembra queda libre. Con ≤70 m, que una charca se seque durante el vuelo apenas puede ocurrir: E23 es una prueba del código (el estado del día de llegada manda), no una calibración.
*   **Una charca recibe el lote entero** de la hembra (media 120 huevos, rango 30–170). El reparto del lote entre varias charcas queda como mejora futura.
*   **Frecuencia del sorteo:** una vez al día es una decisión `[EP]` (Open Questions). Sortear en cada micro-paso haría que `A_0` casi no importe.

### 5. Cohortes y competencia por charca

*   **Clave:** `(pool_id, día de llegada, etapa, instar)`. El campo `mother_id` sale. Cada lote crea una subcohorte con su fracción de desarrollo y las curvas térmicas del ODD (sin cambio). Solo se fusionan subcohortes de la misma charca, etapa e instar con `|Δ desarrollo| < ε`, `ε = 0,02` de la etapa `[EP]`; nunca de días distintos con desarrollo distinto.
*   **Beverton-Holt de toda la fase, una vez por lote:** `p = s0·K/(K + N)`, con `K = ρ_L · A_j` (`ρ_L = 1 603` larvas/m² `[P]`, ajuste de 3 puntos de Muriu con un grado de libertad; `s0 = 0,532`); `N` = larvas vivas L1–L4 de la charca el día de llegada del lote, más el propio lote (los huevos de otros lotes sin eclosionar no cuentan). Un lote **no se penaliza** por los que llegan después.
*   **Aplicación diaria sin depender de la duración larval:** la supervivencia del lote hasta pupa es `p`, y se reparte a lo largo del desarrollo larval: `n(φ) = n_0·p^φ`, con `φ` la fracción de la fase larval completada (0 al llegar a L1, 1 al pasar a pupa). Así la supervivencia acumulada es `p` aunque la duración larval cambie con la temperatura (17,8 d a 25 °C en el ODD, frente a 5–9 d que observa Muriu).
*   **Mortalidades que no cambian:** `egg_daily_mort` (0,08), `pupa_daily_mort` (0,05). Desecación: huevos y L1–L2 en una charca seca más allá de `desicc_grace_days` con `desicc_base_daily` y `desicc_ramp_decay` (valores actuales, ahora por charca); el desarrollo se congela mientras la charca está seca y L3–L4 y pupas no se matan por secarse (comportamiento actual).
*   **Límites:** el lote de hoy no ve a los lotes futuros (asimetría); los lotes de huevos de una hembra grande en una charca pequeña dominan su propia `N`.

### 6. Pérdida de larvas por lluvia

*   Un día con lluvia `R > 0` de CHIRPS v3.0 sobre la celda, cada subcohorte larval de cada charca **con agua** pierde `Binomial(n, ℓ(R) · r_etapa)`, con `ℓ(R) = ℓ_max·(1 − e^(−R/Q_ref))`. `r_L1 = 1`, `r_L4 = 0,27` (= 4,8/17,5, Paaijmans) `[P]`; `r_L2` y `r_L3` interpolados linealmente (0,76 y 0,51) `[EP]`; huevos y pupas, 0 (sin datos). Los días sin lluvia no hay esta pérdida. Se acaba el umbral de 40 mm.
*   **`(ℓ_max, Q_ref)` salen de un algoritmo versionado** (`tools/calibrate_rain_loss.py`), no de un valor puesto a mano: simula las 26 noches con lluvia de la Figura 1 de Paaijmans (digitalizada en un fichero de datos del repo), con 8 cuencas de 20 larvas por noche; compara con la pérdida media (17,5 % L1 y 4,8 % L4), su error estándar y el Spearman con la cantidad (0,49 arrastre L1); da la región compatible por ABC. El valor por defecto es el mejor ajuste; la sensibilidad usa 5 pares de la región.
*   **Sin regla de tres entre 16 h y 24 h.** Los experimentos de Paaijmans duran 16 h (de las 17:00 a las 09:00) y la lluvia `R` de su Figura 1 es la caída en esas 16 h. CHIRPS da la lluvia total de las 24 h del día (00:00 a 24:00 UTC; Ghana está en UTC, así que coincide con el día local). `ℓ(R)` se evalúa **con el total diario de CHIRPS como si fuera la lluvia de la noche del experimento**: no se multiplica `R` por 16/24 ni la pérdida por 24/16.
    *   **Qué supone, exactamente** (`[EP]`): (1) la lluvia que cae de día, en las 8 h que el experimento no cubre, daña a las larvas igual que la nocturna; (2) el total diario de CHIRPS es comparable a las `R_noche` de la Figura 1 (para una misma tormenta, `R_día ≥ R_noche`, así que el modelo ve algo más de lluvia que el experimento); (3) la pérdida depende de cuánto llueve, no del reloj. **No** supone riesgo constante por hora.
    *   **Alternativas que se descartan y qué darían** (con `ℓ_max` = 0,6, `Q_ref` = 23,7 mm, valores ilustrativos, y `R_día` = 12 mm): regla de tres sobre la lluvia (`R_eq = 8 mm`): pérdida de L1 de 17,2 %; regla de tres sobre la pérdida (`1 − (1 − p)^(24/16)`): 33,5 %; tal cual: 23,8 %. El plan toma "tal cual" porque ninguna de las otras tiene un dato que la sostenga.
    *   **Cómo se explicará este supuesto:** ver la sección 11 (fila 1, "Lluvia de 24 h de CHIRPS tratada como la de la noche del experimento").

### 7. Datos de entrada

*   **CHIRPS v3.0** sustituye a v2.0 como fuente de `R`. El loader lee los ficheros diarios de `data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/` (GeoTIFF o NetCDF, 0,05°, sin autenticación); falta confirmar los nombres de fichero y el sabor (`rnl` o `sat`). Es más húmedo que v2.0 por la corrección de captura: se recalibran `rain_scale_mm` y `dry_memory_days` en E24, y se compara una corrida con cada versión.
*   **Sin dato nuevo de humedad.** El ingest reproyecta CHIRPS v3.0 a la rejilla de 1 km como ya hace con la v2.0; **no hace falta la rejilla gruesa de forzamiento de `clases`**, porque la celda del modelo sigue siendo de 1 km.
*   **Contratos:** `contracts.env_nc` pasa de 3.0 a 3.1 (planos nuevos de fracciones por clase, aditivo: el lector acepta 3.0). `contracts.habitat` pasa de 4.0 a 5.0 (el registro por celda de los pasos de la base se sustituye por el registro de charcas). `model_constants.yaml` sube de versión, con regla de rechazo de claves retiradas.

*   **Dynamic World (fracciones por clase).** Dynamic World V1 da, por píxel de 10 m, una etiqueta (la clase de mayor probabilidad) y 9 probabilidades. El loader actual usa la etiqueta modal de cada año (la más frecuente entre los pases de Sentinel-2), pero la **muestrea cada 100 m** (`_REQUEST_SCALE_M = 100`, un píxel de cada 100) y calcula la fracción de cada clase en el km². Con ≈100 muestras por km², una fracción de 0,3 tiene un error estándar de ≈0,046. Este plan calcula la fracción con **todos los píxeles de 10 m** de la celda (el cociente entre los píxeles con esa etiqueta y el total), con una reducción en Earth Engine (`reduceResolution`, ya probada contra Earth Engine real en la rama `clases` para celdas de 100 m; falta comprobar la cuota y el tiempo a 1 km). Se guardan en el env NC **las 9 fracciones por clase** (`lc_class_0` … `lc_class_8`), que suman 1 por celda (prueba), y el ABM deriva los tipos (`open = 2+5+7`). Los cuatro planos actuales (`lc_open_plus_water`, `lc_built`, `lc_wetland`, `lc_crop`) se mantienen mientras los consumidores de Python (`habitat.potential`, scorers `d19` y `d20`) no migren.

### 8. Orden diario en el motor

1.  forzamiento del día (lluvia, temperatura);
2.  humedad `z` por celda y estado de agua de las charcas (comparación con `ξ_j`);
3.  pérdida por lluvia y desecación en las cohortes de charcas con y sin agua;
4.  desarrollo y promoción de cohortes; emergencia de adultos en la posición de cada charca;
5.  movimiento de las hembras (cascada) y, para las grávidas, consulta de charcas, sorteo y vuelo comprometido;
6.  llegadas: nuevos lotes como subcohortes, con su `p` calculada con las larvas presentes después del paso 4;
7.  salidas.

El orden importa: las hembras no buscan charcas con el agua del día anterior, y el lote nuevo no se cuenta como larvas hasta el día siguiente.

### 9. Parámetros

| Clave | Valor | Tier | Estado |
|---|---|---|---|
| `pools.n0_per_km2` | 800 | `[P]` | nueva |
| `pools.area_ln_mu` / `area_ln_sigma` / `area_min_m2` / `area_max_m2` | 1,34 / 1,5 / 0,02 / 100 | `[P]` (ajuste), `[EP]` (límites) | nuevas |
| `pools.area_xi_correlation` (`ρ_c`) | ≈0,9 | `[EP]` (orden de Minakawa 2005: Mantel 0,901, r² 0,91) | nueva |
| `pools.xi_offset` (`ξ_lo`) | 0 | `[EP]`, solo si E24 no alcanza el 0,17 | nueva, opcional |
| `oviposition.perception_radius_m` | 70 | `[EP]` (techo `[P]` 30–70 m, olor de huésped) | nueva |
| `oviposition.none_weight` | 0,3 | `[EP]` | nueva (sustituye a `min_attraction`) |
| `larva.survival_s0` | 0,532 | `[P]` | nueva (sustituye a `larva_bh_s0` = 0,95 diario) |
| `larva.capacity_per_m2` | 1 603 | `[P]` | nueva (sustituye a `k_ref`) |
| `rain_loss.l_max`, `rain_loss.q_ref` | del algoritmo | `[P]` (región), `[EP]` (valor por defecto) | nuevas (sustituyen a `wash_threshold_mm` y `wash_fraction_max`) |
| `rain_loss.stage_ratio` | L1 1, L2 0,76, L3 0,51, L4 0,27 | `[P]` (L1, L4), `[EP]` (L2, L3) | nueva |
| `cohort.merge_tolerance` (`δ_fus`) | 0,02 | `[EP]` | nueva |
| `pluvial.rain_scale_mm` (`ρ`), `pluvial.dry_memory_days` (`τ`) | 2,5 / 5 | `[EP]` | conservadas; se recalibran en E24 con CHIRPS v3.0 |
| `oviposition.timeout_days`, `desicc_*`, `egg_daily_mort`, `pupa_daily_mort` | sin cambio | los actuales | conservadas |
| `species.k_ref`, `aquatic_stress.wash_*`, `larva_bh_alpha`, `oviposition.scale_m`, `detect_range_m`, `step_m`, `min_attraction`, `habitat.activation_min_engine`, `habitat.candidate_min_engine`, `dispersal.snap_radius_m`, `urban.beta_urban`, `urban.rain_pools_built_damage` | — | — | **retiradas** |

### 10. Casos de uso de calibración y verificación

Los nombres son provisionales: E20 existe en la rama `escalas` (oviposición) pero no en la base (E00–E19).

| Caso | Qué hace | Objetivo | Clase |
|---|---|---|---|
| E20 | Una charca, cohorte L1 de 32/64/128/256/512 larvas en una maceta de 0,096 m², sin lluvia ni desecación | Supervivencia a pupa 0,43 / 0,32 / 0,09 (ajuste con 1 grado de libertad); reclutas 14/…/46 | calibración |
| E21 | Una charca con agua, 20 L1 o 20 L4 por noche, lluvia sorteada de las 26 noches de Paaijmans | Pérdida media 17,5 % L1 y 4,8 % L4; Spearman con la cantidad > 0 | calibración |
| E22 | Una celda con `z` fijo | Fracción de charcas con agua = `z` (los `ξ_j` son uniformes); con `ρ_c` alto, las con agua son las de más área | prueba unitaria |
| E23 | Charca elegida que se seca antes de la llegada | Lote perdido, hembra libre | prueba unitaria |
| E24 | Celda de Mbita Point (0°26′ S, 34°12′ E; terreno abierto), marzo de 1999 a febrero de 2000, con lluvia real de CHIRPS v3.0; `N_0 = 800` | Fracción del año con agua ≈0,17 por charca formada (61,8 ± 10,5 d, intervalo 0,11–0,22, rango 1–258); ajusta `ρ`, `τ` y `ρ_c` (y `ξ_lo` si hace falta). Secundarios por decidir: ocasiones de 6 d seguidos (8,0 ± 1,7) y correlación entre tamaño y días con agua | calibración |
| E25 | Una hembra grávida y charcas con la densidad de Minakawa | Fracción que pone en 7 días, con `R` = 30 y 70 m; se reporta, sin umbral | informe |

La verificación completa (compilación, pruebas, determinismo, memoria, tiempo) va en la sección de Detailed Implementation.

### 11. Registro de supuestos `[EP]`: cómo se explicará o resolverá cada uno

Regla heredada de la base: un `[EP]` no se "mejora" sin dato. Aquí cada `[EP]` lleva además un plan: qué se hará para explicarlo, con qué prueba o dato, y qué cambia en el modelo si resulta falso. "Barrido" es una corrida de sensibilidad con el parámetro variado y el resto fijo, que se reporta; "análisis previo" es un cálculo fuera del modelo, antes de implementar.

| # | Supuesto `[EP]` | Por qué no tiene dato | Plan para explicarlo | Qué pasa si es falso |
|---|---|---|---|---|
| 1 | Lluvia de 24 h de CHIRPS tratada como la de la noche del experimento (sección 6) | Paaijmans solo mide noches de 16 h | **Análisis previo:** con precipitación horaria (IMERG) en Accra, calcular qué fracción de la lluvia diaria cae entre las 17:00 y las 09:00. Si es ≈1, el supuesto (1) casi no importa; si es ≈2/3, el modelo sobreestima la lluvia nocturna. Se reporta, sin añadir un parámetro al modelo | La pérdida por lluvia queda sobreestimada (días de lluvia diurna) o subestimada |
| 2 | Radio de percepción de 70 m (`R`) y peso 0,3 en el borde (`s`) | Ningún estudio mide el radio de detección de una charca por una grávida; 70 m es el máximo de atracción por olor de huésped | **Barrido** con `R` = 30 y 70 m (E25: fracción de hembras que pone en 7 días). **Búsqueda de datos:** estudios de semi-campo de oviposición con charcas a distinta distancia | Si el resultado depende de `R`, la conclusión sobre la búsqueda queda condicionada a él |
| 3 | Opción "ninguna" `A_0` = 0,3 | Es el umbral `min_attraction` que ya tenía el modelo; sin dato | **Barrido** con `A_0` = 0,1 / 0,3 / 1 en E25 | Más o menos hembras no ponen tras 7 días |
| 4 | Un sorteo de elección por día y hembra | Decisión de ingeniería | **Barrido:** sorteo en cada micro-paso frente a uno diario (E25); se compara la fracción que pone | Con sorteo por micro-paso `A_0` casi no importa |
| 5 | Masa de agua permanente como una charca puntual por celda y tipo | Un lago de varios km² es un punto; no hay dato de dónde pone la hembra en un cuerpo grande | **Informe:** fracción de puestas en masas de agua frente a charcas aleatorias por AOI. **Mejora futura:** varias charcas por masa con posición a lo largo del borde | La distancia a la masa de agua mal estimada cambia la probabilidad de elegirla |
| 6 | `r_L2` = 0,76 y `r_L3` = 0,51 (interpolación lineal) | Paaijmans solo mide L1 y L4 y asume que L2–L3 caen entre medias | **Barrido:** `r_L2 = r_L3` = 1 (como L1) y = 0,27 (como L4) | La pérdida de L2–L3 queda entre los dos extremos probados |
| 7 | Huevos y pupas sin pérdida por lluvia | Sin medición en *Anopheles* | **Barrido:** huevos y pupas con `r` = 0,27 | La pérdida total por lluvia queda subestimada |
| 8 | Valor por defecto de `(ℓ_max, Q_ref)` | El paper no identifica `ℓ_max` | La región la da el algoritmo (ABC); **barrido** con 5 pares de la región | Ver sección 6 |
| 9 | `s0 = 0,532` y `K = 1 603` larvas/m² transferidos de una maceta de 0,096 m² a charcas de 0,02–100 m² | Muriu mide en maceta; no hay datos de densidad en charcas naturales | E20 reproduce Muriu. **Contraste:** el prior de Gimnig (1 300 larvas/m², dato no publicado, mismo orden). **Barrido:** `K` ×0,5 y ×2 | La competencia es más o menos intensa en charcas pequeñas |
| 10 | La supervivencia hasta pupa `p` se reparte como `p^φ` a lo largo del desarrollo larval | Decisión de ingeniería: mortalidad uniforme en el desarrollo | **Barrido:** mortalidad concentrada al inicio (todo en L1) y al final | Cambia el número de larvas presentes y, con ello, la `N` de los lotes siguientes |
| 11 | Un lote nuevo no ve a los lotes que llegan después (asimetría) | Consecuencia de usar `N` inicial | **Medida:** distribución de `N/K` en la llegada de cada lote (E20 ampliado) | Los lotes tempranos quedan sin penalizar por competencia posterior |
| 12 | `δ_fus` = 0,02 de tolerancia de fusión de cohortes | Tolerancia de ingeniería para acotar memoria | **Prueba:** el retraso máximo de emergencia por fusión es ≤ `δ_fus` × duración de la etapa. **Barrido:** `δ_fus` = 0 (sin fusión), 0,02, 0,1 y memoria resultante | Retraso de emergencia o memoria excesiva |
| 13 | `ρ_c` ≈ 0,9 entre área y umbral, y que el residuo `ε_j` sea una campana estándar independiente del área | Minakawa da Mantel 0,901 y r² 0,91, estadísticos distintos de la correlación gaussiana, en volumen y no en área, con 32 charcas | **E24** reproduce la media y, como secundario, la correlación entre tamaño y días con agua. **Barrido:** `ρ_c` = 0,5 / 0,9 / 1 (con 1, `ε_j` desaparece). **Búsqueda de datos:** pares tamaño-duración de charcas en Ghana | Las charcas pequeñas duran más o menos de lo que dice el área |
| 14 | `ρ` = 2,5 mm y `τ` = 5 d de `z` | Valores del motor calibrados con CHIRPS v2.0 | **Comparación** de una corrida con v2.0 y con v3.0; recalibrar en E24; con lluvia sintética, `ρ` y `τ` actuales dan una fracción húmeda ≈3 veces la de Minakawa | `z` queda sesgado por el cambio de fuente |
| 15 | Mismo mapa área → umbral para abierto, cultivo y urbano | Sin evidencia de que difieran (Premisa 4c, 5c) | **Mejora futura** si aparece un estudio por tipo; hasta entonces, el tipo solo pesa en la atracción | Charcas de un tipo duran igual que las de otro |
| 22 | Desplazamiento de umbral `ξ_lo` (solo si hace falta) | Sin dato; es un parámetro de calibración | **E24** decide si hace falta; se reporta el perfil de identificabilidad de `(ρ, τ, ξ_lo)` | La fracción húmeda no llega al 0,17 sin ajustar `ρ` y `τ` fuera de un rango razonable |
| 16 | `N_0` = 800 sitios/km², igual para todos los tipos | Un pueblo de la orilla del lago Victoria, un año, terreno abierto desnudo | **Barrido:** 400 / 800 / 1 600. **Medida:** pico de hembras en Accra frente al techo del motor (8·10⁵, rango 3·10⁵–1,6·10⁶) como comprobación, no como ajuste | La abundancia absoluta queda fuera de rango |
| 17 | Lognormal de tamaños (`μ₀` = 1,34, `σ_A` = 1,5, límites 0,02–100 m²) | 435 visitas, dominadas por pozos y estanques artificiales; `μ₀` probablemente sobreestimado para charcas de lluvia; ajuste circular | **Barrido:** `μ₀` = 0,34 y 1,34. **Búsqueda de datos:** distribución de tamaños de charcas de lluvia en Ghana | Con charcas más pequeñas, la competencia actúa más |
| 18 | Peso por tipo `w_tipo` de la fila neutra (0,4 / 0,15 / 0,05) | Es la fila neutra del YAML, sin dato de preferencia por tipo | **Barrido** con el peso de cultivo subido (Premisa 5d: la evidencia más consistente es cultivo y regadío) | La distribución de puestas por tipo cambia |
| 19 | Agrupación de clases de Dynamic World (`open` = 2+5+7) | Es la del motor, sin estudio por clase (Premisa 5) | **Mejora futura** con un peso por clase si aparece dato | El peso de hierba, matorral y suelo desnudo es el mismo |
| 20 | Todo el lote de la hembra a una sola charca | Odero 2019 y Herrera-Varela 2014 miden reparto | **Barrido** futuro con reparto entre 2 charcas (`p_split` ≈ 0,5); hasta entonces limitación declarada | La competencia entre hermanos queda sobrerrepresentada |
| 21 | Duración larval de 17,8 d a 25 °C frente a 5–9 d en Muriu | La curva térmica es de Bayoh y Lindsay 2003 | **Revisión** de la curva y **prueba** de que la supervivencia por competencia no cambia con la duración (BH de toda la fase) | Cambia el tiempo de exposición a lluvia y desecación |

Cuando un barrido muestre que un `[EP]` mueve la abundancia más del 10 % (criterio `[EP]` de `clases` para "medible"), se promueve a pregunta abierta con prioridad y se busca dato.

### 12. Decisión de diseño: sin humedad del suelo ni nivel freático

**Qué se descarta.** La humedad volumétrica del suelo de ERA5-Land (`swvl1`, 0–7 cm; `swvl2`, 7–28 cm), la media ponderada `S_sup = (7·S1 + 21·S2)/28`, la saturación `u = σ((S_sup − S_c)/w)`, el peso `λ_h` con el que se mezclaría con la lluvia (`z = λ_h·u + (1 − λ_h)·z_rain`), la normalización por percentiles y cualquier representación del nivel freático. También se retiran la descarga de ERA5-Land, su canal en el env NC y los parámetros `S_c`, `w`, `λ_h`, `α_ξ` y `β_ξ`.

**Por qué.** Seis razones, cada una suficiente para no añadirla sin una evidencia nueva:

1.  **No hay una relación causal que aplicar.** Las Premisas 5b y la literatura (Yamana y Eltahir 2013, Hardy 2013, McCann 2014) muestran que lluvia acumulada, humedad del suelo y nivel freático **se correlacionan** con la presencia y la duración de las charcas. Ninguno da una fórmula que convierta una humedad de suelo en una duración de charca; y Hardy 2013 dice que los agregados mensuales no explican la abundancia si no se separa por tipo de agua. Usar una correlación como mecanismo puede dar un resultado equivocado sin que ninguna prueba lo detecte.
2.  **La evidencia del nivel freático es de contextos concretos.** Viene de simulaciones y de comparaciones entre aldeas con profundidades muy distintas (Yamana y Eltahir 2013: nivel freático de ≈25 m frente a ≈2,5 m), no de una relación medida para charcas individuales, y no hay dato de profundidad freática para Ghana en el proyecto.
3.  **No es identificable.** El suelo añadiría cinco parámetros (`S_c`, `w`, `λ_h` y dos percentiles) para el objetivo único de E24 (fracción del año con agua 0,17, con intervalo 0,11–0,22). Muchas combinaciones darían el mismo ajuste.
4.  **Sus constantes no se transfieren.** El umbral `θ = 0,48` del modelo de Etiopía es para 25 cm y otra fuente de datos. Normalizar por percentiles fija la media de `u` en 0,5 en cualquier celda, lo que hace imposible el 0,17 con un `λ_h` mayor de ≈0,34.
5.  **No resuelve el problema que parecía resolver.** El suelo añade persistencia y sube `z`; el 0,17 de E24 pide lo contrario (con lluvia sintética de Mbita, `z` ya sale ≈3 veces mayor que el 0,17 sin suelo).
6.  **Cuesta y se sustituye con algo mejor anclado.** Exige un dato nuevo (≈9 km de resolución), un loader, un canal en el env NC y un cambio de contrato. La estabilidad de una charca la explica mejor el tamaño, que tiene una medida directa (Minakawa 2005: función potencia, r² = 0,91) y un parámetro (`ρ_c`).

**Cómo se evita que se añada sin querer.**

*   **Validación de configuración:** `model_constants.yaml` rechaza al cargar cualquier clave bajo `humidity.*` o `soil.*` y cualquier clave `lambda_h`, `s_c`, `s_w` (regla de rechazo de claves retiradas, ya prevista en el contrato `habitat` 5.0).
*   **Contrato del env NC:** el lector no define ningún canal de humedad del suelo; una prueba comprueba que el env NC de la versión 3.1 no contiene `soil_moisture` ni `swvl*`.
*   **Vocabulario:** en el código y los documentos, "humedad" nombra solo `z` (humedad de lluvia). El ODD y los documentos conceptuales lo dicen en la primera frase de la sección de hábitat. Cualquier otra humedad debe llevar su nombre completo.
*   **Documentación:** el documento conceptual de la etapa `abm` recoge esta decisión y sus seis razones, para que quien la lea después no tenga que reconstruirla.

**Cuándo se reabre.** Solo si se cumplen las tres condiciones a la vez: (1) existe una serie local de duración de charcas con la humedad del suelo medida en el mismo sitio; (2) la relación se valida fuera de la muestra de ajuste, o hay un mecanismo causal publicado; (3) E24 tiene más objetivos que parámetros nuevos. Hasta entonces, un cambio que añada un canal de humedad del suelo es un cambio de esta decisión y no un detalle de implementación.

### 13. Decisiones tomadas en esta sección que conviene revisar

*   `N_0` de terreno abierto aplicado a todos los tipos, sin pesos de cobertura: ver sección 3 y Non-Goals.
*   Un sorteo de elección por día y hembra: ver sección 4.
*   La masa de agua permanente como un punto por celda y tipo: ver sección 3.
*   Duración de las charcas: el umbral `ξ_j` sale del área con una correlación `ρ_c` y un residuo `ε_j`, con `z` solo de lluvia (sin suelo ni nivel freático): ver sección 3 y Non-Goals.
*   `r_L2` y `r_L3` interpolados: Paaijmans lo asume y no lo mide.

## Alternatives Considered

### Alternativa A: celdas de 1 km con capacidad física y sin búsqueda de criadero (rama `sim/criaderos-clases`)

*   **Pros**: cambio pequeño y medido. Capacidad con unidad física (`K` = densidad × área de agua), un `z` por tipo pluvial, resolución de celda configurable y `update_patch_id` por radio (de 67 s a 12,6 s). 284 de 284 pruebas de C++ y 448 de Python pasan. Descubrió que `k_ref = 50` hunde la población y que la búsqueda no era la causa (bajar `min_attraction` de 0,3 a 0,01 no cambió nada).
*   **Cons**: dos charcas del mismo tipo en una celda son idénticas. Sin búsqueda, la hembra pone donde está, y el efecto de que las personas vivan lejos del agua no se midió. Con los mismos parámetros, 100 m da un 74 % menos de adultos que 1 km, y la capacidad con el prior de Gimnig deja de limitar (`N/K ≈ 4·10⁻⁴`), así que la abundancia queda sin ancla.
*   **Reason for Rejection**: Rejected by author: no representa charcas individuales, que es el objetivo del plan, y la hembra no puede elegir entre charcas. Se reutilizan sus hallazgos (la causa del hundimiento, la capacidad por área) pero no su unidad.

### Alternativa B: subceldas de 10 m con balance de agua en mm, `depth_max` y clase dominante (rama `worktree-criaderos-escalas-deteccion`)

*   **Pros**: charcas con posición, registro de pozas, índice de 60 m y pruebas ya escritos. Una corrida de un año en Accra tarda 444 s con 217 MB de pico (mucho menos que la estimación de 34 h para 30 días con 10⁵ hembras).
*   **Cons**: casi todos sus parámetros son `[EP]` sin observable: `depth_max` log-uniforme 10–300 mm, evaporación de M14, binomial negativa del número de pozas, `n_base`, `f_lluvia`. El criterio (a) de su escenario E20 no se cumple como estimación puntual (+3,5 %, con IC que cruza 0). Reconstruye el índice cada día (≈10 s por día en Accra). Salió de un commit anterior a la base y toca ~35 archivos que la base también cambió.
*   **Reason for Rejection**: Rejected by author: la profundidad, la evaporación y el reparto de charcas por subcelda no tienen dato, y se reemplazan por `z` adimensional, un umbral por charca y una densidad de campo (Minakawa). Se conservan la idea de charca con posición, el índice de 60 m (que ahora se construye una vez) y las pruebas.

### Alternativa C: lluvia con intensidad máxima y memoria acumulada `Q`

*   **Pros**: Paaijmans 2007 reporta la cantidad y la intensidad máxima de cada noche, y la memoria `Q` representa "lluvias fuertes y acumuladas".
*   **Cons**: CHIRPS solo da el total diario; la intensidad no se puede observar. Cantidad e intensidad máxima del paper correlacionan 0,95, así que una función de las dos no se ajusta con lo publicado. Con `τ_Q` de 3 d, la memoria `Q` da una pérdida de L1 de ≈16 % al día siguiente de 10 mm, más que la pérdida medida en una noche seca (5,5 %). El paper no probó efectos acumulados entre noches.
*   **Reason for Rejection**: Rejected by author: la intensidad no existe en el dato disponible y la memoria contradice la pérdida de noches secas. Se usa una función saturante de la cantidad diaria, calibrada con los datos del paper.

### Alternativa D: radio de detección de 2 000 m

*   **Pros**: es el valor configurado en el motor y en el plan de origen; permite a la hembra elegir entre charcas lejanas.
*   **Cons**: con la escala de 50 m, una charca a 400 m pesa unas 1 000 veces menos que la opción "ninguna": los 2 000 m no actúan. Las atracciones medidas en *Anopheles* son de metros (agua) y de 30–70 m (olor de huésped); el vuelo máximo medido tras emerger es 661 m. Ningún estudio mide un radio de detección de charcas.
*   **Reason for Rejection**: Rejected by author: no está demostrada la detección a esa distancia. El radio es de 70 m como techo (por analogía con el huésped) con sensibilidad a 30 m, y más allá la hembra vuela al azar.

### Alternativa E: pesos de cobertura sobre la oferta de charcas (`β_urb`, `κ_B`, `c_agr`, `c_irr`, `ξ = 0` urbano)

*   **Pros**: recoge la presunción del efecto urbano, agrícola y de regadío en la formación de charcas (Premisa 5).
*   **Cons**: los cuatro números no tienen fuente. La Premisa 5c dice que nadie ha comparado la acumulación de agua en zonas construidas con zonas de pasto, y 5d apoya el cultivo y el regadío solo de forma cualitativa y sobre todo en Kenia. Con `ξ = 0`, el urbano estaría siempre con agua y daría hasta ≈6 veces más agua por km² que el terreno abierto solo por esa elección.
*   **Reason for Rejection**: Rejected by author: presumir información del terreno que no se tiene complica el modelo y hace que cualquier estudio sobre esos terrenos dependa de un número inventado. La oferta usa solo las fracciones medidas de Dynamic World; la preferencia por tipo actúa únicamente en la atracción de la hembra.

### Alternativa F: señal de larvas conespecíficas en la elección de charca

*   **Pros**: está documentada en *An. coluzzii* (Mwingira 2020: L1 atrae, L4 disuade, 50 L1 frente a 50 L4 dan cero huevos en la copa de L4) y en el mecanismo químico (Schoelitsz 2020: DMDS y DMTS provocan retención de huevos).
*   **Cons**: los umbrales de Mwingira equivalen a ≈5 100 larvas/m² para L4 y ≈25 500/m² para L1, es decir `N/K ≈ 3` y `≈ 16` con la capacidad de este plan: la señal casi nunca se activaría. No hay curva dosis-respuesta (dos densidades para L4, un umbral entre 1 y 1,7 larvas/ml para L1). Munga 2006 mide evitación incluso con 5 larvas por litro, y el agua condicionada no tiene efecto en Mwingira. Todos son estudios de jaula o semi-campo con compuestos sintéticos.
*   **Reason for Rejection**: Rejected by author: queda como mejora futura documentada; con una competencia que casi no limita, el efecto sería nulo en la práctica.

### Alternativa G: repartir el lote de huevos entre varias charcas

*   **Pros**: Odero 2019 encuentra que ≈50 % de las hembras reparte la puesta (microsatélites) y Herrera-Varela 2014 ≈18 %. Diluiría la competencia entre hermanos.
*   **Cons**: contradice el vuelo comprometido a una sola charca. Requiere un parámetro `p_split` sin dato de Ghana y un destino más por hembra.
*   **Reason for Rejection**: Rejected by author: en esta versión todo el lote va a una charca. Se declara como limitación (sobrerrepresenta la competencia entre hermanos) y queda para una versión posterior.

### Alternativa H: Beverton-Holt aplicada cada día

*   **Pros**: es la forma que el motor ya tiene y maneja llegadas escalonadas sin reglas extra.
*   **Cons**: ajustada a los tres puntos de Muriu da `K ≈ 9 900` larvas/m² (con 8 d de fase larval), unas 6 veces el valor de Gimnig, y ajusta peor (0,123 frente a 0,09 con 512 larvas). Depende de la duración larval: calibrada con 8 d y aplicada a 17,8 d da 0,18 / 0,10 / 0,04 en lugar de 0,43 / 0,32 / 0,09. La rama `escalas` aplicó `K = 1 603` con aplicación diaria, lo que sobrepenaliza la densidad.
*   **Reason for Rejection**: Rejected by author: se usa la Beverton-Holt de toda la fase, una vez por lote, con `N` como la densidad inicial del lote, que es como Muriu mide y no depende de la duración larval.

### Alternativa I: riesgo diario continuo `h₀ + h₁·(N/N_ref)^γ`

*   **Pros**: ajuste exacto a los tres puntos y mortalidad diaria natural.
*   **Cons**: tres parámetros para tres puntos, sin validación. El ajuste exacto exige `γ ≈ 3,5` (una cola muy abrupta sin justificación biológica); los valores del plan de origen (`γ ≈ 1,85`, `h₁ ≈ 0,1`) dan 0,122 con 512 larvas en lugar de 0,09. Depende de la duración larval como la anterior. Sin precedente en el código.
*   **Reason for Rejection**: Rejected by author: sobreajusta tres puntos y no resuelve la dependencia de la duración larval.

### Alternativa J: estocasticidad del secado dentro de una charca

*   **Pros**: permitiría que una charca se seque antes de llegar a su umbral y que la duración varíe entre eventos de lluvia.
*   **Cons**: las dos formas (riesgo diario de secarse que crece cuando `z` baja, o ruido por evento sobre el umbral) añaden un parámetro sin dato (anchura de la transición o varianza del ruido) y un estado con memoria por charca. Con un solo año de Minakawa en 32 charcas, el ruido por evento no se distingue de la heterogeneidad fija.
*   **Reason for Rejection**: Rejected by author: se mantiene un umbral fijo por charca. La heterogeneidad entre charcas viene del área y del residuo `ε_j`.

### Alternativa K: regla de tres entre las 16 h del experimento y las 24 h del día

*   **Pros**: parece un ajuste directo entre la duración de los experimentos de Paaijmans y la del paso del modelo.
*   **Cons**: sobre la lluvia (`R × 16/24`) da una pérdida de L1 de 17,2 % y sobre la pérdida (`1 − (1 − p)^(24/16)`) da 33,5 %, frente a 23,8 % "tal cual" (con `ℓ_max` 0,6, `Q_ref` 23,7 mm y 12 mm, valores ilustrativos). Ninguna tiene un dato que la sostenga, y la segunda supone riesgo constante por hora, cuando la pérdida solo ocurre con lluvia.
*   **Reason for Rejection**: Rejected by author: una regla de tres toma tres valores y aquí hay una serie temporal. Se aplica la función ajustada al total diario de CHIRPS, con el supuesto declarado y un plan para explicarlo (sección 11, fila 1).

### Alternativa L: duración por área sola (recesión por charca)

*   **Pros**: cada charca tiene su propio tiempo de secado `τ_j = τ_ref·(A_j/A_ref)^κ` y su estado `z_j`. Es la única que usa directamente la función potencia de Minakawa. Sin dato nuevo.
*   **Cons**: Minakawa mide volumen, no área, y el exponente `κ` hay que leerlo de una figura no digitalizada. Cada charca necesita un estado propio actualizado cada día (≈1,9·10⁶ flotantes en Accra), y se pierde la comparación barata `z_celda ≥ ξ_j`.
*   **Reason for Rejection**: Rejected by author: se prefiere el mismo vínculo área-duración con un umbral estático (`ρ_c`) que conserva la comparación por celda.

### Alternativa M: duración por humedad sola, con el área solo para la capacidad

*   **Pros**: conserva la premisa original de que la humedad indica cuánto dura una charca; menos parámetros que el plan de origen.
*   **Cons**: sigue habiendo dos sistemas desconectados: el área (capacidad) y el umbral (`Beta`) son sorteos independientes, y la estabilidad que Minakawa explica con el tamaño no se reproduce. Necesita ERA5-Land y cinco parámetros de duración frente a un objetivo.
*   **Reason for Rejection**: Rejected by author: duplica la representación de la estabilidad (área y umbral) sin conectarlas.

### Alternativa N: fusión con humedad del suelo (umbral desde el área y `z = λ_h·u + (1 − λ_h)·z_rain`)

*   **Pros**: conserva `ρ_c` y añade el suelo, que la Premisa 5b señala como determinante de la duración.
*   **Cons**: las seis razones de la sección 12: no hay relación causal aplicable, el nivel freático solo tiene evidencia de contextos concretos, `λ_h`, `S_c` y `w` no son identificables con un objetivo, el percentil fija la media de `u` en 0,5, el suelo sube `z` y aleja el 0,17, y exige ERA5-Land.
*   **Reason for Rejection**: Rejected by author: la humedad del suelo y el nivel freático quedan eliminados del plan, no aplazados (sección 12).

### Alternativa O: mantener CHIRPS v2.0

*   **Pros**: `ρ = 2,5 mm` y `τ = 5 d` están calibrados con esa fuente y el loader ya existe.
*   **Cons**: CHC retira v2.0 en diciembre de 2026 (el README del daily de v3.0 lo dice; la página de aterrizaje dice que continúa hasta 2026). v3.0 tiene más estaciones y una corrección de captura del pluviómetro, y es más húmedo.
*   **Reason for Rejection**: Rejected by author: se lee CHIRPS v3.0 y se recalibran `ρ` y `τ` en E24; se compara una corrida con cada versión.

## Detailed Implementation Plan

Este plan no contiene código de producción: las secuencias de pasos son pseudocódigo para fijar el contrato. Las rutas de C++ son relativas a `mal-core/src/mal_core/abm/` y las de Python a `mal-core/src/mal_core/` salvo que se indique otra raíz. Los archivos que no se abrieron al escribir este plan (los marcados "verificar") se confirman al empezar su paso; la lista sale de buscar los símbolos retirados (`k_ref`, `wash_*`, `oviposition_seeking`, `update_patch_id`, `PatchState`, `activation_min_engine`, `candidate_min_engine`, `larva_bh_*`, `k_habitat`, `habitat_potential`, `rain_scale_mm`, `dry_memory_days`) en la base `5b2a4a2`.

### Orden de implementación y puertas

| Paso | Qué | Puerta para pasar al siguiente |
|---|---|---|
| P0 | Datos de calibración y scripts de ajuste (Muriu, Paaijmans, Minakawa), sin tocar el motor | Los scripts reproducen `s0 = 0,532`, `K = 1 603`, la región de `(ℓ_max, Q_ref)` y el rango de `(ρ, τ, ρ_c)` de E24 con la lluvia real de Mbita |
| P1 | Configuración y contratos (YAML, C++, validación, espejos de Python) | `cmake` y `ctest` de configuración en verde; claves retiradas rechazadas |
| P2 | Datos de entrada: CHIRPS v3.0, 9 fracciones de Dynamic World, env NC 3.1, retirada del GeoPackage de parches | `uv run pytest` de commonlib e ingest en verde; el env NC de Accra tiene los 9 planos y suman 1 |
| P3 | Motor: registro de charcas, índice de 60 m, humedad `z`, estado de agua | `test_pool_registry`, `test_pool_search_index`, E22 y determinismo por semilla |
| P4 | Cohortes, competencia por lote, pérdida por lluvia, desecación | E20 y E21 en su criterio |
| P5 | Elección de charca, vuelo comprometido, búsqueda aleatoria, emergencia | E23, E25 y las E00–E19 sin regresión |
| P6 | Salidas, visualización, scorers, escenarios, goldens | Goldens regenerados con la causa documentada |
| P7 | Documentación (ODD, documentos de etapa, planes, sitemap) | Revisión de coherencia sin diferencias |
| P8 | Verificación a escala y barridos de la sección 11 | Memoria, tiempo y sensibilidad medidos y comparados con el plan |

### 1. Configuración y contratos

**1. `mal-core/config/model_constants.yaml` (Modify).** Sube `version` de 3 a 4. Nuevas claves: `pools.n0_per_km2` (800), `pools.area_ln_mu` (1,34), `pools.area_ln_sigma` (1,5), `pools.area_min_m2` (0,02), `pools.area_max_m2` (100), `pools.area_xi_correlation` (0,9), `pools.xi_offset` (0), `oviposition.perception_radius_m` (70), `oviposition.none_weight` (0,3), `larva.survival_s0` (0,532), `larva.capacity_per_m2` (1 603), `rain_loss.l_max` y `rain_loss.q_ref` (de P0), `rain_loss.stage_ratio` (L1 1; L2 0,76; L3 0,51; L4 0,27), `cohort.merge_tolerance` (0,02). Cada clave lleva su tier y su fuente en el comentario. Conserva `pluvial.rain_scale_mm`, `pluvial.dry_memory_days`, `oviposition.timeout_days`, `desicc_*`, `egg_daily_mort`, `pupa_daily_mort`, `vulnerable_instar_max`, las curvas térmicas y los pesos `species.<fila>.weights`. **Retira:** `species.k_ref`, `aquatic_stress.wash_threshold_mm`, `aquatic_stress.wash_fraction_max`, `aquatic_stages.larva_bh_s0` y `larva_bh_alpha`, `oviposition.scale_m`, `detect_range_m`, `step_m`, `min_attraction`, `habitat.activation_min_engine`, `habitat.candidate_min_engine`, `dispersal.snap_radius_m`, `urban.beta_urban`, `urban.rain_pools_built_damage`. Sube `contracts.env_nc` a "3.1" y `contracts.habitat` a "5.0".
**2. `mal-core/config/model_constants-CHANGELOG.md` (Modify).** Entrada de la versión 4 con cada clave nueva, cambiada y retirada, y por qué.
**3. `docs/concepts/contracts.yaml` (Modify).** Versiones de `env_nc` (3.1) y `habitat` (5.0) con su descripción y la regla de rechazo.
**4. `include/mal_abm_fast/config.hpp`, `src/config.cc`, `src/config_dump.cpp` (Modify).** La carga coincide con el YAML: campos nuevos, campos retirados fuera, y el volcado de configuración sin las claves retiradas. Rechazo explícito de claves `humidity.*`, `soil.*`, `lambda_h`, `s_c`, `s_w` (sección 12).
**5. `mal-core/src/mal_core/config_validation.py` (Modify).** Mismas reglas del lado de Python: esquema de las claves nuevas con rango (`ρ_c` en [0, 1], `ξ_lo` en [0, 1), `A_min < A_max`, `perception_radius_m > 0`) y lista de claves prohibidas.
**6. `mal-core/src/mal_core/habitat/config.py` y `constants.py` (Modify).** Espejo de Python de las claves nuevas y retiradas.
**7. Pruebas de configuración (Modify):** `mal-core/tests/test_config_loader.py`, `mal-core/tests/test_config_validation.py`, `abm/tests/test_config.cpp`, `abm/tests/test_config_engine_golden.cpp` (cargan las claves nuevas, rechazan las retiradas y las prohibidas, y regeneran el golden de configuración).

### 2. Datos de entrada (Python)

**8. `mal-commonlib/src/mal_commonlib/data/loaders/chirps.py` (Modify) y su prueba (`mal-commonlib/tests/`, verificar nombre).** Añade el origen CHIRPS v3.0 (`data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/`, sabor `rnl` o `sat` por parámetro; los nombres de fichero se confirman listando el directorio antes de escribir el patrón). Mantiene v2.0 detrás de un parámetro `version` para la comparación de la sección 11 (fila 14). Devuelve milímetros por día en la misma forma.
**9. `mal-commonlib/src/mal_commonlib/data/loaders/dynamic_world.py` y `mal-commonlib/tests/test_dynamic_world.py` (Modify).** Calcula las 9 fracciones por clase como la proporción de píxeles de 10 m con cada etiqueta modal anual dentro de la celda, con `reduceResolution` en Earth Engine (como hace `clases` para celdas de 100 m), en lugar de muestrear cada 100 m. Mantiene la salida de los cuatro planos actuales. La prueba comprueba que las 9 fracciones suman 1.
**10. `mal-core/src/mal_core/ingest/daily_nc.py` (Modify).** Escribe en el env NC los planos `lc_class_0` … `lc_class_8` (contrato `env_nc` 3.1, aditivo: el lector acepta 3.0) y la lluvia de CHIRPS v3.0. Se mantienen los planos antiguos mientras sus consumidores no migren.
**11. `mal-core/src/mal_core/ingest/env.py` (Modify).** Deja de escribir `habitat_patches.gpkg` (la unión estática de parches y su umbral candidato `candidate_min_ingest`); el ABM genera las charcas a partir de los planos. Actualiza el manifiesto.
**12. `mal-core/src/mal_core/download/catalog.py`, `registry.py`, `manifest.py` (Modify).** Quita el GeoPackage de parches como dato obligatorio del ABM; registra CHIRPS v3.0 y las fracciones por clase como obligatorios; el manifiesto declara el contrato `env_nc` 3.1.
**13. `mal-core/src/mal_core/abm/wrapper.py` (Modify).** `run_abm_from_manifest` ya no pasa la ruta del GeoPackage y valida que el env NC tiene los 9 planos.
**14. Pruebas (Modify):** `mal-core/tests/test_catalog.py`, `test_manifest.py`, `test_abm_catalog_aoi.py`, `test_spec_retirement_ingest.py`, `test_m12_integration.py` (verificar cuáles referencian el GeoPackage o `habitat_potential`).

### 3. Motor: charcas, humedad y agua

**15. `include/mal_abm_fast/pool_registry.hpp` y `src/pool_registry.cpp` (Create).** Registro estático de charcas en arreglos planos ordenados por celda: `id` (`celda`, tipo, índice), `x`, `y`, `area`, `xi`, `tipo`, `celda`. Generación al arrancar:

```text
para cada celda i, tipo g in {open, crop, urban}:
    f = fracción medida del tipo (open = c2+c5+c7, crop = c4, urban = c6)
    n = Poisson(N0 · a_i · f)          # inversión si λ<30; PTRS si λ≥30; RNG por contador
    para j en 1..n:
        s = splitmix64(semilla_corrida, celda, g, j)       # 4 uniformes en orden fijo
        (x, y) = posición uniforme en la celda                # u1, u2
        q = u3 ; A = exp(mu + sigma · Φ⁻¹(Φlo + q·(Φhi − Φlo)))   # lognormal truncada; q = F_A(A)
        ZA = Φ⁻¹(q) ; eps = Φ⁻¹(u4)
        Y = rho_c·ZA + sqrt(1 − rho_c²)·eps
        xi = xi_lo + (1 − xi_lo) · (1 − Φ(Y))
para cada celda con agua (max(c0, jrc)) o humedal (c3) > 0:
    una charca permanente: área = fracción·área_celda, xi = 0, posición uniforme en la celda
```

`Φ` se calcula con `0,5·erfc(−x/√2)` y `Φ⁻¹` con el algoritmo racional de Acklam (error ≈10⁻⁹). Como `q` es el uniforme del área, no hace falta evaluar `F_A`.
**16. `include/mal_abm_fast/pool_search_index.hpp` y `src/pool_search_index.cpp` (Create).** Rejilla CSR de bins de 60 m con todas las charcas, **construida una vez** (las posiciones no cambian). Consulta `pools_within(x, y, R)`: recorre los 3×3 bins (cubren ±90 m ≥ 70 m) y filtra por distancia exacta; el filtro de agua (`z[celda] ≥ xi`) se evalúa al consultar. Sin reconstrucción diaria.
**17. `include/mal_abm_fast/pool_world.hpp` y `src/pool_world.cpp` (Create).** Une registro, índice y `z` por celda; ofrece `is_wet(pool_id)` y guarda el estado dinámico solo de las charcas con cohortes (racha de días secos).
**18. `include/mal_abm_fast/habitat_availability.hpp` (Modify).** Conserva `update_z_step` (recursión de `z` con `ρ`, `τ`). Retira `habitat_potential`, `species_accuracy`, `k_habitat`, las bolsas por zona y el peso por especie en la capacidad.
**19. `include/mal_abm_fast/coordinator.hpp` y `src/coordinator.cpp` (Modify).** El coordinador mantiene solo el `z` por celda (rejilla H×W); sale la activación de parches, `patch_states_today()`, `habitat_dry_days` y `K_cell_`. Nuevo método `z_grid()` ya existente se mantiene como fuente única.
**20. `include/mal_abm_fast/habitat_engine.hpp` y `src/habitat_engine.cpp` (Delete).** Leían el GeoPackage de parches candidatos; las charcas salen ahora del registro. Se borra también `tests/test_habitat_engine.cpp`.
**21. `include/mal_abm_fast/wire.hpp` (Modify).** Salen `PatchState`, `HabitatPatch`, `k_habitat` y `OVIPOSITION_SCALE_M()`. Entra una estructura de charca (identificador, celda, tipo, posición, área, `xi`) y las versiones de contrato (`env_nc` 3.1, `habitat` 5.0).
**22. `include/mal_abm_fast/env_reader.hpp` y `src/env_reader.cpp` (Modify).** Lee los 9 planos de fracción por clase (`DailyEnvBands` o su equivalente estático) y valida que suman 1; acepta env NC 3.0 (sin los 9 planos, falla con mensaje claro porque las charcas no se pueden generar).

### 4. Motor: cohortes, competencia, lluvia y desecación

**23. `include/mal_abm_fast/aquatic_cohort_bank.hpp` y `src/aquatic_cohort_bank.cpp` (Modify).** La clave pasa a `(pool_id, día_de_llegada, etapa, instar)`. Se retira `mother_id`; el adulto emergente toma la posición de la charca. Campos de la subcohorte: `count`, `development`, `ln_p` (logaritmo de la supervivencia de la fase larval del lote) y la fracción de fase larval completada `φ`. Operaciones diarias en este orden: desecación (en charcas sin agua), pérdida por lluvia (en charcas con agua), mortalidades de huevo y pupa, supervivencia por competencia, desarrollo y promoción, fusión y compactación, emergencia.

```text
llegada de un lote (pool j, count c):
    N = larvas vivas L1..L4 de j (todas las subcohortes) + c
    K = larva.capacity_per_m2 · area_j
    p = s0 · K / (K + N)
    crear subcohorte: etapa EGG, ln_p = ln(p)
cada día, para una subcohorte con avance de fase larval Δφ:
    supervivientes ~ Binomial(count, p^Δφ)         # φ = (instar−1 + desarrollo)/4
fusión: misma charca, etapa e instar, |Δdesarrollo| < merge_tolerance
    ln_p_fusionado = media ponderada por count de los ln_p
```

**24. `include/mal_abm_fast/aquatic_stress.hpp` (Modify).** Sale `washout_fraction` (umbral de 40 mm). Entra `rain_loss(R, instar)` = `ℓ_max·(1 − e^(−R/Q_ref))·stage_ratio[instar]` y la pérdida binomial por subcohorte, con RNG derivado de la semilla de corrida (se acaban las semillas fijas 789, 42 y 123). La desecación (`desicc_*`) pasa a ser por charca.
**25. Pruebas del banco (Modify/Create):** `abm/tests/test_pool_water.cpp` (se reescribe: llenado por `z`, secado en el día en que `z` baja de `xi`, charca que vuelve a llenarse), `test_lifecycle.cpp` (se reescribe sin parches), `test_rain_loss.cpp` (Create), `test_competition.cpp` (Create: BH por lote con `N` inicial, la asimetría entre lotes y que la supervivencia acumulada es `p` aunque la duración larval cambie), `test_cohort_merge.cpp` (Create: retraso de emergencia ≤ `merge_tolerance` × duración de etapa).

### 5. Motor: la hembra, la elección y la emergencia

**26. `include/mal_abm_fast/mosquito_state.hpp` (Modify).** Salen `patch_id`, `days_since_active`, `last_patch_update_row` y `last_patch_update_col`. Entran `target_pool_id` (−1 sin destino) y `target_eta_days`. Cada campo nuevo exige las tres operaciones del SoA (`push_back` en la siembra, `std::swap` en la compactación, `resize`), con prueba de ida y vuelta (riesgo mecánico de la base).
**27. `include/mal_abm_fast/mosquito_submodel.hpp` y `src/mosquito_submodel.cpp` (Modify).** Sale `update_patch_id`. La emergencia toma la posición de la charca. En el estado `OVIPOSITION_SEEKING`:

```text
cada día, hembra grávida sin destino:
    cand = pools_within(pos, R=70m) filtradas por agua
    para j en cand: A_j = w_tipo(j) · exp(−d_j / s)        # s = R / ln(1/0.3)
    sortear entre cand y "ninguna" con pesos {A_j, A_0 = 0.3}
    si elige j*: target_pool_id = j*, target_eta_days = ceil(d / 590 m)
    si no: exploración estocástica (paseo correlacionado de la cascada) y repetir mañana
con destino:
    al llegar: si la charca tiene agua → add_eggs(j*, lote, día_actual); si no → lote perdido
    liberar la hembra; el temporizador de 7 días (oviposition.timeout_days) sigue activo
```

**28. `include/mal_abm_fast/host_cascade.hpp` y `src/host_cascade.cpp` (Modify).** Expone la exploración estocástica (paseo aleatorio correlacionado con `exploration_range_m`) como utilidad reutilizable por la búsqueda de charcas (si hoy está inline, se extrae sin cambiar el comportamiento de la búsqueda de huésped; las pruebas de la cascada siguen pasando).
**29. `include/mal_abm_fast/oviposition_seeking.hpp` y `src/oviposition_seeking.cpp` (Delete).** El modelo de atracción por celda, `detect_breeding_cell` y `step_toward` se sustituyen por la consulta al índice de charcas dentro de `mosquito_submodel`.
**30. `include/mal_abm_fast/engine.hpp`, `src/engine.cpp` y `src/main.cpp` (Modify).** Salen el `OvipositionSeekingModel`, la carga del GeoPackage y los argumentos de línea de comandos asociados. El motor crea el registro de charcas al arrancar y ejecuta el orden diario de la sección 8 del Technical Plan.
**31. `include/mal_abm_fast/seeding.hpp`, `src/seeding.cpp` (Modify) y `tests/test_seeding.cpp`, `test_scenario_seeding.cpp` (Modify).** La siembra inicial de inmaduros se hace en charcas del registro (no en parches); la derivación de semillas por charca reutiliza `splitmix64`.
**32. `include/mal_abm_fast/transmission.hpp`, `src/transmission.cpp` y las pruebas `test_transmission.cpp`, `test_transmission_chain.cpp`, `test_gonotrophic.cpp` (Modify).** Quitan las referencias a `patch_id` y a los símbolos retirados.
**33. `src/CMakeLists.txt` y `tests/CMakeLists.txt` (Modify).** Entran los nuevos módulos y pruebas; salen los borrados.

### 6. Salidas, visualización y scorers

**34. `include/mal_abm_fast/output_contract.hpp`, `src/output_contract.cpp` (Modify, verificar), `src/viz.cpp` y `include/mal_abm_fast/viz_tx.hpp`, `src/viz_tx.cpp` (Modify).** Los conteos por parche pasan a conteos por celda y el punto de oviposición se dibuja por charca. Sin mapas nuevos. `tests/test_viz_tx.cpp` y `tests/test_state_cog.cpp` (Modify).
**35. `mal-core/src/mal_core/habitat/` (Modify y Delete).** `potential.py` y `capacity.py` se borran (el potencial por tipo y `k_ref` ya no existen); `aquatic_stress.py` pasa a contener `rain_loss(R, instar)`; `availability.py` conserva la recursión de `z`; `README.md` se actualiza; entra `pools.py` (Create): espejo de Python del registro de charcas (área, `xi`, charca con agua), que usan los scripts de calibración y las pruebas E22 y E24.
**36. Scorers (Modify):** `scoring/scorers/d19_pool_persistence.py` (usa `pluvial.dry_memory_days` y el potencial estático de una celda mixta: pasa a las fracciones de terreno), `d20_washout_response.py` (se reescribe: `ℓ(R)` es 0 en `R = 0`, monótona y saturante, y su media sobre las 26 noches de Paaijmans reproduce 17,5 % y 4,8 %; sustituye los umbrales de 30, 40, 50 y 80 mm), `d15_persistence.py` (lee `top_patches`: pasa a celdas) y `d1_habitat_occupancy.py` (verificar si lee el plano de potencial). Pruebas: `mal-core/tests/test_scoring_pools.py` y `test_habitat_python_contract.py` (Modify).

### 7. Calibración, escenarios y goldens

**37. `tools/calibrate_competition.py` (Create).** Ajusta `s0` y `K/α` de Beverton-Holt a los tres puntos de Muriu (0,43 / 0,32 / 0,09 con 32 / 128 / 512 larvas por maceta de 0,096 m²), reporta el grado de libertad y la comprobación contra Gimnig.
**38. `tools/calibrate_rain_loss.py` (Create).** Simula las 26 noches con lluvia de Paaijmans (8 cuencas de 20 larvas por noche), compara con la pérdida media (17,5 % L1 y 4,8 % L4), su error estándar y el Spearman con la cantidad (0,49), y da la región `(ℓ_max, Q_ref)` por ABC con el mejor ajuste y 5 pares para el barrido.
**39. `tools/calibrate_persistence.py` (Create).** Ejecuta E24 sobre `pools.py`: genera las charcas de una celda abierta con `N_0 = 800` y las 32 de Minakawa, corre un año con la lluvia real de Mbita de CHIRPS v3.0 y ajusta `(ρ, τ, ρ_c)` (y `ξ_lo`) a la fracción del año con agua de las charcas formadas (0,17, intervalo 0,11–0,22).
**40. Datos (Create), en `mal-core/config/calibration/`:** `paaijmans2007_fig1_nightly_rain.csv` (26 noches digitalizadas de la Figura 1, con la incertidumbre de la digitalización), `muriu2013_density_survival.csv`, `minakawa2005_table1.yaml` (Tabla 1 y Tabla 2) y las salidas del ajuste (`rain_loss_region.json`, `persistence_region.json`).
**41. Escenarios (Create/Modify), en `abm/tests/scenarios/`:** `E20.json` a `E25.json` según la sección 10 del Technical Plan; `E07.json` (el criadero pasa de 300 m a una distancia dentro del radio de 70 m, y la aserción de emergencia en la posición de la madre se mantiene); `catalog.yaml`, `harness.py` (el esquema del escenario acepta una lista de charcas con posición, área y `xi`) y `test_scenarios.py` (Modify). `mal-core/tests/test_scenario_manifest.py` (Modify, verificar).
**42. Goldens (Regenerate):** `abm/tests/golden/state_seed42_day5.tif`, `state_seed42_day5_aquatic.json`, `transmission_seed42_day90.json` y los de `abm/tests/fixtures/make_golden_fixtures.py` (Modify), con el motivo documentado en el commit (cambia el contrato `habitat` a 5.0 y la competencia).

### 8. Documentación y planes

**43. `docs/concepts/abm/odd-2010-malariasentinel.tex` (Modify).** Hábitat (el modelo de agua de charcas, con la frase "humedad significa solo `z`"), fase acuática (competencia por lote, pérdida por lluvia, desecación), oviposición (percepción de 70 m, exploración, vuelo comprometido), tabla de parámetros, la sección de incoherencias del ODD (se resuelven las de `k_ref`, semillas fijas y umbral de 40 mm) y la decisión de la sección 12 con sus seis razones.
**44. `docs/concepts/ingest/ingest.tex`, `docs/concepts/ingest/questions.md`, `docs/concepts/download/download.tex` (Modify).** CHIRPS v3.0, fracciones por clase, retirada del GeoPackage de parches, contrato `env_nc` 3.1.
**45. `docs/concepts/scoring/scoring.tex` y `docs/concepts/scoring/questions.md` (Modify).** Scorers `d19`, `d20` y `d15` con los criterios nuevos.
**46. `tools/gen_concepts_values.py` (Modify) y `docs/concepts/generated/*.tex` (Regenerate).** Las macros de las claves nuevas y la eliminación de las retiradas; los PDF (`abm.pdf`, `ingest.pdf`, `scoring.pdf`, `download.pdf`) se recompilan.
**47. `docs/plans/in-process/charcas-individuales.md` (Create).** Este plan, sin el apartado de borrador y sin enlaces a archivos temporales.
**48. `docs/plans/in-process/individualization-and-movement.md` (Modify, al final).** Marca como sustituidos los Pasos 7, 9 y 11 y la §9, con enlace a este plan.
**49. `docs/plans/in-process/criaderos-subcelda-10m.md` (Modify).** Se marca como sustituido por este plan (revisión 2 y variantes de las ramas), con los resultados medidos de `clases` y `escalas` como referencia.
**50. `docs/plans/in-process/odd-fixes/01-habitat-and-environment.md`, `05-parameters-and-calibration.md` y `07-engine-hygiene.md` (Modify, verificar).** Citan `k_ref` y `oviposition.scale_m`; se actualizan o se marcan como superados (`clases` señaló estos tres choques).
**51. `docs/designs/SITEMAP.md` (Modify).** Registra el plan como plan redactado, con su fecha y autor, y deja las dos revisiones anteriores marcadas como sustituidas.
**52. `mal-core/README.md` y `abm/README.md` (Modify).** Quitan las referencias a `k_ref`, GeoPackage de parches y búsqueda de criadero por celda.
**53. Artefactos temporales (Delete).** `charcas_draft.md` (se mueve a `docs/plans/in-process/` al terminar) y `analisis_critico_charcas.md`; no quedan en el árbol.

### Verification Plan

*   **Compilación:** `cmake` del ABM sin errores y `uv sync --all-packages`.
*   **Pruebas unitarias del motor:** `ctest` en el directorio de build (todas las de la base más las nuevas); en particular `test_pool_registry`, `test_pool_search_index`, `test_pool_water`, `test_rain_loss`, `test_competition`, `test_cohort_merge`, round-trip de compactación del SoA y rechazo de claves retiradas.
*   **Pruebas de Python:** `cd mal-core && uv run pytest tests -v` (incluye `-k scoring`) y `uv run pytest` de `mal-commonlib`.
*   **Calidad:** `ruff check` sobre Python y el linter de C++ que use el proyecto.
*   **Casos de uso:** E20 y E21 cumplen su criterio; E22 y E23 pasan; E24 y E25 se ejecutan y se reportan con región de parámetros y perfil de identificabilidad; las E00–E19 pasan sin regresión (con la excepción documentada de E07).
*   **Reproducibilidad:** dos corridas con la misma semilla producen salidas idénticas byte a byte, y el paisaje de charcas no cambia al cambiar la bbox del AOI.
*   **Guardas del plan:** una prueba comprueba que el env NC 3.1 no contiene `soil_moisture` ni `swvl*`; otra, que la configuración rechaza `humidity.*`, `soil.*`, `lambda_h`, `s_c` y `s_w`; otra, que no quedan referencias a los símbolos retirados en el código ni en los documentos de etapa (búsqueda de `k_ref`, `wash_threshold_mm`, `oviposition.scale_m`, `habitat_potential`, `PatchState`).
*   **Escala y memoria en Accra:** corrida de un año con 10⁵ hembras; medir pico de memoria y tiempo, y compararlos con las estimaciones del plan (≈75 MB del registro `[estimada]`; la rama `escalas` midió 444 s y 217 MB en total).
*   **Disco:** la salida de un año en Ghana (por AOI) queda en el orden del actual.
*   **Barridos de sensibilidad:** los de la sección 11 (`R` 30/70 m, `A_0`, `ρ_c`, `N_0`, `μ₀`, `K`, `δ_fus`, `r_L2`/`r_L3`, huevos y pupas, `ℓ_max`); se reporta cuánto mueve cada uno la abundancia y los que pasen del 10 % se promueven a pregunta abierta.
*   **Coherencia de documentos:** la revisión de coherencia del proyecto no encuentra diferencias entre los documentos de etapa y el código, y la revisión agéntica encuentra el cambio documentado.

## References

Nivel de lectura: **TC** = texto completo leído para este plan; **R** = resumen o ficha de literatura; **P** = página o referencia citada por otro documento, no abierta.

| Referencia | Usada para | Lectura |
|---|---|---|
| Paaijmans KP, Wandago MO, Githeko AK, Takken W (2007). Unexpected high losses of *Anopheles gambiae* larvae due to rainfall. PLoS ONE 2(11):e1146. doi:10.1371/journal.pone.0001146 | Pérdida por lluvia: 17,5 % L1 y 4,8 % L4 de exceso, 0,2–39,8 mm, 26 noches con lluvia | TC |
| Muriu SM, Coulson T, Mbogo CM, Godfray HCJ (2013). Larval density dependence in *Anopheles gambiae* s.s., the major African vector of malaria. J Anim Ecol 82(1):166–174. doi:10.1111/1365-2656.12002 | Supervivencia a pupa 0,43 / 0,32 / 0,09 con 32 / 128 / 512 larvas por maceta de 0,096 m² | R (cifras tomadas de las fichas de literatura y del plan de la rama `escalas`, que dice haberlo leído completo) |
| Minakawa N, Sonye G, Yan G (2005). Relationships between occurrence of *Anopheles gambiae* s.l. and size and stability of larval habitats. J Med Entomol 42(3):295–300 | `N_0` (32 charcas en ≈0,04 km²), 61,8 ± 10,5 d con agua, tamaño y estabilidad | TC |
| Forson AO, Hinne IA, Sraku IK, Afrane YA (2023). Larval habitat stability and productivity in two sites in Southern Ghana. Malar J 22:74. doi:10.1186/s12936-023-04498-2 | Distribución de tamaños de hábitat (323 / 106 / 6 de 435 observaciones) | TC (Métodos, Resultados y Tablas 1–5) |
| Mwingira VS, Spitzen J, Mboera LEG, Torres-Estrada JL, Takken W (2020). The influence of larval stage and density on oviposition site-selection behavior of the Afrotropical malaria mosquito *Anopheles coluzzii*. J Med Entomol 57(3):657–666. doi:10.1093/jme/tjz172 | Señal de larvas (Non-Goals) | TC |
| Schoelitsz B, Mwingira V, Mboera LEG, et al. (2020). Chemical mediation of oviposition by *Anopheles* mosquitoes: a push-pull system driven by volatiles associated with larval stages. J Chem Ecol 46(4):397–409. doi:10.1007/s10886-020-01175-5 | Señal de larvas (Non-Goals) | TC |
| Munga S, Minakawa N, Zhou G, Barrack OOJ, Githeko AK, Yan G (2006). Effects of larval competitors and predators on oviposition site selection of *Anopheles gambiae* sensu stricto. J Med Entomol 43(2):221–224. doi:10.1093/jmedent/43.2.221 | Señal de larvas (Non-Goals) | TC |
| Sumba LA, Ogbunugafor CB, Deng AL, Hassanali A (2008). Regulation of oviposition in *Anopheles gambiae* s.s.: role of inter- and intra-specific signals. J Chem Ecol 34(11):1430–1436. doi:10.1007/s10886-008-9549-5 | Señal de larvas (Non-Goals) | R |
| Lorenz LM et al. (2013). Parasit Vectors 6:131 (https://link.springer.com/article/10.1186/1756-3305-6-131) | Atracción de *An. gambiae* y *An. arabiensis* por olor de huésped: 30 m (campo), 70 m (túnel de semi-campo) | R (según la revisión de alcance sensorial del autor, 2026-11-25; no es un radio de detección de charcas) |
| Odero JO, Fillinger U, Rippon EJ, Masiga DK, Weetman D (2019). Using sibship reconstructions to understand the relationship between larval habitat productivity and oviposition behaviour in Kenyan *Anopheles arabiensis*. Malar J 18:286. doi:10.1186/s12936-019-2917-5 | Reparto del lote entre charcas (~50 %) | R |
| Herrera-Varela M, Lindh J, Lindsay SW, Fillinger U (2014). Habitat discrimination by gravid *Anopheles gambiae* sensu lato – a push-pull system. Malar J 13:133. doi:10.1186/1475-2875-13-133 | Reparto del lote (~18 %), calidad del agua | R |
| Midega JT et al. (2007). J Med Entomol 44:923 (PMC2705338) | Distancia máxima de vuelo 661 m | R |
| Himeidan YE et al. (2009). Malar J 8:234 | Duración de charcas: cima 16–17 d, arroyo 50–64 d | R |
| McCann RS et al. (2014). Int J Health Geogr 13:17 | Duración de hábitats de 20–40 d | P (resumen visto en buscador) |
| Funk C et al. (2026). CHIRPS v3.0, Sci Data 13:718. doi:10.1038/s41597-026-07096-4; conjunto de datos doi:10.15780/G2JQ0P | Lluvia diaria, 0,05°, CC BY 4.0, publicado el 2025-01-01 | R (landing page y README de CHC; no abierto el artículo) |
| Eneh LK, Fillinger U, Borg-Karlson A-K, Kuttuva Rajarao G, Lindh J (2019). *Anopheles arabiensis* oviposition site selection in response to habitat persistence and associated physicochemical parameters, bacteria and volatile profiles. Med Vet Entomol 33(1):56–67. doi:10.1111/mve.12336 | Clima de Mbita (`0°26′ S, 34°12′ E`): lluvia media anual de 1 769 mm (2010–2013, estación de icipe) y temperatura de 18–28 °C. No contiene duraciones de charcas naturales | TC |
| Yamana TK, Eltahir EAB (2013). Parasit Vectors 6:235. doi:10.1186/1756-3305-6-235; Hardy A et al. (2013). PLoS ONE (PMC3849348) | Evidencia de nivel freático y humedad del suelo, citada solo para justificar que se descarten (sección 12) | R |
| Bayoh MN, Lindsay SW (2003). Bull Entomol Res 93:375–381 | Curva de desarrollo larval del motor | P (ya citada en el YAML) |

--------------------------------------------------------------------------------

*Drafted with EGM*
