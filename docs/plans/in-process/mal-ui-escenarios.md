# Pestaña «Scenarios»: cargar los escenarios de aceptación en la app y reproducirlos paso a paso

Plan EGM + ATDD. **Estado: propuesta para validar por el autor.** La capa 1 (escenarios `V1`–`V18`, sección 2) todavía NO está
aprobada ni congelada: el autor la revisa primero (y las decisiones abiertas de la sección 9). Los escenarios usan el prefijo `V`
(viewer) para no chocar con los `L` de `abm-en-directo.md` ni con los `DA` de `mal-ui-datos.md`.

## 1. Contexto y objetivos

Los escenarios `L1`–`L61` y `DA1`–`DA18` comprueban que la app funciona; hoy solo se leen en los planes y se ejecutan en el
contenedor con pytest. El autor quiere poder **cargarlos en la app** para verlos: una pestaña nueva, «Scenarios».

Lo que se pide (lectura del coordinador, a validar):

1. **Búsqueda** arriba: filtra por id, título y descripción.
2. **Lista** debajo, como entradas de blog: título y descripción de cada escenario.
3. **Visor**: al elegir uno se carga el MISMO visualizador que el del ABM en directo (mapa, resumen, series, zoom), pero
   **de solo lectura**: sin formulario de lanzamiento, sin barra lateral izquierda, sin herramientas de edición, sin
   «continue/pause» del motor. La barra lateral derecha solo trae la información del test: id, título, texto Gherkin, pasos
   y si pasa o no.
4. **Reproducción de una ejecución grabada**: además de play/pausa, paso atrás y paso adelante.
5. **Cargador y ejecutor**: la app no «controla» el escenario por dentro (eso es el ABM en directo): lo ejecuta, graba la
   secuencia de estados y la reproduce.

### Hechos del repositorio que condicionan el diseño (leídos)

- Los tests son pytest en `mal-ui/tests/live/test_*.py`: el id va en el nombre (`test_L56_…`, `test_DA7_…`) y el texto Gherkin
  en el docstring, con la primera línea `«ID: título»` y después `Given/When/Then/And`. Eso se puede extraer **de forma estática
  (AST)**, sin ejecutar nada. Los parametrizados (L2, L5, L12, L13, L35) son un escenario con varios casos.
- No hay «descripción» separada en los docstrings (la capa 1 está congelada): se **deriva** (sección 4).
- El resultado «pasa/no pasa» sale de `junit.xml` de pytest o, para los `L` ya verdes, de `mal-ui/tests/live/green.txt`.
- Los tests `[UI]` ejecutan la app real en el contenedor (Selenium + tauri-driver); los `[host]` el backend sin ventana
  (`sim_host`); los `[view]` lógica TypeScript pura. Solo los dos primeros producen eventos `sim-update`. Los `DA` no tienen
  mapa (trabajos de datos) y los `[view]` tampoco.
- El visualizador es `mount(doc, root, backend)` de `frontend/src/ui.ts`, que depende solo de la interfaz `Backend`
  (`backend.ts`). Existe ya un `MockBackend`. Un `ReplayBackend` que implemente `Backend` reutiliza el visualizador entero.
- Cada `sim-update` lleva el `history` completo: grabarlo tal cual crece al cuadrado con los días (ver 4.2).

## 2. Escenarios de aceptación (capa 1)

Niveles: `[catalog]` extracción del catálogo (Python, sin app); `[replay]` el modelo de reproducción (TypeScript puro);
`[screen]` la pestaña (frontend con DOM simulado); `[record]` ejecutar y grabar (necesita el contenedor).
Sin azar propio: toda ejecución usa la semilla fija del escenario; se afirman propiedades, no valores aleatorios.

```gherkin
Scenario V1: the catalogue lists every acceptance scenario of both plans
  Given the tests of the live-simulation plan and of the data plan
  When the catalogue is built
  Then it holds one entry for each scenario id from L1 to L68 and from DA1 to DA18 that has a test
  And no id appears twice
  And a scenario that is run with several cases is one entry, not several

Scenario V2: each entry carries what the test says about itself
  Given the test of scenario L56
  When the catalogue is built
  Then its entry has the id "L56", the title written in its test and the text of its scenario
  And its steps are the lines of the text, in order, each tagged Given, When, Then or And
  And the text of the entry is exactly the text written in the test

Scenario V3: each entry says whether its test passes
  Given a record of the last test run in which L56 passed, L57 failed and L58 was not run
  When the catalogue is built with that record
  Then the entry of L56 says passed, the entry of L57 says failed with the reason, and the entry of L58 says not run
  And a catalogue built without any record says not run for every entry

Scenario V4: the search filters by id, title and description
  Given the catalogue
  When I type "swarm" in the search
  Then only the scenarios whose id, title or description contain "swarm" are listed, whatever the letter case
  And typing an exact id such as "L12" lists that scenario and no other
  And with several words every word must appear

Scenario V5: a search that matches nothing says so
  Given the catalogue
  When I type a text that no scenario contains
  Then no entry is listed
  And the page says that no scenario matches

Scenario V6: the list reads like a blog
  Given the Scenarios tab with no search typed
  When I look at the list
  Then each entry shows its title and its description, and its id and its result
  And the list holds no control of the simulation

Scenario V7: choosing a scenario opens the viewer at its first step, read only
  Given the list of scenarios
  When I choose a scenario that has a recording
  Then the viewer shows the same map, summary and series that the live simulation shows
  And it shows the first recorded step
  And there is no launch form, no left sidebar, no edit tools and no continue or pause of the engine

Scenario V8: the right sidebar shows only the information of the test
  Given the viewer open on scenario L56
  When I look at the right sidebar
  Then it shows the id, the title, the text of the scenario, its steps and whether its test passes
  And it shows nothing else

Scenario V9: play advances through the recorded steps
  Given the viewer open on a recording of 30 steps at its first step
  When I press play
  Then the steps are shown in order, one after the other, up to the last one
  And at the last step the playback stops by itself

Scenario V10: pause holds the step
  Given a playback that is running
  When I press pause
  Then the step shown stays the same for as long as I do not act

Scenario V11: stepping forward and back moves one step at a time
  Given the viewer paused at step 10 of a recording
  When I step forward
  Then step 11 is shown
  When I step back twice
  Then step 9 is shown

Scenario V12: going back shows exactly what was shown before
  Given the viewer that showed step 10 while playing forward
  When I step back from step 11 to step 10
  Then the map, the summary and the series equal those shown the first time at step 10

Scenario V13: the first and the last step are the limits
  Given the viewer at the first step
  Then stepping back is not offered
  Given the viewer at the last step
  Then stepping forward is not offered and play is not offered

Scenario V14: a scenario without a recording still shows its information
  Given a scenario that has no simulation to show, such as a data-screen scenario
  When I choose it
  Then the sidebar shows its information
  And the viewer says that this scenario has no recording
  And no playback control is offered

Scenario V15: a failing test is shown as failed with its reason
  Given a scenario whose test failed in its last run
  When I choose it
  Then the sidebar says failed and gives the reason
  And the steps recorded before the failure can be played

Scenario V16: going back to the list keeps the search
  Given the viewer opened from a list filtered by "swarm"
  When I go back to the list
  Then the list is filtered by "swarm" as before

Scenario V17: running a scenario records the steps the application showed
  Given a scenario that launches a simulation
  When the scenario is run
  Then a recording is made holding one step for each state the application published, in order
  And replaying it shows the same day, summary and map as the application showed at each step

Scenario V18: the recording of the same scenario run twice is the same
  Given a scenario with a fixed seed
  When it is run twice
  Then both recordings hold the same steps
```

Notas para el autor: V14 y V15 dependen de la decisión D3; V17 de D1 y D2. Ninguno enmienda un escenario existente.

## 3. Vocabulario DSL (capa 2)

Fichero nuevo `mal-ui/tests/live/dsl_scenarios.py` (patrón de `dsl_escala.py`); no toca `dsl.py`.

```
given_test_files(w, dirs)                 given_test_run_record(w, passed, failed, not_run)
when_catalogue_is_built(w, record=None)   then_catalogue_has_ids(w, ids)  then_no_duplicates(w)
then_entry_has(w, id, title, text, steps) then_entry_result(w, id, status, reason=None)
given_catalogue(w)                        when_search(w, text)            then_listed(w, ids) / then_nothing_listed(w)
given_scenarios_tab(w)                    when_choose(w, id)              when_back_to_list(w)
then_viewer_is_read_only(w)               then_viewer_shows_step(w, n)    then_sidebar_shows_only_test_info(w, id)
given_recording(w, steps)                 when_play(w)  when_pause(w)  when_step_forward(w)  when_step_back(w)
then_step_is(w, n)  then_playback_stopped_at_end(w)  then_control_offered(w, name, bool)
then_view_equals_first_time(w, step)      then_no_recording_notice(w)
when_run_scenario(w, id)                  then_recording_matches_published_states(w)
```

## 4. Drivers y simulaciones de dependencias (capa 3)

- `[catalog]`: driver Python que llama al extractor real (`mal-ui/tools/scenario_catalogue.py`) sobre ficheros de prueba y
  sobre los tests reales. Sin simulación de dependencias.
- `[replay]` y `[screen]`: driver que lanza Node (JSON por líneas, como `frontend/tools/view_rpc.ts`) sobre el módulo de
  reproducción y sobre la pestaña montada con `linkedom`. Misma estrategia que los `[view]` existentes.
- `[record]`: driver que ejecuta un test con el plugin de grabación (`mal-ui/tests/live/scenario_recorder.py`) y lee el
  fichero grabado. Corre en el contenedor.

### 4.1 Cómo se extrae la información de los tests (propuesta)

Extractor estático por AST (`ast.parse`, sin importar los tests ni ejecutarlos). Por cada `test_<ID>_*`: id del nombre,
título = primera línea del docstring tras `ID:`, texto = el docstring entero, pasos = las líneas que empiezan por
`Given/When/Then/And/But`. Parametrizados: un escenario, los casos se cuentan. **Descripción** (derivada, no escrita en la
capa 1): la primera línea `When` más la primera `Then` en una frase; si falta alguna, la primera línea disponible. Resultado:
`junit.xml` si se da (`--junit`), si no `green.txt` (verde ⇒ `passed`; ausente ⇒ `not run`).

### 4.2 Cómo se ejecuta y se graba (propuesta, ver D1/D2)

Registrar en el backend Rust, cuando la variable `MAL_UI_RECORD=<fichero>` esté puesta, cada payload `sim-update` que
publica (una línea JSON por paso). El plugin pytest `scenario_recorder.py` pone la variable por test y, al terminar,
escribe `recordings/<ID>.json` = `{id, version, frames, result}`. Para no crecer al cuadrado, un frame guarda `history`
solo como longitud y el resto se recompone del último (el `ReplayBackend` lo reconstruye). El visualizador lee la
grabación por un `ReplayBackend` que implementa la interfaz `Backend` existente en modo de solo lectura (las órdenes de
edición, lanzar y continuar responden «not available in the replay»).

## 5. Esqueleto andante

`V1`+`V7`+`V9` con una grabación de ejemplo: el catálogo de dos tests sintéticos, la pestaña lo lista, se elige uno y se
reproduce su grabación de 5 pasos hasta el final. Cruza extractor, modelo de reproducción, pestaña y visualizador.

## 6. Fases

1. Extractor del catálogo (V1–V3).
2. Modelo de reproducción y `ReplayBackend` (V9–V13).
3. Pestaña: búsqueda, lista, visor de solo lectura, barra derecha (V4–V8, V14–V16).
4. Ejecutor y grabador (V17–V18): **espera a las decisiones D1–D2**.
5. Verificación dirigida de los `V` y, al final, pase completo por el coordinador.

## 7. Non-Goals

- Editar escenarios desde la app (el visor es de solo lectura).
- Cambiar el texto de L1–L61 o DA1–DA18 (capa 1 congelada) ni sus tests.
- Sustituir la ejecución de los tests en el contenedor por la de la app instalada (ver D1).
- Grabar los escenarios `DA` con su registro de trabajos de datos como «reproducción» (ver D3).
- Vídeo o GIF de los escenarios.

## 8. Registro de cambios de la especificación

| Fecha | Escenario | Antes | Después | Motivo |
|---|---|---|---|---|
| 2026-12-20 | V1 | «desde L1 hasta L61» | «desde L1 hasta L68» | Tras fusionar el grupo K (L62–L68, rueda/arrastre) el catálogo los lista; ajuste de rango, no de comportamiento. |

Cualquier cambio de capa 1 de L/DA se propondrá aquí como enmienda y esperará al autor.
Propuestas de enmienda a L/DA: **ninguna por ahora**. Cambios aditivos de capa 3 a anotar cuando existan (el plugin de
grabación se carga con `-p`, sin tocar `conftest.py`).

## 9. Decisiones abiertas (las toma el autor)

**D1. Quién ejecuta el escenario y de dónde sale la grabación.**
(a) Grabador fuera de la app (CLI/plugin pytest en el contenedor); la app solo carga grabaciones. Simple y fiel (corre el test
real), pero «ejecutar» no se hace desde la pestaña. (b) La pestaña lanza el grabador como subproceso (como los trabajos de
datos); necesita workspace + contenedor para los `[UI]`, inviable en la app instalada. (c) La app ejecuta en-proceso solo los
pasos Given/When de nivel motor con su Python embebido y graba; fiel solo en los `[host]`.
*El coordinador implementa lo que no depende de la elección (formato de grabación, reproducción, pestaña).*

**D2. Qué se graba del mapa.** (a) Lo que la app publicó (la vista del test; el zoom del visor queda limitado a esa vista).
(b) Siempre el mapa completo (zoom libre en el visor; ficheros mayores).

**D3. Escenarios sin simulación (`DA`, `[view]`).** (a) Solo información, sin reproducción (V14, propuesta). (b) Reproducir el
registro del trabajo de datos como líneas de log paso a paso. (c) Excluirlos de la lista.

**D4. Origen del resultado.** (a) Fichero de la última ejecución (`junit.xml`/`green.txt`), como en V3. (b) Re-ejecutar al abrir.

**D5. Dónde viven catálogo y grabaciones.** (a) Dentro del bundle (estático, versión fija). (b) En la carpeta de datos del
usuario (se regeneran sin recompilar).

**D6. Descripción.** (a) Derivada de When/Then (propuesta). (b) Añadir una línea `Description:` a cada docstring (cambia 79
tests de capa 1/2: sería una enmienda registrada, no se aplica sin aprobación). (c) Tomarla del encabezado de grupo del plan.

## 10. Estado del harness (2026-12-20)

Rojo/verde por escenario (`mal-ui/tests/live/status_scenarios.py`, `green_scenarios.txt`):

- **Verde**: V1, V2, V3 (extractor `mal-ui/tools/scenario_catalogue.py`; 78 entradas reales: L48 no tiene test en el repo), V9–V13
  (`frontend/src/replay.ts`: `Player` y `RecordingBackend`, sin DOM).
- **Verde también**: V4–V8 y V14–V16 (driver `screen` sobre `frontend/tools/screen_rpc.ts`, linkedom). V17–V18 son verdes
  **solo en el contenedor** (driver `RecordDriver`; en el host siguen rojos por «empty SUT»). Pasada dirigida de Docker
  (2026-12-20): `run-scenarios-parallel.sh -n 2 -k "test_V17_ or test_V18_"` → 2 passed (31 s y 55 s).
- **Decisiones del autor (2026-12-20)**: D1 = (a) con lanzamiento desde la app (la app arranca el grabador como subproceso:
  comandos `scenario_run*` de `src-tauri/src/scenario_jobs.rs`, disponible solo con workspace válido; los `[UI]` además
  necesitan el contenedor); D2 = mapa completo; D3 = solo información; D4 = último informe salvo que se lance (el resultado
  nuevo reemplaza al del informe: `mal-ui/scenarios/report.json` en el repo, `<datos de la app>/scenarios` en la app);
  D5 = catálogo, informe y grabaciones versionados en `mal-ui/scenarios/` y copiados a `dist/scenarios` por la build;
  D6 = descripción derivada.
- V17/V18 usan L56 (fijado en `test_09`); su test interno falla por `ScaleDriverPending` y no importa: V17 solo comprueba los
  fotogramas. `mal-ui/scenarios/recordings/` está vacío: las grabaciones se generan con
  `python mal-ui/tools/record_scenarios.py --ids <ID>` (en el contenedor para los `[UI]`) y se versionan.
- Capa 3 aditiva: `drivers_scenarios.py`, `real_scenarios.py`, `frontend/tools/replay_rpc.ts`. `red_check_scenarios.py` queda
  como foto del arnés rojo inicial (hoy informa 8 «inesperados»: es lo esperado); el control vigente es `status_scenarios.py`.
- Los marcadores `catalog/replay/screen/record` no se registran (`--strict-markers` en `pyproject.toml`): se usa un decorador
  `@level(...)`. Registrarlos exige editar un fichero compartido: pendiente de OK.
- Nombre: la clase de reproducción es `RecordingBackend` (en `backend.ts` ya existía un `ReplayBackend` distinto; los
  nombres de 4.2 se leen con ese cambio).
- `ui.ts` gana `mount(..., { readOnly })` (aditivo). Solo verificado con DOM simulado, no en navegador ni en Docker.
- La pestaña lee `scenarios/catalogue.json` y `scenarios/recordings/<id>.json` (`FetchScenarioSource`); generarlos y
  empaquetarlos depende de D1/D5.

### 10.1 Grabaciones, informe y cómo regenerarlos (grupo AR, 2026-12-20)

**Estado.** `catalogue.json` tiene 85 entradas (L1–L68 sin L48, que no tiene test, y DA1–DA18; los `V` no entran). `report.json`
sale de la pasada de grabación de ese día (62 ids con resultado medido en el contenedor: 40 `passed` y 22 `failed`); los ids
sin entrada (L17, L19, L20, L21, L27 `[view]`) toman su resultado de `green.txt` (D4) y L48 no existe. Los `DA` no se
ejecutan al grabar (D3): figuran «not run», sin resultado conocido. No se inventó ningún resultado.
Fallos medidos (informe, no grabación): L13, L18, L22, L24, L33, L37, L40, L41, L42, L43, L46, L53, L54, L57–L61, L64, L66–L68. Quedan
en el informe tal cual; varios son selenium `NoSuchElement` de los grupos de zoom/rueda (L57–L68) y de L18/L22. Estudiarlos no
corresponde a este paso.

**Qué se graba.** Son grabables los `L` `[UI]`/`[host]` que publican `sim-update` desde la app: 59 de los 62 ejecutados. No
producen fotogramas y no se graban: L1 (compara motores sin la app), L5 (opciones inválidas, no lanza nada) y L47 (constantes del
motor). Los `[view]` (L17, L19, L20, L21, L27) y los `DA` son solo información (D3).

**Tamaño (decisión pendiente del autor).** Las 59 grabaciones pesan 181 MB (30 MB comprimidas con gzip); con D2 (mapa completo
en cada fotograma, ~3400 celdas) la mediana ronda 2 MB y L34 sola 23 MB (147 fotogramas). Es mucho para el repositorio y para
`dist/scenarios` (la build las empotra en el binario). Por eso **solo se versiona L3** (0,3 MB, como ejemplo y para el test
real) y el resto está fuera del repo, en `~/.cache/malariasentinel-ui/AR-scenario-recordings/`. Opciones: git-lfs; menos
fotogramas (tope, o uno de cada N días); mapa en columnas en lugar de una lista de objetos por celda; o grabar solo un
conjunto elegido. Cualquiera cambia el formato o la política de D2/D5 y es del autor.

**Regenerar** (el catálogo se regenera sin contenedor; las grabaciones lo necesitan):

1. `mal-ui/docker/run.sh /work/mal-ui/docker/build-app.sh` (app construida; la caché del contenedor es por directorio).
2. Grabar por lotes, un contenedor por lote, cada uno con su `--out` (así no compiten por `report.json`), con los datos
   de la caché del host (sin `MAL_UI_DATA_HOST` el motor no encuentra `accra-coastal-test` y L1, L4 y L45 fallan):
   `MAL_UI_DATA_HOST=$HOME/.cache/malariasentinel/data mal-ui/docker/run.sh /work/mal-ui/docker/record-scenarios.sh --ids L5,L6,… --out /work/mal-ui/.rec/g0`
   (`record-scenarios.sh` es `run-scenarios.sh` más `tools/record_scenarios.py`; ~25 s por escenario, L34 ~220 s, L30 ~110 s).
3. Fundir los lotes y regenerar el catálogo: `python3 mal-ui/tools/record_scenarios.py --merge mal-ui/.rec/g0 mal-ui/.rec/g1 …`
   (copia las grabaciones, funde los informes —el último gana— y reescribe `catalogue.json`). Solo catálogo:
   `python3 mal-ui/tools/record_scenarios.py --no-run`.
4. Versionar `catalogue.json`, `report.json` y las grabaciones elegidas; borrar `mal-ui/.rec`.
5. Build: `npm run build` en `mal-ui/frontend` copia `mal-ui/scenarios/` a `dist/scenarios` (`tools/build.ts`) y
   `src-tauri/tauri.conf.json` (`frontendDist: ../frontend/dist`) lo empotra en el binario al compilar (`build-app.sh app`):
   no hay recursos aparte ni `.app` (`bundle.active` es `false`). Verificado: el binario contiene `/scenarios/recordings/<id>.json`.

**Verificado.** `frontend/src/scenarios-real.test.ts` (no es un `V`): cada grabación real de la carpeta se analiza y la
pestaña abre una y llega al último fotograma (probado con L3, L12, L14, L34 y L62; en el repo solo queda L3, y sin grabaciones el
test se omite). En Docker, `run-scenarios-parallel.sh -n 2 -k "V4…V8 or V17 or V18"`: 7 passed (80 s).
