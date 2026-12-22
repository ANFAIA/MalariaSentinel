# Contrato de la interfaz en directo (F1)

Fuente única para tres piezas que se construyen en paralelo: el backend Rust (`mal-ui/src-tauri`), el frontend
(`mal-ui/frontend`) y el driver de pruebas de interfaz (`mal-ui/tests/live/real_ui.py`). Si una pieza necesita cambiar
algo de aquí, lo dice en su informe; nadie lo cambia en silencio. Pruebas de referencia: L2, L3, L4, L5, L6, L7, L8…L13
del plan `docs/plans/completed/abm-en-directo.md`.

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
los mismos flags: solo las opciones vivas de la tabla de §5 (`LIVE_FLAGS` de `config.rs`); las que no son vivas se rechazan
antes, en `launch`. `threads` y `population_limit` (clave `max_population` del motor) son flags de `malariasim abm`
(`--threads`, `--population-limit`), para que su validación viva en el comando como las demás. Rutas de datos:
`--data-root` (la opción del formulario; si está vacía, la del entorno `MAL_UI_DATA_ROOT`), por defecto
`~/.cache/malariasentinel/data`; con un workspace válido en la aplicación (`mal-ui-datos`, §6.1), por defecto `<workspace>/data`.

## 3. IPC Tauri (frontend ⇄ backend)

Todas las respuestas son JSON. Errores: `{ "ok": false, "reason": "<frase de dominio>", "option": "<opcional>" }`;
éxito: `{ "ok": true, ... }`. Los motivos usan estas frases exactas: `a simulation is already active`,
`the day has passed`, `population limit exceeded`, `people cannot be removed`, `position outside the cell`. *Nota (2026-12-15, enmienda de L40): superada; quitar una persona la quita para siempre, y las demás personas de su celda conservan su id.*

Comandos (`invoke`):

| Comando | Argumentos | Respuesta |
|---|---|---|
| `initial_options` | `{}` | `{ok:true, options}` con `options` = el objeto JSON de las opciones de arranque, o `null` si no hay ninguna; `{ok:false, reason}` si el texto no es un objeto JSON. Las opciones llegan por la línea de órdenes, `mal-ui --options '<json>'` (o `--options=<json>`), o, sin ella, por la variable `MAL_UI_INITIAL_OPTIONS`; gana la línea de órdenes. La interfaz **rellena el formulario** con ellas y no lanza nada. Lo añadido: un aviso `p.notice[data-source="command line"]` con `data-count` (nº de opciones aplicadas). Una clave que no es opción de lanzamiento se rechaza: `{role=alert, data-reason="is not a launch option", data-option="<clave>"}`; un valor del tipo equivocado, igual (`data-option` = la etiqueta) |
| `launch` | `{options}` (ver §5) | `{ok, state:"idle"}` o error con `option` (L5). Se rechaza, nombrando la opción: más de un rollout (`rollouts`), un GIF (`gif`), y cualquier opción marcada "no en directo" en §5 que no esté en su valor por defecto (p. ej. `output dir`, `compile`, `gif every`; motivo `<opción> is not available in the live simulation`) |
| `continue_run` | `{until?: int}` | `{ok}`; sin `until` corre hasta pausa o fin; con `until` termina `paused` en ese día; `until <= día actual` → `the day has passed` (L12) |
| `pause` | `{}` | `{ok}`; ya pausada/terminada: `{ok}` sin cambios y sin error (L13) |
| `set_view` | `{rows: [r0, r1], cols: [c0, c1]}` (intervalos cerrados, base 0, recortados al mapa; `lo > hi` = vista vacía) | `{ok}`. Fija la vista: a partir de ahí cada `sim-update` lleva solo las celdas de la vista (L18, L22). Con exactamente una celda, lleva sus individuos; si la simulación avanza, llegan en el siguiente límite de día (L23-L25). La vista persiste entre lanzamientos |
| `get_state` | `{}` | `{state, day, days_total, options, summary?, history, failed_day?, reason?, changes}` |
| `close` | `{}` | termina el avance y libera el motor en ≤ 10 s (L2) |
| `set_constant` | `{path, value}` (`path` como en la ABI; `species.active.<x>` es la especie activa) | `{ok}`; en idle o paused. Rechazo: `{ok:false, reason}` con el motivo de §3 de la ABI (L36). Un valor fuera de [0, 1] en una supervivencia diaria (`*daily_survival`) se rechaza con `the value is not valid: <motivo>` (L36, L42). Aceptado: entrada `constant` en `changes` (L42). Constante de la transmisión sin modelo de transmisión: `the constant cannot be changed now: ...` |
| `add_mosquitoes` | `{cell:[row,col], positions:[[fx,fy],...], sex:"female"\|"male"}` | `{ok}`: un mosquito por posición, en la celda (`col+fx`, `row+fy` de la celda, `fy` desde el borde norte; fracciones en [0,1)). Una acción = una entrada `mosquito` en `changes` con el número añadido (L37, L42). Si el motor rechaza a mitad, quedan los añadidos antes y la entrada dice cuántos (`value`). Posición fuera de la celda: `position outside the cell`; límite: `population limit exceeded` (L46) |
| `add_pools` | `{cell:[row,col], positions:[[fx,fy],...]}` | `{ok}`: una charca por posición, colocada como `add_mosquitoes`; área fija de la interfaz (25 m²). Una acción = una entrada `pool` en `changes` con el número añadido (L41) |
| `remove_individual` | `{kind:"mosquito"\|"person"\|"pool", id}` | `{ok}`: quita el individuo. Una entrada en `changes` (`kind` = el tipo, `target:"remove"`, `value` = id) (L38). Una persona no se puede quitar: `people cannot be removed` (L40). *Nota (2026-12-15): superada por la enmienda de L40; quitar una persona es aceptado: una entrada en `changes` (`kind` = `person`, `target:"remove"`, `value` = id) y las demás personas de la celda conservan su id.* |
| `edit_individual` | `{kind:"person", id, changes:{state}}`; `state` = `susceptible\|exposed\|infectious\|recovered` | `{ok}`: cambia el estado de la persona (la ABI lo escribe en castellano; la interfaz traduce). Una entrada en `changes` (`kind:"person"`, `target:"state=<estado>"`, `value` = id) (L39). Estado no válido: `the state is not valid` |
| `read_constants` (completitud, Grupo I) | `{}` | `{ok:true, constants:[...]}`: una entrada por constante del motor, `{path, value, type, unused, python_only, construction_only, identity_only, initial_condition, edit_refusal}`. `edit_refusal` es el motivo por el que el cambio se rechaza ahora, cualquiera que sea el valor (`null` si se puede cambiar); es el mismo motivo que da `change_constant` (L47). Con la simulación en marcha: `the simulation is running`. |
| `set_constant` (ampliado, Grupo I) | además de un número, `value` puede ser un booleano o una lista de números. Rechazo: el motivo del motor (`the value is not valid: ...`, `the constant cannot be changed now: <motivo>`) |
| `edit_individual` (ampliado, Grupo I) | además de la persona, `kind:"mosquito"` con un campo (`gonotrophic_state`, `infection_state`, `age_days`, `position:{cell, at:[fx,fy]}`) y `kind:"pool"` con `area_m2` o `position`; a una persona también `home_cell:[r,c]` (mover: el motor le da un id nuevo, D15). **Un campo por llamada** (`one field is changed at a time`). Entrada en `changes`: `kind` = el tipo, `target` = el campo (`state=<estado>`, `home_cell=r,c`, `gonotrophic_state=<estado>`, `age_days=<n>`, `area_m2=<m2>`, `position`), `value` = id (L52-L54) |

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

Campos añadidos a `sim-update` (solo añaden; `individuals` y sus reglas no cambian):

* `map.cell_m`: lado de una celda en metros (la densidad del mapa es por km²).
* `detail` (vista de la GIF con individuos): `null`, salvo con una vista de **1 a 36 celdas**; entonces
  `{rows, cols, mosquitoes:[{id, sex, cell, frac, age_days, gonotrophic_state, infection_state, destination_pool,
  swarm_site_id, inseminated}], mosquitoes_total, people:[{id, cell, frac, state}], people_total, pools:[{id, cell, frac,
  area_m2, habitat, wet, eggs, larvae, pupae}], pools_total, swarms:[{id, cell, frac, capacity, occupancy}],
  bites:[{mosquito, person (id o "animal"), cell, frac, exposed}], bites_total, *_stride?}`. `frac` = `[fx, fy]` dentro de la
  celda (fx desde el borde oeste, fy desde el norte). Con más de 1000 elementos de un tipo se envía una muestra a paso
  fijo (`*_stride` > 1); `*_total` cuenta todos. Las personas se leen siempre (son S sin transmisión; se localizan por posición; `swarms` lista solo los
  sitios con machos). `layers.humans` solo con transmisión, por celda de origen.
* `layers` (todo el mapa, no depende de la vista): `{pools: [[row, col, charcas, húmedas, con inmaduros]],
  humans: [[row, col, S, E, I, R]] | null}`.

`read_summary` (F3, ABI `mal_abm_state` v1, campos añadidos): `rain_mm` y `temperature_c` = medias sobre las celdas
de tierra del día (la regla de la franja de clima del GIF; `null` si la malla no las trae), `moisture_z` = media de la
humedad pluvial `z` sobre las celdas pluviales (`null` si no hay ninguna), `transmission` = `null` sin modelo de
transmisión, o `{human_s, human_e, human_i, human_r, vector_i, bites}` del día. **Reparto de las picaduras** (añadido,
solo añade): `bites_human` y `bites_animal` suman `bites`; una picadura en una persona cuenta en `bites_human`, una en un
animal en `bites_animal`. Las grabaciones anteriores al reparto no lo traen: la interfaz muestra entonces solo el total.

## 4. DOM (D3 = b: ARIA + `data-*`)

El driver lee **solo** esto; ningún selector por clase CSS o texto.

| Elemento | Atributos |
|---|---|
| Formulario de lanzamiento | `<form aria-label="launch form">`; campos: `aria-label` = `region`, `year`, `month`, `seed`, `days`, `threads`, `seeding mode`, `transmission` (checkbox), `population limit`, `rollouts`, `gif` (el formulario ofrece los flags de `malariasim abm`; `rollouts`>1 y `gif` se admiten escribir pero se rechazan al lanzar, L5). Las opciones avanzadas (`<details class="advanced">`, "Advanced options") son el resto de la tabla de §5, cada una con su `aria-label` = su etiqueta |
| Botón lanzar | `<button aria-label="launch">` |
| Estado | `<div role="status" aria-live="polite" data-state="..." data-day="N" data-days-total="M" data-edits="K">`; con `data-state="failed"` lleva además `data-failed-day="D"` (el día durante el cual falló el motor; los días completados son `data-day`). `data-edits` cuenta las ediciones (constante o adición) que el backend ha contestado: el driver espera a que suba |
| Opciones mostradas | `<dl aria-label="options shown">` con un `<dd data-option="<nombre>" data-value="<valor>">` por opción |
| Controles | `<button aria-label="continue">`, `<button aria-label="pause">`, `<input aria-label="continue until day" type="number">` + `<button aria-label="continue until">`; un control no ofrecido lleva `disabled` **y** no se renderiza `data-offered`; uno ofrecido lleva `data-offered="true"` |
| Mapa | `<div role="grid" aria-label="map" data-rows="R" data-cols="C" data-day="N" data-mode="individuals\|aggregates">` con `<div role="gridcell" data-row data-col data-adults>` (solo las celdas de la vista; `data-mode` es `individuals` con una sola celda); leyenda `<div aria-label="map scale" data-log="true">adults per cell</div>`. En modo añadir (ver herramientas) el mapa lleva `data-zoomed="true"` y solo contiene la celda elegida |
| ~~Zoom~~ (`div[aria-label="zoom controls"]` con campos `zoom rows from…`, `zoom`, `zoom out`) | **Retirado (enmienda de 2026-12-20).** No hay campos numéricos de zoom ni botones «Zoom» / «Zoom out». El zoom del territorio se hace con la rueda, el arrastre y el teclado (sección «Zoom por rueda y arrastre»); el rango de celdas, con Shift+Intro sobre dos celdas; el territorio entero, con `button[aria-label="show whole map"]`, Escape o doble clic |
| Individuos de la celda | `<section aria-label="individuals" data-row data-col>` solo con una celda en vista y `individuals` recibido; `<p data-no-mosquitoes>` si no hay mosquitos; `<ul aria-label="mosquitoes">`, `"people"`, `"pools"` con un `<li data-kind="mosquito\|person\|pool" data-id="…">` por entrada (mosquito: `data-sex`, `data-age`, `data-gonotrophic-state`, `data-infection-state`; charca: `data-habitat`, `data-wet`, `data-eggs`, `data-larvae`, `data-pupae`). Cada mosquito lleva `<button aria-label="open" data-kind="mosquito" data-id="…">`. F5/F6 (en idle o paused): cada individuo lleva `<button aria-label="remove" data-kind data-id>`; cada persona (`li` con `data-state`) lleva además `<select aria-label="state" data-kind="person" data-id>` con las cuatro opciones; cambiarla edita a la persona (L39). Quitar una persona se rechaza (L40). *Nota (2026-12-15): superada por la enmienda de L40; el botón `remove` de una persona la quita.* |
| Detalle de un individuo | `<section aria-label="individual detail" data-kind data-id>` tras abrir un mosquito; `<dd data-field="id\|sex\|age\|gonotrophic_state\|infection_state\|position\|cell" data-value="…">` |
| Resumen | `<dl aria-label="now summary">` con `<dd data-metric="females|males|infectious|eggs|larvae|pupae|wet_pools|pools|pools_with_immatures|people">` |
| Herramientas de edición | `<div aria-label="edit tools" data-offered?>` que contiene `<button aria-label="add">`, `"edit"`, `"remove"`, `"set constant"`; cada uno lleva `data-offered="true"` solo cuando el estado es `idle` o `paused` (si no, `disabled` y sin `data-offered`). F5: `set constant` abre el formulario de constantes y `add` el de añadir; `edit` y `remove` se ofrecen pero no hacen nada por sí solos: las ediciones de un individuo están en su propia fila de la lista (ver "Individuos de la celda") |
| Formulario de constantes | `<form aria-label="constant form" hidden>` (visible tras `set constant`) con `<input aria-label="constant">` (ruta del motor), `<input type="number" aria-label="value">` y `<button type="submit" aria-label="apply constant">`. Un valor vacío o no numérico se rechaza en la interfaz (`a number is required`) |
| Formulario de añadir | `<form aria-label="add form" hidden>` con `<select aria-label="kind">` (`mosquito` o `pool`), `<select aria-label="sex">` (`female`/`male`; oculto con `pool`, que no tiene sexo), `<button aria-label="cancel add">`, `<button aria-label="confirm add">`. Con una celda elegida: `<div aria-label="placement" data-row data-col hidden>` es un marco de tres por tres celdas cuyo centro es `<div aria-label="placement cell">` (la celda). Un clic dentro de la celda añade una posición; uno fuera lo refuta la interfaz con `position outside the cell` (no llega al backend). `<ol aria-label="pending positions">` lista las posiciones con `<li data-fx data-fy>`. Confirmar sin posiciones: `a position is required`. Elegir la celda: un clic en `role="gridcell"` del mapa completo |
| Cambios | `<ol aria-label="changes">` con un `<li data-day data-kind data-target? data-value>` por cambio aceptado, en orden (L42). `kind` es `constant`, `mosquito`, `pool`, `person` o el tipo del individuo quitado (`target` = `remove`, `value` = id) o editado (`target` = `state=<estado>`, `value` = id) |
| Series (F3) | `<div aria-label="population series">` y `<div aria-label="weather series">`: en cada una, `<p data-no-days="true">` si no hay días completados, o un `<li data-day="D">` por día. Población: `data-adults`, `data-eggs`, `data-larvae`, `data-pupae`; clima (últimos 90 días): `data-rain`, `data-temperature`, `data-moisture` (sin atributo si es `null`). Escala: `<div aria-label="population scale" data-log="true">` (cada barra de `li` se dibuja en escala log) |
| Series de transmisión (F3) | solo con transmisión activa: `<div aria-label="SEIR series">` (`li`: `data-s`, `data-e`, `data-i`, `data-r`), `<div aria-label="bites per day series">` (`data-bites`; con el reparto también `data-bites-human` y `data-bites-animal`, y el gráfico tiene dos líneas, la de animales discontinua, con su clave "human bites" / "animal bites"), `<div aria-label="infectious vectors series">` (`data-infectious-vectors`). Sin transmisión, no están en la página |
| Aviso de error | `<div role="alert" data-reason="..." data-option="...">` presente solo si hay error visible. Motivos de edición (F5): los de §3 y `the value is not valid: <motivo del motor>`, `the constant cannot be changed now: <motivo del motor>`, `the simulation is running`, `the sex is not valid`, `the cell is outside the map`, `the state is not valid`, `the kind is not valid`, `this kind of individual cannot be edited` |
| Reglas de actualización | Cada acción (lanzar, continuar, pausar) quita el `alert` anterior antes de empezar; `status`, `summary` y `map` se actualizan en la misma tarea de DOM al llegar un `sim-update` |
| Cierre | la ventana se cierra por el evento de cierre de Tauri (no solo al terminar la sesión WebDriver) |

Elementos añadidos después del contrato (solo añaden; ninguno cambia un atributo de la tabla de arriba):

| Elemento | Qué es |
|---|---|
| `details.basic` (abierto) dentro del formulario | envuelve los campos básicos, con `summary` "Basic options"; los campos siguen siendo `form[aria-label="launch form"] [aria-label=…]` |
| `span.default` en cada campo | el valor por defecto, en texto ("default: 30"; "not given" si está vacío) |
| `span.field-error[data-option]` en cada campo | el motivo con que el comando (o el formulario) rechaza el valor de ese campo al lanzar, junto al campo; `hidden` si no hay error. El campo lleva además `aria-invalid="true"` y su `aria-describedby` incluye este span. No tiene `role` (el aviso `role="alert"` sigue siendo uno solo, arriba) |
| `div.ramp[aria-hidden]` junto a la leyenda | la escala de colores (`linear-gradient`) con marcas en potencias de diez y el máximo. La leyenda `div[aria-label="map scale"]` conserva su texto "adults per cell" |
| `header.app-header`, `section.panel`, `div.toolbar`, `div.legend-row`, `div.layout` | maquetación (rejilla de tres columnas: formulario, mapa y controles, métricas y series). Solo clases, ningún `aria-label` nuevo |
| `figure.chart-figure` con `svg.chart[aria-hidden]` dentro de cada bloque de series | gráfico de líneas SVG de la serie; sus valores están en la lista de cada bloque, plegada en `details.series-data` ("Daily values"). Los `li[data-day]` y `p[data-no-days]` no cambian |
| `[role=status][data-state]` | el estado se pinta con color y un punto (`::before`), solo CSS |
| `dl[aria-label="now summary"] > dd::before` | la etiqueta legible de cada métrica (`content: attr(data-label)`, p. ej. "Wet pools"; `data-metric` conserva el nombre técnico), solo CSS |
| texto de cada `dd[data-option]` en `dl[aria-label="options shown"]` | la etiqueta del campo y su valor ("seeding mode: random-viable"); `data-option` (la clave) y `data-value` no cambian |
| `div.map-stage` | envuelve `role="grid"` y es la caja de referencia del menú de celda (posicionamiento, sin atributos nuevos) |
| `div[role="dialog"][aria-label="cell menu"][data-row][data-col][data-side]` | menú de una celda (U1): un clic en una celda en vista lo abre junto a ella (`data-side` = `right` o `left`, según quepa). Contiene `p.cell-menu-title` y `button[data-action]` con `zoom` ("Zoom to this cell": la vista es esa celda, como el zoom numérico, que se actualiza), `individuals` ("Show individuals": lo mismo), `add` ("Add here": modo añadir con esa celda; oculto con `hidden` salvo en `idle` y `paused`) y `close` ("Close"). Escape y `close` lo quitan y devuelven el foco a la celda. En pantallas de 720 px o menos es una hoja inferior (solo CSS) |
| `div[role="row"]` dentro de `role="grid"` | agrupa las celdas de una fila del mapa (U2); las celdas siguen siendo `[role="gridcell"]` con sus `data-*` |
| `[role="gridcell"]` `aria-label` y `tabindex` | nombre "fila R, columna C, N adultos" (R y C son los `data-row`/`data-col`, base 0, como el zoom). Una sola celda tiene `tabindex="0"` (la que tiene el foco o, al empezar, la primera); las demás `-1`. Flechas, Inicio y Fin mueven el foco y esa celda; Intro o Espacio abren el menú de la celda (en modo añadir, eligen la celda) |
| `div.zoom-slot` bajo los controles del mapa | nota del último zoom: `p.zoom-note`, con el rango recortado o la vista vacía (textos de capa 3 de §4 que ya no aplican a campos). Ya no hay `div[role="alert"][data-option="zoom"]` (retirada de los campos, 2026-12-20) |
| `div.alert-slot` en la barra de estado | lugar reservado (alto fijo) del `role="alert"`: el aviso aparece y desaparece sin mover los controles (U4). El alert sigue siendo el único `role="alert"` de la barra |
| pista del formulario de añadir (`p.help`) | cambia con el estado (U5): asks for a cell; with the cell chosen it says its row and column ("Cell row 0, column 3.") and how many positions are placed. Each `li` of `pending positions` says "position N, <zone>" (zone = `northwest`, `north`, … `center`, in thirds of the cell); `data-fx`/`data-fy` do not change |
| `label.until` en los controles | envuelve `input[aria-label="continue until day"]` con el texto visible "until day" (U6); el `aria-label` del campo no cambia |
| marcas del formulario al lanzar (U8) | al lanzar se validan **todos** los campos a la vez: cada campo rechazado lleva su `span.field-error` con su motivo y `aria-invalid`; el `role="alert"` (uno solo) muestra el primero en orden de campos, y el foco va a ese campo (abriendo `details.advanced` si hace falta) |
| `details.launch-fold` alrededor de `form[aria-label="launch form"]` | el formulario se pliega al lanzar (U7) solo en pantallas estrechas, de 720 px de ancho o menos (`matchMedia("(max-width: 720px)")`): está abierto antes de lanzar y se cierra en el primer lanzamiento aceptado; en escritorio queda abierto tras lanzar, y sus campos siguen en la página con sus `aria-label`. Su `summary` dice "Launch options" antes de lanzar y "Launch options: <región>, <año>-<mes>, <días> days" después. Para lanzar otra vez, se abre |
| `span.field-error[data-option]` en el formulario de constantes y de añadir | el motivo junto al control que lo causa (U4): `constant` (el nombre y el valor de la constante), `kind` (tipo y sexo) y `positions` (las posiciones). `hidden` si no hay error; el control lleva `aria-invalid="true"` |
| `div.chart-pair` dentro de la serie de población (N4) | dos gráficos: `figure` de adultos (una línea) y `figure` de inmaduros (huevos, larvas y pupas en un eje log compartido, de 0 al mayor valor). Cada `svg.chart` lleva `text.axis-mark` con "max N" (arriba) y "0" (abajo). Los `li[data-day]` y sus `data-*` no cambian; la altura del gráfico pasa de 170 a 220 unidades del `viewBox` |
| `p.empty` (N3) | textos de estado vacío, solo texto, ocultos (`hidden`) cuando hay contenido: `No changes yet` (tras `ol[aria-label="changes"]`, sin cambios), `Launch a simulation to see the map` (sobre el mapa, sin simulación), `Launch a simulation to use Continue, Pause and the edit tools.` (en la barra, con estado `none`) y `No pools in this cell` (tras `ul[aria-label="pools"]`, sin charcas). `p[data-no-mosquitoes]` y `p[data-no-days]` no cambian |
| `section[aria-label="constants panel"]` (Grupo I) | panel de constantes, debajo del mapa: `p[aria-label="constants note"]`, `input[type=search][aria-label="filter constants"]` (filtra por el nombre), y por cada sección del YAML `section[data-group="<grupo>"]` con `h4` y una `li[data-path][data-type][data-editable="true\|false"]` por constante. Dentro: `span[data-value]`, `span[data-unit]`, `span[data-kind]` (tipo), `span[data-range]` (si el comentario lo da) y `span[data-reason]` (motivo, si no se puede editar; ausente si sí). Solo si es editable: `input[aria-label="constant value"][data-path]` y `button[aria-label="apply value"][data-path]`. Una respuesta del motor (aceptada o rechazada) cuenta como contestada (`data-edits`) |
| `div[aria-label="edit mosquito"][data-kind="mosquito"][data-id]` (en el detalle del mosquito) | `select[aria-label="gonotrophic state"]` (once estados), `select[aria-label="infection state"]` (`susceptible`, `expuesto`, `infeccioso`), `input[aria-label="age in days"]` + `button[aria-label="apply age"]`, `input[aria-label="position x in cell"]` y `input[aria-label="position y in cell"]` (fracciones [0, 1)) + `button[aria-label="apply position"]`. Solo en idle o paused |
| `div[aria-label="edit pool"][data-kind="pool"][data-id]` (en la lista de charcas de la celda) | `input[aria-label="area m2"]` + `button[aria-label="apply area"]`; posición como el mosquito (`apply position`). Solo en idle o paused |
| `div[aria-label="edit person"][data-kind="person"][data-id]` (en la lista de personas) | `input[aria-label="move to row"]`, `input[aria-label="move to column"]` + `button[aria-label="apply move"]` (mover a otra celda: el motor le da un id nuevo). Solo en idle o paused |
| `div.add-alert-slot` dentro de `form[aria-label="add form"]` (P3) | lugar del aviso de la adición: al confirmar sin celda, `div[role="alert"][data-reason="choose a cell first"][data-option="cell"]` (el único `role="alert"` de la página en ese momento) y el foco va a la celda en tabulación de la rejilla. Lo quita la siguiente acción |
| `div[role="group"][aria-label="map view"]` (vista de la GIF) | dos botones: `button[aria-label="base view"]` (siempre ofrecido con mapa) y `button[aria-label="transmission view"]`, que lleva `disabled` y no `data-offered` salvo con transmisión activa. `aria-pressed` indica la vista. Sin transmisión, la vista de transmisión no se ofrece |
| `canvas.gif-canvas[aria-hidden]` dentro de `div.map-stage` y `div.map-stage.water-stage` | dibujo de la GIF (densidad en escala log fija, mapa de agua o de humanos, individuos de 1 a 36 celdas, leyenda en el propio lienzo). Sin atributos semánticos: el `role=grid` encima es la capa accesible |
| `[role="grid"]` fuera de `add` | caja transparente sobre el lienzo (`style` con `left/top/width/height` en px, la celda cuadrada del mapa ajustada por letterbox). Cada `[role=gridcell]` lleva `style` con `left/top/width/height` en % y no tiene fondo: `aria-label`, `data-*` y `title` no cambian. En modo añadir (`data-zoomed`) la rejilla sigue en el flujo, con la celda coloreada (como antes) |
| `div[role="group"][aria-label="zoom layers"]` con `input[type=checkbox]` `aria-label="show mosquitoes\|show pools\|show swarm sites\|show people\|show flights and bites"` | capas de la vista con individuos (1 a 36 celdas): mostrar u ocultar. Solo visibles con esa vista. `div[aria-label="zoom legend"]` explica los símbolos; `div.zoom-tip[aria-hidden]` muestra los datos del individuo bajo el puntero, y shift+clic lo deja resaltado (Esc lo quita). Un clic sin shift sobre un sitio vacío es el de la celda (U1); sobre un individuo dibujado lo elige (U10) |
| `button[aria-label="show whole map"]` | vuelve a todas las celdas. Ya no hay `details.precise-zoom` ni `[aria-label="zoom controls"]` (retirados, 2026-12-20). `p.drag-hint` explica los gestos |
| `p.zoom-sample` | aviso "Showing … of …" cuando la vista muestra una muestra de sus individuos (límite por tipo) |
| `button.panel-toggle[aria-controls][aria-expanded]` (`aria-label` "toggle launch panel" / "toggle side panel") | pliega y despliega el panel de lanzamiento (`#launch-body`) y el lateral (`#side-body`) por decisión del usuario, solo en memoria (sin almacenamiento). Ningún panel se pliega solo: el formulario queda interactuable |
| `div.panel-tip[aria-hidden]` y `div.water-key[aria-hidden]` | tooltip de la fecha y los valores exactos bajo el puntero en las gráficas; clave del mapa de agua (azul 0 a 100 % de charcas húmedas, gris sin charcas) |
| `div.maps-row`, `div.gif-panels-box` | maquetación de los mapas (lado a lado) y de la franja de paneles (población y clima, o SEIR, picaduras e infecciosas en la vista de transmisión) |
| `[role=gridcell]` `title` (P4) | el valor de la celda al pasar el ratón: "row 3, column 4: 686 adults" (texto no contractual, solo tooltip). El `aria-label` y los `data-*` no cambian |
| `form[aria-label="constant form"]` con `novalidate` (P5) | el navegador no valida el formulario (no sale su aviso en español); el valor vacío lo rechaza la interfaz con `a number is required`. El `aria-label` no cambia |

### 4.1 Adiciones de la edición (U9–U12)

Adiciones de la iteración de edición (solo se añaden; lo anterior no cambia salvo lo que se indica).

| Elemento | Qué es |
|---|---|
| `select[aria-label="individual kind"]` (en `section[aria-label="individuals"]`) | `all` (por defecto), `mosquito`, `person` o `pool`: muestra solo ese tipo. Los grupos de los demás tipos llevan `hidden` (U9) |
| `input[type=search][aria-label="find individual"]` | cada palabra escrita debe estar en el texto del individuo (`data-search` de su `li`); los que no cumplen llevan `hidden`. Ningún `li` sale del DOM: sus botones (`open`, `remove`, `state`, los editores) siguen en la página (U9) |
| `details[data-group="mosquito\|person\|pool"]` (uno por tipo, dentro de `section[aria-label="individuals"]`) | grupo plegable, abierto al principio, con `summary` que lleva `span.count`: el total, o "N de M" con un filtro (U9) |
| `li[data-selected="true"]` (en `section[aria-label="individuals"]`) | el individuo elegido: con un clic en el zoom (U10) o con su botón `open`. Un mosquito elegido abre su detalle (`section[aria-label="individual detail"]`) |
| Elegir en el zoom (U10) | en la vista de 1 a 36 celdas, un clic sin shift sobre un mosquito, persona o charca dibujado lo elige (su `li` queda `data-selected`, el lienzo lo resalta, el filtro se limpia para que se vea). Un clic en un sitio vacío sigue siendo el de la celda (U1), y en modo añadir el clic elige la celda. Por tanto, en la fila de las capas, el clic sin shift sobre un individuo ya no abre el menú de la celda |
| `input[type=number][aria-label="add x in cell"]`, `input[type=number][aria-label="add y in cell"]`, `button[aria-label="add position"]` (en `div.add-pos-row` de `form[aria-label="add form"]`) | una posición tecleada, igual que un clic dentro de la celda: fracciones en [0, 1), y fuera `position outside the cell`. Visible con una celda elegida (U11) |
| `div[aria-label="placement"][data-drawn]` | con la vista en esa única celda (la que se añade), el marco es esa celda dibujada como la dibuja el zoom (densidad, individuos, las posiciones ya pinchadas): el clic coloca dentro de ella. Sin esa vista el marco sigue siendo la celda coloreada (U11). `canvas.gif-canvas[aria-hidden]` dentro de `[aria-label="placement cell"]` |
| `datalist#constant-choices` | las opciones son todas las constantes que da `read_constants` (las mismas que el panel de abajo), no dos. El `aria-label="constant"` no cambia (U12) |
| Colocación en el zoom (U13) | en modo añadir la colocación está **en el lienzo del zoom**, no en una caja aparte: `div[aria-label="placement"]` es un marco transparente encima de `div.map-stage` (la misma caja y tamaño que el zoom de una celda; no cambia la vista al entrar ni al salir del modo), y su `[aria-label="placement cell"]` es la celda de la adición dibujada donde la dibuja el zoom (densidad e individuos). Con la vista en esa celda, `data-drawn` está presente y las posiciones ya pinchadas son marcas sobre ese lienzo; la lista `ol[aria-label="pending positions"]` queda debajo como texto. Elegir la celda en una vista de varias celdas la amplía (la vista pasa a esa celda, con sus individuos), y "Add here" del menú hace lo mismo. Mientras la vista no tiene esa celda, el marco no se muestra y la rejilla de celdas sigue siendo la del mapa. `data-zoomed` sigue marcando la rejilla del modo añadir, pero ya no es una caja en el flujo. Lo que §4 dice del marco "de tres por tres celdas" y de la celda coloreada en el flujo queda superado por esta fila |

## 5. Opciones de lanzamiento (forma)

`options` es un diccionario con las claves de la tabla. El formulario ofrece **todos los flags de `malariasim abm`** (la
columna "flag") (`threads` y `population_limit` incluidos, §2). Los campos básicos son `region`, `year`,
`month`, `seed`, `days`, `threads`, `seeding mode`, `transmission`, `population limit`, `rollouts` y `gif`; el resto va en
"Advanced options" (`<details class="advanced">`). Cada campo tiene como `aria-label` su etiqueta (columna "etiqueta").
Opciones por defecto del formulario = las de `malariasim abm` (`vacío` = no dada: vale el valor por defecto del motor,
p. ej. `model_constants.yaml`; no se envía). `options_shown` devuelve el mismo diccionario con los valores efectivos.

Validación: **una sola en el comando** (`mal-core/src/mal_core/abm/option_rules.py`). Cada valor de cada opción se comprueba
en `build_engine_flags`, antes de leer ningún fichero: el lote (`malariasim abm`), `--print-engine-config` y por tanto la
app en vivo rechazan lo mismo, con el mismo `{"error":{"option","message"}}` (o el mismo `Error:` en el lote), nombrando la
opción con su etiqueta del formulario. El formulario refleja esas reglas (`options.ts`, `valueFault`) para avisar antes de
lanzar: el aviso va en `role="alert"` (con `data-option` y `data-reason`) y, junto al campo, en `span.field-error`
(`data-option`, texto = el motivo, `hidden` si no hay error) con `aria-invalid="true"` en el campo; un solo `role=alert`.
Las reglas son las que imprime `malariasim abm --print-option-rules`; `mal-ui/frontend/src/option-rules.json` es esa salida,
y dos pruebas (mal-core y frontend) impiden que el formulario y el comando divergan. Rangos: los del motor, y los del
formulario donde el formulario era más estricto (`year` de 1900 a 2100). Probabilidades (`beta hv`, `beta vh`, `initial
human prevalence`, `initial vector infected frac`) de 0 a 1; `seeding mode` y `human seeding mode` enumeraciones; `bbox`,
`detection points` y `human foci coords` con su gramática; el modo `explicit` exige sus puntos o sus focos. Un valor vacío
es "no dado" (vale el valor por defecto del motor). Qué cambia para el lote, en `mal-core/src/mal_core/abm/README.md`.

Opciones de arranque (`--options`, §3): son las mismas claves de esta tabla, en un objeto JSON. Las que no figuren en la
tabla se rechazan, nombrándolas; las que figuren rellenan su campo (un `null` deja el valor por defecto). El formulario no
lanza solo: quien lanza es el usuario. `malariasim abm --live` construye ese objeto con los flags que se hayan escrito
(`--aoi` es `region`; `--gif` con o sin ruta es `gif: true`, que el motor rechaza en directo, como en el formulario).

"No en directo" (plan §7): el formulario las ofrece, y al lanzar se rechazan con `{ok:false, reason, option}` si su valor no
es el por defecto (§3, `launch`). Son `rollouts` (más de 1), `gif` (y las de su familia), `compile`, `clean`, `worktree`,
`timeout`, `cohort_log`, `output dir` (distinto de `runs/abm`) y `debug`.

| clave | etiqueta (aria-label) | flag de `malariasim abm` | por defecto | en directo |
|---|---|---|---|---|
| `region` | region | `--aoi` | `ghana` | sí |
| `year` | year | `--year` | `2024` | sí |
| `month` | month | `--month` | `1` | sí |
| `seed` | seed | `--seed` | `1` | sí |
| `days` | days | `--days` | `30` | sí |
| `threads` | threads | `--threads` | `1` (el comando: automático, `0`) | sí |
| `seeding_mode` | seeding mode | `--seeding-mode` | `random-viable` | sí |
| `enable_transmission` | transmission | `--enable-transmission` | no | sí |
| `population_limit` | population limit | `--population-limit` | `0` | sí |
| `n_rollouts` | rollouts | `--n-rollouts` | `1` | no en directo: rechazada salvo por defecto |
| `gif` | gif | `--gif` | no | no en directo: rechazada salvo por defecto |
| `bbox` | bbox | `--bbox` | vacío | sí |
| `data_root` | data root | `--data-root` | vacío | sí |
| `scenario` | scenario | `--scenario` | vacío | sí |
| `snapshot_every` | snapshot every | `--snapshot-every` | `1` | sí |
| `cohort_log` | cohort log | `--cohort-log` | vacío | no en directo: rechazada salvo por defecto |
| `timeout` | timeout | `--timeout` | vacío | no en directo: rechazada salvo por defecto |
| `output_dir` | output dir | `--output-dir` | `runs/abm` | no en directo: rechazada salvo por defecto |
| `gif_every` | gif every | `--gif-every` | `1` | no en directo: rechazada salvo por defecto |
| `gif_fps` | gif fps | `--gif-fps` | `6` | no en directo: rechazada salvo por defecto |
| `gif_max_width` | gif max width | `--gif-max-width` | `1280` | no en directo: rechazada salvo por defecto |
| `compile` | compile | `--compile` | no | no en directo: rechazada salvo por defecto |
| `clean` | clean | `--clean` | no | no en directo: rechazada salvo por defecto |
| `worktree` | worktree | `--worktree` | vacío | no en directo: rechazada salvo por defecto |
| `debug` | debug | `--debug` | no | no en directo: rechazada salvo por defecto |
| `seed_adults_per_patch` | seed adults per patch | `--seed-adults-per-patch` | `30` | sí |
| `seed_immatures_per_patch` | seed immatures per patch | `--seed-immatures-per-patch` | `270` | sí |
| `host_seeding_radius_km` | host seeding radius km | `--host-seeding-radius-km` | `5` | sí |
| `n_detections` | n detections | `--n-detections` | `3` | sí |
| `n_adults_per_detection` | n adults per detection | `--n-adults-per-detection` | `50` | sí |
| `n_larvae_per_detection` | n larvae per detection | `--n-larvae-per-detection` | `30` | sí |
| `detection_points` | detection points | `--detection-points` | vacío | sí |
| `detection_radius_km` | detection radius km | `--detection-radius-km` | `5` | sí |
| `transmission_snapshot_every` | transmission snapshot every | `--transmission-snapshot-every` | `0` | sí |
| `human_seeding_mode` | human seeding mode | `--human-seeding-mode` | `random-viable` | sí |
| `human_outbreak_day` | human outbreak day | `--human-outbreak-day` | `0` | sí |
| `human_outbreak_foci` | human outbreak foci | `--human-outbreak-foci` | `3` | sí |
| `human_outbreak_cases` | human outbreak cases | `--human-outbreak-cases` | `50` | sí |
| `human_min_cell_pop` | human min cell pop | `--human-min-cell-pop` | `50` | sí |
| `human_foci_coords` | human foci coords | `--human-foci-coords` | vacío | sí |
| `human_cluster_radius_km` | human cluster radius km | `--human-cluster-radius-km` | `0` | sí |
| `human_outbreak_min_density` | human outbreak min density | `--human-outbreak-min-density` | `0` | sí |
| `human_cluster_max_core_pop` | human cluster max core pop | `--human-cluster-max-core-pop` | `0` | sí |
| `initial_human_prevalence` | initial human prevalence | `--initial-human-prevalence` | vacío | sí |
| `initial_vector_infected_frac` | initial vector infected frac | `--initial-vector-infected-frac` | vacío | sí |
| `beta_hv` | beta hv | `--beta-hv` | vacío | sí |
| `beta_vh` | beta vh | `--beta-vh` | vacío | sí |
| `human_incubation_days` | human incubation days | `--human-incubation-days` | vacío | sí |
| `human_infectious_days` | human infectious days | `--human-infectious-days` | vacío | sí |
| `enable_immunity` | immunity | `--enable-immunity` | no | sí |
| `immunity_duration_days` | immunity duration days | `--immunity-duration-days` | vacío | sí |

## 6. Pantalla de datos (plan `mal-ui-datos`)

La pantalla «Data» prepara los datos de una región con el `malariasim` del espacio de trabajo (workspace). Es independiente
de la simulación en directo: un trabajo de datos y una simulación pueden correr a la vez. Pruebas: `DA1`–`DA12` del plan
`docs/plans/completed/mal-ui-datos.md`.

### 6.1 Comandos (`invoke`)

Las respuestas siguen el formato de §3: `{ok:true, ...}` o `{ok:false, reason, option?}`. `option` es el nombre de la opción
tal como aparece en el formulario (`years`, `region`, `ingest scope`, `workspace`).

| Comando | Argumentos | Respuesta |
|---|---|---|
| `data_workspace` | `{}` | `{ok:true, workspace, source, candidate, error, embedded, data_root}`: la carpeta guardada (solo si es válida), de dónde sale `malariasim` (`environment`, `workspace`, `embedded` o `path`), un candidato sugerido, el motivo por el que la guardada no vale, `embedded` (la app ejecuta su propio Python: no se pide carpeta) y `data_root` (la carpeta de datos que usan los trabajos y la simulación) |
| `data_set_workspace` | `{path}` | `{ok:true, workspace}`; si la carpeta no tiene `.venv/bin/malariasim`, `{ok:false, reason:"no malariasim in <carpeta>: expected …", option:"workspace"}` y no se guarda nada |
| `data_prepare` | `{options}` | `{ok:true, status:"running", steps:["download","ingest"]}`, o rechazo con la opción |
| `data_download` / `data_ingest` | `{options}` | igual, con un solo paso |
| `data_stop` | `{}` | `{ok:true, status}`; detiene el trabajo y sus procesos (SIGTERM al grupo, SIGKILL a los 5 s). Sin trabajo, no es error |
| `data_state` | `{}` | `{ok:true, status, steps, step, failed_step, reason, log}`; `status` ∈ `idle \| running \| finished \| failed \| stopped`; `log` = líneas `{step, stream, text}` (`stream` ∈ `app \| out \| err`) |

Un trabajo de datos a la vez: con uno en curso, `data_prepare` (y los otros) responde `{ok:false, reason:"a data job is
already active"}` sin tocar el trabajo en curso.

Opciones (`options`, claves JSON; la cadena vacía es «no dada»): `region` (obligatoria; si el catálogo del workspace está, debe
estar en él), `datasets`, `outputs` (listas de nombres), `years`, `months` (listas de enteros: años 1900–2100, meses 1–12),
`data_root` (`--output-dir` de download y `--data-root` de ingest; por defecto `<workspace>/data`), `ingest_year`,
`ingest_month`, `ingest_scope` (`env | hosts | all`), `data_dir`. Lo que no se da no va en la línea de órdenes, salvo
`--aoi`, la carpeta de datos y, en ingest, `--what` cuando se da.

Órdenes resultantes (la carpeta de ejecución es el workspace):
`malariasim download --aoi <region> [--datasets …] [--outputs …] [--years …] [--months …] --output-dir <data_root>` y
`malariasim ingest --aoi <region> [--year …] [--month …] --data-root <data_root> [--data-dir …] [--what …]`.

### 6.2 Evento `data-update`

`{kind:"state", status, steps, step, failed_step, reason}` al empezar y al terminar cada paso o el trabajo, y
`{kind:"line", step, stream, text}` por cada línea que imprime el proceso (en vivo; `PYTHONUNBUFFERED=1`). `reason` de un
fallo: `the <paso> step ended with code <n>: <última línea de error del paso>`.

### 6.3 Pantalla (selectores)

Sigue la regla de §4: ARIA y `data-*`; el texto visible está en inglés.

| Elemento | Selector | Contenido |
|---|---|---|
| Barra de pantallas | `nav[aria-label="screens"]`, `button[aria-label="simulation screen"]`, `button[aria-label="data screen"]` (`aria-pressed`) | cambia entre la simulación y la pantalla de datos |
| Contenedor de la pantalla de datos | `main#data-app` (oculto fuera de su pantalla) | |
| Carpeta del workspace | `[aria-label="workspace folder"]` con `data-state="ok\|missing"`, `data-source` | el texto `Workspace: <carpeta>` cuando es válida |
| Formulario del workspace | `form[aria-label="workspace form"]`, `input[aria-label="workspace path"]`, `button[aria-label="set workspace"]` | visible solo sin workspace válido |
| Alerta del workspace | `[aria-label="workspace alert"]` | motivo del rechazo |
| Formulario de opciones | `form[aria-label="data options"]` | |
| Región | `input[aria-label="region"]` | por defecto `accra-coastal-test` |
| Acciones | `[role="group"][aria-label="data actions"]`: `button[aria-label="prepare data"\|"download data"\|"ingest data"\|"stop data job"]` | tras un fallo en `ingest`, «prepare» y «download» quedan `disabled` |
| Opciones avanzadas | `details[aria-label="advanced options"]` con `input`/`select` `aria-label` = `datasets`, `outputs`, `years`, `months`, `data root`, `ingest year`, `ingest month`, `ingest scope` (`select`), `data dir` | |
| Alerta | `[role="alert"][aria-label="data alert"]` con `data-reason`, `data-option` | un rechazo; el motivo de un trabajo fallido se muestra en el estado |
| Estado | `[role="status"][aria-label="data job"]` con `data-state`, `data-step`, `data-failed-step` | el texto: `Idle`, `Running download`, `Finished`, `Stopped`, `Failed in <paso>: <motivo>` |
| Registro | `ol[aria-label="data log"]` > `li[data-step][data-stream]` | una línea por salida; `data-seen` (segundos epoch, lo fija la página al mostrarla) para medir la llegada (DA5) |

### 6.4 Resultado de la descarga (añadido por la enmienda de 2026-12-16 de `mal-ui-datos`)

Solo añade: lo de §6.1–§6.3 sigue vigente salvo donde esta subsección lo amplía. La descarga termina con un código de
salida y una línea `MALARIASIM_DOWNLOAD_SUMMARY <json>` (`docs/concepts/download`); la app los traduce así.

* `status` de `data_state` y del evento `data-update` añade `finished_with_omissions`: nada falló, pero la descarga dejó
  algo fuera (por ejemplo, credenciales de Earth Engine ausentes). Un fallo sigue siendo `failed`, con el paso y la causa.
* `result` en `data_state` y en `{kind:"state"}`: `null` antes de que la descarga imprima su resumen; después,
  `{status: "complete" | "omitted" | "failed", counts: {downloaded, present, omitted, failed, not_requested},
  items: [{item, status, reason}]}`. `item` es `dataset.output` (o el nombre de un artefacto). `status` de cada ítem ∈
  `downloaded | present | omitted | failed | not_requested`.
* Reanudar = volver a pulsar «Download» o «Prepare data»: lo que ya está presente y es válido aparece como `present` y no
  se vuelve a descargar.

| Elemento | Selector | Contenido |
|---|---|---|
| Resultado | `section[aria-label="data result"]` con `data-state` (`complete\|omitted\|failed`); oculta sin resultado | |
| Recuento | `p[aria-label="data counts"]` | `Downloaded n, already present n, omitted n, failed n` |
| Omitidos y fallidos | `ol[aria-label="data omitted"]` > `li[data-item][data-reason][data-status]` | un elemento por ítem omitido o fallido; `data-reason` es la causa |
| Reanudados | `ol[aria-label="data resumed"]` > `li[data-item]` | los ítems que la descarga encontró presentes y no volvió a bajar |
| Estado con omisiones | `[role="status"][aria-label="data job"]` con `data-state="finished_with_omissions"` | el texto: `Finished with omissions: <item> (<causa>)` |

### 6.5 Nota de 2026-12-19: la descarga siempre falla en la descarga (retirados y nuevos)

Solo añade. Decisión del autor (2026-12-19): un dato que la descarga no obtiene (también por falta de credenciales de
Earth Engine) hace fallar la descarga; la ingesta no se ejecuta. `malariasim download` sale con código 4 (no hay código
3). Prueba `DA17` de `docs/plans/completed/mal-ui-datos.md`; `DA7` no cambia.

**Retirado** (los selectores de arriba siguen en el contrato, pero ya no se producen):

* `data_state.status` y `data-state` de `data job`: `finished_with_omissions` (y su texto `Finished with omissions: …`).
  Los estados son `idle | running | finished | failed | stopped`.
* `result.status` y `data-state` de `data result`: `omitted`. Quedan `complete | failed`.
* Ítems: el estado `omitted` de `result.items[].status`, y el recuento `omitted` de `data counts`. Quedan
  `downloaded | present | failed | not_requested`.
* `ol[aria-label="data omitted"]`: retirada. Sus elementos se muestran ahora en `ol[aria-label="data failed"]`
  (`li[data-item][data-reason][data-status="failed"]`), con el mismo significado de `data-reason`.

**Nuevo**:

* `reason` de un trabajo que falla en la descarga: `<dataset>.<output>: <causa>` (o el nombre del artefacto:
  `lc_class_fractions_100m: <causa>`), con `failed_step: "download"`. Así el texto del estado es
  `Failed in download: lc_class_fractions_100m: credenciales de Earth Engine ausentes (…)`. Para los demás pasos, el
  `reason` sigue siendo `the <paso> step ended with code <n>: <última línea de error>`.
* `ol[aria-label="data failed"]`: lista de ítems no obtenidos (ver arriba).
* Tras un fallo en `download` no hay ningún `li[data-step="ingest"]` en `data log`.

### 6.6 Nota de 2026-12-19: el campo `years` (solo añade)

Decisión del autor (2026-12-19): la descarga pide `--years`. Prueba `DA18` de `docs/plans/completed/mal-ui-datos.md`.

* **Comando nuevo** `data_years` con `{region}`: `{ok:true, years, source}`. `years` es la cadena por defecto del campo
  `years` (`2024` o `2024,2025`); `source` ∈ `manifest | previous-year`. `manifest`: los años que el manifiesto de la
  región (`<data_root>/<region>/manifest.json`) ya registra (los años que cubren los periodos de sus series temporales y
  las claves de año de sus ficheros); `previous-year`: el año anterior al actual, si el manifiesto no registra ninguno.
* **Campo prerrellenado**: la pantalla rellena `years` con esa respuesta al abrirse y al cambiar la región, mientras el
  usuario no haya escrito en el campo. `data-source` del campo `years` guarda el `source`. Así «Preparar datos» sin tocar
  ninguna opción envía `--years` con el año por defecto.
* **Campo vacío**: `data_prepare` y `data_download` con la clave `years` presente y en blanco responden
  `{ok:false, reason:"the years are needed: …", option:"years"}` y no lanzan nada. Sin la clave `years` la orden no lleva
  `--years`, y el CLI la rechaza antes de descargar nada con el código 2 (ver `docs/concepts/download`); la pantalla
  nunca envía la clave sin valor, así que esto solo le pasa a quien llama al backend sin pantalla.
* **`not_requested` retirado**: el estado de ítem `not_requested` (§6.4 y §6.5) ya no se produce. Una serie temporal sin
  `--years` no se pide: la descarga se rechaza antes de empezar. El texto de §6.4 y §6.5 se deja tal cual (solo añadimos).

### 6.7 Nota de 2026-12-20: los años registrados son los años por fichero (solo añade)

La descarga registra ahora **cada año** de una serie temporal multianual en el manifiesto (una clave de año por fichero, junto a
la clave del dataset, que nombra el fichero principal; ver `docs/concepts/download`), y repetir una descarga con años ya
presentes y válidos no descarga nada. Consecuencia para `data_years` (sin cambio de contrato ni de código en la pantalla): los
años que prerrellenan `years` siguen siendo todos los que el manifiesto registra, y ya no provocan re-descargas de los años
completos; solo se descargan los que falten. `DA14`–`DA18` no cambian.

## Nota de paleta (colores de la simulación, 2026-12)

Los colores de la simulación son Okabe-Ito (Trubetskoy solo para cinco categorías de la vista de zoom); su
fuente única es `frontend/src/palette.ts`, y el detalle está en `docs/palette.md`. Lo que cambia en el contrato:

- Las charcas se dibujan siempre como círculos. Las de ciudad (`habitat="urban"`) llevan rayas; las secas son huecas
  y punteadas (`wet=false`). Los pools son canvas: el contrato no añade atributos DOM para ellas. La lista de
  individuos conserva `data-habitat` y `data-wet`.
- La leyenda de la vista de zoom (`div[aria-label="zoom legend"]`) tiene ahora una muestra por símbolo (las hembras
  por estado, las cuatro personas por letra, la charca húmeda, seca y urbana, el enjambre, la picadura y el vuelo).
  Las clases `.sw-*` cambian de nombre con ellas; el contrato no las nombra.
- Las series de los gráficos SVG pintan con `var(--ser-<clave>)` en su estilo (`stroke`, `fill` o `background`) y, en algunas, una
  línea discontinua (`stroke-dasharray`). Los selectores y los `data-*` del contrato no cambian.

## Nota del mapa de agua (2026-12-22)

El mapa de agua (vista base, `canvas.water-stage`) pinta cada celda solo con el color de su parte de charcas húmedas
(la rampa azul de la clave `div.water-key`). Ya no dibuja un punto blanco en las celdas con inmaduros: el dato sigue en
`layers.pools` (quinto valor) y los inmaduros se marcan en la vista de zoom, en cada charca. No hay selector de ese punto.

## Nota de escala (2026-12-19, `docs/scale.md`)

Selectores nuevos; ninguno de los anteriores cambia. La geometría está en `frontend/src/scale.ts`.

| Selector | Qué es |
|---|---|
| `div[aria-label="scale bar"][data-m][data-px]` (`hidden` sin mapa) | barra de escala de la vista: `data-m` son los metros de la barra y `data-px` su longitud en px; el texto (`span.scale-text`) es la etiqueta (`10 m`, `2 km`…). Redondeada a 1, 2 o 5 × 10ⁿ m |
| `p[aria-label="cell size"][data-width-m][data-height-m]` | tamaño de la celda en metros, ancho y alto (`Cell size: 1 km × 1 km (square)`). Si el motor no envía `cell_m`, dice que se supone 1 km |
| ~~`div[role="group"][aria-label="metric zoom controls"]`~~ | **Retirado (enmienda de 2026-12-20).** El zoom métrico no tiene botones: no hay `button[aria-label^="metric "]`. Se cambia con la rueda, el arrastre y las teclas (sección «Zoom por rueda y arrastre») |
| `p[aria-label="metric window"]` (`hidden` salvo con una celda en vista) | nota de la ventana: con una celda en vista la ventana es la celda entera al principio, y la nota lo dice. `data-side-m` es su lado en metros, `data-left-m` y `data-top-m` su esquina noroeste (metros desde la de la celda) |

## Zoom por rueda y arrastre (enmienda de 2026-12-20, plan `abm-en-directo.md` §8)

Enmienda aprobada por el autor. Retira los botones del zoom métrico (`metric zoom`, `metric zoom in/out`, `metric pan …`,
`metric back to cell`) y el rectángulo de arrastre (`div.drag-box`). Segunda parte (2026-12-20, aprobada por el autor): se
retira también el bloque «Precise zoom» entero (`details.precise-zoom`: sus campos numéricos, «Zoom» y «Zoom out»). Todo el
zoom queda en la rueda, el arrastre y el teclado; el rango de celdas se toma con Shift+Intro sobre dos celdas, y el territorio
entero con «Show whole map», Escape o doble clic.

- **Rueda** sobre el mapa: cada muesca (100 px de rueda; la rueda de un trackpad suma sus movimientos hasta 100) acerca
  (hacia arriba) o aleja, centrada en el puntero. La cadena es: territorio entero → rangos de celdas → una celda → su
  ventana métrica (la celda entera, y después la mitad del lado, hasta 10 m). Acercar divide por dos (redondeando hacia
  arriba en los rangos, con un mínimo de una celda); alejar multiplica por dos (hasta el territorio o la celda entera). El
  punto bajo el puntero se queda en su sitio. Fuera de añadir, la vista de una celda sale hacia los rangos; en añadir no
  (la vista debe mantener la celda de la adición).
- **Arrastre** sobre el mapa: desplaza, nunca amplía. Con un rango de celdas, mueve las celdas por celdas enteras (la vista
  se mueve al revés; la rejilla queda dentro del territorio). Con una ventana métrica, mueve la ventana en metros, dentro de la
  celda. Con la celda entera no hace nada. Un arrastre de menos de 6 px es un clic. Tras un arrastre, el clic que lo termina no
  abre el menú de la celda ni elige un individuo.
- **Clic sin arrastre**: el de la celda (U1) y el de individuo (U10), como antes.
- **Teclado** (foco en el mapa o en la página, nunca en un campo): `+` o `=` acerca alrededor de la celda con el foco (o del
  centro de la vista), `-` aleja, `0` vuelve a la celda entera (con una celda en vista), las flechas desplazan una cuarta
  parte de la ventana métrica, `Shift`+flechas desplazan las celdas de la vista una celda, y `Escape` vuelve a la celda
  entera y, desde ella, al territorio. Las flechas sin `Shift` sobre un rango de celdas mueven el foco entre las celdas (como
  antes).
- **Accesibilidad**: las celdas siguen siendo `[role="gridcell"]` con su nombre y su foco (U2), y el menú de celda sigue
  abriéndose con Intro o Espacio. `p.drag-hint` explica los gestos.

Escala del dibujo: los símbolos de mosquito, persona, enjambre, picadura y charca se dibujan con su mínimo de accesibilidad
y se amplían cuando el tamaño real es menor; la leyenda lo dice una sola vez. Las charcas, las personas (en el zoom
métrico), el radio del enjambre (0,5 m) y su zona de captura (0,7 m) se dibujan a su tamaño real. Los machos de un enjambre
se dibujan dentro de `swarm_radius_m` alrededor del sitio: su posición es ilustrativa.

## Nota de geometria del dibujo (2026-12-19, Grupo J: L58-L60)

Selectores nuevos; ninguno de los anteriores cambia. Publican lo que el canvas de la celda en vista dibuja, para que los
pruebas lo lean sin mirar pixeles. La lista es visualmente oculta (clase `visually-hidden`, fuera del ojo y del orden
de tabulacion) y se rellena en cada pintado de la vista de una celda; con mas de una celda, o sin zoom, queda vacia.

| Selector | Que es |
|---|---|
| `ol[aria-label="drawn geometry"][data-ppm][data-total]` (`data-truncated` si hay mas de 400 mosquitos o personas) | la geometria de la celda en vista; `data-ppm` son los px por metro de la vista |
| `li[data-kind="pool|swarm|swarm-male|mosquito|person"][data-id][data-x-m][data-y-m]` | un elemento dibujado; `data-x-m` y `data-y-m` son sus metros desde la esquina noroeste de la celda |
| `data-r-m` (charca, enjambre) | el radio del circulo tal como se dibuja: el real (sqrt(area/pi)) donde la charca mide mas que su marca minima; el del enjambre (0,5 m) solo si se dibuja (2 px o mas) |
| `data-capture-m` (enjambre) | la zona de captura, solo si se dibuja |
| `data-area-m2` (charca) | el area de la charca en el registro |
| `data-swarm-id` (`swarm-male`) | el enjambre al que pertenece el macho |
| `data-illustrative="true"` (`swarm-male`) | la posicion del macho es ilustrativa (dentro de swarm_radius_m del sitio) |
| `data-occupancy` (enjambre) | los machos del sitio |
| `data-state` (persona, mosquito) | el estado SEIR de la persona o el estado de infeccion del mosquito |

Ademas, la leyenda de la vista de zoom: `p[aria-label="zoom hint"]` lleva el texto de la nota de simbolos (la que dice
que los simbolos estan ampliados y que los machos del enjambre son ilustrativos).

## Pestaña Scenarios (adición)

Selectores nuevos; ninguno de los anteriores cambia. El código está en `frontend/src/scenarios-screen.ts`; el visor
es `mount(doc, root, backend, { readOnly: true })` de `ui.ts`.

La pestaña lista **escenarios**, no pruebas. Un escenario es uno de los 31 casos de comportamiento del ABM (`E00`…`E22` sin
`E12` ni `E17`, `E24`…`E28`, `E-DF`, `E40`…`E42`; `E12`, `E17` y `E23` están retirados y sus ids no se reutilizan). Cada escenario tiene **checks**: las expectativas de su especificación (`source`
`expectation`) y las pruebas de la suite ABM que lo ejercitan (`source` `test`). Una prueba (una función de pytest) no
aparece nunca en la pestaña: ni como entrada de la lista ni en la barra derecha.

Forma de una entrada del catálogo (`scenarios/catalogue.json`, `{version, source, scenarios: [...]}`; también una lista
suelta): `id`, `title`, `description`, `setup`, `implies`, `expected`, `closes`, `today`, `implemented` (`boolean`; `false`
para un escenario que el sistema aún no implementa: se lista en gris y no se abre ni se ejecuta), `executable_today`, `mode`,
`seed`, `days`, `variant` (`string|null`), `variants`, `seeded` (`{mosquitoes, people, aquatic}`),
`paper_refs` (`string[]`), `checks` (`{source, name, asserts, node_id?, ...}`), `status` (`passed|failed|not run|reported`; `reported` solo en los escenarios que reportan valores, ver más abajo),
`reason`, y opcionales `failures` (los checks que fallaron en la última ejecución), `duration_s` y `has_recording`.

Botón de la barra y página:

| Selector | Qué es |
|---|---|
| `button[data-screen="scenarios"][aria-label="scenarios screen"]` | botón de la barra que muestra la pestaña (`aria-pressed` como los otros) |
| `main#scenarios-app.scenarios-app` (`hidden` fuera de la pestaña) | la página de la pestaña |

Lista (sin controles de simulación):

| Selector | Qué es |
|---|---|
| `section[aria-label="scenario list"]` | la búsqueda y la lista; oculta mientras se ve un escenario |
| `input[type="search"][aria-label="search scenarios"]` | búsqueda: filtra por id, título y descripción (sin distinguir mayúsculas; un id exacto lista solo ese; cada palabra debe aparecer) |
| `p[role="status"]` (texto `No scenario matches`, `hidden` si hay coincidencias) | ningún escenario coincide |
| `p[role="alert"]` (`hidden` si todo va bien) | el catálogo no se pudo cargar |
| `article[aria-label="scenario"][data-id="<id>"]` | una entrada de la lista, como una entrada de blog: `h3` con `button[data-open]` (el título, que abre el escenario), `p.scenario-description` y `p.scenario-meta` con `span.scenario-id`, `span.badge[data-status]` (`passed`, `failed`, `not run`) y `span.running-mark[data-running]` (`hidden` si no corre) |
| `article[aria-label="scenario"][data-id="<id>"][aria-disabled="true"]` (solo si `implemented` es `false`) | una entrada en gris: el bloque entero con fondo `--surface-3` y borde discontinuo; el título es un `h3` con texto plano, **sin** `button[data-open]` ni ningún otro botón, y la entrada no abre el visor. Su texto es el color `--muted` (contraste 5,0:1 sobre el bloque en claro, 6,4:1 en oscuro), no opacidad. Lleva `span.badge.badge-unimplemented[data-implemented="false"]` con el texto `Not implemented`. Sigue en la lista y en la búsqueda, y no tiene control de ejecución |
| `p.scenario-failures` dentro de la entrada (texto `N failed checks`, una línea) | solo si el escenario está `failed` y tiene `failures`; `N failed check` en singular |

Visor (`section[aria-label="scenario viewer"]`, oculto fuera del visor):

| Selector | Qué es |
|---|---|
| `div.viewer-bar` (primer hijo de `div.viewer-main`) | la barra de controles encima del visor: `back to list`, `run scenario`, `p[aria-label="run status"]` y `replay controls` (con `step n of N`). Solo clase, ningún `aria-label` nuevo. El visor (`div.viewer-app`) va debajo, y la tarjeta `aside[aria-label="scenario info"]` es la segunda columna de `div.viewer-layout` (con su propio desplazamiento); sin desbordamiento horizontal de la página a 1280 y 390 px (`frontend/tools/layout_snapshot.ts`) |
| `button[aria-label="back to list"]` | vuelve a la lista; la búsqueda se conserva |
| `p.empty` (texto `This scenario has no recording yet`, `hidden` si hay grabación) | el escenario no tiene grabación; el visor no ofrece reproducción |
| `p.empty` (segundo, texto `Press Run scenario to run it`, `hidden` salvo sin grabación y con lanzamiento disponible) | indica cómo obtener la grabación |
| `div[role="group"][aria-label="replay controls"]` (`hidden` sin grabación) | controles de la reproducción |
| `button[aria-label="play"]` / `[aria-label="pause playback"]` | reproducir y pausar; `disabled` cuando no se ofrecen (al final, o mientras reproduce) |
| `button[aria-label="step back"]` / `[aria-label="step forward"]` | un paso atrás y adelante; `disabled` en el primer y el último paso |
| `span.step-indicator` (texto `step N of M`) | el paso mostrado, de M |
| `div.viewer-app` (dentro de la sección del visor) | el visor de solo lectura: el mapa, el resumen, las series y el zoom son los del ABM en directo; no hay `[aria-label="launch form"]`, `[aria-label="toggle launch panel"]`, `[aria-label="edit tools"]`, `[aria-label="continue"]`, `[aria-label="pause"]` ni edición de individuos |

Barra derecha del visor (`aside[aria-label="scenario info"]`, clase `scenario-info`): solo la información del escenario.

| Selector | Qué es |
|---|---|
| `aside[aria-label="scenario info"] > p.scenario-id` | el id |
| `aside[aria-label="scenario info"] > h2` | el título |
| `section[aria-label="purpose"]` (`h3` «Purpose», `p`) | la descripción |
| `section[aria-label="setup"]` (`h3` «Setup», `p`) | la preparación |
| `section[aria-label="implies"]` (`h3` «What a pass or a fail implies», `p`) | lo que implica un paso o un fallo |
| `section[aria-label="expected"]` (`h3` «Expected», `p`) | lo esperado |
| `section[aria-label="today"]` (`h3` «What the system does today», `p`) | lo que hace hoy el sistema (el campo `today` del catálogo); va después de «Expected» |
| `section[aria-label="closes"]` (`h3` «Closes», `p`) | lo que cierra el escenario |
| `section[aria-label="paper references"]` (`hidden` sin referencias) > `ul > li` | las referencias de papers |
| `section[aria-label="seeded"]` > `dl > dd[data-field]` | `data-field` = `mosquitoes`, `people`, `aquatic` (recuentos), `mode`, `seed`, `days`; y `p[data-variant]` con «Variant shown: X» (`hidden` si la variante es `null`) |
| `section[aria-label="checks"] > ul > li[data-source][data-status]` | los checks declarados: `span.source-badge[data-source]` (`expectation` o `test`), `strong.check-name`, `span.check-status[data-status]` y `p.check-asserts`. El estado de **cada** check es el suyo en la última ejecución (`checks[].status` de `result.json`): `passed`, `failed`, `skipped` o `not run` (antes de ejecutar, o `pending`). La palabra visible del `span.check-status` es el mismo valor que su `data-status` (estado en palabra y en color: verde, rojo, ámbar, neutro; nunca solo color). Los nombres largos se parten dentro de la barra |
| `section[aria-label="result"]` > `p[aria-label="scenario result"][data-status]` | el resultado: `passed`, `failed` o `not run` |
| `section[aria-label="result"]` > `p[aria-label="scenario reason"]` (`hidden` sin motivo) | el motivo del fallo |
| `section[aria-label="failed checks"]` (`hidden` si ninguno falla) > `ul > li[data-source]` | los checks que fallaron: `strong.check-name`, `p.check-assertion`, `dl.check-values` con `dt` «observed» y «expected» y `dd[data-observed]` / `dd[data-expected]` (JSON), y `p.check-message` si lo hay |

Modo de solo lectura de `mount` (`ui.ts`): con `{ readOnly: true }` no se añaden el formulario de lanzamiento, su
botón de plegar, la barra de continuar, pausar y «hasta el día», las herramientas de edición, el panel de constantes
(sus botones aplican valores) ni las ediciones de un individuo; un lanzamiento no ocurre; tampoco se repite `header.app-header` (la pestaña ya está bajo el encabezado de la aplicación). Sin la opción, la página es la
de siempre.

### Pestaña Scenarios: individuos de la grabación (formato versión 2)

Con la vista en una sola celda, el visor de la pestaña lista los individuos de la celda (mosquitos, personas, charcas) y, con
1 a 36 celdas, dibuja el zoom con sus individuos, igual que la pestaña Simulation. La grabación los lleva así
(`recording.py`: `build_census`, `build_pool_table`; `frontend/src/census.ts`): cada fotograma tiene `census`
(`{per_cell, cells: [{cell, m, m_total, p, p_total, l, s, b, b_total}]}`, por celda y en forma compacta con las posiciones en metros) y la
grabación tiene `pools` (la tabla de las charcas, una vez: su lugar no cambia; cada fotograma lista solo las que tienen agua o inmaduros).
`RecordingBackend` responde con una celda: `individuals` y `detail` de esa celda del fotograma actual; con 2 a 36: `detail`; con más:
agregados (`individuals` y `detail` nulos). La forma es la del backend en vivo.

Tope: por celda y por tipo se guardan a lo sumo `per_cell` individuos (muestra con paso fijo; `<tipo>_total` cuenta los de la celda).
Cuando el visor muestra una muestra lo dice: `section[aria-label="individuals"] > p[aria-label="sample note"]` (clase `sample-note`, solo si hay
nota) con el texto `Showing mosquitoes 100 of 1,234, …: the recording keeps at most 100 of each kind per cell.`, y el `detail` lleva
`*_total` y `*_stride` (el zoom dibuja `p.zoom-sample`, como en vivo). Una grabación hecha sin individuos (`MAL_RECORDING_INDIVIDUALS_PER_CELL=0`)
muestra en esa misma nota `This recording holds no individuals: run the scenario again` y no dice que la celda esté vacía.
Variable de ambiente del grabador: `MAL_RECORDING_INDIVIDUALS_PER_CELL=<n>` (por defecto 100; 0 = sin individuos).

El `version` de la grabación es 2. Una grabación de versión 1 (de antes) no se carga: el visor dice
`The recording could not be loaded: this recording was made by an older version of the recorder (version 1, expected 2): run the scenario again`
y ofrece `Run scenario` (la grabación se rehace ejecutando el escenario otra vez).

## Pestaña Scenarios: ejecutar (adición)

La aplicación lanza el ejecutor de escenarios del espacio de trabajo guardado (`<workspace>/mal-ui/tools/run_scenario.py`) como
subproceso, de a uno. El código está en `src-tauri/src/scenario_jobs.rs`; los comandos en `src-tauri/src/app.rs`. Los
comandos responden como los de datos: `{ok:true, ...}` o `{ok:false, reason}`. El ejecutor escribe en la carpeta
superpuesta `<app data>/scenarios` (`<id>/result.json` y `<id>/<id>.recording.json`).

| Comando (`invoke`) | Argumentos | Respuesta |
|---|---|---|
| `scenario_run_available` | ninguno | `{ok:true, available:bool, reason?}`: `available` solo con un espacio de trabajo válido guardado, el ejecutor en él y un python (`.venv/bin/python`, o `python3` en el `PATH`); `reason` dice qué falta |
| `scenario_run` | `{id}` | `{ok:true}` arranca la ejecución; `{ok:false, reason}` si el id no es `E` seguido de dos o más dígitos, o `E-DF` (`the scenario id is not valid`), si ya hay una ejecución (`a scenario run is already active`) o si no se puede ejecutar (el motivo de `scenario_run_available`) |
| `scenario_overlay` | ninguno | `{ok:true, report, recordings}`: `report` es el contenido de `report.json` de la carpeta superpuesta (`{generated, results: {<id>: {status, reason, duration_s, checks, failed}}}`), o `null` si no hay; `recordings` son los ids con un archivo en `recordings/`. La entrada del catálogo toma `status`, `reason` y `duration_s` del resultado, y `failures` de `failed`; sus `checks` declarados no cambian. Si el resultado trae `mismatches`, la entrada los toma también (ver «escenarios que reportan valores») |
| `scenario_overlay_recording` | `{id}` | `{ok:true, recording}`: el JSON de `<id>/<id>.recording.json`, o `null` si no hay; un id no válido es `{ok:false, reason}` |

Evento `scenario-run`, con `{id, state, message?}`:

| `state` | Cuándo | `message` |
|---|---|---|
| `running` | al arrancar la ejecución | no |
| `finished` | el ejecutor acaba con código 0 y escribió `result.json` durante esta ejecución | no |
| `failed` | el ejecutor no arranca, acaba con otro código o por señal, o con código 0 sin resultado | la última línea de su salida de error (o `the scenario runner ended with code N`) |

Un escenario que falla un check no es un fallo de la ejecución: el ejecutor sale con 0 siempre que escriba `result.json` (estado
`passed`, `failed` o `not run`; 2 si los argumentos no valen, 3 si se cae). El resultado `failed` y sus checks fallidos están
en `<id>/result.json`. Mientras una ejecución está activa, la siguiente se rechaza.

### Pestaña Scenarios: lanzar desde el visor (adición, frontend)

Selectores nuevos; ninguno de los anteriores cambia. Código: `frontend/src/scenarios-screen.ts` (la pantalla) y
`frontend/src/scenarios-backend.ts` (la fuente de la ventana, `createScenarioSource(hasTauri)`: lee el catálogo empaquetado
y lo cubre con el informe de la superposición, y pide los comandos y el evento de arriba). En el navegador la fuente es
`FetchScenarioSource`, sin lanzamiento: no aparece ningún control de lanzamiento. Esa fuente lee
`scenarios/catalogue.json` (una lista, o un objeto con `scenarios`) y `scenarios/recordings/<id>.recording.json`; un
archivo que no existe (404) es `null`, que es lo normal en el navegador, pues las grabaciones no se versionan.

Visor (`section[aria-label="scenario viewer"]`):

| Selector | Qué es |
|---|---|
| `button[aria-label="run scenario"]` | lanza el escenario abierto, en la columna del visor (nunca en la barra derecha). Oculto solo si la fuente no lanza (una página del navegador). Visible y `disabled` si `scenario_run_available` dice `available:false` (sin espacio de trabajo de desarrollo) o hasta que se sabe, y `disabled` mientras corre cualquier escenario (una ejecución a la vez) |
| `p[aria-label="run status"]` (texto `Running…`, `hidden` si no corre) | el escenario abierto está corriendo |
| `p[aria-label="run unavailable"]` (texto `Running a scenario needs the development workspace (<motivo>)`, `hidden` salvo si no está disponible) | la nota que dice que ejecutar un escenario necesita el espacio de trabajo, con el motivo entre paréntesis |

Entre la lista y el visor (visible en las dos vistas):

| Selector | Qué es |
|---|---|
| `p[role="alert"][aria-label="run failed"]` (`hidden` sin error) | el motivo de un lanzamiento rechazado, o el `message` de un evento `failed`; el botón vuelve a estar activo |

Lista:

| Selector | Qué es |
|---|---|
| `article[aria-label="scenario"][data-id="<id>"] span.running-mark[data-running]` (texto `running`, `hidden` si no corre) | la entrada corre ahora (es el progreso que se muestra en la lista) |

La lista no tiene ningún control de lanzamiento: ni un botón «Run scenario» por entrada.

Al terminar un run (evento `finished`), la pantalla vuelve a leer el escenario: el resultado nuevo sustituye al empaquetado
en la barra lateral (`aside[aria-label="scenario info"]`) y en el `span.badge[data-status]` de la lista. Si el visor muestra
ese escenario, se reabre con la grabación nueva en el paso 1 (`step 1 of N`). Si no, la lista se actualiza y el visor
queda como estaba.

### Pestaña Scenarios: sin grabación y ganchos de prueba (adición)

Visor: si la grabación del escenario existe pero no tiene ningún fotograma (una ejecución que se paró antes de grabar uno),
`section[aria-label="scenario viewer"] p.empty` dice `The run recorded no frames`; no se ofrece reproducción y el resultado
sigue en la barra derecha. Es distinto de `This scenario has no recording yet` (el escenario nunca se ejecutó).

Ganchos de prueba del grabador (`mal_core/abm/tests/scenarios/recording.py`, leídos por `RecordingListener` al construirse; sin
definir no cambian nada, y la aplicación no los define). Los usan las pruebas de aceptación V17 y V22 de la pestaña, a través de
`mal-ui/tests/live/real_scenarios.py`, y V20 a través del espacio de trabajo de prueba de `real_scenarios_app.py`:

| Variable | Efecto |
|---|---|
| `MAL_RECORDING_PUBLISH_LOG=<archivo>` | cada fotograma que el grabador construye se añade al archivo, una línea JSON con `day`, `summary` y `map` (lo que el motor publicó, antes de compactar) |
| `MAL_RECORDING_FAIL_ON_DAY=<n>` | el grabador lanza `RuntimeError("injected failure on day n")` desde el bucle del motor en el día `n`: la ejecución acaba como un fallo del motor que nombra el día (`result.json` con estado `failed`). Con `n` ≤ 1 lanza antes del primer fotograma: no se graba ninguno y no se escribe archivo |

### Pestaña Scenarios: escenarios que reportan valores del paper (adición)

Un escenario **reporta** cuando su catálogo declara `targets`: valores del paper contra los que se compara la simulación.
No tiene `passed` ni `failed`: su estado es `reported` y su tarjeta muestra la diferencia en lugar del veredicto. Un
escenario sin `targets` (o con la lista vacía) se ve como siempre. La pantalla no sabe qué escenarios son; lo sabe el
catálogo. Lo que escribe el ejecutor (`result.json`, `report.json`) lo fija el backend; esta sección describe lo que la
pantalla lee.

Forma del catálogo: `targets` = lista de `{id, quantity, unit, expected:{point, se, low, high, stated_as}, source:{ref, locator}, seeds:{first, count}}`,
con `stated_as` = `point|point_se|interval|range`. `point` y `se` para valores puntuales; `low` y `high` para intervalos y rangos.

Forma del resultado: `mismatches` = lista, una por target, de `{target, quantity, unit, expected, source, simulated:{mean, sd, se, n, ci95:[lo, hi], values}, mismatch:{signed, relative_pct, interval_distance, interval_status, z}}`.
`interval_status` es `inside`, `outside` o `overlap-only` (o `null` si el target no es intervalo); `relative_pct` y `ci95` pueden ser `null`. Un resultado anterior sin `mismatches` se muestra igual, con la expectativa y sin veredicto.

Tarjeta de la lista (la misma `article[aria-label="scenario"][data-id]` de arriba):

| Selector | Qué es |
|---|---|
| `span.badge[data-status]` de un escenario que reporta | texto `reported` (no `passed`, `failed` ni `not run`); `data-status` sigue siendo el estado (`not run`, `reported`) |
| `ul.target-lines > li` (una por target) | antes de ejecutar: `<quantity>: Expected <valor> (<ref>)`, p. ej. `Days with water per pool: Expected 61.8 (Minakawa 2005)`; sin veredicto. Tras ejecutar, con su mismatch: `<quantity>: expected <valor>, simulated <media>, mismatch <signo><valor>`, más ` (<signo><relative_pct> %)` solo si `relative_pct` no es `null`, y `, inside|outside|overlap-only` al final si el target es intervalo. Ejemplo: `Days with water per pool: expected 61.8, simulated 58.2, mismatch -3.6 (-6 %)` |

En la tarjeta de un escenario que reporta no aparece `passed`, `failed` ni `p.scenario-failures`.

Visor (`section[aria-label="mismatch"]`, dentro de `div.viewer-main`, justo después de `div.viewer-app`; `hidden` si no hay `mismatches`):

| Selector | Qué es |
|---|---|
| `h3` «Mismatch with the paper» | el título de la sección |
| `ul.mismatch-list > li[data-target]` | un target: `p.target-quantity` con `<quantity> (<unit>)` y, en `dl.target-values`, tres pares `dt`/`dd`: `dd[data-expected]` (`61.8, SE 10.5, Minakawa 2005, Table 1`; en un intervalo, `interval 40 to 80, <ref>, <locator>`), `dd[data-simulated]` (`58.2, 95 % CI 55.6 to 60.8, 10 seeds`; `no 95 % CI` si no hay intervalo) y `dd[data-mismatch]` (el signo en texto: `-3.6 (-6 %)`, o `+28, outside`) |
| `svg.mismatch-plot[role="img"][aria-label]` (dentro de cada `li`) | el gráfico: eje divergente centrado en el valor del paper (cero; el punto medio del intervalo si el paper no da punto). `line.plot-zero` (el cero), `rect.plot-expected` (la banda del paper, discontinua: ±SE, o el intervalo), `line.plot-ci` ×3 (el intervalo simulado de 95 % con sus topes) y `circle.plot-mean` (la media simulada). Su `aria-label` es la misma frase que la línea de la tarjeta tras ejecutar |

Color: secundario. Cada elemento tiene además su forma (banda discontinua, topes, punto relleno) y el texto lleva el signo y el veredicto.
Contraste (la paleta del proyecto, en claro y en oscuro): el texto (`--ink`, `--muted`, `--accent`) queda por encima de 4,5:1 (5,8:1 o más); los gráficos (`--ser-eggs` y `--ser-adults`) por encima de 3:1 (mínimo 3,9:1 en claro, en `--ser-eggs`).
Accesibilidad: ni la sección ni sus valores llevan `aria-live`; no hay controles nuevos.

En la barra derecha, `section[aria-label="result"] > p[aria-label="scenario result"][data-status]` dice `reported` para un escenario que reporta; `data-status` es su estado (`not run` antes de ejecutar, `reported` después).
