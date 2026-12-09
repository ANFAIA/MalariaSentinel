# API de estado del ABM (lectura, control de ejecución y edición)

Estado: **borrador v0** · rama `sim/abm-state-api` · worktree `MalariaSentinel-api`

## 1. Objetivo

Una única API de bajo nivel, en C++, para observar y (más adelante) modificar el
estado del ABM. Es el único punto de entrada de:

1. los escenarios (E00…E42),
2. la generación de GIF,
3. la depuración,
4. a futuro, un visualizador en directo con zoom e interacción.

Hoy cada consumidor lee por una vía distinta (GIF, `transmission_debug.jsonl`,
`cohort.json`, `aquatic.json`, `*.observed.json`, Parquet de `--debug`, COG de
estado). El objetivo es una sola fuente. Con ella los escenarios pueden medir
con más detalle y quien revisa el ABM puede abrir la caja negra.

## 2. Decisiones ya tomadas

| Tema | Decisión |
|---|---|
| Transporte inicial | Biblioteca C++ en proceso + binding **pybind11**. Sin red en las primeras fases. |
| Python | Solo para lo que no sea camino caliente; el acceso masivo se hace en C++ y se entrega en bloques (arrays/buffers), no objeto a objeto. |
| Primer entregable | **Solo lectura** (P0 + P1). Nada de modificación hasta que la lectura esté validada. |
| Parada | Requisito de primer nivel: parar la ejecución en una frontera de día. |
| Coste sin uso | Mínimo: benchmark < 1 % de regresión con la API apagada. |
| Ubicación del plan | Este documento (`docs/plans/in-process/`). |

## 3. Control de ejecución: parar en el día X

Según el diseño del motor, cada día depende del anterior, así que la frontera
de día es el único punto de parada seguro. No se para a mitad de día porque
rompería la ejecución en paralelo.

Primitivas:

- `pause_now()`: se pide la parada; el motor termina el día en curso y se
  detiene al pasar al siguiente. Nunca a mitad de día.
- `pause_at(day)` / `pause_in(n_days)`: parada programada. `pause_in(3)` para
  al terminar el tercer día desde ahora.
- `run_until(day)`: arranca (o continúa) y se detiene en la frontera del día X.
  Permite inicializar, ejecutar hasta X, inspeccionar y editar.
- `resume()` / `step(n_days=1)`: continuar.
- Mientras está parado, el estado es coherente (ningún hilo trabajando), de modo
  que lecturas y, más adelante, escrituras son seguras sin cerrojos adicionales.

Implementación prevista: una comprobación de un entero atómico por día (no por
agente), en el bucle de días. Con la API apagada es una comparación por día.
Punto a verificar: cómo interactúan `flight_threads` y `multirate_scheduler`
con la frontera de día (hay que confirmar que el fin de día es una barrera
real para todos los hilos y subpasos).

## 4. Arquitectura

- **StateView** (solo lectura, pull): consultas por entidad (mosquitos, humanos,
  charcas, swarms, celdas) con IDs estables, y agregados. Se lee en bloques
  columnares (struct-of-arrays) para no pagar por objeto.
- **Events** (suscripción por máscara de bits): picaduras, puestas, muertes,
  cambios de estado. Sin suscriptores, coste casi nulo.
- **Control** (fase posterior): cola de comandos aplicada en la frontera de día
  (constantes, alta/baja/edición de entidades). Cada comando se registra en el
  manifiesto de la ejecución para que sea reproducible.
- **Adaptador de red** (fase final, solo con `--serve`): WebSocket/gRPC fino
  sobre la misma API, con agregación y niveles de detalle en servidor para el
  zoom.
- Los GIF, los volcados de depuración y los informes de escenarios pasan a ser
  consumidores de StateView/Events, no escritores paralelos.

## 5. Fases

| Fase | Contenido | Puerta de salida |
|---|---|---|
| P0 | Inventario de fuentes actuales y de los datos que los escenarios no pueden leer (apéndice A). IDs estables (riesgo E08). | Lista cerrada de campos y entidades. |
| P1 | StateView de solo lectura + binding pybind11 + parada en día X (`pause_*`, `run_until`). | Benchmark < 1 % con API apagada; salidas existentes idénticas (pin dorado `test_scenarios.py:428`). |
| P2 | Migrar GIF y volcados de depuración a la API. | Mismos GIF y ficheros byte a byte. |
| P3 | Migrar los escenarios (harness) a la API; métricas antes `pending` pasan a observables. | Escenarios existentes sin cambio de veredicto, o cambios explicados. |
| P4 | Control: constantes y edición de entidades, comandos registrados. | Ejecución reproducible reaplicando el registro. |
| P5 | Adaptador de red y visualizador en directo. | Por definir. |

## 6. Riesgos

- IDs de entidad estables bajo reordenación y muertes (E08 lo necesita).
- Parada y paralelismo: `flight_threads`, `multirate_scheduler`.
- Coste del binding si se accede objeto a objeto desde Python: obliga a lecturas por bloques.
- Estabilidad de ABI entre C++ y el binding.
- Cambios de la API que alteren la salida por accidente: protegido por el pin dorado.

## 7. Fuera de alcance por ahora

Los problemas internos de cada escenario (E00…E42). Se retoman cuando la API
exista. Los informes por escenario quedan como entrada del apéndice A.

## 8. Independiente de la API, se anota para después

`pending` cuenta como pasado en `harness.py` (`exit_code`), y 15+ gates tienen
`expectations: []` y pasan vacíos. Son defectos del harness, no de la API.

## Apéndice A. Datos que los escenarios necesitan y no pueden leer hoy

Fuente: sección 6 de cada informe en `informes-escenarios/` (salida de agentes
Haiku; sin verificar salvo lo que se cita con fichero y línea). Ejemplos ya
detectados: `age_days = 0` en E42; sin volumen de sangre en E04/E06; sin
`ovarian_stage` en E12; sin IDs de humano ni picaduras por persona en E08; sin
sitios de swarm ni ITN en E15/E16; `first_cycle_target_ul` y
`blood_meal_refractory_days` leídos pero sin uso. P0 consolida la lista completa.

## Apéndice B. Informes por escenario

`informes-escenarios/` (32 ficheros). Insumo para pulir cada escenario una vez
exista la API; no son parte del diseño.
