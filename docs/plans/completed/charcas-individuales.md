# Charcas individuales, duración por área y competencia calibrada

*   **Author:** david-fm
*   **Status:** Cerrado el 2026-12-01 (ejecutado hasta W4 menos la escala; ver §10)
*   **Date:** 2026-11-29
*   **Base:** rama `sim/individualization-movement` (`5b2a4a2`); este plan vive en la rama `sim/charcas-individuales`.
*   **Origen:** fusión de dos implementaciones del problema de las charcas (`sim/criaderos-clases` y `worktree-criaderos-escalas-deteccion`, referencias históricas, no dependencias), un plan de charcas individuales, cinco fichas de literatura y los artículos leídos en texto completo que figuran en References. Las Premisas que cita están resumidas en el Apéndice A; el estudio de salinidad queda fuera de este plan (`m7-3-multi-species.md`).

--------------------------------------------------------------------------------

*Tiers de las magnitudes* (heredados de `individualization-and-movement.md`, con uno añadido): `[M]` medido en esta plataforma; `[P]` publicado, usado en su contexto, con referencia; `[A]` ajustado por este plan a datos publicados; `[EP]` estimación propia sin respaldo directo, que no se "mejora" sin dato. Un número sin tier no entra. Un valor `[P]` o `[A]` transferido a otro contexto (de una maceta a una charca, de Kenia a Ghana) lleva además una fila `[EP]` de transferencia en TP §11 (sección 11 del Technical Plan).

*Notación.* `R` es la lluvia diaria (mm); `r_p` es el radio de percepción de la hembra (m); `W_j` y `W_0` son los pesos de elección de la charca `j` y de la opción "ninguna"; `A_j` es el área de la charca (m²); `p` es la supervivencia de un lote hasta pupa y `q` una probabilidad de pérdida en una noche; `ρ` es la escala de lluvia de `z` (mm) y `ρ_c` la correlación entre área y `ξ`; `κ` es la capacidad en larvas/m². `ODD` es la descripción del modelo (`docs/concepts/abm/odd-2010-malariasentinel.tex`). El `[EP]` de un valor, el BH (Beverton-Holt) y el CUJ (recorrido de usuario) se definen donde aparecen y en el glosario del Apéndice A.

## Overview

MalariaSentinel simula la transmisión de malaria en Ghana y en áreas concretas del país (AOI). El ABM (`mal_abm_fast`, C++) simula mosquitos *Anopheles* que nacen en agua, se alimentan de personas y ponen huevos.

Este plan sustituye el modelo de agua por celda de 1 km² por **charcas individuales**. Cada charca tiene una posición en metros locales, un tipo de terreno, un área, un umbral de humedad `ξ` (que sale de su área) que decide cuándo tiene agua, y una cohorte acuática propia. La lluvia de la celda y el tamaño de la charca fijan cuánto dura cada una. La hembra grávida elige una charca de forma estocástica entre las que tiene a menos de 70 m y se compromete con un vuelo hacia ella. Las larvas de una charca compiten según su densidad por área, con parámetros ajustados a Muriu et al. 2013. La pérdida de larvas por lluvia se ajusta a Paaijmans et al. 2007 con un algoritmo reproducible. La lluvia se lee de CHIRPS v3.0. La salinidad conserva el comportamiento actual (filtro duro de atracción y factor de supervivencia larvaria de la fila por defecto); el diseño por especie queda en `m7-3-multi-species.md`. El plan está escrito para ejecutarse en paralelo por varios agentes, en una sola rama (`sim/charcas-individuales`), con archivos de propiedad exclusiva (Detailed Implementation).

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
5.  **La duración de las charcas no depende de su tamaño ni se calibra.** `z` depende solo de la lluvia, con una memoria de 5 d, y todas las charcas de una celda reaccionan igual. Los estudios de campo dan duraciones de 16 a 64 d (Himeidan 2009, McCann 2014) y 61,8 ± 10,5 d (media ± error estándar) con agua por charca y año (Minakawa 2005; 61,8/365 ≈ 0,17 del año con agua); en Minakawa la estabilidad crece con el tamaño (función potencia, r² = 0,91) `[P]`. El modelo da unos 5 d tras un pulso de 10 mm.
6.  **La fuente de lluvia se retira.** El README del diario de CHIRPS v3.0 dice que v2.0 se retira y que su último mes de operación será diciembre de 2026 (la página de aterrizaje dice que continúa hasta 2026). CHIRPS v3.0 (publicado el 2025-01-01, 0,05°, CC BY 4.0) aplica una corrección de captura de pluviómetro que, según su README, lo hace más húmedo que v2.0; el efecto sobre lo calibrado con v2.0 no se ha cuantificado.
7.  **La salinidad y la desecación no tienen efecto sobre las larvas con base científica.** Este plan conserva el comportamiento actual de la salinidad (filtro duro de atracción y factor de supervivencia larvaria con la fila por defecto); la salinidad por especie se diseña en `m7-3-multi-species.md`. La desecación mata solo huevos y larvas L1–L2, y deja L3–L4 y pupas congeladas sin límite de tiempo, sin evidencia de que sobrevivan así.

## Goals

*   **G1. Charca individual con posición.** Cada charca tiene identificador, posición en metros locales, tipo de terreno, área y umbral `ξ`. Las charcas se generan por **bloques de 100 m** (una retícula geográfica fija, independiente de la bbox): el número de charcas de tipo `g` en el bloque `b` es `Poisson(N_0·a_b·f_b,g)` con `f_b,g` la fracción medida del bloque en cada tipo de terreno (Dynamic World a 10 m) y la misma densidad por área para todos los tipos. No hay pesos de cobertura sin dato (urbano, agrícola, regadío). Las masas de agua y de humedal se representan con **una charca permanente por bloque de 100 m con agua**.
*   **G2. La duración de una charca emerge de la lluvia y de su tamaño.** Cada celda tiene una humedad `z` (de 0 a 1) que sube con la lluvia diaria y se descarga con memoria exponencial los días secos (`ρ` y `τ`). El umbral `ξ_j` de cada charca se sortea a partir de su área con una correlación `ρ_c = 0,9` fija `[EP]` y un residuo aleatorio `ε_j` (TP §3). Tiene agua mientras `z ≥ ξ_j`. El caso de uso E24 calibra `ρ` contra Minakawa 2005 con `τ = 5 d` y `ρ_c` fijos (`τ` se reporta como perfil); calibrar `ρ_c` con Minakawa es un paso posterior opcional.
*   **G3. Competencia por charca, por área.**
    *   El área se sortea de una lognormal truncada (TP §3).
    *   La capacidad es `K = κ·A` con `κ = 1 605` larvas/m² `[A]`.
    *   La supervivencia del lote hasta pupa es una Beverton-Holt de toda la fase: `p = s0·K/(K + N)` con `s0 = 0,532` `[A]` y `N` la densidad inicial del lote. Con los tres puntos de Muriu (32 / 128 / 512 larvas por maceta de 0,096 m²) el ajuste de dos parámetros da 0,44 / 0,29 / 0,12 frente a 0,43 / 0,32 / 0,09 observados (SSE 0,0021; el punto de 512 se sobrestima 0,033). E20 debe reproducir esa curva ajustada y reportar la desviación respecto de lo observado.
*   **G4. Pérdida por lluvia ajustada a Paaijmans 2007.** La pérdida de larvas es una función de la cantidad diaria de lluvia con parámetros que salen de un algoritmo versionado sobre los datos del paper.
*   **G5. Elección estocástica de charca con radio de percepción de ≤70 m.** La hembra grávida elige entre las charcas con agua a menos de `r_p = 70 m` con un peso `W_j = (w_tipo/w_max)·e^(−d/s)` y una opción "ninguna" de peso `W_0 = 0,3`, relativo a la mejor charca a distancia 0. `s = r_p/ln(1/edge_weight)` con `edge_weight = 0,3`. Una charca con salinidad por encima del tope de la fila por defecto tiene peso 0. Si no hay charca a la vista, la hembra explora al azar cada noche y repite el sorteo al día siguiente hasta el tiempo de expiración de 7 días. Al elegir queda comprometida y llega **ese mismo día**.
*   **G6. Cohortes por charca y día de llegada.** La clave es `(charca, día de llegada, etapa, instar)`. Los lotes de días distintos empiezan como subcohortes separadas, cada una con su `ln p`; solo se fusionan si coinciden en desarrollo y en `ln p` dentro de las tolerancias de TP §5. El adulto emerge en la posición de la charca. Todo el lote de una hembra va a una sola charca.
*   **G7. Abundancia con ancla y con análisis.** `N_0` sale de Minakawa 2005. Antes de W1 se corre un análisis de equilibrio (W0b) que dice qué regula la población; su resultado y la consecuencia para la abundancia se registran en Open Questions.
*   **G8. Datos de entrada.** CHIRPS v3.0 se lee directamente. Las 9 clases de Dynamic World se agregan a bloques de 100 m con todos los píxeles de 10 m.
*   **G9. Sin diferencias entre subespecies en el comportamiento.** Un comportamiento general (fila `neutral` de pesos; velocidad y salinidad de la fila `default_species`).
*   **G10. Reproducibilidad.** Dos corridas con la misma semilla dan salidas idénticas; la semilla de cada charca depende de su bloque geográfico y no de la bbox.
*   **G11. Cada `[EP]` tiene un plan.** Todo supuesto sin dato tiene una fila en sección 11 del Technical Plan.
*   **G12. Ejecutable en paralelo por varios agentes.** La implementación se divide en paquetes de trabajo con archivos de propiedad exclusiva, contratos congelados al principio y un integrador único para los archivos compartidos.
*   **G13. Salinidad: base conservada.** La charca hereda la salinidad de su celda. Se conservan el filtro duro de atracción (`salinity_hi_tol_ppt` de la fila `default_species`) y el factor de supervivencia larvaria actual (`salinity_suitability`). La tolerancia por especie, la oviposición graduada, la eclosión y el desarrollo se diseñan en `m7-3-multi-species.md`.
*   **G14. Desecación en todas las etapas.** Una charca sin agua mata las etapas acuáticas en días o semanas, con parámetros de literatura o `[EP]` declarados; ninguna etapa queda congelada sin límite.

## Non-Goals

*   **Señal de larvas conespecíficas en la elección** (Mwingira 2020, Schoelitsz 2020, Munga 2006, Sumba 2008). Mejora futura documentada. Sus umbrales equivalen a `N/K ≈ 3` y `≈16` con la capacidad de este plan y no hay curva dosis-respuesta.
*   **Reparto del lote entre varias charcas** (Odero 2019: ~50 %; Herrera-Varela 2014: ~18 %). Esta versión pone todo el lote en una charca; sobrerrepresenta la competencia entre hermanos.
*   **Humedad del suelo y nivel freático** (ERA5-Land, `S_sup`, `u`, `S_c`, `w`, `λ_h`, percentiles de normalización). Eliminados del plan, no aplazados (TP §12).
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
*   **Alcanzar el 0,17 con `ρ`.** Con `ξ` uniforme, la fracción de charcas con agua es la media anual de `z`. Con lluvia sintética de ≈1 769 mm al año (media de Mbita según Eneh 2019; distribución inventada) y `ρ = 2,5 mm`, `τ = 5 d` sale ≈0,49, unas 3 veces el 0,17. E24 ajusta solo `ρ` ∈ [1; 200] mm con `τ = 5 d` fijo (un parámetro para un objetivo; `τ` ∈ {2,5; 5; 10} d se reporta como perfil, no como parámetro libre). Si el ajuste no entra en el intervalo 0,11–0,22 (≈ ±2 errores estándar de 61,8 ± 10,5 d), el script falla, se reporta el residuo y se abre una pregunta al autor del plan; el desplazamiento de `ξ` (Alternativa P) es la salida conocida.
    **Resultado de E24 paso 1 (W1, 2026-11-30): no se alcanza.** Con `τ = 5 d`, la fracción del año con agua va de 0,68 (`ρ` = 1 mm) a 0,30 (`ρ` = 200 mm), con límite ≈ 0,28; el residuo en el mejor caso es +0,129. Es estructural: la fracción es la media de `z` sobre su máximo y tiene un suelo que fija la serie de lluvia (con `τ` = 2,5 d el rango es 0,57–0,21; solo con `ρ` muy grande entra en el intervalo). Con los valores actuales (`ρ` = 2,5, `τ` = 5) sale 0,66. La serie usada es **CHIRPS v2.0** (el servidor de v3.0 rechazó las conexiones), así que hay que repetirlo con v3.0 antes de decidir (`tools/fetch_mbita_chirps.py` y `tools/calibrate_persistence.py`). `ρ` se queda en 2,5 mm. **Decisión pendiente del autor** (salida conocida: Alternativa P).
    **Decisión del autor (2026-11-30):** repetirlo con CHIRPS v3.0 antes de decidir nada sobre `ξ`. Pendiente: el servidor de CHC responde `429 Too Many Requests`; cuando lo permita, `tools/fetch_mbita_chirps.py` y `tools/calibrate_persistence.py`.
*   **`ℓ_max` y `Q_ref` (W1).** El mejor ajuste (0,92; 31,3 mm) no es estable entre semillas (0,34–0,74 en `ℓ_max`): la región aceptada es una cresta. Se aplica el mejor ajuste, como dice la regla del plan; la alternativa estable es el par mediano (0,49; 13,9 mm), a decisión del autor.
    **Decisión del autor (2026-11-30):** se usa el par mediano, `ℓ_max` = 0,49 y `Q_ref` = 13,88 mm.
*   **Puerta de W2: E21 no pasa (2026-11-30); W3 no empieza hasta resolverlo.** Con 200 réplicas de 20 larvas, el exceso medido es 0,154 en L1 (objetivo 0,175 ± 0,012) y 0,0415 en L4 (0,048 ± 0,005); la correlación de Spearman sí pasa. No hay sesgo del motor (con 20 000 larvas L4: 0,047433 frente a 0,047434 esperado). Causas: el error estándar con 200 réplicas de 20 larvas (≈ 0,013 en L1 y 0,0045 en L4) es del tamaño de la tolerancia, y la combinación multiplicativa de TP §6 deja el exceso esperado en L1 en ≈ 0,164, en el borde inferior (0,163). **Las tolerancias no se han tocado. Decisión del autor:** más larvas o réplicas, definir el observable como la pérdida del paso de lluvia, o combinar la pérdida de forma aditiva.
    **Decisión del autor (2026-11-30):** el observable de E21 es la pérdida del paso de lluvia (larvas muertas por lluvia entre las larvas en charcas con agua al empezar el paso, métrica `rain_loss_fraction`), que es lo que mide el exceso de Paaijmans. TP §10 y DIP §7 se leen con esta definición.
    **Resultado con las dos decisiones (2026-11-30): E21 sigue sin pasar** (L1 0,151 y L4 0,0385). El motor no tiene sesgo (esperado en las noches sorteadas: 0,158 y 0,043). La causa es el par elegido: con (0,49; 13,88) el exceso esperado es 0,161 / 0,043, fuera de la banda; entró en la región aceptada por el ruido de la simulación ABC. Las medianas de cada parámetro por separado (0,49; 11,98) dan 0,175 / 0,047. Además el error estándar de L1 con 20 larvas por réplica (0,011) es casi la tolerancia (0,012). Pendiente de decisión del autor.
    **Decisión del autor (2026-11-30):** `ℓ_max` = 0,49, `Q_ref` = 11,98 mm y E21 con 160 larvas por réplica (los 8 recipientes de 20 de Paaijmans) en lugar de 20.
    **Puerta de W2 cerrada (2026-11-30):** E21 pasa (exceso 0,170 en L1 y 0,0448 en L4; Spearman 0,98 y 0,94), con E20, E22, E26, E00–E19 idéntico, paridad y determinismo.
*   **Resto de la puerta de W2: en verde.** E00–E19 idéntico con las charcas apagadas, E20, E22, E26 y E07 pasan, paridad C++/Python con más de 10⁴ charcas y determinismo. E24 y E25 son informes (E24 no alcanza 0,17: 0,52 / 0,62 / 0,74 con τ = 2,5 / 5 / 10 d).
*   **Qué regula la población.** El análisis de equilibrio (W0b, DIP §3) responde si la capacidad por área acota la abundancia (estimación inicial: no; ver TP §11, fila 17). **Resultado de W0b (2026-11-29, `tools/equilibrium_check.py`):** `R0` a densidad baja ≈ 54 (233 huevos por hembra a lo largo de su vida × 0,532 × supervivencias de huevo y pupa × 0,5), así que la BH solo equilibra con `N/K` ≈ 53; con 1 219 m² de agua por km² (`K` ≈ 2,0·10⁶ larvas/km²) eso son ≈ 3·10⁷ huevos/km²/día y ≈ 2·10⁶ adultos/km², unas 6 veces el extremo alto de Costantini (3·10⁵/km²). **Rama elegida: el lado adulto regula y la abundancia absoluta no es interpretable;** el plan continúa (G3 es un objetivo propio) y toda cifra de abundancia se reporta como relativa a la corrida de referencia.
*   **CHIRPS v3.0.** Falta confirmar los nombres de fichero de `daily/` (paquete B). El sabor queda fijado en `rnl` (desde 1981), que la serie de Mbita (1999–2000) exige.
*   **CHIRPS v3.0 se aplaza (2026-12-01, decisión del autor: era una mejora opcional).** El servidor de CHC volvió a responder `429 Too Many Requests` tras 116 de los 426 días de Mbita, pidiendo un día cada vez. Se mantienen la serie y los datos v2.0; los CSV no se han modificado. E24 queda con el resultado v2.0 (no alcanza 0,17), la comparación v2.0/v3.0 (TP §11, fila 14) sin hacer y `ξ` sin decidir. Pendiente de decidir: el loader sigue teniendo v3.0 como valor por defecto y CHC retira v2.0 después de diciembre de 2026.
*   **Supuestos que mueven la abundancia más del 10 % (W4, 2026-12-01; ver DIP §8).** Pérdida por lluvia (`ℓ_max`, par `(ℓ_max, Q_ref)`, cocientes por etapa y de huevo/pupa), `τ`, radio de percepción, `W_0`, peso de cultivo, y gracia de desecación de L3–L4.
*   **Salinidad por especie.** Diferida a `m7-3-multi-species.md` (estudio de la salinidad en *Anopheles*: tolerancias por especie, oviposición graduada, eclosión y desarrollo). Aquí solo se conserva el comportamiento actual.
*   **Referencia adicional de persistencia en Ghana.** Forson et al. 2023 (59 hábitats, estabilidad estacional) queda como contraste de E24, no como objetivo: sus hábitats son sobre todo pozos y estanques con agua subterránea.
*   **Decisiones sujetas a revisión.** `N_0` de terreno abierto aplicado a todos los tipos; un sorteo de elección por día y hembra; posición uniforme dentro del bloque de 100 m; área de la charca de agua permanente igual a la fracción del bloque.
*   **Corrida de un año en Accra con siembra uniforme: explosión (2026-11-30).** La corrida de un año explota: adultos 7·10³ al día 50, 4·10⁶ al día 226, 4,6·10⁷ al día 262 y 2,9·10⁸ al día 293; RSS de 7,5 GB; se detuvo. Causas probables: (i) las charcas de agua permanente (área = fracción de agua de cada bloque de 100 m; total ≈ 6·10⁷ m²; `K` ≈ 10¹¹ larvas) dan 10–30 veces la capacidad de todas las charcas de lluvia juntas; (ii) el resultado de equilibrio de W0b (el lado adulto regula, con `N/K` ≈ 53). **La puerta de escala de DIP §9 no pasa.** Se están escribiendo los planes de análisis; no hay ninguno ejecutado todavía.

## Critical User Journeys (CUJs)

### CUJ 1: una charca de lluvia se llena, dura y se seca

*   **Given**: una celda de terreno abierto con charcas generadas al arrancar, cada una con su `ξ_j`; `z` de la celda cerca de 0 tras varios días secos.
*   **When**: caen 10 mm de lluvia el día 1 y no vuelve a llover.
*   **Then**: `z` sube a ≈0,98 y las charcas con `ξ_j ≤ 0,98` tienen agua; cada una se seca el día en que `z` baja de su `ξ_j` (`τ·ln(z₀/ξ_j)` días sin más lluvia); las de `ξ_j` bajo, que son en promedio las de más área, duran más. Una charca que se seca no pierde su `ξ_j` y vuelve a llenarse con la lluvia siguiente.

### CUJ 2: una hembra grávida pone en una charca cercana

*   **Given**: una hembra grávida en búsqueda de sitio, con una charca abierta con agua a 20 m, una urbana con agua a 60 m y una abierta seca a 30 m.
*   **When**: llega la fase en que busca sitio.
*   **Then**: sortea entre las dos charcas con agua y la opción "ninguna" con pesos `W_abierta = 1·e^(−20/58,1) = 0,71`, `W_urbana = 0,375·e^(−60/58,1) = 0,13` y `W_0 = 0,3`, es decir probabilidades de 0,62, 0,12 y 0,26 (la seca no entra). Si elige una, vuela, llega ese mismo día y pone el lote entero como subcohorte nueva con su día de llegada. Si sale "ninguna", explora y repite al día siguiente; a los 7 días sin poner abandona el lote.

### CUJ 3: una hembra sin charcas a la vista las encuentra por vuelo aleatorio

*   **Given**: una hembra grávida a más de 70 m de cualquier charca con agua.
*   **When**: pasan los días de búsqueda.
*   **Then**: cada noche se mueve con la exploración estocástica extraída de la cascada de movimiento y al día siguiente sortea entre las charcas con agua que tiene a menos de 70 m de su posición de ese momento. Si no encuentra ninguna en 7 días, abandona el lote y vuelve a buscar huésped.

### CUJ 4: una charca recibe lotes de huevos en días distintos y las larvas compiten

*   **Given**: una charca de 3,8 m² (`K = 1 605 × 3,8 ≈ 6 100` larvas) que ya tiene 3 000 larvas vivas.
*   **When**: una hembra pone 120 huevos hoy y otra pone 120 huevos dentro de tres días.
*   **Then**: el lote de hoy tiene `N = 3 000 + 120·0,91 ≈ 3 109` (los 120 huevos se descuentan por la mortalidad de huevo hasta L1) y `p = 0,532·6 100/(6 100 + 3 109) = 0,35`; el de dentro de tres días recibe su propio `p` con las larvas vivas de ese día. Si dos lotes llegan el mismo día a la misma charca, comparten un único `N` y un único `p`. Los lotes de días distintos son subcohortes separadas (se fusionan después solo si cumplen la tolerancia de TP §5). Cada lote madura según la temperatura y emerge en la posición de la charca.

### CUJ 5: una lluvia fuerte mata larvas en una charca con agua

*   **Given**: una charca con agua con larvas L1 y L4 en subcohortes distintas.
*   **When**: el día de CHIRPS v3.0 trae 25 mm.
*   **Then**: cada subcohorte pierde `Binomial(n, ℓ(25 mm)·r_etapa)`, con `r` = 1 para L1 y 0,27 para L4; huevos y pupas no pierden por lluvia. Los días sin lluvia no hay esta pérdida.

### CUJ 6: una charca se seca con larvas dentro

*   **Given**: una charca sin agua desde hace 3 días con larvas L4 y pupas.
*   **When**: pasa el día 4 y el 5 sin lluvia.
*   **Then**: L3–L4 y pupas mueren con la tasa de desecación tardía (TP §5); si la charca se vuelve a llenar antes, las supervivientes siguen su desarrollo. Ninguna etapa queda congelada sin límite.

### CUJ 7: una charca con salinidad sobre el tope no atrae (no regresión)

*   **Given**: dos charcas con agua, una bajo el tope de la fila por defecto y otra por encima.
*   **When**: una hembra grávida las evalúa y, aparte, una hembra pone huevos en la de salinidad baja.
*   **Then**: la charca sobre el tope tiene peso 0 y no se elige; las larvas de la otra sobreviven con el factor de salinidad actual, igual que antes de este plan. Es una prueba de **no regresión** del comportamiento actual, no de validez biológica del tope (que el estudio de salinidad no sostiene como tope duro; ver `m7-3-multi-species.md`).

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
   Cada día (orden único en TP §8):
     z por celda → estado de agua → pérdidas → desarrollo → emergencia → hembras → llegadas → salidas
```

La charca tiene agua si `z[celda] ≥ ξ_j`. Como las posiciones no cambian y el estado de agua sale de comparar el `z` de la celda con `ξ_j`, **no se reconstruye ningún índice cada día**: la consulta filtra por agua al evaluarla.

### 2. Humedad de lluvia de la celda (`z`)

*   **Terminología.** "Humedad" significa solo `z`: un índice de 0 a 1 de cuánta lluvia reciente hay en la celda. **No es humedad del suelo, ni del aire, ni nivel freático** (TP §12).
*   **Recursión (la que ya tiene el motor, `habitat_availability.hpp`):** `z_dry = z_ayer·e^(−Δ/τ)` y `z_hoy = z_dry + (1 − z_dry)·(1 − e^(−R/ρ))`, con `Δ` = 1 d, `R` la lluvia diaria de CHIRPS v3.0 (mm), `ρ = 2,5 mm` (cuánta lluvia llena la humedad: con `R = ρ`, el 63 %) y `τ = 5 d` (memoria seca: pierde el 18 % cada día seco) `[EP]`. E24 recalibra `ρ` y `τ`.
*   Todas las charcas de la celda ven el mismo `z`; lo que las distingue es su umbral `ξ_j`.

### 3. Registro de charcas

**Unidad de generación: el bloque de 100 m.** Una retícula geográfica fija en grados (paso 0,0009° ≈ 100 m), anclada en 0° de longitud y latitud, no en la bbox del AOI. Un bloque `b` tiene índice entero `(ix, iy)`, área `a_b` en km² y, para cada clase de Dynamic World, una fracción `f_b,c` medida con los píxeles de 10 m (contados 0–100). El ingest guarda estos recuentos (TP §7). Las 9 clases de Dynamic World, por índice: 0 agua, 1 árboles, 2 hierba, 3 vegetación inundada, 4 cultivos, 5 matorral, 6 construido, 7 suelo desnudo, 8 nieve y hielo. Su correspondencia con los tipos de charca: `open` = 2 + 5 + 7, `crop` = 4, `urban` = 6, `surface` = 0 (agua), `wetland` = 3; 1 y 8 no generan charcas.

**Charcas aleatorias.** Para cada bloque y tipo `g` ∈ {`open`, `crop`, `urban`}: `n_b,g ~ Poisson(N_0·a_b·f_b,g)`, con `f_open = f₂ + f₅ + f₇` (hierba, matorral, suelo desnudo), `f_crop = f₄` y `f_urban = f₆`. Árboles (1) y nieve (8) no generan charcas. `N_0 = 800` sitios por km² de terreno `[P]` (Minakawa 2005: 32 charcas en ≈0,04 km² en un año; terreno abierto desnudo; `[EP]` de transferencia a todos los tipos y a Ghana). `N_0` cuenta **sitios candidatos**: solo los que tienen un `ξ_j` por debajo del máximo de `z` se llenan alguna vez. E24 reporta cuántas de las 32 charcas esperadas se forman con el `ρ` calibrado. Con `a_b ≈ 0,01 km²`, `λ ≤ 8` por tipo y bloque: el Poisson se muestrea con el método multiplicativo de Knuth.

**Masas de agua y humedal.** Para cada bloque con `f₀ ≥ 0,01` (clase agua; un píxel de 10 m es 0,01), una charca permanente de tipo `surface`, con área `f₀·a_b` y `ξ = 0`. Lo mismo con `f₃ ≥ 0,01` (vegetación inundada) para el tipo `wetland`. Posición uniforme en el bloque. Un lago de varios km² son cientos de charcas permanentes de ≤ 10⁴ m², con `K` acotado. Los píxeles de mar quedan fuera por la máscara de costa del ingest.

**Cada charca** tiene: `id` (índice en un arreglo plano ordenado por `(iy, ix, tipo, j)`), posición `(x, y)` en metros locales, área `A_j`, umbral `ξ_j` y tipo.

*   **Área** (charcas aleatorias): `ln A_j ~ Normal(μ₀, σ_A)` truncada en `[A_min, A_max]`, con `μ₀ = 1,34` (mediana 3,8 m²), `σ_A = 1,5`, `A_min = 0,02 m²` y `A_max = 100 m²`, igual para todos los tipos (Premisa 4c). `μ₀` y `σ_A` son un ajuste a las proporciones acumuladas de 435 observaciones en el sur de Ghana (74,3 % ≤ 10 m², 98,6 % ≤ 100 m²; Forson et al. 2023) `[A]` con dos restricciones y dos parámetros, sin grado de libertad para validar. `A_min` es la cuenca más pequeña de Paaijmans (Ø 16 cm) y `A_max` el punto desde el que se solapa con el agua persistente `[EP]`. Límites: son visitas, no hábitats distintos (59 hábitats); dominan pozos (214 de 435) y estanques artificiales (145), no charcas de lluvia, así que `μ₀` probablemente está sobreestimado para charcas pluviales; no hay muestreo bajo ~1 m². Media truncada 8,9 m².
*   **Umbral** (charcas aleatorias), en cuatro pasos:
    1.  `q_j` (un uniforme de la semilla de la charca) es el percentil del área entre las charcas, y `A_j = F_A⁻¹(q_j)` con `F_A` la distribución de la lognormal truncada: `A_j = exp(μ₀ + σ_A·Φ⁻¹(Φ_lo + q_j·(Φ_hi − Φ_lo)))`, con `Φ_lo = Φ((ln A_min − μ₀)/σ_A)` y `Φ_hi = Φ((ln A_max − μ₀)/σ_A)`.
    2.  `Z_A = Φ⁻¹(q_j)` (`Φ` es la normal estándar): el percentil de la distribución **truncada** pasado a normal, no el z de la normal sin truncar.
    3.  `ε_j ~ Normal(0,1)`: un número por charca, fijo, independiente del área. **No es una magnitud física** ni la profundidad (que el modelo no tiene): es el residuo que resume lo que hace que dos charcas del mismo tamaño no duren igual y que el modelo no mide (profundidad, suelo, drenaje, sombra, microrelieve, agua subterránea).
    4.  `Y_j = ρ_c·Z_A + √(1 − ρ_c²)·ε_j` y `ξ_j = 1 − Φ(Y_j)`.

    `ρ_c = 0,9` `[EP]` es la correlación entre tamaño y facilidad para tener agua: con 1, `ξ_j = 1 − q_j`; con 0, son independientes; con 0,9, el área explica el 81 % de la variación de `Y_j` y `ε_j` el 19 %. El `√(1 − ρ_c²)` mantiene `Y_j` como campana estándar, así que `ξ_j` es **uniforme en (0,1)**: la fracción de charcas aleatorias con agua cuando la celda está en `z` es `z`, sea cual sea `ρ_c`; `ρ_c` solo decide cuáles tienen agua. Ejemplo con `ρ_c = 1`, `ρ = 2,5 mm`, `τ = 5 d` y 10 mm sobre celda seca (`z₀ = 0,98`) sin más lluvia: 0,5 m² (`ξ = 0,91`) tiene agua 0,4 d; 3,8 m² (`ξ = 0,49`) 3,4 d; 10 m² (`ξ = 0,25`) 6,8 d; 30 m² (`ξ = 0,07`) 13,1 d; 80 m² (`ξ = 0,007`) 25 d. Con `ρ_c = 0,9`, dos charcas de 3,8 m² tienen `ξ` entre ≈0,33 y ≈0,67 a ±1 desviación de `ε_j`: 5,4 d o 1,9 d en el mismo ejemplo.

*   **Semilla y determinismo.** El bloque `(ix, iy)` es un identificador geográfico (no depende de la bbox). La semilla de una charca es `mix64(semilla_de_corrida, ix, iy, tipo, j)` (definición exacta en DIP §2). El número `n` del Poisson usa el índice reservado `j = 0xFFFFFFFF`; las charcas usan `j = 0 … n−1`. De la semilla de cada charca salen, en orden fijo, cuatro uniformes en (0,1) abierto `u₁ … u₄`: `x = u₁` e `y = u₂` (posición dentro del bloque), `q = u₃` y `ε = Φ⁻¹(u₄)`.
*   **Memoria `[EP]` (cálculo, sin medir):** ≈1,9·10⁶ charcas aleatorias en Accra (800/km² × 3 400 km² × fracción media de terreno con hábitat ≈0,7) más ≈2·10⁴ de agua permanente, a ≈40 B cada una ≈ 76 MB; el artefacto de 100 m pesa ≈3 MB; la racha seca de todas las charcas (`uint16`) añade ≈4 MB.
*   **Estado dinámico:** la racha de días secos de todas las charcas (en `PoolWorld`) y, solo para charcas con cohortes, las subcohortes (en el banco).

### 4. Elección de charca y vuelo comprometido

Una vez al día, al iniciarse la fase de búsqueda de sitio (en el paso de adultos del orden diario, TP §8), la hembra grávida sin destino consulta las charcas con agua a menos de `r_p = 70 m` de su posición de ese momento (`oviposition.perception_radius_m`, `[EP]`; techo por analogía con el olor de huésped a 30–70 m `[P]`; sensibilidad con 30 m). El índice espacial usa bins de tamaño `r_p` (así los 3×3 bins vecinos cubren cualquier punto a distancia ≤ `r_p`).

*   **Peso** de la charca `j`: `W_j = (w_tipo(j)/w_max)·e^(−d_j/s)` con `s = r_p/ln(1/edge_weight)`, `edge_weight = 0,3` `[EP]` (≈58 m para `r_p` = 70 m, ≈25 m para 30 m). `w_tipo` sale de `species.neutral.weights`, con la clave del tipo de charca (DIP §2): `open_pluvial` 0,40, `urban_persistent` 0,15, `crop_pluvial` 0,05, `surface_persistent` 0,25, `wetland_persistent` 0,15; `w_max = 0,40`, de modo que la mejor charca a distancia 0 pesa 1. No entra en la oferta de charcas, solo aquí. Si la salinidad de la charca (la de su celda) es ≥ `salinity_hi_tol_ppt` de la fila `default_species`, `W_j = 0`.
*   **Opción "ninguna":** peso `W_0 = none_weight = 0,3` `[EP]`, en la misma escala (la mejor charca a distancia 0 es 3,3 veces más atractiva que no poner hoy). `P(j) = W_j/(W_0 + Σ_k W_k)`. `edge_weight` y `none_weight` son dos claves independientes que hoy valen lo mismo; el barrido de `r_p` (E25) cambia `s`, y el de `W_0` cambia solo la opción "ninguna". El radio `r_p` es un corte del índice, no una propiedad biológica: una charca a 400 m ya pesa `3·10⁻⁴` aunque entrara en la consulta. Entre 69 y 71 m el peso pasa de `edge_weight` a 0 por ese corte.
*   **Sin charca elegida:** la hembra sigue la exploración estocástica (paseo aleatorio correlacionado extraído de la cascada de movimiento: `n = daily_move_capacity_m/exploration_step_m` pasos de `exploration_step_m` = 50 m por noche, dentro de `exploration_range_m`). **No reevalúa durante la noche**: repite el sorteo al día siguiente desde donde termina. A los 7 días (`oviposition.timeout_days`) abandona el lote y vuelve a buscar huésped.
*   **Vuelo comprometido:** al elegir guarda `target_pool_id` y no reevalúa en ruta. A ≤ 70 m el vuelo cabe en el presupuesto diario (`species.<fila>.daily_move_capacity_m`, `[P]` 486–695 m/día), así que **llega el mismo día**, en el paso de llegadas del orden diario. La charca elegida tiene agua (el filtro se aplica al elegir y el estado de agua del día no cambia después), así que la hembra siempre llega y el lote se crea. No se modela la muerte en vuelo antes de llegar.
*   **Un lote por charca:** el lote entero (media 120 huevos, rango 30–170, `[EP]` existente del motor) va a una charca.
*   **Frecuencia del sorteo:** una vez al día es una decisión `[EP]` declarada como limitación (sortear en cada micro-paso haría que `W_0` casi no importe); no hay barrido porque no hay clave que lo permita.

### 5. Cohortes, competencia, desecación y salinidad

*   **Clave:** `(pool_id, día de llegada, etapa, instar)`. Cada lote crea una subcohorte con su fracción de desarrollo y las curvas térmicas del ODD. Solo se fusionan subcohortes de la misma charca, etapa e instar con `|Δ desarrollo| < δ_fus` (`δ_fus = 0,02` de la etapa, `[EP]`) y `|Δ ln p| < 0,05` (`[EP]`); el `ln p` fusionado es la media ponderada por número. `desarrollo` es la fracción de la etapa o del instar recorrida (de 0 a 1).
*   **Beverton-Holt de toda la fase, una vez por lote:** `p = s0·K/(K + N)` con `K = κ·A_j` (`κ = 1 605` larvas/m², `s0 = 0,532`, `[A]`: ajuste de Muriu con 2 parámetros a 3 puntos). `N` es un **número de larvas** y se define así: larvas vivas L1–L4 de la charca tras el paso de desarrollo del día, más los lotes que llegan ese día, donde un lote de huevos cuenta `huevos·(1 − egg_daily_mort)^d_huevo` (los huevos que llegarán a L1; `d_huevo` ≈ 1,1 d del ODD) y un lote que entra ya como L1 (E20, siembra inicial) cuenta lo que trae. Todos los lotes de ese día comparten el mismo `p`. Un lote no se penaliza por los que llegan después. Las larvas que sobreviven en una charca seca cuentan en `N` mientras estén vivas.
*   **Aplicación diaria sin depender de la duración larval:** la supervivencia del lote hasta pupa es `p`, repartida a lo largo del desarrollo larval: `n(φ) = n₀·p^φ`, con `φ = (instar − 1 + desarrollo)/4` (instares de igual duración en el ODD). `Δφ` es lo que avanza `φ` en el día (el avance de desarrollo del día dividido por 4). Así la supervivencia acumulada es `p` aunque la duración cambie con la temperatura (17,8 d a 25 °C en el ODD, 5–9 d en Muriu).
*   **Desecación en charcas sin agua** (todas las etapas acuáticas; el desarrollo se pausa mientras la charca está seca):
    *   huevos y L1–L2: `desicc_grace_days = 5`, `desicc_base_daily = 0,10`, `desicc_ramp_decay = 0,3` (valores existentes `[EP]`);
    *   **L3–L4 y pupas:** `desicc_late_grace_days = 1` y `desicc_late_daily = 0,5` `[EP]` (nuevos): tras `grace` días secos, cada día seco sobreviven la mitad. Con paso diario, la supervivencia es 12,5 % tras 4 d secos y 1,6 % tras 7 d. Respaldo: no hay evidencia de diapausa ni hibernación en larvas de *Anopheles*; Gimnig et al. 2003 estiman para L4 una supervivencia máxima de ≈113 h (≈4,7 d) en sustrato en desecación (cota superior, no media; resumen y fragmentos, no el artículo completo). Estas constantes son más duras que las de L1–L2, para las que no hay un dato comparable; se barren `grace` ∈ {0, 1, 3}, `daily` ∈ {0,3; 0,5; 0,8} y el caso `late = early`.
*   **Salinidad (base conservada).** Por encima de `salinity_hi_tol_ppt` de la fila `default_species` la charca no atrae (TP §4). Por debajo, `s_hat = salinity_suitability(fila, psu)` ∈ (0, 1] es un factor independiente sobre la supervivencia larvaria, como hoy: la supervivencia del día es `p^Δφ·s_hat^Δφ`, y `s_hat = 1` en agua dulce. La charca toma la salinidad de su celda (banda `salinity_ppt` del env NC, SMAP mensual de superficie marina a ≈40 km). **Diferido:** la tolerancia por especie, la oviposición graduada (el estudio no sostiene un tope duro: las hembras ponen huevos incluso en agua de mar), la eclosión, el desarrollo y la composición iónica van en `m7-3-multi-species.md`, con el estudio y sus fuentes.
*   **Límites declarados:** el lote de hoy no ve a los lotes futuros (asimetría); un lote grande en una charca pequeña domina su propia `N`.

### 6. Pérdida de larvas por lluvia

*   Un día con `R > 0` de CHIRPS v3.0 sobre la celda, cada subcohorte larval de una charca **con agua hoy** pierde `Binomial(n, ℓ(R)·r_etapa)`, con `ℓ(R) = ℓ_max·(1 − e^(−R/Q_ref))`. `r_L1 = 1`, `r_L4 = 0,27` (= 4,8/17,5, Paaijmans) `[A]`; `r_L2` y `r_L3` interpolados linealmente (0,76 y 0,51) `[EP]`; huevos y pupas, 0 (sin datos). No hay umbral de 40 mm.
*   **`ℓ` es el exceso sobre el control seco.** Paaijmans mide una pérdida de 5,5 % (L1) y 4,2 % (L4) en noches secas, que ya es mortalidad de fondo; `ℓ` es el exceso en noches con lluvia (17,5 % y 4,8 %). La supervivencia diaria de una subcohorte con agua es `p^Δφ·s_hat^Δφ·(1 − ℓ(R)·r_etapa)`: se combinan de forma multiplicativa (una aproximación: `ℓ` es una diferencia en puntos porcentuales sobre un control del 94,5 %, y el cociente sería ≈18,5 %).
*   **`(ℓ_max, Q_ref)` salen de un algoritmo versionado** (`tools/calibrate_rain_loss.py`, especificado en DIP §4, paquete A) sobre las 26 noches con lluvia de la Figura 1 de Paaijmans. Se usa el mejor ajuste y un barrido con 5 pares de la región compatible.
*   **Sin regla de tres entre 16 h y 24 h.** Los experimentos duran 16 h (17:00 a 09:00) y CHIRPS da el total de las 24 h (00:00 a 24:00 UTC; Ghana está en UTC). `ℓ(R)` se evalúa **con el total diario como si fuera la lluvia de la noche del experimento**: no se multiplica `R` por 16/24 ni la pérdida por 24/16. Supone (`[EP]`): (1) la lluvia de día daña a las larvas igual que la nocturna; (2) el total diario es comparable a las `R_noche` de la Figura 1 (para una misma tormenta, `R_día ≥ R_noche`); (3) la pérdida depende de cuánto llueve, no del reloj. **No** supone riesgo constante por hora. Alternativas que se descartan, aparte de la adoptada (con `ℓ_max` 0,6, `Q_ref` 23,7 mm, valores ilustrativos, `R_día` = 12 mm): regla de tres sobre la lluvia (`R_eq = 8 mm`): 17,2 %; sobre la pérdida (`1 − (1 − q)^(24/16)`, con `q` la pérdida de una noche): 33,5 %; tal cual (la que se adopta): 23,8 %.
*   **Extrapolación:** `ℓ` se ajustó con recipientes de Ø 16 cm y se aplica a charcas de 0,02–100 m² (TP §11, fila 23). **Rango de validez:** el ajuste cubre 0,2–39,8 mm por noche; la corrida reporta cuántos días-charca tienen `R` > 40 mm (donde `ℓ_max` y la forma funcional mandan, no los datos).

### 7. Datos de entrada

*   **CHIRPS v3.0** sustituye a v2.0 como fuente de `R`. El loader lee `data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/` (0,05°, sin autenticación). Valores por defecto: sabor `rnl` (desde 1981; la serie de Mbita de 1999–2000 lo exige); formato, plantilla de URL y caché se fijan al listar el directorio real (paquete B). v2.0 se conserva detrás de un parámetro `version` para la comparación de TP §11 (fila 14). El ingest comprueba el tamaño de cada fichero descargado y reproyecta a 1 km. Límite: 0,05° ≈ 5,5 km, así que todas las celdas de un píxel comparten lluvia y `z`.
*   **Dynamic World → bloques de 100 m.** Dynamic World V1 da, por píxel de 10 m, una etiqueta (la clase de mayor probabilidad) y 9 probabilidades. El loader actual toma la etiqueta modal anual, la **muestrea cada 100 m** y calcula la fracción en el km² (error estándar ≈0,046 para una fracción de 0,3 con ≈100 muestras). Este plan cuenta **todos los píxeles de 10 m** de cada bloque de 100 m con una reducción en Earth Engine (`reduceResolution`; la rama `clases` la usó para celdas de 100 m, esta rama no la tiene y el paquete B la prueba). Salida: un artefacto nuevo `<aoi>_lc_class_fractions_100m.nc` con, por bloque, 9 recuentos `uint8` (0–100); los recuentos suman ≤ 100 (los píxeles de mar y sin dato se excluyen con la máscara de costa del ingest, que se aplica a los 9 planos). Los bloques son **estáticos por AOI y año** (Dynamic World es anual); con varios años se promedia. Los 4 planos de 1 km actuales (`lc_open_plus_water`, `lc_built`, `lc_wetland`, `lc_crop`) se mantienen en el env NC; en W3 el ingest los calcula agregando los recuentos de 100 m, de modo que hay una sola fuente de cobertura. Plan B si la cuota o el tiempo de Earth Engine a esa escala no alcanzan: muestreo cada 100 m con su error declarado.
*   **Contratos.** `contracts.env_nc` queda en "3.0" (el env NC no cambia). `contracts.habitat` pasa de "4.0" a "5.0": ahora describe el artefacto de 100 m y el registro de charcas. El lector del motor compara la versión del artefacto y falla con un mensaje claro si falta (sin él no se pueden generar charcas). `model_constants.yaml` sube de versión 3 a 4 con regla de rechazo de claves retiradas. `docs/concepts/contracts.yaml` no duplica versiones: las toma de `model_constants.yaml` (`version_from`) y solo se actualizan las listas de artefactos y variables.

### 8. Orden diario en el motor

Fuente única de verdad; las demás secciones la citan. Los pasos de adultos conservan el orden que ya tiene el motor para el ciclo gonotrófico, la búsqueda de huésped y la mortalidad adulta (este plan no lo cambia); la búsqueda de charca ocupa el lugar de la oviposición actual.

1.  Forzamiento del día (lluvia `R`, temperatura, salinidad de la celda).
2.  `z` por celda con el `R` de hoy, estado de agua de cada charca (`z ≥ ξ_j`) y racha seca. **El estado de agua de hoy se usa en todo lo que sigue.**
3.  Pérdida por lluvia (subcohortes en charcas **con agua** hoy y `R > 0`).
4.  Desecación (subcohortes en charcas **sin agua** hoy; el desarrollo se pausa).
5.  Mortalidades de huevo y pupa; supervivencia larval `p^Δφ·s_hat^Δφ`; desarrollo, promoción y fusión de cohortes.
6.  Emergencia: adultos en la posición de la charca.
7.  Adultos, en el orden existente del motor (ciclo gonotrófico, búsqueda de huésped, mortalidad adulta). La hembra grávida sin destino que está en fase de búsqueda de sitio busca y sortea (TP §4) y vuela; llega ese mismo día.
8.  **Llegadas:** para cada charca con llegadas hoy, `N = larvas vivas tras el paso 5 + Σ lotes de hoy` (con los huevos descontados como en TP §5); todos los lotes de hoy reciben el mismo `p`. Los lotes no cuentan como larvas hasta el día siguiente.
9.  Salidas.

### 9. Parámetros

| Clave | Valor | Tier | Estado |
|---|---|---|---|
| `pools.n0_per_km2` | 800 | `[P]` (+ fila `[EP]` 16) | nueva |
| `pools.area_ln_mu`, `area_ln_sigma`, `area_min_m2`, `area_max_m2` | 1,34 / 1,5 / 0,02 / 100 | `[A]` / `[EP]` | nuevas |
| `pools.area_xi_correlation` (`ρ_c`) | 0,9 | `[EP]` | nueva |
| `pools.block_degrees` | 0,0009 | `[EP]` | nueva |
| `pools.water_block_min_fraction` | 0,01 | `[EP]` | nueva |
| `oviposition.perception_radius_m` (`r_p`) | 70 | `[EP]` (techo `[P]`) | nueva |
| `oviposition.edge_weight` | 0,3 | `[EP]` | nueva |
| `oviposition.none_weight` (`W_0`) | 0,3 | `[EP]` | nueva (sustituye a `min_attraction`, que era un umbral sobre otra magnitud) |
| `larva.survival_s0` | 0,532 | `[A]` | nueva (sustituye a `larva_bh_s0` = 0,95 diario) |
| `larva.capacity_per_m2` (`κ`) | 1 605 | `[A]` | nueva (sustituye a `k_ref`) |
| `rain_loss.l_max`, `rain_loss.q_ref` | del algoritmo | `[A]` región, `[EP]` valor por defecto | nuevas (sustituyen a `wash_threshold_mm` y `wash_fraction_max`) |
| `rain_loss.stage_ratio` | L1 1; L2 0,76; L3 0,51; L4 0,27 | `[A]` (L1, L4), `[EP]` (L2, L3) | nueva |
| `rain_loss.egg_ratio`, `rain_loss.pupa_ratio` | 0 / 0 | `[EP]` | nuevas (sin datos; se barren con 0,27) |
| `pools.enabled` | `false` hasta W3, después `true` | — | nueva (opción de integración, se retira del camino viejo en W3) |
| `aquatic_stress.desicc_late_grace_days`, `desicc_late_daily` | 1 / 0,5 | `[EP]` | nuevas |
| `salinity_*`, `salinity_missing_psu` | se conservan (TP §5) | `[P]` | sin claves nuevas |
| `cohort.merge_tolerance` (`δ_fus`), `cohort.merge_lnp_tolerance` | 0,02 / 0,05 | `[EP]` | nuevas |
| `pluvial.rain_scale_mm` (`ρ`), `pluvial.dry_memory_days` (`τ`) | 2,5 / 5 | `[EP]` | conservadas; E24 recalibra `ρ`; `τ` se barre |
| `oviposition.timeout_days` | 7 | `[EP]` | conservada |
| `aquatic_stress.desicc_*`, `aquatic_stages.egg_daily_mort` (0,08), `pupa_daily_mort` (0,05) | existentes | `[EP]` | conservadas |
| `species.<fila>.daily_move_capacity_m` | 486–695 | `[P]` | conservada |

La tabla completa de migración de claves del YAML (conservar, mover, retirar) está en DIP §6.

### 10. Casos de uso de calibración y verificación

Los números E20–E26 quedan fijados con este plan (E23 queda sin uso, retirado; E20 existe en la rama `escalas` con otro contenido y no en la base, que llega a E19).

| Caso | Qué hace | Objetivo | Clase |
|---|---|---|---|
| E20 | Una charca de 0,096 m², lote que entra ya como L1 de 32 / 64 / 128 / 256 / 512 larvas (por eso `N` es el número de L1, sin descuento de huevos), sin lluvia ni desecación | Reproduce la curva ajustada 0,44 / 0,29 / 0,12 (a 32 / 128 / 512) con ±0,02; reporta la desviación respecto de 0,43 / 0,32 / 0,09 (≤ 0,035 por punto); 200 réplicas | calibración |
| E21 | Una charca con agua, 20 L1 o 20 L4 por noche, lluvia sorteada de las 26 noches de Paaijmans | Exceso medio 17,5 % L1 y 4,8 % L4 dentro de 1 error estándar; Spearman con la cantidad > 0; 200 réplicas | calibración |
| E22 | Una celda con `z` fijo | Fracción de charcas aleatorias con agua = `z` ± 0,02 con 10⁴ charcas | prueba unitaria |
| E24 | Una celda de Mbita Point (terreno abierto), marzo de 1999 a febrero de 2000, con lluvia real de CHIRPS v3.0; las charcas de Minakawa (`N_0·0,04 km²`, en media 32), con calentamiento previo de `z` | **Paso 1:** con `ρ_c = 0,9` y `τ = 5 d` fijos, ajusta `ρ` a la fracción del año con agua de las charcas formadas (≥ 1 día con agua) ≈0,17 (intervalo 0,11–0,22, ≈ ±2 errores estándar de 61,8 ± 10,5 d), reporta cuántas de las 32 se forman y el perfil con `τ` ∈ {2,5; 5; 10} d. **Paso 2 (opcional):** ajusta `ρ_c` a la correlación entre tamaño y días con agua | calibración |
| E25 | Una hembra grávida y charcas con la densidad de Minakawa | Fracción que pone en 7 días con `r_p` = 30 y 70 m, `W_0` = 0,1 / 0,3 / 1 y `exploration_range_m` = 50 / 100 / 200 m; se reporta, **sin umbral y fuera de toda puerta** | informe |
| E26 | Charcas con salinidad bajo y sobre el tope de la fila por defecto; charca seca con L3–L4 | **No regresión:** peso 0 sobre el tope; supervivencia con el factor actual bajo el tope; L3–L4 mueren según la desecación tardía (12,5 % tras 4 d secos) | prueba unitaria |

### 11. Registro de supuestos `[EP]`: cómo se explicará o resolverá cada uno

Un `[EP]` no se "mejora" sin dato. Cada uno lleva un plan: "barrido" es una corrida de sensibilidad con el parámetro variado y el resto fijo, que se reporta; "análisis previo" es un cálculo fuera del modelo, antes de la ola de motor. Criterio de promoción: si un barrido mueve la abundancia media de adultos en el AOI de prueba de Accra (días 60–179) más del 10 % frente a la corrida de referencia, el supuesto pasa a pregunta abierta con prioridad y se busca dato. **Solo hay barrido donde existe una clave de configuración;** donde no la hay, el supuesto es una limitación declarada.

| # | Supuesto `[EP]` | Por qué no tiene dato | Plan | Qué pasa si es falso |
|---|---|---|---|---|
| 1 | Lluvia de 24 h de CHIRPS tratada como la de la noche del experimento | Paaijmans solo mide noches de 16 h | **Análisis previo:** con precipitación horaria (IMERG) en Accra, fracción de la lluvia diaria entre 17:00 y 09:00 (IMERG, precipitación horaria de satélite); se reporta, sin parámetro nuevo | La pérdida por lluvia queda sobre o subestimada |
| 2 | Radio de percepción de 70 m y `edge_weight` 0,3 | Ningún estudio de la revisión mide el radio de detección de una charca por una grávida | **Barrido** `r_p` = 30 y 70 m (E25) | La conclusión sobre la búsqueda queda condicionada a `r_p` |
| 3 | `W_0` = 0,3 en la escala de `w/w_max` | Valor nuevo; sin dato | **Barrido** 0,1 / 0,3 / 1 (E25) | Más o menos hembras no ponen en 7 días |
| 4 | Un sorteo de elección por día y hembra | Decisión de ingeniería | **Limitación declarada** (sin clave de barrido) | Con sorteo por micro-paso `W_0` casi no importaría |
| 5 | Agua y humedal como una charca permanente por bloque de 100 m con `f ≥ 0,01`, área = fracción × `a_b`, `ξ = 0`, posición uniforme | Sin dato de dónde pone la hembra en un cuerpo grande | **Informe:** fracción de puestas en masas de agua frente al total por AOI | El sesgo hacia agua permanente o pluvial cambia |
| 6 | `r_L2` = 0,76, `r_L3` = 0,51 | Paaijmans mide solo L1 y L4 | **Barrido** `r_L2 = r_L3` = 1 y = 0,27 | La pérdida de L2–L3 queda entre los extremos |
| 7 | Huevos y pupas sin pérdida por lluvia | Sin medición en *Anopheles* | **Barrido** `rain_loss.egg_ratio` y `pupa_ratio` = 0,27 | Pérdida total subestimada |
| 8 | Valor por defecto de `(ℓ_max, Q_ref)` | El paper no identifica `ℓ_max` | Región por el algoritmo; **barrido** con 5 pares | Ver TP §6 |
| 9 | `s0` y `κ` transferidos de una maceta de 0,096 m² a charcas de 0,02–100 m²; la forma BH sobrestima el punto de 512 | Muriu mide en maceta; el ajuste de 2 parámetros a 3 puntos tiene SSE 0,0021 | E20 reproduce la curva ajustada y reporta la desviación. **Contraste:** prior de Gimnig (1 300 larvas/m², no publicado). **Barrido** `κ` ×0,5 y ×2 | La competencia es más o menos intensa |
| 10 | `p^φ` reparte la supervivencia de fase de forma uniforme en el desarrollo | Decisión de ingeniería | **Limitación declarada** (sin clave de barrido) | Cambia el número de larvas presentes y la `N` de los lotes siguientes |
| 11 | Los lotes de un mismo día comparten `N` y `p`; los lotes tempranos no ven a los posteriores | Consecuencia de usar `N` inicial | **Medida:** distribución de `N/K` en la llegada, reportada en E21 | Los lotes tempranos quedan sin penalizar |
| 12 | `δ_fus` = 0,02 y `|Δ ln p|` < 0,05 de fusión | Tolerancia de ingeniería para acotar memoria | **Prueba:** retraso máximo de emergencia ≤ `δ_fus` × duración de etapa. **Barrido** `δ_fus` = 0 / 0,02 / 0,1 y memoria | Retraso de emergencia o memoria excesiva |
| 13 | `ρ_c` = 0,9 fijo y `ε_j` normal independiente del área | Minakawa da Mantel 0,901 y r² 0,91, estadísticos distintos, en volumen, con 32 charcas | **E24 paso 2** si es posible; si no, un agente de búsqueda durante la ejecución deja la mejor cifra como `[EP]` citando estudios y la Premisa 4. **Barrido** 0,5 / 0,9 / 1 | Las charcas pequeñas duran más o menos de lo que dice el área |
| 14 | `ρ` y `τ` de `z` | Valores del motor calibrados con CHIRPS v2.0 | **Comparación** v2.0 y v3.0; **E24 paso 1** (`ρ`; `τ` como perfil). Con lluvia sintética `ρ` y `τ` actuales dan una fracción húmeda ≈3 veces la de Minakawa | `z` sesgado por el cambio de fuente |
| 15 | Mismo mapa área → umbral para abierto, cultivo y urbano | Sin evidencia de que difieran (Premisas 4c, 5c) | **Limitación declarada**; mejora futura si aparece estudio por tipo | Charcas de distinto tipo duran igual |
| 16 | `N_0` = 800 sitios/km², igual para todos los tipos | Un pueblo del lago Victoria, un año, terreno abierto desnudo | **Barrido** 400 / 800 / 1 600 | La abundancia absoluta queda fuera de rango |
| 17 | La capacidad por área regula la población | Estimación inicial: con 1 210 m² de agua por km² (= 800 sitios × 8,9 m² de media truncada × 0,17 de fracción húmeda) y 1 605 larvas/m², `K` total ≈1,9·10⁶ larvas/km² y la recluta máxima de la BH ≈10⁶ adultos/km² por generación, frente a ≈235 hembras/km² del "techo" del motor y ≈10⁴–3·10⁵/km² de Costantini; la BH solo equilibra con `N/K ≈ 83` | **Análisis de equilibrio** (`tools/equilibrium_check.py`, W0b) antes de W1; el resultado se registra en el plan y no detiene la ejecución | La abundancia depende del lado adulto y no es interpretable en valor absoluto |
| 18 | Lognormal de tamaños (`μ₀` = 1,34, `σ_A` = 1,5, límites 0,02–100 m²) | 435 visitas dominadas por pozos y estanques; `μ₀` probablemente sobreestimado para charcas de lluvia | **Barrido** `μ₀` = 0,34 y 1,34 | Con charcas más pequeñas, la competencia actúa más |
| 19 | `w_tipo` de `species.neutral.weights` | Fila neutra del YAML, sin dato de preferencia por tipo | **Barrido** con el peso de cultivo subido (Premisa 5d) | La distribución de puestas por tipo cambia |
| 20 | Agrupación de clases de Dynamic World (`open` = 2+5+7) y máscara de mar | Es la del motor; el mar costero comparte clase de agua | **Informe:** bloques costeros con agua y su fracción de mar | Charcas permanentes en el mar |
| 21 | Todo el lote a una sola charca | Odero 2019 y Herrera-Varela 2014 miden reparto | **Limitación declarada**; barrido futuro con reparto entre 2 charcas | Competencia entre hermanos sobrerrepresentada |
| 22 | Duración larval de 17,8 d a 25 °C frente a 5–9 d en Muriu | Curva térmica de Bayoh y Lindsay 2003 | **Revisión** de la curva y prueba de que `p` no cambia con la duración | Cambia la exposición a lluvia, desecación y salinidad |
| 23 | `ℓ` independiente del tamaño de la charca | Paaijmans usa recipientes de Ø 16 cm | **Limitación declarada**; barrido `ℓ_max` ×0,5 y ×2 (clave existente) | La pérdida en charcas grandes está sobreestimada |
| 24 | La pérdida por lluvia se combina de forma multiplicativa con la BH y la mortalidad de fondo | Decisión de ingeniería | **Verificación** en E21 de la pérdida total de la subcohorte | La pérdida total difiere de la del paper |
| 25 | `desicc_late_*` (1 d de gracia, 0,5/d) y desecación existente de huevos y L1–L2; L3–L4 más duras que L1–L2 | No hay estudio de L3–L4 frente a pupas en campo; Gimnig 2003 da ≈113 h para L4 (cota superior, resumen) | **Barrido** `grace` ∈ {0, 1, 3}, `daily` ∈ {0,3; 0,5; 0,8} y `late = early` | La memoria y la `N` de lotes posteriores cambian |
| 26 | La salinidad de la celda (SMAP, ≈40 km) vale para la charca | Solo informa en celdas costeras | Diferida: el diseño por especie va en `m7-3-multi-species.md`; aquí se conserva el comportamiento actual | La costa de Accra puede quedar mal representada |
| 27 | Posición uniforme dentro del bloque de 100 m | Los 100 m son la resolución de la fracción | **Limitación declarada** | La distancia entre charcas queda mal estimada |
| 28 | Exploración de la grávida sin charca (`n` pasos por noche, centro en la posición actual) | La cascada se definió para huésped | **Barrido** de `exploration_range_m` (E25) | E25 depende de la regla |

### 12. Decisión de diseño: sin humedad del suelo ni nivel freático

**Qué se descarta.** La humedad volumétrica del suelo de ERA5-Land (`swvl1`, `swvl2`), `S_sup`, `u`, `S_c`, `w`, el peso `λ_h`, la normalización por percentiles y cualquier representación del nivel freático, junto con su descarga, su canal en el env NC y los parámetros que implican.

**Por qué.**
1.  **No hay relación causal aplicable.** Las Premisas 5b y la literatura (Yamana y Eltahir 2013, Hardy 2013, McCann 2014) muestran correlación con la presencia y la duración de las charcas; ninguno da una fórmula de humedad de suelo a duración de charca, y Hardy 2013 dice que los agregados mensuales no explican la abundancia sin separar por tipo de agua.
2.  **La evidencia del nivel freático es de contextos concretos** (simulaciones y comparaciones entre aldeas con profundidades de ≈25 m frente a ≈2,5 m), y el proyecto no tiene dato de profundidad freática de Ghana.
3.  **No es identificable:** cinco parámetros para el objetivo único de E24.
4.  **Sus constantes no se transfieren** (`θ = 0,48` es de un modelo de Etiopía para 25 cm; normalizar por percentil fija la media de `u` en 0,5).
5.  **No resuelve el problema:** el suelo sube `z` y el 0,17 pide lo contrario.
6.  **Cuesta** un dato nuevo (≈9 km), un loader y un canal, y el tamaño explica la estabilidad con un parámetro anclado (`ρ_c`, con las cautelas de TP §11, fila 13).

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
*   **Cons**: ajustada a los tres puntos de Muriu da `K ≈ 9 900` larvas/m² (con 8 d de fase larval), unas 6 veces el `κ` de este plan (1 605), con el mismo SSE (0,0021) que la de fase completa. Depende de la duración larval: calibrada con 8 d y aplicada a 17,8 d da 0,18 / 0,10 / 0,04 en lugar de 0,43 / 0,32 / 0,09. La rama `escalas` aplicó `K = 1 603` con aplicación diaria, lo que sobrepenaliza la densidad.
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
*   **Cons**: sobre la lluvia (`R × 16/24`) da una pérdida de L1 de 17,2 %; sobre la pérdida (`1 − (1 − q)^(24/16)`), 33,5 %; tal cual, 23,8 % (valores ilustrativos). Ninguna tiene un dato que la sostenga, y la segunda supone riesgo constante por hora cuando la pérdida solo ocurre con lluvia.
*   **Descartada por el autor**: una regla de tres toma tres valores y aquí hay una serie temporal. Se evalúa la función ajustada con el total diario y el supuesto declarado (TP §11, fila 1).

### Alternativa L: duración por área sola (recesión por charca)

*   **Pros**: cada charca tiene su propio `τ_j = τ_ref·(A_j/A_ref)^β` y estado `z_j`; usa directamente la función potencia de Minakawa. Sin dato nuevo.
*   **Cons**: Minakawa mide volumen, no área, y el exponente habría que leerlo de una figura no digitalizada. Cada charca necesita un estado propio actualizado cada día (≈1,9·10⁶ flotantes) y se pierde la comparación barata `z_celda ≥ ξ_j`.
*   **Descartada por el autor**: el mismo vínculo área-duración con un umbral estático conserva la comparación por celda.

### Alternativa M: duración por humedad sola, con el área solo para la capacidad

*   **Pros**: conserva la premisa original de que la humedad indica cuánto dura una charca.
*   **Cons**: sigue habiendo dos sistemas desconectados (área y umbral `Beta` son sorteos independientes) y la estabilidad que Minakawa explica con el tamaño no se reproduce. Necesita ERA5-Land y cinco parámetros de duración frente a un objetivo.
*   **Descartada por el autor**: duplica la representación de la estabilidad sin conectarla.

### Alternativa N: fusión con humedad del suelo (`z = λ_h·u + (1 − λ_h)·z_rain`)

*   **Pros**: conserva `ρ_c` y añade el suelo, que la Premisa 5b señala como determinante.
*   **Cons**: las seis razones de TP §12.
*   **Descartada por el autor**: el suelo y el nivel freático quedan eliminados del plan, no aplazados.

### Alternativa O: mantener CHIRPS v2.0

*   **Pros**: `ρ` y `τ` están calibrados con esa fuente y el loader ya existe.
*   **Cons**: el README del diario de v3.0 dice que v2.0 se retira (último mes de operación: diciembre de 2026); la página de aterrizaje dice que continúa hasta 2026. v3.0 tiene más estaciones y una corrección de captura de pluviómetro.
*   **Descartada por el autor**: se lee CHIRPS v3.0 y se recalibra `ρ` en E24 (`τ` como perfil); v2.0 queda detrás de un parámetro para comparar.

### Alternativa P: desplazamiento del umbral `ξ_lo`

*   **Pros**: permitiría bajar la fracción de charcas con agua sin tocar `ρ` y `τ` (la fracción esperada pasaría a `(z − ξ_lo)/(1 − ξ_lo)`).
*   **Cons**: es un parámetro sin dato, sin observable propio, que E24 no puede identificar junto a `ρ` con un solo escalar; con lluvia sintética de Mbita haría falta con valores de 0,2–0,4.
*   **Descartada por el autor**: no se usa ni se calibra. Si E24 no alcanza el 0,17 con `ρ` en rango, el script falla, se reporta el residuo y se abre una pregunta al autor del plan.

### Alternativa Q: Ricker o log-logística para la competencia

*   **Pros**: la Ricker de fase completa (`s0·e^(−N/K)`, `s0 = 0,479`, `K = 3 236` larvas/m²) reproduce los tres puntos con 2 parámetros (0,432 / 0,317 / 0,092; SSE 0,00002) y equilibra con `N/K ≈ 4` en lugar de ≈83. La log-logística de 3 parámetros (`b = 1,66`) es exacta.
*   **Cons**: la Ricker sobrecompensa (los autores de Muriu hablan de infra-compensación), su `K` (3 236) duplica el `κ` de este plan (1 605) y cambia el vocabulario del motor (`α`, `K`). La log-logística ajusta 3 puntos con 3 parámetros sin validación.
*   **Descartada por el autor**: se mantiene Beverton-Holt con el ajuste declarado tal cual es (SSE 0,0021) y su tolerancia en E20.

### Alternativa R: elegir sin opción "ninguna" o dejar `w_tipo` y `W_0` sin normalizar

*   **Pros**: sin "ninguna", `W_0` desaparece; sin normalizar, no hay cambio de modelo.
*   **Cons**: sin "ninguna" se pierde el rechazo de charcas lejanas o poco preferidas. Sin normalizar, una charca abierta a 20 m pesa 0,28 frente a `W_0 = 0,3` y el cultivo casi nunca se elige, contra la Premisa 5d.
*   **Descartada por el autor**: se normaliza `w_tipo` a `w_max` y se define `W_0` en esa escala.

### Alternativa S: masas de agua como un punto por celda, o excluidas de la oviposición

*   **Pros**: el punto no necesita datos nuevos; excluirlas es simple.
*   **Cons**: con `r_p` = 70 m un punto cubre ≈1,5 % de una celda de 1 km² y su `K` enorme anula la competencia; excluirlas pierde la oviposición en cuerpos grandes.
*   **Descartada por el autor**: una charca permanente por bloque de 100 m con agua.

### Alternativa T: posición de las charcas uniforme en la celda de 1 km, o píxeles de 10 m

*   **Pros**: uniforme no necesita datos nuevos; los píxeles de 10 m dan la geometría más fiel.
*   **Cons**: uniforme contradice el motivo central del plan (una charca "urbana" puede caer en el campo); los píxeles de 10 m cuestan ≈2,4·10⁹ píxeles para Ghana (≈239 000 km² a 10 m).
*   **Descartada por el autor**: generación por bloques de 100 m con la fracción medida de cada clase.

### Alternativa U: congelación indefinida de larvas en charcas secas, o tope de días

*   **Pros**: la congelación es el comportamiento actual; el tope de días es una sola constante.
*   **Cons**: no hay evidencia de diapausa en larvas (Gimnig 2003: L4 ≈113 h como máximo estimado, cota superior y no media; no hay dato comparable de L1–L2). La congelación infla la memoria y la `N` de lotes posteriores; el tope es un umbral brusco.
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
*   **Cons**: dos charcas del mismo tamaño serían idénticas (Minakawa da estadísticos del orden de 0,9, no de 1; ver Open Questions).
*   **Descartada por el autor**: `ρ_c = 0,9` fijo `[EP]`, con calibración posterior opcional.

## Detailed Implementation Plan

Este plan no contiene código de producción; el pseudocódigo de referencia está en el Apéndice B. Notación de referencias: **TP §N** es la sección N del Technical Plan y **DIP §N** es la sección N de esta parte. **Las rutas son relativas a la raíz del repositorio**, salvo las que empiezan por `include/`, `src/` o `tests/` en las tablas de esta parte, que cuelgan de `mal-core/src/mal_core/abm/`. La lista de archivos sale de buscar en la base `5b2a4a2` los símbolos retirados (`k_ref`, `wash_*`, `oviposition_seeking`, `update_patch_id`, `PatchState`, `HabitatPatch`, `k_habitat`, `habitat_potential`, `habitat_patches`, `patch_id`, `larva_bh_*`, `activation_min_engine`, `candidate_min_engine`, `candidate_min_ingest`, `OVIPOSITION_SCALE_M`, `LARVA_BH_*`, `adult_patch_count`, `top_patches`) y de contrastarla con las revisiones de coherencia y de implementación hechas a este plan.

### 1. Modelo de ejecución en paralelo por varios agentes

**Vocabulario.** *Ola* (W0 a W4; W0b es el análisis de equilibrio). *Paquete* (A a G): un conjunto de archivos con un solo agente. `I` es el *integrador*: el agente que posee los archivos compartidos y ejecuta git. *Puerta*: la lista de comprobaciones que debe cumplirse antes de pasar a la ola siguiente. *El autor* es david-fm.

**Reglas.**
1.  **Una sola rama.** Todo el trabajo se hace en la rama del worktree actual, `sim/charcas-individuales`. No hay ramas ni worktrees por agente: los agentes trabajan en el mismo árbol con archivos disjuntos.
2.  **Contratos primero.** W0 congela interfaces, claves de configuración, el artefacto de 100 m y el esquema de escenarios (DIP §2) y deja el árbol compilando con archivos nuevos vacíos ya registrados.
3.  **Propiedad exclusiva por ola.** Cada archivo tiene un solo dueño en cada ola (DIP §1, tabla de propiedad). Un agente no edita archivos ajenos. Si necesita un cambio en uno, lo escribe en su informe como **petición de cambio de contrato** y `I` lo aplica en la ola siguiente.
4.  **Código nuevo en archivos nuevos.** En W1 los paquetes C, D y E solo crean archivos nuevos; los archivos existentes del camino viejo (banco de cohortes, `oviposition_seeking`, `mosquito_submodel`, coordinador, motor) no cambian hasta W2 (detrás de la opción `pools.enabled = false`) y W3 (retirada). Así la base sigue compilando y E00–E19 no cambian hasta W3.
5.  **Un solo agente ejecuta git.** Solo `I` hace `git add` y `git commit`, al cerrar cada ola, sobre la rama única. Los demás agentes no commitean (evita carreras sobre el índice). Ningún agente abre pull requests (`AGENTS.md`); el push lo hace el autor.
6.  **Compilación aislada.** Cada paquete del motor tiene su propia biblioteca estática (`mal_pool_geo`, `mal_pool_aquatic`, `mal_pool_female`) y cada agente compila en su propio directorio de build, `build/<paquete>`, solo con los objetivos de su paquete. Un archivo a medio escribir de otro paquete no rompe su build.
7.  **Puerta por paquete.** Un paquete termina cuando su biblioteca y sus pruebas compilan y pasan en `build/<paquete>` y entrega su informe: archivos creados y modificados, pruebas y resultado, peticiones de cambio de contrato, supuestos que tomó y lo que no pudo verificar.

**Olas.**

| Ola | Qué | Quién | Modo |
|---|---|---|---|
| W0 | Contratos, claves aditivas, archivos nuevos vacíos y registrados en CMake, fixtures, línea base de E00–E19 | `I` | serie |
| W0b | Análisis de equilibrio (`tools/equilibrium_check.py`) y registro de su resultado en Open Questions | `A` | serie, antes de W1 |
| W1 | Paquetes A–G | 7 agentes | **paralelo** |
| W2 | Integración detrás de `pools.enabled` (apagada): motor, hembra, salidas aditivas; casos E20–E26 | `I`, `E`, `F` | paralelo por dueño |
| W3 | Cambio a `pools.enabled = true`, retirada de lo viejo y migración de consumidores | `I`, `B`, `E`, `F`, `G` | paralelo por dueño y con orden interno |
| W4 | Barridos de TP §11, informes E24/E25, escala, búsquedas y cierre | `A`, `B`, `G`, `I` | paralelo |

```text
W0 ─► W0b ─► W1: A, B, C, D, E, F, G (paralelo, archivos disjuntos)
                  │
                  ▼
                 W2: I (motor) ‖ E (hembra) ‖ F (salidas)  ─► W3 ─► W4
```

**Paquetes de trabajo.**

| Paquete | Agente | Alcance | Depende de |
|---|---|---|---|
| A | Calibración e investigación | Scripts de ajuste, datos de calibración, espejo Python de las charcas, equilibrio, tareas de búsqueda | W0 (claves) |
| B | Datos | CHIRPS v3.0, bloques de 100 m de Dynamic World, ingest, descarga, wrapper, consumidores del GeoPackage | W0 (esquema del artefacto) |
| C | Motor: charcas | Registro, índice espacial, `PoolWorld`, lector del artefacto, `pools_dump` | W0 (interfaces) |
| D | Motor: acuático | Banco de cohortes por charca, competencia, pérdida por lluvia, desecación | W0 (interfaces y `FakePoolWorld`) |
| E | Motor: hembra | Búsqueda y elección de charca, vuelo comprometido, `explore_step` | W0 (interfaces y `FakePoolWorld`) |
| F | Escenarios y salidas | Escenarios E20–E26, harness, salidas, scorers | W0 (esquema de escenarios) |
| G | Documentación | Documentos de etapa, ODD, planes, SITEMAP | el plan |

El paquete A necesita a C solo para la prueba de paridad C++/Python, que es una puerta de W2 (no de W1).

**Propiedad de los archivos compartidos.**

| Archivo | W0 | W1 | W2 | W3 |
|---|---|---|---|---|
| `mal-core/config/model_constants.yaml`, `model_constants-CHANGELOG.md` | `I` | — | `I` (valores de A) | `I` |
| `include/mal_abm_fast/config.hpp`, `src/config.cc`, `src/config_dump.cpp` | `I` | — | — | `I` |
| `mal-core/src/mal_core/config_validation.py`, `habitat/config.py`, `habitat/constants.py` | `I` | — | — | `I` |
| `include/mal_abm_fast/wire.hpp`, `coordinator.hpp`, `src/coordinator.cpp`, `engine.hpp`, `src/engine.cpp`, `src/main.cpp`, `habitat_availability.hpp`, `climate.hpp`, `src/climate.cpp` | — | — | `I` | `I` |
| `include/mal_abm_fast/prng.hpp`, `src/prng.cpp` (añade `mix64`) | `I` | — | — | — |
| `src/CMakeLists.txt`, `tests/CMakeLists.txt` | `I` | — | `I` | `I` |
| `tests/golden/*`, `tests/fixtures/make_golden_fixtures.py`, `tests/fixtures/tiny_env.nc` | `I` | — | `I` | `I` |
| `docs/concepts/contracts.yaml` | `I` | — | — | `I` |
| `tools/check_no_constants.sh`, `tools/comment_audit_allowlist.txt` | — | — | — | `I` |
| `include/mal_abm_fast/mosquito_state.hpp`, `src/mosquito_state.cpp`, `mosquito_submodel.*`, `seeding.*`, `transmission.*`, `host_cascade.*` | — | `E` (solo `host_cascade.*`) | `E` | `E` |
| `include/mal_abm_fast/output_contract.*`, `viz.*`, `viz_tx.*`, `debug_parquet_writer.*`, `transmission_output.*` | — | — | `F` (aditivo) | `F` |

### 2. Ola 0: contratos y configuración aditiva (`I`)

**Contratos congelados.** W0 los escribe con esta forma exacta en `include/mal_abm_fast/pool_interfaces.hpp` (descripción de tipos; las firmas son las de esta tabla):

| Elemento | Definición |
|---|---|
| `enum class PoolType : uint8_t` | `Open = 0`, `Crop = 1`, `Urban = 2`, `Surface = 3`, `Wetland = 4`. Clave de peso en `species.neutral.weights`: `Open→open_pluvial`, `Crop→crop_pluvial`, `Urban→urban_persistent`, `Surface→surface_persistent`, `Wetland→wetland_persistent` |
| `struct Pool` | `uint32_t id; float x, y` (m locales); `float area_m2; float xi; PoolType type; uint32_t cell` (índice plano de la celda de 1 km, fila·ancho + columna) |
| `class IPoolWorld` | `const Pool& pool(uint32_t id)`; `size_t size()`; `bool is_wet(uint32_t id)`; `int dry_streak_days(uint32_t id)`; `float salinity_psu(uint32_t id)` (la de su celda); `void wet_pools_within(float x, float y, float r, std::vector<uint32_t>& out)` con `out` **ordenado por `id` ascendente** (orden determinista del sorteo) |
| `struct DayForcing` | `int day; size_t n_cells; const float* rain_mm; const float* temp_c; const float* salinity_psu` (arreglos por celda, mismo orden que el env NC) |
| `struct Lot` | `uint32_t pool_id; int day; float count; bool is_eggs`. Si `is_eggs`, el lote entra como huevos (su contribución a `N` es `count·(1 − egg_daily_mort)^d_huevo`); si no, entra como L1 y contribuye `count` (lo usa E20 y la siembra inicial) |
| `struct Emergence` | `uint32_t pool_id; uint32_t n` |
| `class IPoolBank` | `void add_lot(const Lot&)` (cola del día); `void advance_day(const IPoolWorld&, const DayForcing&, const PoolParams&)` (pasos 3 a 6 de TP §8, incluida la emergencia); `void resolve_arrivals(const IPoolWorld&, const PoolParams&)` (paso 8: calcula `N` y `p` por charca y crea las subcohortes); `std::vector<Emergence> collect_emergence()`; `uint64_t larvae_alive(uint32_t pool_id)` (L1–L4 vivas) |
| `struct PoolParams` | todas las claves de TP §9 que usan C, D y E (`s0`, `kappa`, `rain_loss.*`, `desicc_*`, `desicc_late_*`, `egg_daily_mort`, `pupa_daily_mort`, `merge_tolerance`, `merge_lnp_tolerance`) y un puntero a la fila `default_species` (para `salinity_suitability` y `salinity_hi_tol_ppt`) |
| `class FakePoolWorld` (`tests/fake_pool_world.hpp`) | implementación en memoria de `IPoolWorld` con charcas, estado de agua y rachas fijados a mano; la usan D y E en W1 |
| `struct PoolContext` | `IPoolWorld* world; IPoolBank* bank;` lo que el motor pasa a la hembra en W2 (nulo con `pools.enabled = false`) |

**Convenciones numéricas congeladas** (las usan C, A y las pruebas):
*   **Bloque y geometría.** `ix = floor(lon / 0,0009)`, `iy = floor(lat / 0,0009)` (la clave `pools.block_degrees`). **En el motor, los metros locales son los de la proyección del propio motor** (`aoi.hpp::lonlat_to_xy`: `geodesy.metres_per_deg_lat` y el coseno de la latitud del punto), para que charcas y mosquitos compartan exactamente los mismos metros; `GridGeometry` (en `pool_registry.hpp`) lo parametriza. Las constantes 111 320 / 110 574 con `cos(lat0)` quedan solo como valor por defecto de `pools_dump` y del espejo Python para la prueba de paridad, que compara el algoritmo de generación con la misma geometría en ambos lados (la diferencia entre las dos proyecciones, ≈0,1 %, es de 50–60 m en 60 km, comparable a `r_p`). Área del bloque `a_b = (0,0009·111,32·cos(lat_c))·(0,0009·110,574)` km², con `lat_c` la latitud del centro del bloque.
*   **Generador.** `mix64(seed, ix, iy, tipo, j)`: `st = seed`; para `v` en `(uint32_t)ix, (uint32_t)iy, tipo, j` en ese orden: `st ^= v; st = splitmix64(st)` (la función existente de `prng.hpp`: avanza el estado y **devuelve la salida mezclada, que pasa a ser el nuevo `st`**; quedarse solo con el estado avanzado, como decía la primera versión de este texto, da apenas 256 flujos distintos para 80 000 claves); el resultado es el estado `st`. Los uniformes salen de ese estado: `u_k = ((splitmix64(st) >> 11) + 0,5)/2⁵³` (abiertos en (0,1)).
*   **Qué sale de cada semilla.** El número de charcas `n` usa el índice reservado `j = 0xFFFFFFFF` y el método multiplicativo de Knuth (`L = e^(−λ)`, uniformes sucesivos hasta que el producto baja de `L`). La charca `j` (`0 … n−1`) usa `u₁ … u₄`: `x = (ix + u₁)·0,0009` en longitud, `y = (iy + u₂)·0,0009` en latitud (se proyectan a metros), `q = u₃`, `ε = Φ⁻¹(u₄)`. Las charcas permanentes (`Surface`, `Wetland`) usan `j = 0` con `u₁, u₂` para la posición y no usan `q` ni `ε`.
*   **`Φ` y `Φ⁻¹`.** `Φ(x) = 0,5·erfc(−x/√2)`; `Φ⁻¹` es el algoritmo racional de Acklam con un paso de refinamiento de Halley (error absoluto ≤ 10⁻¹²). El espejo Python usa `scipy.special.ndtri`.
*   **Orden de ids.** Las charcas se numeran por `(iy, ix, tipo, j)` ascendente; las permanentes de un bloque van tras las aleatorias de ese bloque.

**Esquema de escenarios congelado** (`tests/scenarios/*.json`, todo opcional salvo lo que cada caso usa): `pools: [{id, x, y, area_m2, xi, type}]` (charcas explícitas; el motor las carga con `PoolRegistry::from_explicit`, sin leer el artefacto), `z_fixed` (`z` constante por celda), `rain_series_mm` (lluvia diaria) o `rain_sample: {source: "paaijmans_nights", n}`, `salinity_psu`, `females: [{x, y, state}]`, `aquatic: [{pool_id, stage, instar, count}]` (se cargan como lotes con `is_eggs = false` para L1; las demás etapas entran como subcohortes con `ln p = 0`), `replicas`, `seeds`, `tolerances`.

**Valores provisionales de W0** (los reemplaza una petición de cambio de contrato en W2): `rain_loss.l_max = 0,6`, `rain_loss.q_ref = 23,7` (los ilustrativos de TP §6); `perception_radius_m = 70`; el resto, los de TP §9.

**Ítems de W0** (todos Modify salvo los marcados Create):
1.  `mal-core/config/model_constants.yaml`: sube `version` de 3 a 4; añade las claves nuevas de TP §9 (incluida `pools.enabled`, `false`) **sin retirar ninguna vieja**; `contracts.habitat` → "5.0". `contracts.cogs_state` no cambia en W0.
2.  `mal-core/config/model_constants-CHANGELOG.md`: entrada de la versión 4.
3.  `include/mal_abm_fast/config.hpp`, `src/config.cc`, `src/config_dump.cpp`: cargan y vuelcan las claves nuevas; rechazan `humidity.*`, `soil.*`, `lambda_h`, `s_c`, `s_w`.
4.  `mal-core/src/mal_core/config_validation.py`: esquema y rangos de las claves nuevas (`ρ_c` en [0, 1], `A_min < A_max`, `perception_radius_m > 0`, `edge_weight` y `none_weight` en (0, 1], `merge_*` > 0, `desicc_late_*` ≥ 0, `water_block_min_fraction` en (0, 1]) y lista de claves prohibidas; `habitat/config.py` y `habitat/constants.py`: espejo de Python.
5.  `include/mal_abm_fast/pool_interfaces.hpp`, `fake_pool_world.hpp` (en `tests/`) (Create): los contratos de arriba.
6.  **Archivos nuevos vacíos y registrados** (Create), cada uno con un esqueleto que compila y, para las pruebas, un `TEST` de GoogleTest trivial:
    *   Paquete C: `include/mal_abm_fast/pool_registry.hpp`, `pool_search_index.hpp`, `pool_world.hpp`, `pool_artifact_reader.hpp`; `src/pool_registry.cpp`, `pool_search_index.cpp`, `pool_world.cpp`, `pool_artifact_reader.cpp`, `pools_dump.cpp` (ejecutable); biblioteca `mal_pool_geo`; `tests/test_pool_registry.cpp`, `test_pool_search_index.cpp`, `test_pool_world.cpp`, `test_pool_artifact_reader.cpp`.
    *   Paquete D: `include/mal_abm_fast/pool_cohort_bank.hpp`, `pool_aquatic.hpp`; `src/pool_cohort_bank.cpp`, `pool_aquatic.cpp`; biblioteca `mal_pool_aquatic`; `tests/test_competition.cpp`, `test_rain_loss.cpp`, `test_cohort_merge.cpp`, `test_desiccation.cpp`.
    *   Paquete E: `include/mal_abm_fast/pool_oviposition.hpp`, `exploration.hpp`; `src/pool_oviposition.cpp`, `exploration.cpp`; biblioteca `mal_pool_female`; `tests/test_gravid_search.cpp`, `test_exploration.cpp`.
    *   `include/mal_abm_fast/prng.hpp`, `src/prng.cpp`: añaden `mix64` y el conversor a uniforme abierto; `tests/test_prng.cpp`: su prueba.
    *   `src/CMakeLists.txt` y `tests/CMakeLists.txt`: registran todo lo anterior (las pruebas con un objetivo por ejecutable, como las existentes) y un objetivo `pool_all` que construye las tres bibliotecas y sus pruebas.
7.  `tests/fixtures/make_pool_fixtures.py` (Create): genera `tiny_lc_class_fractions_100m.nc` (un bloque con recuentos conocidos) y escenarios mínimos con charcas; es el fixture de C, E y F.
8.  `tests/golden/base_E00_E19/` (Create): salidas de E00–E19 del motor **sin cambios** en W0; es la línea base de la puerta de W2.
9.  `docs/concepts/contracts.yaml`: artefacto de 100 m y lista de variables; las versiones salen de `model_constants.yaml` por `version_from`.
10. Pruebas de configuración (Modify): `mal-core/tests/test_config_loader.py`, `mal-core/tests/test_config_validation.py`, `tests/test_config.cpp`, `tests/test_config_engine_golden.cpp` (cargan las claves nuevas, rechazan las prohibidas; el golden de configuración se regenera).

**Puerta de W0:** build completo y `ctest` en verde con todas las claves viejas presentes y los archivos nuevos vacíos registrados; las pruebas de configuración nuevas pasan; `base_E00_E19` generada.

### 3. Ola 0b: equilibrio (`A`)

`tools/equilibrium_check.py` (Create; paquete A). Entradas: `N_0`, la distribución de áreas, la fracción húmeda 0,17 (el objetivo de E24; no necesita el resultado de la calibración), la BH de TP §5, huevos por lote (`gonotrophic.egg_batch_mean`), ciclo gonotrófico, mortalidad adulta (`adults.daily_mort_basal`) y la fracción de hembras que ponen. Salida: reproducción neta por hembra a densidad baja, `N/K` de equilibrio y la abundancia de equilibrio `A*` por km². **Regla de decisión:** si `A*` ≤ 3·10⁵/km² (extremo alto de Costantini) la capacidad regula dentro de un rango plausible y la abundancia absoluta es interpretable; si `A*` es mayor, el lado adulto regula y la abundancia absoluta no es interpretable (TP §11, fila 17). **En ambos casos W1 empieza**: la competencia por charca es un objetivo del plan (G3) independiente de que regule. El resultado y la rama elegida se escriben en Open Questions antes de W1.

### 4. Ola 1: paquetes en paralelo

**Paquete A. Calibración e investigación** (`tools/`, `mal-core/config/calibration/`, `mal-core/src/mal_core/habitat/pools.py`, pruebas):

*   `tools/calibrate_competition.py` (Create). Entrada: `muriu2013_density_survival.csv` (`density_per_pot`, `survival`, `pot_area_m2`, `source`). Mínimos cuadrados (`scipy.optimize.least_squares`) con `p = s0·K/(K+N)`; puntos de partida y semilla fijos y registrados en la salida. Salida: `s0`, `K` por maceta y por m², residuos y SSE. **Criterio:** reproduce `s0 = 0,532` (±0,005) y `K = 1 605` larvas/m² (±20) con SSE ≤ 0,003; los valores ajustados de supervivencia (0,44 / 0,29 / 0,12 a 32 / 128 / 512) son lo que E20 debe reproducir; los residuos (ajustado − observado: +0,01, −0,03, +0,03) se imprimen.
*   `tools/calibrate_rain_loss.py` (Create). Priors `ℓ_max ~ U(0,05; 1)`, `Q_ref ~ log-uniforme(1; 100) mm`. Para cada muestra simula las 26 noches con lluvia con 8 recipientes de 20 larvas por noche y probabilidad de pérdida `p_seca + ℓ(R_i)·r_etapa` (`p_seca` = 5,5 % L1 y 4,2 % L4: el objetivo es el **exceso**; se suma a la pérdida de fondo). Estadísticos: exceso medio L1 y L4 y Spearman con `R`. Distancia: `|media_L1 − 17,5|/EE₁ + |media_L4 − 4,8|/EE₄` con `EE₁ = 1,2` y `EE₄ = 0,5` puntos porcentuales, errores estándar leídos de las barras de la Figura 2 de Paaijmans `[EP]`. Aceptación: **cada término ≤ 1** (es decir, cada media dentro de 1 error estándar, el mismo criterio de E21); 2·10⁵ simulaciones; semilla fija. El mejor ajuste es la muestra de menor distancia; los 5 pares del barrido se eligen por cuantiles de `ℓ_max` (10, 30, 50, 70, 90 %) dentro de la región aceptada. Datos: `paaijmans2007_fig1_nightly_rain.csv` (`doy`, `rain_mm`, `digitization_sd_mm`), leído del PDF con extracción de objetos vectoriales de las barras (`pdfplumber` o equivalente; si el PDF es una imagen se digitaliza con un script de detección de barras sobre la imagen renderizada); una prueba comprueba rango 0,2–39,8 mm y 26 noches.
*   `tools/calibrate_persistence.py` (Create). Usa `habitat/pools.py`. Escenario: las 32 charcas de Minakawa (`N_0·0,04 km²`, en media) con áreas de la lognormal; un año de la serie de Mbita (`mal-core/config/calibration/mbita_chirps3_1999-03_2000-02.csv`, generado una vez con el loader de CHIRPS v3.0; mientras el loader no esté, con v2.0, marcado en la cabecera del CSV con `source: chirps_v2`, y se rehace). Calentamiento: se arranca `z` en `cold_start_z` y se simulan los 60 días anteriores a marzo de 1999 con la serie `rnl` (disponible desde 1981). "Charca formada" = al menos un día con agua. **Paso 1:** con `ρ_c = 0,9` y **`τ = 5 d` fijos**, ajusta solo `ρ` ∈ [1; 200] mm a la fracción del año con agua de las charcas formadas (0,169; intervalo 0,11–0,22, que son ≈ ±2 errores estándar de 61,8 ± 10,5 d) por bisección (la fracción decrece con `ρ`). Reporta: `ρ` ajustado, el número de charcas formadas de las 32 (frente a 32), el perfil con `τ` ∈ {2,5; 5; 10} d (cada `τ` con su `ρ` reajustado) y las ocasiones de 6 d seguidos (8,0 ± 1,7, solo reportado). **Paso 2 (opcional):** ajusta `ρ_c` a la correlación de rangos entre área y días con agua de Minakawa (≈0,90–0,95 como orden de magnitud `[EP]`); si no es comparable, se activa la tarea de búsqueda de `ρ_c` (DIP §8). Si el paso 1 no entra en el intervalo, el script sale con error y el resultado se abre como pregunta al autor del plan (el desplazamiento de `ξ`, Alternativa P, es la salida conocida).
*   `mal-core/src/mal_core/habitat/pools.py` (Create): espejo de Python del registro (área, `ξ`, estado de agua) con las convenciones de DIP §2 para los scripts y para E22/E24. Pruebas con vectores conocidos: `splitmix64` contra vectores de referencia publicados; `Φ⁻¹` contra `ndtri`; las charcas de un bloque de prueba contra una tabla de referencia calculada a mano en el fixture. La **paridad con C++** (10⁴ charcas contra la salida de `pools_dump`: `id`, `tipo` iguales; `x`, `y`, `área`, `ξ` con diferencia relativa ≤ 10⁻⁶) es una puerta de W2.
*   `mal-core/config/calibration/` (Create): `paaijmans2007_fig1_nightly_rain.csv`, `muriu2013_density_survival.csv`, `minakawa2005_table1.yaml` (Tablas 1 y 2) y las salidas (`rain_loss_region.json`, `persistence_region.json`, `equilibrium_table.csv`). Las referencias de Muriu 2013 y de Gimnig 2002 (R en References) se abren y se confirman en este paquete.
*   Pruebas (Create): `mal-core/tests/test_calibrate_competition.py`, `test_calibrate_rain_loss.py`, `test_calibrate_persistence.py`, `test_pools_mirror.py`, `test_equilibrium_check.py` (reproducen sus salidas con semilla fija: las salidas guardadas en `mal-core/config/calibration/`, comparación exacta de las cifras redondeadas a 4 decimales).

**Paquete B. Datos** (`mal-commonlib/`, `mal-core/src/mal_core/{ingest,download,prediction}/`, scripts, `mal-data-explorer/`, `mal-core/src/mal_core/abm/wrapper.py`):

*   `mal-commonlib/src/mal_commonlib/data/loaders/chirps.py` y `mal-commonlib/tests/test_chirps.py` (Modify): origen v3.0 con parámetro `version` (v2.0 conservada); sabor `rnl` por defecto; plantilla de URL, formato y caché fijados al listar el directorio real (`data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/`) antes de escribir el patrón; comprobación de tamaño; mm/día.
*   `mal-commonlib/src/mal_commonlib/data/loaders/dynamic_world.py` y `mal-commonlib/tests/test_dynamic_world.py` (Modify): recuentos por clase en bloques de 100 m sobre la retícula geográfica fija con `reduceResolution` desde 10 m (contrato del artefacto en TP §7 y DIP §2: máscara de costa aplicada a los 9 planos, píxeles sin dato fuera, recuentos ≤ 100, **un bloque completamente cubierto suma exactamente 100**). El bloque parcialmente en el mar usa `f = recuento/100` y el área `a_b` completa (los píxeles de mar no generan charcas, así que la densidad de sitios de ese bloque baja en proporción). La prueba de `reduceResolution` se hace en este paquete (la rama `clases` la usó; esta rama no la tiene). Plan B documentado: muestreo cada 100 m.
*   `mal-core/src/mal_core/ingest/daily_nc.py` (Modify): escribe el artefacto de 100 m (contrato `habitat` 5.0); el env NC (`env_nc` "3.0") y sus planos de 1 km no cambian en W1. `mal-core/src/mal_core/ingest/env.py` (Modify): deja de escribir `habitat_patches.gpkg` y su manifiesto y de usar `candidate_min_ingest` en W3; en W3 también calcula los 4 planos `lc_*` de 1 km agregando los recuentos de 100 m (una sola fuente de cobertura).
*   `mal-core/src/mal_core/download/catalog.py`, `registry.py`, `manifest.py` (Modify): CHIRPS v3.0 y el artefacto de 100 m obligatorios; el GeoPackage deja de serlo en W3. `mal-core/src/mal_core/abm/wrapper.py` (Modify): pasa la ruta del artefacto y valida que existe y su versión.
*   Consumidores del GeoPackage (Modify): `mal-core/src/mal_core/prediction/aoi_resolver.py` (`glob("*habitat*.gpkg")`), `mal-core/src/mal_core/cli.py`, `mal-execution/scripts/make_synthetic_aoi.py`, `mal-execution/scripts/cesga-run/prepare_data.sh`, `mal-execution/scripts/hetzner-run/lib/jobs.sh`, `mal-execution/scripts/visualize_abm_inputs.py`, `mal-core/src/mal_core/abm/scripts/visualize_inputs.py`, `mal-core/tests/_habitat_fixtures.py`, `mal-core/src/mal_core/abm/tests/test_abm_runner.py` y `mal-data-explorer/13_m12_water_viz.py` (lee `ghana_habitat_patches.gpkg`): dejan de depender del GeoPackage de parches; el explorador queda dentro de la guarda de referencias retiradas de W3. En W3 `B` migra además `ingest/env.py`, `ingest/daily_nc.py`, `make_synthetic_aoi.py` y `test_m12_integration.py` para que no importen `potential.py` ni `capacity.py`.
*   Pruebas: `mal-core/tests/test_catalog.py`, `test_manifest.py`, `test_abm_catalog_aoi.py`, `test_spec_retirement_ingest.py`, `test_m12_integration.py` (Modify) y `test_dominant_class_layer.py` (Create: los recuentos suman ≤ 100, un bloque cubierto suma 100 y el mar no genera agua).

**Paquete C. Motor: charcas** (`include/mal_abm_fast/pool_{registry,search_index,world,artifact_reader}.hpp`, `src/pool_*.cpp`, `src/pools_dump.cpp`, pruebas), solo archivos nuevos:

*   `pool_registry.hpp/.cpp` (Create; se reutiliza de la rama `escalas` la estructura en arreglos planos y el muestreo de Poisson, y se reescribe lo demás): sin `depth_max`, sin balance en mm, sin binomial negativa, sin clase dominante. Implementa las convenciones de DIP §2: `ξ`, área lognormal truncada, generación por bloque de 100 m, charcas permanentes de agua y humedal, `PoolRegistry::from_explicit` para escenarios, `Φ` y `Φ⁻¹`. Sustituye al `SplitMix64` local y al `splitmix64_mix` de `escalas` por el `mix64` de `prng.hpp`.
*   `pool_search_index.hpp/.cpp` (Create; se reutiliza el índice CSR de `escalas`): rejilla con bins de tamaño `r_p` construida **una vez**; consulta por 3×3 bins con distancia exacta; sin filtro de agua (se aplica en `PoolWorld`).
*   `pool_world.hpp/.cpp` (Create): implementa `IPoolWorld`; `begin_day(const float* z_per_cell)` actualiza el estado de agua y la **racha seca de todas las charcas** (`uint16`, ≈ 4 MB).
*   `pool_artifact_reader.hpp/.cpp` (Create): lee el artefacto de 100 m, valida versión, atributos y recuentos ≤ 100 y falla con mensaje claro si falta (sin él no se pueden generar charcas); `env_reader.*` no cambia.
*   `src/pools_dump.cpp` (Create): ejecutable que escribe `id, tipo, x, y, área, ξ` de las primeras `N` charcas de un AOI de prueba (para la paridad con Python).
*   Pruebas: ver la lista de pruebas (DIP §7).

**Paquete D. Motor: acuático** (`include/mal_abm_fast/pool_cohort_bank.hpp`, `pool_aquatic.hpp`, `src/pool_cohort_bank.cpp`, `pool_aquatic.cpp`, pruebas), solo archivos nuevos:

*   `pool_cohort_bank.hpp/.cpp` (Create; implementa `IPoolBank`): subcohortes con clave `(pool_id, día de llegada, etapa, instar)` y campos `count`, `development`, `ln_p`, `φ`; `p = s0·K/(K+N)` con `N` compartido por charca y día; supervivencia diaria `p^Δφ · s_hat^Δφ · (1 − ℓ(R)·r_etapa)`; fusión con `merge_tolerance` y `merge_lnp_tolerance`; RNG de `derive_substream_seed`. El `aquatic_cohort_bank.*` actual no se toca.
*   `pool_aquatic.hpp/.cpp` (Create): `rain_loss(R, instar)` con el exceso `ℓ_max·(1 − e^(−R/Q_ref))·stage_ratio`; desecación por charca (constantes de huevos y L1–L2 y `desicc_late_*` para L3–L4 y pupas); `survival_to_pupa(...)`. `aquatic_stress.hpp` actual no se toca.
*   Pruebas: ver DIP §7. Usan `FakePoolWorld`.

**Paquete E. Motor: hembra** (`include/mal_abm_fast/pool_oviposition.hpp`, `exploration.hpp`, `host_cascade.*`, `src/…`, pruebas):

*   `pool_oviposition.hpp/.cpp` (Create): búsqueda diaria de la grávida (TP §4): consulta `IPoolWorld::wet_pools_within(x, y, r_p)`, pesos `W_j` con la clave de peso por tipo de DIP §2, `W_0`, sorteo con "ninguna", `target_pool_id`, lote `Lot` a `IPoolBank::add_lot` el mismo día, abandono a los 7 días (`oviposition.timeout_days`). Constantes por clave (`daily_move_capacity_m`, `exploration_step_m`), sin literales. La función no consulta el estado de agua después de elegir.
*   `exploration.hpp/.cpp` (Create) y `host_cascade.hpp/.cpp` (Modify): se extrae `explore_step` (hoy `explore_step(Flight&, bool)` atada a `Flight`, `t_left` y `band_radius`, en `host_cascade.cpp:81`) como función pura `explore_step(pos, rumbo, paso, rng) → (pos', rumbo')`; la cascada de huésped la sigue usando sin cambios de comportamiento (la red de seguridad son las pruebas de la cascada y E01–E19).
*   Pruebas: ver DIP §7. Usan `FakePoolWorld`. En W2, `E` integra su paquete en `mosquito_state.*` (campo `target_pool_id`, con las tres operaciones del SoA: `push_back`, `std::swap` en la compactación y `resize`), `mosquito_submodel.*` (rama nueva detrás del `PoolContext`; emergencia en la posición de la charca), `seeding.*` (siembra inicial en charcas) y `transmission.*`; en W3 retira `update_patch_id` y los campos `patch_id`, `days_since_active`, `last_patch_update_row`, `last_patch_update_col`.

**Paquete F. Escenarios y salidas** (`tests/scenarios/`, `mal-core/src/mal_core/scoring/`, `mal-core/src/mal_core/habitat/` por nombre, salidas C++ en W2):

*   Escenarios (Create/Modify): `tests/scenarios/E20.json` a `E26.json`, sin E23 (duración, réplicas, semillas y tolerancias dentro del JSON, según el esquema de DIP §2); `E07.json` (Modify: criadero a una distancia dentro de 70 m y **aserción nueva** de emergencia en la posición de la charca; la actual solo comprueba `0 < emerged <= seeded`); `catalog.yaml`, `harness.py` (esquema con `pools` y `aquatic[]`; compatible con E00–E19 mientras `pools.enabled = false`), `test_scenarios.py`, `mal-core/tests/test_scenario_manifest.py` (Modify, verificar).
*   Salidas en W2 (aditivas): `viz.cpp`/`viz_tx.cpp` dibujan el punto de oviposición por charca; el JSON acuático añade `top_pools`; `debug_parquet_writer` añade `pool_id`. Pruebas: `tests/test_viz_tx.cpp`, `test_transmission_output.cpp`.
*   **Una sola banda** en W3 (cambio ya previsto por el YAML actual para el Paso 11): `wire.hpp` y `output_contract.*` pasan a un COG de una banda, `adult_cell_count`; `contracts.cogs_state` pasa de "4.0" a "5.0". Se retiran `adult_patch_count` y `top_patches`. Consumidores que migran en el mismo cambio: `mal-core/src/mal_core/prediction/predictor.py` (`predicted_adult_patch_count`), `mal-core/tests/test_spec_retirement_abm.py:58`, `test_spec_retirement_prediction.py:177`, `d15_persistence.py` (lee `top_cells`) y `src/main.cpp:388`; los documentos `docs/concepts/prediction/questions.md` y `docs/concepts/training/questions.md` los actualiza `G`. El reentrenamiento del surrogate sigue fuera de este plan.
*   Scorers (Modify, en W3 sobre el modo de charcas): `d19_pool_persistence.py` (fracción de charcas con agua frente a `z`: celda con `z` fijo 0,5 da 0,5 ± 0,05), `d20_washout_response.py` (se reescribe: `ℓ(0) = 0`, monótona y saturante; su media sobre las 26 noches reproduce 17,5 % y 4,8 % dentro de 1 error estándar; casos `R` = 0, 10 y 40 mm), `d15_persistence.py`. `d1_habitat_occupancy.py` no lee el potencial y no cambia. Pruebas: `mal-core/tests/test_scoring_pools.py`, `test_habitat_python_contract.py`.
*   `mal-core/src/mal_core/habitat/` (Modify en W3, **por nombre**: `aquatic_stress.py`, `availability.py`, `README.md`, `__init__.py`; no incluye `pools.py`, que es de A): `aquatic_stress.py` pasa a contener `rain_loss`; `availability.py` conserva la recursión de `z`. `potential.py` y `capacity.py` se borran **al final de W3**, cuando `I` comprueba con una búsqueda que ningún importador queda; los consumidores los migra cada dueño: `B` (`ingest/env.py`, `ingest/daily_nc.py`, `make_synthetic_aoi.py`, `test_m12_integration.py`), `F` (`d19_pool_persistence.py`, `test_scoring_pools.py`, `test_habitat_python_contract.py`), `G` (`tools/gen_concepts_values.py`) e `I` (`tools/check_no_constants.sh`).

**Paquete G. Documentación** (`docs/`, `tools/gen_concepts_values.py`, READMEs):

*   `docs/concepts/abm/odd-2010-malariasentinel.tex` (Modify), en partes: hábitat (la primera frase dice "humedad significa solo `z`"), fase acuática (competencia por lote, pérdida por lluvia, desecación), oviposición (percepción de 70 m, vuelo comprometido), tabla de parámetros, sección de incoherencias (se resuelven las de `k_ref` y del umbral de 40 mm), y la decisión de TP §12 con sus seis razones.
*   `docs/concepts/ingest/ingest.tex`, `ingest/questions.md`, `download/download.tex`, `download/questions.md` (si existe) (Modify): CHIRPS v3.0, bloques de 100 m, retirada del GeoPackage. `docs/concepts/scoring/scoring.tex`, `scoring/questions.md` (Modify): scorers `d15`, `d19`, `d20`. `docs/concepts/prediction/questions.md` y `docs/concepts/training/questions.md` (Modify, en W3): nombres de banda. `docs/concepts/abm/questions.md` (Create): el conjunto de preguntas de la etapa `abm`, que hoy no existe (las otras etapas lo tienen).
*   `tools/gen_concepts_values.py` (Modify en W3; hoy extrae `K_REF_DIAG_PER_KM2` de `capacity.py`) y `docs/concepts/generated/*.tex` (Regenerate al final de W3, tras la migración de F); recompilar `abm.pdf`, `ingest.pdf`, `scoring.pdf`, `download.pdf`.
*   Planes (Modify, al final de W4): `docs/plans/in-process/individualization-and-movement.md` (marca como sustituidos los Pasos 7, 9 y 11 y la §9), `criaderos-subcelda-10m.md` (sustituido por este plan), `odd-fixes/01-habitat-and-environment.md`, `02-aquatic-phase.md`, `05-parameters-and-calibration.md`, `07-engine-hygiene.md`, `README.md`, `urgent-fixes.md` (citan `k_ref` y `oviposition.scale_m`) y `spec-retirement-ledger.md` (cita `habitat_patches`, `candidate_min` y `habitat_potential`); `docs/designs/SITEMAP.md`; `mal-core/src/mal_core/abm/README.md` (`mal-core/README.md` no contiene referencias y no cambia). `design_draft.md` y `concepts_brief.md` de la raíz son histórico y quedan fuera de la guarda.

### 5. Ola 2: integración detrás de `pools.enabled`

*   **`I`:** `include/mal_abm_fast/wire.hpp`, `coordinator.hpp`, `src/coordinator.cpp`, `engine.hpp`, `src/engine.cpp`, `src/main.cpp`, `habitat_availability.hpp`, `climate.*` (Modify): con `pools.enabled = true` el motor lee el artefacto, crea el `PoolRegistry`, el `PoolWorld` y el `IPoolBank`, ejecuta el orden de TP §8 y pasa un `PoolContext` a la hembra; con la opción apagada, el camino viejo es idéntico. Aplica las peticiones de cambio de contrato (valores `rain_loss.*` de A). `src/CMakeLists.txt` y `tests/CMakeLists.txt` enlazan las tres bibliotecas al motor. `tests/test_engine.cpp`, `test_coordinator.cpp`, `test_smoke.cpp`, `test_climate.cpp` (Modify): se adaptan a la opción. Goldens del modo de charcas nuevos en `tests/golden/` (Create).
*   **`E`:** `mosquito_state.*`, `mosquito_submodel.*`, `seeding.*`, `transmission.*` (Modify, ver paquete E) y sus pruebas (`tests/test_mosquito_submodel.cpp` con la prueba del SoA, `test_gonotrophic.cpp`, `test_host_cascade.cpp`, `test_seeding.cpp`, `test_scenario_seeding.cpp`, `test_transmission.cpp`, `test_transmission_chain.cpp`).
*   **`F`:** salidas aditivas (ver paquete F).
*   **Puerta de W2:** con `pools.enabled = false`, E00–E19 idénticas bit a bit a `tests/golden/base_E00_E19/` y a los goldens de la base (los goldens de configuración regenerados en W0 no entran en esta comparación); con la opción encendida pasan E20, E21, E22 y E26; la paridad C++/Python de 10⁴ charcas pasa; dos corridas con la misma semilla dan salidas idénticas byte a byte. E24 y E25 **no** son parte de la puerta.

### 6. Ola 3: retirada y migración

*   **`I` (C++):** `include/mal_abm_fast/habitat_engine.hpp`, `src/habitat_engine.cpp`, `tests/test_habitat_engine.cpp`, `include/mal_abm_fast/oviposition_seeking.hpp`, `src/oviposition_seeking.cpp`, `include/mal_abm_fast/aquatic_cohort_bank.hpp`, `src/aquatic_cohort_bank.cpp`, `aquatic_stress.hpp` en lo que sea del camino viejo (Delete o Modify según queden consumidores); quitar de `wire.hpp` `PatchState`, `HabitatPatch`, `k_habitat`, `OVIPOSITION_SCALE_M()`, `LARVA_BH_S0()` y `LARVA_BH_ALPHA()`; en `src/main.cpp`, retirar el valor por defecto de la CLI que lee `LARVA_BH_ALPHA()` (`main.cpp:434,638`) y la documentación de banda de `main.cpp:388`; limpiar GDAL y GeoPackage de `src/CMakeLists.txt`; cambiar el valor por defecto a `pools.enabled = true`; regenerar `tiny_env.nc` (sin GeoPackage), los goldens (`state_seed42_day5.json`, `state_seed42_day5_aquatic.json`) y `golden/README.md`; reescribir `tests/test_lifecycle.cpp` y `tests/test_pool_water.cpp`; retirar las claves viejas del YAML, de `config.*`, de `config_validation.py` y de `habitat/config.py`/`constants.py` según la tabla de migración. `tools/check_no_constants.sh`, `tools/comment_audit_allowlist.txt` (Modify).
*   **`E`:** retira `update_patch_id` y los campos `patch_id`, `days_since_active`, `last_patch_update_*`. **`B`:** ver paquete B. **`F`:** una banda, scorers, `habitat/` por nombre y, al final, el borrado de `potential.py` y `capacity.py`. **`G`:** documentos de nombres de banda, `gen_concepts_values.py`, regeneración de `docs/concepts/generated/` y de `docs/reference/` (HTML de Doxygen y pdoc).
*   **Puerta de W3:** build completo, `ctest` y `pytest` en verde, y la guarda de referencias retiradas: ninguna aparición de `k_ref`, `wash_threshold_mm`, `wash_fraction_max`, `oviposition.scale_m`, `habitat_potential`, `PatchState`, `HabitatPatch`, `patch_id`, `k_habitat`, `habitat_patches`, `larva_bh_s0`, `larva_bh_alpha`, `adult_patch_count`, `top_patches`, `candidate_min_engine`, `activation_min_engine`, `rng.aquatic_seed_*` en `mal-core/`, `mal-commonlib/`, `mal-execution/`, `mal-data-explorer/`, `tools/` y `docs/concepts/` (sin `docs/reference/` generado, `docs/plans/completed/` ni los archivos históricos de la raíz). `rain_scale_mm` y `dry_memory_days` **no** son símbolos retirados: se conservan (migración abajo).

**Tabla de migración de claves del YAML.**

| Clave | Acción | Destino o motivo |
|---|---|---|
| `version` (3) | Cambia | 4 |
| `contracts.env_nc` ("3.0") | Conserva | El env NC no cambia |
| `contracts.habitat` ("4.0") | Cambia | "5.0" (artefacto de 100 m) |
| `contracts.cogs_state` ("4.0") | Cambia en W3 | "5.0" (COG de una banda, `adult_cell_count`) |
| `habitat_types.types` | Conserva | Son las claves de `species.neutral.weights`; la correspondencia con los tipos de charca está en DIP §2 |
| `habitat_types.dynamics` | Retira (W3) | La persistencia sale de `ξ`; los tipos `open`, `crop` y `urban` generan charcas con `ξ` aleatorio y `surface` y `wetland` con `ξ = 0` |
| `habitat.activation_min_engine`, `candidate_min_engine` | Retira (W3) | Ya no hay parches |
| `pluvial.rain_scale_mm` (`ρ`), `dry_memory_days` (`τ`), `delta_days`, `cold_start_z` | Conserva | E24 recalibra `ρ`; `τ` se barre |
| `aquatic_stress.desicc_*`, `vulnerable_instar_max` | Conserva | Por charca (L1–L2 y huevos); `desicc_late_*` nuevas |
| `aquatic_stress.wash_threshold_mm`, `wash_fraction_max` | Retira (W3) | `rain_loss.*` |
| `urban.beta_urban`, `rain_pools_built_damage` | Retira (W3) | Sin pesos de cobertura |
| `species.k_ref` | Retira (W3) | `larva.capacity_per_m2` |
| `species.default_species` | Conserva | Fila para velocidad, presupuesto de vuelo y salinidad |
| `species.<fila>.weights`, `species.neutral.weights` | Conserva | `w_tipo` por clave de tipo |
| `species.<fila>.salinity_opt_ppt`, `salinity_hi_tol_ppt`, `salinity_slope` | Conserva | Sin cambio; el rediseño por especie va en `m7-3-multi-species.md` |
| `species.<fila>.daily_move_capacity_m`, `olfactory_radius_m`, `exploration_range_m`, `exploration_step_m` | Conserva | Presupuesto y exploración |
| `capacity.persistent_availability` | Retira (W3) | Sin disponibilidad por tipo |
| `ingest.candidate_min_ingest` | Retira (W3) | El censo de candidatos desaparece |
| `oviposition.scale_m`, `detect_range_m`, `step_m`, `min_attraction` | Retira (W3) | `perception_radius_m`, `edge_weight`, `none_weight` |
| `oviposition.timeout_days` | Conserva | 7 d |
| `dispersal.snap_radius_m` | Retira (W3) | Sin afiliación a parche |
| `aquatic_stages.larva_bh_s0`, `larva_bh_alpha` | Retira (W3) | `larva.*` |
| `aquatic_stages.egg_daily_mort`, `pupa_daily_mort`, `last_larval_instar`, `salinity_missing_psu` | Conserva | Sin cambio |
| `rng.aquatic_seed_washout`, `aquatic_seed_stage_mortality`, `aquatic_seed_larva_mortality` | Retira (W3) | Claves muertas: el banco usa `derive_substream_seed` |
| `thermal.*`, `gonotrophic.*`, `adults.*` | Conserva | Sin cambio |
| `pools.*`, `larva.*`, `rain_loss.*`, `cohort.*`, `oviposition.perception_radius_m`, `edge_weight`, `none_weight`, `aquatic_stress.desicc_late_*` | Nuevas (W0) | TP §9 |

### 7. Pruebas con criterio numérico

La lista incluye las pruebas con una aserción numérica o de comportamiento nueva; las pruebas que solo se adaptan se citan en los paquetes.

| Prueba | Archivo | Ola y paquete | Aserción y tolerancia |
|---|---|---|---|
| `mix64` y uniformes | `tests/test_prng.cpp` | W0 | Vectores de referencia fijos (calculados con la definición de DIP §2); uniformes en (0,1) abierto |
| Poisson (Knuth) | `tests/test_pool_registry.cpp` | W1-C | Con semilla fija, media y varianza de 10⁵ sorteos con λ = 1 y λ = 8 dentro de 3 errores estándar |
| Φ y Φ⁻¹ | `tests/test_pool_registry.cpp` | W1-C | `|Φ(Φ⁻¹(q)) − q| ≤ 10⁻¹²` para `q` en [10⁻¹², 1 − 10⁻¹²]; `Φ⁻¹` finita para los uniformes del generador |
| Lognormal truncada | `tests/test_pool_registry.cpp` | W1-C | 100 % de las áreas en `[A_min, A_max]`; mediana de las charcas generadas igual a la de la distribución truncada ±5 % con 10⁵ charcas |
| `ξ` desde el área | `tests/test_pool_registry.cpp` | W1-C | `ξ` uniforme (Kolmogorov–Smirnov, p > 0,01); correlación de rangos entre área y `ξ` = −(6/π)·arcsin(ρ_c/2) ± 0,02 para `ρ_c` ∈ {0; 0,9; 1} (−1 exacto con `ρ_c = 1`, donde `ξ = 1 − q`; el signo es negativo porque más área da menos `ξ`) |
| Invariancia a la bbox | `tests/test_pool_registry.cpp` | W1-C | Dos AOI que se solapan generan las mismas charcas en la zona común |
| Charcas permanentes | `tests/test_pool_registry.cpp` | W1-C | Un bloque con `f₀ ≥ 0,01` genera una charca con `ξ = 0` y área `f₀·a_b`; bloque de mar sin charca |
| Artefacto de 100 m | `tests/test_pool_artifact_reader.cpp` | W1-C | Lee el fixture; rechaza versión distinta, recuentos > 100 y fichero ausente con mensaje claro |
| Consulta de radio | `tests/test_pool_search_index.cpp` | W1-C | Dados `x, y` de consulta, charcas a 69 m y 71 m: la consulta con `r = 70` devuelve la primera y no la segunda, en las cuatro posiciones relativas al borde de bin (centro, borde, esquina, cruce de bins) |
| E22 | `tests/test_pool_world.cpp` | W1-C | Con `z` fijo en {0,2; 0,5; 0,8} y 10⁴ charcas aleatorias, fracción con agua = `z` ± 0,02 |
| BH por lote | `tests/test_competition.cpp` | W1-D | Dos lotes simultáneos reciben el mismo `p` con cualquier permutación; `p` calculado = fórmula `s0·K/(K+N)` ± 10⁻⁶; la supervivencia acumulada hasta pupa no cambia con duración larval de 8 d y de 17,8 d (± 0,01) |
| Fusión de cohortes | `tests/test_cohort_merge.cpp` | W1-D | Retraso máximo de emergencia ≤ `δ_fus` × duración de la etapa; no se fusiona con `|Δ ln p|` ≥ 0,05 |
| Pérdida por lluvia | `tests/test_rain_loss.cpp` | W1-D | `ℓ(0) = 0`; monótona y saturante; con los valores provisionales, `ℓ(25 mm)` y `r_etapa` dan los valores calculados a mano de CUJ 5 |
| Desecación tardía | `tests/test_desiccation.cpp` | W1-D | Con `grace = 1` y `daily = 0,5`, supervivencia de L3–L4 = 12,5 % tras 4 d secos y 1,6 % tras 7 d (con paso diario, ±0,5 puntos) |
| Búsqueda de la grávida | `tests/test_gravid_search.cpp` | W1-E | Probabilidades del CUJ 2 (0,62 / 0,12 / 0,26) ± 0,02 con 10⁵ sorteos; la charca seca no entra; con ninguna charca a la vista, explora y repite; tras 7 d sin poner abandona el lote |
| Exploración | `tests/test_exploration.cpp` | W1-E | La salida de `explore_step` coincide bit a bit con la de la cascada antes de la extracción para 10⁴ llamadas con semilla fija |
| Rechazo de claves | `tests/test_config.cpp`, `mal-core/tests/test_config_validation.py` | W0 y W3 | Las claves de TP §9 se cargan; las prohibidas y las retiradas se rechazan con mensaje (lista: `humidity.*`, `soil.*`, `lambda_h`, `s_c`, `s_w` en W0; las de la tabla de migración marcadas Retira en W3) |
| Recuentos de 100 m | `mal-core/tests/test_dominant_class_layer.py` | W1-B | Suman ≤ 100 por bloque, un bloque cubierto suma 100, el mar no genera agua |
| CHIRPS v3.0 | `mal-commonlib/tests/test_chirps.py` | W1-B | Plantilla de URL, lectura, recorte y mm/día con un fichero de ejemplo |
| Scripts | `mal-core/tests/test_calibrate_*.py` | W1-A | Reproducen las salidas guardadas con semilla fija (cifras a 4 decimales) |
| Paridad C++/Python | `mal-core/tests/test_pools_mirror.py` | W2 | 10⁴ charcas: `id` y tipo iguales; `x`, `y`, área y `ξ` con diferencia relativa ≤ 10⁻⁶ |
| SoA | `tests/test_mosquito_submodel.cpp` | W2-E | Los campos nuevos coinciden con una copia de referencia tras `push_back`, `swap` y `resize` |
| E20 | `tests/scenarios/E20.json` | W2 | Curva ajustada ±0,02; desviación respecto de lo observado ≤ 0,035 por punto; 200 réplicas |
| E21 | `tests/scenarios/E21.json` | W2 | Exceso medio 17,5 % L1 y 4,8 % L4 dentro de 1 error estándar de los observados (EE 1,2 y 0,5 puntos); 200 réplicas |
| E22, E26 | `tests/scenarios/E22.json`, `E26.json` | W2 | Según TP §10 |
| E24, E25 | informes | W4 | Se reportan (E25 sin umbral y fuera de toda puerta) |

### 8. Ola 4: verificación, barridos y búsquedas

*   **Barridos** de TP §11 (paquete A e `I`): una corrida de referencia y una por barrido, con la métrica "abundancia media de adultos del AOI de prueba de Accra (`data/accra-coastal-test/`) entre los días 60 y 179" frente a la referencia; los que pasen del 10 % se promueven a pregunta abierta. Solo hay barrido donde existe una clave de configuración (TP §11 lo marca); los demás son limitaciones declaradas.
*   **Escala (paquete B e `I`):** un año de Accra con 10⁵ hembras; mide memoria pico y tiempo contra los umbrales de DIP §9.
*   **Tareas de búsqueda** (cada una recibe un resumen autocontenido y devuelve una cifra con sus fuentes):
    *   **`ρ_c`:** si el paso 2 de E24 no se puede ejecutar, busca estudios que relacionen el tamaño de una charca con su persistencia y devuelve la mejor cifra estimada, que se deja como `[EP]` mencionando los estudios y la Premisa 4.
    *   **CHIRPS v3.0:** lista el directorio `daily/` y confirma nombres, formato y sabor.
*   **Documentación (`G`):** la revisión de coherencia sin diferencias (comando de `docs/concepts/coherence-review.md`) y los documentos de `ingest` y `download` actualizados.

#### Resultados de W4 (2026-12-01, parcial)

**Barridos.** AOI de prueba de Accra, 180 días desde enero de 2024, lluvia de los datos de prueba (CHIRPS 2.0), siembra uniforme de 10 adultos y 50 inmaduros por charca candidata (elección de esta corrida; el plan no la fija), artefacto de 100 m y P1 aplicado. Métrica: media de adultos entre los días 60 y 179. Referencia: 43 670 (semillas 42, 43 y 44: 42 362, 43 784, 44 863). Cada fila son las mismas 3 semillas; el ruido entre semillas llega a unos ±10 puntos.

| Fila TP §11 | Variación | Cambio frente a la referencia |
|---|---|---|
| 23 | `ℓ_max` ×0,5 / ×2 | **+1 550 % / −98 %** |
| 6 | `r_L2 = r_L3` = 0,27 / 1 | **+418 % / −76 %** |
| 14 | `τ` = 10 / 2,5 d | **+164 % / −51 %** |
| 25 | L3–L4 como L1–L2 | **+79 %** |
| 8 | pares `(ℓ_max, Q_ref)` q10 / q30 / q50 / q70 / q90 | **+74 / +31 / +53 / +66 %** y +9 % |
| 2 | `r_p` = 30 m | **−63 %** |
| 3 | `W_0` = 0,1 / 1 | **+52 % / −56 %** |
| 7 | `egg_ratio` = `pupa_ratio` = 0,27 | **−21 %** |
| 19 | peso de cultivo +0,20 (quitado a abierto) | **+20 %** |
| 25 | gracia L3–L4 0 / 3 d | **−13 % / +19 %** |
| 25 | mortalidad diaria L3–L4 0,3 / 0,8 | +8 % / −9 % |
| 13 | `ρ_c` 0,5 / 1 | −2 % / +8 % |
| 28 | exploración 50 / 200 m | +8 % / −3 % (50 m incumple `exploration_range_m ≥ co2_activation_radius_m`; el motor lo acepta) |
| 9 | `κ` ×0,5 / ×2 | −4 % / +6 % |
| 16 | `N_0` 400 / 1 600 | −3 % / +3 % |
| 18 | `μ₀` = 0,34 | −5 % |
| 12 | `δ_fus` 0 / 0,1 | 0 % |
| P1 | ancho de orilla 0,25 / 1 m | 0 % / +4 % |

**Lectura.** Con estos datos y 180 días, la abundancia la gobiernan la pérdida por lluvia y la memoria de humedad. La competencia (`κ`), la densidad de sitios (`N_0`) y el agua permanente (ancho de orilla) casi no cuentan. No son cifras de abundancia validadas y no incluyen el crecimiento de la corrida anual.

**Informes de TP §11 (2026-12-01).** Corrida de 180 días desde enero de 2024, Accra, semilla 42, configuración de referencia y siembra uniforme; binario instrumentado en una copia de trabajo (no commiteado). La serie de adultos de esa corrida es idéntica a la de referencia (`ref__s42`), así que la instrumentación no cambia el resultado. Solo se corrió el AOI de prueba de Accra.

*   **Fila 5 (puestas en charcas permanentes).** 184 792 puestas; 39 910 (21,6 %) en charcas con agua permanente (`ξ = 0`); 21,4 % de los huevos. En días 60–179, 21,1 %. Solo Accra.
*   **Fila 11 (N/K al llegar un lote).** 143 938 llegadas charca·día. Cuantiles de N/K: p5 1,3·10⁻³; p25 4,6·10⁻³; mediana 1,2·10⁻²; p75 3,2·10⁻²; p95 0,127; p99 0,349; máximo 5,6. Solo el 0,1 % supera 1 y el 6,9 % supera 0,1. Mediana en permanentes 4,8·10⁻³ y en temporales 1,5·10⁻². Lectura: la competencia de Beverton-Holt casi no actúa en la llegada; `p` queda cerca de `s0`. No coincide con la estimación previa `N/K ≈ 4·10⁻⁴` de la Premisa de capacidad, que era anterior a las charcas.
*   **Fila 20 (bloques costeros con agua).** De 340 272 bloques de 100 m, 9 700 tienen agua (al menos 1 píxel de clase 0 o 3); 634 (6,5 %) son costeros (tienen píxeles excluidos por la máscara de mar o sin dato); 316 tienen al menos la mitad excluida. Como la posición es uniforme en el bloque, la fracción esperada de charcas permanentes que caería en la zona excluida es 3,2 % (306 de 9 700). No hay bloques de agua completamente marinos porque los bloques vacíos no generan charca. Riesgo bajo y no nulo: el plan no añade un filtro de píxeles de tierra; queda para decisión del autor.
*   **Fila 1 (lluvia nocturna en Accra con IMERG): no obtenida.** IMERG necesita una cuenta de NASA Earthdata. Una petición sin credenciales al archivo horario de GES DISC devuelve la página de acceso y no datos (un intento). Cuatro consultas bibliográficas (PubMed y web) no dieron una cifra publicada de reparto diurno para el sur de Ghana, así que no se cita ninguna. El supuesto 1 sigue con análisis previo pendiente.
*   **Búsqueda de `ρ_c` (2026-12-01).** Dos consultas en PubMed y una en la web. Minakawa et al. 2005 (abstract): la estabilidad y la presencia de pupas crecen con el volumen de la charca y caen deprisa bajo unos 1 m³. Ndiaye et al. 2025 (Malar J, [DOI](https://doi.org/10.1186/s12936-025-05388-5)): el tamaño y la estabilidad de los criaderos importan, sin coeficiente. Forson et al. 2023 (Malar J, [DOI](https://doi.org/10.1186/s12936-023-04498-2)): la estabilidad depende de la lluvia, sin coeficiente tamaño-persistencia. Ninguna fuente da una correlación gaussiana entre área y persistencia. **Estimación:** se mantiene `ρ_c = 0,9` como `[EP]`, porque es el orden de la correlación que sale de Minakawa (Mantel parcial 0,90) y no hay otro dato; el barrido 0,5 / 1 mueve la abundancia −2 % / +8 %. **No se cambió el valor del modelo.**
*   **Filas 21–27 (limitaciones declaradas).** Están escritas en TP §11. Las marcadas como limitación declarada son 21, 23 y 27 (y 4, 10, 15 de la misma tabla). Las 22, 24, 25 y 26 no son limitaciones: son revisión, verificación, barrido o diferimiento, y así lo dice su fila. No hay una sección aparte de limitaciones en el plan.

**No hecho.** Escala (un año de Accra, aparcada por el autor); E24 con CHIRPS v3.0 (el servidor rechazó la petición en diciembre; no se reintentó); fila 1 (IMERG sin credenciales); fila 5 y 11 y 20 hechas en esta sección solo para Accra.

**Calidad y coherencia.** `ruff` sin configuración propia en el repositorio: 16 avisos en los `.py` añadidos por la rama y 147 en los modificados (no se ha comparado con la base). Señales de coherencia: corregida la cabecera del ODD (contrato 5.0, esquema 4). Quedan menciones al contrato 4.0 y rutas de archivos borrados en los `questions.md` de ingest, scoring, training y prediction, y en `scoring.tex` y `prediction.tex` (sin revisar una a una).

### 9. Verificación y umbrales

*   **Compilación:** `cmake` del ABM sin errores y `uv sync --all-packages`.
*   **Pruebas:** `ctest` en el directorio de build del ABM (todas las de la base más las nuevas); `cd mal-core && uv run pytest tests -v` (incluye `-k scoring`) y `uv run pytest` de `mal-commonlib`.
*   **Calidad:** `ruff check` sobre Python y el linter de C++ que ya use el proyecto (`.clang-tidy` o equivalente, sobre el `compile_commands.json` existente).
*   **Reproducibilidad:** dos corridas con la misma semilla, byte a byte; el paisaje de charcas no cambia con la bbox.
*   **Escala `[EP]`:** registro ≤ 150 MB; corrida de un año de Accra con 10⁵ hembras ≤ 2× el tiempo de la base y ≤ 1 GB de pico. Si se superan, **la verificación de W4 falla** y se reabre el plan con la medida (no es un comportamiento del motor). Estimación analítica previa de subcohortes vivas: ≈ lotes por día × duración del ciclo acuático (≈20 d) × etapas e instares; con 10⁵ hembras y un lote cada 2–3 días, del orden de 10⁵–10⁶ `[EP]` (cálculo, sin medir).
*   **Barridos:** los de TP §11, con la métrica y el umbral de promoción de DIP §8.
*   **Revisión de coherencia:** se corre en local; la revisión agéntica corre en el pull request, que abre el autor, y no forma parte de ninguna puerta.

### 10. Cierre

**Estado al cerrar (2026-12-01).** Se ejecutaron W0, W0b, W1–W3 y W4 salvo la escala. Los barridos de TP §11, los informes de las filas 5, 11 y 20 de TP §11, la revisión de coherencia, `ruff` y las pruebas de verificación están hechos y se describen en §8 y en esta sección.

**Verificación (2026-12-01).**
*   `cmake --build` del ABM: sin cambios que compilar (`ninja: no work to do`). No se recompiló, así que no se copió ningún binario a `bin/`.
*   `ctest` en `mal-core/src/mal_core/abm/build`: 322 de 322 pasan.
*   `pytest` (sin `test_training.py` ni `test_unet.py`, con `MAL_SYNTHETIC_SRC` apuntando al AOI de prueba): 756 pasan y 1 falla. La falla, `test_prediction_pipeline.py::test_state_loader_fallback_and_shape`, es la misma que había antes: no hay instantáneas de ABM del AOI `ghana` en este equipo.
*   Reproducibilidad: dos corridas de 60 días con la semilla 42 y el binario de producción dan 185 ficheros idénticos byte a byte (`diff -r` sin salida).
*   `tools/gen_concepts_values.py --check`: limpio.

**Lo que no se hizo, y por qué.**
1.  **Escala (un año de Accra con 10⁵ hembras, memoria pico y tiempo de DIP §9).** Aplazada por el autor. Los umbrales de DIP §9 (≤ 150 MB de registro, ≤ 2× tiempo, ≤ 1 GB de pico) no se han medido. La verificación de escala de W4 queda abierta.
2.  **E24 con CHIRPS v3.0.** Dropeado por el autor. El servidor de CHC respondió `429 Too Many Requests`. E24 queda con el resultado de v2.0 (no alcanza 0,17; 0,52 / 0,62 / 0,74 con τ = 2,5 / 5 / 10 d). La comparación v2.0/v3.0 (TP §11, fila 14) no se hizo.
3.  **E24 paso 2 (calibrar `ρ_c` con Minakawa).** No hecho. Su alternativa, la búsqueda de la mejor cifra de `ρ_c`, se hizo con dos consultas en PubMed y una en la web. No dio ninguna correlación tamaño–persistencia publicada. `ρ_c = 0,9` se mantiene como `[EP]` (TP §11, fila 13 y Apéndice A).
4.  **Fila 1 de TP §11 (reparto diurno de la lluvia en Accra con IMERG).** No obtenida. IMERG exige una cuenta de NASA Earthdata: una petición sin credenciales devuelve la página de acceso. Cuatro consultas bibliográficas no dieron una cifra publicada para el sur de Ghana, así que no se cita ninguna. El supuesto sigue con análisis previo pendiente.
5.  **Filas 5, 11 y 20 de TP §11.** Hechas solo para el AOI de prueba de Accra. Los demás AOI no se corrieron (una corrida a la vez, y no había otro AOI con el artefacto de 100 m).
6.  **Fila 12 (memoria), que forma parte de la escala.** Queda con el punto 1.
7.  **Coherencia de documentos.** Se corrigieron las afirmaciones actuales que contradecían el código (contrato del estado, número de puertas, banda única del estado, `kPhaseActivityEpsilon`, rutas y líneas inexistentes). Las menciones históricas a contrato 4.0 se conservan. No se revisaron una por una todas las preguntas de `ingest/questions.md`: la mayoría describen el camino de parches ya retirado y solo se anotaron sus rutas retiradas. Los PDF de `docs/concepts/*/` no se regeneraron.
8.  **`ruff`.** Quedan 3 avisos en los `.py` añadidos por la rama sin arreglo seguro (2 `RUF046` que exigen un arreglo no seguro y 1 `EXE001`). No se aplicó ningún arreglo no seguro.
9.  **Claves no usadas.** `docs/plans/in-process/rendimiento-abm.md` y `poblacion-y-charcas.md` no se tocaron, como se pidió.

**Cierre.** El plan se mueve a `docs/plans/completed/charcas-individuales.md`. Los planes que siguen en curso son `poblacion-y-charcas.md` y `rendimiento-abm.md`.


## Risks & Mitigations

La sección 11 del Technical Plan registra cada supuesto `[EP]` con su plan; esta tabla recoge los riesgos de ejecución.

| Riesgo | Impacto | Mitigación |
|---|---|---|
| E24 no alcanza el 0,17 con `ρ` en [1; 200] mm | `ρ` queda fuera de lo razonable | El script falla y se abre una pregunta al autor del plan; la salida conocida es el desplazamiento de `ξ` (Alternativa P) |
| La capacidad por área no regula la población | La abundancia absoluta no es interpretable | W0b lo mide antes de W1; el plan sigue (G3 es un objetivo propio) y la consecuencia se registra en Open Questions |
| Cuota o tiempo de Earth Engine para los bloques de 100 m | No hay artefacto de 100 m | Plan B: muestreo cada 100 m con su error declarado (≈0,046 para una fracción de 0,3) |
| Nombres de fichero o sabor de CHIRPS v3.0 | El loader no encuentra datos | Listar el directorio antes de escribir la plantilla; v2.0 disponible detrás de `version` |
| Salinidad de la celda (SMAP, ≈40 km, superficie marina) no es la del agua de una charca | El efecto de la salinidad solo es fiable en celdas costeras | Declarado en TP §11, fila 26 y diferido a `m7-3-multi-species.md`; `salinity_missing_psu` = 0 en el interior |
| Memoria o tiempo de las cohortes | Corrida inviable | Estimación analítica y umbrales en DIP §9: si se superan, la verificación de W4 falla y se reabre el plan; la fusión con `δ_fus` acota el número de subcohortes |
| Conflictos entre agentes que trabajan en el mismo árbol | Fusiones o compilaciones rotas | Propiedad exclusiva por ola, archivos nuevos en W1, una biblioteca y un directorio de build por paquete, un solo agente ejecuta git |
| Consumidores del código retirado | Build roto | Retirada solo en W3, tras migrar los consumidores por dueño, con guarda de referencias |
| Descarga externa (CHIRPS, Earth Engine) | Integridad y disponibilidad | Comprobación de tamaño en el manifiesto; sin credenciales nuevas. Seguridad: no aplica más allá de la integridad de la descarga |
| Reproducibilidad entre el espejo de Python y C++ | Calibraciones que no coinciden con el motor | Convenciones numéricas congeladas en DIP §2 y paridad de 10⁴ charcas como puerta de W2 |

## Apéndice A. Evidencia que sustenta las decisiones (Premisas)

Resumen de las cinco hojas de literatura que citan las secciones anteriores (revisión hecha para este plan en noviembre de 2026; abstracts y páginas de acceso abierto, no todos los artículos completos; sesgo hacia *An. gambiae* s.l. de Kenia).

*   **Premisa 1: los mosquitos tienen preferencias entre charcas.** Las hembras grávidas no ponen al azar: discriminan por calidad del agua, edad del hábitat y señales químicas; la preferencia es probabilística. Las señales demostradas actúan a metros, no a cientos. 1c: esquema mixto de movimiento aleatorio de base más orientación cuando el agua está cerca; los desplazamientos medidos son de cientos de metros (máximo 661 m).
*   **Premisa 2: los mosquitos van a charcas.** Tras alimentarse, la hembra busca masas de agua a decenas o cientos de metros; ≈60 % pone tras una ingesta (Beier 1996). Para *An. gambiae* s.l., el sitio típico es una charca pequeña, temporal y soleada.
*   **Premisa 3: competencia.** Hay competencia larvaria (Muriu 2013). La hembra detecta larvas conespecíficas con signo variable (atrae con larvas jóvenes, repele con larvas tardías), sin evitar la competencia de forma fiable.
*   **Premisa 4: tamaño y propiedades por terreno.** 4b: el terreno influye en cuánto dura una charca (cima 16–17 d frente a arroyo 50–64 d, Himeidan 2009). 4c: no hay evidencia directa de que el tamaño varíe con el terreno.
*   **Premisa 5: humedad y cobertura.** 5b: lluvia acumulada, humedad del suelo y nivel freático **se correlacionan** con cuándo hay agua y cuánto dura; los agregados mensuales no bastan sin separar por tipo de agua (Hardy 2013). 5c: en Accra y Sekondi-Takoradi el 74,5 % de los hábitats son artificiales y el mayor rendimiento está en la agricultura de regadío urbana; nadie ha comparado la acumulación de agua en zonas construidas con zonas de pasto. 5d: cultivo, pasto y humedal son las coberturas con más evidencia, casi toda de Kenia occidental; el riego aumenta la probabilidad de hábitat.

**Siglas.** ABM: modelo basado en agentes. AOI: área de interés. BH: Beverton-Holt. bbox: caja envolvente del AOI. CHIRPS: lluvia diaria de satélite y pluviómetros del Climate Hazards Center. CSR: formato disperso por filas (índice espacial). CUJ: recorrido de usuario. `[EP]`: estimación propia (tier de la cabecera). Env NC: NetCDF de entorno que escribe el ingest. Goldens: salidas de referencia de las pruebas. IMERG: precipitación horaria de satélite. ODD: descripción del modelo. SMAP: salinidad de superficie marina de satélite. SoA: estructura de arreglos (campos del mosquito).

## Apéndice B. Pseudocódigo de referencia

```text
# Generación del registro (una vez, al arrancar). mix64 y los uniformes: DIP §2.
para cada bloque b de 100 m con recuentos c[0..8]:
    a_b = área del bloque (km²) ; f[k] = c[k] / 100
    para cada tipo g en {open (2+5+7), crop (4), urban (6)}:
        st = mix64(semilla, ix, iy, g, 0xFFFFFFFF) ; n = Poisson_Knuth(N0 · a_b · f_g, st)
        para j en 0..n-1:
            st = mix64(semilla, ix, iy, g, j)
            u1, u2, u3, u4 = 4 uniformes abiertos de st
            x, y = posición dentro del bloque (u1, u2) ; q = u3
            A  = exp(mu + sigma · Φ⁻¹(Φlo + q·(Φhi − Φlo)))        # lognormal truncada
            ZA = Φ⁻¹(q) ; eps = Φ⁻¹(u4) ; Y = rho_c·ZA + sqrt(1 − rho_c²)·eps
            xi = 1 − Φ(Y)
    para cada clase de agua k en {0 (surface), 3 (wetland)} con f[k] ≥ 0.01:
        st = mix64(semilla, ix, iy, tipo_k, 0) ; x, y = posición (u1, u2)
        una charca permanente: area = f[k]·a_b, xi = 0

# Elección de la hembra grávida sin destino (una vez al día)
cand = charcas con agua a ≤ r_p de la hembra, con salinidad < tope
para j en cand (orden de id ascendente):
    W_j = (w_tipo(j) / w_max) · exp(−d_j / s)        # s = r_p / ln(1/edge_weight)
sortear entre cand y "ninguna" con pesos {W_j, W_0}
si elige j*: target_pool_id = j* ; llega hoy ; el lote se crea al llegar
si no: explore_step × n (n = daily_move_capacity_m / exploration_step_m) y repetir mañana ; al 7º día abandona el lote

# Llegada de lotes (paso 8 del orden diario)
para cada charca con lotes hoy:
    N = larvas vivas L1–L4 + Σ lotes de hoy (huevos × (1 − egg_daily_mort)^d_huevo) ; K = kappa · area
    p = s0 · K / (K + N)  → todos los lotes de hoy ; ln_p = ln(p)
cada día, por subcohorte con avance de fase Δφ y factor de salinidad actual s_hat:
    supervivientes ~ Binomial(count, exp(ln_p · Δφ) · s_hat^Δφ) ; φ = (instar − 1 + desarrollo) / 4

# Pérdida por lluvia (paso 3) y desecación (paso 4)
si R > 0 y la charca tiene agua: perdidas ~ Binomial(n, ℓ_max · (1 − exp(−R/Q_ref)) · stage_ratio[instar])
si la charca no tiene agua: huevos y L1–L2 con (desicc_grace_days, desicc_base_daily, desicc_ramp_decay) ;
                            L3–L4 y pupas con (desicc_late_grace_days, desicc_late_daily)
```

## References

Nivel de lectura: **TC** texto completo leído para este plan; **R** resumen o ficha de literatura; **P** página o referencia citada por otro documento, no abierta.

| Referencia | Usada para | Lectura |
|---|---|---|
| Paaijmans KP, Wandago MO, Githeko AK, Takken W (2007). Unexpected high losses of *Anopheles gambiae* larvae due to rainfall. PLoS ONE 2(11):e1146. doi:10.1371/journal.pone.0001146 | Pérdida por lluvia: 17,5 % L1 y 4,8 % L4 de exceso, 0,2–39,8 mm, 26 noches con lluvia | TC |
| Muriu SM, Coulson T, Mbogo CM, Godfray HCJ (2013). Larval density dependence in *Anopheles gambiae* s.s., the major African vector of malaria. J Anim Ecol 82(1):166–174. doi:10.1111/1365-2656.12002 | Supervivencia a pupa 0,43 / 0,32 / 0,09 con 32 / 128 / 512 larvas por maceta de 0,096 m² | R (cifras de las fichas y del plan de la rama `escalas`; el paquete A abre el artículo y las confirma) |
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
| Yamana TK, Eltahir EAB (2013). Parasit Vectors 6:235. doi:10.1186/1756-3305-6-235; Hardy A et al. (2013). PLoS ONE (PMC3849348) | Nivel freático y humedad del suelo: citadas solo para justificar que se descarten (TP §12) | R |
| Bayoh MN, Lindsay SW (2003). Bull Entomol Res 93:375–381 | Curva de desarrollo larval del motor | P (ya citada en el YAML) |
| Costantini C et al. (1996) | Abundancia de hembras en una aldea (150 000–350 000, área desconocida) | R |

--------------------------------------------------------------------------------

*Drafted with EGM*
