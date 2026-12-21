# ABM en directo: ver, pausar y modificar la simulación desde una interfaz Tauri

* **Author:** david-fm
* **Date:** 2026-12-13
* **Status:** **Ejecución completa (2026-12-15)**: fases F-1, F0a, F0b, F1 a F6 hechas y las escenas L1–L55 en verde (`mal-ui/tests/live/green.txt`). Solo queda la **pasada final de escenarios**, que corre el autor o el coordinador; tras ella el plan pasa a `docs/plans/completed/`. Detalle en «Estado de las fases» (§6). Originalmente: **Capa 1 CONGELADA el 2026-12-13** (enmendada en L1, L37 y L42 el 2026-12-13; en L45, L46 y L47–L55 el 2026-12-14; en L40, L54, §4 hecho 4 y §7 el 2026-12-15, §8; L43 y S46 de abm_state_api, aprobadas por el autor el 2026-12-15, §8) (etiqueta `atdd-layer1-frozen-abm-en-directo`). Cambios solo por el control de cambios (§8). D1–D5 decididas; supuestos A1–A7 aceptados.
* **Adición aprobada por el autor (2026-12-19):** Grupo J, escala y distancias (L56–L61), en §2. No modifica L1–L55.
* **Método:** EGM + ATDD. Los escenarios (§2) son la especificación; los ficheros se derivan de los tests que fallan.
* **Rama de trabajo:** `sim/abm-state-api` (continúa el plan completado `docs/plans/completed/abm-state-api/`).
* **IDs:** los escenarios de este plan se llaman `L1`…`L55` (de *live*) para no chocar con los `S*` de `abm_state_api`.

---

## 1. Contexto y objetivos

El motor del ABM ya expone una API de estado (módulo `mal_abm_state`, plan `abm-state-api`, 102 escenarios vigentes): ejecutar hasta un día, parar, continuar, leer individuos por celda, cambiar constantes y añadir, editar o quitar entidades. Hoy solo se usa desde Python y desde tests. No existe interfaz ni servicio en directo.

Este plan construye el **emulador en directo**: una aplicación de escritorio (Tauri) donde el usuario lanza el ABM con los parámetros de `malariasim abm`, lo ve avanzar sobre el mapa del AOI celda a celda (como el GIF), lo pausa, lo modifica y lo continúa.

| Req. | Requisito | Escenarios |
|---|---|---|
| R1 | Lanzar en directo con las mismas opciones que `malariasim abm`, desde un formulario gráfico | L3–L6 |
| R2 | Ver el estado conforme avanza: mapa del AOI integrado por celda | L14–L16 |
| R3 | Parar y continuar | L7–L13 |
| R4 | Zoom: la simulación sigue en todo el territorio, solo se carga la parte visible | L17–L22 |
| R5 | Con una sola celda a la vista, ver individuos y no agregados | L23–L27 |
| R6 | Ver las métricas del GIF | L28–L33 |
| R7 | Modificar la simulación en directo | L34–L44 |
| R8 | El motor corre embebido en la aplicación | L1–L2 |
| R10 | Si el motor falla a mitad de ejecución, la interfaz lo dice y sigue siendo útil | L45–L46 |
| R9 | Las capacidades de usuario se comprueban desde la interfaz | los marcados `[UI]` |

### Hechos del motor que condicionan el plan (verificados en `pybind_module.cpp`)

1. **Lecturas y ediciones se rechazan mientras el motor corre** (`RUN_IN_PROGRESS`). Solo `completed_days`, `is_running`, el registro de ediciones y las marcas se leen sin guarda.
2. **La pausa se hace efectiva al terminar el día en curso**, nunca a mitad de un día.
3. **Un motor creado y aún no ejecutado está en reposo en el día 0**: se puede leer y editar. (El modo `launch` con retención, en cambio, queda "corriendo" y rechaza lecturas; no se usa.)
4. **Quitar personas** (hasta 2026-12-15 no se permitía: `REMOVE_NOT_SUPPORTED`). Desde la enmienda de 2026-12-15 (§8) se quitan como el resto de individuos, sin renumerar a las demás personas de su celda: cada persona conserva su id `(celda << 32) | ranura`, y las ranuras no se reutilizan en la sesión. Mosquitos, charcas, enjambres y cohortes ya se quitaban.
5. **Una edición de constante** se aplica desde el día siguiente en la mayoría de los casos. Algunas (condición inicial, campo de enjambres) se aplican al instante o solo antes del día 0; el motor las rechaza fuera de su ventana.
6. **Defecto conocido del motor:** `entities_edited` se marca *antes* de validar la edición; un rechazo posterior bloquea ediciones de condición inicial. L43 lo especifica como corrección.
7. **Tres definiciones de celda** (individuos por posición, mapa por fila/columna recortada, charcas por la cuadrícula del entorno) que pueden diferir en una fila o columna. L23 exige que coincidan.
8. **Métricas del GIF:** panel "Now" (hembras, machos, adultos infecciosos, huevos, larvas, pupas, charcas húmedas de total, charcas con inmaduros), serie de población por día (escala log), clima de los últimos 90 días (lluvia, temperatura, humedad `z`) y, con transmisión, SEIR por día, picaduras por día e I_V total. La API actual **no expone temperatura ni humedad `z`** por territorio: se añaden en F3.
9. **Determinismo:** el motor es reproducible dado el mismo conjunto de opciones, la semilla **y el número de hilos** (hay bucles OpenMP). Las comparaciones exactas de este plan fijan 1 hilo; si en la capa roja una igualdad exacta no se sostiene con 1 hilo, es un cambio de especificación (§8), no un ajuste del test.

### Decisiones tomadas por el autor

* Motor **embebido**: se extrae el `Handle` a C++ puro, ABI de C plana con JSON, crate Rust que la consume.
* Paquete nuevo **`mal-ui/`** (nivel core).
* Pruebas de interfaz con **`tauri-driver`** (WebDriver) en un contenedor Docker Linux.

### Decisiones de diseño que se derivan (a confirmar al aprobar la capa 1)

* **A1.** Se lanza desde un **formulario gráfico** que ofrece los parámetros de `malariasim abm` (los de §7 excluidos no aparecen) con valores por defecto, ayudas y validación en el propio formulario. Al lanzar, la simulación queda en el **día 0, en reposo** (motor creado, sin ejecutar). El usuario edita el estado inicial y pulsa continuar.
* **A2.** Herramienta de usuario **"continuar hasta el día N"** (`run_until`); termina **pausada** en N. Si N es menor o igual al día actual se rechaza.
* **A3.** **El avance es día a día:** la aplicación ejecuta un día, lee la vista en el límite de día y publica; así se ve avanzar sin leer con el motor corriendo. Pausar se aplica en el siguiente límite. Mientras hay una pausa pendiente la interfaz está en "pausando" y no ofrece ediciones.
* **A4.** Con la simulación en marcha, o en "pausando", **no se ofrecen** las ediciones.
* **A5.** Una sola simulación activa; `--n-rollouts` mayor que 1 no se admite.
* **A6.** **Añadir un individuo a una celda** hace zoom sobre esa celda y deja **elegir con el ratón dónde colocarlo** dentro de ella (el motor exige coordenadas). Es lo que define "en la celda (r, c)" en L37 y L41.
* **A7.** "Una celda a la vista" = la vista contiene exactamente una celda, por zoom o por selección (son la misma acción).

---

## 2. Escenarios de aceptación (capa 1)

**Convenciones.**
* Región de prueba **`accra-coastal-test`** (Accra–Tema, celdas de 1 km, 3 meses de 2024: enero a marzo, 91 días), semilla `20261117`, 1 hilo, 30 días salvo que se diga otra cosa. Tiene `R` filas y `C` columnas (cuadrícula de la región, fijada en la capa roja). Las celdas de los ejemplos, como `(4, 6)`, son celdas **de tierra** que la capa roja fija una vez y registra; sustituirlas por otras no es un cambio de especificación mientras sigan siendo de tierra y cumplan la condición del escenario (p. ej. con mosquitos). Las celdas de mar abierto se muestran sin dato.
* Celdas: `(fila, columna)`, base 0; "de la fila a a b" es un rango **inclusivo**. Una vista de `r` filas por `c` columnas contiene `r·c` celdas.
* **El modelo es estocástico:** las afirmaciones comparan dos ejecuciones deterministas con las mismas opciones, o son propiedades acotadas (sumas, rangos, monotonía sobre varias semillas). Ninguna fija un valor aleatorio concreto.
* "Individuo" = mosquito, persona o charca. "Error mostrado" = cualquier aviso de fallo visible al usuario.
* Etiqueta de nivel: `[host]` se ejecuta sin interfaz (C++/Rust, en el Mac o en el contenedor); `[UI]` se ejecuta contra la aplicación real con `tauri-driver` en Docker; `[vista]` es lógica pura de vista (zoom, recorte), con tests unitarios de frontend y una comprobación `[UI]` en el esqueleto.

### Grupo 0: el motor embebido `[host]`

**L1: el motor embebido da las mismas respuestas que la vía anterior**
```gherkin
Given the region accra-coastal-test, seed 20261117, 30 days, 1 thread
When I run it to the end with the engine as used before this change
And I run it to the end with the engine embedded in the application
Then the daily adults, eggs, larvae and pupae are equal on all 30 days
And the final people by state are equal
```

**L2: cerrar con la simulación en marcha, o en reposo, la termina limpiamente**
```gherkin
Given a simulation that is <situation>
When the application is asked to close
Then it ends within 10 seconds
And no process of the application is left alive
```
| situation |
|---|
| running between day 3 and day 4 of 30 |
| at day 0, idle |
| paused at day 10 |

### Grupo A: lanzar (R1) `[UI]`

**L3: lanzar con opciones válidas deja la simulación lista en el día 0**
```gherkin
Given the options: region accra-coastal-test, seed 20261117, 30 days, transmission enabled
When I launch the live simulation
Then it is at day 0 of 30
And it is not running
And the options shown are the ones I gave
And I can read and edit the state
```

**L4: en directo con las mismas opciones y semilla da lo mismo que el lote**
```gherkin
Given the options: region accra-coastal-test, seed 20261117, 30 days, 1 thread, transmission enabled
When I run the batch simulation with these options
And I launch the live simulation with these options and continue it until day 30
Then the adults per day of the live run equal those of the batch run on all 30 days
```

**L5: una opción inválida o no disponible en directo no lanza nada y dice cuál es**
```gherkin
Given the options with <fault>
When I launch the live simulation
Then no simulation is created
And the message names <option>
```
| fault | option |
|---|---|
| seeding mode "banana" | seeding mode |
| 0 days | days |
| unknown region "atlantis" without a bounding box | region |
| 3 rollouts | rollouts |
| a GIF output requested | gif |

**L6: con una simulación activa no se lanza otra**
```gherkin
Given a live simulation at day 5, paused
When I try to launch a second live simulation
Then I am told one is already active
And the first one is still at day 5
```

### Grupo B: parar y continuar (R3) `[UI]`

**L7: continuar hace avanzar los días y la serie sigue el ritmo**
```gherkin
Given a live simulation at day 0
When I continue it
And the day shown has gone past 2
Then the simulation is running
And when I pause it, the daily series has one point per completed day
```

**L8: parar detiene la simulación en un límite de día**
```gherkin
Given a live simulation that is running
When I pause it
Then it ends up paused at a whole day D
And while paused the day stays D, checked until 3 seconds after pausing
And the state at day D can be read
```

**L9: continuar tras parar sigue desde el mismo día, sin repetir ni saltar**
```gherkin
Given a live simulation paused at day D
When I continue it until day D+5
Then the daily series has exactly one point for each day from 1 to D+5
```

**L10: parar y continuar no cambia el resultado**
```gherkin
Given the options: region accra-coastal-test, seed 20261117, 30 days, 1 thread
When I run live to day 30 without pausing
And in another live run I go to day 10, then day 20, then day 30, pausing at each
Then the adults per day of both runs are equal on all 30 days
```

**L11: al llegar al último día queda terminada**
```gherkin
Given a live simulation of 30 days
When I continue it until day 30
Then it reports it is finished
And continuing is not offered
And the state at day 30 can still be read
```

**L12: continuar hasta un día ya pasado se rechaza**
```gherkin
Given a live simulation paused at day 10
When I ask to continue until day <n>
Then it is rejected saying the day has passed
And it is still paused at day 10
```
| n |
|---|
| 10 |
| 4 |

**L13: pausar de más no hace daño**
```gherkin
Given a live simulation <state>
When I pause it
Then it stays <state> with no error shown
```
| state |
|---|
| paused at day 10 |
| finished at day 30 |

### Grupo C: mapa por celda (R2) `[UI]`

**L14: el mapa tiene un valor por celda y su suma es el total de adultos**
```gherkin
Given a live simulation paused at day 10
When I look at the whole territory
Then the map has all the cells of the region
And the sum of the adults of the cells equals females plus males of the "Now" summary
And the scale is labelled as adults per cell, logarithmic
```

**L15: el mapa cambia con los días**
```gherkin
Given a live simulation paused at day 10
When I continue it until day 20
Then the map is labelled day 20
And at least one cell shows a different number of adults than at day 10
```

**L16: el mapa se actualiza mientras la simulación corre**
```gherkin
Given a live simulation that is running
When I observe the map on three consecutive updates
Then the day it is labelled with grows each time
And on each update the sum of the adults of the cells equals the adults of the summary of that same day
```

### Grupo D: zoom (R4)

**L17: al hacer zoom sobre 3x3 celdas la vista contiene solo esas 9** `[vista]`
```gherkin
Given a live simulation paused at day 10
When I zoom on the cells from row 2 to 4 and column 5 to 7
Then the view holds exactly those 9 cells
```

**L18: con zoom la simulación sigue en todo el territorio** `[UI]`
```gherkin
Given a live simulation paused at day 10, and the adults of every cell at day 20 known from a reference run with the same options
And I have zoomed on the cells from row 2 to 4 and column 5 to 7
When I continue it until day 20
Then the "Now" summary counts the whole territory
And after zooming out, every cell shows its adults of day 20
```

**L19: mover la vista sustituye las celdas cargadas** `[vista]`
```gherkin
Given I have zoomed on the cells from row 2 to 4 and column 5 to 7
When I move the view one column to the right
Then the view holds the cells from row 2 to 4 and column 6 to 8
And no cell of column 5 is held
```

**L20: alejar vuelve al territorio completo** `[vista]`
```gherkin
Given I have zoomed on the cells from row 2 to 4 and column 5 to 7
When I zoom out fully
Then the view holds all the cells of the region
```

**L21: un zoom en el borde del mapa deja la vista dentro del mapa, no falla** `[vista]`
```gherkin
Given a live simulation paused at day 10 on a map of R rows and C columns
When I zoom on the last two rows and the last two columns
Then the view holds the 4 cells of rows R-2 to R-1 and columns C-2 to C-1
And no error is shown
```

**L22: con zoom y la simulación en marcha, la vista sigue actualizándose** `[UI]`
```gherkin
Given a live simulation that is running, zoomed on the cells from row 2 to 4 and column 5 to 7
When I observe the view on three consecutive updates
Then it holds exactly those 9 cells each time
And the day it is labelled with grows each time
```

### Grupo E: una celda, individuos (R5) `[UI]`

**L23: con una sola celda se ven los individuos, no agregados**
```gherkin
Given a live simulation paused at day 10
And the map shows N adult mosquitoes in the cell (4, 6), with N greater than 0
When I zoom on only the cell (4, 6)
Then the view lists N mosquitoes, one entry each
And each entry shows its sex, age, gonotrophic state and infection state
And the people and the breeding pools of the cell are listed one entry each
And no aggregated count replaces them
```

**L24: una celda sin mosquitos lo dice, sin error**
```gherkin
Given a live simulation at day 0 and a cell with no mosquitoes
When I zoom on only that cell
Then the view says there are no mosquitoes
And the people and pools of the cell are still listed
And no error is shown
```

**L25: los individuos se actualizan con los días**
```gherkin
Given only the cell (4, 6) in view at day 10
When I continue until day 12
Then at least one mosquito listed on day 10 is still listed
And each mosquito listed on both days is 2 days older on day 12
```

**L26: se puede abrir el detalle de un individuo**
```gherkin
Given only the cell (4, 6) in view at day 10, listing a mosquito M
When I open M
Then I see its identifier, sex, age, gonotrophic state, infection state, position and cell
```

**L27: dejar la celda vuelve a los agregados** `[vista]`
```gherkin
Given only the cell (4, 6) is in view
When I zoom on rows 3 to 5 and columns 5 to 7
Then the view shows the aggregated adults per cell, not individuals
```

### Grupo F: métricas del GIF (R6) `[UI]`

**L28: el resumen "Now" es coherente con el mapa**
```gherkin
Given a live simulation paused at day 10
Then the "Now" summary shows females, males, infectious adults, eggs, larvae, pupae, wet pools, pools and pools with immatures
And females plus males equal the sum of the adults of the map
And infectious adults are not more than females plus males
And wet pools and pools with immatures are not more than pools
```

**L29: la serie de población tiene un punto por día**
```gherkin
Given a live simulation paused at day 10
Then the population series has 10 points, on a logarithmic scale
And each point has adults, eggs, larvae and pupae
```

**L30: el clima muestra como máximo los últimos 90 días**
```gherkin
Given a live simulation of 91 days, finished at day 91
Then the weather series holds the days 2 to 91, 90 days
And each day has rain, temperature and moisture
```

**L31: con transmisión activa se ven las métricas de transmisión**
```gherkin
Given a live simulation launched with transmission enabled, paused at day 10
Then I see the SEIR series, the bites per day and the total infectious vectors
```

**L32: sin transmisión no se muestran**
```gherkin
Given a live simulation launched without transmission, paused at day 10
Then the SEIR series, the bites per day and the infectious vectors are not shown
```

**L33: en el día 0 las series están vacías y no hay error**
```gherkin
Given a live simulation at day 0
Then each series says it has no days yet
And no error is shown
```

### Grupo G: modificar en directo (R7) `[UI]`

**L34: bajar la supervivencia diaria de los machos reduce los machos** (estadística, secuencial)
```gherkin
Given the seeds 20261117, 20261118 and 20261119
When for each seed I run live to day 10 and then to day 20 with the male daily survival unchanged
And for each seed I run live to day 10, set the male daily survival to 0.30, and go to day 20
Then for each seed the days up to day 10 are equal in both runs
And the mean of the males at day 20 with 0.30 is lower than the mean with the default
```

**L35: con la simulación en marcha o pausándose no se ofrecen las ediciones**
```gherkin
Given a live simulation that is <state>
Then the tools to change constants and to add, edit and remove individuals are not offered
And once it is paused they are offered
```
| state |
|---|
| running |
| pausing, with the pause not yet taken |

**L36: un valor inválido se rechaza y el estado no cambia**
```gherkin
Given a live simulation paused at day 10
When I set the male daily survival to 1.7
Then the change is rejected with the reason
And the males, females, people and pools are equal to what they were
And the change is not in the list of changes
```

**L37: añadir mosquitos a una celda los suma**
```gherkin
Given a live simulation paused at day 10 and the cell (4, 6) holding N adult mosquitoes
When I add 5 female mosquitoes in one action in the cell (4, 6), choosing for each a position inside the cell
Then the cell holds N+5 adult mosquitoes
And the total adults grow by 5
```

**L38: quitar un mosquito lo quita y no vuelve**
```gherkin
Given only the cell (4, 6) in view at day 10, listing a mosquito M
When I remove M
Then M is not listed
And after continuing until day 12, M is not listed
```

**L39: editar una persona cambia su estado**
```gherkin
Given only the cell (4, 6) in view, listing a susceptible person P
When I set P to infectious
Then P is listed as infectious
```

**L40: quitar una persona la quita para siempre**
```gherkin
Given only the cell (4, 6) in view at day 10, listing a person P
When I remove P
Then P is not listed
And the other people of the cell are listed with the same identifiers as before
And after continuing until day 12, P is not listed
```

**L41: se puede añadir una charca**
```gherkin
Given a live simulation paused at day 10 and the cell (4, 6) with K breeding pools
When I add a breeding pool in the cell (4, 6), choosing its position inside the cell
Then the cell lists K+1 breeding pools
```

**L42: la lista de cambios recoge lo aceptado, en orden y con su día**
```gherkin
Given a live simulation paused at day 10
When I add 5 mosquitoes in one action, continue until day 12, set the male daily survival to 0.50
And I try to set the male daily survival to 1.7
Then the list of changes has 2 entries (the addition of the 5 mosquitoes is one entry), in that order, each with its day, kind and value
And the rejected change is not in it
```

**L43: un rechazo no impide ediciones válidas posteriores del estado inicial**
```gherkin
Given a live simulation at day 0 with transmission enabled and a population limit of 1
When I try to add 1 female mosquito in the cell (4, 6), which is rejected for the population limit
And I then set the initial infectious fraction of the mosquitoes to 0.05
Then that change is accepted
```

**L44: al añadir un individuo la vista se centra en la celda y la posición se elige dentro de ella**
```gherkin
Given a live simulation paused at day 10 with the whole territory in view
When I start adding a mosquito to the cell (4, 6)
Then the view holds only the cell (4, 6)
And I can place the mosquito only inside that cell
And a position outside the cell is not accepted
```

### Grupo H: el motor falla por el límite de población (R10) `[UI]`

El motor tiene un límite operativo de población (opción `max_population`; 0 = sin límite). Al superarlo durante un día aborta ese día y queda **roto**; al añadir por encima del límite rechaza la edición. La opción no está en la línea de órdenes `malariasim abm`: el formulario la ofrece como **opción avanzada adicional** (A1). El límite de estos escenarios se calcula con una ejecución de referencia con las mismas opciones, como hacen los tests de `abm_state_api` (S7a, S7b).

**L45: si el motor falla por el límite de población, la interfaz lo dice y conserva lo ya simulado**
```gherkin
Given options with uniform seeding whose population limit equals the largest mosquito population of days 1 to 3 in a reference run with the same seed, and that run has more mosquitoes after day 4
When I launch the live simulation and continue it until day 10
Then it shows it failed during day 4, with the reason "population limit exceeded"
And 3 days are shown as completed
And continuing is not offered, and launching a new simulation is
And the daily series of days 1 to 3 can still be read, equal to the reference run
```

**L46: añadir por encima del límite se rechaza**
```gherkin
Given a live simulation with uniform seeding paused at day 4 with a population limit equal to the current mosquito population
When I add 1 female mosquito in the cell (4, 6)
Then the change is rejected with the reason "population limit exceeded"
And the mosquito population is equal to what it was
```


### Grupo I: completitud de edición (extensión aprobada por el autor, 2026-12-14)

Extensión: añade escenarios nuevos (L47 en adelante). No modifica ni sustituye ninguno de L1–L46. Región, semilla,
hilos y días como en las convenciones de §2. El panel de constantes lista las constantes del YAML agrupadas por su
sección; la lectura es la operación `read_constants` de la ABI (con `edit_refusal`, añadido de forma aditiva).

**L47: el motor expone todas sus constantes, y el motivo de no editar coincide con lo que acepta** `[host]`
```gherkin
Given the region accra-coastal-test, seed 20261117, 30 days, 1 thread, and an engine at day 0
When I read every constant of the engine
Then every value of model_constants.yaml is listed, as itself or as the table it belongs to (the weights and the preferences of a species),
   except the aliases species.active.* and the values that do not reach the engine (habitat_types.types, wildlife.class_suitability.* and wildlife.weights.*, read by the Python pipeline only)
And each constant with no refusal reason accepts its own current value as a change
And each constant with a refusal reason refuses that change with that same reason
```

**L48: buscar por texto deja a la vista solo las constantes cuyo nombre lo contiene** `[vista]`
```gherkin
Given the constants panel lists the constants of the engine
When I type "daily_survival" in the filter
Then the constants shown are those whose path contains "daily_survival", in every group
And a group with none of them is hidden
```

**L49: editar una constante del panel la aplica en pausa y queda en la lista de cambios** `[UI]`
```gherkin
Given a live simulation paused at day 10
When I set species.coluzzii.male_daily_survival to 0.65 in the constants panel
Then the panel shows 0.65 for species.coluzzii.male_daily_survival
And the list of changes has one constant entry for it, at day 10, with value 0.65
```

**L50: un valor que el motor rechaza se explica en palabras de dominio y el panel conserva el valor** `[UI]`
```gherkin
Given a live simulation paused at day 10 whose panel shows species.coluzzii.male_daily_survival as 0.773
When I set species.coluzzii.male_daily_survival to 1.7 in the constants panel
Then an alert says the value is not valid: a daily survival is a probability, between 0 and 1
And the panel still shows 0.773
And the list of changes has no entry for species.coluzzii.male_daily_survival
```

**L51: una constante que ninguna lectura usa se muestra de solo lectura, con su motivo** `[UI]`
```gherkin
Given a live simulation at day 0
When I look at geodesy.metres_per_deg_lat in the constants panel
Then it has no field to type a value in and no apply button
And it shows the reason "no reader of it reaches the state or an output"
```

**L52: un mosquito cambia su estado gonotrófico desde su detalle** `[UI]`
```gherkin
Given only the cell (4, 6) in view at day 10, listing a mosquito M
When I set the gonotrophic state of M to gravid
Then M is listed with the gonotrophic state gravid
And the list of changes has a mosquito entry with target gonotrophic_state=gravid and value M
```

**L53: una charca cambia su área, y la lista de cambios lo recoge** `[UI]`
```gherkin
Given only the cell (4, 6) in view at day 10, listing a breeding pool P
When I set the area of P to 40 square metres
Then no error is shown
And the list of changes has a pool entry with target area_m2=40 and value P
```

**L54: una persona se mueve a otra celda, con un identificador nuevo** `[UI]`
```gherkin
Given only the cell (4, 6) in view at day 10, listing a person P
When I move P to the cell (4, 7)
Then no error is shown
And P is no longer listed in the cell (4, 6)
And the list of changes has a person entry with target home_cell=4,7 and value P
```

**L55: con la simulación en marcha el panel no ofrece editar, y lo dice** `[UI]`
```gherkin
Given a live simulation that is running
Then the constants panel shows, for each constant, the reason "the simulation is running" and no apply button
And once the simulation is paused, the apply buttons are offered
```

### Grupo J: escala y distancias (adición aprobada por el autor, 2026-12-19)

Extensión: añade escenarios nuevos (L56 en adelante). No modifica ni sustituye ninguno de L1–L55. La vista de zoom debe
mostrar distancias y medidas coherentes con la configuración y con el motor (`mal-ui/docs/scale.md`): el tamaño real de la
celda, una barra de escala, un zoom métrico dentro de la celda y los machos de un enjambre dentro de su radio, dibujados
como ilustración.

**L56: la vista indica el tamaño real de la celda y una barra de escala** `[UI]`
```gherkin
Given a live simulation paused at day 10 whose cells are 1 km on a side
When I look at the whole territory
Then the page says the cell is 1 km by 1 km
And a scale bar is shown, labelled with a length in metres or kilometres
And the scale bar is no longer than its share of the view, and its length is the true length of its pixels
```

**L57: al ampliar dentro de la celda la escala cambia, y el zoom métrico muestra la celda a su tamaño real** `[UI]`
```gherkin
Given a live simulation paused at day 10 with one cell in view
Then the page shows a window of the cell, with its side in metres
And tras ampliar, los metros por píxel de la escala son menores (la mitad con un zoom de rueda) y la longitud en pantalla de la barra corresponde a esa escala (con el redondeo de la barra)
And when I zoom in again the metres per pixel are smaller again, with the same correspondence
And Escape goes back to the whole cell
```

**L58: los machos de un enjambre aparecen dentro de su radio configurado, y el dibujo lo dice** `[UI]`
```gherkin
Given a live simulation paused at day 10 with a swarm site in one cell and males in it
When I open the metric zoom of that cell at a window of 16 m or less
Then the swarm's radius and its capture zone are drawn to scale
And every male of the swarm is drawn inside the radius of the swarm of the configuration
And the legend says that the spread of the males is illustrative
```

**L59: el tamaño de una charca corresponde a su área, y los símbolos ampliados lo dicen** `[UI]`
```gherkin
Given a live simulation paused at day 10 with a pool of 25 m2 in one cell
When I open the metric zoom of that cell at a window of 16 m or less
Then the pool is drawn as a circle whose area is 25 m2 at the scale of the bar
And the legend says once that the symbols are enlarged and that the scale is the bar's
```

**L60: el clic y la selección siguen funcionando con el zoom métrico** `[UI]`
```gherkin
Given a live simulation paused at day 10 with one cell in view and a mosquito drawn in it
When I zoom in on that cell
And I click on that mosquito
Then the mosquito is chosen, and its detail opens
And a click on an empty spot of the cell is the cell's click, with its menu
```

**L61: el zoom métrico solo existe con una celda, y se sale con cualquier otro zoom** `[UI]`
```gherkin
Given a live simulation paused at day 10 with one cell in view and the metric zoom on
When I zoom to a range of two or more cells
Then the metric zoom is gone, and the window is not shown
```

---

### Grupo K: el mapa se mueve con la rueda, el arrastre y las teclas (enmienda de contrato aprobada por el autor, 2026-12-20)

Extensión: añade escenarios nuevos (L62 en adelante). No modifica ni sustituye ninguno de L1–L61. Retira los botones del
zoom métrico y el rectángulo de arrastre (`mal-ui/docs/ui-contract.md`, «Zoom por rueda y arrastre»): el zoom es la rueda,
el arrastre desplaza y las teclas hacen lo mismo. Clic sin arrastre sigue siendo el de la celda.

**L62: la rueda acerca y aleja la vista por mitades, centrada en el puntero** `[UI]`
```gherkin
Given a live simulation paused at day 10 with the whole territory in view
When I turn the mouse wheel up one notch with the pointer over the cell (1, 1)
Then the view holds half its rows and half its columns, rounded up, and the cell (1, 1) is among them
When I turn the mouse wheel down one notch with the pointer over the cell (1, 1)
Then the view holds the whole territory
```

**L63: la rueda sobre una celda abre su ventana a media escala, y el punto bajo el puntero queda bajo ella** `[UI]`
```gherkin
Given a live simulation paused at day 10 with one cell in view
When I turn the mouse wheel up one notch with the pointer a quarter of the way across and down that cell
Then the window is half the side of the cell
And its north-west corner is an eighth of the cell's side east and south, so the point under the pointer stays under it
```

**L64: arrastrar el mapa mueve las celdas, y el arrastre no abre el menú de una celda** `[UI]`
```gherkin
Given a live simulation paused at day 10, zoomed on the cells from row 2 to 3 and column 5 to 6
When I drag the map by one cell to the west
Then the view holds the cells from row 2 to 3 and column 6 to 7
And no cell menu is open
```

**L65: arrastrar la ventana métrica la mueve con el puntero, y el arrastre no abre el menú** `[UI]`
```gherkin
Given a live simulation paused at day 10 with one cell in view and its metric window at half the cell's side
When I drag the window 100 m to the east
Then the window's north-west corner is 100 m further east, at the same south
And no cell menu is open
```

**L66: un clic sin arrastre sigue siendo el clic de la celda, y abre su menú** `[UI]`
```gherkin
Given a live simulation paused at day 10, zoomed on the cells from row 2 to 3 and column 5 to 6
When I click on the cell (2, 5) without moving the pointer
Then the menu of that cell is open
And the view is unchanged
```

**L67: las teclas + y - acercan y alejan la ventana, las flechas la desplazan, y Escape vuelve a la celda entera** `[UI]`
```gherkin
Given a live simulation paused at day 10 with one cell in view and its metric window at half the cell's side
When I press +
Then the window is a quarter of the cell's side, centred where it was: its north-west corner is three eighths of the cell's side east and south
When I press the right arrow
Then the window has moved a quarter of its side to the east: its north-west corner is seven sixteenths of the cell's side east
When I press Escape
Then the window is the whole cell
```

**L68: el zoom métrico no tiene botones, y Shift con las flechas mueve las celdas de la vista** `[UI]`
```gherkin
Given a live simulation paused at day 10, zoomed on the cells from row 2 to 3 and column 5 to 6
When I press Shift and the right arrow
Then the view holds the cells from row 2 to 3 and column 6 to 7
And the page offers no button of the metric zoom
```

Test: `mal-ui/tests/live/test_09_mapa_controles.py` (capa 3, en el contenedor). Los escenarios de zoom de L57 y L60 se
ejecutan con la rueda, sin cambiar su texto (ver §8).

---

## 3. Vocabulario DSL (capa 2)

> **Fuente vigente:** `mal-ui/tests/live/dsl.py` (DSL) y `drivers.py` (operaciones de los drivers). La lista de abajo es la intención inicial y se queda corta: el DSL real añade lecturas (`read_*`), comprobaciones de contrato y el vocabulario de la vista.

Solo lo que usan los escenarios; sin HTTP, JSON, elementos de pantalla ni ficheros.

```
# tipos: Options, Sim, Series (lista de puntos por día), Change (kind, id, value, day)
given_options(w, region="accra-coastal-test", seed=20261117, days=30, threads=1, population_limit=0, **flags) -> Options
given_limit_that_breaks_on_day(w, options, day) -> int     # medido en una ejecución de referencia
given_live_simulation(w, options=None, at_day=0, state="idle"|"paused"|"running"|"finished") -> Sim
given_view(w, rows: tuple[int,int], cols: tuple[int,int])     # rangos inclusivos
given_cell_with_mosquitoes(w, minimum=1) -> (int,int)
given_cell_without_mosquitoes(w) -> (int,int)

when_launch(w, options) -> LaunchResult
when_batch_run(w, options) -> Series
when_continue(w, until: int | None = None) -> Result
when_pause(w) -> int                         # día en el que quedó
when_zoom_on(w, rows, cols) / when_move_view(w, d_row, d_col) / when_zoom_out(w)
when_open(w, kind, id) -> dict
when_set_constant(w, key, value) -> Result
when_add(w, kind, cell, position, spec) -> Result   # position: un punto dentro de la celda, o una lista de puntos (una sola acción que añade varios individuos, un solo cambio); elegidos como lo haría el usuario
when_edit(w, kind, id, changes) -> Result
when_remove(w, kind, id) -> Result
when_close_application(w) -> seconds
when_observe_updates(w, n) -> list[Update]   # n actualizaciones consecutivas

then_day_is(w, n) / then_state_is(w, state)
then_view_holds(w, rows, cols) / then_view_holds_count(w, n)
then_listed(w, kind, cell=None, n=None, id=None, attrs=None) / then_not_listed(w, kind, id)
then_summary(w) -> dict                      # females, males, infectious, eggs, larvae, pupae, wet_pools, pools, pools_with_immatures
then_series(w, kind) -> Series               # population, weather, seir, bites, infectious_vectors
then_map_sum_equals(w, value)
then_placement_limited_to(w, cell)
then_tool_offered(w, tool) / then_tool_not_offered(w, tool)
then_rejected(w, reason) / then_accepted(w) / then_population_unchanged(w)
then_changes(w) -> list[Change]
then_no_error_shown(w)
then_no_simulation_created(w) / then_message_names(w, option)
then_equal_series(w, a, b, kinds)
then_no_process_alive(w)
```

---

## 4. Drivers y simulaciones de dependencias (capa 3)

**Decididos:**

* **Driver `[UI]`:** `tauri-driver` (WebDriver) contra la aplicación Tauri real; cliente Selenium dentro de `pytest` (sin runner de Gherkin). Corre solo en el contenedor Linux (Xvfb + `WebKitWebDriver`); no funciona en macOS.
* **Driver `[host]`:** `pytest` llama directamente a la ABI C del motor (o a un test de Rust). Corre en el Mac y en el contenedor, sin Docker obligatorio.
* **Driver `[vista]`:** tests unitarios del frontend (sin navegador de Tauri).
* **Motor:** real, sin simulaciones, sobre la región de prueba `accra-coastal-test` con los datos de enero a marzo de 2024 que dejan `download` e `ingest` (P0). Se leen con `--data-root ~/.cache/malariasentinel/data`.
* **Esperas:** sondear el estado con plazo máximo; nunca esperas fijas, salvo "el día se mantiene" de L8 (3 s tras confirmar la pausa).
* **ABI:** cada excepción del motor (`RUN_IN_PROGRESS`, `NOT_FOUND`, `REMOVE_NOT_SUPPORTED`…) se traduce a un código estable en el JSON de respuesta; la tabla token → código se publica con la ABI y los tests `[UI]` comprueban el *motivo* mostrado, no el texto.
* **Concurrencia de la ABI:** `run_until`, lecturas y ediciones se serializan; `pause` y `completed_days` son llamables en cualquier momento y no esperan al día en curso.

**Decididas en la revisión del 2026-12-13:**

* **D1 = (b):** imagen con las dependencias de sistema; el código y las cachés de `cargo` y `cmake` se montan como volúmenes. Las builds van **fuera del árbol de la rama** (`~/.cache/malariasentinel-ui/<nombre-del-worktree>/`, vía `CARGO_TARGET_DIR` y el directorio de build de CMake), de modo que no rompen las builds de las otras ramas ni requieren tocar `.gitignore`.
* **D2 = (a):** la herramienta de usuario "continuar hasta N".
* **D3 = (b):** roles y etiquetas ARIA (`role=grid`, `aria-live` en el día, `aria-label` en los controles) más atributos `data-*` para cifras y recuentos.
* **D4 = (c):** el fallo se provoca con el límite de población del motor (L45, L46); no hay punto de inyección de fallos.
* **D5 = (a):** bucle día a día con lectura en cada límite.

**Abiertas:** ninguna de D1–D5. Los supuestos A1–A7 quedaron aceptados por el autor.

| # | Decisión | Opciones | Recomendación |
|---|---|---|---|
| D1 | Imagen Docker | (a) un `Dockerfile` por capas: base de dependencias fijada por digest → motor → app; (b) base con dependencias y compilación al lanzar, con el código y las cachés de `cargo`/`cmake` montados como volúmenes | (a) para CI; (b) para iterar |
| D2 | Llegar a un día exacto | (a) "continuar hasta N" de usuario (A2); (b) orden de prueba oculta | (a) |


| D5 | Cómo ve avanzar la UI | (a) bucle día a día con lectura en cada límite (A3); (b) empuje desde el gancho de fin de día del motor; (c) solo al pausar | (a) |

---

## 5. Esqueleto andante

El escenario más pequeño que cruza las cuatro capas: **L3 + L7**.

> Lanzar con opciones válidas (L3) y continuar hasta que el día mostrado supere 2 (L7), con una vista de una sola celda abierta (L17).

Cruza: Gherkin → DSL → `tauri-driver` en Docker → aplicación Tauri → crate Rust → ABI C con JSON → núcleo C++. Si pasa, el puente completo funciona.

---

## 6. Fases

| Fase | Contenido | Puerta (escenarios) |
|---|---|---|
| P0 | **Prerrequisito de datos (fuera de este plan, en la subrama `sim/datos-download-ingest`):** `malariasim download --aoi accra-coastal-test --years 2024 --months 1,2,3` y `malariasim ingest --aoi accra-coastal-test` dejan lo que el ABM necesita, y `malariasim abm --aoi accra-coastal-test --days 30` funciona | esa ejecución termina bien |
| F-1 | **Spike de infraestructura:** compilar el motor en el contenedor (medir tiempo y tamaño de imagen, fijar versiones de WebKitGTK/WebKitWebDriver y la arquitectura `linux/arm64`); arrancar una app Tauri mínima con `tauri-driver` y leer un atributo | la app mínima responde al driver |
| F0a | Extraer la lógica del `Handle` a C++ puro (sin `py::`); el binding queda intacto | los 102 de `abm_state_api` en verde, en serie (el S26 de ese plan compara tiempos y es inestable bajo carga) |
| F0b | Reducir el binding a una capa fina; definir la ABI C y la tabla token → código | 102 en verde + **L1** |
| F1 | Crate Rust, formulario de lanzamiento, esqueleto andante | L2, L3, L4, L7, L17 |
| F2 | Control: parar, continuar, continuar hasta, terminar; fallo del motor | L8–L13, L45 |
| F3 | Mapa y métricas (incluye clima y humedad nuevos en la ABI) | L14–L16, L28–L33 |
| F4 | Zoom y celda con individuos | L18–L27 |
| F5 | Modificar en directo (incluye corregir `entities_edited`) | L34–L44, L46 |
| F6 | Formulario con todas las opciones de lanzamiento | L5, L6 |

**Estado de las fases (2026-12-15).** Evidencia por fase, para que la pasada final sea la única pendiente:

* **F-1: hecha.** Spike en el contenedor (`linux/arm64`, OrbStack). Informe: `docs/plans/completed/abm-en-directo-f-1-spike.md` (1 passed en 1,28 s).
* **F0a: hecha.** `abm_state_api` en serie: `332 passed` dos veces seguidas, con el módulo recompilado. Informe: `docs/plans/completed/abm-en-directo-f0a-baseline.md`. Lógica del `Handle` en C++ puro (`mal_abm_state_core`; fusión `1209adc`).
* **F0b: hecha.** Binding reducido a una capa fina (`deb01c3`), ABI C con JSON y tabla token → código en `mal-ui/src-tauri/src/abi.rs`.
* **F1 a F6: hechas.** Crate Rust y formulario (`launch_args.rs`, `app.rs`), frontend (`mal-ui/frontend/src/`), y el conjunto `mal-ui/tests/live/green.txt` lista L1–L55 en verde. La última pasada completa con la app construida (`mal-ui/docs/ux-cycle-log.md`, ronda 5) dio 59 pasadas y 4 fallos, corregidos y relanzados; los escenarios añadidos después (L45–L55) se verificaron por separado.
* **P0: hecho según `docs/plans/in-process/datos-download-ingest.md`** (cambios 1 a 4 aplicados en la rama). Ese plan no tiene estado propio y su cierre lo decide el autor.
* **Pendiente, fuera de la ejecución:** la pasada final de escenarios (L1–L55, en contenedor) que corre el autor o el coordinador, y dos puntos de la revisión Goldfish de la enmienda de L45/L46 y de L47–L55 que el autor aún debe decidir (`mal-ui/docs/ux-cycle-log.md`, «Grupo I»). Tras la pasada, el plan se mueve a `docs/plans/completed/`.

---

## 7. Non-Goals

* Opciones de `malariasim abm` sin sentido en directo: `--gif*`, `--compile`, `--clean`, `--worktree`, `--timeout`, `--cohort-log`, `--output-dir`, `--debug`, `--n-rollouts` mayor que 1 (se rechazan, L5).
* Guardar o cargar instantáneas; escribir las salidas del lote desde la interfaz.
* Pruebas de interfaz en macOS o Windows nativos.
* Editar o quitar enjambres o cohortes desde la interfaz. (Quitar personas sí está dentro desde 2026-12-15, L40; §8.)
* Varios usuarios, acceso remoto, servidor de red.
* Puntuar, entrenar o predecir desde la interfaz.
* Repetir las 102 escenas del motor: este plan prueba que la interfaz expone sus capacidades, no la semántica del motor.

### Pruebas útiles no especificadas (sugerencias)

Avance de un día; velocidad de reproducción; AOI grande (rendimiento del zoom); persistencia del último zoom; edición de enjambres y cohortes; escritura de salidas.

---

## 8. Registro de cambios de la especificación

| Fecha | Escenario | Antes | Después | Motivo |
|---|---|---|---|---|
| 2026-12-13 | todos | Borrador v1: S1–S39, sobre un día 0 "pausado" por retención | v2: L1–L43; día 0 en reposo | Primera revisión Goldfish (3 informes): el modo con retención rechaza lecturas; S39 no podía fallar; S30 no era una propiedad válida |
| 2026-12-13 | todos | v2: región `synth-10x10`, supuestos A1 y A6 anteriores | v3 (y v4): región `accra-coastal-test` de enero a marzo de 2024 (91 días); A1 con formulario gráfico; A6 con colocación con el ratón; añadidos L44–L46 | Correcciones del autor antes de congelar la capa 1 (anterior a la etiqueta); se registra aquí por trazabilidad |
| 2026-12-13 | L1 | `Given a 10x10 synthetic region, seed 20261117, 30 days, 1 thread` | `Given the region accra-coastal-test, seed 20261117, 30 days, 1 thread` | Resto de la sustitución de región de la v3; detectado por la segunda revisión Goldfish. Aprobado por el autor |
| 2026-12-13 | L42 | "I add 5 mosquitoes" con 2 entradas esperadas, ambiguo frente a L37 | "I add 5 mosquitoes in one action"; la adición de los 5 es **una** entrada de la lista | L37 coloca cada mosquito con el ratón; una acción con 5 posiciones es un cambio. Aprobado por el autor |
| 2026-12-13 | L37 | "I add 5 female mosquitoes ... choosing for each a position" (sin definir si es una o cinco acciones) | "... in one action ..."; añadir mosquitos es una acción con una o varias posiciones y genera una entrada en la lista de cambios | Deja L37 coherente con L42; señalado por la revisión Goldfish del diff de las enmiendas. Aprobado por el autor |
| 2026-12-14 | L43 | `Given a live simulation at day 0` (opciones por defecto, sin transmisión) | `Given a live simulation at day 0 with transmission enabled` | Con el modelo de transmisión apagado el motor rechaza editar la fracción infecciosa inicial (`the transmission model is off`), así que el Then no podía cumplirse. Aprobado por el autor |
| 2026-12-14 | L45 | `Given options whose population limit equals the mosquito population after day 3 in a reference run with the same seed, and that run has more mosquitoes after day 4`; `And the state of day 3 can still be read` | `Given options with uniform seeding whose population limit equals the largest mosquito population of days 1 to 3 in a reference run with the same seed, and that run has more mosquitoes after day 4`; `And the daily series of days 1 to 3 can still be read, equal to the reference run` | Con las opciones por defecto la población de adultos baja desde el día 1 (125, 103, 79...), así que el Given original era insatisfacible (ningún límite hace fallar el día 4). Con `seeding_mode=uniform` (`accra-coastal-test`, 1 hilo, semilla 20261117, enero 2024) los adultos por día son 97252, 78946, 64289, 121209 (día 4 > día 1), determinista y estable en 3 semillas. Con límite 97252 el motor falla el día 4 (`population 121209 exceeds --max-population 97252`) con 3 días completados. El Then del estado de día 3 se sustituye por la lectura de la serie diaria (la que la interfaz ya muestra, un punto por día completado), que se compara con la ejecución de referencia; el resumen y los mosquitos del día abortado no se leen. Aprobado por el autor |
| 2026-12-14 | L46 | `Given a live simulation paused at day 3 with a population limit equal to the current mosquito population` | `Given a live simulation with uniform seeding paused at day 4 with a population limit equal to the current mosquito population` | Con las opciones por defecto la población baja desde el día 1: el límite del día 3 (79 adultos) está por debajo de la población del día 1 (125), el motor falla el día 1 y la simulación nunca llega al día 3. Con siembra uniforme el límite de la población del día 4 (121209) se fija y la adición de 1 hembra en la celda (4, 6) se rechaza (`POPULATION_MAX`) dejando el resumen igual; con límite 200000 se acepta. Aprobado por el autor |
| 2026-12-14 | L47–L55 | (no existían) | Grupo I: completitud de edición (panel de constantes, edición de mosquitos, charcas y personas) | Extensión aprobada por el autor: completitud de edición. Ningún escenario anterior se modifica |
| 2026-12-14 | L47 | `Then every value of model_constants.yaml is listed, except the aliases species.active.*` | `Then every value of model_constants.yaml is listed, as itself or as the table it belongs to (the weights and the preferences of a species), except the aliases species.active.* and the values that do not reach the engine (habitat_types.types, wildlife.class_suitability.*, wildlife.weights.*; read by the Python pipeline only)` | Medido en el motor: `read_constants` lista `species.<fila>.weights` y `.pref` como mapas enteros, y no recibe `wildlife.*` ni `habitat_types.types` (los lee solo el pipeline Python). Corrección propuesta por el agente antes del primer verde del Grupo I (dentro de la extensión aprobada); pendiente de confirmación del autor |
| 2026-12-14 | L54 | `And P is no longer listed in the cell (4, 6)` | `And the cell (4, 6) lists one person fewer` | El id de una persona es posicional, `(celda << 32) | ranura` (human_state.cpp): al salir de su celda, otra persona de la misma celda puede tomar la ranura y, con ella, el id de P. Medido en la primera ejecución del Grupo I. Propuesta del agente, pendiente de confirmación del autor |
| 2026-12-15 | L40 | Título "las personas no se pueden quitar"; `When I try to remove P`, `Then it is rejected saying people cannot be removed`, `And P is still listed` | Título "quitar una persona la quita para siempre"; `When I remove P`, `Then P is not listed`, `And the other people of the cell are listed with the same identifiers as before`, `And after continuing until day 12, P is not listed` | Objetivo del autor (2026-12-15, opción (d)): quitar personas conservando el id de las demás y sin renumerar. Cambian con él el hecho 4 de §4 y la no-meta de §7 (filas siguientes). Motor: `replace_individuals` conserva ids y `remove_entity(persona)` quita sin renumerar. Test: `test_03_edits.py::test_L40_removing_a_person_removes_it_for_good`. Aprobado por el autor (objetivo) |
| 2026-12-15 | §4 hecho 4 y §7 (no-meta) | Hecho 4: "Las personas no se pueden quitar (`REMOVE_NOT_SUPPORTED`)"; no-meta: "Quitar personas (el motor no lo permite, L40)" | Hecho 4: quitar personas permitido, ids de las demás estables, ranuras no reutilizadas; no-meta: solo enjambres y cohortes | Consecuencia de L40: ambos citaban la prohibición. Aprobado por el autor (objetivo) |
| 2026-12-15 | L54 | `And the cell (4, 6) lists one person fewer` (la fila de 2026-12-14 queda como historia) | `And P is no longer listed in the cell (4, 6)` | Restaurado: con ids estables, el id de P no lo tiene otra persona y no se reutiliza, así que "P no aparece" es comprobable. Identidad al mover (decisión de diseño): la persona toma una ranura nueva de la celda de destino (id nuevo, como dice D15 y el título de L54); su id anterior queda retirado; las demás personas de ambas celdas conservan su id. Test: `test_04_completeness.py::test_L54_…` (`then_not_listed_by_id`). Aprobado por el autor (objetivo) |
| 2026-12-15 | L43 | `Given … with transmission enabled`; `When I try to remove a person, which is rejected` | `Given … with transmission enabled and a population limit of 1`; `When I try to add 1 female mosquito in the cell (4, 6), which is rejected for the population limit` | Quitar una persona deja de rechazarse (L40), y el rechazo que probaba L43 desaparece. Se sustituye por un alta rechazada por el límite de población, que la interfaz sí produce y que pasa por el mismo camino del motor (`entities_edited` solo se marca si la orden se acepta). **Propuesta del agente; aprobada por el autor el 2026-12-15** |
| 2026-12-15 | S46 de abm_state_api (plan completado, otra capa 1) | "No se permite quitar personas (D15)": `remove_entity` se rechaza con `REMOVE_NOT_SUPPORTED` y X sigue leyéndose | Quitar X se acepta; X deja de leerse; el resto conserva su id; una persona nueva no recibe el id de X | Mismo cambio de producto que L40. Se registra aquí por trazabilidad. Test: `mal-core/tests/abm_state_api/test_06_rejections_limits.py::test_S46_quitar_una_persona_la_quita_y_las_demas_conservan_su_id`. **Aprobado por el autor el 2026-12-15** |
| 2026-12-19 | L56–L61 | (no existían) | Grupo J: escala y distancias (tamaño de la celda, barra de escala, zoom métrico, machos del enjambre, charcas por área, clic con zoom) | Adición aprobada por el autor, decisión de 2026-12-19. Ningún escenario anterior se modifica. Test: `mal-ui/tests/live/test_08_escala.py` |
| 2026-12-20 | L58, L59 | `When I open the metric zoom of that cell` (L58); `… at a window of 12 m` (L59) | `When I open the metric zoom of that cell at a window of 16 m or less` (L58 y L59) | Con una sola ampliación la ventana queda en 500 m: el radio del enjambre (0,5 m) mide 0,6 px y no se dibuja a escala (regla de 2 px), y una charca de 25 m² se dibuja con su marca mínima (área medida 494 m², no 25 m²). La ampliación métrica va por mitades desde 1 km (500, 250, 125, 62,5, 31,25, 15,6 m) y el mínimo es 10 m, así que «12 m» no se alcanza; 16 m o menos sí. Enmienda aprobada por el autor, que la comprobó a mano. |
| 2026-12-20 | L57 | `And the scale bar is 200 m or less for the whole cell and 100 m or less after one zoom in` / `And when I zoom in again the scale bar is shorter` | `And the scale bar is shorter after one zoom in than for the whole cell, and its length on the screen is the scale of the window (its length in px times the metres per px is the value shown, within the rounding of the bar)` / `… with the same correspondence` | La cota de 200 m y 100 m dependía del tamaño del lienzo: con la barra limitada a 120 px, 100 m exige un lienzo de unos 600 px de lado corto, y el lienzo de la aplicación mide 279 px de alto y 406 px de ancho en la vista de una celda (16:11 fijado por la vista). El lienzo lo limita el layout del producto, no la ventana. Lo que el escenario quiere comprobar (la escala cambia al ampliar, y la barra mide lo que dice en la escala de la ventana) se comprueba sin cota absoluta. Enmienda aprobada por el autor. |
| 2026-12-20 | L57 | (corrección del mismo día) `And the scale bar is shorter after one zoom in than for the whole cell …` / `And when I zoom in again the scale bar is shorter …` | `And tras ampliar, los metros por píxel de la escala son menores (la mitad con un zoom de rueda) y la longitud en pantalla de la barra corresponde a esa escala (con el redondeo de la barra)` / `And when I zoom in again the metres per pixel are smaller again, with the same correspondence` | El primer texto de la enmienda de esta misma fecha falló por el redondeo 1/2/5: con el lienzo de 279 px de alto la barra es de 200 m antes y después de ampliar, aunque la escala sí cambia. Se mide la escala (metros por píxel), que no depende del redondeo de la barra. Aprobado por el autor (coordinación). |
| 2026-12-20 | L62–L68 | (no existían) | Grupo K: el mapa se mueve con la rueda (por mitades, centrada en el puntero), el arrastre (desplaza celdas o la ventana métrica; no abre menú), el clic sin arrastre y las teclas (+ -, flechas, Shift+flechas). **Enmienda de contrato:** se retiran los botones del zoom métrico (`metric zoom controls`) y el rectángulo `div.drag-box`; con una celda en vista la nota de la ventana (`metric window`) siempre se muestra, con la celda entera al principio | Enmienda de contrato aprobada por el autor (2026-12-20); `mal-ui/docs/ui-contract.md`, «Zoom por rueda y arrastre». Ningún escenario anterior cambia su texto. Test: `mal-ui/tests/live/test_09_mapa_controles.py`; frontend: `ui.scale.test.ts`, `scale.test.ts`, `view.test.ts` |
| 2026-12-20 | L57 y L60 (capa 3, sin cambio de Gherkin) | Capa 3: `open_metric_zoom` pulsaba `metric zoom`; tras Escape, la nota de la ventana quedaba oculta (`is None`) | Capa 3: abrir no pulsa nada, comprueba que la nota de la ventana de la celda entera se muestra; el zoom es una muesca de rueda; tras Escape la ventana es la celda entera (lado 1000 m) | Consecuencia de la enmienda de 2026-12-20: sin botones, el paso «When I open the metric zoom» se cumple porque la ventana ya está en la celda, y «Escape goes back to the whole cell» se comprueba con la celda entera. Test: `test_08_escala.py` (L57, L60) |
| 2026-12-20 | L57, L60 y L61 (**aplicada**; aprobada por el autor el 2026-12-20) | L57: «Given … with one cell in view» y «When I open the metric zoom of that cell»; L60: «When I open the metric zoom of that cell and zoom in»; L61: «Then the metric zoom is gone, and its controls are not offered» | L57: se quita el «When» (la celda en vista ya es el estado inicial); L60: «When I zoom in on that cell»; L61: «Then the metric zoom is gone, and the window is not shown» | Ya no hay botones ni «controles» del zoom métrico: el zoom se hace con la rueda y las teclas (enmienda de 2026-12-20, grupo K). Solo se cambian estas tres frases; L58 y L59 no cambian. Aprobada por el autor |
| 2026-12-20 | Mapa: bloque «Precise zoom» (segunda parte de la enmienda, aprobada por el autor) | Campos numéricos de zoom (`zoom rows from…`, `zoom columns from…`), botones «Zoom» y «Zoom out», y el mensaje de rango no válido (`role=alert`) | Retirados. El rango de celdas se toma con Shift+Intro sobre dos celdas; el territorio entero con «Show whole map», Escape o doble clic | Todo el zoom queda en la rueda, el arrastre y el teclado. Capa 1 no cambia: sus pasos de zoom son de dominio («When I zoom on the cells…»); no nombran los campos. Capa 3: `real_ui.py` (`_zoom_to` por teclado, recorta el rango al mapa) y `tests/ui.zoom.test.ts`, `test-zoom.ts` |
| 2026-12-20 | L21 (**aplicada**; aprobada por el autor el 2026-12-20) | Título «un zoom que se sale del mapa se recorta, no falla»; «When I zoom on rows R-2 to R+1 and columns C-2 to C+1» | Título «un zoom en el borde del mapa deja la vista dentro del mapa, no falla»; «When I zoom on the last two rows and the last two columns» (el Then no cambia) | Sin los campos de rango («Precise zoom» retirado), el zoom se pide con la rueda, el arrastre o Shift+Intro sobre dos celdas del mapa: ya no hay forma de pedir un rango que salga del mapa. El recorte del motor de vista se conserva y lo cubren las pruebas unitarias, no este escenario. |
| 2026-12-21 | L35 (capa 3, sin cambio de Gherkin; aprobada por el autor el 2026-12-21) | Capa 3: `then_state_is("pausing")` y `then_tools_not_offered` eran dos lecturas de la página; el motor podía pasar a `paused` entre ambas y la segunda veía las herramientas ya ofrecidas | Capa 3: un solo paso `then_no_tools_while_pausing` con una lectura única (`tools_offered_with_state`): si el estado leído es `pausing`, no hay herramientas de edición; si ya es `paused`, la pausa se tomó entre la petición y la lectura y las herramientas pueden estar ofrecidas | Carrera de temporización medida en el tercer pase final (el estado `pausing` dura un día de simulación). El texto del escenario no cambia: lo que garantiza, que nunca se ofrece edición mientras se pausa, se comprueba ahora sobre una instantánea coherente. Test: `test_03_edits.py::test_L35...[pausing]`, `dsl.py`, `real_ui.py`, `drivers.py` |
