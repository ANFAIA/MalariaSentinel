# API de estado del ABM (lectura, control de ejecución y edición)

Estado: **borrador v2.2 (ATDD), aprobado por el autor; en revisión Goldfish** · rama `sim/abm-state-api` · worktree `MalariaSentinel-api`
Método: EGM + ATDD. Primero el comportamiento observable (escenarios de aceptación, §5). Módulos, clases y ficheros se derivan después, de los tests que fallen. La capa 1 queda **congelada** cuando el autor la apruebe tras la revisión.
Las decisiones D1–D11 están cerradas (§3). Los comportamientos que el catálogo no determinaba (límites, quitar personas, convención de celda, etc.) fueron aprobados por el autor el 2026-12-09 (§5, "Comportamientos aprobados"). Esta versión incorpora la verificación de S21, las reglas de límites, el criterio de prueba de las ediciones y la prueba dura de S21 y S38.

## 1. Contexto y objetivo

Una única API de bajo nivel, en C++, para observar y modificar el estado del ABM, con la parada en frontera de día como pieza central. Es el único punto de entrada de: (1) los escenarios E00…E42, (2) la generación de GIF, (3) la depuración, (4) a futuro, un visualizador en directo con zoom e interacción.

Hoy cada consumidor lee por una vía distinta, y el harness de escenarios lanza el binario y lee ficheros, así que solo ve lo que esos ficheros escriben. Con una sola fuente, los escenarios miden con más detalle y quien revisa el ABM puede abrir la caja negra.

Material de apoyo (en esta carpeta): `p0-inventario-fuentes.md`, `catalogo/01…10` (catálogo del ABM por familia y efecto de editar cada campo; salida de agentes, verificada por muestreo donde se indica), `analisis-escenarios.md` e `informes-escenarios/` (revisión de los 32 escenarios actuales).

## 2. Hechos del código que condicionan el diseño

Base `main` a3881af; lectura estática. Detalle y citas en `catalogo/`.

1. **La frontera de día es una barrera real.** `Engine::step()` (`engine.cpp:382`) avanza un día completo. El paralelismo son regiones `omp parallel for` con barrera implícita; no hay `std::thread` (`catalogo/09`). Pausar y leer entre dos `step()` es seguro.
2. **Si `step()` lanza, no hay rollback:** el estado queda mutado y la fecha sin avanzar (`engine.cpp:432-438`).
3. **Dos convenciones de día:** `snapshot()` usa el índice del día siguiente; `last_day_stats().day` el del día completado.
4. **Identidades:** mosquito `uid` (estable), humano `human_id = (celda<<32)|slot` (estable mientras no se compacten slots), charca y cohorte solo por índice de vector (**no estable**). Los índices de mosquito cambian al morir otro (swap-remove).
5. **El azar de los adultos es un flujo compartido** que se consume en orden de índice; editar cambia las trayectorias de todos los demás (D7).
6. **La configuración es un singleton inmutable** (`load_config()`, 75 llamadas), copiada en `SpeciesParams`, `CascadeParams`, `PoolParams`, `TransmissionParams`, `GonotrophicParams` al construir el motor. El C++ no valida valores (`catalogo/08`).
7. **Datos que no existen en el modelo** (cambio de modelo, fuera de esta API): volumen de sangre por mosquito, paridad, número de cópulas, carga parasitaria, ITN/IRS, edad e inmunidad humanas, intentos fallidos de picadura, día de infección por persona.
8. **Datos que existen y hoy no se exponen:** humanos susceptibles, inmaduros individuales, eventos de picadura por persona, sitios de enjambre, campos gonotróficos y EIP.
9. **La edad del adulto no existe:** `stage_age` no se incrementa nunca. Se añade `born_day` (D3).
10. **Solo los humanos tienen índice por celda.** Mosquitos, charcas y enjambres tienen celda pero no índice; no hay "todo lo que hay en la celda" (`catalogo/07`).
11. **El forzamiento diario (lluvia, temperatura, salinidad, viento) se recarga cada día** y sobrescribe cualquier edición; solo z es estado persistente.
12. **Datos de un solo día:** el registro de picaduras se vacía al inicio del día siguiente.
13. **Dos convenciones de celda conviven** (verificado, ver S21). La métrica (SoA de mosquitos `row/col`, charcas, humanos, `xy_to_cell`) y la lineal en grados (rejilla de densidad de adultos del COG y semillas de siembra: `coordinator.cpp:119-124, 189-193`, `mosquito_submodel.cpp:1715-1734`). En un campo pequeño coinciden; en uno del tamaño de Ghana difieren hasta 5 columnas en los extremos (cálculo en S21). La orientación norte-sur es coherente entre clima y anfitriones (fila 0 = norte).

## 3. Decisiones (cerradas)

| Id | Decisión |
|---|---|
| D1 | Constantes **legibles** desde P1 (todas, usadas o no, en solo lectura). **Editables** desde P4, con una copia de la configuración por motor. Hasta P4 la configuración sigue siendo el singleton. |
| D2 | Todas las pruebas, en Python, a través de pybind11. El escenario **S0** valida el propio binding antes que ningún otro. No se usa GoogleTest para estos escenarios. |
| D3 | Se añade `born_day` al mosquito; edad = días completados − `born_day`. No altera ningún cálculo. |
| D4 | Coste con la API sin uso: hasta un **2 %** (mediana de varias repeticiones; máquina y método fijados). |
| D5 | La pausa y el control son **por motor**; cada rollout es un motor. |
| D6 | Las constantes sin uso en el motor se exponen en solo lectura. El volumen de sangre por mosquito no existe: cambio de modelo, fuera de esta API. |
| D7 | **(b)** y criterio de prueba de las ediciones: tras editar **no se compara el comportamiento posterior con el de una ejecución sin editar** (cambiará). Se comprueba que (1) la edición **persiste de ahí en adelante** (lo añadido sigue añadido, lo quitado sigue quitado, lo editado continúa desde el valor nuevo) y (2) la edición **cambia algo medible** en el elemento editado o su entorno, con pruebas forzadas (S32–S41). Las lecturas, en cambio, **no modifican nada** (S10). Solo S4, S10 y S40 (repetir el mismo registro) exigen igualdad exacta. Flujo de azar por mosquito queda como mejora futura independiente. |
| D8 | Charcas y cohortes reciben **id estable** antes de P4. En P1 la lectura expone el índice actual marcado "no estable entre ediciones". |
| D9 | Si `step()` lanza, el motor queda **"roto"**: rechaza más `step()` y edición, permite leer (el estado se marca como del día fallido). |
| D10 | Convención única: **días completados** (0 antes del primer paso), en lecturas e instantáneas. |
| D11 | La validación de valores al editar constantes **queda fuera de esta rama**: se resolverá en otra rama que convierte el ABM en binding Python↔C++ sin CLI (toda ejecución pasa por Python y por el validador existente). Aquí solo se rechazan errores estructurales (constante inexistente, tipo equivocado, borrado). |

Consecuencia de D2 y D11 sobre el alcance: esta rama incluye un **módulo pybind11 mínimo y aditivo** para la API de estado (la CLI actual no se toca). La otra rama lo absorberá.

## 4. Requisitos y trazabilidad

| Requisito | Escenarios |
|---|---|
| El binding funciona y no oculta fallos | S0 |
| Parar en el día X, dentro de N días, o ya, sin partir un día | S1, S2, S3 |
| Parar y reanudar es transparente | S4 |
| Casos límite de la parada | S5, S6 |
| Fallo del motor controlado | S7 |
| Convención de día única | S8 |
| Leer solo en punto coherente; observar no altera | S9, S10 |
| Identidad estable de mosquitos | S11, S12 |
| Leer mosquitos, humanos, picaduras, charcas, cohortes, enjambres, constantes | S13–S19 |
| Filtrar y agregar por celdas; mundo vacío | S20–S23 |
| Una sola fuente (GIF, depuración, escenarios) | S24, S25 |
| Coste mínimo sin uso | S26 |
| Editar constantes (por tipo) | S27–S31 |
| Editar mosquitos, humanos, charcas, cohortes, enjambres (persistencia y efecto) | S32–S38 |
| Ningún límite se supera | S43 |
| Editar el forzamiento | S39 |
| Reproducir un registro de ediciones | S40 |
| Efecto de las ediciones (propiedades forzadas) | S41 |
| Rechazos (negativos) | S42 |

Sin escenario, a propósito: el visualizador en directo y la red (P5), que no son verificables sin definir qué ve un usuario; la validación de valores (D11); los datos que son cambio de modelo.

## 5. Escenarios de aceptación (capa 1, Gherkin)

Reglas: sin tecnología (nada de ficheros, formatos ni clases del motor). Sistema estocástico: cada escenario fija la semilla en el Given; se exige igualdad exacta solo donde el determinismo la garantiza, y propiedades o cotas en el resto (D7). **Reglas de edición:** (1) una edición se prueba por persistencia y por efecto medible, no por igualdad con la ejecución sin editar (D7). (2) **Ningún límite se supera:** una edición individual que lo superaría se rechaza con error; una inserción en lote (p. ej. varios machos en un enjambre) se aplica hasta el límite e informa de cuántos no se aplicaron. (3) Quitar una entidad quita también todo lo que contiene. **Campo de referencia:** 2 charcas, 1 enjambre, 20 mosquitos adultos y 10 humanos, semilla 7, 30 días. **Campo de carga mayor:** el mismo con 20.000 mosquitos.

### Binding

**S0 — El binding funciona de extremo a extremo**
```
Dado el campo de referencia con semilla 7, creado desde Python
Cuando avanzo 3 días y leo el recuento de mosquitos vivos, la fecha y un mosquito por su identificador
Entonces el recuento, la fecha y el mosquito coinciden con los que da el propio motor en esa ejecución
  Y los tipos de los valores son los esperados (enteros, reales, listas)
  Y un error del motor llega a Python como error con su mensaje, no como cierre del programa
  Y los datos leídos no cambian si el motor sigue avanzando (son copias coherentes)
```
Puerta de todo el resto: si S0 falla, ningún otro escenario es interpretable.

### Ejecución y parada

**S1 — Parar en el día X**
```
Dado el campo de referencia sin empezar
Cuando pido ejecutar hasta el día 5
Entonces la ejecución se detiene con 5 días completados
  Y todos los mosquitos vivos y los humanos reflejan el mismo día
```

**S2 — Parar dentro de N días**
```
Dado el campo de referencia detenido tras 2 días completados
Cuando pido parar dentro de 3 días y continúo
Entonces se detiene con 5 días completados
```

**S3 — Parar ya espera al fin del día en curso**
```
Dado el campo de referencia en marcha, calculando un día
Cuando pido parar ya
Entonces se detiene con un número entero de días completados, el del día que estaba en curso
  Y el estado leído es el del final de ese día
```

**S4 — Parar y reanudar no cambia el resultado**
```
Dado el campo de referencia con semilla 7
Cuando lo ejecuto hasta el día 10 de una vez
  Y por otro lado hasta el día 5, detenido, y continúo hasta el día 10
Entonces el estado completo en el día 10 es idéntico en ambos casos
```

**S5 — Parar más allá del final**
```
Dado el campo de referencia de 30 días
Cuando pido ejecutar hasta el día 45
Entonces termina en el día 30 y avisa de que el día pedido no se alcanzó
```

**S6 — Parar en un día ya pasado**
```
Dado el campo de referencia detenido tras 8 días completados
Cuando pido ejecutar hasta el día 5
Entonces se rechaza con el motivo "el día 5 ya pasó" y el estado no cambia
```

**S7 — Un fallo deja el motor "roto" pero legible (D9)**
```
Dado un campo con un límite de población que se superará en el día 4
Cuando ejecuto hasta el día 10
Entonces la ejecución falla en el día 4 con el motivo "población excedida"
  Y el motor queda marcado como roto
  Y pedir avanzar o editar se rechaza con el motivo "el motor está roto"
  Y leer el estado sigue funcionando y lo marca como "del día 4, fallido"
```

**S8 — El día se cuenta igual en todas partes (D10)**
```
Dado el campo de referencia sin empezar
Entonces los días completados son 0, y la lectura de estadísticas diarias lo indica como "sin días"
Cuando avanzo 1 día
Entonces los días completados son 1 en la lectura de estado, en las estadísticas diarias y en la instantánea
```

### Lectura del estado

**S9 — Lectura solo en un punto coherente**
```
Dado el campo de referencia en marcha, a mitad del cálculo de un día
Cuando pido el estado
Entonces recibo el del último día completado, nunca valores a medias
```

**S10 — Observar no altera la simulación**
```
Dado el campo de referencia con semilla 7
Cuando lo ejecuto 30 días leyendo todo el estado cada día
  Y por otro lado 30 días sin leer nada
Entonces el estado final es idéntico en ambos casos
```

**S11 — Un mosquito conserva su identidad**
```
Dado un mosquito M identificado en el día 3
Cuando otros mosquitos mueren y nacen entre los días 3 y 10
Entonces M, si sigue vivo, se lee con el mismo identificador y sus propios datos
  Y ningún otro se lee con el identificador de M
```

**S12 — Un mosquito muerto deja de leerse**
```
Dado un mosquito M que muere en el día 6
Cuando leo tras el día 6
Entonces M no aparece entre los vivos
  Y pedirlo por su identificador responde "no existe o ha muerto", sin fallo
```

**S13 — Datos de un mosquito adulto**
```
Dado un mosquito adulto del campo de referencia
Cuando lo leo
Entonces recibo: identificador, sexo, posición en metros y celda (coherentes entre sí),
  edad en días (días completados − día de nacimiento), estado del ciclo gonotrófico,
  días en ese estado, ciclos completados, estado de infección (susceptible, expuesto, infeccioso),
  progreso de incubación, charca de destino del día, y, si es macho, enjambre (suelto, pendiente o sitio);
  si es hembra, si está inseminada y noches sin inseminar
Y un mosquito nacido en el día 4 tiene, en el día 10, edad 6
```
No promete volumen de sangre, paridad ni número de cópulas (no existen en el modelo).

**S14 — Todos los humanos son legibles**
```
Dado el campo de referencia con 10 humanos, 2 infectados
Cuando leo los humanos
Entonces recibo los 10 (también los susceptibles), con identificador, estado (susceptible, expuesto,
  infectado, recuperado), días restantes en el estado, sexo, celda y posición
Y el recuento por estado coincide con el de las estadísticas diarias
```

**S15 — Quién picó a quién**
```
Dado el campo de referencia tras 10 días, leído justo tras el día 10
Cuando leo las picaduras del día 10
Entonces cada comida indica el mosquito, la persona (o "animal"), la fase del día, la celda y la posición,
  y si expuso a la persona
  Y la suma de comidas a personas coincide con el total de picaduras a humanos de ese día
```
Solo hay comidas exitosas (no intentos fallidos) y solo existen para el último día completado: pedir el día 7 estando en el día 10 se rechaza con "ese día ya no está disponible", salvo que se haya capturado.

**S16 — Charcas**
```
Dado el campo de referencia tras 10 días
Cuando leo las charcas
Entonces cada una indica identificador, posición, celda, área, tipo, si está húmeda o seca y la racha de días secos
  Y, para cada charca, huevos, larvas y pupas que contiene
  Y la suma sobre todas coincide con el total de inmaduros del recuento diario
```
Hasta P3b el identificador es el índice actual y se marca "no estable entre ediciones" (D8).

**S17 — Cohortes de inmaduros**
```
Dado el campo de referencia tras 10 días
Cuando leo las cohortes de una charca
Entonces cada cohorte indica charca, día de llegada, etapa, estadio y número de individuos
  Y la suma de individuos por etapa coincide con la de la charca (S16)
```

**S18 — Enjambres**
```
Dado el campo de referencia
Cuando leo los enjambres
Entonces cada uno indica identificador, posición, capacidad y ocupación de la última noche
  Y la ocupación nunca supera la capacidad
```
Hoy una siembra explícita puede superar la capacidad (`mosquito_submodel.cpp:304-307` no lo comprueba): con la regla de límites (§5) esa siembra se rechaza o se limita (S43). Es un cambio de comportamiento del motor a incluir en P1.

**S19 — Constantes**
```
Dado el campo de referencia
Cuando leo una constante por su ruta (p. ej. de una especie) o todas las constantes
Entonces recibo su valor con su tipo (número, entero, booleano, cadena, lista o tabla por especie)
  Y las constantes que el motor no usa también se leen, marcadas como "sin uso"
  Y pedir una ruta inexistente responde "no existe", sin fallo
```

### Filtros, agregados y casos límite

**S20 — Filtrar por celdas**
```
Dado el campo de carga mayor
Cuando pido todo lo que hay en la celda (fila 3, columna 4)
Entonces recibo exactamente los mosquitos, humanos, charcas y enjambres situados en esa celda, y ninguno de otras
Cuando pido un conjunto de celdas
Entonces recibo la unión de lo que hay en cada una, sin duplicados
Cuando pido una celda vacía
Entonces recibo listas vacías, no un error
Cuando pido una celda fuera del mapa
Entonces se rechaza con el motivo "celda fuera del mapa"
```
La celda es la unidad de filtrado y de agregación. La numeración de filas (la 0 es el norte) queda fijada en la lectura de la rejilla.

**S21 — Una entidad se encuentra en la celda donde está**
```
Dado un campo del tamaño de Ghana (unos 551 × 779 celdas) con un mosquito, un humano, una charca y un enjambre
  en posiciones conocidas, incluidas las cercanas a los bordes este y norte
Cuando pido la celda de cada posición y luego lo que hay en esa celda
Entonces cada entidad aparece en la celda que contiene su posición
  Y la rejilla de densidad de adultos asigna cada mosquito a esa misma celda
```
**Verificado (2026-12-09).** (a) La orientación norte-sur es **coherente**: en los datos reales de Ghana el edificado del clima y la población de anfitriones solo se correlacionan (0,575) con las filas en el mismo orden; con una de ellas invertida la correlación es −0,03; el anfitrión tiene `y` descendente (fila 0 = norte) y el clima se normaliza a fila 0 = norte con la inversión de `env_reader`. (Queda sin comprobar directamente el comportamiento de GDAL sobre el NetCDF del clima, que no tiene georreferencia.) (b) Las dos convenciones de celda **sí difieren**: cálculo con la AOI de Ghana (bbox −3,5 / 4,5 / 1,5 / 11,5; 1 km; W = 551, H = 779): la columna métrica menos la lineal es +2 a +4 a latitud 4,6; 0 a 8,0; −3 a −5 a 11,4. Las filas coinciden. La causa es que la métrica usa cos(latitud del punto) y la lineal usa el cos de la latitud central. Por eso el campo de referencia de 8 × 8 no lo detecta y este escenario exige un campo ancho. Hoy el escenario **fallaría** en la rejilla de densidad (COG). **S21 es una prueba dura (decisión del autor):** si para que pase hay que cambiar el sistema de celdas del motor, se cambia. La convención métrica (la del estado de mosquitos, charcas y humanos) pasa a ser la **única**: la rejilla de densidad de adultos y las semillas de siembra deben adoptarla (P1). Así el escenario revisa tanto lo que se construye como lo que hay debajo.

**S22 — Combinar filtros**
```
Dado el campo de carga mayor
Cuando pido solo las hembras grávidas de un conjunto de celdas
Entonces recibo exactamente ese subconjunto y no se entregan los demás
```

**S23 — Mundo vacío y agregado por celdas**
```
Dado un campo sin mosquitos
Cuando leo mosquitos, picaduras y cohortes
Entonces cada lectura devuelve una lista vacía, no un error
Dado el campo de carga mayor
Cuando pido el recuento de mosquitos por celda, separado por sexo
Entonces la suma de todas las celdas coincide con el recuento total de vivos de cada sexo
```

### Una sola fuente

**S24 — GIF, depuración y escenarios ven lo mismo**
```
Dado el campo de referencia tras 10 días con semilla 7
Cuando cuento las hembras adultas leyendo el estado, en el volcado de depuración y en el GIF de población
Entonces los tres números son iguales
```

**S25 — Migrar un consumidor no cambia lo que produce (TEMPORAL)**
```
Dado una ejecución de referencia con semilla 7
Cuando el GIF y los volcados de depuración se generan leyendo por la API
Entonces son idénticos, byte a byte, a los de la versión anterior
```
Se **retira** cuando la equivalencia esté demostrada: después el GIF y los volcados pueden cambiar libremente (registrar la retirada en §11).

**S26 — Coste sin uso**
```
Dado el campo de carga mayor, repetido 5 veces
Cuando se ejecuta sin que nadie use la API
Entonces el tiempo mediano es como máximo un 2 % mayor que el de la versión anterior a la API
```

### Control: constantes (P4)

**S27 — Cambiar una constante numérica estando detenido**
```
Dado el campo de referencia detenido tras 5 días, con 20 semillas
Cuando subo mucho la mortalidad adulta y continúo
Entonces la lectura de esa constante da el valor nuevo en todos los días siguientes
  Y el cambio queda registrado con su día
  Y, en media sobre las semillas, hay menos adultos vivos al día 15 que sin el cambio
```

**S28 — Cambiar una constante entera y una booleana**
```
Dado el campo de referencia detenido
Cuando cambio una constante entera y otra booleana, continúo 3 días y las leo
Entonces se leen los nuevos valores, con su tipo, en cada uno de esos días
```

**S29 — Cambiar una lista**
```
Dado el campo de referencia detenido
Cuando sustituyo una lista de constantes (p. ej. las horas de cada fase del día) por otra de la misma longitud
Entonces se lee la lista nueva entera, también tras continuar 3 días
  Y el cambio se aplica de una sola vez (nunca queda a medias)
```

**S30 — Cambiar una constante de una especie**
```
Dado el campo de referencia detenido
Cuando cambio una constante de la fila de la especie activa y continúo
Entonces se lee el valor nuevo
  Y el comportamiento posterior lo refleja (las copias internas de parámetros de especie, cascada, charcas
    y transmisión se actualizan)
  Y las constantes de otras especies no cambian
```

**S31 — Una constante sin uso se edita y persiste, sin efecto**
```
Dado una constante que el motor no usa
Cuando la cambio y continúo 10 días, con la misma semilla
Entonces la lectura devuelve el valor nuevo todos los días
  Y el estado del día 10 es idéntico al de la ejecución sin cambio
```
Es el caso en que la ausencia de efecto es lo correcto.

### Control: entidades (P4)

**S32 — Añadir un mosquito**
```
Dado el campo de referencia detenido tras 5 días con 20 mosquitos
Cuando añado una hembra con posición, estado y edad indicados
Entonces hay 21 mosquitos
  Y el nuevo recibe un identificador que no se había usado nunca
  Y se lee con exactamente los valores indicados, con posición y celda coherentes
  Y sigue existiendo en los días siguientes, avanzando desde esos valores (su edad crece un día por día)
Dado, con 20 semillas, una hembra grávida añadida junto a una charca (la puesta no exige inseminación en el modelo actual)
Entonces, en media sobre las semillas, esa charca recibe huevos de ella en los 3 días siguientes
  Y ese efecto no ocurre sin añadirla
```

**S33 — Quitar un mosquito**
```
Dado el campo de referencia detenido con el mosquito M
Cuando quito M
Entonces M deja de leerse, el recuento baja en uno y los demás conservan su identificador y sus datos
  Y M no vuelve a aparecer en ningún día posterior, ni su identificador se reutiliza
```

**S34 — Editar un mosquito**
```
Dado el campo de referencia detenido con una hembra H
Cuando cambio su posición, su estado gonotrófico y su estado de infección
Entonces se lee con los valores nuevos y su celda corresponde a su posición nueva
  Y si la dejo "expuesta" su progreso de incubación es 0
  Y, al día siguiente, H se lee dentro de su alcance de vuelo diario desde la posición nueva,
    no desde la antigua
```
Qué campos tienen efecto posterior, cuáles son derivados y cuáles inertes lo fija `catalogo/10-efecto-de-editar.md`: los inertes (p. ej. `feeding_success`) solo se comprueban por persistencia.

**S35 — Editar personas**
```
Dado el campo de referencia detenido
Cuando cambio el estado de una persona a infectada y muevo a otra a una celda distinta
Entonces se leen los nuevos valores en los días siguientes
  Y la persona movida se encuentra al filtrar por su celda nueva y no por la antigua
  Y, con 20 semillas, la persona pasada a infectada reaparece como recuperada o susceptible
    al cabo de su periodo (sus temporizadores avanzan desde el valor nuevo)
Cuando añado una persona
Entonces recibe un identificador nuevo, se lee con sus valores y existe en los días siguientes
```
Quitar personas: ver al final de §5.

**S36 — Charcas**
```
Dado el campo de referencia detenido
Cuando añado una charca con posición, área y tipo
Entonces aparece con identificador estable, se encuentra al filtrar por su celda y sigue existiendo después
  Y, con 20 semillas, una hembra grávida colocada junto a ella pone huevos en ella
Cuando cambio su área
Entonces se lee el área nueva en los días siguientes
Cuando quito una charca con huevos, larvas y pupas dentro
Entonces se quita con todo lo que contiene (todas sus cohortes)
  Y no vuelve a leerse en ningún día posterior, ni recibe huevos, ni emergen mosquitos de ella
  Y las hembras que la tenían como destino pierden ese destino
  Y las demás charcas conservan su identificador
```

**S37 — Cohortes**
```
Dado el campo de referencia detenido, con una charca y una cohorte de 100 larvas
Cuando añado una cohorte de 50 huevos en esa charca
Entonces la charca suma 50 huevos más, la suma por etapas sigue coincidiendo con las estadísticas
  y la cohorte sigue en los días siguientes, avanzando de etapa según el modelo
Cuando cambio el número de individuos de una cohorte
Entonces la suma por etapas refleja el cambio y lo mantiene hasta que el modelo la modifique
Cuando quito una cohorte
Entonces deja de leerse, la suma baja en esa cantidad y no reaparece
```

**S38 — Enjambres**
```
Dado el campo de referencia detenido
Cuando añado un enjambre con posición y capacidad
Entonces aparece con identificador estable y sigue existiendo después
Cuando cambio su capacidad
Entonces se lee la nueva y la ocupación nunca la supera
Cuando quito un enjambre con machos dentro
Entonces esos machos quedan "sueltos" (sin sitio) y se leen así ese día
  Y el enjambre no vuelve a leerse en ningún día posterior
Cuando continúo 1 o 2 días, con 20 semillas
Entonces todos los machos que siguen vivos se leen en una posición distinta de la que tenían (han volado)
  Y cada uno está en otro enjambre o suelto, buscando
  Y los que han muerto ya no se leen
  Y ninguno permanece quieto "atrapado" en el sitio que ya no existe
```
El vuelo es **obligatorio**: al salir de su enjambre, el macho busca otro. Se comprueba a los 1–2 días y no al cabo de un mes (a los 30 días casi todos habrían muerto y no se demostraría nada). Hoy un macho cuyo sitio desaparece queda **atrapado** (no vuela ni aparea) por conservar un identificador inexistente (`catalogo/10`, hallazgo 3): la API debe ponerlo en "suelto". Un macho suelto vuela cada día.

**S39 — Forzamiento editado**
```
Dado el campo de referencia detenido tras 5 días
Cuando fijo la lluvia de la celda (fila 3, columna 4) a un valor concreto desde el día 6
Entonces la lluvia leída en esa celda es ese valor en el día 6 y en todos los días siguientes
  Y no se recarga del clima original
  Y, con 20 semillas, la humedad de esa celda difiere de la ejecución sin edición en los días siguientes
```
La edición se mantiene hasta que se cambie de nuevo o se retire explícitamente. Requiere una **capa de sobreescritura persistente** nueva: hoy el motor recarga el clima cada día y sobrescribe cualquier edición (`catalogo/10`, §1.6).

### Control: límites, registro y rechazos (P4)

**S43 — Ningún límite se supera**
```
Dado un enjambre de capacidad 10 con 8 machos
Cuando asigno 5 machos más de golpe
Entonces se asignan 2 y se informa de que 3 no se aplicaron por el límite
Cuando asigno 1 macho cuando hay 10
Entonces se rechaza con el motivo "capacidad superada" y la ocupación sigue en 10
Dado un campo sembrado con 15 machos asignados a un enjambre de capacidad 10
Entonces la siembra se rechaza con el motivo "capacidad superada" (no se admite sobrepasar)
Cuando intento añadir un mosquito que supera la población máxima
Entonces se rechaza con "población máxima"
Cuando intento colocar una entidad fuera de la rejilla
Entonces se rechaza con "fuera del mapa"
```

**S40 — Repetir un registro de ediciones da el mismo resultado**
```
Dado el campo de referencia con semilla 7 y un registro de ediciones aplicadas en los días 3 y 6
Cuando repito la ejecución aplicando ese registro
Entonces el estado final es idéntico al de la ejecución original
```
Es la única igualdad exacta tras editar: se compara con la repetición, nunca con la ejecución sin edición.

**S41 — Una edición cambia el sistema, por propiedades forzadas**
```
Dado el campo de referencia, con 20 semillas
Cuando, en el día 5, añado 100 hembras infecciosas
Entonces, en media sobre las semillas, las infecciones humanas al día 30 son mayores que sin añadirlas
Cuando, en el día 5, quito una charca
Entonces ningún mosquito pone huevos en ella en el resto de la ejecución
```
Resume el criterio de D7: se mide que la edición se mantiene y que el sistema cambia, no que lo demás sea idéntico.

**S42 — Rechazos**
```
Cuando intento borrar una constante
Entonces se rechaza con el motivo "las constantes no se borran" y el valor no cambia
Cuando intento cambiar una constante que no existe, o dar a un número un texto
Entonces se rechaza con el motivo "no existe" o "tipo equivocado"
Cuando intento cambiar el identificador o el sexo de un mosquito, o desinseminar a una hembra
Entonces se rechaza con el motivo correspondiente
Cuando intento quitar una entidad que no existe
Entonces se rechaza con "no existe"
Cuando intento editar con la ejecución en marcha, o con el motor roto
Entonces se rechaza con "solo se edita con la ejecución detenida" o "el motor está roto"
```
Los valores fuera de rango o las sumas incorrectas no se comprueban aquí (D11).

### Comportamientos aprobados por el autor (2026-12-09)

1. **Límites:** un lote se aplica hasta el límite e informa del resto; una edición individual se rechaza (S43).
2. **Siembra explícita que supera una capacidad:** se rechaza (S43). Hoy el motor la admite; es un cambio de comportamiento a incluir en P1.
3. **Quitar personas:** **no se permite** en esta rama (solo añadir y editar). El identificador de un humano incluye su "slot" en la celda; compactar cambia identificadores y el sexo y desplazamiento de otras personas (`catalogo/03`). Se retomará con identificadores que no dependan del slot.
4. **S15:** las picaduras solo existen para el último día completado.
5. **S34:** la posición editada se comprueba contra el "alcance de vuelo diario", definido como la distancia máxima que el modelo permite recorrer en un día (dato leído del modelo, no fijado en el escenario).
6. **S21:** una única convención métrica de celda; la rejilla de densidad y las semillas la adoptan (P1).
7. **S38:** al quitar un enjambre sus machos quedan sueltos y vuelan en busca de otro; se comprueba a 1–2 días.

## 6. Vocabulario DSL (capa 2, solo firmas)

Acciones: `given_reference_field(seed, days)`, `given_load_field(seed)`, `given_empty_field()`, `given_run_stopped_after(days)`, `given_population_limit(n)`, `when_run_until(day)`, `when_stop_in(n)`, `when_stop_now()`, `when_continue()`, `when_read(kind, filter?)` con `kind` ∈ {mosquitos, humanos, picaduras, charcas, cohortes, enjambres, constantes}, `when_read_one(kind, id)`, `when_read_cells(cells)`, `when_count_by_cell(kind, by)`, `when_change_constant(path, value)`, `when_add(kind, spec)`, `when_remove(kind, id)`, `when_edit(kind, id, changes)`, `when_override_forcing(day, variable, value)`, `when_replay(edit_log)`.
Aserciones: `then_completed_days(n)`, `then_all_share_date()`, `then_state_equal(a, b)`, `then_same_identity(id)`, `then_not_found(id)`, `then_sum_matches(reading, total)`, `then_rejected(reason)`, `then_empty()`, `then_engine_broken()`, `then_readable_while_broken()`, `then_property_holds_over_seeds(prop, seeds)`, `then_median_time_within(percent)`, `then_gif_equals(a, b)`.

## 7. Controladores y simuladores (capa 3) — decidido

Todo en Python a través del binding pybind11 (D2). Una prueba que pasa en C++ puede fallar a través del binding; probando siempre por el binding se corrige el binding y la prueba a la vez. S0 valida el binding primero. Las comparaciones de estado completo y los tiempos (S4, S10, S26) se miden desde Python; si el binding distorsiona un tiempo, se mide el bucle de días dentro de C++ y se invoca desde Python. Los tests C++ existentes no cambian.

## 8. Esqueleto mínimo (walking skeleton)

**S0** seguido de **S1** con la lectura de un mosquito (S13 reducido a identificador, sexo y posición). Cruza las cuatro capas: escenario en lenguaje de dominio; DSL `given_reference_field` / `when_run_until` / `when_read_one`; controlador Python sobre el módulo pybind11; motor con frontera de día que se puede pedir parar. Si funciona, la tubería queda probada de punta a punta.

## 9. Fases (derivadas de los escenarios)

| Fase | Contenido | Escenarios que la cierran |
|---|---|---|
| P1 | Módulo pybind11 mínimo y aditivo; parada y lectura; `born_day`; índice por celda; convención de día; motor "roto"; **convención única de celda (rejilla de densidad y semillas pasan a la métrica)**; el motor rechaza la siembra por encima de la capacidad. | S0–S23 |
| P2 | Migrar GIF y volcados de depuración a la API. | S24, S25 |
| P3 | Migrar el harness de escenarios a la API; las métricas `pending` pasan a observables. | S24 sobre el harness; E00…E42 usando la API |
| P3b | Ids estables para charcas y cohortes (D8). | previo a P4; S16, S17 con ids estables |
| P4 | Control: copia de la configuración por motor (D1); capa de sobreescritura persistente del forzamiento; edición de constantes y entidades (un macho cuyo sitio se quita pasa a suelto); límites; registro de ediciones. | S27–S43 |
| P5 | Red y visualizador. | por definir |
| Transversal | S26 en cada fase. | |

## 10. Fuera de alcance

- Los problemas internos de cada escenario E00…E42 (se retoman con la API ya disponible).
- Cambios de modelo: volumen de sangre, paridad, número de cópulas, carga parasitaria, ITN/IRS, edad e inmunidad humanas, intentos fallidos de picadura.
- Validación de valores al editar constantes (D11): se hace en la rama que convierte el ABM en binding sin CLI.
- Flujo de azar por mosquito (alternativa (c) de D7): mejora futura independiente.
- Los defectos del harness (`pending` contado como pasado, gates vacíos): trabajo aparte; la migración de P3 los hace corregibles.
- Red y visualizador (P5).

## 11. Registro de cambios de la especificación

| Fecha | Escenario | Antes | Después | Motivo |
|---|---|---|---|---|
| 2026-12-09 | S19 (borrador v1) → S25 | S19 "migrar consumidor", sin fecha de retirada | Marcado TEMPORAL; se retira al demostrar la equivalencia | Decisión del autor |
| 2026-12-09 | S17 (v1) → S20 | filtro por región norte/sur | filtro por celda o conjunto de celdas | Decisión del autor |
| 2026-12-09 | — | sin S0 | S0 (binding) | D2 |
| 2026-12-09 | S4/S26 | umbral 1 % | 2 % | D4 |
| 2026-12-09 | S21–S22 (v1) → S27–S42 | dos escenarios de control | un escenario por tipo de dato y de objeto, con rechazos | Decisión del autor; catálogo |
| 2026-12-09 | S7, S8 | no existían | fallo del motor y convención de día | D9, D10 |
| 2026-12-09 | S42 | "valor fuera de rango" rechazado | solo errores estructurales | D11 aplazada |

| 2026-12-09 | S18 | ocupación mostrada "sobre capacidad" si la siembra supera K | nunca se supera la capacidad (S43) | Decisión del autor |
| 2026-12-09 | S21 | una celda por posición, en campo pequeño | campo ancho; verificada la desviación lineal/métrica | Verificación |
| 2026-12-09 | S36 | quitar charca con inmaduros se rechaza | se quita con todo lo que contiene | Decisión del autor |
| 2026-12-09 | S38 | machos sueltos | machos sueltos y buscan otro enjambre o mueren | Decisión del autor |
| 2026-12-09 | S39 | forzamiento solo ese día | se mantiene de ahí en adelante | Decisión del autor |
| 2026-12-09 | S27–S41 | comparación de efecto sobre el resto | persistencia + cambio medible forzado | Decisión del autor (D7) |
| 2026-12-09 | S43 | no existía | límites | Decisión del autor |
| 2026-12-09 | S32, S36 | hembra "inseminada y grávida" | hembra grávida (la puesta no exige inseminación) | `catalogo/10` |
| 2026-12-09 | S38 | machos buscan en "días siguientes" | a los 30 días están en otro enjambre o muertos; hoy quedan atrapados sin la API | `catalogo/10` |
| 2026-12-09 | S21 | convención métrica o documentar el desfase | prueba dura: convención métrica única; se cambia lo que haga falta | Decisión del autor |
| 2026-12-09 | S38 | a los 30 días están en otro enjambre o muertos | a 1–2 días los vivos han volado | Decisión del autor |
| 2026-12-09 | S43 | siembra se rechaza o se limita | se rechaza | Decisión del autor |
| 2026-12-09 | §5 | seis comportamientos propuestos | aprobados | Decisión del autor |

Tras la aprobación de la capa 1, todo cambio nuevo se anota aquí con fecha, escenario, antes/después y motivo.
