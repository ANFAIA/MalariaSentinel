# Contrato de la interfaz en directo (F1)

Fuente única para tres piezas que se construyen en paralelo: el backend Rust (`mal-ui/src-tauri`), el frontend
(`mal-ui/frontend`) y el driver de pruebas de interfaz (`mal-ui/tests/live/real_ui.py`). Si una pieza necesita cambiar
algo de aquí, lo dice en su informe; nadie lo cambia en silencio. Escenarios de referencia: L2, L3, L4, L5, L6, L7, L8…L13
del plan `docs/plans/in-process/abm-en-directo.md`.

## 1. Estados y avance

Estados de la simulación: `none | idle | running | pausing | paused | finished | failed`.

* `none`: no hay simulación (antes de lanzar, o tras un lanzamiento rechazado).
* `idle`: motor creado en el día 0, sin ejecutar (A1). Se puede leer y editar.
* `running`: el backend avanza **un día por llamada** a la ABI (`run_until` de `día+1`), lee el resumen y publica una
  actualización en cada límite de día (A3, D5 = a). Esto mantiene `stop`/cierre limitados a un día (L2).
* `pausing`: el usuario pidió pausa; se hace efectiva en el siguiente límite de día.
* `paused`: parada en un día completo D. `finished`: se llegó al último día. `failed`: el motor se rompió
  (`POPULATION_MAX` u otro); lleva `failed_day` y `reason` en palabras de dominio.

Una sola simulación a la vez (A5): lanzar con una activa se rechaza con motivo `a simulation is already active`.

## 2. Puente de configuración (decidido por el autor)

La ABI necesita un JSON de configuración. Al lanzar, el backend ejecuta **una vez** un subproceso y termina; no hay
sidecar vivo:

```
malariasim abm --print-engine-config --aoi <aoi> --year <y> --month <m> --seed <s> --days <d> [más flags de abm]
```

imprime en stdout el JSON de configuración que `malariasim abm` entregaría al motor (el mismo que `run_abm_from_manifest`
construye justo antes de `run_in_process`) y sale con código 0 sin ejecutar nada; los errores de opciones salen con código
distinto de 0 y un JSON `{"error":{"option":"<nombre>","message":"..."}}` en stdout. El formulario traduce las opciones a
los mismos flags. Opción avanzada añadida: `population_limit` (clave `max_population` del motor). Rutas de datos:
`--data-root`, por defecto `~/.cache/malariasentinel/data`.

## 3. IPC Tauri (frontend ⇄ backend)

Todas las respuestas son JSON. Errores: `{ "ok": false, "reason": "<frase de dominio>", "option": "<opcional>" }`;
éxito: `{ "ok": true, ... }`. Los motivos usan estas frases exactas: `a simulation is already active`,
`the day has passed`, `population limit exceeded`, `people cannot be removed`, `position outside the cell`.

Comandos (`invoke`):

| Comando | Argumentos | Respuesta |
|---|---|---|
| `launch` | `{options}` (ver §5) | `{ok, state:"idle"}` o error con `option` (L5) |
| `continue_run` | `{until?: int}` | `{ok}`; sin `until` corre hasta pausa o fin; con `until` termina `paused` en ese día; `until <= día actual` → `the day has passed` (L12) |
| `pause` | `{}` | `{ok}`; ya pausada/terminada: `{ok}` sin cambios y sin error (L13) |
| `get_state` | `{}` | `{state, day, days_total, options, summary?, history, failed_day?, reason?}` |
| `close` | `{}` | termina el avance y libera el motor en ≤ 10 s (L2) |

Evento `sim-update` (backend → frontend) en cada límite de día y en cada cambio de estado:
`{state, day, days_total, summary, history, map}` con `summary` = resultado de `read_summary` de la ABI
(`day, females, males, infectious, eggs, larvae, pupae, wet_pools, pools, pools_with_immatures, rain_mm,
temperature_c, moisture_z, transmission`) y `map` = `{rows, cols, cells:[{row, col, adults}]}` (F1 envía el mapa
completo; el recorte por vista llega en F4). `history` (F3) = los `summary` de los días completados, en orden, desde
el día 1 (vacío en el día 0); lo guarda el backend y lo devuelve también `get_state`, así una recarga de la página
recupera las series.

`read_summary` (F3, ABI `mal_abm_state` v1, campos añadidos): `rain_mm` y `temperature_c` = medias sobre las celdas
de tierra del día (la regla de la franja de clima del GIF; `null` si la malla no las trae), `moisture_z` = media de la
humedad pluvial `z` sobre las celdas pluviales (`null` si no hay ninguna), `transmission` = `null` sin modelo de
transmisión, o `{human_s, human_e, human_i, human_r, vector_i, bites}` del día.

## 4. DOM (D3 = b: ARIA + `data-*`)

El driver lee **solo** esto; ningún selector por clase CSS o texto.

| Elemento | Atributos |
|---|---|
| Formulario de lanzamiento | `<form aria-label="launch form">`; campos: `aria-label` = `region`, `year`, `month`, `seed`, `days`, `threads`, `seeding mode`, `transmission` (checkbox), `population limit`, `rollouts`, `gif` (el formulario ofrece los flags de `malariasim abm`; `rollouts`>1 y `gif` se admiten escribir pero se rechazan al lanzar, L5) |
| Botón lanzar | `<button aria-label="launch">` |
| Estado | `<div role="status" aria-live="polite" data-state="..." data-day="N" data-days-total="M">`; con `data-state="failed"` lleva además `data-failed-day="D"` (el día durante el cual falló el motor; los días completados son `data-day`) |
| Opciones mostradas | `<dl aria-label="options shown">` con un `<dd data-option="<nombre>" data-value="<valor>">` por opción |
| Controles | `<button aria-label="continue">`, `<button aria-label="pause">`, `<input aria-label="continue until day" type="number">` + `<button aria-label="continue until">`; un control no ofrecido lleva `disabled` **y** no se renderiza `data-offered`; uno ofrecido lleva `data-offered="true"` |
| Mapa | `<div role="grid" aria-label="map" data-rows="R" data-cols="C" data-day="N">` con `<div role="gridcell" data-row data-col data-adults>`; leyenda `<div aria-label="map scale" data-log="true">adults per cell</div>` (F3: las celdas de la malla completa; `data-day` = día que describe el mapa) |
| Resumen | `<dl aria-label="now summary">` con `<dd data-metric="females|males|infectious|eggs|larvae|pupae|wet_pools|pools|pools_with_immatures">` |
| Herramientas de edición | `<div aria-label="edit tools" data-offered?>` que contiene `<button aria-label="add">`, `"edit"`, `"remove"`, `"set constant"`; cada uno lleva `data-offered="true"` solo cuando el estado es `idle` o `paused` (si no, `disabled` y sin `data-offered`). En F1 solo se ofrecen: un clic no hace nada (la edición es F5) |
| Series (F3) | `<div aria-label="population series">` y `<div aria-label="weather series">`: en cada una, `<p data-no-days="true">` si no hay días completados, o un `<li data-day="D">` por día. Población: `data-adults`, `data-eggs`, `data-larvae`, `data-pupae`; clima (últimos 90 días): `data-rain`, `data-temperature`, `data-moisture` (sin atributo si es `null`). Escala: `<div aria-label="population scale" data-log="true">` (cada barra de `li` se dibuja en escala log) |
| Series de transmisión (F3) | solo con transmisión activa: `<div aria-label="SEIR series">` (`li`: `data-s`, `data-e`, `data-i`, `data-r`), `<div aria-label="bites per day series">` (`data-bites`), `<div aria-label="infectious vectors series">` (`data-infectious-vectors`). Sin transmisión, no están en la página |
| Aviso de error | `<div role="alert" data-reason="..." data-option="...">` presente solo si hay error visible |
| Reglas de actualización | Cada acción (lanzar, continuar, pausar) quita el `alert` anterior antes de empezar; `status`, `summary` y `map` se actualizan en la misma tarea de DOM al llegar un `sim-update` |
| Cierre | la ventana se cierra por el evento de cierre de Tauri (no solo al terminar la sesión WebDriver) |

## 5. Opciones de lanzamiento (forma)

`{region, year, month, seed, days, threads, seeding_mode, enable_transmission, population_limit, n_rollouts, gif}` (el
formulario puede ofrecer más flags de `malariasim abm`; estos son los que usan los escenarios de F1). Opciones por defecto
del formulario = las de `malariasim abm`. `options_shown` devuelve el mismo diccionario con los valores efectivos.
