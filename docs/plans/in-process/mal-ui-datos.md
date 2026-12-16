# La app MalariaSentinel prepara los datos: workspace, descarga e ingesta desde una pantalla

Plan EGM + ATDD. La capa 1 (escenarios `DA1`–`DA12`) la aprueba el autor y queda congelada; solo cambia por una
enmienda registrada en la sección 8. Los escenarios usan el prefijo `DA` para no chocar con los `L` de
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
- `download` de `lc_class_fractions_100m` necesita credenciales de Earth Engine (hoy: «skipped: auth missing»).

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
```

Además, estos comportamientos cuelgan de los escenarios anteriores y no necesitan otro:

- Con una simulación en directo activa, se puede lanzar un trabajo de datos y la simulación sigue avanzando (decisión
  del autor, cubierta por `DA8` y por los escenarios de `abm-en-directo.md`).
- Reanudar una descarga interrumpida: `DA9` comprueba que lo descargado se conserva; la reanudación es la del CLI.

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

Las enmiendas siguientes cambian el texto de dos escenarios de la capa 1. Los escenarios de la sección 2 no se editan:
el texto nuevo vive aquí, y los tests `[UI]` de `mal-ui/tests/live/test_06_data_preparation.py` lo siguen. Ambas
enmiendas tienen la misma aprobación.

Dirección aprobada por el autor (2026-12-16: "resuelve el problema de fondo de las descargas y la reanudación"); texto
pendiente de confirmar.

### 8.1 Enmienda 2026-12-16: DA7 (credenciales de Earth Engine ausentes)

- **Escenario:** `DA7`.
- **Antes:**
  ```gherkin
  Given a workspace without Earth Engine credentials
  When I prepare the data of a region that needs them
  Then the job ends as failed within 60 seconds
  And the message says the credentials are missing
  ```
- **Después:**
  ```gherkin
  Given a workspace without Earth Engine credentials
  When I prepare the data of a region that needs them
  Then the job ends as finished_with_omissions within 60 seconds
  And the omission names lc_class_fractions_100m and says the credentials are missing
  ```
  Si además algo falla de verdad, el trabajo acaba `failed` y nombra el paso y la causa. Sin credenciales y sin fallos,
  acaba `finished_with_omissions` nombrando el dataset omitido.
- **Motivo:** el CLI omite el dataset que necesita credenciales (código de salida 3) y no lo trata como un fallo. Antes
  la app mostraba «finished» con los datos incompletos y la omisión se perdía. Un fallo (código 4) y una omisión son
  desenlaces distintos, y el escenario original los mezclaba.

### 8.2 Enmienda 2026-12-16: DA1 (preparar con datos ya presentes)

- **Escenario:** `DA1`.
- **Antes:**
  ```gherkin
  Given a valid workspace and the region accra-coastal-test
  When I press "Prepare data" without touching any option
  Then the download runs first and the ingest runs after it
  And the job ends as finished
  And the region is ready for a simulation
  ```
- **Después:**
  ```gherkin
  Given a valid workspace and the region accra-coastal-test whose data are present and valid
  When I press "Prepare data" without touching any option
  Then the download runs first, downloads nothing, and the ingest runs after it
  And the job ends as finished
  ```
  El escenario se ejecuta con el `malariasim` de prueba, que reconoce los datos presentes y registrados (el mismo
  criterio que el CLI real: un fichero válido y registrado en el manifiesto no se vuelve a descargar). Se quita la
  línea «la región queda lista para una simulación»: el puente de configuración de la simulación usa el mismo
  `malariasim`, y el de prueba no sabe responder a `abm`. Esa comprobación la cubre `DA12` con el CLI real.
- **Motivo:** con el CLI honesto, una descarga que tiene que bajar algo sin red o sin credenciales no acaba
  `finished`. «Finished» pasa a significar que nada pedido falta. Preparar datos ya presentes y válidos salta la
  descarga y termina `finished`; esa es la reanudación que pide el autor. El `malariasim` real sobre
  `accra-coastal-test` no puede cumplir el texto original en el entorno de prueba: necesita red y credenciales, y no
  hay datos de la región en el repositorio.
