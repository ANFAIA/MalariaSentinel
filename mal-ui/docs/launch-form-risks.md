# Riesgos del formulario de lanzamiento (mal-ui)

Auditoría de las 51 opciones del formulario (11 básicas y 40 avanzadas): las 49 flags de `malariasim abm` (`--aoi` es
`region`) más `threads` y `population_limit`, que son claves del motor. Incluye las interacciones entre ellas y las rutas
de error hasta la interfaz. Rama `sim/L-form`.

**Decisión del autor aplicada**: la validación vive en un solo sitio, el comando
(`mal-core/src/mal_core/abm/option_rules.py`, función `check_option_values`, llamada desde `build_engine_flags`). El lote,
`--print-engine-config` y la app en vivo rechazan el mismo valor con el mismo mensaje que nombra la opción. El formulario
refleja esas reglas (`options.ts`, `valueFault`) para avisar antes de lanzar; `malariasim abm --print-option-rules` exporta
las reglas en JSON (`mal-ui/frontend/src/option-rules.json`) y dos pruebas impiden que divergan.

Leyenda de la columna **antes / después**: *antes* = comportamiento de la rama antes de esta auditoría (formulario y
`--print-engine-config`; el lote se indica cuando difiere); *después* = con los cambios. "Motor" = lo que hace el motor
C++ (`run_config.cpp`) con el valor, comprobado en ejecuciones reales de lote de 1 y 10 días.

## 1. Opciones

Tipo y rango del motor (`run_config.cpp`) frente al formulario y al comando. "Sin rango" = el motor acepta cualquier
número (incluidos negativos, `NaN` e infinitos).

| Opción (etiqueta) | Riesgo (tipo, rango, comportamiento) | Antes | Después |
|---|---|---|---|
| `region` (texto, `--aoi`) | Slug del catálogo o manifiesto. Mayúsculas (`Ghana`) no existen. | El formulario solo exige que no esté vacío. El comando lo nombra: `region`. | Sin cambio: el comando lo nombra `region`. El formulario lo deja al comando. |
| `year` (entero) | Motor 1900–2200; formulario 1900–2100. Un año sin datos. | El comando aceptaba `1000` en `--print-engine-config` y lo nombraba `data root` (equivocado). | Regla 1900–2100 en comando y formulario. Un año sin datos se nombra `year` (antes `data root`). |
| `month` (entero) | Motor 1–12. | `--print-engine-config` aceptaba `0` y `13`; el lote los rechazaba en el motor. | Regla 1–12 en comando y formulario, antes del motor. |
| `seed` (entero) | Motor 0 a 2147483647. | El formulario no tenía límites: `-1` y `3000000000` se enviaban; el motor rechazaba al crear el motor, sin opción (`option: null`). | Regla 0–2147483647 en comando y formulario. |
| `days` (entero) | Motor 1–731. | Ya validado en formulario y comando. | Igual, con la redacción única: `days must be a whole number from 1 to 731`. |
| `threads` (entero; clave del motor) | Motor 0–4096 (0 = automático). El comando no tenía flag. | No llegaba al comando: el puente lo ponía después (`apply_engine_overrides`), sin validar. Un valor fuera de 0–4096 llegaría al motor (según el código, lo rechazaría al crearlo, sin opción; no probado). Divergencia de defecto: el formulario fija 1, el lote usa automático (0). | Flag `--threads` con regla 0–4096 en comando y formulario (`0 = automático`). **Defecto sin cambiar**: el formulario sigue en 1 (contrato §5) y el lote en automático. Decisión pendiente del autor. |
| `seeding_mode` (enumeración) | Motor: `random-viable`, `uniform`, `explicit`, `host-weighted`. Alias no aceptados. | El formulario solo ofrecía sugerencias (`datalist`): `banana` se enviaba y lo rechazaba el comando, nombrado. | Enumeración obligatoria en formulario y comando, con la misma frase: `seeding mode must be one of ...`. |
| `enable_transmission` (interruptor) | Sin rango. | Sin riesgo. | Sin cambio. |
| `population_limit` (entero; clave `max_population`) | Motor 0–9e18; 0 = sin límite. | No era flag. Según el código del puente (`as_i64()`), un valor mayor que `i64::MAX` se descartaba en silencio (sin límite; no probado). Negativos los rechazaba el formulario. | Flag `--population-limit` con regla 0–9e18 en comando y formulario; el valor llega a `max_population`. |
| `n_rollouts` (`rollouts`, entero) | En directo solo 1 (`refused_live`). Lote: conjunto de réplicas. | `--print-engine-config` aceptaba `0`; el lote con `0` ejecutaba un rollout sin aviso. | Regla ≥ 1 en comando (lote y directo) y formulario. Más de 1 sigue rechazado en directo, nombrado. |
| `gif` (interruptor) | En directo no disponible (`refused_live`). | Sin cambio. | Sin cambio. |
| `bbox` (texto `W,S,E,N`) | Cuatro números, W < E, S < N. | El formulario no validaba. `1,2,3` lo rechazaba el motor en lote (nombrado) y en directo fallaba sin opción. | Gramática en comando y formulario, nombrada `bbox`. |
| `data_root` (texto) | Carpeta con el manifiesto del AOI. | Ruta inexistente: `No env data found` nombrado `data root`. | Sin cambio (correcto). |
| `scenario` (texto) | Id declarado en el manifiesto (`scenario:<id>`). | Id no declarado: nombrado `data root` (equivocado). | Nombrado `scenario`. No probado: escenario con `seed`/`days` distintos (el motor lo exige). |
| `snapshot_every` (entero) | Motor 0–1e9. | Negativos aceptados en `--print-engine-config`; el lote los rechazaba en el motor (nombrado). Formulario sin límites. | Regla 0–1e9 en comando y formulario. |
| `cohort_log` (texto, no en directo) | Ruta de salida. | Rechazado en directo salvo por defecto. | Sin cambio. |
| `timeout` (entero, no en directo) | Segundos de límite. Negativos no probados. | Rechazado en directo salvo por defecto. | Sin cambio. Negativos: no probado. |
| `output_dir` (texto, no en directo) | Carpeta de salida. | Una ruta que no se puede crear (un fichero en su lugar) daba un traceback de Python en lote (`NotADirectoryError`). | Se nombra `output dir` (prueba en `test_abm_option_rules.py`). |
| `gif_every` (entero, no en directo) | Motor 1–100000. | Sin límites en el formulario; el comando no validaba el rango (lo hacía el motor, en lote). | Regla 1–100000 en comando y formulario. |
| `gif_fps` (entero, no en directo) | Motor 1–120. | Sin límites en el formulario. | Regla 1–120 en comando y formulario. |
| `gif_max_width` (entero, no en directo) | Motor 1–8192. | Sin límites en el formulario. | Regla 1–8192 en comando y formulario. |
| `compile` / `clean` (interruptores, no en directo) | Compilar el motor. | Rechazados en directo salvo por defecto. | Sin cambio. |
| `worktree` (texto, no en directo) | Ruta de worktree. Ruta inexistente no probada. | Rechazado en directo salvo por defecto. | Sin cambio. |
| `debug` (interruptor, no en directo) | Escribe Parquet por día. | Rechazado en directo salvo por defecto. | Sin cambio. |
| `seed_adults_per_patch` (entero) | Motor 0–1e9. | Formulario con mínimo 0 y sin máximo; el comando aceptaba negativos. | Regla 0–1e9 en comando y formulario. |
| `seed_immatures_per_patch` (entero) | Motor 0–1e9. | Igual que la anterior. | Regla 0–1e9 en comando y formulario. |
| `host_seeding_radius_km` (decimal) | Motor: > 0 (1e-12 a infinito). | El formulario aceptaba `0` (mínimo 0) y el motor lo rechazaba al lanzar, sin opción. | Mínimo 1e-12 en comando y formulario (`a number at least 1e-12`). |
| `n_detections` (entero) | Motor 0–1e9. | `-1` aceptado en `--print-engine-config`; el lote lo rechazaba en el motor. | Regla 0–1e9 en comando y formulario. |
| `n_adults_per_detection` (entero) | Motor 0–1e9. | Igual. | Regla 0–1e9 en comando y formulario. |
| `n_larvae_per_detection` (entero) | Motor 0–1e9. | Igual. | Regla 0–1e9 en comando y formulario. |
| `detection_points` (texto `lat,lon;...`) | Motor: una **lista** de pares `[lat, lon]`. | **El modo explícito no funcionaba**: el comando pasaba el texto y el motor fallaba (`must be an array of [lat, lon] pairs`). Con `explicit` y sin puntos, el comando aceptaba y el motor fallaba al lanzar. | El comando convierte el texto en pares (prueba de extremo a extremo en lote, 10 ficheros de salida). Texto malformado: regla nombrada. `explicit` exige puntos: `detection points must have at least one point ...`. |
| `detection_radius_km` (decimal) | Motor > 0. | Igual que `host_seeding_radius_km`. | Mínimo 1e-12 en comando y formulario. |
| `transmission_snapshot_every` (entero) | Motor: sin rango (-∞ a ∞). Negativos aceptados en silencio. | Negativos aceptados (comando y motor). | Regla ≥ 0 en comando y formulario. |
| `human_seeding_mode` (enumeración) | Motor: `random-viable`, `explicit`, `uniform-legacy`, `none`. | El comando no validaba (`banana` pasaba en `--print-engine-config`); el motor lo rechazaba en lote, nombrado. | Enumeración en comando y formulario. `explicit` exige focos (ver `human_foci_coords`). |
| `human_outbreak_day` (entero) | Motor: sin rango (-∞ a ∞). | Negativos aceptados; el brote no se retrasa (observado: igual que la línea base). | Regla ≥ 0. |
| `human_outbreak_foci` (entero) | Motor: sin rango. Formulario ≥ 0. | Negativos aceptados por el comando y el motor. | Regla ≥ 0 en comando y formulario. |
| `human_outbreak_cases` (decimal) | Motor: sin rango. Negativos dan un brote sin casos. | **Silencioso**: `-4` ejecutó 10 días con 0 humanos infectados (la línea base tiene 150). | Regla ≥ 0 en comando y formulario. |
| `human_min_cell_pop` (decimal) | Motor: sin rango. | Negativos aceptados en silencio. | Regla ≥ 0 en comando y formulario. |
| `human_foci_coords` (texto `r,c:N;...`) | Gramática del motor (`parse_explicit_foci`): tokens malformados se descartan sin aviso. | **Silencioso**: `xx` con `explicit` no infectó a nadie y no hubo error. | Gramática en comando y formulario, nombrada. Celdas fuera de la malla: siguen descartándose en el motor (la malla solo se conoce con los datos). |
| `human_cluster_radius_km` (decimal) | Motor ≥ 0. | `-1` aceptado en `--print-engine-config`; el lote lo rechazaba en el motor. | Regla ≥ 0 en comando y formulario. |
| `human_outbreak_min_density` (decimal) | Motor ≥ 0. | `-1` aceptado en silencio. | Regla ≥ 0 en comando y formulario. |
| `human_cluster_max_core_pop` (decimal) | Motor ≥ 0. | `-1` aceptado en silencio. | Regla ≥ 0 en comando y formulario. |
| `initial_human_prevalence` (decimal, probabilidad) | Motor: sin rango; es una fracción (0 a 1). | `-2` aceptado. `NaN` se imprimía como `NaN` en el JSON (no es JSON válido: el puente no lo lee). | Regla 0–1 en comando y formulario. |
| `initial_vector_infected_frac` (decimal, probabilidad) | Motor: sin rango; fracción 0 a 1. | `1.7` aceptado. | Regla 0–1 en comando y formulario. |
| `beta_hv` (decimal, probabilidad) | Motor: sin rango. Se usa como probabilidad en `rng < beta_hv * prev` (`mosquito_submodel.cpp:122`). | `1.5` aceptado: toda picadura infecta. `NaN` aceptado: la comparación es falsa, nadie se infecta, sin aviso; `inf` también aceptado. El motor corría igual que la línea base en 10 días: el efecto no se ve en corridas cortas. | Regla 0–1 en comando y formulario. |
| `beta_vh` (decimal, probabilidad) | Motor: sin rango. Igual que `beta_hv` (`transmission.cpp:484`). | `2` aceptado. | Regla 0–1 en comando y formulario. |
| `human_incubation_days` (entero) | Motor 1–1e6. | `0` aceptado por el comando; el lote lo rechazaba en el motor. | Regla 1–1e6 en comando y formulario. |
| `human_infectious_days` (entero) | Motor 1–1e6. | `-2` aceptado por el comando. | Regla 1–1e6 en comando y formulario. |
| `enable_immunity` (interruptor) | Sin rango. | Sin riesgo. | Sin cambio. |
| `immunity_duration_days` (entero) | Motor 1–1e6. | `0` aceptado por el comando. | Regla 1–1e6 en comando y formulario. |

## 2. Interacciones entre opciones

| Interacción | Riesgo | Antes | Después |
|---|---|---|---|
| `seeding_mode explicit` ↔ `detection_points` | Sin puntos el motor no arranca; con texto, el motor no lo acepta. | Fallo al lanzar, sin opción; el modo explícito no funcionaba. | Regla cruzada nombrada; texto convertido a pares. |
| `human_seeding_mode explicit` ↔ `human_foci_coords` | Sin focos no hay brote: la corrida termina sin infectados. | Silencio (0 infectados). | Regla cruzada nombrada. |
| `transmission` apagada ↔ `beta_*`, focos, inmunidad | Las reglas se aplican aunque la transmisión esté apagada (el valor no se usa, pero queda registrado). | Igual que ahora sin validar. | Sin cambio: un valor fuera de rango se rechaza aunque no se use. Decisión: coherente con "un solo sitio". |
| `n_rollouts > 1` ↔ `gif` | Dos cosas que solo el lote hace. | Rechazados en directo, nombrados. | Sin cambio. |
| `gif` ↔ `output_dir` | El GIF escribe en `output_dir`. | `output_dir` solo en lote y solo con su defecto en directo. | Sin cambio. |
| `scenario` ↔ `seed`/`days` | El escenario exige la misma semilla y días. | Lo exige el motor (no nombrado). | No probado; sin cambio. |
| `bbox` ↔ región del catálogo | Un `bbox` del formulario sustituye el del catálogo. | Sin validación de coherencia. | Sin cambio (se valida la forma, no la coherencia con la región). |

## 3. Riesgos transversales (rutas, red, errores, defectos)

| Riesgo | Antes | Después |
|---|---|---|
| Ruta de datos inexistente o sin datos del año | Nombrado `data root` (correcto) o `year` en el caso de año sin datos (equivocado). | `data root` y `year` nombrados. |
| Región inexistente | Nombrada `region`. El mensaje está en castellano y las reglas en inglés (mezcla de idiomas). | Sin cambio en el idioma: decisión pendiente. |
| Salida no creable | Traceback en lote. | Nombrada `output dir`. |
| Error al crear el motor | `option: null`: el campo no se marca. | El puente extrae la clave de `config: '<clave>'` del mensaje del motor y la usa como opción (`engine_option`, prueba en `backend.rs`). |
| Valor que el formulario no puede enviar (`1.5` en días, desde el comando directamente) | El comando imprime un error de uso de typer (no JSON); el puente lo muestra como "printed no JSON". | Sin cambio: el formulario nunca envía esos valores (lo impide `parseForm`). |
| Lanzar dos veces seguidas | Ya protegido (`launching`, "a simulation is already active"). | Sin cambio. |
| Red | La app no usa red: el motor y los datos son locales. | Sin cambio. |
| Defectos del formulario frente al comando | Botón lanzar sin aviso junto al campo: el aviso solo iba arriba. | Aviso junto al campo (`span.field-error`, `aria-describedby`, `aria-invalid`) y un único `role=alert` (contrato §4, solo añadido). |
| Opciones "no en directo" | Listas iguales en `config.rs` y en `options.ts` (con prueba). | Sin cambio. |

## 4. Pruebas de comportamiento realizadas (antes del cambio)

- `--print-engine-config` con unos 60 valores inválidos (`probe.py`, casos en el scratchpad): el comando aceptaba la
  mayoría (probabilidades fuera de [0,1], NaN, negativos, `month` 0 y 13, `seed` fuera de rango, ...).
- Lote de 1 día (motor compilado con `malariasim abm --compile`): los rechazos del motor eran correctos y nombrados
  (`'seed' = -1 is out of range`, `'month' = 13 ...`), pero `beta_hv` 1.5 / NaN / inf, `human_outbreak_cases` -4,
  `human_outbreak_day` -3 y `n_rollouts` 0 corrían sin error.
- Lote de 10 días: `beta_hv` NaN y 1.5 idénticos a la línea base en 10 días (el efecto no se ve; la comparación en
  `rng < p` es la causa); `human_outbreak_cases` -4: 0 infectados, silencioso.
- `--seeding-mode explicit --detection-points ...` en lote: fallo del motor (texto en vez de lista). Corregido.
- `--human-seeding-mode explicit --human-foci-coords xx`: 0 infectados, sin error.

## 5. Qué queda (sin resolver, o decisión del autor)

1. **Defecto de `threads`**: el formulario fija 1 hilo (contrato §5); el lote usa automático (0). Decidir si el formulario
   pasa a automático.
2. **Idioma de los mensajes**: las reglas nuevas están en inglés (como el resto del formulario); los mensajes de datos y
   de AOI siguen en castellano.
3. **Celdas de focos fuera de la malla** se descartan en el motor sin aviso: solo se conoce la malla con los datos.
4. **Puntos explícitos fuera del hábitat**: se ajustan al hábitat más cercano (`detection_radius_km`) sin aviso; la regla
   solo valida la forma.
5. **Escenario con `seed`/`days` distintos**: lo exige el motor, sin opción nombrada; no probado.
6. **Valores negativos de `timeout` y ruta de `worktree`/`cohort_log`**: no probados.
7. **Coherencia `bbox` con la región** y rangos de latitud/longitud de `bbox` fuera de la Tierra: el motor no los comprueba.
8. **Año**: el formulario limita a 2100 y el motor admite 2200 (el formulario es más estricto, a propósito).

## 6. Pruebas que fallan antes y después (no relacionadas con este cambio)

- `mal-core/tests/test_abm_wrapper_failures.py`: 7 fallos (falta `runs/synthetic/accra-synth-10x10`, dato generado que no
  está en el repositorio). Igual antes y después.
- `mal-core/tests/abm_state_api/`: aborta el proceso (`Fatal Python error: Aborted`) al crear el motor en el Mac. Igual antes
  y después; se excluye de las ejecuciones de este cambio.
