# Rendimiento del ABM de mosquitos con miles de millones de individuos

*   **Estado:** en ejecución. Hecho en el motor (2026-12-01): fase 1 completa, parte exacta de las fases 2 y 3, y un cambio exacto del sorteo binomial. Sin hacer: el resto de las fases 2 y 3, la fase 4 (salto) y la 5 (GPU, solo diseño). Ver «Ejecución».
*   **Fecha:** 2026-12-01. **Rama:** `sim/charcas-individuales` (posterior al cierre del plan de charcas).
*   **Máquina:** Apple M1 Pro, 8 núcleos de rendimiento y 2 de eficiencia, GPU de 16 núcleos, 32 GB.
*   **Ámbito:** `mal-core/src/mal_core/abm`.
*   **Sustituye** a la versión anterior de este documento (opciones R1 a R11 y análisis inicial), que queda en la historia de git.

## Reglas que fija el autor

1.  **Habrá miles de millones de adultos.** La escala no se reduce.
2.  **Cada mosquito adulto sigue siendo un individuo.** Nada de contadores de machos o de hembras, ni super-individuos. (Huevos, larvas y pupas ya son conteos por charca en el modelo actual; eso no se toca.)
3.  **No cambian las bases lógicas:** mismas reglas, ecuaciones y probabilidades.
4.  Se puede replantear **cómo se calcula** el movimiento (sumar pasos en un vector en vez de recorrer micro-pasos).

Cada propuesta lleva una etiqueta de identidad:

*   **Idéntica:** las salidas son iguales byte a byte.
*   **Mismo resultado salvo redondeo.**
*   **Aproximación validada:** la distribución se comprueba contra el código actual con criterios fijados antes.

Y una de evidencia: **Probado** (prototipo ejecutado y comparado), **Calculado** (aritmética sobre medidas) o **Sin probar**.

## Para decidir

| # | Decisión | Recomendación | Si no se decide |
|---|---|---|---|
| 1 | **Viento.** La búsqueda de huésped se bloquea con ERA5 **a 100 m** (mediana 3,95 m/s) para una hembra que vuela a 0,34 m/s. El 59 % de los micro-pasos de rastreo no avanzan. Revisarlo aparte: es un cambio del modelo y necesita tu aprobación expresa. Las fases 1 a 3 no dependen de él; la calibración del salto (fase 4), sí. | Las fases 1 a 3 siguen igual; el salto se calibra sobre un viento que quizá cambie. |
| 2 | ¿Se acepta el **salto olfativo** (aproximación validada, fase 4)? | Sí, detrás de un interruptor y solo si supera la puerta de utilidad, que hoy **no** supera. | Quedan las fases 1 a 3, sin ningún cambio de resultados. |
| 3 | ¿Qué **tiempo por año simulado** se quiere con 10⁹ adultos? | Fijarlo tras la fase 3. | No hay criterio para decidir sobre GPU o varias máquinas. |
| 4 | ¿Se acepta **guardar la posición cuantizada** (error ≤ 8 mm)? | No hace falta para 10⁹. Solo si se quiere margen sin otra máquina. | Se guardan los valores completos. |
| 5 | ¿Se aprueba que la **GPU** dé resultados solo estadísticamente iguales (fp32)? | Decidir con un prototipo del rastreo. | No se hace GPU. |

## Resumen

*   **Hoy 10⁹ adultos no caben:** 77 GB solo de campos (91 B por adulto medidos en memoria residente) en una máquina de 32 GB.
*   **Paralelizar la búsqueda sin cambiar resultados funciona** (probado con una réplica): salidas idénticas; 7,6 veces más rápida en 8 hilos en el banco sintético. Con varias réplicas hay dos fallos previos que arreglar antes (fase 1).
*   **Saltar los bucles visuales funciona** (probado): mismo resultado salvo redondeo, 1,24 veces en la búsqueda.
*   **Sumar los pasos olfativos en saltos es equivalente en población** (probado con 200 semillas), pero aún gana poco (1,5 veces adicional).
*   **No existe «un solo movimiento»** que respete las reglas: la hembra se reorienta hacia la persona al acercarse. Lo posible son unos pocos saltos y pasos sueltos al final.
*   **Empaquetar cada individuo** permitiría 10⁹ en unos 18 a 20 GB (calculado, sin probar).

## Ejecución (2026-12-01)

Cada cambio se comprobó con `tools/abm_regression.py` (4 casos, salidas comparadas byte a byte con 1, 4 y 8 hilos; la referencia está en `mal-core/src/mal_core/abm/tests/golden/`), con `ctest` (322 de 322) y con Accra a 180 días, con y sin transmisión (hashes `716648c4d4576965` y `7787cc20ad652cd3`, iguales antes y después). `pytest`: 756 pasan y 1 falla (`test_state_loader_fallback_and_shape`, anterior a este trabajo).

| Cambio | Identidad | Resultado |
|---|---|---|
| 1.0 Prueba de regresión versionada; contador de transmisión propio de cada motor (con 4 réplicas en paralelo cambiaban los registros); contadores de depuración por hilo | Arregla un fallo previo | La regresión detectó el fallo antes de arreglarlo |
| 1a Búsqueda en dos pasadas, vuelos en paralelo | Idéntica | Mismas salidas con 1, 4 y 8 hilos |
| 1b Banda visual en forma cerrada | Salvo redondeo: 11 de 360 filas del rastro de referencia difieren en ≤3·10⁻¹¹; mismas personas picadas y mismos micro-pasos | El valor de referencia de `test_exploration.cpp` se actualizó y explica la diferencia |
| Heading normalizado solo al leerse; límites del dominio y viento por fase calculados una vez; logaritmos enteros de la rama BINV en tabla | Idéntica | |
| 2 Índice del registro de picaduras por (celda, huésped) | Idéntica | |
| 3 (parte exacta) Quitar `development_progress`, `aquatic_stage`, `larval_instar`, `species_id`; `row`, `col`, `stage_age`, contadores gonotróficos y `days_searched` a 16 bits; `feeding_success` a un byte | Idéntica | 77 → 55 B de campos por adulto; una rejilla de más de 32767 celdas por lado se rechaza |
| Sorteo binomial: con p > 0,5 se recorre la CDF desde el extremo corto, con el mismo número aleatorio | Igual salvo un u a un redondeo de un escalón: 4·10⁶ sorteos comparados sin una diferencia; salidas idénticas | El banco acuático pasó del 47 % al 5 % del día |
| Revertido: no registrar eventos de picadura sin transmisión | — | La regresión mostró que el parquet de depuración también los lee |

**Velocidad (Accra, 180 días, 10 hilos, medida con la máquina libre).**

| | Antes | Ahora |
|---|---|---|
| Sin transmisión | 26,5 s | 6,9 s (3,8 veces) |
| Con transmisión | 33,9 s | 14,2 s (2,4 veces; la transmisión sigue en serie) |

**Año completo de Accra** (enero a diciembre de 2024, siembra uniforme, lluvia CHIRPS 2.0, GIF cada 3 días): **1 725 s (29 min)**, 13,2 GB de pico, 6,1·10⁹ adultos-día. Estimación de la corrida anterior al trabajo, por extrapolación: varias horas y no cabía en memoria. La población llegó a 1,24·10⁸ adultos el día 354, pero con un viento erróneo (ver abajo).

**Año completo de Accra con el viento de todo 2024** (ERA5 100 m, 1 464 pasos, bajado con el backend de Earth Engine y alineado por fecha): **1 260 s (21 min)**, 1,5 GB de pico, 3,8·10⁸ adultos-día. La población llega a un máximo de 8,1·10⁶ adultos el día 357, quince veces menos que con viento cero: el viento real saca mosquitos del área. El GIF está en `runs/charcas_gifs/accra_2024_anual_viento_real.gif` (no versionado).

**Hallazgos que no son de rendimiento**

*   **Viento de Accra (resuelto).** El archivo cubría solo junio de 2024 y el motor lo indexaba por día de simulación: una corrida desde enero usaba viento de junio 30 días y viento cero el resto. Ahora el motor lee `valid_time` y alinea por fecha (`wind_field.cpp`, prueba `test_wind_field`); fuera del rango del archivo avisa y usa cero. Con un año de ERA5 la población máxima de Accra baja de 1,24·10⁸ a 8,1·10⁶: el crecimiento descontrolado de la corrida anterior era en buena parte un artefacto del viento cero. El archivo de `data/` sigue siendo el de junio; la copia de un año está solo en la carpeta de pruebas.
*   **Perfil con 4·10⁶ adultos** (motor actual, hilo principal): búsqueda de huésped 58 %, búsqueda de charca 12 %, mortalidad 7 %, banco acuático 5 %, resto 18 %.

**No hecho y por qué**

*   Fase 2: suma de huevos por charca (el orden de las sumas puede cambiar el último bit de `p` y, con él, sorteos: no se puede asegurar la igualdad), persona más cercana con salida temprana (ganancia pequeña en el perfil) e higiene del banco (no hace falta a esta escala).
*   Fase 3: empaquetado hasta 23/13 B, almacenamiento por bloques y paralelizar el resto del día con azar por individuo (cambia los números concretos; hay que validarlo). Con 55 B, 10⁹ adultos son ≈55 GB: aún no caben en 32 GB.
*   Fase 4: no se implementó. Es una aproximación y la puerta de utilidad (≥2 veces) no se cumple (1,5). Con los cambios exactos ya se cumple el objetivo de tiempo.
*   Fase 5: solo diseño (arriba).

## Lo medido

| Medida | Resultado |
|---|---|
| Checksum, 2·10⁵ adultos × 40 días, semillas 42 / 43 / 44 | `eed6f72890dbabb2` / `7d5f7bd0045943bc` / `ebcb584d8ef1342e` (80,7 a 82,7 s, pico 0,52 GB) |
| Coste de un vuelo, banco sintético (10⁶ y 10⁷ adultos) | ≈49 µs, lineal |
| Accra, AOI de prueba, 180 días, siembra uniforme | 676 613 vuelos; 90,6 % aterriza; 27,5 µs por vuelo; 0,122 vuelos por adulto-día |
| Micro-pasos de rastreo por vuelo | ≈500, el 59 % bloqueados por viento |
| Personas y charcas formadas en el AOI | 5,6 millones y 1,6 millones |
| Estado por adulto hoy | 25 vectores, 77 B de campos; 91 B medidos en memoria residente |

Las medidas de Accra usan una copia instrumentada del motor y los datos de prueba (lluvia CHIRPS 2.0, entre unos 4 000 y 166 000 adultos; media de 31 000). **No se ha medido nada con 10⁸ o 10⁹ adultos.**

## Fases

El orden va de lo que no cambia nada a lo que aproxima. Cada fase se cierra con sus pruebas.

### Fase 1. Paralelizar la búsqueda y cerrar la banda visual

**1.0. Requisitos previos** (*sin hacer*; verificados en el código):

*   **Prueba de regresión versionada.** Hoy los checksums salen de un banco que no está en el repositorio. Hace falta un script con las entradas fijadas (AOI sintético o de prueba, constantes, viento, semillas, días, orden de ejecución), el conjunto de salidas que se compara y los hashes de referencia guardados.
*   **Contador de transmisión compartido entre réplicas** (fallo previo). `TransmissionParams` copia un `shared_ptr` a un único contador, y `TransmissionModel::init` lo pone a cero (`transmission.cpp:62-68`, `main.cpp` bucle de réplicas). Cada motor necesita su propio contador.
*   **Contador de depuración global** `g_tdbg` (`mosquito_submodel.cpp:68`): pasarlo a la instancia o desactivarlo con réplicas en paralelo.

**1a. Búsqueda en dos pasadas.** *Probado.*

*   **Qué:** primera pasada en paralelo que calcula el vuelo de cada hembra (solo lee personas y viento, y usa su propio azar por `uid`, día y fase). Segunda pasada en serie, recorriendo el SoA en el mismo orden de hoy, que aplica picaduras, transmisión, registro y los contadores `n_attempts` y `n_feeds`. Lo que usa el generador compartido (búsqueda de charca, emergencia, viento de migración, mortalidad) sigue en serie y en su sitio.
*   **Resultado de un vuelo:** posición final, etapa de cascada, si aterrizó, persona y fase.
*   **Lotes:** de 10⁵ hembras (valor inicial, a ajustar): primera pasada del lote en paralelo, segunda pasada del lote en serie.
*   **Medido:** checksums idénticos a la línea base con 4 y 8 hilos. Accra con transmisión activada (566 picaduras infecciosas, 262 infecciones): 281 ficheros iguales. Búsqueda: 20,6 s con 1 hilo; 10,4 con 2; 5,2 con 4; 2,7 con 8; 2,4 con 10. Día completo del banco: 19,7 → 2,8 s.
*   **Trampa encontrada:** `main.cpp` corre las réplicas dentro de `omp parallel for`, así que la región interna queda con un solo hilo. Con `OMP_MAX_ACTIVE_LEVELS=2`, Accra pasa de 26,6 a 10,9 s en total con las salidas iguales.
*   **Reparto de hilos propuesto** (en `main.cpp`, sobre la opción `--threads` que ya existe): `omp_set_max_active_levels(2)`; réplicas en paralelo `min(n_rollouts, threads)`; cada motor recibe `max(1, threads / n_rollouts)` hilos para la búsqueda y los usa con `num_threads`. Con una réplica, todos van a la búsqueda.
*   **Consecuencia:** no hace falta cambiar el generador de azar ni el orden de las picaduras para paralelizar la búsqueda.

**1b. Banda visual en forma cerrada.** *Probado.*

*   **Qué:** en los últimos 0,485 m no hay azar: el rumbo es la recta a la persona. Se calcula de una vez cuántos pasos caben, o se consume el tiempo si el viento bloquea.
*   **Medido:** 55 combinaciones de distancia y viento × 20 000 vuelos sin ninguna diferencia; Accra idéntico en 5 semillas; búsqueda 1,24 veces más rápida.
*   **Identidad:** mismo resultado salvo redondeo (producto en vez de suma repetida). En las pruebas hechas no apareció ninguna diferencia. Requiere que el paso visual sea menor que el radio terminal; una anulación de escenario que lo rompa debe usar el bucle.

**Puerta de la fase** (1a y 1b se entregan por separado):

*   1a: `ctest`, `pytest` y la prueba de regresión **byte a byte**, con 1, 4 y 8 hilos, con transmisión activada y con 1 y 4 réplicas; TSAN sin avisos.
*   1b: la misma prueba; si apareciera una diferencia, debe explicarse como redondeo y aprobarla el autor.

### Fase 2. Quitar cuellos que a gran escala bloquean

*Sin probar; verificado leyendo el código.*

| Cambio | Por qué | Identidad |
|---|---|---|
| Índice denso `(celda, tipo)` en el registro de picaduras, conservando el orden de inserción | Hoy busca de forma lineal en cada picadura. | Idéntica |
| Lista compacta por picadura (solo lo que usa la transmisión), en el mismo orden; el evento completo solo si se pide el registro o el GIF | Los eventos **son** el camino de la infección y alimentan el GIF y el parquet: no se pueden eliminar, solo adelgazar. A 10⁹ son varios GB al día. | Idéntica si se conserva el orden |
| Sumar huevos por charca en vez de un lote por hembra | Evita ordenar ~10⁸ lotes. | Salvo redondeo: cambia el orden de las sumas en `resolve_arrivals` |
| Persona más cercana con salida temprana, con el mismo desempate | Menos lecturas de memoria; requisito para la GPU. | Idéntica |
| Higiene del banco acuático y de la emergencia (ordenaciones y mapas sin límite) | Costes que crecen más que lineal. | Idéntica |

**Puerta:** la prueba de regresión byte a byte en las filas idénticas; en la de los huevos, diferencias solo de redondeo, aprobadas por el autor.

### Fase 3. Memoria individual y resto del día en paralelo

*Calculado y sin probar. Es la fase que decide si 10⁹ caben.*

**Presupuesto por individuo sin perder valores:**

| Campo | Hembra | Macho |
|---|---|---|
| `uid` (identidad y clave de azar) | 8 B | 8 B |
| Posición (2 × fp32) | 8 B | — |
| Charca (campo nuevo y permanente: el macho no se mueve) | — | 4 B |
| Bits empaquetados (tabla siguiente) | 3 B | 1 B |
| Rumbo de exploración | 4 B | — |
| **Total** | **23 B** | **13 B** |

**Los 3 B de la hembra** (18 bits usados): estado 4, temporizador 3, días buscando 3, sexo 1, transmisión 2, ha completado un ciclo 1, etapa de cascada 3, rumbo válido 1. Los 3 bits de temporizador y de días buscando dependen de `starvation_days` = 7 y `timeout_days` = 7: la carga de la configuración debe rechazar valores que no quepan.

*   El progreso de incubación del parásito: en una tabla aparte para las expuestas (≈12 B por expuesta) o en línea para todas las hembras (27 B).
*   La charca elegida del día, la edad de escenario (`stage_age`, que los escenarios fijan y las salidas escriben) y el número de ciclos, si se quiere como dato, van en tablas aparte.
*   Se quitan campos constantes o derivados. Del número de ciclos la regla solo usa si es cero (`gonotrophic_cycle.hpp:149`).
*   **10⁹ adultos, mitad machos: ≈18 GB, y ≈20 GB con el parásito en línea** (calculado). Con `uid` de 5 B, 3 GB menos.
*   **Pico de memoria:** el SoA crece con `push_back` y al reasignar conviven la copia vieja y la nueva. Hace falta almacenamiento por bloques; si no, el pico puede acercarse al doble y 10⁹ no cabría.
*   Un `uid` de 32 bits no sirve: se agotaría en semanas.
*   **Antes de hacerlo:** revisar qué salidas leen cada campo (GIF, parquet de depuración, escenarios, métricas de charcas).
*   **Fuera de la cuenta, sin medir a esta escala:** personas, charcas, banco acuático, búferes del día y salidas.

**Resto del día en paralelo** (cambio de estado, mortalidad, emergencia, y compactación sin copia doble). Estas pasadas consumen un generador compartido, así que paralelizarlas exige **azar por individuo** (generador por contador). Eso cambia los números concretos una vez, sin cambiar probabilidades: *aproximación validada* contra la versión anterior.

**Identidad del empaquetado:** salvo redondeo. Hoy el salto por viento suma en `lon/lat` y recalcula la posición desde ahí (`mosquito_submodel.cpp:645-676`); sin esos campos hay que reproducir la misma regla. El parquet de depuración pierde o reconstruye columnas.

**Puerta:** salidas iguales salvo redondeo y las columnas de depuración declaradas; huella de memoria **y pico** medidos con 10⁸ adultos registrados; para el azar nuevo, equivalencia dentro de ±2 % en adultos, picaduras y puestas (semillas suficientes para esa potencia) e invariancia al número de hilos.

### Fase 4. Salto olfativo (prototipo; aproximación aún no validada)

*Probado en prototipo. **No supera todavía la puerta de utilidad** ni está validado con datos independientes de los usados para ajustarlo.*

**Qué es la «suma de vectores».** Lejos de la persona, la hembra da cientos de pasos casi iguales: mismo rumbo de referencia más una desviación aleatoria. Se sortea cuántos pasos de cada clase habría en un bloque de `k` (normal, cambio a un lado, cambio al otro, bloqueados por viento), el tiempo y el camino salen exactos, y el desplazamiento se sortea como la suma de esos vectores. Cerca de la persona se vuelve a los pasos sueltos. Las fórmulas están en el apéndice A.

**Medido** (ajuste η = 0,25, ε = 0,075 rad, mínimo 20 pasos):

| Prueba | Resultado |
|---|---|
| Población, 200 semillas, Accra 180 días | Adultos −0,15 % (intervalo del 90 %: −0,83 a +0,54 %); pico −0,27 %; nacimientos −0,16 %; fracción que aterriza igual. **Equivalente dentro de ±2 %.** |
| Micro-pasos por vuelo | 489 → 74 |
| Un vuelo aislado, 55 combinaciones × 20 000 | 54 dentro del ruido. La peor: persona a 15 m, viento a 115° y 2 m/s, +1,1 puntos de aterrizaje (ruido de la prueba: ≈1 punto). |
| Tiempo de búsqueda en Accra | 1,85 veces con la forma visual incluida (1,24); **1,5 veces adicional** |

**Lo que falta.**

*   La puerta fijada de antemano pide **≥ 2 veces adicionales**; hoy da 1,5. Hay margen en el coste de cada salto (dos cálculos de momentos y un binomial genérico), sin medir. Si tras optimizar no llega, **se descarta**.
*   La precisión por vuelo pedida (distancia de Kolmogorov ≤ 0,010) no se puede comprobar con 20 000 vuelos; hace falta repetirla con 10⁶ en la peor combinación.
*   Los límites η y ε se eligieron viendo estas pruebas. La validación final debe usar semillas, días y viento distintos.
*   Con ajustes más laxos (η = 0,5) la desviación sube a 4 puntos: el resultado **depende** del ajuste.

### Fase 5. GPU, y más memoria o máquinas

*Diseño. Sin implementar y sin medir; las ganancias son estimaciones.*

**5.0 Cuánto puede ganar.** Perfil del motor actual en la corrida anual de Accra con ≈4·10⁶ adultos (muestreo de 25 s, hilo principal): búsqueda de huésped 58 % del día, búsqueda de charca 12 %, mortalidad 7 %, banco acuático 5 %, resto 18 %. Una GPU que hiciera los vuelos en tiempo cero dejaría el día en el 42 % de hoy: **como mucho 2,4 veces**. Para más, hay que repartir también el resto del día entre hilos (varias pasadas consumen un generador compartido: haría falta azar por individuo, que cambia los números concretos una vez, no las probabilidades).

**5.1 Qué va a la GPU.** Solo la primera pasada de la búsqueda (`cascade_feeding_pass`, `fly`). La segunda pasada (picaduras, transmisión, registro) queda en CPU, en el orden actual. La interfaz ya existe en el código: un lote de hembras entra, un resultado por hembra sale.

| Dirección | Datos | Tamaño |
|---|---|---|
| Fijos por corrida | posiciones de personas (2 × fp32) y rejilla de casillas de 25 m (`bin_begin`, `bin_people`) | 5,6 M de personas: ≈45 MB de posiciones, ≈23 MB de índices y los inicios de casilla |
| Por día | viento por fase en la rejilla ERA5; parámetros de la especie | pequeño |
| Entrada por hembra | `uid`, posición | 16 B |
| Salida por hembra | posición final, etapa, fase de aterrizaje, persona | ≤24 B |

En el M1 la memoria es unificada: los búferes se comparten sin copia.

**5.2 Kernel (Metal).**

*   Un hilo de GPU por hembra, como máquina de estados (`exploración`, `rastreo`, `visual`, `terminado`) que avanza un número fijo de micro-pasos por despacho (valor inicial: 256).
*   Entre despachos se compactan las hembras que siguen volando: la duración de un vuelo va de unos pocos a ≈7 000 micro-pasos y sin compactar los grupos de hilos esperan al más largo.
*   Azar: el mismo flujo por `(uid, día, fase)` que en CPU (splitmix64 + xoshiro256**, todo enteros de 64 bits, disponibles en Metal).
*   Banda visual en la forma cerrada que ya está en el motor.
*   Persona más cercana: recorrido de las casillas dentro del radio, con el mismo desempate (la última en orden de casilla entre las equidistantes).

**5.3 Precisión.** Metal no tiene `double`. Las posiciones se guardan como casilla entera más desplazamiento fp32 dentro de la casilla (resolución mejor que 0,01 mm); con fp32 absoluto el paso a 60 km sería de ≈4 mm, frente a un paso visual de 13,5 mm. Las funciones trigonométricas en fp32 **no** dan los mismos bits que la CPU: la salida de GPU es una *aproximación validada*, nunca idéntica. Con CUDA y `double` tampoco sería idéntica (otra librería matemática).

**5.4 Interruptor.** `--flight-backend cpu|metal`, por defecto `cpu`. El backend se escribe en los metadatos de la corrida. Archivos nuevos: `src/gpu/flight_metal.mm`, `src/gpu/flight.metal`, y una interfaz `FlightBackend` extraída de `cascade_feeding_pass`; CMake compila la parte Metal solo en macOS.

**5.5 Orden de trabajo y puertas.**

| Paso | Contenido | Puerta para seguir |
|---|---|---|
| G1 | Interfaz `FlightBackend` con la CPU actual detrás | Regresión byte a byte |
| G2 | Prototipo del rastreo olfativo solo (persona ya fijada) | Reparto de resultados por vuelo igual al de CPU en las 55 combinaciones, dentro del ruido; ≥3 veces los 8 hilos |
| G3 | Exploración, activación y búsqueda de personas | Mismo criterio en vuelos completos |
| G4 | Integración y validación de población | 200 semillas, ±2 % en adultos, picaduras y puestas (apéndice B) |

Si G2 no llega a 3 veces, se abandona.

**5.6 Requiere decisión del autor:** que la salida de GPU sea solo estadísticamente igual (decisión 5).

**Más de 10⁹:** procesar por teselas desde SSD, una máquina con 64 a 128 GB, o varias máquinas por regiones. Las hembras no interactúan entre sí dentro del día. Para que partir no cambie nada, cada tesela debe ver las personas y charcas de un margen de al menos el recorrido diario (590 m) y el radio de activación, y el registro de picaduras y la transmisión deben juntarse en un solo orden al final del día.

## Tiempo esperado con 10⁹ adultos

*Calculado, no medido. Base: Accra, 27,5 µs por vuelo y 0,122 vuelos por adulto (machos incluidos) y día: ≈1,2·10⁸ vuelos al día. Con los 49 µs del banco sintético las cifras serían ≈1,8 veces mayores. **Solo la búsqueda**; el resto del día, a esa escala, no se ha medido.*

| Configuración | Búsqueda por día simulado | Búsqueda por año |
|---|---|---|
| Hoy, 1 núcleo (si cupiera) | ≈56 min | ≈14 días |
| Fase 1 (8 hilos, suponiendo la escala del banco, y banda visual) | ≈6 min | ≈36 h |
| Fase 4, **solo si llegara a superar su puerta** (≥2 veces más) | ≤3 min | ≤18 h |
| GPU | segundos a pocos minutos | estimación muy abierta |

## Descartado

| Propuesta | Motivo |
|---|---|
| Machos o hembras como contadores; sorteos por grupo | Desindividualiza. |
| Super-individuos o cohortes de adultos | Desindividualiza. |
| Vuelo tabulado desde la distancia, o núcleo estimado por Monte Carlo | Sustituye las reglas por un resumen. |
| Un único movimiento por vuelo | Se pierde la reorientación hacia la persona y la detección por el camino. |
| Saltos en exploración y activación | Menos de un paso por vuelo, y se perdería la detección de personas en el segmento. |
| Reducir `dt` o alargar el paso | Cambia el modelo de vuelo. |
| `-ffast-math` global | Cambios numéricos sin control. |

**Prioridad baja:** saltar solo los rechazos bloqueados de la banda olfativa (exacto en distribución, pero las rachas son cortas y se espera poca ganancia; sin medir).

## Riesgos

| Riesgo | Qué lo detecta |
|---|---|
| Un campo compartido escapa a la pasada paralela | Comparación de salidas y TSAN. |
| La memoria del resultado de vuelos anula el ahorro del empaquetado | Procesar por lotes; medir huella. |
| El resto del día, en serie, domina a gran escala | Perfil con 10⁸ adultos antes de la fase 5. |
| El salto sesga en vientos no probados | Validación con otros datos y un interruptor para volver al bucle. |
| Cambiar el viento invalida la calibración del salto | Decidir el viento antes (decisión 1). |

## Preguntas abiertas

1.  ¿Qué población máxima exacta hay que soportar: 10⁹, 3·10⁹, 10¹⁰? De eso depende si basta una máquina.
2.  ¿Se usan GIF, parquet de depuración y registro individual de picaduras en corridas grandes?
3.  Distribución de distancias a la persona al engancharla (decide cuánto puede rendir el salto): sin medir.

## Apéndice A. Fórmulas del salto olfativo

**Un paso** (código en `host_cascade.cpp`, `track_step`). Con probabilidad `c` (0,1) la desviación respecto al rumbo a la persona es `±(Θ + U(−A, A))`, dura `plume_memory_s` (0,7 s); si no, `U(−A, A)` y `dt_olfactory_s` (0,25 s). Θ = 90°, A = 30°. Longitud = velocidad × duración.

**Bloqueo por viento.** Con `W` la velocidad y ψ el ángulo de «barlovento» respecto al rumbo, la desviación δ se bloquea si `W ≥ umbral` y `|δ − ψ| ≤ acos(umbral / W)`.

**Momentos.** Para cada clase (recto, giro a un lado, giro al otro), se resta el arco bloqueado de su intervalo de desviaciones y se integran 1, cos, sin, cos², sin² y sin·cos sobre lo que queda. De ahí salen la probabilidad libre de cada clase, la media y la covarianza del desplazamiento, y la media y varianza del camino. La media del tiempo no depende del viento.

**Tamaño del bloque `k`:** el menor de estos límites (margen de 6 desviaciones típicas):

*   avance radial `≤ η·d`;
*   no cruzar el radio visual ni salir del olfativo;
*   giro del rumbo (aleatorio y de deriva) `≤ ε·(1 − η)·d`;
*   tiempo de la fase, camino diario y borde del dominio.

Si `k < 20`, un paso suelto.

**Sorteo.** (1) Momentos en el estado actual; (2) predicción a mitad de bloque y momentos allí; (3) multinomial exacto sobre las cinco categorías; (4) desplazamiento: normal bidimensional por categoría, o ángulo a ángulo si tiene menos de 5 pasos; (5) si el punto final sale de la banda olfativa, del tiempo o del dominio, se descarta y se da un paso suelto.

## Apéndice B. Reproducibilidad

*   Prototipos, bancos y pruebas copiados a `runs/perf_prototipos/` (no versionado): `jump.inc` (forma visual y salto), `parallel.py` (dos pasadas), `flight_test.cpp` y `compare_flights.py` (vuelo aislado), `equiv200.py` (200 semillas), `bench.cpp` y `scaling.sh`. Contienen rutas locales; sirven de referencia para implementar, no son código del repositorio.
*   Equivalencia de población: dos pruebas unilaterales sobre el cociente por semilla, α = 0,05, margen ±2 %.

## Apéndice C. Archivos a tocar

| Fase | Archivos (en `mal-core/src/mal_core/abm/`) |
|---|---|
| 1 | `src/mosquito_submodel.cpp` (`cascade_feeding_pass`, `g_tdbg`), `src/host_cascade.cpp`, `src/main.cpp` (reparto de hilos), `src/transmission.cpp` e `include/mal_abm_fast/transmission.hpp` (contador por motor), script de regresión nuevo |
| 2 | `include/mal_abm_fast/bite_ledger.hpp` (solo cabecera), `src/transmission.cpp`, `src/viz_tx.cpp`, `src/pool_cohort_bank.cpp`, `src/pool_runtime.cpp`, `src/mosquito_submodel.cpp`, rejilla de personas |
| 3 | `include/mal_abm_fast/mosquito_state.hpp`, `src/mosquito_submodel.cpp`, `src/transmission.cpp`, `src/output_contract.cpp`, `src/viz.cpp`, `src/debug_parquet_writer.cpp`, `src/prng.cpp` |
| 4 | `src/host_cascade.cpp` y sus pruebas |
| 5 | nuevo `src/gpu/` |
