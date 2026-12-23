# Pestaña «Scenarios»: cargar los escenarios ABM en la app, ejecutarlos y reproducirlos paso a paso

Plan EGM + ATDD. **Estado: en implementación.** La capa 1 (escenarios `V1`–`V23`, sección 2) queda como la enmienda de la
sección 8 la deja, aprobada por el autor el 2026-12-21; desde ahora solo cambia por enmiendas registradas en esa sección. Los
escenarios usan el prefijo `V` (viewer) para no chocar con los `L` de `abm-en-directo.md` ni con los `DA` de `mal-ui-datos.md`.

## 1. Contexto y objetivos

La app tiene dos cosas que no deben mezclarse:

- **Tests**: los pytest de `mal-ui/tests/live/test_*.py` (`L1`–`L68`, `DA1`–`DA18`, y los propios `V`). Comprueban que la app
  funciona. Se ejecutan con los runners de pytest (`mal-ui/docker/run-tests.sh`). **Nunca se listan en la app.**
- **Escenarios ABM**: 31 casos de comportamiento del motor, en `mal-core/src/mal_core/abm/tests/scenarios/`: `E00`–`E22` sin
  `E12` ni `E17`, `E24`–`E28`, `E-DF`, `E40`–`E42` (`E12`, `E17` y `E23` están retirados). Cada uno tiene un JSON con su mundo sintético y una entrada en `catalog.yaml` con título,
  propósito, montaje, qué implica, qué se espera y qué cierra. **Son lo que la pestaña lista, ejecuta y reproduce.**

Ver `mal-ui/docs/tests-vs-scenarios.md`.

La pestaña «Scenarios» de la app tiene que:

1. **Buscar** arriba: filtra por id, título y descripción.
2. **Listar** debajo, como entradas de blog: título, descripción, id y resultado de la última ejecución.
3. **Abrir** un escenario en el mismo visor del ABM en directo (mapa, resumen, series, zoom), **de solo lectura**: sin
   formulario de lanzamiento, sin barra lateral izquierda, sin herramientas de edición, sin continuar/pausar el motor. La
   barra lateral derecha trae solo la información del escenario, su resultado y, si falla, el check que falló.
4. **Reproducir** la última ejecución grabada: play/pausa, paso atrás y paso adelante.
5. **Ejecutar** con «Run scenario»: la app lanza la ejecución real del escenario en el harness como subproceso; un listener
   graba lo que el motor publica cada día; el visor reproduce esa grabación. La pestaña nunca controla el motor por dentro (eso
   es el ABM en directo).

### Hechos del repositorio que condicionan el diseño (leídos)

- `catalog.yaml` tiene 31 claves de primer nivel. Cada entrada trae `title`, `purpose`, `setup`, `implies`, `expected`,
  `closes`, `today`, y además `verified_now`, `executable_today` y `gif`. Cada JSON trae `id`, `mode`, `seed`, `days`, `agents`,
  `aquatic`, `humans`, `overrides` y `expectations` (la lista de comprobaciones del escenario, a veces vacía).
- Los tests asociados a escenarios están en `mal-core/src/mal_core/abm/tests/`: `test_scenarios.py`, `test_bite_scenarios.py`,
  `test_pool_scenarios.py`. Se asocian por id (sección 4.1). No son entradas de la pestaña; son comprobaciones dentro de una.
- El visualizador es `mount(doc, root, backend)` de `frontend/src/ui.ts`, que depende solo de la interfaz `Backend`
  (`backend.ts`). `MockBackend` ya la implementa. Un backend de reproducción (`RecordingBackend`, en `replay.ts`; el nombre
  `ReplayBackend` ya lo usa `backend.ts`) reutiliza el visualizador entero.
- Cada `sim-update` lleva el `history` completo: guardarlo en cada fotograma crece al cuadrado con los días (ver 4.2).
- En el árbol de trabajo de esta worktree, sin confirmar: `harness.py` ya acepta `listener=` (se da al primer run del motor:
  primera variante, primera semilla) y `recording.py` es nuevo (`RecordingListener`); los lectores `read_summary` y
  `read_cell_layers` del motor están en curso (`mal_abm_state.h`, `pybind_module.cpp`).

## 2. Escenarios de aceptación (capa 1)

Vocabulario de esta sección: **fotograma** (`frame`) = el estado que el motor publica al terminar un día, en la forma del
`SimUpdate` que recibe el visor; **grabación** = la secuencia ordenada de fotogramas de una ejecución, con su mapa; **check**
= una comprobación del escenario (una expectativa de su JSON o un test asociado por id); **resultado** = `passed`, `failed` o
`not run`, de la última ejecución.

Niveles: `[catalog]` extracción del catálogo (Python, sin app); `[replay]` el modelo de reproducción (TypeScript puro);
`[screen]` la pestaña (frontend con DOM simulado); `[run]` ejecutar y grabar el escenario en el harness (necesita el workspace
y el motor compilado); `[app]` el camino de «Run scenario» desde la app.
Sin azar propio: toda ejecución usa la semilla fija del escenario; se afirman propiedades, no valores aleatorios.

```gherkin
Scenario V1: the catalogue holds the 29 ABM scenarios
  Given the scenario catalogue, built from the 29 ABM scenarios and their checks
  When the catalogue is built
  Then it holds one entry for each of the 29 scenario ids: E00, E01A, E01B, E02 to E22 without E08, E10, E12 and E17, E24 to E28, E-DF and E40 to E42
  And the retired ids E08, E10, E12, E17 and E23 are not entries of the catalogue
  And no id appears twice
  And the entries are the scenario ids, never the names of the checks

Scenario V2: each entry carries what the scenario says about itself
  Given the catalogue
  When I open the entry of E07
  Then it shows the id "E07", its title, its description, its setup, implies, expected, closes and today
  And each of those texts is exactly the text written for the scenario
  And the internal status flags and the animation are not shown
  And the implementation status is not shown as a field: it only decides how an entry is drawn (V24)

Scenario V3: each entry shows the result of its last run
  Given a record of the last runs in which E07 passed, E09 failed and E13 has never run
  When the catalogue is shown with that record
  Then the entry of E07 says passed, the entry of E09 says failed, and the entry of E13 says not run
  And a catalogue shown without any record says not run for every entry

Scenario V4: the search filters by id, title and description
  Given the catalogue
  When I type "swarm" in the search
  Then only the scenarios whose id, title or description contain "swarm" are listed, whatever the letter case
  And typing an exact id such as "E05" lists that scenario and no other
  And with several words every word must appear

Scenario V5: a search that matches nothing says so
  Given the catalogue
  When I type a text that no scenario contains
  Then no entry is listed
  And the page says that no scenario matches

Scenario V6: the list reads like a blog
  Given the Scenarios tab with no search typed
  When I look at the list
  Then each entry shows its title, its description, its id and its result
  And the list holds no control of the simulation

Scenario V7: choosing a scenario opens the viewer at its first frame, read only
  Given the list of scenarios
  When I choose a scenario that has a recorded run
  Then the viewer shows the same map, summary and series that the live simulation shows
  And it shows the first frame of the recording
  And there is no launch form, no left sidebar, no edit tools, no continue or pause of the simulation, no precise zoom and no zoom buttons
  And the only zoom is the wheel and the drag

Scenario V8: the right sidebar shows the information of the scenario and its result
  Given the viewer open on E07
  When I look at the right sidebar
  Then it shows the id, title, description, setup, implies, expected, today, closes, paper references, starting counts and declared checks of E07
  And it shows the result of its last run, and the failed checks when there are any, as in V15
  And the Run scenario control is in the viewer column, not in the sidebar

Scenario V9: play advances through the recorded frames
  Given the viewer open on a recording of 30 frames at its first frame
  When I press play
  Then the frames are shown in order, one after the other, up to the last one
  And at the last frame the playback stops by itself

Scenario V10: pause holds the frame
  Given a playback that is running
  When I press pause
  Then the frame shown stays the same for as long as I do not act

Scenario V11: stepping forward and back moves one frame at a time
  Given the viewer paused at frame 10 of a recording
  When I step forward
  Then frame 11 is shown
  When I step back twice
  Then frame 9 is shown

Scenario V12: going back shows exactly what was shown before
  Given the viewer that showed frame 10 while playing forward
  When I step back from frame 11 to frame 10
  Then the map, the summary and the series equal those shown the first time at frame 10

Scenario V13: the first and the last frame are the limits
  Given the viewer at the first frame
  Then stepping back is not offered
  Given the viewer at the last frame
  Then stepping forward is not offered and play is not offered

Scenario V14: an implemented scenario that has not run yet shows its information and no playback
  Given an implemented scenario that has no recorded run yet
  When I choose it
  Then the sidebar shows its information and the result not run
  And the viewer says This scenario has no recording yet and Press Run scenario to run it
  And no playback control is offered
  And a scenario that is not implemented is not chosen at all: see V24

Scenario V15: a failed scenario shows the exact check that failed
  Given a scenario whose last run has a failed check
  When I choose it
  Then the sidebar says failed
  And for each failed check it shows the check name, its assertion, the observed value and the expected value
  And the frames recorded before the end of the run can be played

Scenario V16: going back to the list keeps the search
  Given the viewer opened from a list filtered by "swarm"
  When I go back to the list
  Then the list is filtered by "swarm" as before

Scenario V17: running a scenario records the frames of the simulation
  Given a scenario with a fixed seed
  When I press Run scenario
  Then the recording holds one frame for each simulated day, in order
  And each frame holds the same information as a frame of the live simulation
  And replaying it shows, at each frame, the same day, summary and map that the live simulation shows for that day

Scenario V18: the recording of the same scenario run twice is the same
  Given a scenario with a fixed seed
  When it is run twice
  Then both recordings hold the same frames, in the same order
  And the summary and the map are the same at each frame

Scenario V19: the tests are never listed
  Given the project's acceptance tests and the checks of the scenarios
  When the catalogue is built and the tab is shown with every scenario
  Then no entry, search result or sidebar shows the name of an acceptance test
  And the checks of the scenarios appear only inside an entry, never as an entry

Scenario V20: a new run replaces the latest result
  Given E07 whose last run passed and whose recording is shown
  When I press Run scenario on E07 and the new run fails
  Then the result and the recording of E07 are the ones of the new run
  And the previous result and recording are no longer kept
  And the results of the other scenarios do not change

Scenario V21: only one run at a time
  Given a run of E07 in progress
  When I look at the list
  Then the progress of E07 is shown in its entry
  And the list holds no Run scenario control
  When I open E07
  Then its progress is shown and the Run scenario control of the viewer is disabled, whatever scenario it shows
  And when the run ends the Run scenario control is enabled again

Scenario V22: a run that ends with an error still gives a result
  Given a scenario whose run stops with an error on day 3, before the end of its checks
  When the run ends
  Then the result says failed and gives the error message
  And the frames recorded before the error can be played as in V15
  And when no frame was recorded the viewer says that the run recorded no frames

Scenario V23: running needs the development workspace
  Given the application opened without a development workspace
  When I look at the Run scenario control
  Then the control is shown but disabled
  And the page says that running a scenario needs the development workspace
  And the recordings already stored can still be played


Scenario V24: a scenario that is not implemented is greyed and cannot be opened or run
  Given the catalogue, in which E04 is marked as not implemented and says what is missing
  When I look at the list
  Then the entry of E04 is greyed, its title is plain text and it shows the badge Not implemented
  And the entry of E04 has no open control, and a click on it opens nothing
  And the entry of E04 is listed and found by the search like any other scenario
  And no Run scenario control is offered for E04
  And a run of E04 asked for in any other way is refused, and nothing starts
```

```gherkin
Scenario M1: a scenario with targets reports a mismatch instead of passing or failing
  Given E24, whose target is the days with water per pool of Minakawa et al. 2005 (61.8, standard error 10.5)
  When I run the scenario
  Then its result is "reported", never "passed" or "failed"
  And the card shows the simulated mean over ten seeds, the signed difference and the paper's value with its source
  And the percentage difference is shown only when the paper's value is at least 5 percent of the scale of the quantity
  And the pass or fail text is not shown

Scenario M2: a value inside the paper's interval
  Given E13, whose target is the share of inseminated females at 06:00 with the interval of the paper
  When the simulated mean lies inside that interval
  Then the card says inside, with a distance of 0
  And when it lies outside, the card shows the signed distance to the nearest bound

Scenario M3: a target with no unit or no source is rejected
  Given a scenario that declares a target without unit, source or the way the paper states the value
  When the catalogue is built
  Then the build fails naming the scenario and the missing field

Scenario M4: the same seeds give the same mismatch
  Given the ten consecutive seeds declared by the target
  When the scenario runs twice
  Then the mean, the signed difference and the values of the ten seeds are identical
  And two different seeds give different layouts of the breeding pools and different values

Scenario M5: the first seed is the one shown
  Given a scenario with targets run over ten seeds
  When the run ends
  Then the animation and the recording are those of the first declared seed, as in every other scenario
  And the metrics of the ten seeds are shown after it
```

Notas para el autor: el paso de la reproducción se llama `frame` en el Gherkin (es un día de la simulación). V14 y V15 dependen de la
sección 9 (no hay grabación hasta la primera ejecución). V17 y V18 dependen de que la ejecución grabe cada día y de que la grabación
reproduzca el mismo estado. V20 depende de D4 (último resultado). V23 depende de D1 (la app ejecuta, con workspace).

## 3. Vocabulario DSL (capa 2)

Fichero `mal-ui/tests/live/dsl_scenarios.py` (patrón de `dsl_escala.py`); no toca `dsl.py`.

```
given_catalogue_sources(w)                 when_catalogue_is_built(w, runs=None)
then_catalogue_has_ids(w, ids)             then_no_duplicates(w)
then_entry_has(w, id, fields)              then_entry_result(w, id, status)
then_no_test_listed(w)                     given_catalogue(w)
when_search(w, text)                       then_listed(w, ids)   then_nothing_listed(w)
given_scenarios_tab(w)                     when_choose(w, id)    when_back_to_list(w)
then_viewer_is_read_only(w)                then_viewer_shows_frame(w, n)
then_sidebar_shows_only_scenario_info(w, id)
then_failed_check_shown(w, id, name, assertion, observed, expected)
given_recording(w, frames)                 when_play(w)   when_pause(w)
when_step_forward(w)                       when_step_back(w)
then_frame_is(w, n)                        then_playback_stopped_at_end(w)
then_control_offered(w, name, bool)        then_view_equals_first_time(w, n)
then_no_playback_offered(w)                then_not_run_notice(w)
when_run_scenario(w, id)                   when_run_scenario_again(w, id)
then_run_in_progress(w, id)                then_run_controls_disabled(w)
then_result_replaced(w, id)                then_recording_matches_published_frames(w)
then_recording_same_twice(w, id)           then_run_error_shown(w, id, message)
then_run_needs_workspace(w)
```

## 4. Drivers y simulaciones de dependencias (capa 3)

- `[catalog]`: driver Python que llama al extractor real (`mal-ui/tools/abm_scenarios_catalogue.py`) sobre ficheros de
  prueba y sobre los reales. Sin simulación de dependencias. Cubre V1–V3 y V19.
- `[replay]`: driver Node (JSON por líneas, como `frontend/tools/view_rpc.ts`) sobre el modelo de reproducción
  (`frontend/src/replay.ts`). Cubre V9–V13.
- `[screen]`: driver Node sobre la pestaña montada con `linkedom` (`frontend/tools/screen_rpc.ts`). Cubre V4–V8, V14–V16 y V23.
- `[run]`: driver que ejecuta `mal-ui/tools/run_scenario.py --id <ID> --out DIR` contra el harness real y lee `DIR`. Necesita
  el workspace y el motor compilado (en macOS, con la biblioteca de `mal-ui/README.md`). Cubre V17, V18 y V22.
- `[app]`: driver que lanza el comando «Run scenario» de `src-tauri/src/scenario_jobs.rs` con `sim_host` (headless, macOS) o
  con la ventana en el contenedor. Cubre V20, V21 y V23.

### 4.1 Cómo se construye el catálogo (propuesta)

Lo escribe `mal-ui/tools/abm_scenarios_catalogue.py`, que se ejecuta con `python mal-ui/tools/abm_scenarios_catalogue.py` y
escribe `mal-ui/scenarios/catalogue.json` (versión 2, versionado en git).

- **Entradas**: una por clave de `catalog.yaml` (31). Campos: `id`, `title`, `description` (= `purpose`, ver D6), `setup`,
  `implies`, `expected`, `closes`, `today`.
- **Datos del JSON** (sin ejecutar nada): `mode`, `seed`, `days`, contadores sembrados (agentes, humanos, acuáticos, ganado),
  `variant` (las variantes del escenario, si las tiene), `paper_refs` (si el escenario los declara) y `checks`.
- **Checks**: las `expectations` del JSON, más los tests asociados por id. Un test está asociado a `E05` si su nombre o la primera
  línea de su docstring contiene `E05` como palabra completa. Se lee por AST (`ast.parse`); no se importa ni se ejecuta.
  Solo se leen los tres ficheros de `mal-core/src/mal_core/abm/tests/`; los tests de `mal-ui/tests/live` no entran.
- **Resultado**: el catálogo no guarda resultados. El resultado sale de la última ejecución de cada escenario (4.2).

### 4.2 Cómo se ejecuta y se graba (propuesta)

- **`mal-ui/tools/run_scenario.py --id E05 --out DIR`** ejecuta el escenario en el harness con `run_scenario(..., listener=...)`.
  El listener se da al primer run del motor (primera variante, primera semilla), igual que en `harness.py`. Si el AOI sintético
  `accra-synth-10x10` no existe, lo genera en la caché de la app (nunca en `data/`). Escribe en `DIR`:
  - `<id>.recording.json`: `{version, id, days_total, cell_m, map, frames}`. El `history` no se repite en cada fotograma: se
    guarda una vez (la serie diaria solo crece) y el visor recompone en cada fotograma el prefijo que le corresponde. Así el
    fotograma que ve el visor es el mismo que publicaría la app.
  - `result.json`: `{id, status, checks, error}`. `status` es `passed`, `failed` o `not run`. Cada check trae `name`,
    `status`; los fallidos traen además `assertion`, `observed`, `expected` y `message`.
- **`RecordingListener`** (`recording.py`): `on_start`, `on_day`, `on_failure`, `on_end`. Por cada día construye un fotograma
  con la forma de `backend.rs`: `state`, `day`, `days_total`, `summary`, `history`, `map`, `layers`. El resumen y las capas
  salen de dos lectores nuevos del módulo Python del motor, `read_summary` y `read_cell_layers`, que reflejan los de la C ABI.
  El listener no rompe el run: sus excepciones se capturan.
- **La app** (`src-tauri/src/scenario_jobs.rs`) lanza `run_scenario.py` como subproceso, igual que los trabajos de datos. Emite
  eventos `scenario-run` (id, estado, día, días totales) y, al terminar, copia la grabación y el resultado a la carpeta de datos
  de la app, `<datos de la app>/scenarios/<id>/`, reemplazando la anterior (D4). La pestaña lee `catalogue.json` (empaquetado) y,
  por cada escenario, `result.json` y la grabación de esa carpeta. Sin workspace el lanzamiento no está disponible (V23).
- **Reproducción**: `RecordingBackend` implementa `Backend` en solo lectura; las órdenes de edición, lanzar y continuar responden
  «not available in the replay». `mount(..., { readOnly })` ya existe en `ui.ts`.

## 5. Esqueleto andante

`V1` + `V7` + `V9` con un catálogo de dos entradas (`E00` y `E05`, tomadas de `catalog.yaml`) y una grabación de cinco
fotogramas producida por un listener de prueba (sin motor). La pestaña lista las dos, se elige una, y se reproduce su grabación
hasta el último fotograma. Cruza el extractor, el modelo de reproducción, la pestaña y el visor.

## 6. Fases

1. Extractor del catálogo (`V1`–`V3`, `V19`): `abm_scenarios_catalogue.py` y `catalogue.json` versión 2.
2. Modelo de reproducción y `RecordingBackend` (`V9`–`V13`).
3. Pestaña: búsqueda, lista, visor de solo lectura, barra derecha (`V4`–`V8`, `V14`–`V16`, `V23` en lo visual).
4. Ejecutor y grabador (`V17`, `V18`, `V20`–`V22`): `recording.py`, listener en `harness.py`, lectores `read_summary` y
   `read_cell_layers`, `run_scenario.py`, `scenario_jobs.rs`, AOI sintético.
5. Verificación dirigida de los `V` y, al final, pase completo por el coordinador.

## 7. Non-Goals

- Editar escenarios desde la app (el visor es de solo lectura).
- Mostrar en la pestaña ningún test de `mal-ui/tests/live`, ni como entrada ni como resultado.
- Versionar grabaciones o resultados: no se committean (`mal-ui/scenarios/recordings/*` está fuera de git).
- Cambiar el texto de `catalog.yaml` o de los JSON de los escenarios para que la pestaña lo muestre mejor.
- Reproducir los `DA` o cualquier trabajo de datos: no están en el catálogo.
- Vídeo o GIF de los escenarios (el `gif` de `catalog.yaml` no se muestra).
- Sustituir la ejecución de los tests en el contenedor por la de la app instalada.

## 8. Registro de cambios de la especificación

| Fecha | Escenario | Antes | Después | Motivo |
|---|---|---|---|---|
| 2026-12-20 | V1 | «desde L1 hasta L61» | «desde L1 hasta L68» | Tras fusionar el grupo K (L62–L68, rueda/arrastre) el catálogo los lista; ajuste de rango, no de comportamiento. |
| 2026-12-21 | V1, V2, V3, V4, V6, V7, V8, V14, V15, V17, V18 cambian; V19, V20, V21, V22, V23 se añaden; V5, V9–V13 y V16 sin cambio | La pestaña listaba y reproducía los tests de aceptación (`L`, `DA`, `V`) con sus pasos y su docstring, con grabaciones precalculadas y resultado de `junit.xml` o `green.txt`. | La pestaña lista, busca, ejecuta y reproduce los 32 escenarios ABM (`E00`–`E22`, `E24`–`E28`, `E-DF`, `E40`–`E42`) desde `catalog.yaml`, los JSON y los tres ficheros de tests de `mal-core` (como checks). Cada escenario se ejecuta en vivo con «Run scenario»; el resultado es el de la última ejecución, y el check que falla se muestra con su nombre, aserción, valor observado y valor esperado. Los tests de `mal-ui/tests/live` no se listan nunca. | «approved by the author 2026-12-21, in these words: the tests are one thing and the scenarios another; the tab loads the 32 ABM scenarios» |
| 2026-12-21 | V8, V14, V21, V23 | V8: la barra debía mostrar el control Run scenario y nada más (sin «today»); V14: el texto decía «offers Run scenario» y no citaba los textos del visor; V21: el texto pedía que estuvieran deshabilitados los controles Run de todos los escenarios de la lista; V23: el texto pedía el control deshabilitado y la página lo ocultaba sin workspace. | V8: el control Run scenario está en la columna del visor, no en la barra; la barra muestra id, título, descripción, preparación, lo que implica, lo esperado, lo que hace hoy el sistema («today», después de «Expected»), lo que cierra, referencias de papers, recuentos sembrados, checks declarados, el resultado y los checks fallidos (se quita «and nothing else»). V14: la barra muestra su información y el resultado «not run»; el visor dice «This scenario has no recording yet» y «Press Run scenario to run it»; no se ofrece control de reproducción. V21: con una ejecución en curso se muestra su progreso en la entrada de la lista, la lista no tiene ningún control Run y el control Run del visor queda deshabilitado (cualquiera que sea el escenario que muestre); al terminar vuelve a estar activo. V23: sin espacio de trabajo el control Run se muestra deshabilitado (no oculto) y la página dice que ejecutar un escenario necesita el espacio de trabajo; las grabaciones guardadas se siguen reproduciendo. | «approved by the author 2026-12-21: adjust the plan text to the page; show today» |
| 2026-12-22 | V1 (escenarios ABM E01 → E01A, E01B) | V1: «the 32 ABM scenarios», con E00–E22 (E01 incluido), E24–E28, E-DF y E40–E42. | V1: «the 33 ABM scenarios», con E00, E01A, E01B, E02–E22, E24–E28, E-DF y E40–E42. E01A: la persona a 200 m no es encontrada (ninguna picadura humana en diez días, hembra viva el día 10). E01B: la persona a 200 m es encontrada por un vuelo aleatorio (al menos una picadura humana en diez días, en su posición). | E01 pedía «0 comidas» a 200 m, lo que no es una afirmación del modelo: sin señal la hembra vuela un paseo aleatorio y puede encontrar a la persona según la semilla. Se sustituye por dos gates, cada uno con su semilla fijada (E01A 20261102, E01B 20261118), que cubren los dos resultados posibles. Si una semilla deja de dar su resultado, no se cambia a mano: se ejecuta `mal-core/src/mal_core/abm/tests/scenarios/repin_seeds.py` (escaneo de semillas, tabla de resultados y semilla más baja por resultado). «aceptado por el autor 2026-12-22» |
| 2026-12-22 | V1 (retirados E12 y E17) | V1: «the 33 ABM scenarios», con E00, E01A, E01B, E02 a E22, E24 a E28, E-DF y E40 a E42. | V1: «the 31 ABM scenarios», con E00, E01A, E01B, E02 a E22 sin E12 ni E17, E24 a E28, E-DF y E40 a E42; E12, E17 y E23 no son entradas del catálogo. | Decisión del autor (2026-12-22): E12 y E17 se eliminan del catálogo, con sus JSON, sus tests y sus referencias; sus ids quedan retirados como E23. |
| 2026-12-22 | V2 (E05 → E07; `implemented`) | V2: «When I open the entry of E05»; «the fields verified_now, executable_today and gif are not shown». | V2: «When I open the entry of E07»; y «the field implemented is not shown as a field: it only decides how an entry is drawn (V24)». | E05 no está implementado (V24) y no se puede abrir; el campo `implemented` del catálogo decide el dibujo de la entrada, no es un campo que se muestre. |
| 2026-12-22 | V3 (E05, E06 → E07, E08, E09) | «a record of the last runs in which E05 passed, E06 failed and E07 has never run»; «the entry of E05 says passed, the entry of E06 says failed, and the entry of E07 says not run». | «E07 passed, E08 failed and E09 has never run»; «the entry of E07 says passed, the entry of E08 says failed, and the entry of E09 says not run». | E05 y E06 no están implementados y no tienen ejecución que registrar (V24). |
| 2026-12-22 | V8 (E05 → E07) | «Given the viewer open on E05» y «the ... of E05». | «Given the viewer open on E07» y «the ... of E07». | E05 no está implementado: no se abre (V24). |
| 2026-12-22 | V14 (solo escenarios implementados) | «Given a scenario that has no recorded run yet». | «Given an implemented scenario that has no recorded run yet»; y «a scenario that is not implemented is not chosen at all: see V24». | Un escenario no implementado no tiene grabación ni se puede elegir; su caso es V24. |
| 2026-12-22 | V20 (E05 → E07) | «Given E05 whose last run passed …», «When I press Run scenario on E05 …», «Then the result and the recording of E05 …». | Los mismos pasos con E07. | E05 no se ejecuta (V24); E07 es el escenario implementado que ejercita la misma regla. |
| 2026-12-22 | V21 (E05 → E07) | «Given a run of E05 in progress» y los pasos sobre E05. | Los mismos pasos con E07. | E05 no se ejecuta (V24). |
| 2026-12-22 | V24 (nuevo) | — | «Scenario V24: a scenario that is not implemented is greyed and cannot be opened or run»: E04 gris, con el título como texto plano y la insignia «Not implemented»; sin control de apertura ni de ejecución; listado y buscable; una ejecución pedida de otra forma se rechaza. | Decisión del autor (2026-12-22): E04, E05, E06, E11 y E16 siguen en el catálogo, pero la pestaña los muestra en gris y no clicables. E14, E15, E25, E08, E10, E00, E13 y E24 no cambian. |
| 2026-12-22 | V1 (retirados E08 y E10) | V1: «the 31 ABM scenarios», con E00, E01A, E01B, E02 a E22 sin E12 ni E17, E24 a E28, E-DF y E40 a E42; E12, E17 y E23 no son entradas del catálogo. | V1: «the 29 ABM scenarios», con E00, E01A, E01B, E02 a E22 sin E08, E10, E12 ni E17, E24 a E28, E-DF y E40 a E42; E08, E10, E12, E17 y E23 no son entradas del catálogo. | Decisión del autor (2026-12-22): E08 y E10 se retiran del catálogo (sus ids quedan retirados como E12 y E17). E08 (identidad de las personas) queda cubierta por `test_human_state.cpp`; las aserciones de E10 (paso de los overrides al motor) pasan a un test de interfaz, no de escenario. |
| 2026-12-22 | V3 (E08 → E09; E09 → E13) | «E07 passed, E08 failed and E09 has never run»; «the entry of E07 says passed, the entry of E08 says failed, and the entry of E09 says not run». | «E07 passed, E09 failed and E13 has never run»; «the entry of E07 says passed, the entry of E09 says failed, and the entry of E13 says not run». | E08 queda retirado (ver V1); el ejemplo usa escenarios implementados y que existen en el catálogo. |
| 2026-12-22 | M1, M2, M3, M4, M5 (nuevos) | — | M1: un escenario con objetivos (E13, E24, E41) da un resultado «reported» con la diferencia con el valor del paper, en lugar de «passed» o «failed». M2: el valor dentro del intervalo del paper. M3: un objetivo sin unidad, fuente o forma de declarar el valor del paper se rechaza al generar el catálogo. M4: las mismas semillas dan el mismo resultado. M5: la animación es la de la primera semilla y las métricas de las diez se muestran después. | Decisión del autor (2026-12-22): los escenarios basados en papers dejan de ser pass/fail e informan del desajuste con un valor medido en el paper; todo lo mostrado (valor, rango, definición) sale directamente del paper, sin bandas ni tolerancias del equipo, con diez semillas consecutivas declaradas. |
| 2026-12-23 | V1, V2, V7, V8, V17, V19, M3 (y las notas para el autor) | Redacción con nombres de implementación: V1 «the sources: catalog.yaml, the 29 scenario specifications and the three scenario test files», «the names of the test functions»; V2 «exactly the text written in catalog.yaml», «the fields verified_now, executable_today and gif», «the field implemented»; V7 «no continue or pause of the engine»; V8 «seeded counts»; V17 «the frames the engine published», «one frame for each day the engine published», «the shape of the update the viewer receives»; V19 «the test files of mal-ui/tests/live and the three scenario test files», «a test name or a test file of mal-ui/tests/live»; M3 «the catalogue is generated», «the generation fails»; notas: «es un día del motor», «listener». | V1 «the scenario catalogue, built from the 29 ABM scenarios and their checks»; «the names of the checks»; V2 «exactly the text written for the scenario», «the internal status flags and the animation», «the implementation status»; V7 «no continue or pause of the simulation»; V8 «starting counts»; V17 «the frames of the simulation», «one frame for each simulated day», «the same information as a frame of the live simulation»; V19 «the project's acceptance tests and the checks of the scenarios», «the name of an acceptance test»; M3 «the catalogue is built», «the build fails»; notas: «es un día de la simulación», «que la ejecución grabe cada día». | Limpieza de nombres de implementación (fichero, función, test, motor, formato, listener) en la capa 1, según la regla EGM+ATDD: la capa 1 describe comportamiento observable desde fuera. Solo cambia la redacción: no cambia ninguna aserción ni ningún escenario. Aprobado por el autor (2026-12-23). |
| 2026-12-23 | M4 (se añade un paso) | M4: «Then the mean, the signed difference and the values of the ten seeds are identical». | M4: lo mismo, y «two different seeds give different layouts of the breeding pools and different values». | Regla del autor (2026-12-23): toda tirada aleatoria de una simulación se deriva de la semilla maestra que fija el usuario y no existe ninguna semilla fija oculta. La disposición de las charcas de los escenarios (`pools_generate`) tenía una semilla propia declarada en el JSON, así que las diez semillas de E24 daban las mismas charcas y los mismos días con agua (227,96875). La semilla declarada se elimina (el generador rechaza una clave `seed`) y la disposición se deriva de la semilla de cada ejecución. |

Cualquier cambio de capa 1 de L/DA se propondrá aquí como enmienda y esperará al autor.
Propuestas de enmienda a L/DA: **ninguna por ahora**.

## 9. Decisiones (las toma el autor)

Estado tras la enmienda del 2026-12-21.

| Id | Decisión | Estado |
|---|---|---|
| D1 | La app ejecuta el escenario como subproceso (`run_scenario.py`) y graba con el listener del harness. Requiere workspace (V23). | Cerrada (autor, 2026-12-20; confirmada 2026-12-21). |
| D2 | Se graba el mapa completo en cada fotograma; el zoom del visor es libre dentro del mapa. | Cerrada (autor, 2026-12-20). |
| D3 | Escenarios sin simulación (`DA`, `[view]`). | Sin efecto: el catálogo son los 32 `E*`, y todos tienen una ejecución visualizable (autor, 2026-12-21). |
| D4 | El resultado y la grabación de una ejecución reemplazan a los de la anterior (V20). No hay historial. | Cerrada (autor, 2026-12-21). |
| D5 | `catalogue.json` se versiona en `mal-ui/scenarios/`; las grabaciones y los resultados no se versionan y viven en la carpeta de datos de la app. | Cerrada (autor, 2026-12-21). Sustituye al versionado de informe y grabaciones de 2026-12-20. |
| D6 | Descripción de cada entrada = campo `purpose` de `catalog.yaml`. | **Propuesta de este plan, pendiente de confirmación del autor.** Sustituye a la descripción derivada de When/Then, que ya no aplica porque no hay docstrings Gherkin. |
| D7 | Cómo se ejecutan los tests asociados por id desde `run_scenario.py` (propuesta: subproceso `pytest -k <id>` sobre los tres ficheros). Si no se pueden ejecutar en el entorno, el check queda `not run` y se dice. | **Abierta**: se mide en la fase 4. |

## 10. Estado (2026-12-21)

- **Pendiente de implementar.** La pestaña y las mediciones anteriores (grabaciones de los tests `L`/`DA`, informe de la pasada
  de 2026-12-20, cifras de tamaño y de fallos) ya no aplican a esta versión y se han retirado de este documento. No hay
  resultado medido para los 32 escenarios.
- **En el árbol de trabajo, sin confirmar**: `mal-core/src/mal_core/abm/tests/scenarios/harness.py` (parámetro `listener=`),
  `recording.py` (`RecordingListener`, nuevo), y `mal_abm_state.h` y `pybind_module.cpp` (lectores del motor en curso).
- **Verificación**: los `V1`–`V23` se verifican de nuevo en la fase 5, con la versión de esta enmienda. Ningún `V` se da por
  verde hasta entonces.

### 10.1 Cómo regenerar y ejecutar (procedimiento)

1. Catálogo (sin motor, sin contenedor): `python mal-ui/tools/abm_scenarios_catalogue.py`. Escribe `mal-ui/scenarios/catalogue.json`.
2. Un escenario en vivo: `python mal-ui/tools/run_scenario.py --id E05 --out DIR`. Escribe `DIR/E05.recording.json` y
   `DIR/result.json`. Requiere el workspace y el motor compilado (la biblioteca de `mal-ui/README.md`).
3. Desde la app: pestaña «Scenarios», escenario, «Run scenario». Las grabaciones quedan en la carpeta de datos de la app y no
   en el repositorio.
4. Empaquetado: `npm run build` en `mal-ui/frontend` copia `mal-ui/scenarios/catalogue.json` a `dist/scenarios` (`tools/build.ts`);
   el binario lo empotra al compilar (`frontendDist: ../frontend/dist`). Las grabaciones no se empaquetan.
