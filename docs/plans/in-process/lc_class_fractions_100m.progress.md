# Registro de progreso: lc_class_fractions_100m (EGM + ATDD)

Plan vivo: `docs/plans/in-process/lc_class_fractions_100m.md`.
Capa 1 (escenarios): `mal-core/tests/acceptance/lc_class_fractions_100m.feature`.
Línea base de la suite (antes de cualquier cambio, rama `sim/P-lc`):
`uv run pytest tests -k "download or ingest or manifest or spec_retirement or lc_class or frozen" -q`
con `--ignore=tests/abm_state_api --ignore=tests/test_abm_wrapper_failures.py`:
155 passed, 3 failed, 2 errors. Fallos previos, no relacionados con la ingesta:
`abm_unico/test_01_equivalence.py::test_S6c_invalid_inputs[manifest-missing-field]`,
`test_scenario_manifest.py::test_undeclared_scenario_never_builds_the_engine`,
`test_swarm_sites_manifest.py::test_register_declares_the_key_and_the_flag_reaches_the_binary`,
y 2 errores en `test_engine_config.py::test_a_world_next_to_a_world_describing_key_names_both`.

## Decisiones del autor (aprobadas)
- D1: máscara costera GSHHG como salida propia de download (S6, S7).
- D2: opción A (credenciales ausentes = omitido con informe, código 0) (S4).
- D3: no migrar automáticamente. Ingest y ABM rechazan entradas sin `contract_version` (S12, S13). Download re-registra un fichero válido (S15) o lo reconstruye (S16).
- D4: contrato `habitat` se mantiene en 5.0.
- D5: registro estático por área, promedio de años, año registrado = el mayor.

## Fases
- Capa 1: escritura del `.feature` (S1-S17) y revisión Goldfish (4 revisores en paralelo: comprehension, structural, implementation-readiness, codebase-details). Estado: en curso.

## Estado tras la revisión Goldfish de capa 1: NO CONGELADA
Revisores: comprehension, structural, implementation-readiness, codebase-details (haiku).
Bloqueos abiertos:
- Código actual incumple: S3 (ingest no falla si falta la entrada; construye por EE o avisa), S2/S17 (ingest llama a EE y GSHHG; "sin red" no es simulable sin cambiar ingest), S8/S15 (runner sin rama "up to date" ni re-registro sin descarga), S14 (ABM no falla con scenario definido y use_lc_artifact=None), S13 (ni ABM ni ingest comprueban contract_version).
- Informe: solo ok/skipped/error por downloader; S5 pide "failed"; S1/S6/S7/S8 piden estados por artefacto que no existen.
- Texto de razón: el código dice "auth missing", no "credentials missing".
- Clave de inventario de la máscara costera sin nombrar.
- "Año registrado" (S9) no observable: los estáticos se registran con year=None.
- Glosario ausente (valid, up to date, static, artefact, coastline mask, land/water/sea); S10/S11 sin orden download; S9 "at most 100" debe ser entero exacto.
- Huecos: entrada sin versión en ingest, ABM con versión 4.0, entrada sin fichero, S8 con otro año.
- Aplicado: solo la corrección de S4 (sin proveedor, resumen, código 0). El resto de correcciones NO está aplicado.
Decisiones que necesita el autor antes de congelar: esquema de informe por artefacto; nombre de la clave de máscara; texto exacto de la razón; qué componente emite cada error; confirmar que ingest deja de llamar a EE.

## Estado final (ejecución autónoma, coordinador)
- Capa 1: congelada con la etiqueta `atdd-layer1-frozen-lc-class-fractions` (commit `ea459f5`). Revisada por Goldfish: 4 revisores + 2 revisores del diff + 1 revisión estructural; sus correcciones están aplicadas (glosario, S2/S3 como Outline, S5-S7 coherentes, S12/S13 para ingest y ABM, S17-S18 nuevos).
- Decisiones P1-P7 del coordinador: documentadas en plan sección 8 (provisionales).
- Capas 2-3: `mal-core/tests/acceptance/` (drivers, DSL, 24 casos que cubren S1-S18), `mal-core/tests/_network_guard.py` (guardia de red, marcador `offline` aplicado a los tests que ejecutan ingest o download), `mal-core/tests/frozen_guard/` (sha256 de la capa 1-3, con test de la propia guardia de red).
- Capa 4: `mal-core/src/mal_core/download/lc_class_100m.py` (máscara `coastline_mask`, artefacto, rama `up to date` y re-registro, informe por artefacto); `runner.py` integra el paso; `ingest/env.py` y `cli.py` ya no construyen el artefacto ni llaman a Earth Engine/GSHHG; `require_lc_artefact` valida entrada, versión y fichero; `abm/wrapper.py` usa la misma comprobación; `daily_nc.py` pierde `build_lc_class_fractions_100m`; catálogo y `contracts.yaml` apuntan al productor de descarga.
- Pruebas: selección del autor 181 pasan (línea base 155 + 26 nuevas). Fallos previos sin cambios: 3 fallos y 2 errores (ver línea base).
- Ingesta real: sobre una copia en el scratchpad, `malariasim ingest` sin red: el artefacto de los datos reales no tiene versión de contrato, así que la ingesta se detiene con el mensaje de re-registro (D3). Tras la descarga (rama S15 sobre la copia: validó, sin proveedor) la ingesta termina con código 0 y 0 intentos de red. Los datos del usuario no se modificaron.
- Pendiente: documentos narrativos `download.tex` (tabla de salidas) y calibración `mobility_2d/README.md` aún mencionan el constructor antiguo; revisión del autor de P1-P7; consolidación de tests de ingesta (no se fusionó ninguno).
