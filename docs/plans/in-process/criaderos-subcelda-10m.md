# Criaderos a 10 m, agua por poza y estado dinámico

*   **Nota de estado (2026-12-01):** sustituido por `charcas-individuales.md`; el balance de agua en mm, `depth_max` y el índice reconstruido cada día ya no existen. Las referencias que siguen son históricas.

*   **Author:** david-fm
*   **Status:** Sustituido por `charcas-individuales.md`
*   **Date:** 2026-11-21

--------------------------------------------------------------------------------

## Overview

MalariaSentinel simula la transmisión de malaria en Ghana y en áreas concretas del país (AOI). Un componente central, el ABM, simula mosquitos *Anopheles* que nacen en criaderos de agua, se alimentan de personas y ponen huevos.

Hoy el modelo trabaja con celdas de 1 km². Los criaderos se describen por celda, la competencia larvaria se calcula por celda y la capacidad se fija con un único parámetro (`k_ref`). Una celda de 1 km² tiene un solo nivel de agua y una sola capacidad, aunque dentro de ella haya suelos y pozas muy distintos.

Este plan cambia la unidad de criadero a la **subcelda de 10 m de lado** (100 m²), que es el píxel de Dynamic World. En cada subcelda se sortean pozas. Cada poza tiene su propio nivel de agua, que sube con la lluvia y baja con la evaporación. Las larvas de una poza compiten entre sí. Las hembras buscan pozas con agua mientras se mueven.

El plan mantiene la arquitectura actual: la descarga y el ingest preparan ficheros de entrada, y el ABM los lee. No se añade ningún canal de comunicación entre procesos.

## The Problem

Hay cuatro problemas, todos con la misma causa: el modelo pierde detalle espacial en el criadero.

1.  **Dos pozas de una misma celda son iguales para el modelo.** Una poza en tierra de cultivo, poco profunda, y una poza permanente en tierra abierta comparten nivel de agua y capacidad. Pierden su diferencia de secado, de rebose y de número de larvas.

2.  **La hembra no puede elegir entre celdas vecinas.** La atracción hacia un criadero cae casi a cero a 1 km de distancia. Una hembra en la celda A pone sus huevos en A aunque la celda vecina B tenga más hábitat.

3.  **La capacidad no tiene una unidad física.** `k_ref` es un número por km² y por día, que no se puede comparar con la densidad de larvas en una poza real.

4.  **La descarga y el ingest son lentos y tienen código repetido.** La descarga de Python es monohilo, y cada fuente repite la misma lógica de reintentos y rutas.

## Goals

*   **Unidad de criadero de 10 m.** Cada subcelda de 10 m de lado tiene un tipo de terreno (de Dynamic World) y puede contener pozas.
*   **Pozas con agua propia.** Cada poza tiene un nivel de agua que se actualiza cada día, con lluvia, evaporación y filtración.
*   **Rebose y pérdida de larvas por evento.** Cuando el nivel supera la profundidad máxima de la poza, rebosa ese día, y las larvas pierden la fracción medida por Paaijmans et al. (2007) para su fase.
*   **Capacidad por poza en larvas por m².** La capacidad de una poza depende de su área y de la especie.
*   **Competencia Beverton-Holt por poza.** La supervivencia de las larvas depende de la capacidad de su poza.
*   **Búsqueda de criadero por la hembra.** La hembra percibe pozas con agua a su alcance, mientras se mueve en micropasos. La búsqueda usa una rejilla de 60 m.
*   **Entradas en ficheros.** El ingest escribe la capa estática y el forzamiento diario en ficheros que el ABM lee, como hoy.
*   **Descarga más rápida.** Un módulo común en Python descarga en paralelo y centraliza el código repetido.

## Non-Goals

*   **Modelo de topografía.** No se usa DEM, ni se calculan profundidades por topografía, ni se usa la distancia a cauces o una red hidrográfica.
*   **Competencia urbana específica.** No hay datos suficientes para parametrizarla.
*   **Washout de adultos.** Los adultos no pierden individuos por lluvia en este modelo.
*   **Arrastre de huevos con cifra.** No hay medición publicada para *Anopheles*; se usa como parámetro de sensibilidad.
*   **Temperatura en la capacidad.** La temperatura ya afecta al desarrollo larvario; no se duplica en la capacidad.
*   **Registros de *Aedes* y *Culex*.** El modelo es de *Anopheles*.
*   **Nueva calibración de la competencia.** Los parámetros `s0` y `α` quedan como estimaciones propias, sin calibrar.
*   **Población que se hunde entre estaciones (fuera de alcance, para el futuro).** En una corrida de 365 días en Accra, los adultos pasan de 113 a 4. Es un problema real de la dinámica poblacional, pero no es parte de este plan. Se estudiará por separado.
*   **Mapas por subcelda y canal de comunicación entre procesos.** Son usos nuevos que no existen hoy. Se pueden añadir después, si hacen falta.

## Open Questions

*   **Question 1**: Validación del número de hembras frente a campo. La estimación de capacidad da unas 8·10⁵ hembras en Accra, pero el contraste de Costantini (1996) sugiere valores mayores. Falta el área de la aldea de referencia. **Se corrobora al terminar este plan.**
*   **Question 2**: Población humana por AOI. Se usa la fuente oficial vigente de cada AOI, que no depende de este plan.
*   **Question 3**: Número de pozas por subcelda. Se usa una media ligada a la lluvia, con un factor de 0,57 en la estación seca. El factor sale de un cociente de muestreo, no de una densidad por km².

## Technical Plan (Architecture)

### Componentes

*   **Descarga (Python).** La orquestación y la autenticación de Google Earth Engine siguen en Python. La descarga de datos usa un módulo común en Python (`mal_commonlib.download`), con descarga en paralelo, reintentos, rutas y conversión de coordenadas.
*   **Ingest.** Prepara los ficheros de entrada del ABM: la capa estática por subcelda y el forzamiento diario. Escribe NetCDF, como hoy.
*   **ABM en C++ (`mal_abm_fast`).** Lee los ficheros de entrada. Al arrancar, genera las pozas de cada subcelda a partir de la capa estática y de la semilla. Mantiene en memoria el nivel de agua de cada poza, las cohortes larvarias y el índice de búsqueda de 60 m. Escribe sus salidas como hoy.

### Flujo

```text
 Descarga (Python, módulo común)
        │
        ▼
 Ingest ──────────────────────────────►  ficheros de entrada (NetCDF)
                                          ├─ capa estática por subcelda (clase dominante, 4 bits)
                                          └─ forzamiento diario (lluvia CHIRPS, estado pluvial z, temperatura)
                                                    │
                                                    ▼
 ABM en C++ (mal_abm_fast)
   1. lee los ficheros de entrada
   2. genera las pozas de cada subcelda (semilla de corrida + semilla de subcelda)
   3. cada día: cuenta de agua por poza, rebose, cohortes larvarias, búsqueda
   4. escribe salidas agregadas por unidad administrativa
```

### Espacio y semillas

*   **Subcelda:** 10 m de lado. Cada subcelda tiene un identificador a partir de su posición geográfica, no de la bbox del AOI.
*   **Semilla por corrida:** bloque `rng` del motor. Cada subcelda deriva su semilla de la base y de su identificador. Así, el paisaje es el mismo aunque cambie la bbox.
*   **Generador:** la derivación de semillas se escribe en C++, con un generador determinista. No se usa `SeedSequence` de Python. Es una decisión de implementación.
*   **Pozas:** se generan al arrancar la corrida, con la media de la estación húmeda. Cada día, la lluvia decide cuáles tienen agua. Su posición es uniforme dentro de la subcelda.
*   **Zonas UTM:** Ghana cruza las zonas 30 y 31. El identificador de subcelda usa coordenadas geográficas, no depende de una sola zona UTM.

### Estado y dinámica

*   **Cuenta de agua por poza:** `nivel(t) = min(nivel(t−1) + lluvia(t) − evaporación(T, t), depth_max)`. Si el valor sin tope supera `depth_max`, la poza rebosa ese día.
*   **Evaporación (M14, `[EP]`):** `evap = 5,0 × (1 + 0,07 × (T − 30))` mm por día, con suelo de 0,5 mm. Es una estimación de literatura, sin calibrar para Ghana.
*   **Profundidad máxima:** log-uniforme entre 10 y 300 mm para los tipos pluviales. Tipos persistentes sin tope. Un valor por subcelda, sorteado al arrancar (`[EP]`, sin fuente).
*   **Rebose:** cuando la poza rebosa, las larvas pierden la fracción medida por Paaijmans et al. (2007) para su fase: L1 11,4 % y L4 3,4 %. El rebose no depende del volumen.
*   **Competencia:** Beverton-Holt por poza, `p = s0 × K / (K + α × N)`, con `K = larva_capacity_per_m2[especie] × área`. `s0` y `α` son `[EP]`.
*   **Supervivencia por cobertura:** `g = factor[tipo] × (1 − sombra_sens[especie] × p_trees)`, todo `[EP]`.

### Búsqueda de la hembra

*   La hembra se mueve de forma más o menos aleatoria. En cada micropaso comprueba si hay una poza con agua a su alcance.
*   Atracción: `potencial × exp(−d / 50 m)`, con umbral 0,3. El mecanismo viene de Okal et al. (2013); el valor de 50 m es un prior de ingeniería (`[EP]`).
*   Índice: rejilla de bins de 60 m, reconstruida cada día con las pozas que tienen agua. Coste medido: unos 11 MB de memoria y unos 6 µs por consulta en Accra.

### Entradas y salidas

*   **Capa estática:** NetCDF con la clase dominante por subcelda, empaquetada a 4 bits. Ghana (bbox): unos 2,1 GB en disco. Accra: 17 MB.
*   **Forzamiento diario:** NetCDF con lluvia (CHIRPS), estado pluvial `z` y temperatura. Es el formato que el ABM ya lee.
*   **Salidas:** agregadas por unidad administrativa, en el formato que el ABM ya escribe. Ghana: unos 1,2 MB al año.

### Memoria y disco

*   **Disco en Ghana:** unos 2,1 GB la capa estática, más el forzamiento diario. Unos 10 GB al año en total, en el orden de lo que ocupa hoy el país.
*   **Memoria en Accra:** las pozas con agua en húmeda, del orden de 0,5 a 0,75 GB `[estimada]`. La cifra depende de la densidad de pozas.
*   **Corridas:** por AOI. Ghana entero no cabe en memoria de una vez.

### Decisión tomada: número de pozas con clase dominante

El número de pozas de cada subcelda usa la probabilidad de cada tipo de terreno. Hay dos formas de tenerla:

*   **Opción 1, clase dominante:** cada subcelda usa solo su clase dominante. Es lo que cabe en el disco previsto.
*   **Opción 2, probabilidades por tipo:** cada subcelda guarda seis probabilidades, una por tipo de hábitat. Recupera la mezcla dentro de la subcelda. Para Ghana añade unos 26 GB de disco, y para Accra unos 0,2 GB.

**Decidido:** clase dominante. Cada subcelda usa su tipo dominante para calcular su número de pozas. Se pierde la mezcla de tipos dentro de la subcelda, y esa pérdida queda como limitación declarada.

## Alternatives Considered

### Alternative A: Celda de 1 km con índice interno

*   **Pros**: no cambia la unidad del modelo. Es el plan vigente.
*   **Cons**: dos pozas de una misma celda no pueden tener niveles distintos. La hembra no puede elegir entre celdas vecinas.
*   **Reason for Rejection**: Rejected by author: el índice de 1 km no separa hábitat temporal de permanente, y la hembra no puede ver criaderos a 1 km.

### Alternative B: Subcelda de 10 m² con remuestreo

*   **Pros**: finura de 3 m de lado, más cerca del tamaño de algunos criaderos pequeños.
*   **Cons**: el dato de origen es de 10 m. Remuestrear da el mismo píxel repetido, sin precisión nueva. Multiplica la memoria por 10.
*   **Reason for Rejection**: Rejected by author: multiplica la memoria por 10 sin aportar información.

### Alternative C: Balance de agua por celda

*   **Pros**: una sola cuenta por celda, con menos memoria.
*   **Cons**: dos pozas de una misma celda no pueden tener niveles distintos, aunque tengan profundidades distintas.
*   **Reason for Rejection**: Rejected by author: la diferencia entre pozas de una misma celda es el objetivo del plan.

### Alternative D: Índice de búsqueda a 10 m

*   **Pros**: resolución más fina para buscar criaderos.
*   **Cons**: ocupa unos 410 MB y es más lenta que la rejilla de 60 m (coste medido).
*   **Reason for Rejection**: Rejected by author: no es más rápida, y el radio de 60 m ya cubre unos 9 bins de la rejilla de 60 m.

### Alternative E: Probabilidades por tipo de terreno en cada subcelda

*   **Pros**: recupera la mezcla de tipos dentro de la subcelda.
*   **Cons**: unos 26 GB en Ghana y 0,2 GB en Accra, sin cambiar el resultado de forma apreciable.
*   **Reason for Rejection**: Rejected by author: se usa la clase dominante. El disco pesa más que la mezcla dentro de la subcelda.

### Alternative F: Estado dinámico guardado en disco

*   **Pros**: permite revisar cualquier día después de la corrida.
*   **Cons**: un estado diario por subcelda ocupa 1,6 TB al año en Ghana.
*   **Reason for Rejection**: Rejected by author: el estado se calcula en memoria por AOI, y se escriben solo agregados.

### Alternative G: Canal Parquet entre ingest y ABM

*   **Pros**: desacopla el ingest del ABM y deja los datos auditables.
*   **Cons**: añade un punto de comunicación nuevo, con su coste de arranque y su contrato. Ghana alcanza 1,4 TB al año con filas por subcelda.
*   **Reason for Rejection**: Rejected by author: añade complejidad que no existía. El ABM ya lee NetCDF del ingest.

### Alternative H: Mapas por subcelda y series a demanda

*   **Pros**: permite focalizar intervenciones y validar el modelo con campo.
*   **Cons**: usos nuevos que el sistema no tiene hoy.
*   **Reason for Rejection**: Rejected by author: se podrán añadir después, si hacen falta.

### Alternative I: Distancia a cauces en la elección de la hembra

*   **Pros**: refleja que los criaderos grandes se concentran cerca de los cauces.
*   **Cons**: necesita una red hidrográfica que el proyecto no tiene. Rompe la regla de que la elección no depende de la distancia a un punto.
*   **Reason for Rejection**: Rejected by author: la elección de la hembra no usa distancia a puntos fijos.

### Alternative J: DEM guardado o preprocesado

*   **Pros**: permitiría calcular profundidades a partir de la topografía.
*   **Cons**: el DEM disponible tiene 30 m de píxel, no cubre la franja norte de Ghana y tiene un error vertical de unos 6 m. Una profundidad de decenas de centímetros queda por debajo del error.
*   **Reason for Rejection**: Rejected by author: se usa un valor sorteado por subcelda, sin DEM.

### Alternative K: Umbral de lluvia para el rebose

*   **Pros**: es el mecanismo del motor actual (40 mm por día).
*   **Cons**: el umbral no tiene fuente verificada para Ghana, y no distingue profundidades de poza.
*   **Reason for Rejection**: Rejected by author: el rebose depende de la profundidad de cada poza, con pérdida por evento.

### Alternative L: Capacidad por tipo de hábitat o única

*   **Pros**: menos parámetros.
*   **Cons**: pierde la diferencia entre especies, que ya existe en los pesos del motor.
*   **Reason for Rejection**: Rejected by author: la capacidad va por especie y por poza.

### Alternative M: Temperatura o cobertura dentro de la capacidad

*   **Pros**: menos módulos.
*   **Cons**: la temperatura ya afecta al desarrollo larvario, y contarla dos veces lo duplica. Los efectos publicados de la cobertura son de supervivencia, no de capacidad.
*   **Reason for Rejection**: Rejected by author: cada factor entra en un solo parámetro.

### Alternative N: Competencia log-lineal en lugar de Beverton-Holt

*   **Pros**: forma simple, con pendiente publicada en log-odds.
*   **Cons**: Beverton-Holt ya es infracompensatoria, y con capacidad por poza depende de la densidad. El cambio no añade forma nueva.
*   **Reason for Rejection**: Rejected by author: se mantiene Beverton-Holt.

### Alternative O: Calibrar la competencia con Muriu 2013

*   **Pros**: ofrece tres puntos de pupación para ajustar.
*   **Cons**: con `s0` fijo, Beverton-Holt no reproduce esos puntos. El texto completo no se pudo leer.
*   **Reason for Rejection**: Rejected by author: se retira la calibración. `s0` y `α` quedan como estimaciones propias.

### Alternative P: Búsqueda de la hembra por ley de viaje hacia un punto

*   **Pros**: ya está escrita en el plan vigente (§4).
*   **Cons**: obliga a la hembra a viajar hacia un destino. La biología del modelo es de percepción aleatoria hasta encontrar criadero.
*   **Reason for Rejection**: Rejected by author: la hembra se mueve hasta percibir una poza.

## Detailed Implementation Plan

### Target Files to Create/Modify

#### Configuración y contrato

**1. `mal-core/config/model_constants.yaml` (Modify)**
*   **Tipo:** configuración del motor.
*   **Qué cambia:** se añaden `larva_capacity_per_m2` y `shade_survival_sensitivity` en cada bloque de especie (los cuatro, con valores `[EP]`; `gambiae_ss` con la nota de dato no publicado). Se añaden `factor[tipo]` y `depth_max` por tipo de hábitat, con log-uniforme 10–300 mm para los pluviales. Se añade la fórmula de evaporación de M14 como constantes `[EP]`. Se retiran `wash_threshold_mm`, `wash_fraction_max`, las claves `desicc_*`, `pluvial.rain_scale_mm`, `pluvial.dry_memory_days` y `k_ref`. Se sube `version`.
*   **Por qué:** cada parámetro del motor debe tener su valor y su fuente en el YAML. Lo que sale es lo que el nuevo diseño sustituye.

**2. `mal-core/src/mal_core/abm/include/mal_abm_fast/config.hpp` (Modify)**
*   **Qué cambia:** los campos de la estructura de configuración se alinean con las claves nuevas del YAML. Salen `wash_threshold_mm`, `wash_fraction_max`, `desicc_*` y `k_ref`. Entran `larva_capacity_per_m2` por especie, `shade_survival_sensitivity`, `factor` y `depth_max` por tipo.
*   **Por qué:** la configuración en C++ tiene que coincidir con el YAML, o la carga falla.

**3. `mal-core/src/mal_core/abm/include/mal_abm_fast/wire.hpp` (Modify)**
*   **Qué cambia:** se sube la versión del contrato de estado y se declaran las estructuras de poza (`PoolState`, con identificador, subcelda, tipo, área, profundidad máxima, nivel de agua y posición). Se retiran las estructuras por parche que el plan sustituye.
*   **Por qué:** el contrato de estado es el punto de acuerdo entre módulos.

**4. `mal-core/src/mal_core/abm/tests/test_config.cpp` y `test_config_engine_golden.cpp` (Modify)**
*   **Qué cambia:** las pruebas de carga reflejan las claves nuevas. Se regenera el golden de configuración.
*   **Por qué:** la configuración nueva debe cargarse igual que la anterior, con los mismos errores para claves que faltan.

#### Motor: pozas, agua y competencia

**5. `mal-core/src/mal_core/abm/include/mal_abm_fast/pool_registry.hpp` y `src/pool_registry.cpp` (Create)**
*   **Tipo:** módulo nuevo.
*   **Qué hace:** genera las pozas de cada subcelda al arrancar, a partir de la clase dominante y de la semilla de la subcelda. Mantiene la cuenta de agua de cada poza cada día: nivel, rebose y pérdida de larvas por fase. Guarda los datos en arreglos planos, indexados por poza.
*   **Pseudocódigo:**
```text
para cada subcelda con clase pluvial o persistente:
    n = binomial_negativa(media = n_base × f_lluvia(z_inicial) si clase en tipos pluviales,
                          dispersión = k)
    para i en 1..n:
        pool.area = area_por_tipo[tipo]
        pool.depth_max = log_uniforme(10, 300) si pluvial; sin tope si persistente
        pool.pos = uniforme(subcelda)
cada día:
    nivel = min(nivel + lluvia − evap(T), depth_max)
    si (nivel_sin_tope > depth_max): rebose → pérdida de larvas por fase (Paaijmans)
```
*   **Por qué:** es el módulo que da a cada poza su agua propia. Sustituye la activación binaria por parche.

**6. `mal-core/src/mal_core/abm/include/mal_abm_fast/pool_search_index.hpp` y `src/pool_search_index.cpp` (Create)**
*   **Tipo:** índice espacial.
*   **Qué hace:** rejilla de bins de 60 m con las pozas que tienen agua ese día. Se reconstruye cada día al cambiar el estado de las pozas. Responde a la consulta "pozas con agua a menos de 60 m de (x, y)".
*   **Por qué:** sin índice, cada micropaso recorre todas las pozas del AOI. El coste medido justifica la rejilla de 60 m y descarta la de 10 m.

**7. `mal-core/src/mal_core/abm/include/mal_abm_fast/aquatic_stress.hpp` (Modify)**
*   **Qué cambia:** sale `washout_fraction`, que dependía del umbral de 40 mm. Entran el rebose por evento y la desecación por balance. Se mantiene `vulnerable_instar_max`.
*   **Por qué:** el rebose ya no depende de un umbral de lluvia, sino de la profundidad de la poza.

**8. `mal-core/src/mal_core/abm/include/mal_abm_fast/habitat_availability.hpp` (Modify)**
*   **Qué cambia:** `k_habitat(s, cell_area_km2)` sale. La capacidad pasa a calcularse por poza: `K = larva_capacity_per_m2[especie] × área`.
*   **Por qué:** la capacidad ya no es una propiedad de la celda.

**9. `mal-core/src/mal_core/abm/include/mal_abm_fast/aquatic_cohort_bank.hpp` y `src/aquatic_cohort_bank.cpp` (Modify)**
*   **Qué cambia:** la clave de cohorte pasa de `(cell_id, mother_id)` a `(pool_id, mother_id)`. La competencia Beverton-Holt se aplica por poza, con la capacidad de la poza. La mortalidad por rebose se aplica como evento por poza, con la tasa por fase.
*   **Por qué:** la cohorte pertenece a la poza donde se pone el huevo.

**10. `mal-core/src/mal_core/abm/include/mal_abm_fast/oviposition_seeking.hpp` y `src/oviposition_seeking.cpp` (Modify, reescritura parcial)**
*   **Qué cambia:** la búsqueda deja de calcular la atracción por distancia entre centros de celda. Pasa a consultar el índice de pozas con agua a menos de 60 m, y a elegir por señal (tipo de hábitat, larvas conspecíficas en la poza, atracción `potencial × exp(−d/50)`). Se mantienen el umbral de 0,3 y `min_attraction`.
*   **Por qué:** es la parte que cambia la decisión de dónde pone la hembra.

**11. `mal-core/src/mal_core/abm/src/host_cascade.cpp` (Modify)**
*   **Qué cambia:** en cada micropaso de movimiento, la hembra consulta la búsqueda de pozas además de la de personas, según el orden de la cascada.
*   **Por qué:** la percepción de criaderos ocurre mientras la hembra se mueve, igual que la de personas.

**12. `mal-core/src/mal_core/abm/src/coordinator.cpp` y `include/mal_abm_fast/coordinator.hpp` (Modify)**
*   **Qué cambia:** sale la activación binaria de parches (`twi > 8 y rain > 15`). La activación pasa a ser el nivel de agua de cada poza.
*   **Por qué:** esa regla es la que el balance por poza sustituye.

**13. `mal-core/src/mal_core/abm/src/engine.cpp` (Modify)**
*   **Qué cambia:** al arrancar, crea el registro de pozas. Cada día, en este orden: forzamiento, cuenta de agua, reconstrucción del índice, movimiento y búsqueda, cohortes, salidas.
*   **Por qué:** el orden importa. Las hembras no deben buscar pozas que todavía no tienen su agua del día.

**14. `mal-core/src/mal_core/abm/src/mosquito_submodel.cpp` (Modify)**
*   **Qué cambia:** la puesta registra la poza elegida y la posición de la madre dentro de la subcelda. La emergencia usa esa posición.
*   **Por qué:** es el criterio de la aserción A del plan vigente (emergencia en la posición de la madre).

**15. `mal-core/src/mal_core/abm/src/seeding.cpp` y `include/mal_abm_fast/seeding.hpp` (Modify)**
*   **Qué cambia:** se añade la derivación de semilla por subcelda, a partir de la semilla de corrida y del identificador geográfico entero de la subcelda, con un generador determinista en C++.
*   **Por qué:** el paisaje tiene que ser el mismo aunque cambie la bbox. Python no se usa para esto.

**16. `mal-core/src/mal_core/abm/src/env_reader.cpp` y `include/mal_abm_fast/env_reader.hpp` (Modify)**
*   **Qué cambia:** el lector acepta la capa estática (clase dominante en 4 bits por subcelda) además del forzamiento diario, ambos en NetCDF.
*   **Por qué:** el ABM ya lee NetCDF de entorno. Se amplía el mismo mecanismo.

**17. `mal-core/src/mal_core/abm/src/output_contract.cpp` y `include/mal_abm_fast/output_contract.hpp` (Modify)**
*   **Qué cambia:** las salidas pasan a agregados por unidad administrativa, con las columnas del contrato. Sale cualquier salida por parche.
*   **Por qué:** es lo que mantiene el disco en el orden de lo que hay hoy.

**18. `mal-core/src/mal_core/abm/src/viz_tx.cpp` (Modify, mínimo)**
*   **Qué cambia:** el punto de oviposición se dibuja por poza, en lugar de por celda. Sin mapas nuevos.
*   **Por qué:** la visualización existente debe seguir funcionando con el nuevo registro.

#### Pruebas del motor

**19. `mal-core/src/mal_core/abm/tests/test_pool_water.cpp` (Modify)**
*   **Qué cambia:** las pruebas de agua pasan a casos por poza: llenado, equilibrio (lluvia igual a evaporación), secado y rebose por evento.
*   **Por qué:** el módulo de agua cambia de unidad.

**20. `mal-core/src/mal_core/abm/tests/test_oviposition.cpp` (Create)**
*   **Qué cambia:** pruebas de búsqueda: pozas a menos de 60 m, pozas secas no elegibles, elección por señal, y caso en que no hay ninguna poza (la hembra sigue buscando, y expira a los 7 días).
*   **Por qué:** es la parte nueva del comportamiento.

**21. `mal-core/src/mal_core/abm/tests/test_seeding.cpp` y `test_scenario_seeding.cpp` (Modify)**
*   **Qué cambia:** pruebas de que la semilla por subcelda no depende de la bbox, y de que dos corridas con la misma semilla son idénticas.
*   **Por qué:** es el criterio de reproducibilidad del plan.

**22. `mal-core/src/mal_core/abm/tests/test_env_reader.cpp` (Modify)**
*   **Qué cambia:** pruebas de lectura de la capa estática por subcelda.

**23. Golden de corridas (`mal-core/src/mal_core/abm/tests/golden/`) (Regenerate)**
*   **Qué cambia:** se regeneran los goldens después del cambio de contrato, y se documenta por qué cambian.

#### Python: descarga, ingest y orquestación

**24. `mal-commonlib/src/mal_commonlib/data/loaders/dynamic_world.py` (Modify)**
*   **Qué cambia:** se añade un camino de escala de 10 m que exporta la clase dominante por subcelda desde Google Earth Engine. El camino de 100 m y 1 km se mantiene para compatibilidad.
*   **Por qué:** hoy el cargador solo llega a 1 km.

**25. `mal-core/src/mal_core/ingest/daily_nc.py` y `ingest/env.py` (Modify)**
*   **Qué cambia:** el ingest escribe la capa estática por subcelda como NetCDF, junto al forzamiento diario que ya escribe.
*   **Por qué:** es la entrada del ABM.

**26. `mal-core/src/mal_core/abm/wrapper.py` (Modify)**
*   **Qué cambia:** `run_abm_from_manifest` pasa al binario la ruta de la capa estática, y valida que existe.
*   **Por qué:** el ABM necesita saber dónde está la capa.

**27. `mal-core/src/mal_core/download/manifest.py` y `download/registry.py` (Modify)**
*   **Qué cambia:** el manifiesto registra la capa estática de 10 m como dato obligatorio para el ABM. El registro declara el nuevo cargador.
*   **Por qué:** así la validación de completitud la cubre.

#### Descarga común en Python

**28. `mal-commonlib/src/mal_commonlib/download/fetch.py` (Create)**
*   **Tipo:** módulo común en Python.
*   **Qué hace:** descarga varias URLs en paralelo con `concurrent.futures.ThreadPoolExecutor` sobre `requests`. Los reintentos salen de `urllib3.util.Retry`, montado en una sesión. Define rutas de salida estables, cabeceras comunes y la conversión de coordenadas con `pyproj`, que ya es dependencia.
*   **Por qué:** centraliza lo que hoy se repite en los cargadores, sin dependencias nuevas.

**29. `mal-commonlib/tests/test_download_fetch.py` (Create)**
*   **Qué hace:** pruebas de reintentos, de descargas en paralelo y de rutas, con un servidor local de prueba.
*   **Por qué:** el módulo común es el único punto de cambio de la descarga, así que tiene que estar probado.

**30. Cargadores de Python que repiten la lógica de descarga (Modify)**
*   **Qué cambia:** `chirps.py`, `worldpop.py`, `jrc_gsw.py` y los demás cargadores delegan la descarga en `fetch.py`.
*   **Por qué:** elimina el código repetido.

#### Documentación

**31. `docs/concepts/abm/` y `docs/concepts/download/download.tex` (Modify)**
*   **Qué cambia:** los documentos conceptuales describen las pozas, el balance, la búsqueda y las entradas nuevas. Los valores se generan desde el código (`tools/gen_concepts_values.py`).
*   **Por qué:** el reglamento del proyecto exige que un cambio de forma de una etapa se documente en el mismo cambio.

**32. `docs/plans/in-process/individualization-and-movement.md` (Modify, al final)**
*   **Qué cambia:** se marca como sustituido en los pasos 7, 8, 9 y 11, con enlace a este plan.
*   **Por qué:** dos planes vivos con pasos contradictorios son la causa habitual de deriva.

### Verification Plan

*   **Compilación:** `cmake` del ABM sin errores, y `uv sync --all-packages`.
*   **Pruebas unitarias del motor:** `test_pool_water`, `test_oviposition`, `test_seeding`, `test_env_reader`.
*   **Pruebas de Python:** `cd mal-core && uv run pytest tests -k scoring -v`, y las pruebas del wrapper del ABM.
*   **Reproducibilidad:** dos corridas con la misma semilla producen salidas idénticas, byte a byte.
*   **Escala y memoria en Accra:** corrida de prueba de 30 días con 10⁵ hembras. Hay que medir pico de memoria y tiempo, y compararlos con las estimaciones del plan.
*   **Disco:** la salida de un año en Ghana debe quedar en el orden de 10 GB.
*   **Estática:** comprobar que la capa estática de Ghana ocupa unos 2,1 GB en nibble, y que Accra ocupa 17 MB.
*   **Calidad:** `ruff check` sobre Python, y linting de C++ del proyecto.
*   **Coherencia de documentos:** la revisión de coherencia del proyecto no encuentra diferencias entre los documentos conceptuales y el código.

### Alternative Q: Descarga en Rust (librería `mal-io`)

*   **Pros**: ejecución más rápida del código de descarga, si el cuello de botella fuera el CPU.
*   **Cons**: un lenguaje más en la descarga. Un binario que Python llama como subproceso. Mantener dos caminos de descarga mientras se migra.
*   **Reason for Rejection**: Rejected by author: la descarga es casi toda espera de red, y `requests` con hilos ya usa el proyecto. La ganancia de Rust es pequeña frente a un módulo común en Python.

## Apéndice A: política de evidencia y registro de fuentes

**Regla.** Una cifra se usa solo si está verificada en el texto completo o en el resumen de la fuente primaria, y sostiene una dinámica que el modelo implementa. Si una dinámica no tiene cifra verificada, su parámetro es `[EP]`, sin cifra citada. Las cifras no accesibles o no corroboradas no se usan. El modelo es de *Anopheles*: los registros de *Aedes* y *Culex* no entran.

**Fuentes que se usan:**
*   **Paaijmans et al. 2007** (*An. gambiae*, Kenia; texto completo). Arrastre por lluvia: L1 11,4 % y L4 3,4 % por noche. Las cifras de 17,5 % y 4,8 % incluyen mortalidad natural y no se usan.
*   **Gimnig et al. 2002** (*An. gambiae*, Kenia; resumen). +0,020 días de desarrollo y −0,74 µg de peso por larva adicional.
*   **Gimnig et al. 2002, dato no publicado** (0,13 larvas/cm² de densidad media de campo). Excepción marcada: se usa como prior `[EP]` de la capacidad de *gambiae*, con la nota "no publicado; no verificable".
*   **Okal et al. 2013**. Mecanismo de atracción por penacho de vapor. El valor de 50 m es prior de ingeniería.
*   **Bayoh & Lindsay 2003**. Ya está en el motor (temperatura del desarrollo).
*   **Mwingira et al. 2020**, **Kemibala et al. 2026**. Base cualitativa de la preferencia de la hembra.
*   **Evaporación de M14** (FAO, climatología). Fórmula de referencia, sin validar para Ghana.

**Fuentes que se retiran:** Muriu 2013 (texto completo no disponible; su calibración no es posible con Beverton-Holt y `s0` fijo), Tuno 2005, Munga 2006 y 2007, Tchuinkam 2011, HYDREMATS (Bomblies 2009), Niain'ny 2023, Benedum 2018, Seidahmed 2016, Imbahale 2011, Bukhari 2010, Paaijmans 2009 y las de *Aedes* y *Culex*.

**Correcciones aplicadas.**
*   Muriu: el valor 0,59 era un derivado mal calculado; no se usa.
*   Paaijmans: las dos cifras (11,4 y 17,5) son distintas en significado; solo se usa el arrastre.
*   Benedum 2018: los coeficientes 0,56 y 0,20 aparecen solo en una figura; no se usan.

**Estado de la verificación.** El registro original tenía 63 entradas. La segunda pasada revisó 58: 13 corroboradas en texto completo, 18 en resumen, 6 no corroboradas, 13 no accesibles, 1 DOI incorrecto y 7 sin consultar. Los cinco registros que faltaban eran de *Aedes* o *Culex*. El fichero de verificación completo está fuera del repo, en el scratchpad de la sesión de trabajo. Si quieres conservarlo, hay que copiarlo a `papers/`.

## Apéndice B: costes medidos y estimados

*   **Densidad de pozas.** Con las fracciones de Dynamic World del repo, Accra tiene unas 0,735 pozas sorteadas por subcelda en la estación húmeda y 0,42 en la seca. Con 3,4·10⁷ subceldas, eso son unos 25 millones de pozas sorteadas en húmeda. **Esa es la cifra total, no las pozas con agua.** El porcentaje de pozas con agua (30 % en húmeda, 5 % en seca) es un supuesto no medido.
*   **Índice de búsqueda.** Rejilla de 60 m: 11 MB, consulta de unos 6 µs, reconstrucción diaria de unos 10 s (medido, con ruido de ±30 %). Rejilla de 10 m: 410 MB, sin ganancia. Sin índice, la búsqueda es inviable con más de unas pocas hembras.
*   **Memoria en Accra.** Capa estática en nibble: 17 MB. En float32: 137 MB. Nivel de agua en u8: 34 MB (f16: 68 MB). Pozas con agua en húmeda: 0,5 a 0,75 GB (estimado).
*   **Disco en Ghana.** Capa estática en nibble: 2,1 GB. Salidas agregadas: unos 1,2 MB al año. Objetivo total: unos 10 GB al año.
*   **Descartado por disco.** Una fila por subcelda para la capa estática (161 GB al año), salida diaria por subcelda (1 156 GB al año) y estado de pozas por fila (68 GB al año). Total: unos 1,4 TB al año en Ghana.
*   **Canal Parquet entre ingest y ABM (descartado).** Medido con pyarrow: 14 GB al año y 3 minutos de CPU en Accra. Con la estática por fila, Ghana llega a 1,4 TB al año.
*   **Población de hembras.** Estimación de capacidad del motor: unas 8·10⁵ en Accra (rango de 3·10⁵ a 1,6·10⁶) y unas 10⁸ en Ghana. Es un techo teórico, no una observación. El dato de 122 adultos en Accra no es de campo: es la población sembrada en el día 0 de una corrida. Costantini et al. 1996 dan entre 150 000 y 350 000 hembras en una aldea de Burkina Faso, sin área conocida.
*   **Límite de corrida.** Con un núcleo y un año simulado en 24 horas, la búsqueda aguanta unas 5 600 hembras en húmeda y 13 800 en seca.

## Apéndice C: orden de implementación

1.  Contrato: versión del motor y formato NetCDF de la capa estática y del forzamiento diario.
2.  Política de evidencia en `model_constants.yaml`: quitar cifras no verificadas, marcar `[EP]` y comentar la fuente que falta.
3.  Exportador de Dynamic World a 10 m desde Google Earth Engine (Python).
4.  Capa estática en nibble, en el ingest, y lectura en el ABM.
5.  Índice de búsqueda de 60 m.
6.  Cuenta de agua por poza, con rebose por evento.
7.  Capacidad por poza y Beverton-Holt por poza.
8.  Búsqueda de la hembra y reemplazo del paso 9 del plan vigente.
9.  Reemplazo de los pasos 7 y 8 del plan vigente, y coherencia con el paso 11.
10. Salidas agregadas por unidad administrativa.
11. Revisión Goldfish del plan antes de implementar.

## Apéndice D: preguntas abiertas que pasan al plan

*   **Porcentaje de pozas con agua.** El 30 % en húmeda y el 5 % en seca son supuestos. Hay que medirlos o fijarlos como prior `[EP]` con nota.
*   **Validación de la población de hembras** frente a campo, con el área de la aldea de Costantini. Se corrobora al terminar este plan.
*   **Población que se hunde entre estaciones.** Fuera de alcance de este plan; se estudiará por separado.

*Drafted with EGM*
