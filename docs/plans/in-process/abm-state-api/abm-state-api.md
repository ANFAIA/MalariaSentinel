# API de estado del ABM (lectura, control de ejecución y edición)

Estado: **borrador v3 (ATDD)**. Incorpora la primera revisión Goldfish y las decisiones D12–D15 del autor. Pendiente: segunda revisión (solo estructural, comprensión y exactitud frente al código) y congelación de la capa 1.
Rama `sim/abm-state-api`, worktree `MalariaSentinel-api`.
Método: EGM + ATDD. Primero el comportamiento observable (escenarios de aceptación, §6). Módulos, clases y ficheros se derivan después, de los tests que fallen. La capa 1 (escenarios) queda **congelada** cuando el autor la apruebe tras la segunda revisión.

## 1. Contexto y objetivo

ABM (modelo basado en agentes) de malaria "Centinela". Se diseña una API de bajo nivel, en C++ con binding pybind11 y pruebas siempre en Python, para observar y modificar el estado del ABM, con la parada en frontera de día como pieza central. Será el punto de entrada para: (1) los escenarios de validación actuales (32: E00–E22, E24–E28, E-DF y E40–E42; no existe E23 ni E29–E39), (2) la generación de GIF, (3) la depuración y (4) a futuro, un visualizador en tiempo real con zoom e interacción.

Hoy cada consumidor lee por una vía distinta y el harness de escenarios lanza el binario y lee ficheros, así que solo ve lo que esos ficheros escriben. Con una sola fuente, los escenarios miden con más detalle y quien revisa el ABM puede abrir la caja negra.

Siglas: ABM modelo basado en agentes; API interfaz de programación; CLI interfaz de línea de comandos; COG GeoTIFF optimizado para la nube (estado en disco); EIP periodo de incubación extrínseco; EGM y ATDD, los métodos de diseño de este documento; ITN/IRS mosquiteros e insecticida residual (no existen en el modelo); DSL vocabulario de pruebas (§8). "Capa 1/2/3/4" son las capas de ATDD: escenarios, vocabulario, controladores y simuladores, y sistema real.

Material de apoyo en esta carpeta: `p0-inventario-fuentes.md`; `catalogo/01…10` (catálogo del ABM por familia y efecto de editar cada campo; salida de agentes, verificada por muestreo donde se indica); `analisis-escenarios.md` e `informes-escenarios/` (revisión de los 32 escenarios actuales).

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
| Celda | Casilla de la rejilla del área de estudio. Origen en la esquina noroeste de la caja; la fila 0 es la del norte y crece hacia el sur; la columna 0 es la del oeste y crece hacia el este; índice = fila × columnas + columna. Cada celda incluye su borde norte y oeste y excluye el sur y el este; fuera de la caja es "fuera del mapa". La posición se da en metros desde ese origen. La función posición→celda es la **métrica** del motor (D13), la que usan hoy mosquitos, charcas y personas (`catalogo/07`); los escenarios fijan en el Dado las celdas esperadas calculadas fuera del motor, para que la prueba no sea circular. |
| Campo de referencia | 2 charcas, 1 enjambre, 20 mosquitos adultos y 10 personas, semilla 7, 30 días, rejilla de 8 × 8 celdas de 1 km. |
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
| Registro de ediciones | Lista de (día, operación, objeto, valores) de las ediciones aplicadas (S40). No es el registro de picaduras. |
| Infeccioso | Estado de infección con capacidad de transmitir, en mosquitos y en personas. |

## 3. Hechos del código que condicionan el diseño

Base `main` a3881af; lectura estática, sin ejecutar. Detalle y citas en `catalogo/`.

1. **La frontera de día es una barrera real.** `Engine::step()` (`engine.cpp:382`) avanza un día completo. El paralelismo son regiones `omp parallel for` con barrera implícita y no hay `std::thread` (`catalogo/09`). Pausar y leer entre dos `step()` es seguro. No hay hoy ningún binding ni mutex.
2. **Si `step()` lanza no hay rollback:** el estado queda mutado y la fecha sin avanzar (`engine.cpp:424-428` población negativa y `432-438` población máxima).
3. **Hay tres convenciones de día:** base 0 en `DailyStats` y `BiteEvent`, base 1 en `MatingEvent` y días completados en los nombres de instantánea. Antes del primer paso `DailyStats{}` es indistinguible de un día real (`mosquito_submodel.hpp:60-62`). D10 fija la traducción.
4. **Identidades:** mosquito `uid` (estable); persona `human_id = (celda<<32)|slot` (cambia si la persona cambia de celda o se compactan slots); charca, cohorte y enjambre por índice de vector (no estable: las cohortes se reordenan en cada fusión). Los índices de mosquito cambian al morir otro (swap-remove).
5. **El azar compartido (orden de índice del array)** vale para mortalidad, migración por viento y transmisión. Vuelo y apareamiento usan flujos por agente (`mosquito_submodel.cpp:884-887, 1453-1455`). Editar cambia el reparto de azar de los demás adultos (D7).
6. **La configuración es un singleton inmutable** (`load_config()`, 75 llamadas fuera de tests, algunas con referencias `static const` que se congelan en la primera llamada, p. ej. `thermal_responses.hpp:28, 43, 61`), copiada en `SpeciesParams` (dos copias), `CascadeParams`, `PoolParams`, `TransmissionParams`, `GonotrophicParams` y movilidad (dos copias). El C++ no valida valores (`catalogo/08`, `catalogo/10`).
7. **No existen en el modelo:** volumen de sangre por mosquito, paridad, carga parasitaria, ITN/IRS, edad de las personas, intentos fallidos por mosquito o persona y día de infección por persona. **Existen solo de forma agregada o por pares:** número de cópulas (`MatingEvent`) e intentos de picadura (`bite_ledger.hpp`). La inmunidad humana existe como temporizador si está activada.
8. **Existen y hoy no se exponen:** personas susceptibles, cohortes de inmaduros (no hay individuos), eventos de picadura por persona, sitios de enjambre, campos gonotróficos y EIP.
9. **La edad del adulto no existe:** `stage_age` no se incrementa nunca. Se añade `born_day` (D3); para mosquitos sembrados es −`age_days`; para los emergidos, el día de emergencia.
10. **Solo las personas tienen índice por celda.** Mosquitos, charcas y enjambres tienen celda derivada de su posición, sin índice (`catalogo/07`). Los enjambres no tienen campo de celda: se deriva de `x_m, y_m`. La celda de una persona es su casa; con movilidad su posición cambia por fase (la API define "celda" como la posición en el último día completado).
11. **El forzamiento (lluvia, temperatura, salinidad) se recarga cada día** y sobrescribe cualquier edición; el viento no tiene mutador. La lluvia de una serie de escenario anula la del clima. Los buffers del clima se comparten entre motores clonados.
12. **Datos de un solo día:** el registro de picaduras se vacía al inicio del día siguiente. Las estadísticas diarias no se recalculan si se edita entre días.
13. **Dos convenciones de celda conviven** (verificado, ver S21). La métrica (mosquitos `row/col`, charcas, personas) y la lineal en grados (rejilla de densidad de adultos del COG, semillas, disparo de brote: `coordinator.cpp:119-124, 189-193`, `mosquito_submodel.cpp:1715-1734`). Con la caja de Ghana (551 × 779): la **fila** difiere en una unidad en ≈ 9 % de las posiciones hacia 5,5° de latitud, ≈ 32 % hacia 8° y entre 59 y 63 % hacia 11,5°; la **columna** difiere en +4 a 4,6° de latitud, 0 a 8,0° y de −5 a −6 hacia el nordeste. Causa: la métrica usa el coseno de la latitud del punto y la lineal el de la latitud central; las filas difieren por la diferencia entre H calculado con y sin redondeo. En un campo de 8 × 8 no se nota.
14. **Orientación norte-sur coherente** (fila 0 = norte en clima, anfitriones, charcas y mosquitos): en datos reales de Ghana el edificado y la población solo se correlacionan (0,575) con el mismo orden de filas (−0,03 con una invertida). No verificado: el comportamiento de GDAL sobre el NetCDF de clima, que no tiene georreferencia.

## 4. Decisiones (cerradas)

| Id | Decisión |
|---|---|
| D1 | Constantes **legibles** desde P1a (todas, usadas o no, en solo lectura). **Editables** desde P4, con una copia de la configuración por motor (conversión de los ~75 sitios de llamada y un test por sección de que el cambio llega al comportamiento). Hasta P4 la configuración sigue siendo el singleton. |
| D2 | Todas las pruebas, en Python, a través de pybind11. S0 valida el binding antes que ningún otro. No se usa GoogleTest para estos escenarios. |
| D3 | Se añade `born_day` al mosquito; edad = días completados − `born_day`. No altera ningún cálculo. |
| D4 | Coste con la API sin uso: hasta un **2 %** (S26, protocolo A/B intercalado). |
| D5 | La pausa, la lectura y el control son **por motor**; cada rollout es un motor. |
| D6 | Las constantes sin uso en el motor se exponen en **solo lectura** y no se editan (S31). El volumen de sangre por mosquito no existe: cambio de modelo, fuera de esta API. |
| D7 | **(b)** Tras editar no se compara con la ejecución sin editar por igualdad: cambia el reparto del azar. La edición se prueba por (1) **persistencia** (lo añadido sigue añadido, lo quitado sigue quitado, lo editado continúa desde el valor nuevo) y (2) **efecto medible** con **pares de semillas**: para cada una de las semillas 1…20 se ejecuta con y sin la edición y se exige que la diferencia media de la magnitud indicada sea positiva (o negativa) con intervalo de confianza del 95 % que no incluya 0. Las lecturas no modifican nada (S10). **Igualdad exacta solo en S4, S4b, S10 y S40.** Flujo de azar por mosquito queda como mejora futura independiente. |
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
| El binding funciona y no oculta fallos | S0 |
| Parar en el día X, al cabo de N días, o ya, sin interrumpir un día a medias | S1, S2, S3 |
| Parar y reanudar es transparente; la ejecución es repetible | S4, S4b |
| Casos límite de la parada | S5, S6, S45a, S45b |
| Fallo del motor controlado | S7 |
| Límite parcial en lote (informa, no rechaza) | S43a |
| Convención de día única | S8 |
| Leer solo con la ejecución detenida; observar no altera | S9, S10 |
| Identidad estable de mosquitos | S11, S12 |
| Leer mosquitos, personas, picaduras, charcas, cohortes, enjambres, constantes | S13a, S13b, S14–S19 |
| Filtrar y agregar por celdas; convención de celda; mundo vacío | S20–S23b |
| Una sola fuente (animación, vista de depuración, escenarios) | S24, S25 |
| Coste mínimo sin uso | S26 |
| Editar constantes por tipo | S27–S31 |
| Editar mosquitos | S32a, S32b, S33, S34 |
| Editar personas (añadir, editar; quitar no permitido) | S35, S46 |
| Editar charcas (añadir, mover, cambiar, quitar) | S36a–S36c |
| Editar cohortes | S37a–S37c |
| Editar enjambres | S38a–S38d |
| Editar el forzamiento | S39 |
| Reproducir y leer un registro de ediciones | S40 |
| Efecto de una edición sobre el sistema | S41 |
| Rechazos (casos de error) | S42a–S42f, S43b–S43f, S46 |
| Aislamiento entre motores (D1, D5) | S44 |

Sin escenario, a propósito: el visualizador en tiempo real y la red (P5); la validación de rangos de constantes (D11); los datos que exigen cambiar el modelo.

## 6. Escenarios de aceptación (capa 1, Gherkin)

**Reglas.** (1) Sin tecnología: nada de ficheros, formatos, clases ni funciones del motor en el texto Gherkin; las referencias al código van en notas no vinculantes bajo cada escenario. (2) Sistema estocástico: cada escenario fija la semilla en el Dado. La igualdad exacta solo donde el determinismo la garantiza (S4, S4b, S10, S40); el resto, propiedades o cotas (D7). (3) Los motivos de rechazo entre comillas son **literales exactos** (§7). (4) **Ningún límite se supera:** una edición individual que lo superaría se rechaza; un lote se aplica hasta el límite e informa de cuántos no se aplicaron (S43a); una **siembra** de escenario que lo supera se rechaza entera (S43c). (5) Quitar una entidad quita todo lo que contiene, salvo los machos de un enjambre, que quedan sueltos (S38c). (6) Prioridad de rechazos: motor roto, luego ejecución en marcha, luego el resto. (7) Un escenario encadena varios Cuando/Entonces solo si son una misma conducta sobre el mismo Dado; las conductas independientes van en escenarios separados (sufijo). (8) Los escenarios estocásticos declaran cuantificador, ventana temporal y criterio; "20 semillas" son 1…20 y "en media" significa diferencia media sobre pares de semillas con intervalo de confianza del 95 %.

### Binding

**S0 — El binding funciona de extremo a extremo**
```
Dado el campo de referencia con semilla 7, creado por el programa cliente
Cuando avanzo 3 días y leo el recuento de mosquitos vivos, los días completados y un mosquito por su identificador
Entonces el recuento, los días completados y el mosquito coinciden con los que da el propio motor en esa ejecución
  Y los valores tienen el tipo esperado (entero, real, lista)
  Y un fallo del motor llega al cliente como error con su mensaje, sin cerrar el cliente
  Y lo leído es una copia del estado de ese día: no cambia si el motor sigue avanzando
```
Es la primera prueba: si falla, ningún otro escenario es interpretable.

### Ejecución y parada

**S1 — Parar en el día X**
```
Dado el campo de referencia sin empezar
Cuando pido ejecutar hasta el día 5
Entonces la ejecución queda detenida con 5 días completados
  Y todos los mosquitos vivos y las personas reflejan el mismo día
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
  Y el estado leído es el del final del día 6, nunca de un día a medias
```
Nota: el vocabulario provoca la petición dentro del día 6 de forma determinista (§8).

**S4 — Parar y reanudar no cambia el resultado**
```
Dado el campo de referencia con semilla 7
Cuando lo ejecuto hasta el día 10 de una vez
  Y, por otro lado, hasta el día 5, detenido, y continúo hasta el día 10
Entonces el estado completo en el día 10 es idéntico en ambos casos
```

**S4b — La ejecución es repetible**
```
Dado el campo de referencia con semilla 7
Cuando lo ejecuto 10 días dos veces con un hilo, y una tercera vez con varios hilos
Entonces el estado completo en el día 10 es idéntico en las tres ejecuciones
```
Condición previa de S4, S10 y S40: sin repetibilidad ninguna igualdad exacta es interpretable.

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

**S7 — Un fallo deja el motor roto pero legible (D9)**
```
Dado el campo de referencia con una población máxima de 25 mosquitos, que se supera al calcular el día 4
Cuando pido ejecutar hasta el día 10
Entonces la ejecución falla con el motivo "población máxima superada"
  Y quedan 3 días completados
  Y el motor queda roto
  Y pedir avanzar o editar se rechaza con el motivo "el motor está roto"
  Y leer el estado funciona y lo marca como "fallido durante el día 4"
```

**S8 — El día se cuenta igual en todas partes (D10)**
```
Dado el campo de referencia sin empezar
Cuando leo los días completados y las estadísticas diarias
Entonces los días completados son 0 y las estadísticas diarias indican "sin días"
Cuando avanzo 1 día
Entonces los días completados son 1 en la lectura de estado, en las estadísticas diarias y en la instantánea
```

### Lectura del estado

**S9 — Lectura solo con la ejecución detenida**
```
Dado el campo de referencia en marcha
Cuando pido leer el estado
Entonces se rechaza con el motivo "la ejecución está en marcha"
Cuando espero a que quede detenida y pido leer el estado
Entonces recibo el del último día completado
```

**S10 — Observar no altera la simulación**
```
Dado el campo de referencia con semilla 7
Cuando lo ejecuto 30 días leyendo el estado completo cada día
  Y, por otro lado, 30 días sin leer nada
Entonces el estado completo en el día 30 es idéntico en ambos casos
```

**S11 — Un mosquito conserva su identidad**
```
Dado el campo de referencia con semilla 7 y un mosquito M vivo en el día 3 que sigue vivo en el día 10
Cuando otros mosquitos mueren y nacen entre los días 3 y 10
Entonces M se lee en el día 10 con el mismo identificador y su edad ha crecido 7 días
  Y ningún otro mosquito se lee con el identificador de M
```

**S12 — Un mosquito muerto deja de leerse**
```
Dado el campo de referencia con semilla 7 y un mosquito M vivo en el día 5 que ha muerto en el día 6
Cuando leo tras el día 6
Entonces M no aparece entre los vivos
  Y pedir M por su identificador se rechaza con el motivo "no existe"
```
Nota: el escenario elige M observando la ejecución con esa semilla.

**S13a — Datos de un mosquito adulto**
```
Dado un mosquito adulto del campo de referencia
Cuando lo leo
Entonces recibo: identificador, sexo, posición en metros y celda (coherentes entre sí),
  edad en días, estado del ciclo gonotrófico, días en ese estado, ciclos completados,
  estado de infección (susceptible, expuesto o infeccioso), progreso de incubación, charca de destino del día;
  si es macho, su situación respecto de los enjambres (suelto, pendiente o en sitio);
  si es hembra, si está inseminada y las noches sin inseminar
```
```

**S13b — La edad cuenta desde el nacimiento**
```
Dado un mosquito nacido durante el cálculo del día 4 (su nacimiento queda anotado en el día 4)
Cuando lo leo con 10 días completados
Entonces su edad es 6
```
No promete volumen de sangre, paridad ni carga parasitaria (no existen).

**S14 — Todas las personas son legibles**
```
Dado el campo de referencia con 10 personas, 2 infectadas
Cuando leo las personas
Entonces recibo las 10 (también las susceptibles), con identificador, estado (susceptible, expuesto, infeccioso, recuperado),
  días restantes en el estado (vacío si es susceptible), sexo, celda y posición
  Y el recuento por estado coincide con el de las estadísticas diarias tras el siguiente día completado
```

**S15 — Quién picó a quién**
```
Dado el campo de referencia con 10 días completados
Cuando leo las picaduras del último día completado
Entonces cada comida indica el mosquito, la persona o "animal", la fase del día, la celda, la posición y si expuso a la persona
  Y la suma de comidas a personas coincide con el total de picaduras a personas de ese día
Cuando pido las picaduras de un día anterior
Entonces se rechaza con el motivo "ese día ya no está disponible"
```
Solo hay comidas exitosas, no intentos fallidos.

**S16 — Charcas**
```
Dado el campo de referencia con 10 días completados
Cuando leo las charcas
Entonces cada una indica identificador, posición, celda, área en m², tipo, si está húmeda o seca y la racha de días secos
  Y, para cada charca, cuántos huevos, larvas y pupas contiene
  Y la suma sobre todas coincide con el total de inmaduros de las estadísticas diarias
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
Dado el campo de referencia tras una noche
Cuando leo los enjambres
Entonces cada uno indica identificador, posición, capacidad y ocupación
  Y la ocupación nunca supera la capacidad
```
La ocupación se define en §2 y hoy no se guarda por sitio: se almacena o se deriva de forma documentada (P1a).

**S19 — Constantes**
```
Dado el campo de referencia
Cuando leo una constante por su ruta (por ejemplo de la especie activa) o todas
Entonces recibo su valor con su tipo (número, entero, booleano, cadena, lista o tabla por especie)
  Y las constantes sin uso también se leen, marcadas "sin uso"
Cuando pido una ruta que no existe
Entonces se rechaza con el motivo "no existe"
```

### Filtros, convención de celda y casos límite

**S20 — Filtrar por celdas**
```
Dado el campo de carga mayor
Cuando pido todo lo que hay en la celda (fila 3, columna 4)
Entonces recibo exactamente los mosquitos, personas, charcas y enjambres situados en esa celda, y ninguno de otras
Cuando pido un conjunto de celdas
Entonces recibo la unión de lo que hay en cada una, sin duplicados
Cuando pido una celda sin nada
Entonces recibo listas vacías
Cuando pido una celda fuera de la rejilla
Entonces se rechaza con el motivo "fuera del mapa"
```
La celda es la unidad de filtrado y de agregación. Una persona está en su posición del último día completado.

**S21 — Una entidad se encuentra en la celda donde está (prueba dura)**
```
Dado el campo ancho con un mosquito, una persona, una charca y un enjambre en posiciones conocidas,
  repartidas en las latitudes 4,6, 8,0 y 11,4 y en los bordes este y norte
Cuando pido la celda de cada posición y luego lo que hay en cada celda
Entonces cada entidad aparece en la celda que contiene su posición
  Y la rejilla de densidad de adultos cuenta cada mosquito en esa misma celda
  Y, para esas posiciones, la celda de siembra de un adulto sembrado es la celda en que se lee
```
**Esta prueba es dura (decisión del autor):** si para que pase hay que cambiar el sistema de celdas del motor, se cambia. La convención métrica es la única; la rejilla de densidad, el disparo de brote y las semillas la adoptan (P1b). Verificación previa en §3, hechos 13 y 14. Hoy fallaría en la rejilla de densidad.

**S22 — Combinar filtros**
```
Dado el campo de carga mayor
Cuando pido solo las hembras grávidas de un conjunto de celdas
Entonces recibo exactamente ese subconjunto
  Y no aparecen los demás
```

**S23a — Mundo vacío**
```
Dado un campo sin mosquitos
Cuando leo mosquitos, picaduras y cohortes
Entonces cada lectura devuelve una lista vacía
```

**S23b — Agregado por celdas**
```
Dado el campo de carga mayor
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
Cuando la animación y la vista de depuración se generan leyendo por la API
Entonces son idénticas en contenido a las de antes de la migración (no byte a byte: la columna nueva `born_day` puede cambiar los bytes de la vista de depuración)
```
Es un criterio de salida de P2 y **se retira** al demostrar la equivalencia: después las salidas pueden cambiar libremente (anotar en §14). P2 necesita un adaptador entre las bases de día internas (§3.3).

**S26 — Coste sin uso**
```
Dado el campo de carga mayor, con los mismos hilos y la misma compilación salvo la API
Cuando se ejecuta sin que nadie lea, edite ni pare, 15 veces alternando con y sin API
Entonces el límite superior del intervalo de confianza del 95 % del cociente entre las medianas de tiempo del bucle de días (con API entre sin API) es como máximo 1,02
```
"Sin uso" significa ejecutar a través del binding sin lecturas, ediciones ni paradas, frente a la versión anterior a P1a.

### Control: constantes (P4)

**S27 — Cambiar una constante numérica estando detenido**
```
Dado el campo de referencia detenido con 5 días completados, temperatura fija de 25 °C y las 20 semillas
Cuando bajo la supervivencia diaria base de los adultos de 0,87 a 0,65 y continúo hasta el día 15
Entonces la lectura de esa constante da 0,65 en todos los días siguientes
  Y el cambio queda anotado en el registro de ediciones con su día
  Y, por pares de semillas, la diferencia media de adultos vivos al día 15 (sin edición menos con edición) es positiva con intervalo de confianza del 95 % que no incluye 0
```
El modelo acota la supervivencia diaria **efectiva** a [0,60; 0,93] y la multiplica por una curva térmica con centro en 25 °C: con 0,65 la cota inferior actúa fuera de unos 19–31 °C. Por eso el Dado fija la temperatura en 25 °C.

**S28 — Cambiar una constante entera y una booleana**
```
Dado el campo de referencia detenido
Cuando cambio una constante entera y otra booleana, continúo 3 días y las leo
Entonces se leen los valores nuevos, con su tipo, en cada uno de esos días
```

**S29 — Cambiar una lista**
```
Dado el campo de referencia detenido
Cuando sustituyo la lista de horas de cada fase del día por otra de la misma longitud y la misma suma
Entonces se lee la lista nueva entera, también tras continuar 3 días
  Y el cambio se aplica de una vez, nunca queda a medias
```

**S30 — Cambiar una constante de una especie**
```
Dado el campo de referencia detenido, con las 20 semillas
Cuando bajo la supervivencia diaria del macho de la especie activa de 0,87 a 0,65, con temperatura fija de 25 °C, y continúo hasta el día 15
Entonces se lee el valor nuevo
  Y, por pares de semillas, la diferencia media de machos vivos al día 15 (sin edición menos con edición) es positiva con intervalo de confianza del 95 % que no incluye 0
  Y las constantes de otras especies no cambian
```
Cubre que las copias internas se actualizan (§3.6).

**S31 — Una constante sin uso no se edita**
```
Dado una constante sin uso en el motor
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
  Y en cada día siguiente sigue existiendo, mientras no muera, y su edad crece un día por día
```

**S32b — Una hembra añadida cambia el sistema**
```
Dado el campo de referencia detenido con 5 días completados, con las 20 semillas, una charca permanente y temperatura de la celda dentro del rango de puesta
Cuando añado una hembra grávida en la misma celda que la charca y continúo 3 días
Entonces, por pares de semillas, la diferencia media de huevos presentes en esa charca al final del día 3 (con hembra menos sin hembra) es positiva con intervalo de confianza del 95 % que no incluye 0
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

**S34 — Editar un mosquito**
```
Dado el campo ancho con la migración por viento desactivada, detenido, con una hembra H en una posición A
Cuando muevo H a una posición B situada a más de dos alcances diarios de A
Entonces H se lee en B, con su celda coherente
  Y al día siguiente H se lee a menos de un alcance diario de B y a más de un alcance diario de A
Cuando cambio su estado gonotrófico y su estado de infección
Entonces se leen los valores nuevos
  Y si la dejo "expuesta" su progreso de incubación es 0
```
Qué campos tienen efecto posterior, cuáles son derivados y cuáles inertes lo fija `catalogo/10`: los inertes solo se comprueban por persistencia.

**S35 — Editar personas**
```
Dado el campo de referencia detenido, con transmisión activa
Cuando cambio el estado de una persona a infecciosa
Entonces se lee el estado nuevo en los días siguientes
  Y queda "recuperada" exactamente al cabo de su periodo infeccioso
Cuando muevo a otra persona a una celda distinta
Entonces recibe un identificador nuevo y el anterior deja de leerse
  Y se encuentra al filtrar por su celda nueva y no por la antigua
Cuando añado una persona
Entonces recibe un identificador nuevo, se lee con sus valores y existe en los días siguientes
```

**S36a — Añadir una charca**
```
Dado el campo de referencia detenido, con las 20 semillas
Cuando añado una charca con posición, área en m² y tipo
Entonces aparece con identificador estable, se encuentra al filtrar por su celda y sigue existiendo después
  Y, por pares de semillas, tras añadir también una hembra grávida en esa celda y continuar 3 días, la diferencia media de huevos presentes en la charca nueva (con hembra menos sin hembra) es positiva con intervalo de confianza del 95 % que no incluye 0
```

**S36b — Mover o cambiar una charca**
```
Dado el campo de referencia detenido con una charca P
Cuando cambio su área
Entonces se lee el área nueva en los días siguientes
Cuando la muevo a otra celda
Entonces se encuentra al filtrar por la celda nueva y no por la antigua
  Y conserva su identificador
```

**S36c — Quitar una charca**
```
Dado el campo de referencia detenido con una charca P con huevos, larvas y pupas
Cuando quito P
Entonces se quita con todo lo que contiene (todas sus cohortes)
  Y no vuelve a leerse en ningún día posterior
  Y no recibe huevos ni emergen mosquitos de ella
  Y las hembras que la tenían como destino pierden ese destino
  Y las demás charcas conservan su identificador
```

**S37a — Añadir una cohorte**
```
Dado el campo de referencia detenido, con una charca y una cohorte de 100 larvas
Cuando añado 50 huevos en esa charca
Entonces la charca suma 50 huevos más y la suma por etapas sigue coincidiendo con las estadísticas tras el siguiente día completado
  Y los 50 huevos siguen en los días siguientes, avanzando de etapa según el modelo
```
Una cohorte añadida puede fundirse con otra del mismo día, charca y etapa: se comprueba por recuentos, no por identidad de cohorte.

**S37b — Cambiar el número de individuos**
```
Dado el campo de referencia detenido con una cohorte de 100 larvas
Cuando cambio su número a 10
Entonces la suma por etapas refleja 10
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

**S38b — Cambiar la capacidad de un enjambre**
```
Dado un enjambre con capacidad 10 y 6 machos
Cuando cambio su capacidad a 8
Entonces se lee 8
Cuando cambio su capacidad a 4
Entonces se rechaza con el motivo "capacidad superada" y la capacidad sigue en 8
```

**S38c — Quitar un enjambre deja sueltos a sus machos**
```
Dado el campo de referencia con un segundo enjambre S2 añadido, detenido, con 5 machos asignados al enjambre S
Cuando quito S
Entonces los 5 machos se leen "sueltos" ese día
  Y S no vuelve a leerse en ningún día posterior
```

**S38d — Los machos sueltos vuelan en busca de otro enjambre**
```
Dado el escenario de S38c, con las 20 semillas
Cuando continúo 1 día
Entonces cada uno de los 5 machos que sigue vivo se lee en una posición distinta de la que tenía
  Y cada uno está en otro enjambre o suelto, buscando
  Y los que han muerto ya no se leen
Cuando continúo un día más
Entonces cada macho vivo que seguía suelto vuelve a estar en una posición distinta
```
El vuelo es **obligatorio**: al salir de su enjambre el macho busca otro. Se comprueba a 1–2 días porque a los 30 casi todos habrían muerto y no se demostraría nada. Hoy un macho cuyo sitio desaparece queda atrapado (no vuela ni aparea) por conservar un identificador inexistente (`catalogo/10`, hallazgo 3): la API debe ponerlo en "suelto". Se restringe a los machos del enjambre quitado.

**S39 — Forzamiento editado**
```
Dado el campo ancho con clima (sin serie de lluvia de escenario), detenido con 5 días completados, con las 20 semillas
Cuando fijo la lluvia de la celda (fila 3, columna 4) a 50 mm por día desde el día 6 y continúo hasta el día 10
Entonces la lluvia leída en esa celda es 50 mm en el día 6 y en todos los días siguientes
  Y no se recarga del clima original
  Y, por pares de semillas, la superficie húmeda de las charcas de esa celda en el día 10 es mayor que sin la edición, con intervalo de confianza del 95 % que no incluye 0
  Y en otro motor del mismo proceso la lluvia de esa celda no cambia
```
La edición se mantiene hasta que se cambie de nuevo. Exige una capa de sobrescritura persistente **por motor** (el clima comparte buffers entre clones). El viento no es editable.

**S40 — Repetir un registro de ediciones da el mismo resultado**
```
Dado el campo de referencia con semilla 7, con una constante cambiada en el día 3 y una charca quitada en el día 6
Cuando leo el registro de ediciones
Entonces contiene dos entradas, con su día, operación, objeto y valores
Cuando repito la ejecución aplicando ese registro
Entonces el estado completo final es idéntico al de la ejecución original
```
Es la única igualdad exacta tras editar: se compara con la repetición, nunca con la ejecución sin editar.

**S41 — Una edición cambia el sistema de población**
```
Dado el campo de referencia ampliado a 200 personas, transmisión activa, población máxima 1.000 y las 20 semillas
Cuando, en el día 5, añado 100 hembras infecciosas repartidas por igual entre las celdas que tienen personas
Entonces, por pares de semillas, la diferencia media de personas infecciosas al día 30 (con hembras menos sin ellas) es positiva con intervalo de confianza del 95 % que no incluye 0
```

### Rechazos, límites y aislamiento

**S42a — Rechazos sobre constantes**
```
Dado el campo de referencia detenido
Cuando intento borrar una constante
Entonces se rechaza con el motivo "las constantes no se borran" y el valor no cambia
Cuando intento cambiar una constante que no existe
Entonces se rechaza con el motivo "no existe"
Cuando intento dar a una constante numérica un texto
Entonces se rechaza con el motivo "tipo equivocado"
```
Los valores fuera de rango y las sumas incorrectas no se comprueban aquí (D11).

**S42b — Rechazos sobre mosquitos**
```
Dado el campo de referencia detenido con una hembra H inseminada (elegida observando la ejecución con semilla 7)
Cuando intento cambiar su identificador o su sexo
Entonces se rechaza con el motivo "campo no editable"
Cuando intento desinseminarla
Entonces se rechaza con el motivo "campo no editable"
Cuando intento fijar su celda directamente sin cambiar su posición
Entonces se rechaza con el motivo "campo derivado"
```

**S42c — Rechazos sobre entidades inexistentes**
```
Dado el campo de referencia detenido
Cuando intento quitar o editar una entidad que no existe, un mosquito muerto o una charca ya quitada
Entonces se rechaza con el motivo "no existe"
Cuando intento añadir una cohorte a una charca ya quitada
Entonces se rechaza con el motivo "no existe"
```

**S42d — Rechazo con la ejecución en marcha**
```
Dado el campo de referencia en marcha
Cuando intento editar
Entonces se rechaza con el motivo "la ejecución está en marcha"
```
```

**S42e — Rechazo con el motor roto**
```
Dado el campo de referencia con el motor roto
Cuando intento editar o avanzar
Entonces se rechaza con el motivo "el motor está roto"
```
```

**S42f — Editar sin empezar se acepta**
```
Dado el campo de referencia sin empezar
Cuando intento editar
Entonces se acepta (sin empezar equivale a detenido con 0 días completados)
```

**S43a — Límite de un enjambre, en lote**
```
Dado un enjambre de capacidad 10 con 8 machos
Cuando asigno 5 machos más en una sola petición
Entonces se asignan 2
  Y la respuesta informa de que 3 no se aplicaron por el límite
```

**S43b — Límite exacto y límite superado, individual**
```
Dado un enjambre de capacidad 10 con 9 machos
Cuando asigno 1 macho más
Entonces se asigna y la ocupación es 10
Cuando asigno 1 macho más
Entonces se rechaza con el motivo "capacidad superada" y la ocupación sigue en 10
```

**S43c — Siembra por encima de la capacidad**
```
Dado un escenario que siembra 15 machos asignados a un enjambre de capacidad 10
Cuando cargo el escenario
Entonces la siembra se rechaza entera con el motivo "capacidad superada"
```
Hoy el motor la admite (`mosquito_submodel.cpp:304-307`); cambio de comportamiento en P1b.

**S43d — Población máxima, individual**
```
Dado el campo de referencia con población máxima 25 y 25 mosquitos
Cuando intento añadir un mosquito
Entonces se rechaza con el motivo "población máxima superada"
```
```

**S43f — Población máxima, en lote**
```
Dado el campo de referencia con población máxima 25 y 22 mosquitos
Cuando añado un lote de 5 mosquitos
Entonces se añaden 3 y la respuesta informa de que 2 no se aplicaron
```

**S43e — Borde de la rejilla**
```
Dado el campo de referencia detenido
Cuando intento colocar una entidad fuera de la rejilla
Entonces se rechaza con el motivo "fuera del mapa"
Cuando la coloco en la posición exacta del borde interior
Entonces se acepta y se lee en la celda del borde
```

**S44 — Los motores son independientes**
```
Dado dos motores del campo de referencia con la misma semilla
Cuando paro uno en el día 5 y dejo el otro en marcha hasta el día 10
Entonces el primero queda con 5 días completados y el segundo con 10
Cuando cambio una constante y la lluvia de una celda solo en el primero
Entonces el segundo conserva sus valores originales
```

**S45a — Ejecutar hasta el día 0**
```
Dado el campo de referencia sin empezar
Cuando pido ejecutar hasta el día 0
Entonces no ocurre nada y quedan 0 días completados
```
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
| NOT_FOUND | "no existe" | S12, S19, S42a, S42c |
| OUT_OF_MAP | "fuera del mapa" | S20, S43e |
| CAPACITY_EXCEEDED | "capacidad superada" | S38b, S43b, S43c |
| POPULATION_MAX | "población máxima superada" | S7, S43d |
| ENGINE_BROKEN | "el motor está roto" | S7, S42e |
| RUN_IN_PROGRESS | "la ejecución está en marcha" | S9, S42d |
| CONSTANT_NOT_DELETABLE | "las constantes no se borran" | S42a |
| WRONG_TYPE | "tipo equivocado" | S42a |
| READ_ONLY | "solo lectura" | S31 |
| IMMUTABLE_FIELD | "campo no editable" | S42b |
| DERIVED_FIELD | "campo derivado" | S42b |
| DAY_UNAVAILABLE | "ese día ya no está disponible" | S15 |
| RUN_ENDED | "la simulación terminó" | S45b |
| REMOVE_NOT_SUPPORTED | "no se permite quitar personas" | S46 |
| (aviso) RUN_ENDED_BEFORE_DAY | código de aviso, no rechazo | S5 |

Regla de consistencia: una **entidad o ruta inexistente** devuelve NOT_FOUND; un **parámetro inválido** (celda fuera de la rejilla, día pasado) devuelve su propio motivo; una **lista vacía** nunca es error.

## 8. Vocabulario DSL (capa 2, solo firmas)

Acciones: `given_reference_field(seed, days)`, `given_wide_field(seed)`, `given_load_field(seed)`, `given_empty_field()`, `given_engine_pair(seed)`, `given_run_stopped_after(days)`, `given_run_in_progress(day)`, `given_stop_requested_during_day(day)`, `given_population_limit(n)`, `given_transmission_active()`, `given_no_wind_field()`, `when_run_until(day)`, `when_stop_in(n)`, `when_stop_now()`, `when_continue()`, `when_read(kind, filter?)` con `kind` ∈ {mosquitos, personas, picaduras, charcas, cohortes, enjambres, constantes, forzamiento, estadísticas, registro_de_ediciones}, `when_read_one(kind, id)`, `when_read_cells(cells)`, `when_count_by_cell(kind, by)`, `when_change_constant(path, value)`, `when_add(kind, spec)`, `when_add_batch(kind, specs)`, `when_remove(kind, id)`, `when_edit(kind, id, changes)`, `when_override_forcing(day, cell, variable, value)`, `when_replay(edit_log)`.
Aserciones: `then_completed_days(n)`, `then_all_share_date()`, `then_state_equal(a, b)`, `then_same_identity(id)`, `then_rejected(code)`, `then_warning(code)`, `then_empty()`, `then_engine_broken()`, `then_readable_while_broken()`, `then_sum_matches(reading, total)`, `then_mean_difference_over_seed_pairs(magnitude, sign, ci95)`, `then_median_time_within(percent, ci95)`, `then_outputs_equal(a, b)`.

## 9. Controladores y simuladores (capa 3) y concurrencia

Todo en Python a través del binding pybind11 (D2). Una prueba que pasa en C++ puede fallar a través del binding; probando siempre por el binding se corrige el binding y la prueba a la vez. Las comparaciones de estado completo y los tiempos (S4, S10, S26) se miden desde Python; si el binding distorsiona un tiempo, se mide el bucle de días dentro de C++ y se invoca desde Python. Los tests C++ existentes no cambian.

**Concurrencia (D12).** El bucle de días corre con el GIL liberado y solo acepta una bandera de "parar" desde otro hilo. Las lecturas y ediciones se rechazan con la ejecución en marcha (S9, S42d). `given_stop_requested_during_day` provoca la petición dentro del día de forma determinista (gancho de pruebas en la frontera de subpaso, no en el modelo). El binding debe: lanzar excepciones en lugar de cerrar el proceso (hoy `main` llama `std::exit` seis veces); fijar el número de hilos por llamada (hoy es global); tomar el cerrojo de proceso de netCDF que hoy está en `omp critical`; y no exponer los accesos que avanzan el azar (`Coordinator::rng()`, `transmission_mutable()`).

## 10. Esqueleto mínimo (walking skeleton)

**S0** seguido de **S1** con la lectura de un mosquito (S13 reducido a identificador, sexo y posición). Cruza las cuatro capas: escenario en lenguaje de dominio; DSL `given_reference_field` / `when_run_until` / `when_read_one`; controlador Python sobre el módulo pybind11; motor con frontera de día que se puede pedir parar.

## 11. Fases (derivadas de los escenarios)

| Fase | Contenido | Escenarios que la cierran |
|---|---|---|
| P1a | Módulo pybind11 mínimo y aditivo; parada y lectura; `born_day`; marcador "sin días"; motor roto; índice por celda de mosquitos, charcas y enjambres (con coste cero si no se usa); ocupación por sitio; inventario de constantes sin uso; gancho de prueba para parar dentro de un día. Sin cambiar ninguna salida existente. | S0–S20, S22–S23b, S26, S45a, S45b |
| P1b | Convención única métrica de celda (rejilla de densidad, disparo de brote y semillas); el motor rechaza la siembra por encima de la capacidad; regeneración de los golden con diff revisado. | S21, S43c |
| P2 | Migrar la animación y los volcados de depuración a la API, con adaptador de bases de día. | S24, S25 |
| P3 | Migrar el harness de escenarios a la API; las métricas `pending` pasan a observables. Los escenarios con constantes por entorno siguen por subproceso hasta P4. | S24 sobre el harness; los 32 escenarios actuales usando la API |
| P3b | Identificadores estables de charcas, cohortes y enjambres (D8). | previo a P4; S16–S18 con ids estables |
| P4 | Copia de la configuración por motor (~75 sitios; referencias `static const` incluidas); capa de sobrescritura del forzamiento por motor; edición de constantes y entidades (un macho cuyo sitio se quita pasa a suelto); límites; registro de ediciones. | S27–S43b, S43d–S43f, S44, S46 |
| P5 | Red y visualizador en tiempo real. | por definir |

## 12. Riesgos y alternativas descartadas

Riesgos: (1) un `throw` dentro de una región OpenMP no lo captura el binding (`mosquito_submodel.cpp:1343` y rutas sin verificar). (2) `omp_set_num_threads` y `omp_set_max_active_levels` son globales. (3) la construcción concurrente de motores exige el cerrojo de netCDF. (4) accesores no const que avanzan el azar. (5) el índice por celda es de 16 bits (límite 32 767 celdas por lado). (6) una edición de una constante derivada (p. ej. velocidad de vuelo) deja incoherente su derivado sin error mientras no se valide (D11). (7) quitar un mosquito por swap-remove cambia el flujo de los demás (coherente con D7, escrito aquí). (8) el índice por celda perezoso puede costar aunque no se use si se mantiene en cada movimiento; se mide en S26. (9) añadir `born_day` puede cambiar los bytes de la vista de depuración si vuelca todas las columnas. (10) las estadísticas diarias no se recalculan al editar: las igualdades con ellas se exigen tras el siguiente día completado.

Alternativas descartadas: flujo de azar por mosquito (alternativa descartada de D7; mejora futura); rollback por copia diaria del estado (alternativa descartada de D9; coste); edición de constantes sobre la configuración global (D1; las copias internas no se actualizarían); mutex por motor en P1 (D12; se difiere a P5); recortar o fusionar escenarios (el autor decidió conservar todos: cada uno prueba algo distinto).

## 13. Fuera de alcance

- Los problemas internos de cada uno de los 32 escenarios actuales (se retoman con la API disponible).
- Cambios de modelo: volumen de sangre, paridad, carga parasitaria, ITN/IRS, edad e inmunidad humanas, intentos fallidos por mosquito.
- Rangos y sumas de constantes al editar (D11).
- Flujo de azar por mosquito.
- Quitar personas (D15).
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
| 2026-12-09 | S44 | en P1a | en P4 (edita) | Revisión 2 |
| 2026-12-09 | S13, S42d, S43d, S45 | varios escenarios bajo un encabezado | S13a/b, S42d/e/f, S43d/f, S45a/b | Revisión 2 |
| 2026-12-09 | S27, S30, S32b, S36a, S39, S41 | "es positiva" | con intervalo de confianza del 95 % y ventana; S27 y S30 con temperatura fija | Revisión 2 |
| 2026-12-09 | §2 | celda sin definición | origen, orientación, bordes y fórmula | Revisión 2 |

Tras la aprobación de la capa 1, todo cambio nuevo se anota aquí con fecha, escenario, antes/después y motivo.
