# La app MalariaSentinel prepara los datos: workspace, descarga e ingesta desde una pantalla

Adición del 2026-12-18: escenarios `DA14`–`DA16` (sección 2, al final; el Python embebido de la app), sin enmienda de los anteriores.
Adición del 2026-12-19: escenario `DA17` (sección 2) y regla «siempre falla en la descarga» (sección 8); DA7 no se enmienda.
Adición del 2026-12-19: escenario `DA18` (sección 2) y el campo «years» prerrellenado (sección 8); DA1 y DA2 no se enmiendan.

Plan EGM + ATDD. La capa 1 (escenarios `DA1`–`DA13`) la aprueba el autor y queda congelada; solo cambia por una
enmienda registrada en la sección 8. `DA13` se añadió el 2026-12-16 a petición del autor, como escenario nuevo. Los escenarios usan el prefijo `DA` para no chocar con los `L` de
`abm-en-directo.md`.

## 1. Contexto y objetivos

La app instalada (Tauri, `mal-ui`) abre, pero no ejecuta: el binario lleva fijadas rutas del runner de CI
(`CARGO_MANIFEST_DIR`) y por eso no encuentra `malariasim` ni `model_constants.yaml`. Además, para simular hacen
falta los datos de la región, que hoy solo se preparan desde la terminal (`malariasim download`, `malariasim ingest`).

Objetivos:

1. **Workspace.** La app necesita saber dónde está el repositorio (su `.venv/bin/malariasim` y `mal-core`). Se guarda
   como ajuste, se detecta si hay un candidato razonable y se valida. El instalador no empaqueta Python.
2. **Recursos del bundle.** `model_constants.yaml` va dentro del bundle y se lee de ahí; ninguna ruta del runner
   queda fijada en el binario.
3. **Pantalla «Datos».** Junto a la de simulación: un botón «Preparar datos» (con la región y nada más ejecuta
   `download` y luego `ingest` con los valores por defecto del CLI), botones separados para cada paso y un panel de
   opciones avanzadas con todos los parámetros de ambos comandos, igual que la pantalla de lanzar la simulación.

### Decisiones tomadas por el autor (2026-12-15)

- Los trabajos de datos y la simulación en directo pueden correr a la vez: son procesos independientes.
- Es un plan nuevo, no una ampliación de `abm-en-directo.md`.
- Si `download` se interrumpe, se reanuda lo ya descargado cuando el CLI lo permita.
- No se publica ninguna versión nueva ni se crean tags mientras se hace este cambio.

### Hechos que condicionan el plan (leídos de `malariasim --help`)

- `download`: `--aoi`, `--datasets`, `--outputs`, `--years`, `--months`, `--output-dir`; vacío en datasets/outputs
  significa todos los registrados.
- `ingest`: `--aoi`, `--year`, `--month` (ignorado), `--data-root`, `--data-dir`, `--what` (`env`, `hosts`, `all`).
- `download` de `lc_class_fractions_100m` necesita credenciales de Earth Engine (sin ellas, hoy: falla con «auth missing»
  y código 4; antes era una omisión con código 3, retirada el 2026-12-19).

### Decisiones de diseño que se derivan

- La app lanza `malariasim` como subproceso, igual que el puente de configuración existente, y reenvía su salida.
- Un trabajo de datos a la vez; la simulación en directo es independiente.
- La resolución de `malariasim`: variable `MAL_UI_MALARIASIM`, luego el workspace guardado, luego el PATH.

## 2. Escenarios de aceptación (capa 1)

Todos `[UI]`: se ejecutan contra la app real. La región de prueba es `accra-coastal-test`; los escenarios que
descargan usan un `malariasim` de prueba (un ejecutable que imita al CLI) salvo `DA1`, que usa el real sobre datos ya
presentes. Sin azar: no hay semillas que fijar.

```gherkin
Scenario DA1: preparing the data runs the download and then the ingest
  Given a valid workspace and the region accra-coastal-test
  When I press "Prepare data" without touching any option
  Then the download runs first and the ingest runs after it
  And the job ends as finished
  And the region is ready for a simulation

Scenario DA2: without options the defaults of the command line are used
  Given a valid workspace and the region accra-coastal-test
  When I prepare the data without touching any option
  Then the download asks for all datasets, all outputs and the data root of the workspace
  And the ingest covers every year that was downloaded

Scenario DA3: every advanced option reaches the command
  Given a valid workspace
  When I fill datasets "era5", outputs "wind_6hourly", years "2024,2025", months "1,2", a data root,
       an ingest year 2024 and an ingest scope "env"
  And I prepare the data
  Then the download receives exactly those datasets, outputs, years, months and data root
  And the ingest receives exactly that year, that data root and that scope

Scenario DA4: an invalid option runs nothing and names the option
  Given a valid workspace
  When I give <fault>  (years "twenty" | region "atlantis" | ingest scope "everything")
  And I prepare the data
  Then no job is started
  And the message names <option>

Scenario DA5: the log shows the output of the process as it is produced
  Given a job whose process prints a line every second
  When the job is running
  Then each line shows in the log within 3 seconds of being printed
  And the lines keep their order

Scenario DA6: stopping a job ends it cleanly
  Given a job that is running
  When I stop it
  Then it ends within 10 seconds as stopped
  And no process of the job is left alive

Scenario DA7: missing Earth Engine credentials fail with a message, not a hang
  Given a workspace without Earth Engine credentials
  When I prepare the data of a region that needs them
  Then the job ends as failed within 60 seconds
  And the message says the credentials are missing

Scenario DA8: only one data job runs at a time
  Given a data job that is running
  When I try to start a second data job
  Then I am told a data job is already active
  And the first one keeps running

Scenario DA9: a failed ingest says in which step it failed and keeps the download
  Given a download that finishes and an ingest that fails
  When I prepare the data
  Then the job ends as failed in the step "ingest"
  And the downloaded files are still there
  And running only the ingest is offered

Scenario DA10: without a valid workspace the screen asks for one
  Given no saved workspace and no candidate found
  When I open the data screen
  Then it says a workspace is needed and asks for its path
  And giving a path that has no malariasim is rejected, saying what is missing
  And giving a valid path is accepted

Scenario DA11: the chosen workspace is kept
  Given I gave a valid workspace
  When I close the application and open it again
  Then the workspace is still the one I gave

Scenario DA12: after preparing the data the simulation can be launched
  Given a region whose data were prepared from the data screen
  When I launch the live simulation of that region
  Then the simulation is created at day 0
  And it does not say that the download has to be run first

Scenario DA13: with the data already present and valid, preparing them skips the download
  Given a valid workspace and the region accra-coastal-test whose data are present and valid
  When I press "Prepare data" without touching any option
  Then the download runs first, downloads nothing, and the ingest runs after it
  And the job ends as finished
```

Además, estos comportamientos cuelgan de los escenarios anteriores y no necesitan otro:

- Con una simulación en directo activa, se puede lanzar un trabajo de datos y la simulación sigue avanzando (decisión
  del autor, cubierta por `DA8` y por los escenarios de `abm-en-directo.md`).
- Reanudar una descarga interrumpida: `DA9` comprueba que lo descargado se conserva; la reanudación es la del CLI.

Adición del 2026-12-18 (escenarios nuevos, no enmiendas): la app instalada ejecuta su propio Python, con `mal-core`,
`mal-commonlib` y sus dependencias dentro del bundle. Sin workspace, la pantalla «Datos» no pide ninguna carpeta y los
datos van a la carpeta de datos de la app. Tests `[UI]` en `mal-ui/tests/live/test_07_embedded_python.py`.

```gherkin
Scenario DA14: with the application freshly installed and no workspace, preparing the data works
  Given the application as installed, with no saved workspace
  And the region accra-coastal-test whose data are present and valid in the data folder of the user
  When I press "Prepare data" without touching any option
  Then the data screen does not ask for any folder
  And the download runs first and the ingest runs after it
  And the job ends as finished
  And the region is ready in the data folder of the user

Scenario DA15: the application shows the configuration of the simulation without any workspace
  Given the application as installed, with no saved workspace
  When I open the simulation of the region accra-coastal-test
  Then the simulation is created at day 0
  And no message says that malariasim or a workspace is missing

Scenario DA16: with a user data root, what is downloaded stays there and the simulation finds it
  Given the application as installed, with no saved workspace
  And a data root of the user
  When I prepare the data of the region accra-coastal-test with that data root, its data present and valid
  Then the region is ready in that data root
  When I launch the live simulation of that region
  Then the simulation is created at day 0
  And it does not say that the download has to be run first
```

Adición del 2026-12-19 (escenario nuevo, no una enmienda; a petición del autor): la regla de la descarga, «siempre falla
en la descarga», sección 8.

```gherkin
Scenario DA17: a download that cannot obtain an item fails in the download, and the ingest does not run
  Given a region whose data need Earth Engine credentials that the workspace does not have
  When I prepare the data
  Then the job ends as failed in the step download, naming lc_class_fractions_100m and saying the credentials are missing
  And the ingest did not run
```

Adición del 2026-12-19 (escenario nuevo, no una enmienda; a petición del autor): el campo «years» de la descarga.

```gherkin
Scenario DA18: with the years field emptied, preparing the data starts no job and the message names years
  Given a valid workspace and the region accra-coastal-test
  When I prepare the data of a region with the years field emptied
  Then no job is started
  And the message names years
```

## 3. Vocabulario DSL (capa 2)

```
given_workspace(valid=True)            given_no_workspace()
given_data_options(**overrides)        given_job_process(kind)   # fake malariasim: prints, fails, hangs
when_prepare_data(options)             when_download(options)    when_ingest(options)
when_stop_job()                        when_set_workspace(path)  when_restart_application()
then_job_state_is(state)               then_steps_ran(order)
then_command_received(step, flags)     then_message_names(option)
then_log_shows(lines, within)          then_no_process_alive()
then_workspace_is(path)                then_region_ready(region)
```

## 4. Drivers y simulaciones de dependencias (capa 3)

- Driver de la UI: el mismo `real_ui.py` (Selenium contra la app real), con las acciones de la pantalla «Datos».
- `malariasim` de prueba: un script que imita `download` e `ingest` (imprime, falla, se cuelga, escribe un
  manifiesto mínimo). Es la única dependencia simulada; el motor y la app son reales.
- `DA1` y `DA12` usan el `malariasim` real sobre `accra-coastal-test` con los datos ya presentes.

## 5. Esqueleto andante

`DA1` con el `malariasim` de prueba: abre la pantalla, pulsa «Preparar datos» y comprueba que corren los dos pasos y
que el trabajo termina.

## 6. Fases

1. Workspace y recursos del bundle (arreglo de la app instalada).
2. Lanzador de trabajos de datos (subproceso, registro, parar, un trabajo a la vez).
3. Pantalla «Datos» y sus opciones avanzadas.
4. Verificación: todos los escenarios `DA` y los `L` ya existentes.

## 7. Non-Goals

- Empaquetar Python con el instalador.
- Firma y notarización.
- Reimplementar `download` e `ingest` en Rust (experimento aparte, sin plan).
- Cambiar el contenido de lo que `download` e `ingest` producen.

## 8. Registro de cambios de la especificación

Una enmienda cambia el texto de un escenario de la capa 1; los escenarios de la sección 2 no se editan en otro caso.
Los tests `[UI]` de `mal-ui/tests/live/test_06_data_preparation.py` siguen el texto vigente.

- `DA1`: no se enmendó. Su texto de la sección 2 es el vigente; se ejecuta con el `malariasim` de prueba en modo de
  descarga desde cero, y la comprobación de «la región queda lista» se hace en el driver sobre lo registrado.
- `DA7`: **no se enmienda** (2026-12-19). Su texto original de la sección 2 («falla con mensaje, no se cuelga»)
  sigue siendo válido: con credenciales de Earth Engine ausentes el trabajo acaba `failed` y el mensaje dice que faltan.
- `DA13`: añadido el 2026-12-16 a petición del autor (escenario nuevo en la sección 2, no una enmienda).
- `DA14`–`DA16`: añadidos el 2026-12-18 (Python embebido; escenarios nuevos en la sección 2, no enmiendas). Sus tests
  `[UI]` no se han ejecutado: el contenedor no tiene todavía el Python embebido (mal-ui/README.md, sección Release).
- `DA17`: añadido el 2026-12-19 a petición del autor (escenario nuevo en la sección 2, no una enmienda).
- `DA18`: añadido el 2026-12-19 a petición del autor (escenario nuevo en la sección 2, no una enmienda). Su test `[UI]`
  (`test_DA18_…` en `test_06_data_preparation.py`) está escrito y **sin ejecutar**: el contenedor Docker/OrbStack estaba
  cerrado.
- **Campo «years» prerrellenado** (2026-12-19, decisión del autor): la pantalla «Datos» rellena el campo con los años que
  el manifiesto de la región ya registra (los periodos de sus series temporales); si no hay ninguno, con el año anterior
  al actual (`data_years`, `mal-ui/src-tauri/src/data_jobs.rs`, `default_years`). Así «Preparar datos» sin tocar ninguna
  opción sigue funcionando: **`DA1` y `DA2` no se enmiendan**. Un campo `years` vacío no lanza nada (`DA18`): el backend
  lo rechaza nombrando `years` antes de empezar, y el CLI rechaza una descarga con series temporales sin `--years`
  (código de salida 2, antes de descargar nada; `docs/concepts/download`).
  - Ajuste del test `[UI]` de `DA2` (`test_06`, 2026-12-19): ya no exige la ausencia de `--years`, porque la pantalla envía
    `--years <año por defecto>`. El texto de `DA2` en la sección 2 no cambia (no habla de años); es un ajuste de la capa 3
    por la decisión del autor de pedir `--years`, no una enmienda de la capa 1.

**Regla «siempre falla en la descarga»** (decisión del autor, 2026-12-19: «tiene que fallar en algún lado, o en la
descarga, o en la ingesta, o en el ABM; dejemos definido dónde falla, pero que SIEMPRE falle en el mismo sitio»). Es una
precisión de DA7 y DA17, no un escenario nuevo:

1. Un dato pedido que la descarga no obtiene, por la causa que sea (también la falta de credenciales de Earth Engine),
   hace fallar la descarga: `malariasim download` sale con código 4 y el resumen nombra el dataset y la causa.
2. La descarga solo acaba bien (código 0) cuando todo lo pedido está descargado o presente y válido. Un dato que no se
   pidió (una serie temporal sin `--years`) no es un fallo.
3. Si la descarga falla, la ingesta no se ejecuta. La ingesta y el ABM no descargan: si se invocan con datos que faltan,
   se niegan nombrando el artefacto y dicen que hay que ejecutar la descarga antes.
4. El resultado de un trabajo de datos es `finished` o `failed`, con el paso en el que falló (`download` o `ingest`).
   El estado intermedio «terminado con omisiones» (`finished_with_omissions`) y el código de salida 3 se retiran: el
   código 3 no lo usa ya ningún comando.

Motivo: una omisión y un fallo eran dos desenlaces para la misma situación (un dato que falta). Con la regla hay un
solo sitio donde se reporta: la descarga.
