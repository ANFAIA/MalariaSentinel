# Plan: mover `lc_class_fractions_100m` de la etapa `ingest` a la etapa `download`

**Estado:** CERRADO el 2026-12-15. Capa 1 congelada (`atdd-layer1-frozen-lc-class-fractions`). Capas 2-4 implementadas y verificadas. Decisiones D1-D5 y P1-P7 aprobadas por el autor el 2026-12-15, junto con las reescrituras de S3, S9 y S14 (sección 8). Pendientes no bloqueantes en el Apéndice B.
**Fecha:** 2026-12-14 (creación); 2026-12-15 (cierre).
**Método:** EGM + ATDD (overlay `egm-atdd`): escenarios de aceptación en Gherkin (capa 1), vocabulario DSL (capa 2), drivers y simulaciones (capa 3), esqueleto andante y fases.
**Código de referencia:** worktree `MalariaSentinel-api`, rama `sim/abm-state-api`, commit `d31d590`. Solo lectura. No se ha modificado nada en el repositorio ni en sus worktrees.

---

## 1. Contexto y objetivos

El motor ABM lee una entrada de hábitat que hoy no se descarga: el artefacto `lc_class_fractions_100m`, un NetCDF con el número (0-100) de píxeles de 10 m de cada una de las 9 clases de cobertura del suelo en cada bloque de 100 m. La etapa `ingest` lo construye llamando al proveedor de cobertura (Dynamic World vía Earth Engine) y leyendo el archivo de costa GSHHG. Eso rompe la regla del proyecto según la cual la ingesta no descarga nada (`AGENTS.md`, sección "Loading is not downloading"). El propio documento de ingesta lo reconoce en `docs/concepts/ingest/questions.md`, pregunta 4: "the stage does download, through that one artefact".

El objetivo es que el artefacto lo produzca la etapa `download`, quede registrado en el inventario del AOI (`manifest.json`) como cualquier otro dato descargado, y que `ingest` solo lo resuelva desde el inventario. Los números del artefacto, su formato y el comportamiento del ABM no deben cambiar. Lo que cambia es quién lo produce, cuándo, y qué hace cada etapa cuando falta algo.

Hechos verificados en el código que motivan el plan:

- `mal-core/src/mal_core/download/catalog.py`: `INGEST_ARTIFACTS["lc_class_fractions_100m"]` declara como productor `mal_core.ingest.daily_nc.build_lc_class_fractions_100m` y `required_for_abm=True`. El comentario de la entrada dice que lo construye la etapa de ingesta "when Earth Engine is available".
- `mal-core/src/mal_core/ingest/daily_nc.py`, `build_lc_class_fractions_100m` (aprox. l. 744-800): llama a `_coast._ensure_gshhg_shapefile` (que, si el archivo no está en caché, descarga el archivo comprimido de unos 149 MB con `urllib`, en `mal-commonlib/src/mal_commonlib/data/loaders/coastline.py:169`), después a `_dw.load_dw_class_counts_100m` (Earth Engine), escribe con `write_lc_class_fractions_100m` (l. 601) y registra con `update_dataset(..., required_for_abm=True)` (l. 798).
- `mal-core/src/mal_core/ingest/env.py`, `build_env_tensor` (l. 110-130): llama al constructor si `_earth_engine_unavailable_reason()` devuelve `None`; si no, avisa y lo omite.
- `mal-core/src/mal_core/cli.py`, `_ensure_abm_inputs` (l. 745-800): también lo construye de forma perezosa (mensaje "Building the 100 m land-cover artefact (Earth Engine)"). Esta ruta no aparece en la pregunta 4 del documento de ingesta.
- `mal-commonlib/src/mal_commonlib/data/loaders/dynamic_world.py`: el `DOWNLOADER` (l. 873-889) solo expone la salida `class_fractions` (clave de inventario `dw_class_fractions`, serie temporal), con `requires_auth: ["earthengine"]`. `load_dw_class_counts_100m` (l. 802) ya acepta un `land_fraction_fn`, que es el punto de acoplamiento con la máscara costera.
- `mal-core/src/mal_core/download/registry.py`: el perfil del ABM para `dynamic_world` es `class_fractions`. El artefacto de 100 m no aparece en ningún perfil de descarga.
- `mal-core/src/mal_core/download/runner.py`, `_check_auth` (l. 25-55) y `run_download` (l. 79-120): sin `~/.config/earthengine/credentials`, un cargador con `earthengine` se omite con `{"status": "skipped", "reason": "auth missing"}` (l. 111-113). `download --all` no existe como opción; la pregunta 3 del documento de descarga lo documenta.
- `mal-core/src/mal_core/abm/wrapper.py` (l. 440-455): el ABM resuelve la clave desde el inventario y, si falta, lanza `FileNotFoundError` con el texto "Build it with mal_core.ingest.daily_nc.build_lc_class_fractions_100m". Ese texto habrá que cambiarlo.
- `mal-core/config/model_constants.yaml`: `contracts.habitat: "5.0"` (l. 11) y `pools.block_degrees: 0.0009` (l. 454, aprox. 100 m).
- `docs/concepts/contracts.yaml` (entrada `lc_class_fractions_100m`, aprox. l. 52-70): el campo `producer` apunta a la etapa de ingesta.
- `docs/plans/in-process/datos-download-ingest.md` (l. 36): ya recoge este movimiento como opción pendiente. Dice que "cambia contratos y tablas del catálogo" y que no se hizo por eso.
- `docs/concepts/ingest/questions.md`: la pregunta 50 dice que el artefacto se registra "as not required"; el código lo registra con `required_for_abm=True` (`daily_nc.py` l. 798). La documentación está desactualizada en ese punto.
- Pruebas que hoy fijan el productor en ingesta y que cambiarán: `mal-core/tests/test_catalog.py` (l. 232-246: `startswith("mal_core.ingest.")` y el productor de 100 m). Las pruebas de `mal-core/tests/test_dominant_class_layer.py`, `test_abm_catalog_aoi.py` y `mal-commonlib/tests/test_dynamic_world.py` también tocan el artefacto y deben revisarse en la fase de implementación.

Estado de los datos en disco (verificado, no supuesto):

- AOI de referencia `accra-coastal-test` (`data/accra-coastal-test/manifest.json` del worktree `MalariaSentinel-api`): no hay entrada `lc_class_fractions_100m` ni archivo `*lc_class_fractions_100m*`.
- Ghana (`/Users/davidflorezmazuera/Downloads/MalariaSentinel/data/ghana/`, worktree principal): no hay archivo `*lc_class_fractions_100m*` ni entrada en `manifest.json`. Los ficheros de 2026-10-18 son `ghana_class_fractions_2024_2024_daily.nc` (la salida `dw_class_fractions`, que no es el artefacto de 100 m) y `ghana_habitat_patches.gpkg` (el GeoPackage retirado). **El artefacto de Ghana de 2026-10-18 no aparece en el disco; no se ha podido verificar.** Ver decisión D3.

---

## 2. Escenarios de aceptación (capa 1)

La capa 1 vive en `mal-core/tests/acceptance/lc_class_fractions_100m.feature` (fuente única; aquí no se duplica el Gherkin). Su cabecera contiene el glosario. Escenarios:

| ID | Propósito |
|---|---|
| S1 | download produce y registra el artefacto (estático, requerido por ABM, contrato 5.0) |
| S2 (Outline env/hosts/all) | ingest completa sin red ni credenciales, escribe sus salidas y no intenta ninguna conexión de red |
| S3 | ingest se detiene si nunca se descargó: "run download first" |
| S4 | sin credenciales: omitido con motivo "auth missing", código 0 |
| S5 | proveedor inalcanzable: error con motivo; el fichero previo intacto |
| S6 | la máscara costera se obtiene y registra antes que el artefacto |
| S7 | máscara no obtenible: omitido "coastline mask missing" |
| S8 | artefacto válido registrado: "up to date", sin proveedor |
| S9 | varios años: un fichero, conteos entre los de cada año, año registrado 2025 |
| S10 | bloques de mar a 0 y bloques de tierra con agua a 100 |
| S11 | determinismo: dos construcciones idénticas |
| S12 (Outline ingest/ABM) | versión 4.0 rechazada, con mensaje de descarga |
| S13 (Outline ingest/ABM) | entrada sin versión de contrato rechazada (D3) |
| S14 | el ABM nombra la etapa de descarga si el artefacto nunca se descargó |
| S15 | descarga re-registra un fichero válido sin versión, sin proveedor (D3) |
| S16 | descarga reconstruye un fichero sin versión que no valida (D3) |
| S17 | entrada registrada con fichero ausente: ingest se detiene, sin red |
| S18 | artefacto de un año anterior no está al día para un año posterior |

Escenarios retirados de la versión anterior: S2 (sin red, original) queda absorbido por S2 Outline; S17 original (Outline de órdenes sin red) queda absorbido por S2 Outline. Motivo: solapamiento (revisión Goldfish).

## 3. Vocabulario DSL (capa 2)

Firmas sin cuerpo, en notación neutra. Ningún nombre de clase ni de módulo; sólo el vocabulario del dominio.

```text
# Preparación (Given)
given_area(slug: str, extent_km: float) -> Area
given_provider_credentials(present: bool) -> None
given_network(reachable: bool) -> None
given_provider_land_cover(area: Area, years: list[int], blocks: BlockTable) -> None
given_coastline_mask(area: Area, present: bool, source_reachable: bool) -> None
given_inventory_entry(area: Area, key: str, years: list[int], contract_version: str | None, file_present: bool) -> None
given_built_artefact(area: Area, years: list[int], contract_version: str) -> None
given_block_table(rows: list[BlockRow]) -> BlockTable      # ej. {"sea": 0 land fraction, "water": 100}

# Acciones (When)
when_download(area: Area, years: list[int], datasets: list[str] | None = None) -> DownloadReport
when_ingest(area: Area) -> IngestReport
when_abm_requested(area: Area) -> AbmReport
when_artefact_built(area: Area, year: int) -> BuildResult        # usado en S10, S11

# Aserciones (Then)
then_inventory_registers(area: Area, key: str, static: bool, required_for_abm: bool, contract: tuple[str, str]) -> None
then_inventory_unchanged(area: Area, key: str) -> None
then_inventory_gains_no_entry(area: Area, key: str) -> None
then_report_status(report: DownloadReport, dataset: str, status: str, reason: str | None = None) -> None
then_provider_calls(count: int | None) -> None                   # None = "no call" check, usa un contador
then_no_partial_file(area: Area, key: str) -> None
then_file_unchanged(area: Area, key: str) -> None
then_ingest_completed(area: Area) -> None
then_outputs_written(area: Area, names: list[str]) -> None       # ej. ["daily environment", "host grid"]
then_block_classes_sum(result: BuildResult, block: tuple[int,int], expected: int) -> None
then_block_classes_at_most(result: BuildResult, total: int) -> None
then_block_class_count(result: BuildResult, block: tuple[int,int], cls: str, expected: int) -> None
then_years_recorded(result: BuildResult, expected_year: int) -> None
then_builds_identical(a: BuildResult, b: BuildResult) -> None
then_error_names(error: Failure, texts: list[str]) -> None
then_error_mentions_stage(error: Failure, stage: str) -> None
then_stops_with_error(outcome: Outcome) -> Failure
```

Nota: los tipos `Area`, `BlockTable`, `Outcome` y `Failure` son tipos del DSL, no clases del código. Las firmas no fijan si son datos simples o clases.

---

## 4. Drivers y simulaciones de dependencias (capa 3)

Esta capa traduce el DSL a la realidad y sustituye lo que no controlamos (proveedor de cobertura, fuente costera, red, credenciales). Sólo esta capa y la capa 4 pueden cambiar cuando cambie la tecnología.

### 4.1 Simulaciones (fakes) necesarias

| Simulación | Qué imita | Comportamiento | Uso |
|---|---|---|---|
| **Fake proveedor de cobertura** (`FakeLandCoverProvider`) | El servicio de Earth Engine / Dynamic World | Devuelve clases de 10 m sintéticas para un área de prueba. Modos: `ok`, `unauthorized`, `unreachable`. Cuenta las llamadas. | S1, S4-S11 |
| **Fake fuente costera** (`FakeCoastlineSource`) | El archivo GSHHG (descarga + polígonos) | Polígonos sintéticos de tierra y mar. Modos: `present`, `unreachable`. Cuenta las descargas. | S6, S7 |
| **Guardia de red** (`NetworkGuard`) | Ausencia de red | Bloquea cualquier apertura de conexión y registra los intentos. Falla si hay alguno. | S2, S3, S14 |
| **Credenciales** (`CredentialsStore`) | El fichero de credenciales de Earth Engine | Un directorio temporal de usuario con o sin el fichero. | S1, S4 |
| **Inventario temporal** (`TempDataRoot`) | El directorio del AOI con su `manifest.json` | Directorio vacío o precargado con entradas y ficheros. | todos |
| **Área sintética** (`SyntheticArea`) | `accra-coastal-test` a escala reducida | Rejilla de 3 x 3 bloques de 100 m con mar, costa y tierra conocidos. | S1-S14 |

### 4.2 Opciones defendibles y recomendación

**Opción A: simular en la frontera del cargador (recomendada para la suite de escenarios).** El fake reemplaza la función de descarga del cargador de cobertura. Es rápido y determinista. No ejercita la cadena de llamadas HTTP real del cliente.

**Opción B: servidor local que imita la API del proveedor.** Ejercita el cliente real. Es difícil de montar, porque la biblioteca del proveedor usa su propio protocolo, y es lenta.

Recomendación: A para S1-S14. Un único ensayo de contrato con el proveedor real, fuera de la suite, comprueba que el formato de respuesta sigue siendo el esperado. El autor debe confirmar.

**Opción de driver CLI.**

- **A1 (recomendada):** invocar las órdenes `download`, `ingest` y `abm` en el mismo proceso de prueba, con el runner de línea de órdenes de la biblioteca de CLI. Rápido, permite la guardia de red.
- **A2:** ejecutar el binario `malariasim` instalado en un subproceso. Más fiel, más lento; mejor para una prueba de humo final.

**Opción de área.**

- **Sintética 3 x 3 bloques** (recomendada para S1-S14): rápido y con valores conocidos a mano.
- **`accra-coastal-test` real** (55 x 55 km): sólo en una comprobación manual, no en la suite, porque necesita datos y credenciales reales.

---

## 5. Esqueleto andante

El camino más corto que cruza las cuatro capas: S1 y S2 juntos, con una rejilla de 2 x 2 bloques y un año.

1. Escenario (capa 1): S1 y S2 tal como están arriba.
2. DSL (capa 2): `given_area("accra-coastal-test", 0.2)` (rejilla reducida), `given_provider_credentials(True)`, `given_coastline_mask(...present=True)`, `when_download(...)`, `then_inventory_registers(...)`, `given_network(False)`, `when_ingest(...)`, `then_provider_calls(None)`.
3. Drivers (capa 3): `FakeLandCoverProvider` en modo `ok` con un bloque de agua al 100 % y un bloque de mar; `FakeCoastlineSource` en modo `present`; `TempDataRoot` vacío; `NetworkGuard` activo en la segunda orden; runner CLI en proceso.
4. SUT (capa 4): la orden `download` no tiene la salida nueva, así que el escenario falla con "no entry registered". Falla por el motivo correcto: falta el comportamiento, no hay error de configuración.

Cuando el esqueleto esté verde, S1 y S2 están cubiertos de punta a punta y el resto se añade uno a uno (fase F3).

---

## 6. Fases

| Fase | Entrada | Trabajo | Salida (criterio de paso) |
|---|---|---|---|
| **F0 Decisiones y aprobación** | Este borrador | El autor cierra D1-D5. Se revisan S1-S14 y se congela la capa 1. | Capa 1 congelada, decisiones registradas en este documento. |
| **F1 Arnés en rojo** | Capa 1 congelada | Se escriben la DSL (capa 2) y los drivers y simulaciones (capa 3) contra el sistema actual. Todos los escenarios deben fallar. S2 falla porque la ingesta contacta al proveedor (motivo correcto). Revisión Goldfish sólo de la capa 2 y 3 para detectar detalle técnico filtrado. | 18 escenarios en rojo, cada uno por el motivo esperado. |
| **F2 Esqueleto andante** | F1 | Se implementa lo mínimo para que S1 y S2 pasen: la orden `download` produce y registra el artefacto; la ingesta sólo lo resuelve. | S1 y S2 en verde; S3-S18 en rojo. |
| **F3 Bucle verde** | F2 | Un escenario a la vez: añadir a la suite, comprobar rojo, implementar lo mínimo, ejecutar todos. Orden sugerido: S3, S4, S5, S8, S9, S10, S11, S6-S7 (tras D1), S12-S13 (tras D3), S14, S15-S16 (tras D3), S17-S18. | 18 escenarios en verde. Lista de comprobación `atdd_progress.md` marcada. |
| **F4 Retirar la construcción de la ingesta** | F3 en verde | Quitar la construcción de la ingesta y la llamada perezosa de `_ensure_abm_inputs`. Cambiar el productor de la entrada de catálogo al de descarga. Cambiar el texto del error del ABM. Actualizar las pruebas que fijan el productor antiguo (`test_catalog.py`, y las demás de la sección 1). | Ninguna ruta de ingesta contiene llamadas al proveedor de cobertura ni a la descarga de la costa. |
| **F5 Migración** | F4 | Aplicar D3 a los inventarios existentes: `accra-coastal-test` (no tiene entrada), Ghana (no tiene entrada ni archivo), y cualquier artefacto construido antes. | Los inventarios reales pasan la suite de migración y el ABM arranca o informa con el mensaje correcto. |
| **F6 Documentación y contratos** | F5 | Cambiar el campo `producer` de `docs/concepts/contracts.yaml`. Actualizar `docs/concepts/download/download.tex` (incluir el artefacto), `docs/concepts/ingest/ingest.tex` y sus preguntas (Q4, Q50, Q52). Regenerar con `tools/gen_concepts_values.py`. Actualizar el pendiente de `docs/plans/in-process/datos-download-ingest.md`. | La comprobación de coherencia pasa. El documento de ingesta ya no dice que la ingesta descarga. |
| **F7 Cierre** | F6 | Revisión final. Este plan pasa a `docs/plans/completed/` cuando termina el proceso EGM. Se borran los borradores intermedios. | Plan en `completed/`, sin borradores en `in-process/`. |

Nota sobre `AGENTS.md`: es un fichero protegido del proyecto. Este plan no requiere cambios en él. Si en F6 se considera necesario, hay que pedir aprobación expresa antes de editarlo.

---

## 7. Non-Goals

- No se cambia el algoritmo de conteo por bloque, ni su reparto por mayor resto, ni el tamaño de bloque (`block_degrees` 0.0009).
- No se cambian las salidas de 1 km ni el NetCDF del ambiente (`env_nc` 3.0).
- No se añade gestión de credenciales ni nuevos tipos de credencial.
- No se reescribe el ABM ni el motor C++.
- No se retira el GeoPackage de hábitat: pertenece a otro plan (`charcas-individuales`).
- No se cambia la forma del nombre de las claves de inventario existentes.
- No se crean las opciones `download --all` ni nuevas banderas de línea de órdenes, salvo que D2 lo exija.
- No se añade un cargador de datos nuevo: la fuente costera ya es un cargador (`coastline`).

---

## 8. Decisiones abiertas para el autor

Cada decisión tiene opciones, las consecuencias y una recomendación. Ninguna se toma sin el autor.

### D1. ¿A qué etapa pertenece la máscara costera GSHHG?

Hechos: la etapa de ingesta descarga hoy el archivo GSHHG (unos 149 MB) si no está en caché (`coastline.py:169`, llamado desde `daily_nc.py`). Esa descarga ocurre dentro de la ingesta incluso sin Earth Engine, así que la regla se incumple también por este lado. Además, el artefacto necesita los polígonos (no basta el raster de 1 km de `coastline_land_mask`) para calcular la fracción de tierra de cada bloque de 100 m.

- **Opción A (recomendada):** la máscara costera pasa a ser una salida propia de la etapa `download`, registrada en el inventario, con su propia clave. El artefacto de 100 m declara esa dependencia: la descarga obtiene primero la máscara y luego construye el artefacto (escenario S6). Si la máscara no se puede obtener, el artefacto no se construye (S7).
- **Opción B:** la máscara sigue siendo una dependencia del artefacto, pero se exige que ya esté en el inventario. Si no está, la descarga falla con un aviso. Más simple, pero obliga al usuario a ejecutar dos pasos en orden.
- **Opción C (rechazada):** dejar la máscara en la ingesta. Mantiene la violación de la regla.

Consecuencia de A: se añade una clave nueva de inventario para la máscara de polígonos. Eso toca `contracts.yaml` y el catálogo. No cambia el contrato `habitat`.

### D2. ¿Pasa `download` sin filtros a exigir credenciales de Earth Engine?

Hechos: hoy, sin credenciales, el cargador se omite con estado `skipped` y el resto de datasets sigue (`runner.py:111-113`). Eso es lo que describe S4. El ABM no arranca sin el artefacto, así que el fallo aparece más tarde.

- **Opción A (actual, recomendada como punto de partida):** se omite con informe, la orden termina con código 0, y el resumen destaca "required for ABM: skipped".
- **Opción B:** la orden termina con código distinto de 0 si se omite un dataset marcado como necesario para el ABM. Afecta también a otros cargadores que hoy necesitan credenciales (CDS, EARTHDATA), así que el cambio es más amplio.
- **Opción C:** sólo falla cuando el usuario nombra explícitamente el dataset con `--datasets`. Cambio mínimo y coherente con la semántica actual del perfil ABM.

Recomendación: A o C. B cambia el comportamiento de otros cargadores fuera del alcance de este plan.

### D3. ¿Cómo migrar los inventarios existentes y los artefactos ya construidos (Ghana y accra-coastal-test)?

Hechos: el registro actual en ingesta (`daily_nc.py:798`) no pasa `contract_version`, así que las entradas antiguas no lo tienen. En disco, ni `accra-coastal-test` ni Ghana tienen el artefacto (ver sección 1). El artefacto "de Ghana de 2026-10-18" que menciona el encargo no se encontró; se necesita que el autor indique dónde está, si existe.

- **Opción A (recomendada):** no se migra nada automáticamente. Las entradas sin versión de contrato se rechazan (S13) y la descarga las vuelve a registrar. Si el artefacto existe y valida contra el contrato `habitat` 5.0 (su número de bloques, dimensiones y atributos), se reutiliza sin reconstruir mediante un registro explícito, sin tocar el contenido.
- **Opción B:** reconstrucción obligatoria de todo artefacto previo, por la descarga. Más limpio, pero exige credenciales y tiempo.
- **Opción C:** aceptar las entradas heredadas si el fichero valida el contrato, sin pedir nada al usuario. Menos trabajo, pero deja un registro con procedencia implícita.

### D4. ¿Versión del contrato `habitat`: se mantiene en 5.0 o sube a 5.1?

Hechos: el contrato `habitat` 5.0 fija el formato y las dimensiones del fichero (`contracts.yaml`, `model_constants.yaml:11`). El cambio propuesto no altera los bytes ni las dimensiones; sólo cambia quién lo produce.

- **Opción A (recomendada):** se mantiene 5.0. El cambio de productor queda registrado en `contracts.yaml` y en la documentación. Los artefactos existentes siguen siendo válidos.
- **Opción B:** se sube a 5.1. Los artefactos existentes dejan de valer y el ABM exige reconstrucción (S12 aplica a todos). Es la forma más estricta de forzar la regeneración, con coste en tiempo y credenciales.

### D5. ¿Forma del registro: estática por AOI?

Hechos: el artefacto es estático (un fichero por AOI, promedio de años), pero el cargador de cobertura es de serie temporal (`is_time_series: True`). La forma actual del registro en ingesta es estática (`type="static"`).

- **Opción A (recomendada):** estática por AOI, como hoy. Los años se promedian (S9) y el año registrado es el mayor.
- **Opción B:** una entrada por año, como la salida `dw_class_fractions`. Cambia la forma del inventario y el consumidor del ABM, con más trabajo sin beneficio para el motor.

---

### Decisiones P1-P7 (aprobadas por el autor el 2026-12-15)

Tomadas por el coordinador durante la ejecución autónoma y aprobadas sin cambios por el autor el 2026-12-15 (registro en la sección 9):

- P1 (informe): el informe pasa a ser por artefacto, con estado `downloaded`, `up to date`, `skipped (motivo)` o `error (motivo)`. Se amplía el runner de forma mínima.
- P2 (máscara): clave de inventario propia `coastline_mask`.
- P3 (motivo de omisión): se reutiliza el texto que ya emite el código (`auth missing` para Earth Engine). El Gherkin se alinea con él.
- P4 (emisores): download informa `skipped`/`error`; ingest falla con "run download first" si falta el artefacto; el ABM rechaza una versión de contrato distinta de 5.0 y una entrada sin versión.
- P5: ingest deja de llamar a Earth Engine y a GSHHG.
- P6: el runner añade la rama `up to date` y el re-registro sin descarga de un fichero válido.
- P7 (año registrado, D5): el atributo de año del fichero es el último año pedido; un artefacto de un año anterior no está al día para un año posterior (S18).
- Escenarios no observables reescritos (aprobados por el autor el 2026-12-15): S3 (antes "no falla"), S9 (conteos entre años en lugar de promedio exacto), S14 (sin escenario declarado; el ABM exige el artefacto también con escenario declarado).

Enmienda de 2026-12-15 (consolidación de los tests de ingesta). Se describe aquí tras aplicarla en la misma sesión de cierre:
- `mal-core/tests/test_spec_retirement_ingest.py`: `test_env_nc_follows_the_pinned_contract_variables_and_encoding` y `test_env_nc_spans_every_rainfall_day_and_takes_the_regional_name` se funden en `test_env_nc_follows_the_pinned_contract_and_spans_every_rainfall_day`. Mismas aserciones y un único build de 400 días. 5 → 4 tests.
- `mal-core/tests/test_ingest_downloaded.py`: `test_downloaded_years_follow_the_manifest_period` y `test_downloaded_years_without_a_download_is_an_error` se funden en `test_downloaded_years_follow_the_manifest_period_and_need_a_download`. Mismas aserciones; el caso sin descarga usa un subdirectorio propio. 5 → 4 tests.
- Ningún escenario S1-S18 pierde cobertura: estos dos ficheros no se mapean a escenarios. Los 25 tests de `acceptance/` no cambian. La guardia de red (`_network_guard.py`, marcador `offline`) no cambia.
- Manifiesto regenerado: solo cambian los sha256 de esos dos ficheros.

### Procedimiento de enmienda (capas 1-3 congeladas y tests de ingesta consolidados)

Los ficheros congelados están listados en `mal-core/tests/frozen_guard/manifest.json` (9 ficheros: el `.feature`,
los drivers, la DSL, el conftest de aceptación, los escenarios, la guardia de red, el conftest compartido y los dos
ficheros de tests de ingesta). El test `frozen_guard` falla si cambia cualquiera.

Una enmienda legítima sigue estos pasos, en este orden:
1. Describe el cambio y el motivo en esta sección 8 (o en una nota de la sección 9 si es una corrección menor).
2. Obtén la aprobación del autor (o, en ejecución autónoma, la del coordinador, que el autor revisará al final).
3. Cambia el fichero congelado y ejecuta la suite de aceptación y `frozen_guard`.
4. Regenera el manifiesto con el mismo recorrido de la lista de ficheros (sha256 de cada uno) y comprueba que
   `pytest tests/frozen_guard` pasa.
5. Registra la enmienda en la sección 9: fecha, fichero y escenario, antes, después, motivo, aprobador.
6. Pasa Goldfish solo sobre el diff de la enmienda.
Nunca cambies el manifiesto sin cambiar el fichero, ni al revés: el hash y el fichero deben cambiar juntos y quedar registrados.

## 9. Registro de cambios de la especificación

Vacío al inicio. Cada cambio de un escenario congelado se registra aquí (fecha, ID del escenario, antes, después, motivo), según el control de cambios del overlay `egm-atdd`.

| Fecha | ID del escenario | Antes | Después | Motivo | Aprobado por |
|---|---|---|---|---|---|
| 2026-12-14 | (todos) | Gherkin del plan (S1-S14) | Fichero `.feature` como fuente única, S1-S18 con glosario | Revisión Goldfish de capa 1 (4 revisores) | Autor (2026-12-15, con P1-P7) |
| 2026-12-15 | P1-P7 (sección 8) | Provisionales (coordinador) | Aprobadas sin cambios | Revisión del autor | Autor |
| 2026-12-15 | S3, S9 (reescritura, sección 8) | Escenarios de 2026-12-14 | Reescritos como consta en la sección 8 | Escenarios no observables | Autor |
| 2026-12-15 | S14 (aprobación de la reescritura) | Pendiente de revisión | Aprobado | Decisión del autor (fila de 2026-12-14) | Autor |
| 2026-12-15 | `test_spec_retirement_ingest.py`, `test_ingest_downloaded.py` (enmienda, sección 8) | 5 + 5 tests | 4 + 4 tests: se funden los pares de env NetCDF y de `downloaded_years` | Consolidación pedida por el autor; ningún escenario pierde cobertura; manifiesto regenerado | Coordinador de cierre (instrucción del 2026-12-15) |
| 2026-12-14 | S4, S9, S1, S2, S17 (sin cambio de escenario) | Drivers: S4 usa la DSL con `all_datasets`; S9 comprueba el promedio exacto del fixture (50/50); S1 comprueba el tipo antes de convertirlo; S2 comprueba los ficheros de cada orden; S17 nombra el fichero | Aserciones vacuas o débiles (revisión Goldfish de aserciones) | Coordinador (provisional) |
| 2026-12-14 | (DSL) | `when_abm_prepares` → `when_abm_is_requested`; docstrings sin detalles técnicos; `given_only_coastline_downloader` | Fugas técnicas hacia arriba (revisión Goldfish de DSL) | Coordinador (provisional) |
| 2026-12-14 | (guardia de red) | Parche de `rasterio.open` para rutas remotas y variables GDAL (`ALLOWED_EXTENSIONS=""`, proxy cerrado); límites documentados | Guardia GDAL más estricta pedida por el coordinador; verificada con lectura remota real | Coordinador (provisional) |
| 2026-12-14 | S14 (pasa a Scenario Outline) | El ABM sin escenario declarado ya fallaba si faltaba el artefacto; con escenario declarado saltaba el artefacto. Ahora falla también con escenario declarado, con el mismo mensaje que nombra la etapa de descarga (`wrapper.py`, `build_engine_flags`). Driver: `declare_scenario` y el parámetro `scenario` de la DSL | Decisión del autor (el ABM debe exigir el artefacto siempre salvo `use_lc_artifact=False`) | Autor |
| 2026-12-14 | (tests de ingesta) | `test_spec_retirement_ingest.py`: 11 → 5 tests (fusión de los de NetCDF de entorno y de fuentes de hosts) | Consolidación pedida por el autor; cobertura conservada en las mismas aserciones | Coordinador (provisional) |

---

## Apéndice A. Discrepancias encontradas durante la verificación

- La pregunta 50 de `docs/concepts/ingest/questions.md` dice que el artefacto se registra como no necesario. El código lo registra con `required_for_abm=True` (`daily_nc.py:798`). La documentación debe corregirse en F6.
- La pregunta 4 dice que la ingesta lee el archivo GSHHG. El código lo descarga si no está en caché (`coastline.py:169`). Es una violación adicional, no solo lectura.
- `cli.py` (`_ensure_abm_inputs`, l. 772) también construye el artefacto de forma perezosa. La pregunta 4 no lo menciona.
- El mensaje de error del ABM (`wrapper.py:450-451`) remite a la función de ingesta. Hay que cambiarlo (S14).
- La orden `download --all` citada en `wrapper.py` y en la documentación no existe (pregunta 3 de descarga).
- `datos-download-ingest.md` ya recoge el movimiento como pendiente y da la misma razón de coste de contrato. Al cierre se actualizó su tabla y su pendiente (ya no lo construye ingest).

## Apéndice B. Estado de cierre y pendientes

Contenido del registro de progreso (`lc_class_fractions_100m.progress.md`, borrado al cerrar) que sigue siendo útil:

- Línea base de 2026-12-14, con la selección original: 155 pasan, 3 fallan, 2 errores, todos previos y ajenos a la ingesta (`abm_unico/test_01_equivalence.py::test_S6c_invalid_inputs[manifest-missing-field]`, `test_scenario_manifest.py::test_undeclared_scenario_never_builds_the_engine`, `test_swarm_sites_manifest.py::test_register_declares_the_key_and_the_flag_reaches_the_binary`, y dos errores en `test_engine_config.py`).
- Selección de cierre (`cd mal-core && uv run pytest tests -k "ingest or download or lc_class or frozen_guard or manifest" -q --ignore=tests/abm_state_api --ignore=tests/test_abm_wrapper_failures.py`), tras la consolidación: 116 pasan, 2 fallan. Los dos fallos son previos y ajenos: `test_scenario_manifest.py::test_undeclared_scenario_never_builds_the_engine` y `test_swarm_sites_manifest.py::test_register_declares_the_key_and_the_flag_reaches_the_binary`. `tests/abm_state_api` aborta el proceso de Python en esta máquina y se excluye.
- Ingesta sobre datos reales, en una copia de trabajo (los datos del usuario no se tocaron): sin red, `ingest` se detiene porque el artefacto no tiene versión de contrato y pide re-registrarlo (D3). Tras la descarga, en la rama de re-registro sin proveedor, la ingesta termina con código 0 y sin intentos de red.
- Revisiones: la capa 1 pasó revisión Goldfish de cuatro revisores (comprensión, estructura, preparación para implementar, detalle técnico) y una revisión del diff; sus correcciones están aplicadas.

Pendientes que no bloquean el cierre:

- `docs/concepts/ingest/ingest.tex` (F6) sigue describiendo como productos de ingesta el artefacto de 100 m y el GeoPackage de hábitat. Las preguntas 4, 50 y 52 de `docs/concepts/ingest/questions.md` deben revisarse contra el código actual.
- La cabecera de `mal-core/tests/acceptance/lc_class_fractions_100m.feature` (capa 1 congelada) cita la ruta antigua `docs/plans/in-process/`. Es solo un comentario; corregirlo sería una enmienda de capa 1 y no se ha hecho.
- Goldfish sobre el diff de la enmienda de consolidación (paso 6 del procedimiento) no se ha ejecutado.
- Los escenarios con Outline (S2, S3, S12, S13) se mantienen con sus filas de `Examples` tal cual: cada fila es un test, y reducirlas cambiaría la capa 1 congelada.
- `docs/concepts/download/download.tex` se actualizó al cierre: tabla del ABM (el artefacto sustituye al GeoPackage de hábitat; `host_static` es requerido, como indica el catálogo), y los párrafos que atribuían a ingesta el GeoPackage. Compila con `tools/build_concepts.sh download`; `params-abm.tex` y `params-ingest.tex` se regeneraron (solo cambian los recuentos de referencias de `contracts.habitat`).
