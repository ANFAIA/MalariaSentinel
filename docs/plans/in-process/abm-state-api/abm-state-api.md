# API de estado del ABM (lectura, control de ejecución y edición)

Estado: **borrador v1.1 (ATDD)** — decisiones D1–D6 registradas; los escenarios S13–S22 son provisionales hasta completar el catálogo del ABM (§7b) · rama `sim/abm-state-api` · worktree `MalariaSentinel-api`
Método: EGM + ATDD. Primero se fija el comportamiento observable (escenarios de aceptación). Módulos, clases y ficheros se derivan después, de los tests que fallen. La capa 1 (§4) queda **congelada** cuando el autor la apruebe.

## 1. Contexto y objetivo

Una única API de bajo nivel, en C++, para observar y (más adelante) modificar el estado del ABM. Es el único punto de entrada de: (1) los escenarios E00…E42, (2) la generación de GIF, (3) la depuración, (4) a futuro, un visualizador en directo con zoom e interacción.

Hoy cada consumidor lee por una vía distinta (ver `p0-inventario-fuentes.md`). El harness de escenarios ni siquiera lee el motor: lanza el binario y lee ficheros, así que solo ve lo que esos ficheros escriben. Con una sola fuente, los escenarios miden con más detalle y quien revisa el ABM puede abrir la caja negra.

## 2. Decisiones tomadas (autor)

| Tema | Decisión |
|---|---|
| Transporte inicial | Biblioteca C++ en proceso + binding pybind11. Sin red hasta P5. |
| Python | Solo fuera del camino caliente; lecturas masivas por bloques, no objeto a objeto. |
| Primer entregable | Solo lectura (P0 + P1). Nada de modificación hasta validar la lectura. |
| Parada | Requisito de primer nivel: parar en la frontera de día, nunca a mitad de día. Permite arrancar y parar en el día X. |
| Coste sin uso | Mínimo; se mide (S12). |
| Fuera de alcance | Los problemas internos de cada escenario E00…E42, hasta que exista la API. |

## 3. Hechos establecidos leyendo el código (cierre de P0)

Base `main` a3881af. Lectura estática; nada ejecutado.

1. **La frontera de día es una barrera real.** `Engine::step()` (`engine.cpp:382`) avanza un día y devuelve. El paralelismo son regiones `#pragma omp parallel for` dentro del paso (`mosquito_submodel.cpp:1259, 1301, 1329, 1336, 1365`), que terminan con la barrera implícita de OpenMP. No hay `std::thread` ni `std::async` en `src/` ni `include/`. El `multirate_scheduler` son subpasos horarios dentro del día. Conclusión: entre dos llamadas a `step()` no hay trabajo activo, y ahí se puede pausar y leer sin cerrojos. (Los rollouts paralelos son motores independientes, `main.cpp:1094`.)
2. **La configuración es un singleton inmutable.** `load_config()` devuelve `static const ModelConfig` (`config.cc:1209`), con 75 llamadas en 14 ficheros de `src/` y `include/`. Consecuencias: (a) cambiar constantes en ejecución (P4) no es una escritura simple: exige que el motor tenga su propia copia de la configuración; (b) hoy es imposible tener constantes distintas por rollout en el mismo proceso. Es una decisión de diseño que el autor debe tomar (ver §7, D1).
3. **Algunos "datos que faltan" son del modelo, no de la API.** `first_cycle_target_ul`, `blood_meal_refractory_days` y `blood_meal_target_ul` se leen de la configuración y se vuelcan en `config_dump.cpp`, pero ningún otro fichero de `src/` o `include/` los usa. `MosquitoSoA` no tiene campo de volumen de sangre. Por tanto lo que E04/E06 esperan sobre volumen de sangre no existe en el motor: es un cambio de modelo, fuera de esta API.
4. **Otros "datos que faltan" sí existen y no se exponen.** `BiteEvent` ya trae `mosquito_uid` y `human_id` por picadura (`bite_ledger.hpp:33`). `HumanSoA` tiene todos los humanos, pero el Parquet omite los susceptibles. El Parquet solo vuelca adultos. Esto sí lo resuelve la API.
5. **Los índices no son estables; los IDs sí.** Al morir un mosquito se intercambia con el último (`mosquito_submodel.cpp:154`). La API debe exponer `uid` (mosquito), `human_id` (humano) y el id de charca, nunca la posición en el array.
6. **`age_days` del Parquet es `stage_age`** (días en la etapa actual, `debug_parquet_writer.cpp:208`; `mosquito_submodel.cpp:292`), no la edad desde el nacimiento. Hay que decidir qué quiere medir E42 antes de nombrar el campo (D3).

## 4. Escenarios de aceptación (capa 1, Gherkin)

Reglas: sin tecnología (nada de ficheros, formatos, clases). Es un sistema estocástico: cada escenario fija la semilla en el Given y afirma igualdades exactas solo donde el determinismo lo garantiza (misma semilla, mismo resultado), y propiedades o cotas en el resto. Ejecución de referencia: un escenario pequeño y fijo "campo con 2 charcas, 1 enjambre, 20 mosquitos adultos y 10 humanos", semilla 7, 30 días.

### Binding

**S0 — El binding funciona de extremo a extremo**
```
Dado el campo de referencia con semilla 7 creado desde Python
Cuando avanzo 3 días y leo el recuento de mosquitos vivos, la fecha y un mosquito por su identificador
Entonces el recuento, la fecha y el mosquito leídos desde Python coinciden con los que da el propio motor en esa ejecución
  Y los tipos de los valores son los esperados (enteros, reales, listas)
  Y un error del motor llega a Python como error con su mensaje, no como cierre del programa
  Y los datos leídos no cambian si el motor sigue avanzando (son copias coherentes, no vistas colgantes)
```
Es la puerta de todo el resto: si S0 falla, ningún otro escenario es interpretable.

### Parada en la frontera de día

**S1 — Parar en el día X**
```
Dado el campo de referencia sin empezar, con semilla 7
Cuando pido ejecutar hasta el día 5
Entonces la ejecución se detiene con 5 días completados
  Y todos los mosquitos vivos muestran la misma fecha de simulación
  Y ningún mosquito ni humano refleja un día a medias
```

**S2 — Parar dentro de N días**
```
Dado el campo de referencia detenido tras 2 días completados
Cuando pido parar dentro de 3 días y continúo
Entonces la ejecución se detiene con 5 días completados
```

**S3 — Parar ya espera al fin del día en curso**
```
Dado el campo de referencia en marcha
Cuando pido parar ya mientras se está calculando un día
Entonces la ejecución se detiene con un número entero de días completados
  Y ese número es el del día que estaba en curso
  Y el estado leído es el del final de ese día
```

**S4 — Parar y reanudar no cambia el resultado**
```
Dado el campo de referencia con semilla 7
Cuando lo ejecuto hasta el día 10 de una vez
  Y por otro lado lo ejecuto hasta el día 5, lo dejo detenido, y continúo hasta el día 10
Entonces el estado completo en el día 10 es idéntico en ambos casos
```

**S5 — Parar más allá del final**
```
Dado el campo de referencia con una duración de 30 días
Cuando pido ejecutar hasta el día 45
Entonces la ejecución termina en el día 30
  Y avisa de que el día pedido no se alcanzó porque la simulación acabó
```

**S6 — Parar en un día ya pasado**
```
Dado el campo de referencia detenido tras 8 días completados
Cuando pido ejecutar hasta el día 5
Entonces la petición se rechaza con el motivo "el día 5 ya pasó"
  Y el estado no cambia
```

### Lectura del estado

**S7 — Leer el estado solo en un punto coherente**
```
Dado el campo de referencia en marcha, a mitad del cálculo de un día
Cuando pido el estado
Entonces recibo el estado del último día completado, nunca valores a medias
```

**S8 — Observar no altera la simulación**
```
Dado el campo de referencia con semilla 7
Cuando lo ejecuto 30 días leyendo todo el estado cada día
  Y por otro lado lo ejecuto 30 días sin leer nada
Entonces el estado final es idéntico en ambos casos
```

**S9 — Un mosquito conserva su identidad**
```
Dado el campo de referencia y un mosquito M identificado en el día 3
Cuando otros mosquitos mueren y nacen entre los días 3 y 10
Entonces M, si sigue vivo, se lee con el mismo identificador y sus propios datos
  Y ningún otro mosquito se lee con el identificador de M
```

**S10 — Un mosquito muerto deja de leerse**
```
Dado un mosquito M que muere en el día 6
Cuando leo el estado tras el día 6
Entonces M no aparece entre los vivos
  Y pedir a M por su identificador responde "no existe o ha muerto", sin error de fallo
```

**S11 — Todos los humanos son legibles**
```
Dado el campo de referencia con 10 humanos, 2 infectados
Cuando leo los humanos
Entonces recibo los 10, con su identificador, su estado (susceptible, expuesto, infectado, recuperado) y su posición
```

**S12 — Quién picó a quién**
```
Dado el campo de referencia tras 10 días
Cuando leo las picaduras del día 7
Entonces cada picadura indica el mosquito, la persona (o animal), el día, el momento del día y el lugar
  Y la suma de picaduras por persona coincide con el total de picaduras a humanos de ese día
```

**S13 — Charcas y su contenido**
```
Dado el campo de referencia tras 10 días
Cuando leo las charcas
Entonces cada charca indica posición, estado del agua y cuántos huevos, larvas y pupas contiene
  Y la suma sobre todas las charcas coincide con el total de inmaduros del recuento diario
```

**S14 — Enjambres**
```
Dado el campo de referencia
Cuando leo los enjambres
Entonces cada uno indica su posición, su capacidad y cuántos machos lo ocupan
  Y la ocupación nunca supera la capacidad
```

**S15 — Campos de un mosquito adulto**
```
Dado un mosquito adulto en el campo de referencia
Cuando lo leo
Entonces recibo, como mínimo: sexo, posición, edad en la etapa, estado del ciclo gonotrófico, ciclos completados, estado de infección y progreso de incubación, charca objetivo, y enjambre si es macho
```

**S16 — Mundo vacío**
```
Dado un campo sin mosquitos
Cuando leo mosquitos, picaduras y enjambres
Entonces cada lectura devuelve una lista vacía, no un error
```

**S17 — Filtrar por celdas**
```
Dado el campo de referencia con 20.000 mosquitos (carga mayor)
Cuando pido todo lo que hay en la celda (fila 3, columna 4)
Entonces recibo exactamente los mosquitos, humanos, charcas y enjambres situados en esa celda
  Y ninguno de otras celdas
Cuando pido un conjunto de celdas
Entonces recibo la unión de lo que hay en cada una, sin duplicados
Cuando pido una celda sin nada
Entonces recibo listas vacías, no un error
Cuando pido una celda fuera del mapa
Entonces la petición se rechaza con el motivo "celda fuera del mapa"
```
La celda es la unidad de filtrado y de agregación (la rejilla del AOI): de aquí sale luego la agregación por celdas para zoom. Se puede combinar con otros filtros (p. ej. solo hembras grávidas).

### Una sola fuente

**S18 — GIF, depuración y escenarios ven lo mismo**
```
Dado el campo de referencia tras 10 días con semilla 7
Cuando cuento las hembras adultas leyendo el estado
  Y las cuento en el volcado de depuración
  Y las cuento en el GIF de población
Entonces los tres números son iguales
```

**S19 — Migrar un consumidor no cambia lo que produce (TEMPORAL)**
```
Dado una ejecución de referencia con semilla 7
Cuando el GIF y los volcados de depuración se generan leyendo por la API
Entonces son idénticos, byte a byte, a los de la versión anterior
```
Temporal: sirve para validar la migración. Una vez demostrada la equivalencia se **retira**; después GIF y volcados pueden cambiar libremente sin comparación con el pasado. Se registra su retirada en el §11.

**S20 — Coste sin uso**
```
Dado el campo de referencia de carga mayor, repetido 5 veces
Cuando se ejecuta sin que nadie use la API
Entonces el tiempo mediano es como máximo un 1 % mayor que el de la versión anterior a la API
```
Nota: es una cota estadística. Hay que fijar la máquina y la metodología (D4).

**Aviso:** S11–S15 mencionan campos concretos. Quedan **provisionales** hasta contrastarlos con el catálogo (§7b): cada campo que un escenario afirme debe existir hoy en la clase correspondiente y ser legible. Lo que no exista se mueve a "cambio de modelo" o se quita del escenario.

### Control (fase posterior; provisional hasta el catálogo §7b)

Los escenarios S21–S22 siguientes son solo la **forma**. Se amplían con uno por tipo de dato y objeto:
- constantes: número, entero, booleano, lista, tabla por especie;
- atributos de objetos que son listas;
- añadir, editar y quitar: mosquitos, humanos, charcas, enjambres;
- **negativos**: borrar una constante se rechaza; valor fuera de rango se rechaza; quitar algo que otros referencian se rechaza o se resuelve de forma definida.


**S21 — Cambiar una constante estando detenido**
```
Dado el campo de referencia detenido tras 5 días
Cuando cambio la tasa de mortalidad adulta y continúo
Entonces el cambio rige desde el día 6
  Y el cambio queda registrado con su día
  Y repetir la ejecución aplicando ese registro da el mismo resultado
```

**S22 — Añadir y quitar entidades estando detenido**
```
Dado el campo de referencia detenido tras 5 días
Cuando añado un mosquito, quito una charca y edito un enjambre
Entonces la siguiente lectura refleja los tres cambios
  Y un mosquito añadido recibe un identificador nuevo que nunca se había usado
```

### Trazabilidad requisito → escenario

| Requisito | Escenarios |
|---|---|
| Parar en día X / dentro de N días / ya, sin partir un día | S1, S2, S3, S5, S6 |
| Parar y reanudar es transparente | S4 |
| Leer solo en punto coherente | S7 |
| Observar no cambia el resultado | S8 |
| Identidad estable de entidades | S9, S10 |
| Humanos, picaduras, charcas, enjambres, mosquito completo | S11–S15 |
| Casos límite (vacío, volumen) | S16, S17 |
| Una sola fuente para GIF, depuración y escenarios | S18, S19 |
| Coste mínimo sin uso | S20 |
| Control (P4) | S21, S22 |

Sin escenario, a propósito: el visualizador en directo y la red (P5); no son verificables hasta tener una definición de qué ve un usuario.

## 5. Vocabulario DSL (capa 2, solo firmas)

Acciones: `given_reference_field(seed, days)`, `given_empty_field()`, `given_run_stopped_after(days)`, `when_run_until(day)`, `when_stop_in(n_days)`, `when_stop_now()`, `when_continue()`, `when_read_<mosquitoes|humans|bites|pools|swarms>(filter?)`, `when_read_one(mosquito_id)`, `when_change_constant(name, value)`, `when_add/remove/edit(entity)`.
Aserciones: `then_completed_days(n)`, `then_all_entities_share_date()`, `then_state_equal(a, b)`, `then_same_identity(id)`, `then_not_found(id)`, `then_sum_matches(reading, daily_total)`, `then_rejected(reason)`, `then_empty()`, `then_gif_equals(a, b)`, `then_median_time_within(percent)`.

## 6. Controladores y simuladores (capa 3) — decidido

**Todo se prueba en Python a través del binding pybind11.** Razón (autor): una prueba que pasa en C++ puede fallar a través del binding; probando siempre por el binding se corrige el binding y la prueba a la vez. Consecuencia: se añade el escenario **S0** (ver §4) que valida el propio binding antes que ningún otro. No se usa GoogleTest para estos escenarios; los tests C++ existentes siguen como están. El coste (S20) y las comparaciones de estado completo se miden también desde Python; si el binding distorsiona un tiempo, se mide el bucle de días dentro de C++ y se invoca desde Python.

## 7. Decisiones

| Id | Decisión | Estado |
|---|---|---|
| D1 | Constantes **legibles** desde P1 (todas, usadas o no). **Editables** desde P4, con una copia de la configuración por motor. Hasta P4 la configuración sigue siendo el singleton actual. | Propuesta del asistente, pendiente de confirmar |
| D2 | Todo en Python vía pybind11, con S0 como primera prueba. | **Decidida** |
| D3 | El motor **no tiene edad de adulto**: `stage_age` se fija al sembrar o nacer y ningún código la incrementa (solo 5 apariciones en `src/` e `include/`: copiar, intercambiar, redimensionar, sembrar, nacer 0). Por eso el `age_days` del Parquet es siempre el valor de siembra (0 en E42). Opciones: (a) añadir un campo `born_day` y exponer edad = día actual − `born_day`; (b) hacer que `stage_age` se incremente cada día. Recomendación: (a), no altera ningún cálculo. | Pendiente de elegir |
| D4 | Coste sin uso hasta un **2 %** (mediana de varias repeticiones, máquina y método fijados). | **Decidida** |
| D5 | La pausa y el control se asocian a **un motor concreto**: cada rollout es un motor y se pausa por separado. | Pendiente de confirmar (explicada abajo) |
| D6 | Las constantes que existen pero el motor no usa **se exponen en solo lectura**, como todas. Lo que queda fuera es el **estado de volumen de sangre por mosquito**, que no existe en el motor. | Corregida: ver nota |

**Nota D6.** En la versión anterior se dijo "sacar estos valores de la API", y era un error de planteamiento. Las constantes se exponen todas, usadas o no. Lo que no se puede leer es un dato que el motor no calcula: cuánta sangre lleva cada mosquito. Esa es la parte que E04/E06 piden y que exigiría un cambio de modelo.

**Nota D5.** Una ejecución puede lanzar varios rollouts a la vez (`main.cpp:1094`): cada uno es un motor independiente con su propio día actual. "Pausar en el día 5" tiene que decir de qué motor habla. Si fuera global, habría que esperar a que todos acabasen el día, y cada uno va a su ritmo. Por eso la pausa y el control son de un motor, y los escenarios (un rollout) no lo notan. Si algún día se quiere una pausa para todos, se construye encima como "pausa a cada uno".

### Decisiones D7–D11 (ronda tras el catálogo)

| Id | Decisión | Estado |
|---|---|---|
| D7 | Reproducibilidad al editar: el orden de los mosquitos en el array fija el flujo de azar compartido; editar cambia las trayectorias. Opciones: (a) preservar el orden, (b) aceptar que diverjan y comprobar por propiedades con varias semillas, (c) un flujo de azar por mosquito derivado de `uid` y día. | **Pendiente** (el autor pidió el coste real de (c)) |
| D8 | Dar ids estables a charcas y cohortes, como cambio previo a P4. En P1 la lectura expone el índice actual marcado como no estable entre ediciones. | **Aceptada** |
| D9 | Si `step()` lanza, la API marca el motor como "roto": rechaza más `step()` y permite seguir leyendo (el estado queda marcado como del día fallido). Escenario nuevo en §4. | **Aceptada (opción a)** |
| D10 | Convención de día única: "días completados" (0 antes del primer paso), tanto en lecturas como en instantáneas. | **Aceptada** |
| D11 | Validación de constantes al editar. Queda **fuera de esta rama**: se resolverá en otra rama que convierte el ABM en un binding Python↔C++ sin CLI (toda ejecución pasa por Python y por el validador existente). Aquí no se hace nada. | **Aplazada** |

## 7b. Catálogo del ABM (pendiente; condiciona S13–S22)

Los escenarios de lectura y edición no deben nombrar clases del motor, pero **solo pueden afirmar lo que esas clases tienen**. Antes de fijar S13–S22 se hace una lectura profunda y se escribe un catálogo:

1. Por cada familia de objetos (mosquito adulto, inmaduros y cohortes, humano, charca, enjambre, picadura, celda y clima, anfitriones animales, viento): sus campos reales, su tipo (escalar, lista, estructura) y si hoy se pueden leer (público o expuesto), con fichero y línea.
2. Por cada constante de la configuración: tipo (número, entero, booleano, cadena, lista, tabla por especie), si el motor la usa, y si es seguro editarla en ejecución (editar sí; **borrar nunca**: rompe el sistema).
3. Qué objetos se pueden añadir, quitar y editar sin romper invariantes (longitud de vectores del SoA, índices de búsqueda de charcas, capacidad de enjambres).
4. A partir del catálogo se redactan los escenarios de lectura (uno por familia) y de edición (uno por tipo de dato y objeto), incluidos los que **deben fallar** (borrar una constante, editar fuera de rango, quitar una charca con huevos).

## 8. Esqueleto mínimo (walking skeleton)

**S1 (parar en el día X)** más lectura de **un** mosquito (S15 reducido a sexo y posición). Cruza las cuatro capas: un escenario en lenguaje de dominio, el DSL `given_reference_field` / `when_run_until` / `when_read_one`, el controlador pybind11 y el motor con una frontera de día que se puede pedir parar. Si funciona, la tubería queda probada de punta a punta.

## 9. Fuera de alcance

Los problemas internos de cada escenario E00…E42; el cambio de modelo del volumen de sangre; la red y el visualizador (P5); la corrección de los defectos del harness (`pending` contado como pasado, gates vacíos) como trabajo aparte, salvo que el autor pida adelantarlos.

## 10. Fases (orientativas; se derivan de los escenarios)

| Fase | Escenarios que la cierran |
|---|---|
| P1 (solo lectura y parada) | S1–S17 |
| P2 (migrar GIF y depuración) | S18, S19 |
| P3 (migrar el harness de escenarios) | S18 sobre el harness; los E00…E42 usan la API |
| P4 (control) | S21, S22 |
| P5 (red y visualizador) | por definir |
| Transversal | S20 en cada fase |

## 11. Registro de cambios de la especificación

(vacío; se llena tras la aprobación de la capa 1)

## Apéndice A. Análisis de escenarios y datos que faltan

`analisis-escenarios.md` y `informes-escenarios/` (salida de agentes, sin verificar salvo lo citado). Hechos 3.3 y 3.4 los clasifican en "cambio de modelo" y "expuesto pero no volcado".
