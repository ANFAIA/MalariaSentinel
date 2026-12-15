# API de estado del ABM (lectura, control de ejecución y edición)

Estado: **v3.2, capa 1 CONGELADA (2026-12-10)**, aprobada por el autor tras dos revisiones Goldfish. Desde aquí, todo cambio de un escenario se anota en §14 con fecha, escenario, antes/después y motivo (control de cambios ATDD) y se aprueba antes de editar.
Rama `sim/abm-state-api`, worktree `MalariaSentinel-api`.
Método: EGM + ATDD. Primero el comportamiento observable (escenarios de aceptación, §6). Módulos, clases y ficheros se derivan después, de los tests que fallen. La capa 1 (escenarios) está **congelada**; el arnés rojo (capas 2 y 3) vive en `mal-core/tests/abm_state_api/`.

## 1. Contexto y objetivo

ABM (modelo basado en agentes) de malaria "Centinela". Se diseña una API de bajo nivel, en C++ con binding pybind11 y pruebas siempre en Python, para observar y modificar el estado del ABM, con la parada en frontera de día como pieza central. Será el punto de entrada para: (1) los escenarios de validación actuales (32: E00–E22, E24–E28, E-DF y E40–E42; no existe E23 ni E29–E39), (2) la generación de GIF, (3) la depuración y (4) a futuro, un visualizador en tiempo real con zoom e interacción.

Hoy cada consumidor lee por una vía distinta y el harness de escenarios lanza el binario y lee ficheros, así que solo ve lo que esos ficheros escriben. Con una sola fuente, los escenarios miden con más detalle y quien revisa el ABM puede abrir la caja negra.

Siglas: ABM modelo basado en agentes; API interfaz de programación; CLI interfaz de línea de comandos; COG GeoTIFF optimizado para la nube (estado en disco); EIP periodo de incubación extrínseco; EGM y ATDD, los métodos de diseño de este documento; ITN/IRS mosquiteros e insecticida residual (no existen en el modelo); DSL vocabulario de pruebas (§8). "Capa 1/2/3/4" son las capas de ATDD: escenarios, vocabulario, controladores y simuladores, y sistema real.

Material de apoyo en esta carpeta: `p0-inventario-fuentes.md`; `catalogo/01…10` (catálogo del ABM por familia y efecto de editar cada campo; salida de agentes, verificada por muestreo donde se indica); `analisis-escenarios.md` (revisión de los 32 escenarios actuales; los informes por escenario, salida de agentes, se retiraron de la carpeta y quedan en el historial de git, commit `fe0e8ea`).

## 2. Glosario

| Término | Significado en este documento |
|---|---|
| Día completado | Día cuyo cálculo ha terminado entero. Antes del primer paso hay 0. Todas las lecturas e instantáneas cuentan así (D10). |
| Frontera de día | Instante entre dos días completados. Único punto donde se puede parar, leer o editar. |
| Detenido | Ejecución parada en una frontera de día, incluida "sin empezar" (día 0). Solo en este estado se lee y se edita. Un motor roto se puede leer pero no editar ni avanzar (D9). |
| En marcha | Ejecución calculando días. |
| Motor roto | Estado tras un fallo dentro de un día (D9). |
| Motor | Una instancia independiente del modelo (un rollout). La pausa y el control son por motor (D5). |
| Semilla | Entero que fija el azar de una ejecución. Un "par de semillas" es la misma semilla ejecutada con y sin una edición. "20 semillas" son las 1…20. |
| Estado completo | Conjunto de todas las lecturas de §6 (mosquitos, personas, picaduras del último día, charcas, cohortes, enjambres, constantes, forzamiento, estadísticas diarias y registro de ediciones) en un mismo día completado, indicado en cada escenario. |
| Celda | Casilla de la rejilla del área de estudio. Origen en la esquina noroeste de la caja; la fila 0 es la del norte y crece hacia el sur; la columna 0 es la del oeste y crece hacia el este; índice = fila × columnas + columna. Cada celda incluye su borde norte y oeste y excluye el sur y el este; fuera de la caja es "fuera del mapa". La posición se da en metros con el origen del motor: esquina suroeste, x hacia el este e y hacia el norte (`human_state.cpp`: `x0 = col × celda`, `y0 = (filas − 1 − fila) × celda`); por tanto fila = filas − 1 − ⌊y / celda⌋ y columna = ⌊x / celda⌋. La función posición→celda es la **métrica** del motor (D13), la que usan hoy mosquitos, charcas y personas (`catalogo/07`); los escenarios fijan en el Dado las celdas esperadas calculadas fuera del motor, para que la prueba no sea circular. |
| Campo de referencia | 2 charcas, 1 enjambre, 20 mosquitos adultos y 10 personas, semilla 7, 30 días, rejilla de 8 × 8 celdas de 1 km, movilidad de las personas apagada y transmisión desactivada salvo que el escenario la active. |
| Movilidad | Cada persona tiene una casa fija y un desplazamiento fijo dentro de un radio de 1.000 m; según la fase del día (día, tarde, noche, madrugada) una fracción está fuera de casa. Está encendida por defecto en el modelo y apagada en el campo de referencia. |
| Celda de casa / posición actual | De una persona: la celda de su casa (fija) y su posición en la última fase calculada del último día completado (puede estar en otra celda). Filtrar por celda usa la posición actual; el identificador codifica la celda de casa. |
| Golden | Salida de referencia guardada de una ejecución, contra la que se comparan salidas futuras. |
| Harness | Programa que ejecuta los 32 escenarios actuales y lee sus ficheros. |
| Rollout | Una ejecución del modelo con su propia semilla; cada rollout es un motor. |
| Vista de depuración / animación de población | Los dos consumidores actuales del estado: un volcado por día para depurar y el GIF de población. |
| Estado gonotrófico, grávida, inseminada | Fases del ciclo de la hembra (búsqueda, comida, reposo, puesta), si lleva huevos listos y si ha copulado (`catalogo/01`). |
| Expuesto, infeccioso, recuperado | Estados de infección: infectado sin transmitir, transmitiendo, y pasado el periodo infeccioso. |
| Periodo infeccioso | Días que una persona transmite antes de pasar a recuperada (constante del modelo). |
| Seca / húmeda | Una charca está seca si no tiene agua ese día; la racha cuenta los días secos seguidos. |
| Campo ancho | Campo con clima y la rejilla de Ghana (551 columnas × 779 filas de celdas de 1 km; caja oeste −3,5, sur 4,5, este 1,5, norte 11,5) y pocas entidades. |
| Campo de carga mayor | El campo de referencia con 20.000 mosquitos. |
| Alcance diario | Longitud máxima de trayectoria diaria de la especie activa (590 m en el modelo actual; no es desplazamiento neto). |
| Lote | Inserción de varias entidades en una sola petición. |
| Límite | Capacidad de un enjambre, población máxima o borde de la rejilla. |
| Población máxima | Tope de mosquitos adultos vivos, machos incluidos; no cuenta inmaduros. |
| Especie activa | La especie que el campo usa en la ejecución (una sola por motor). |
| Transmisión activa | Picaduras que infectan en ambos sentidos habilitadas en la configuración del campo. |
| Siembra | Colocación inicial de adultos al cargar un escenario (distinta de la semilla del azar). |
| Forzamiento | Series diarias de lluvia, temperatura y salinidad que alimentan el motor. |
| Instantánea | Volcado del estado completo de un día, con el número de días completados en su nombre. |
| Ejecutar | Llamada que **bloquea** hasta que la ejecución queda detenida; solo "parar ya" se emite desde otro hilo (D12). |
| Suelto, pendiente, en sitio | Estados de un macho respecto de los enjambres: sin sitio y buscando, recién nacido sin asignar, o asignado a un enjambre. |
| Ocupación de un enjambre | Machos con ese sitio al cerrar la noche, antes de la mortalidad. |
| Constante sin uso | Constante que se lee y se vuelca pero ningún cálculo del motor consume (inventario por búsqueda de texto; se genera antes de P1a). |
| Registro de ediciones | Lista de (día, operación, objeto, valores) de las ediciones aplicadas (S40a). No es el registro de picaduras. |
| Infeccioso | Estado de infección con capacidad de transmitir, en mosquitos y en personas. |

## 3. Hechos del código que condicionan el diseño

Base `main` a3881af; lectura estática, sin ejecutar. Detalle y citas en `catalogo/`.

1. **La frontera de día es una barrera real.** `Engine::step()` (`engine.cpp:382`) avanza un día completo. El paralelismo son regiones `omp parallel for` con barrera implícita y no hay `std::thread` (`catalogo/09`). Pausar y leer entre dos `step()` es seguro. No hay hoy ningún binding ni mutex.
2. **Si `step()` lanza no hay rollback:** el estado queda mutado y la fecha sin avanzar (`engine.cpp:424-428` población negativa y `432-438` población máxima).
3. **Hay tres convenciones de día:** base 0 en `DailyStats` y `BiteEvent`, base 1 en `MatingEvent` y días completados en los nombres de instantánea. Antes del primer paso `DailyStats{}` es indistinguible de un día real (`mosquito_submodel.hpp:60-62`). D10 fija la traducción.
4. **Identidades:** mosquito `uid` (estable); persona `human_id = (celda de casa<<32)|slot` (estable aunque la persona se desplace por movilidad; solo cambia si se la mueve a mano, D15); charca, cohorte y enjambre por índice de vector (no estable: las cohortes se reordenan en cada fusión). Los índices de mosquito cambian al morir otro (swap-remove).
5. **El azar compartido (orden de índice del array)** vale para mortalidad, migración por viento y transmisión. Vuelo y apareamiento usan flujos por agente (`mosquito_submodel.cpp:884-887, 1453-1455`). Editar cambia el reparto de azar de los demás adultos (D7).
6. **La configuración es un singleton inmutable** (`load_config()`, 75 llamadas fuera de tests, algunas con referencias `static const` que se congelan en la primera llamada, p. ej. `thermal_responses.hpp:28, 43, 61`), copiada en `SpeciesParams` (dos copias), `CascadeParams`, `PoolParams`, `TransmissionParams`, `GonotrophicParams` y movilidad (dos copias). El C++ no valida valores (`catalogo/08`, `catalogo/10`).
7. **No existen en el modelo:** volumen de sangre por mosquito, paridad, carga parasitaria, ITN/IRS, edad de las personas, intentos fallidos por mosquito o persona y día de infección por persona. **Existen solo de forma agregada o por pares:** número de cópulas (`MatingEvent`) e intentos de picadura (`bite_ledger.hpp`). La inmunidad humana existe como temporizador si está activada.
8. **Existen y hoy no se exponen:** personas susceptibles, cohortes de inmaduros (no hay individuos), eventos de picadura por persona, sitios de enjambre, campos gonotróficos y EIP.
9. **La edad del adulto no existe:** `stage_age` no se incrementa nunca. Se añade `born_day` (D3); para mosquitos sembrados es −`age_days`; para los emergidos, el día de emergencia.
10. **Solo las personas tienen índice por celda.** Mosquitos, charcas y enjambres tienen celda derivada de su posición, sin índice (`catalogo/07`). Los enjambres no tienen campo de celda: se deriva de `x_m, y_m`. Una persona tiene celda de casa (fija) y posición actual (cambia por fase con la movilidad); la API lee las dos y filtra por la posición actual.
11. **El forzamiento (lluvia, temperatura, salinidad) se recarga cada día** y sobrescribe cualquier edición; el viento no tiene mutador. La lluvia de una serie de escenario anula la del clima. Los buffers del clima se comparten entre motores clonados.
12. **Datos de un solo día:** el registro de picaduras se vacía al inicio del día siguiente. Las estadísticas diarias no se recalculan si se edita entre días.
13. **Dos convenciones de celda conviven** (verificado, ver S21). La métrica (mosquitos `row/col`, charcas, personas) y la lineal en grados (rejilla de densidad de adultos del COG, semillas, disparo de brote: `coordinator.cpp:119-124, 189-193`, `mosquito_submodel.cpp:1715-1734`). Con la caja de Ghana (551 × 779): la **fila** difiere en una unidad en ≈ 9 % de las posiciones hacia 5,5° de latitud, ≈ 32 % hacia 8° y entre 59 y 63 % hacia 11,5°; la **columna** difiere en +4 a 4,6° de latitud, 0 a 8,0° y de −5 a −6 hacia el nordeste. Causa: la métrica usa el coseno de la latitud del punto y la lineal el de la latitud central; las filas difieren por la diferencia entre H calculado con y sin redondeo. En un campo de 8 × 8 no se nota.
14. **Orientación norte-sur coherente** (fila 0 = norte en clima, anfitriones, charcas y mosquitos): en datos reales de Ghana el edificado y la población solo se correlacionan (0,575) con el mismo orden de filas (−0,03 con una invertida). No verificado: el comportamiento de GDAL sobre el NetCDF de clima, que no tiene georreferencia.

## 4. Decisiones (cerradas)

| Id | Decisión |
|---|---|
| D1 | Constantes **legibles** desde P1a (todas, usadas o no, en solo lectura). **Editables** desde P4, con una copia de la configuración por motor (conversión de los ~75 sitios de llamada y un test por sección de que el cambio llega al comportamiento). Hasta P4 la configuración sigue siendo el singleton. Forma provisional registrada en §14 (2026-12-11): cada motor instala sus constantes en la configuración del proceso bajo un cerrojo, antes de cada día; la copia real por motor queda como deuda de P5. |
| D2 | Todas las pruebas, en Python, a través de pybind11. S0 valida el binding antes que ningún otro. No se usa GoogleTest para estos escenarios. |
| D3 | Se añade `born_day` al mosquito; edad = días completados − `born_day`. Un mosquito que nace durante el cálculo del día 4 tiene `born_day` 4 (los días completados al terminar ese día). No altera ningún cálculo. |
| D4 | *(retirada: el coste sin uso se dejó de medir; S26 retirado, ver §14)* |
| D5 | La pausa, la lectura y el control son **por motor**; cada rollout es un motor. |
| D6 | Las constantes sin uso en el motor se exponen en **solo lectura** y no se editan (S31). El volumen de sangre por mosquito no existe: cambio de modelo, fuera de esta API. |
| D7 | **(b)** Tras editar no se compara con la ejecución sin editar por igualdad: cambia el reparto del azar. La edición se prueba por (1) **persistencia** (lo añadido sigue añadido, lo quitado sigue quitado, lo editado continúa desde el valor nuevo) y (2) **efecto medible** con **pares de semillas**: para cada una de las semillas 1…20 se ejecuta con y sin la edición y se exige que la diferencia media de la magnitud indicada sea positiva (o negativa) con intervalo de confianza del 95 % que no incluya 0. Las lecturas no modifican nada (S10). **Igualdad exacta solo en S3, S4, S4b, S10 y S40b.** Flujo de azar por mosquito queda como mejora futura independiente. |
| D8 | **Charcas, cohortes y enjambres** reciben identificador estable (contador monótono sin reutilización; las bajas se marcan) antes de P4 (P3b). En P1a la lectura expone el índice actual marcado "no estable". |
| D9 | Si `step()` lanza, el motor queda **roto**: rechaza más `step()` y ediciones y permite leer (el estado se marca como del día fallido). |
| D10 | Convención única: **días completados**, 0 antes del primer paso, con marcador explícito de "sin días" en las estadísticas diarias. La API traduce las bases 0 y 1 internas. |
| D11 | **Rangos y sumas de constantes** (validación de valores) quedan **fuera**: se resolverá en la rama que convierte el ABM en binding sin CLI (toda ejecución pasa por Python y por el validador existente). **Invariantes de estado** (capacidad, población máxima, fuera del mapa, tipo y existencia) **sí** se comprueban aquí. |
| D12 | **Concurrencia:** el control es secuencial. "Parar ya" es una bandera que se comprueba en la frontera de día y es lo único que se acepta con la ejecución en marcha; las lecturas y ediciones solo se sirven con la ejecución detenida. Un mutex por motor queda para P5 si el visualizador necesita control en vivo. |
| D13 | **P1 se divide:** P1a (API sobre las convenciones actuales, sin cambiar salidas) y P1b (convención única de celda, siembra y brote, con regeneración de referencias y diff revisado). La convención única es la **métrica**. |
| D14 | Los escenarios de efecto miden a nivel de **charca o de población**, nunca "huevos de una hembra concreta" (el banco no guarda ese vínculo). |
| D15 | Mover una persona a otra celda le da un identificador nuevo y el anterior deja de leerse (el identificador codifica la celda). Quitar personas no se permite en esta rama. |

## 5. Requisitos y trazabilidad

| Requisito | Escenarios |
|---|---|
| El binding funciona y no oculta fallos | S0a, S0b, S0c |
| Parar en el día X, al cabo de N días, o ya, sin interrumpir un día a medias | S1, S2, S3 |
| Parar y reanudar es transparente; la ejecución es repetible | S4, S4b |
| Casos límite de la parada | S5, S6, S45a, S45b |
| Fallo del motor controlado | S7a, S7b |
| Convención de día única | S8a, S8b |
| Leer solo con la ejecución detenida; observar no altera | S9a, S9b, S10 |
| Identidad estable de mosquitos | S11, S12 |
| Leer mosquitos, personas, picaduras, charcas, cohortes, enjambres, constantes | S13a–S13d, S14a, S14b, S15a, S15b, S16–S18, S19a, S19b |
| Filtrar y agregar por celdas; convención de celda; mundo vacío | S20a–S20d, S21a–S21c, S22, S23a, S23b |
| Una sola fuente (animación, vista de depuración, escenarios) | S24, S25 |
| Editar constantes por tipo | S27, S28a, S29, S30, S31 |
| Editar mosquitos | S32a–S32c, S33, S34a, S34b |
| Editar personas (añadir, editar; quitar no permitido) | S35a–S35c, S46 |
| Editar charcas (añadir, mover, cambiar, quitar) | S36a–S36e |
| Editar cohortes | S37a–S37e |
| Editar enjambres | S38a–S38f |
| Editar el forzamiento | S39 |
| Reproducir y leer un registro de ediciones | S40a, S40b |
| Efecto de una edición sobre el sistema | S41 |
| Rechazos (casos de error) | S42a–S42k, S43c, S43d, S43e, S43g, S46 |
| Límites informados (lote parcial) y borde | S43a, S43b, S43f, S43h |
| Aislamiento entre motores (D1, D5) | S44a, S44b |

Sin escenario, a propósito: el visualizador en tiempo real y la red (P5); la validación de rangos de constantes (D11); los datos que exigen cambiar el modelo.

## 6. Escenarios de aceptación (capa 1, Gherkin)

**Reglas.** (1) Sin tecnología: nada de ficheros, formatos, clases ni funciones del motor en el texto Gherkin; las referencias al código van en notas no vinculantes bajo el escenario. (2) Sistema estocástico: cada escenario fija la semilla en el Dado (7 por defecto; "las 20 semillas" son 1…20). La igualdad exacta solo donde el determinismo la garantiza (S3, S4, S4b, S10, S40b); el resto, propiedades o cotas (D7). (3) Los motivos de rechazo entre comillas son **literales exactos** (§7). (4) **Ningún límite se supera:** una edición individual que lo superaría se rechaza; un lote se aplica hasta el límite, en el orden dado, e informa de cuántos no se aplicaron y por qué (S43a, S43f); una **siembra** de escenario que lo supera se rechaza entera (S43d). (5) Quitar una entidad quita todo lo que contiene, salvo los machos de un enjambre, que quedan sueltos (S38c). (6) Prioridad de rechazos: motor roto, luego ejecución en marcha, luego el resto. (7) **Un escenario, una conducta:** cada escenario tiene un Dado, un Cuando y sus Entonces; varias conductas van en escenarios con sufijo. (8) "En media" significa diferencia media sobre pares de semillas con intervalo de confianza del 95 % que no incluye 0, medida en el día y la magnitud que el escenario indica. (9) Toda lectura lleva el número de días completados en que se hizo.

### Binding

**S0a — El binding da las mismas salidas que la línea de comandos**
```
Dado el campo de referencia con semilla 7
Cuando lo ejecuto 3 días por el programa de línea de comandos, compilado y lanzado como siempre, y, aparte, por la API
Entonces los archivos de salida finales de las dos ejecuciones son los mismos y cada uno es idéntico, byte a byte
```
Es la primera prueba: si falla, ningún otro escenario es interpretable. La API construye el motor y escribe los archivos con el mismo código que la línea de comandos (`run_cli`); esta prueba lo demuestra.

**S0b — Un fallo del motor llega al cliente como error**
```
Dado el campo de referencia con semilla 7 y una orden que el motor rechaza
Cuando el cliente la envía
Entonces recibe un error con el mensaje del motor
  Y el cliente sigue funcionando
```

**S0c — Lo leído es una copia**
```
Dado el campo de referencia con semilla 7 y una lectura del estado con 3 días completados
Cuando avanzo 2 días más
Entonces la lectura guardada sigue mostrando el estado del día 3
```

### Ejecución y parada

**S1 — Parar en el día X**
```
Dado el campo de referencia sin empezar
Cuando pido ejecutar hasta el día 5
Entonces la ejecución queda detenida con 5 días completados
  Y la lectura de mosquitos y la de personas llevan ambas "5 días completados"
```

**S2 — Parar al cabo de N días**
```
Dado el campo de referencia detenido con 2 días completados
Cuando pido parar al cabo de 3 días y continúo
Entonces queda detenido con exactamente 5 días completados
```

**S3 — Parar ya espera al fin del día en curso**
```
Dado el campo de referencia en marcha, con 5 días completados y el día 6 calculándose
Cuando pido parar ya durante el cálculo del día 6
Entonces queda detenido con 6 días completados
  Y el estado completo es idéntico al de ejecutar hasta el día 6 de una vez
```
Nota: el gancho de pruebas retiene el cálculo del día 6 para que la petición llegue dentro del día de forma determinista (§9).

**S4 — Parar y reanudar no cambia el resultado**
```
Dado el campo de referencia con semilla 7
Cuando lo ejecuto hasta el día 10 de una vez, y por otro lado hasta el día 5, detenido, y continúo hasta el día 10
Entonces el estado completo en el día 10 es idéntico en ambos casos
```

**S4b — La ejecución es repetible**
```
Dado el campo de referencia con semilla 7
Cuando lo ejecuto 10 días tres veces
Entonces el estado completo en el día 10 es idéntico en las tres ejecuciones
```
Condición previa de S4, S10 y S40b: sin repetibilidad ninguna igualdad exacta es interpretable.

**S5 — Parar más allá del final**
```
Dado el campo de referencia de 30 días
Cuando pido ejecutar hasta el día 45
Entonces la ejecución termina con 30 días completados
  Y avisa con el código "RUN_ENDED_BEFORE_DAY" de que el día 45 no se alcanzó
```

**S6 — Parar en un día ya pasado**
```
Dado el campo de referencia detenido con 8 días completados
Cuando pido ejecutar hasta el día 5
Entonces se rechaza con el motivo "el día 5 ya pasó"
  Y el estado no cambia
```
Pedir ejecutar hasta el día 8 con 8 días completados no hace nada y no es error (S45a).

**S7a — Un fallo deja el motor roto**
```
Dado el campo de referencia con una población máxima que el día 4 supera (tope elegido observando la ejecución con semilla 7)
Cuando pido ejecutar hasta el día 10
Entonces la ejecución falla con el motivo "población máxima superada"
  Y quedan 3 días completados
  Y el motor queda roto
```

**S7b — Un motor roto se puede leer**
```
Dado el campo de referencia con el motor roto en el día 4
Cuando leo el estado
Entonces la lectura funciona y lleva la marca "fallido durante el día 4"
```

**S8a — Antes de empezar**
```
Dado el campo de referencia sin empezar
Cuando leo los días completados y las estadísticas diarias
Entonces los días completados son 0 y las estadísticas diarias indican "sin días"
```

**S8b — Tras el primer día**
```
Dado el campo de referencia sin empezar
Cuando avanzo 1 día
Entonces los días completados son 1 en la lectura de estado, en las estadísticas diarias y en la instantánea
```

### Lectura del estado

**S9a — Leer con la ejecución en marcha se rechaza**
```
Dado el campo de referencia en marcha
Cuando pido leer el estado
Entonces se rechaza con el motivo "la ejecución está en marcha"
```

**S9b — Leer con la ejecución detenida**
```
Dado el campo de referencia que estaba en marcha y ha quedado detenido tras 6 días completados
Cuando pido leer el estado
Entonces recibo el del día 6
```

**S10 — Observar no altera la simulación**
```
Dado el campo de referencia con semilla 7
Cuando lo ejecuto 30 días leyendo el estado completo cada día, y por otro lado 30 días sin leer nada
Entonces el estado completo en el día 30 es idéntico en ambos casos
```

**S11 — Un mosquito conserva su identidad**
```
Dado el campo de referencia con semilla 7 y un mosquito M vivo en el día 3 que sigue vivo en el día 10
Cuando otros mosquitos mueren y nacen entre los días 3 y 10
Entonces M se lee en el día 10 con el mismo identificador y su edad ha crecido 7 días
  Y ningún otro mosquito se lee con el identificador de M
```
Nota: el escenario elige M observando la ejecución con esa semilla.

**S12 — Un mosquito muerto deja de leerse**
```
Dado el campo de referencia con semilla 7 y un mosquito M vivo en el día 5 que ha muerto en el día 6
Cuando leo tras el día 6
Entonces M no aparece entre los vivos
  Y pedir M por su identificador se rechaza con el motivo "no existe"
```
Nota: el escenario elige M observando la ejecución con esa semilla.

**S13a — Datos comunes de un mosquito adulto**
```
Dado un mosquito adulto del campo de referencia con semilla 7 y 5 días completados
Cuando lo leo
Entonces recibo: identificador, sexo, posición en metros, celda, edad en días, estado del ciclo gonotrófico,
  días en ese estado, ciclos completados, estado de infección (susceptible, expuesto o infeccioso),
  progreso de incubación y charca de destino del día (vacía si no tiene)
  Y la celda leída es la que corresponde a la posición según la definición de §2, calculada fuera del motor
```
No promete volumen de sangre, paridad ni carga parasitaria (no existen).

**S13b — La edad cuenta desde el nacimiento**
```
Dado un mosquito que nace durante el cálculo del día 4 (queda con día de nacimiento 4)
Cuando lo leo con 10 días completados
Entonces su edad es 6
```

**S13c — Un macho informa de su situación respecto de los enjambres**
```
Dado un macho del campo de referencia con semilla 7 y 5 días completados
Cuando lo leo
Entonces indica si está suelto, pendiente o en un sitio y, si está en un sitio, cuál
```

**S13d — Una hembra informa de su inseminación**
```
Dado una hembra del campo de referencia con semilla 7 y 5 días completados
Cuando la leo
Entonces indica si está inseminada y cuántas noches lleva sin inseminar
```

**S14a — Todas las personas son legibles**
```
Dado el campo de referencia con 10 personas, 2 infecciosas, y la movilidad apagada
Cuando leo las personas
Entonces recibo las 10 (también las susceptibles), con identificador, estado (susceptible, expuesto, infeccioso o recuperado),
  días restantes en el estado (vacío si es susceptible), sexo, celda de casa y posición actual
  Y el recuento por estado coincide con el de las estadísticas diarias tras el siguiente día completado
```

**S14b — La movilidad no cambia el identificador de una persona**
```
Dado el campo de referencia con la movilidad encendida y 3 días completados
Cuando leo una persona P a lo largo de 3 días completados
Entonces su identificador y su celda de casa son los mismos cada día
  Y su posición actual puede variar entre el interior de su radio de desplazamiento
```
Nota: celda de casa y posición actual son dos lecturas distintas (§2).

**S15a — Quién picó a quién, último día**
```
Dado el campo de referencia con 10 días completados
Cuando leo las picaduras del último día completado
Entonces cada comida indica el mosquito, la persona o "animal", la fase del día, la celda, la posición y si expuso a la persona
  Y la suma de comidas a personas coincide con las personas picadas de ese día en las estadísticas diarias
```
Solo hay comidas exitosas, no intentos fallidos (no se exponen).

**S15b — Picaduras de un día anterior**
```
Dado el campo de referencia con 10 días completados
Cuando pido las picaduras del día 9
Entonces se rechaza con el motivo "ese día ya no está disponible"
```

**S16 — Charcas**
```
Dado el campo de referencia con 10 días completados
Cuando leo las charcas
Entonces cada una indica identificador, posición, celda, área en m², tipo, si está húmeda o seca y la racha de días secos
  Y, para cada charca, cuántos huevos, larvas y pupas contiene
  Y la suma sobre todas coincide con el total de inmaduros de las estadísticas diarias del último día completado
```
Hasta P3b el identificador es el índice actual y se marca "no estable".

**S17 — Cohortes de inmaduros**
```
Dado el campo de referencia con 10 días completados
Cuando leo las cohortes de una charca
Entonces cada cohorte indica la charca, el día de llegada, la etapa (huevo, larva o pupa), el estadio y el número de individuos
  Y la suma de individuos por etapa coincide con la de esa charca (S16)
```
Hay cohortes, no individuos.

**S18 — Enjambres**
```
Dado el campo de referencia con 10 días completados
Cuando leo los enjambres
Entonces cada uno indica identificador, posición, capacidad y ocupación
  Y la ocupación nunca supera la capacidad
```
La ocupación se define en §2 y hoy no se guarda por sitio: se almacena o se deriva de forma documentada (P1a).

**S19a — Leer constantes**
```
Dado el campo de referencia
Cuando leo una constante por su ruta (por ejemplo de la especie activa) o todas
Entonces recibo su valor con su tipo (número, entero, booleano, cadena, lista o tabla por especie)
  Y las constantes sin uso también se leen, marcadas "sin uso"
```

**S19b — Una ruta inexistente**
```
Dado el campo de referencia
Cuando pido una constante cuya ruta no existe
Entonces se rechaza con el motivo "no existe"
```

### Filtros, convención de celda y casos límite

**S20a — Todo lo que hay en una celda**
```
Dado el campo de carga mayor con semilla 7
Cuando pido todo lo que hay en la celda (fila 3, columna 4)
Entonces recibo exactamente los mosquitos, personas, charcas y enjambres situados en esa celda, y ninguno de otras
```
Una persona está en su posición actual del último día completado; su celda de casa solo se usa si se pide así (§2).

**S20b — Un conjunto de celdas**
```
Dado el campo de carga mayor con semilla 7
Cuando pido un conjunto de celdas
Entonces recibo la unión de lo que hay en cada una, sin duplicados
```

**S20c — Una celda vacía**
```
Dado el campo de carga mayor con semilla 7
Cuando pido una celda sin nada
Entonces recibo listas vacías
```

**S20d — Una celda fuera de la rejilla**
```
Dado el campo de carga mayor con semilla 7
Cuando pido una celda fuera de la rejilla
Entonces se rechaza con el motivo "fuera del mapa"
```

**S21a — Una entidad se encuentra en la celda donde está (prueba dura)**
```
Dado el campo ancho con un mosquito, una persona, una charca y un enjambre en posiciones conocidas,
  repartidas en las latitudes 4,6, 8,0 y 11,4 y en los bordes este y norte,
  y con la celda esperada de cada posición calculada fuera del motor
Cuando pido lo que hay en cada una de esas celdas
Entonces cada entidad aparece en su celda esperada y en ninguna otra
```
**Esta prueba es dura (decisión del autor):** si para que pase hay que cambiar el sistema de celdas del motor, se cambia. La convención métrica es la única (P1b). Verificación previa en §3, hechos 13 y 14.

**S21b — La rejilla de densidad cuenta en la misma celda**
```
Dado el campo ancho del escenario S21a
Cuando leo la rejilla de densidad de adultos
Entonces cada mosquito se cuenta en su celda esperada
```
Hoy fallaría: la rejilla de densidad usa la convención lineal.

**S21c — La siembra cae en la celda elegida**
```
Dado el campo ancho con adultos sembrados en posiciones conocidas, con la celda esperada de cada una calculada fuera del motor
Cuando leo los mosquitos con 0 días completados
Entonces cada adulto sembrado se lee en su celda esperada
```

**S22 — Combinar filtros**
```
Dado el campo de carga mayor con semilla 7
Cuando pido solo las hembras grávidas de un conjunto de celdas
Entonces recibo exactamente ese subconjunto
  Y no aparecen los demás
```

**S23a — Mundo vacío**
```
Dado un campo sin mosquitos ni inmaduros
Cuando leo mosquitos, picaduras y cohortes
Entonces cada lectura devuelve una lista vacía
```

**S23b — Agregado por celdas**
```
Dado el campo de carga mayor con semilla 7
Cuando pido el recuento de mosquitos por celda, separado por sexo
Entonces la suma de todas las celdas coincide con el total de vivos de cada sexo
```

### Una sola fuente

**S24 — Animación, vista de depuración y escenarios ven lo mismo**
```
Dado el campo de referencia con 10 días completados y semilla 7
Cuando cuento las hembras adultas leyendo el estado, en la vista de depuración y en la animación de población
Entonces los tres números son iguales
```

**S25 — Migrar un consumidor no cambia lo que produce (TEMPORAL)**
```
Dado una ejecución de referencia con semilla 7, con la referencia regenerada tras P1b
Cuando la animación y la vista de depuración se generan leyendo el estado por la interfaz nueva
Entonces son idénticas en contenido a las de antes de la migración
```
Es un criterio de salida de P2. La equivalencia está demostrada (§14, 2026-12-10), pero **S25 sigue vigente**: no se retira hasta que el autor lo decida, y entonces se anota en §14. "Idénticas en contenido" no es byte a byte: la columna nueva `born_day` puede cambiar los bytes de la vista de depuración. P2 necesita un adaptador entre las bases de día internas (§3.3).

### Control: constantes (P4)

**S27 — Cambiar una constante numérica estando detenido**
```
Dado el campo de referencia detenido con 5 días completados, temperatura fija de 25 °C y las 20 semillas
Cuando bajo la supervivencia diaria base de los adultos de 0,87 a 0,65 y continúo hasta el día 15
Entonces la lectura de esa constante da 0,65 en todos los días siguientes
  Y el cambio queda anotado en el registro de ediciones con su día
  Y, en media, los adultos vivos al día 15 son menos que sin la edición
```
El modelo acota la supervivencia diaria **efectiva** a [0,60; 0,93] y la multiplica por una curva térmica centrada en 25 °C: con 0,65 la cota inferior actúa fuera de unos 19–31 °C. Por eso el Dado fija 25 °C.

**S28a — Cambiar una constante entera**
```
Dado el campo de referencia detenido, y una constante entera marcada "usada" en el inventario de P1a
Cuando la cambio a otro valor y continúo 3 días
Entonces se lee el valor nuevo, con su tipo entero, en cada uno de esos días
```

**S29 — Cambiar una lista**
```
Dado el campo de referencia detenido
Cuando sustituyo la lista de horas de cada fase del día por otra de la misma longitud
Entonces se lee la lista nueva entera, también tras continuar 3 días
```
Que sumen lo mismo es una condición de rango y queda fuera (D11).

**S30 — Cambiar una constante de una especie**
```
Dado el campo de referencia detenido, temperatura fija de 25 °C y las 20 semillas
Cuando bajo la supervivencia diaria del macho de la especie activa de 0,773 a 0,65 y continúo hasta el día 15
Entonces se lee el valor nuevo
  Y, en media, los machos vivos al día 15 son menos que sin la edición
  Y las constantes de otras especies no cambian
```
Cubre que las copias internas se actualizan (§3, hecho 6).

**S31 — Una constante sin uso no se edita**
```
Dado una constante marcada "sin uso" en el inventario
Cuando intento cambiarla
Entonces se rechaza con el motivo "solo lectura"
  Y el valor no cambia
```
Consecuencia de D6.

### Control: entidades, forzamiento y registro (P4)

**S32a — Añadir un mosquito**
```
Dado el campo de referencia detenido con 5 días completados y 20 mosquitos
Cuando añado una hembra con posición, estado y edad indicados
Entonces hay 21 mosquitos
  Y el nuevo recibe un identificador que no se había usado nunca
  Y se lee con exactamente los valores indicados, con posición y celda coherentes
```

**S32c — Un mosquito añadido persiste y envejece**
```
Dado el escenario S32a, con la hembra añadida con edad 3
Cuando continúo 2 días y la hembra sigue viva
Entonces se lee con su mismo identificador y su edad es 5
```

**S32b — Una hembra añadida cambia el sistema**
```
Dado el campo de referencia detenido con 5 días completados, temperatura fija de 25 °C, una charca permanente y las 20 semillas
Cuando añado una hembra grávida en la misma celda que la charca y continúo 2 días
Entonces, en media, los huevos presentes en esa charca al final del día 2 son más que sin la hembra
```
En el modelo actual la puesta no exige inseminación.

**S33 — Quitar un mosquito**
```
Dado el campo de referencia detenido con un mosquito M
Cuando quito M
Entonces M deja de leerse y el recuento baja en uno
  Y los demás conservan su identificador y sus datos
  Y M no vuelve a aparecer en ningún día posterior, y su identificador no se reutiliza
```

**S34a — Mover un mosquito**
```
Dado el campo ancho con la migración por viento desactivada, detenido, con una hembra H en una posición A
Cuando muevo H a una posición B situada a más de dos alcances diarios de A
Entonces H se lee en B, con su celda coherente
  Y al día siguiente H se lee a menos de un alcance diario de B y a más de un alcance diario de A
```

**S34b — Cambiar el estado de un mosquito**
```
Dado el campo de referencia detenido con una hembra H
Cuando cambio su estado gonotrófico y su estado de infección a "expuesto"
Entonces se leen los valores nuevos
  Y su progreso de incubación es 0
```
Qué campos tienen efecto posterior, cuáles son derivados y cuáles inertes lo fija `catalogo/10`; los inertes solo se comprueban por persistencia.

**S35a — Una persona infecciosa se recupera**
```
Dado el campo de referencia detenido, con transmisión activa, la movilidad apagada y la inmunidad activada
Cuando cambio el estado de una persona a infecciosa y continúo hasta pasar su periodo infeccioso
Entonces se lee infecciosa en los días intermedios y "recuperada" al final del periodo
```
"Periodo infeccioso" es la duración que da la constante correspondiente (leída por S19a).

**S35b — Mover una persona**
```
Dado el campo de referencia detenido con una persona X infecciosa en la celda C1
Cuando muevo a X a la celda C2
Entonces X recibe un identificador nuevo y el anterior deja de leerse
  Y se encuentra al filtrar por C2 y no por C1
  Y conserva su sexo, su estado y los días que le quedan en él
```

**S35c — Añadir una persona**
```
Dado el campo de referencia detenido con 10 personas
Cuando añado una persona
Entonces hay 11, la nueva recibe un identificador que no se había usado y se lee con sus valores
  Y existe en los días siguientes
```

**S36a — Añadir una charca**
```
Dado el campo de referencia detenido, con las 20 semillas
Cuando añado una charca con posición, área en m² y tipo
Entonces aparece con identificador estable, se encuentra al filtrar por su celda y sigue existiendo después
```

**S36e — Una charca añadida recibe huevos**
```
Dado el escenario S36a, con una hembra grávida añadida en la celda de la charca nueva y temperatura fija de 25 °C
Cuando continúo 2 días
Entonces, en media, los huevos presentes en la charca nueva al final del día 2 son más que sin la hembra
```

**S36b — Cambiar el área de una charca**
```
Dado el campo de referencia detenido con una charca P
Cuando cambio su área
Entonces se lee el área nueva en los días siguientes
```

**S36d — Mover una charca**
```
Dado el campo de referencia detenido con una charca P con una cohorte
Cuando la muevo a otra celda
Entonces se encuentra al filtrar por la celda nueva y no por la antigua
  Y conserva su identificador y su cohorte
```
Cambiar el tipo de charca queda fuera de alcance (§13).

**S36c — Quitar una charca**
```
Dado el campo de referencia detenido con una charca P con huevos, larvas y pupas, y hembras que la tienen como destino
Cuando quito P
Entonces P deja de leerse y ninguna cohorte se lee con P como charca
  Y los huevos, larvas y pupas de P ya no cuentan en el total de inmaduros
  Y las hembras que la tenían como destino leen la charca de destino vacía
  Y las demás charcas conservan su identificador
  Y P no vuelve a leerse en ningún día posterior
```

**S37a — Añadir una cohorte**
```
Dado el campo de referencia detenido, con una charca y una cohorte de 100 larvas
Cuando añado 50 huevos en esa charca
Entonces la charca suma 50 huevos más y la suma por etapas sigue coincidiendo con las estadísticas tras el siguiente día completado
```
Una cohorte añadida puede fundirse con otra del mismo día, charca y etapa: se comprueba por recuentos, no por identidad de cohorte.

**S37e — Los individuos añadidos siguen en los días siguientes**
```
Dado el escenario S37a
Cuando continúo 1 día
Entonces los 50 se leen todavía en esa charca (como huevos o ya como larvas), salvo los que hayan muerto
  Y el total no supera 50
```

**S37b — Reducir una cohorte**
```
Dado el campo de referencia detenido con una cohorte de 100 larvas
Cuando cambio su número a 10
Entonces la suma por etapas refleja 10
```

**S37d — Una cohorte a cero desaparece**
```
Dado el campo de referencia detenido con una cohorte de 100 larvas
Cuando cambio su número a 0
Entonces la cohorte deja de leerse
```

**S37c — Quitar una cohorte**
```
Dado el campo de referencia detenido con una cohorte de huevos
Cuando la quito
Entonces deja de leerse, la suma de huevos baja en esa cantidad y no reaparece
```

**S38a — Añadir un enjambre**
```
Dado el campo de referencia detenido
Cuando añado un enjambre con posición y capacidad
Entonces aparece con identificador estable y sigue existiendo después
  Y se encuentra al filtrar por su celda
```

**S38b — Reducir la capacidad sin pasar de la ocupación**
```
Dado un enjambre con capacidad 10 y 6 machos en sitio
Cuando cambio su capacidad a 8
Entonces se lee 8
```

**S38e — Reducir la capacidad por debajo de la ocupación**
```
Dado un enjambre con capacidad 8 y 6 machos en sitio
Cuando cambio su capacidad a 4
Entonces se rechaza con el motivo "capacidad superada" y la capacidad sigue en 8
```

**S38c — Quitar un enjambre deja sueltos a sus machos**
```
Dado el campo de referencia con un segundo enjambre S2 añadido, detenido, con 5 machos asignados al enjambre S
Cuando quito S
Entonces los 5 machos se leen "sueltos" justo después de quitarlo
  Y S no vuelve a leerse en ningún día posterior
```

**S38d — Los machos sueltos vuelan al día siguiente**
```
Dado el escenario S38c con las 20 semillas
Cuando continúo 1 día
Entonces cada uno de los 5 machos que sigue vivo se lee en una posición distinta de la que tenía
  Y cada uno está en otro enjambre o suelto
  Y los que han muerto ya no se leen
```
El vuelo es **obligatorio**: al salir de su enjambre el macho busca otro. Se comprueba a 1–2 días porque a los 30 casi todos habrían muerto y no se demostraría nada. Hoy un macho cuyo sitio desaparece queda atrapado (no vuela ni aparea) por conservar un identificador inexistente (`catalogo/10`, hallazgo 3): la API debe ponerlo en "suelto". Se restringe a los machos del enjambre quitado. "Suelto" incluye el estado de búsqueda.

**S38f — Los machos sueltos siguen volando el segundo día**
```
Dado el escenario S38d, tras 1 día
Cuando continúo un día más
Entonces cada macho que sigue vivo y suelto se lee en una posición distinta de la del día anterior
```

**S39 — Forzamiento editado**
```
Dado el campo ancho con clima (sin serie de lluvia de escenario), detenido con 5 días completados, y las 20 semillas
Cuando fijo la lluvia de la celda (fila 3, columna 4) a 50 mm por día desde el día 6 y continúo hasta el día 10
Entonces la lluvia leída en esa celda es 50 mm en cada día desde el 6 hasta el 10
  Y no se recarga del clima original
  Y, en media, la superficie húmeda de las charcas de esa celda en el día 10 es mayor que sin la edición
```
La edición se mantiene hasta que se cambie de nuevo. Exige una capa de sobrescritura persistente **por motor** (el clima comparte buffers entre clones). El viento no es editable. Que otro motor no cambie lo comprueba S44b.

**S40a — El registro anota cada edición**
```
Dado el campo de referencia con semilla 7, con una constante cambiada en el día 3 y una charca quitada en el día 6
Cuando leo el registro de ediciones tras el día 10
Entonces contiene dos entradas, con su día, operación, objeto y valores
```

**S40b — Repetir un registro de ediciones da el mismo resultado**
```
Dado el registro de ediciones de S40a
Cuando repito la ejecución desde cero con semilla 7 aplicando ese registro hasta el día 10
Entonces el estado completo en el día 10 es idéntico al de la ejecución original
```
Es la única igualdad exacta tras editar: se compara con la repetición, nunca con la ejecución sin editar.

**S41 — Una edición cambia el sistema de población**
```
Dado el campo de referencia ampliado a 200 personas, transmisión activa, población máxima 1.000 y las 20 semillas
Cuando, en el día 5, añado 100 hembras infecciosas repartidas por igual entre las celdas que tienen personas y continúo hasta el día 30
Entonces, en media, las personas infecciosas al día 30 son más que sin las hembras
```

### Rechazos, límites y aislamiento

**S42a — Borrar una constante**
```
Dado el campo de referencia detenido
Cuando intento borrar una constante
Entonces se rechaza con el motivo "las constantes no se borran" y el valor no cambia
```

**S42b — Cambiar una constante que no existe**
```
Dado el campo de referencia detenido
Cuando intento cambiar una constante cuya ruta no existe
Entonces se rechaza con el motivo "no existe"
```

**S42c — Dar a una constante numérica un texto**
```
Dado el campo de referencia detenido
Cuando intento dar a una constante numérica un texto
Entonces se rechaza con el motivo "tipo equivocado" y el valor no cambia
```
Los valores fuera de rango y las sumas incorrectas no se comprueban aquí (D11).

**S42d — Cambiar el identificador o el sexo de un mosquito**
```
Dado el campo de referencia detenido con una hembra H inseminada (elegida observando la ejecución con semilla 7)
Cuando intento cambiar su identificador o su sexo
Entonces se rechaza con el motivo "campo no editable"
```

**S42e — Desinseminar a una hembra**
```
Dado el campo de referencia detenido con una hembra H inseminada
Cuando intento desinseminarla
Entonces se rechaza con el motivo "campo no editable"
```

**S42f — Fijar la celda de un mosquito directamente**
```
Dado el campo de referencia detenido con una hembra H
Cuando intento fijar su celda sin cambiar su posición
Entonces se rechaza con el motivo "campo derivado"
```

**S42g — Quitar o editar una entidad que no existe**
```
Dado el campo de referencia detenido, con un mosquito muerto y una charca ya quitada
Cuando intento quitar o editar el mosquito muerto, o la charca quitada
Entonces se rechaza con el motivo "no existe"
```

**S42h — Añadir una cohorte a una charca quitada**
```
Dado el campo de referencia detenido, con una charca ya quitada
Cuando intento añadirle una cohorte
Entonces se rechaza con el motivo "no existe"
```

**S42i — Rechazo con la ejecución en marcha**
```
Dado el campo de referencia en marcha
Cuando intento editar
Entonces se rechaza con el motivo "la ejecución está en marcha"
```

**S42j — Rechazo con el motor roto**
```
Dado el campo de referencia con el motor roto
Cuando intento editar o avanzar
Entonces se rechaza con el motivo "el motor está roto"
```

**S42k — Editar sin empezar se acepta**
```
Dado el campo de referencia sin empezar
Cuando intento editar
Entonces se acepta (sin empezar equivale a detenido con 0 días completados)
```

**S43a — Límite de un enjambre, en lote**
```
Dado un enjambre de capacidad 10 con 8 machos
Cuando asigno 5 machos más en una sola petición
Entonces se asignan los 2 primeros de la lista
  Y la respuesta informa de que 3 no se aplicaron por "capacidad superada"
```

**S43b — Llegar exactamente al límite**
```
Dado un enjambre de capacidad 10 con 9 machos
Cuando asigno 1 macho más
Entonces se asigna y la ocupación es 10
```

**S43c — Superar el límite, individual**
```
Dado un enjambre de capacidad 10 con 10 machos
Cuando asigno 1 macho más
Entonces se rechaza con el motivo "capacidad superada" y la ocupación sigue en 10
```

**S43d — Siembra por encima de la capacidad**
```
Dado un escenario que siembra 15 machos asignados a un enjambre de capacidad 10
Cuando creo el campo con esa siembra
Entonces la siembra se rechaza entera con el motivo "capacidad superada"
```
Hoy el motor la admite (`mosquito_submodel.cpp:304-307`); cambio de comportamiento en P1b.

**S43e — Población máxima, individual**
```
Dado el campo de referencia con población máxima 25 y 25 mosquitos adultos vivos
Cuando intento añadir un mosquito
Entonces se rechaza con el motivo "población máxima superada"
```

**S43f — Población máxima, en lote**
```
Dado el campo de referencia con población máxima 25 y 22 mosquitos adultos vivos
Cuando añado un lote de 5 mosquitos
Entonces se añaden los 3 primeros de la lista
  Y la respuesta informa de que 2 no se aplicaron por "población máxima superada"
```

**S43g — Colocar fuera de la rejilla**
```
Dado el campo de referencia detenido
Cuando intento colocar una entidad fuera de la rejilla
Entonces se rechaza con el motivo "fuera del mapa"
```

**S43h — Colocar en el borde**
```
Dado el campo de referencia detenido
Cuando coloco una entidad en la posición exacta del borde norte-oeste de la rejilla
Entonces se acepta y se lee en la celda de fila 0, columna 0
```
Los bordes norte y oeste pertenecen a la celda; el sur y el este quedan fuera (§2).

**S44a — Parar un motor no para al otro**
```
Dado dos motores del campo de referencia con la misma semilla
Cuando paro uno en el día 5 y dejo el otro en marcha hasta el día 10
Entonces el primero queda con 5 días completados y el segundo con 10
```

**S44b — Una edición en un motor no afecta al otro**
```
Dado dos motores del campo de referencia con la misma semilla
Cuando cambio una constante y la lluvia de una celda solo en el primero
Entonces el segundo conserva sus valores originales
```

**S45a — Ejecutar hasta el día 0**
```
Dado el campo de referencia sin empezar
Cuando pido ejecutar hasta el día 0
Entonces no ocurre nada y quedan 0 días completados
```

**S45b — Continuar tras el final**
```
Dado el campo de referencia con la simulación terminada (30 días)
Cuando pido continuar
Entonces se rechaza con el motivo "la simulación terminó"
```

**S46 — No se permite quitar personas (D15)**
```
Dado el campo de referencia detenido con una persona X
Cuando intento quitar a X
Entonces se rechaza con el motivo "no se permite quitar personas"
  Y X sigue leyéndose con el mismo identificador
```

## 7. Catálogo de motivos de rechazo (literales exactos)

| Código | Texto | Escenarios |
|---|---|---|
| DAY_PASSED | "el día N ya pasó" | S6 |
| NOT_FOUND | "no existe" | S12, S19b, S42b, S42g, S42h |
| OUT_OF_MAP | "fuera del mapa" | S20d, S43g |
| CAPACITY_EXCEEDED | "capacidad superada" | S38e, S43a, S43c, S43d |
| POPULATION_MAX | "población máxima superada" | S7a, S43e, S43f |
| ENGINE_BROKEN | "el motor está roto" | S42j |
| RUN_IN_PROGRESS | "la ejecución está en marcha" | S9a, S42i |
| CONSTANT_NOT_DELETABLE | "las constantes no se borran" | S42a |
| WRONG_TYPE | "tipo equivocado" | S42c |
| READ_ONLY | "solo lectura" | S31 |
| IMMUTABLE_FIELD | "campo no editable" | S42d, S42e |
| DERIVED_FIELD | "campo derivado" | S42f |
| DAY_UNAVAILABLE | "ese día ya no está disponible" | S15b |
| RUN_ENDED | "la simulación terminó" | S45b |
| REMOVE_NOT_SUPPORTED | "no se permite quitar personas" | S46 |
| (aviso) RUN_ENDED_BEFORE_DAY | código de aviso, no rechazo | S5 |
| (lectura) "sin días" | marcador de estadísticas sin días | S8a |
| (lectura) "fallido durante el día N" | marca de un motor roto | S7b |

Regla de consistencia: una **entidad o ruta inexistente** devuelve NOT_FOUND; un **parámetro inválido** (celda fuera de la rejilla, día pasado) devuelve su propio motivo; una **lista vacía** nunca es error.

## 8. Vocabulario DSL (capa 2, solo firmas)

Implementado en `mal-core/tests/abm_state_api/abm_state_dsl.py`. Esta lista no es exhaustiva de los ayudantes internos.

Acciones `given_*`: `given_reference_field(seed, days, **opciones)`, `given_wide_field`, `given_load_field`, `given_empty_field`, `given_engine_pair(seed)`, `given_seeded_field(spec)`, `given_run_stopped_after(days)`, `given_run_in_progress(day, engine, until)` (la ejecución corre y queda retenida dentro de `day`), `given_population_limit(n)`, `given_transmission_active()`, `given_mobility(on)`, `given_no_wind_field()`, `given_engine_with_cap_exceeded_on_day(day, seed)`. Las opciones de campo son vocabulario de dominio: `people`, `infectious`, `adults`, `swarm`, `second_swarm`, `cohort`, `temperature_c`, `permanent_pool`, `rain_series`, `threads`, `population_limit`, `transmission`, `mobility`, `immunity`, `wind_migration`.
Acciones `when_*`: `when_run_until(day)`, `when_stop_in(n)`, `when_stop_now()`, `when_continue(until)`, `when_release_hold()`, `when_wait_idle()`, `when_read(kind, filter, day)` con `kind` ∈ {mosquitos, personas, picaduras, charcas, cohortes, enjambres, constantes, forzamiento, estadísticas, registro_de_ediciones}, `when_read_one(kind, id)`, `when_read_cells(cells, kinds)`, `when_count_by_cell(kind, by)`, `when_change_constant(path, value)`, `when_add(kind, spec)`, `when_add_batch(kind, specs)`, `when_remove(kind, id)`, `when_edit(kind, id, changes)`, `when_override_forcing(day, cell, variable, value)`, `when_replay(edit_log, seed, until)`.
Lecturas auxiliares: `dump_state`, `read_edit_log`, `read_forcing`, `read_density_grid`, `constants_inventory`, `debug_view_count`, `animation_count`, `consumer_output`, `time_days_loop`, `reference_output`, `completed_days`.
Aserciones: `then_completed_days(n)`, `then_all_share_date(readings, n)`, `then_state_equal(a, b)`, `then_same_identity(before, after)`, `then_rejected(code, text)`, `then_accepted()`, `then_warning(code)`, `then_empty(value)`, `then_engine_broken()`, `then_readable_while_broken(mark)`, `then_sum_matches(parts, total)`, `then_batch_accounting(applied, not_applied, reason)`, `then_mean_difference_over_seed_pairs(run, sign)` (intervalo de confianza del 95 % fijo), `for_each_seed_pair(run)`, `then_median_time_within(with_times, without_times, percent, ci95)`, `then_outputs_equal(a, b)`. Oráculo de celda independiente del motor: `expected_cell(x, y, filas, columnas)`.

## 9. Controladores y simuladores (capa 3) y concurrencia

Todo en Python a través del binding pybind11 (D2). Una prueba que pasa en C++ puede fallar a través del binding; probando siempre por el binding se corrige el binding y la prueba a la vez. Las comparaciones de estado completo y los tiempos (S4, S10) se miden desde Python; si el binding distorsiona un tiempo, se mide el bucle de días dentro de C++ y se invoca desde Python. Los tests C++ existentes no cambian.

**Concurrencia (D12).** El bucle de días corre con el GIL liberado y solo acepta una bandera de "parar" desde otro hilo. Las lecturas y ediciones se rechazan con la ejecución en marcha (S9a, S42i). El estado "en marcha" de las pruebas se consigue lanzando la ejecución en un hilo y reteniendo el día en curso con el gancho de pruebas, de modo que la petición de leer, editar o parar llega con la ejecución realmente en marcha. `given_run_in_progress` retiene el día de forma determinista (gancho de pruebas en la frontera de subpaso, no en el modelo) y `when_release_hold` lo suelta. El binding debe: lanzar excepciones en lugar de cerrar el proceso (hoy `main` llama `std::exit` seis veces); fijar el número de hilos por llamada (hoy es global); tomar el cerrojo de proceso de netCDF que hoy está en `omp critical`; y no exponer los accesos que avanzan el azar (`Coordinator::rng()`, `transmission_mutable()`).

## 10. Esqueleto mínimo (walking skeleton)

**S0a** seguido de **S1** con la lectura de un mosquito (S13a reducido a identificador, sexo y posición). Cruza las cuatro capas: escenario en lenguaje de dominio; DSL `given_reference_field` / `when_run_until` / `when_read_one`; controlador Python sobre el módulo pybind11; motor con frontera de día que se puede pedir parar.

## 11. Fases (derivadas de los escenarios)

| Fase | Contenido | Escenarios que la cierran |
|---|---|---|
| P1a | Módulo pybind11 mínimo y aditivo; parada y lectura; `born_day`; marcador "sin días"; motor roto; índice por celda de mosquitos, charcas y enjambres (con coste cero si no se usa); ocupación por sitio; inventario de constantes sin uso; gancho de prueba para parar dentro de un día. Sin cambiar ninguna salida existente. | S0–S20 (todos los sufijos), S22–S23b, S44a, S45a, S45b (S26 retirado, §14) |
| P1b | Convención única métrica de celda (rejilla de densidad, disparo de brote y semillas); el motor rechaza la siembra por encima de la capacidad; regeneración de los golden con diff revisado. | S21a–S21c, S43d |
| P2 | Migrar la animación y los volcados de depuración a la API, con adaptador de bases de día. | S24, S25 |
| P3 | Migrar el harness de escenarios a la API; las métricas `pending` pasan a observables. **Hecha:** la línea de comandos es ahora una función (`run_cli`) con un gancho; la API construye el motor y escribe los archivos con ese mismo código (`create_engine_cli`, `write_outputs`), y el harness conduce cada ejecución por la API (`ROUTE="api"`). La emergencia de E07 se lee del motor sin `--debug`. | S0a (salidas idénticas a la línea de comandos); los 32 escenarios por la API |
| P3b | Identificadores estables de charcas, cohortes y enjambres (D8). | previo a P4; S16–S18 con ids estables |
| P4 | Copia de la configuración por motor (~75 sitios; referencias `static const` incluidas); capa de sobrescritura del forzamiento por motor; edición de constantes y entidades (un macho cuyo sitio se quita pasa a suelto); límites; registro de ediciones. | S27–S42k, S43a–S43c, S43e–S43h, S44b, S46 |
| P5 | Red y visualizador en tiempo real. | por definir |

## 12. Riesgos y alternativas descartadas

Riesgos: (1) un `throw` dentro de una región OpenMP no lo captura el binding (`mosquito_submodel.cpp:1343` y rutas sin verificar). (2) `omp_set_num_threads` y `omp_set_max_active_levels` son globales. (3) la construcción concurrente de motores exige el cerrojo de netCDF. (4) accesores no const que avanzan el azar. (5) el índice por celda es de 16 bits (límite 32 767 celdas por lado). (6) una edición de una constante derivada (p. ej. velocidad de vuelo) deja incoherente su derivado sin error mientras no se valide (D11). (7) quitar un mosquito por swap-remove cambia el flujo de los demás (coherente con D7, escrito aquí). (8) el índice por celda perezoso puede costar aunque no se use si se mantiene en cada movimiento.  (El coste sin uso ya no se mide: S26 retirado.) (9) añadir `born_day` puede cambiar los bytes de la vista de depuración si vuelca todas las columnas. (10) las estadísticas diarias no se recalculan al editar: las igualdades con ellas se exigen tras el siguiente día completado. (11) Cuelgue al ejecutar dos motores CLI grandes en un proceso: no reproducido en unos 40 motores creados en secuencia; sin resolver (constantes-sin-efecto.md §7.4). (12) Las conversiones de metros usan las dimensiones del AOI en mosquitos y personas, y las del entorno en charcas: diferencia pendiente de decisión del autor (constantes-sin-efecto.md §7.3). (13) `seeding.cpp` usa 111,32 km por grado en la búsqueda del parche más cercano (haversine); no afecta a la asignación de celda de D13, que usa `kMetresPerDegLat`; residual de bajo riesgo (constantes-sin-efecto.md §7.7).

Alternativas descartadas: flujo de azar por mosquito (alternativa descartada de D7; mejora futura); rollback por copia diaria del estado (alternativa descartada de D9; coste); edición de constantes sobre la configuración global (D1; las copias internas no se actualizarían); mutex por motor en P1 (D12; se difiere a P5); recortar o fusionar escenarios (el autor decidió conservar todos: cada uno prueba algo distinto).

## 13. Fuera de alcance

- Los problemas internos de cada uno de los 32 escenarios actuales (se retoman con la API disponible).
- Cambios de modelo: volumen de sangre, paridad, carga parasitaria, ITN/IRS, edad e inmunidad humanas, intentos fallidos por mosquito.
- Rangos y sumas de constantes al editar (D11).
- Flujo de azar por mosquito.
- Quitar personas (D15).
- Cambiar el tipo de una charca.
- Defectos del harness (`pending` contado como pasado, gates vacíos): trabajo aparte.
- Red y visualizador (P5).

## 14. Registro de cambios de la especificación

Equivalencias de numeración: la v1 tenía S1–S22 (sin S0); la v2 añadió S0 y reescribió S11–S22 y S23–S43; la v3 añade sufijos y S44–S46. Las filas de abajo indican la versión del identificador entre paréntesis; sin paréntesis, es la v2.

| Fecha | Escenario | Antes | Después | Motivo |
|---|---|---|---|---|
| 2026-12-09 | S19 (v1) → S25 | migrar consumidor, sin retirada | TEMPORAL, se retira al demostrar la equivalencia | Autor |
| 2026-12-09 | S17 (v1) → S20 | filtro por región norte/sur | por celda o conjunto de celdas | Autor |
| 2026-12-09 | — | sin S0 | S0 (binding) | D2 |
| 2026-12-09 | S26 | umbral 1 % | 2 % | D4 |
| 2026-12-09 | S21–S22 (v1) → S27–S43 | dos escenarios de control | uno por tipo de dato y objeto, con rechazos | Autor; catálogo |
| 2026-12-09 | S7, S8 | no existían | fallo del motor y convención de día | D9, D10 |
| 2026-12-09 | S42 | valor fuera de rango rechazado | solo errores estructurales | D11 aplazada |
| 2026-12-09 | S18 | "sobre capacidad" si la siembra supera K | nunca se supera (S43) | Autor |
| 2026-12-09 | S21 | una celda por posición en campo pequeño | campo ancho y prueba dura | Verificación; autor |
| 2026-12-09 | S36 | quitar charca con inmaduros se rechaza | se quita con todo lo que contiene | Autor |
| 2026-12-09 | S38 | machos sueltos | sueltos y vuelan; se comprueba a 1–2 días | Autor |
| 2026-12-09 | S39 | forzamiento solo ese día | se mantiene de ahí en adelante | Autor |
| 2026-12-09 | S27–S41 | comparación de efecto sobre el resto | persistencia más efecto medible por pares de semillas | Autor (D7) |
| 2026-12-09 | S43 | no existía | límites | Autor |
| 2026-12-09 | S32, S36 | hembra "inseminada y grávida" | hembra grávida | `catalogo/10` |
| 2026-12-09 | v2 §6 | seis comportamientos propuestos | siete aprobados | Autor |
| 2026-12-09 | S3, S9 | calculando un día; lectura durante el día | parada por bandera; lecturas solo detenido | D12 (revisión) |
| 2026-12-09 | S31 | edición de constante sin uso | rechazo "solo lectura" | D6 (revisión) |
| 2026-12-09 | S32, S36 | "huevos de ella" | huevos de la charca por pares de semillas | D14 (revisión) |
| 2026-12-09 | S34 | alcance como cota | dos alcances, sin viento, dentro y fuera | Revisión |
| 2026-12-09 | S38 | capacidad reducible por debajo de la ocupación; todos los machos | rechazo; solo los del enjambre quitado | Revisión |
| 2026-12-09 | S35 | identidad conservada al mover | identificador nuevo | D15 (revisión) |
| 2026-12-09 | S15 | "salvo que se haya capturado" | rechazo "ese día ya no está disponible" | Revisión |
| 2026-12-09 | S23, S32, S36, S37, S38, S42, S43 | Gherkin con Dado tras Entonces | divididos en escenarios de una conducta con sufijo | Revisión |
| 2026-12-09 | — | sin S4b, S44, S45, S46 | repetibilidad, aislamiento, límites de ejecución y quitar personas | Revisión (cobertura) |
| 2026-12-09 | — | sin glosario ni catálogo de motivos | §2 y §7 | Revisión |
| 2026-12-09 | P1 | una fase | P1a y P1b | D13 (revisión) |
| 2026-12-09 | S44 | en P1a | S44a en P1a, S44b en P4 | Revisión 2 |
| 2026-12-09 | todos los que encadenaban varios Cuando/Entonces o escondían escenarios | un bloque con varias conductas | un escenario por conducta con sufijo (S0a–c, S7a–b, S8a–b, S9a–b, S13a–d, S14a–b, S15a–b, S19a–b, S20a–d, S21a–c, S28a–b, S32a–c, S34a–b, S35a–c, S36a–e, S37a–e, S38a–f, S40a–b, S42a–k, S43a–h, S44a–b, S45a–b) | Revisión 2; regla 7 de §6 |
| 2026-12-09 | S14 | "2 infectadas"; celda sin distinguir casa y posición | infecciosas; celda de casa y posición actual; S14b con movilidad | Revisión 2; autor |
| 2026-12-09 | S29 | "se aplica de una vez" y "misma suma" | solo se lee la lista nueva; la suma es de D11 | Revisión 2 |
| 2026-12-09 | S36c | "no emergen mosquitos de ella" | observable: ninguna cohorte con esa charca y destino vacío | Revisión 2 |
| 2026-12-09 | S39 | incluía que otro motor no cambia | pasa a S44b | Revisión 2 |
| 2026-12-09 | S27, S30, S32b, S36a, S39, S41 | "es positiva" | con intervalo de confianza del 95 % y ventana; S27 y S30 con temperatura fija | Revisión 2 |
| 2026-12-09 | §2 | celda sin definición | origen, orientación, bordes y fórmula | Revisión 2 |
| 2026-12-10 | §2 Celda | posición en metros "desde el origen noroeste" | origen suroeste, como el motor (fórmula explícita) | Detectado al construir el arnés; aclaración, no cambia ningún escenario |
| 2026-12-10 | capa 1 | v3.2 en revisión | congelada | Aprobación del autor |
| 2026-12-10 | §8, §9 (capa 2) | lista de firmas previa a construir el arnés | firmas reales; se retira `given_stop_requested_during_day` (S3 usa `given_run_in_progress`) | Revisión Goldfish de capas 2 y 3; no cambia ningún escenario |
| 2026-12-10 | S29 (test) | la ruta `mobility.phase_hours` | `integration.phase_duration_hours` (la clave real, lista de 4 horas, usada por el motor) | Revisión independiente (subagente): la clave original no existe en el modelo; el autor aprobó aplicar la enmienda si el revisor lo confirmaba |
| 2026-12-10 | S30 | `species.active.male.daily_mort_basal`, de 0,87 a 0,65 | `species.active.male_daily_survival`, de 0,773 a 0,65 (0,87 es la supervivencia basal del adulto, no la del macho) | Revisión independiente; aprobado por el autor |
| 2026-12-10 | S35a | `transmission.infectious_period_days`; inmunidad desactivada | `transmission.human_infectious_days`; inmunidad activada (sin inmunidad el estado final es susceptible, `human_state.cpp:652-656`) | Revisión independiente; aprobado por el autor |
| 2026-12-10 | S32b, S36e | huevos presentes al final del día 3 | al final del día 2 (los huevos eclosionan en dos días; el día 3 ambos brazos dan 0) | Verificación del fixture; aprobado por el autor |
| 2026-12-10 | S25 | temporal, pendiente de demostrar | equivalencia demostrada: la animación y la vista de depuración leídas por la vista de estado compartida (`state_view`) dan el mismo contenido que la lectura directa anterior; queda para retirar cuando el autor lo decida | P2 |
| 2026-12-10 | P1b (golden) | regenerar los golden con un diff revisado | No se regeneraron: los fixtures 8 × 8 coinciden byte a byte con la convención única de celda (commit `09c22f6`). Registro añadido después, a partir del historial git | Verificación |
| 2026-12-10 | S28b | cambiar una constante booleana marcada "usada" | retirado: ninguna constante booleana está en uso (la única, `aestivation_supported`, no se lee); si una constante booleana pasa a usarse, se escribe de nuevo | Decisión del autor |
| 2026-12-11 | S0a | el recuento, los días y un mosquito coinciden con un segundo motor del binding; tipos esperados | los archivos de salida finales de una ejecución por la línea de comandos compilada y de otra por la API son idénticos byte a byte (la API usa el mismo código para construir y escribir) | Decisión del autor |
| 2026-12-11 | P3 | solo E07 pasaba a la API; el resto seguía por el manifiesto | la línea de comandos se convierte en `run_cli` con un gancho (`RunHook`); la API (`create_engine_cli`, `write_outputs`) construye y escribe con ese código; el harness corre los 32 escenarios por la API. Todos los archivos de las ejecuciones por la API son idénticos a los de la línea de comandos (E07 comprobado archivo a archivo; el resto, por sus pruebas) | Decisión del autor |
| 2026-12-11 | S26, D4 | coste sin uso: cociente de tiempos ≤ 1,02 | retirados (decisión del autor) | Decisión del autor |
| 2026-12-11 | S4b | ejecutar con 1 hilo dos veces y con 4 una tercera | ejecutar tres veces (el número de hilos confundía y es un ajuste de ejecución) | Decisión del autor |
| 2026-12-11 | S35b | X conserva solo el identificador nuevo | X, infecciosa, además conserva su sexo, su estado y los días que le quedan (antes volvía susceptible); el test se escribió antes y falló con el comportamiento anterior | Decisión del autor |
| 2026-12-11 | S27, S29, S30, S36c, S37e | aserciones débiles | S27 y S30 comprueban el valor de partida (0,87 y 0,773); S29 exige la misma longitud; S36c exige una charca con huevos, larvas y pupas y hembras que la tienen de destino (semilla 3, día 2); S37e exige que los 50 sigan como huevos o larvas y no haya pupas nuevas. Sin cambio de Gherkin | Revisión independiente; aprobado por el autor |
| 2026-12-11 | D1, P4 (forma de la copia) | cada motor instala sus constantes en la configuración del proceso bajo un cerrojo, antes de cada día | igual, y además las estructuras que copiaron el YAML al construirse se rederivan en la frontera de día tras una edición: parámetros de charcas y cohortes (y la fila de salinidad de la especie), ciclo gonotrófico, cascada de percepción, parámetros y duraciones de estados de la transmisión (para quien entre en el estado después) y movilidad. Un barrido de todas las constantes en uso bajó de 250 a 76 las que no cambian nada en las configuraciones probadas (referencia, transmisión con personas infecciosas, sequía, carga mayor, paisaje de hospedadores); las que quedan se leen en vivo en cada uso (viento, desecación, fusión de cohortes…) y no tienen copia que refrescar. En la pasada anterior, las 20 constantes marcadas `construction_only` (lista de `d3c9e7b`) se consideraban sin efecto en un motor ya construido. Hoy el inventario marca solo seis (`constants_construction.txt`: `geodesy.earth_radius_m`, `host_seeking.indoor_attraction_add`, `host_seeking.indoor_fraction_rural`, `host_seeking.indoor_fraction_urban`, `host_seeking.urbanicity_add` e `ingest.cell_size_hint_m`), y editarlas se rechaza como solo lectura. De las otras 14: las ocho de charcas (`pools.area_*`, `pools.n0_per_km2`, `pools.shoreline_width_m`, `pools.water_block_min_fraction`) y las dos de enjambres (`mating.swarm_markers_per_km2`, `mating.swarm_min_separation_m`) pasaron a efectivas con condición (sección 5 de `constantes-sin-efecto.md`); `mobility.male_fraction_default` también es condicional; `ingest.nodata_sentinel` pasó a efectiva (escribe el NoData en las salidas); `ingest.residential_from_indoor_frac` pasó a sin uso; `pools.block_degrees` pasó a identidad del artefacto (`api_fixed`). Ninguna pasó a condición inicial, que son `pluvial.cold_start_z` y las dos siembras iniciales. Pruebas de efecto en `test_07_constants_take_effect.py`. La copia real por motor (sin cerrojo, motores en paralelo) queda como deuda para P5 | Revisión independiente; aprobado por el autor |
| 2026-12-11 | Pasada de constantes (grupos 1 a 7, tests `test_07` a `test_14`; listas `constants_*.txt`) | Inventario con 20 constantes `construction_only` (lista de `d3c9e7b`) y listas de constantes sin uso y de construcción | Categorías nuevas en `constants_*.txt`: `python_only` (Python del pipeline), `identity` (identidad del artefacto o del modelo) y `api_fixed` (la API la deja fija por motivo propio). Condiciones iniciales antes del día 1 (`pluvial.cold_start_z`, `transmission.initial_human_prevalence`, `transmission.initial_vector_infected_frac`). Filas de especie no activa en solo lectura (`READ_ONLY`, "solo se lee la especie activa"). Charcas: el registro se regenera en la frontera de día y las ediciones del usuario sobreviven. Campo de sitios de enjambre: se regenera al editar sus constantes y conserva los sitios existentes (`919db86`). `thermal.efd_max_eggs_per_day` toma efecto: se lee en vivo y se rechaza un valor negativo. `geodesy.earth_radius_m` queda en solo lectura por protección. `ingest.nodata_sentinel` pasa a efectiva en las salidas. Quedan seis marcadas `construction_only` (ver la fila de D1, P4 y la sección 4.7 de `constantes-sin-efecto.md`) | Decisión del autor |
| 2026-12-11 | D12 (aclaración) | las ediciones se rechazan con la ejecución en marcha | las ediciones se aplican siempre en la frontera de día, nunca a mitad de día: se aceptan solo con la ejecución detenida y cuentan desde el día siguiente | Decisión del autor |
| 2026-12-11 | §2 (celda) | tres implementaciones del borde (API, motor, charcas) | una sola (`xy_to_cell`, `aoi.hpp`): borde norte y oeste dentro de la celda; el motor, las charcas y la API la usan; prueba en una línea exacta | Revisión independiente; aprobado por el autor |
| 2026-12-11 | S21c | la celda leída se comparaba con la del propio punto leído | oráculo independiente: lat/lon → posición métrica → celda, con constantes del plan | Revisión independiente; aprobado por el autor |
| 2026-12-11 | §7 y capa 3 | marcas, avisos y errores producidos por el driver | `sin días`, `fallido durante el día N`, `RUN_ENDED_BEFORE_DAY`, `NOT_FOUND`, `OUT_OF_MAP` y `DAY_UNAVAILABLE` los produce el binding. Los textos literales de §7 y los filtros por clave viven en el driver (capa 3): son presentación | Revisión independiente; aprobado por el autor |

Tras la aprobación de la capa 1, todo cambio nuevo se anota aquí con fecha, escenario, antes/después y motivo.
