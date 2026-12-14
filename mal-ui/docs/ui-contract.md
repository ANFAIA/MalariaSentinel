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
| `set_view` | `{rows: [r0, r1], cols: [c0, c1]}` (intervalos cerrados, base 0, recortados al mapa; `lo > hi` = vista vacía) | `{ok}`. Fija la vista: a partir de ahí cada `sim-update` lleva solo las celdas de la vista (L18, L22). Con exactamente una celda, lleva sus individuos; si la simulación avanza, llegan en el siguiente límite de día (L23-L25). La vista persiste entre lanzamientos |
| `get_state` | `{}` | `{state, day, days_total, options, summary?, history, failed_day?, reason?, changes}` |
| `close` | `{}` | termina el avance y libera el motor en ≤ 10 s (L2) |
| `set_constant` | `{path, value}` (`path` como en la ABI; `species.active.<x>` es la especie activa) | `{ok}`; en idle o paused. Rechazo: `{ok:false, reason}` con el motivo de §3 de la ABI (L36). Un valor fuera de [0, 1] en una supervivencia diaria (`*daily_survival`) se rechaza con `the value is not valid: <motivo>` (L36, L42). Aceptado: entrada `constant` en `changes` (L42). Constante de la transmisión sin modelo de transmisión: `the constant cannot be changed now: ...` |
| `add_mosquitoes` | `{cell:[row,col], positions:[[fx,fy],...], sex:"female"\|"male"}` | `{ok}`: un mosquito por posición, en la celda (`col+fx`, `row+fy` de la celda, `fy` desde el borde norte; fracciones en [0,1)). Una acción = una entrada `mosquito` en `changes` con el número añadido (L37, L42). Si el motor rechaza a mitad, quedan los añadidos antes y la entrada dice cuántos (`value`). Posición fuera de la celda: `position outside the cell`; límite: `population limit exceeded` (L46) |
| `add_pools` | `{cell:[row,col], positions:[[fx,fy],...]}` | `{ok}`: una charca por posición, colocada como `add_mosquitoes`; área fija de la interfaz (25 m²). Una acción = una entrada `pool` en `changes` con el número añadido (L41) |
| `remove_individual` | `{kind:"mosquito"\|"person"\|"pool", id}` | `{ok}`: quita el individuo. Una entrada en `changes` (`kind` = el tipo, `target:"remove"`, `value` = id) (L38). Una persona no se puede quitar: `people cannot be removed` (L40) |
| `edit_individual` | `{kind:"person", id, changes:{state}}`; `state` = `susceptible\|exposed\|infectious\|recovered` | `{ok}`: cambia el estado de la persona (la ABI lo escribe en castellano; la interfaz traduce). Una entrada en `changes` (`kind:"person"`, `target:"state=<estado>"`, `value` = id) (L39). Estado no válido: `the state is not valid` |

Evento `sim-update` (backend → frontend) en cada límite de día y en cada cambio de estado:
`{state, day, days_total, summary, history, map, individuals}` con `summary` = resultado de `read_summary` de la ABI
(`day, females, males, infectious, eggs, larvae, pupae, wet_pools, pools, pools_with_immatures, people, rain_mm,
temperature_c, moisture_z, transmission`; siempre del territorio completo) y `map` = `{rows, cols, cells:[{row, col, adults}]}`:
`rows` y `cols` son las dimensiones del territorio y `cells` solo las celdas de la vista (F4). `individuals` es `null`
salvo con una sola celda en vista:
`{cell: [r, c], mosquitoes: [{id, sex, age, gonotrophic_state, infection_state, position: [x, y], cell}],
people: [{id, cell, state}], pools: [{id, cell, habitat, wet, eggs, larvae, pupae}]}` (`state` de la persona:
`susceptible|exposed|infectious|recovered`, traducido desde la ABI). `age` son días; las personas y las
charcas son las de la celda (`read_in_cells`); solo mosquitos adultos. `history` (F3) = los `summary` de los días completados, en orden, desde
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
| Estado | `<div role="status" aria-live="polite" data-state="..." data-day="N" data-days-total="M" data-edits="K">`; con `data-state="failed"` lleva además `data-failed-day="D"` (el día durante el cual falló el motor; los días completados son `data-day`). `data-edits` cuenta las ediciones (constante o adición) que el backend ha contestado: el driver espera a que suba |
| Opciones mostradas | `<dl aria-label="options shown">` con un `<dd data-option="<nombre>" data-value="<valor>">` por opción |
| Controles | `<button aria-label="continue">`, `<button aria-label="pause">`, `<input aria-label="continue until day" type="number">` + `<button aria-label="continue until">`; un control no ofrecido lleva `disabled` **y** no se renderiza `data-offered`; uno ofrecido lleva `data-offered="true"` |
| Mapa | `<div role="grid" aria-label="map" data-rows="R" data-cols="C" data-day="N" data-mode="individuals\|aggregates">` con `<div role="gridcell" data-row data-col data-adults>` (solo las celdas de la vista; `data-mode` es `individuals` con una sola celda); leyenda `<div aria-label="map scale" data-log="true">adults per cell</div>`. En modo añadir (ver herramientas) el mapa lleva `data-zoomed="true"` y solo contiene la celda elegida |
| Zoom | `<div aria-label="zoom controls">` con `<input aria-label="zoom rows from\|zoom rows to\|zoom columns from\|zoom columns to" type="number">` (base 0, extremos incluidos), `<button aria-label="zoom">` y `<button aria-label="zoom out">`. Siempre disponible (también con la simulación en marcha). Pedir un zoom no válido muestra `role="alert"` |
| Individuos de la celda | `<section aria-label="individuals" data-row data-col>` solo con una celda en vista y `individuals` recibido; `<p data-no-mosquitoes>` si no hay mosquitos; `<ul aria-label="mosquitoes">`, `"people"`, `"pools"` con un `<li data-kind="mosquito\|person\|pool" data-id="…">` por entrada (mosquito: `data-sex`, `data-age`, `data-gonotrophic-state`, `data-infection-state`; charca: `data-habitat`, `data-wet`, `data-eggs`, `data-larvae`, `data-pupae`). Cada mosquito lleva `<button aria-label="open" data-kind="mosquito" data-id="…">`. F5/F6 (en idle o paused): cada individuo lleva `<button aria-label="remove" data-kind data-id>`; cada persona (`li` con `data-state`) lleva además `<select aria-label="state" data-kind="person" data-id>` con las cuatro opciones; cambiarla edita a la persona (L39). Quitar una persona se rechaza (L40) |
| Detalle de un individuo | `<section aria-label="individual detail" data-kind data-id>` tras abrir un mosquito; `<dd data-field="id\|sex\|age\|gonotrophic_state\|infection_state\|position\|cell" data-value="…">` |
| Resumen | `<dl aria-label="now summary">` con `<dd data-metric="females|males|infectious|eggs|larvae|pupae|wet_pools|pools|pools_with_immatures|people">` |
| Herramientas de edición | `<div aria-label="edit tools" data-offered?>` que contiene `<button aria-label="add">`, `"edit"`, `"remove"`, `"set constant"`; cada uno lleva `data-offered="true"` solo cuando el estado es `idle` o `paused` (si no, `disabled` y sin `data-offered`). F5: `set constant` abre el formulario de constantes y `add` el de añadir; `edit` y `remove` se ofrecen pero no hacen nada por sí solos: las ediciones de un individuo están en su propia fila de la lista (ver "Individuos de la celda") |
| Formulario de constantes | `<form aria-label="constant form" hidden>` (visible tras `set constant`) con `<input aria-label="constant">` (ruta del motor), `<input type="number" aria-label="value">` y `<button type="submit" aria-label="apply constant">`. Un valor vacío o no numérico se rechaza en la interfaz (`a number is required`) |
| Formulario de añadir | `<form aria-label="add form" hidden>` con `<select aria-label="kind">` (`mosquito` o `pool`), `<select aria-label="sex">` (`female`/`male`; oculto con `pool`, que no tiene sexo), `<button aria-label="cancel add">`, `<button aria-label="confirm add">`. Con una celda elegida: `<div aria-label="placement" data-row data-col hidden>` es un marco de tres por tres celdas cuyo centro es `<div aria-label="placement cell">` (la celda). Un clic dentro de la celda añade una posición; uno fuera lo refuta la interfaz con `position outside the cell` (no llega al backend). `<ol aria-label="pending positions">` lista las posiciones con `<li data-fx data-fy>`. Confirmar sin posiciones: `a position is required`. Elegir la celda: un clic en `role="gridcell"` del mapa completo |
| Cambios | `<ol aria-label="changes">` con un `<li data-day data-kind data-target? data-value>` por cambio aceptado, en orden (L42). `kind` es `constant`, `mosquito`, `pool`, `person` o el tipo del individuo quitado (`target` = `remove`, `value` = id) o editado (`target` = `state=<estado>`, `value` = id) |
| Series (F3) | `<div aria-label="population series">` y `<div aria-label="weather series">`: en cada una, `<p data-no-days="true">` si no hay días completados, o un `<li data-day="D">` por día. Población: `data-adults`, `data-eggs`, `data-larvae`, `data-pupae`; clima (últimos 90 días): `data-rain`, `data-temperature`, `data-moisture` (sin atributo si es `null`). Escala: `<div aria-label="population scale" data-log="true">` (cada barra de `li` se dibuja en escala log) |
| Series de transmisión (F3) | solo con transmisión activa: `<div aria-label="SEIR series">` (`li`: `data-s`, `data-e`, `data-i`, `data-r`), `<div aria-label="bites per day series">` (`data-bites`), `<div aria-label="infectious vectors series">` (`data-infectious-vectors`). Sin transmisión, no están en la página |
| Aviso de error | `<div role="alert" data-reason="..." data-option="...">` presente solo si hay error visible. Motivos de edición (F5): los de §3 y `the value is not valid: <motivo del motor>`, `the constant cannot be changed now: <motivo del motor>`, `the simulation is running`, `the sex is not valid`, `the cell is outside the map`, `the state is not valid`, `the kind is not valid`, `this kind of individual cannot be edited` |
| Reglas de actualización | Cada acción (lanzar, continuar, pausar) quita el `alert` anterior antes de empezar; `status`, `summary` y `map` se actualizan en la misma tarea de DOM al llegar un `sim-update` |
| Cierre | la ventana se cierra por el evento de cierre de Tauri (no solo al terminar la sesión WebDriver) |

## 5. Opciones de lanzamiento (forma)

`{region, year, month, seed, days, threads, seeding_mode, enable_transmission, population_limit, n_rollouts, gif}` (el
formulario puede ofrecer más flags de `malariasim abm`; estos son los que usan los escenarios de F1). Opciones por defecto
del formulario = las de `malariasim abm`. `options_shown` devuelve el mismo diccionario con los valores efectivos.
