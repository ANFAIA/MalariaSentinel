# Paleta de la simulación

Decisión del autor: los colores de la simulación deben ser accesibles para personas con daltonismo. La paleta
es **Okabe-Ito** (Okabe y Ito, 2008). **Trubetskoy** cubre tres categorías de la vista de zoom que Okabe-Ito no
puede cubrir, y tres categorías más son **neutras** (blanco y grises), porque no quedaba color. Las charcas se dibujan
**siempre como círculos**; las de ciudad, como círculos rayados.

Regla de diseño de la revisión: **el color no es la única clave**. Cada categoría tiene además una forma o una marca
propia, de modo que sigue distinguiéndose en escala de grises y con protanopia, deuteranopia o tritanopia.

El código es la fuente: `mal-ui/frontend/src/palette.ts`. Ningún otro archivo escribe un hex de categoría, serie o
rampa. `style.css` repite los valores que pinta como tokens `--pal-*` y `--ser-*`, y `palette.test.ts` comprueba que
coinciden.

## 1. Individuos de la vista de zoom: color y marca

| Elemento | Antes | Después (color) | Marca propia (forma y contorno) |
|---|---|---|---|
| Persona S (susceptible) | `#7896c8` | Okabe azul cielo `#56B4E9` | cuadrado con contorno fino negro |
| Persona E (expuesta) | `#ebb43c` | Okabe amarillo `#F0E442` | cuadrado con contorno **grueso** negro |
| Persona I (infecciosa) | `#dc3c3c` | Okabe bermellón `#D55E00` | cuadrado con **contorno blanco exterior** |
| Persona R (recuperada) | `#5abe78` | Okabe verde azulado `#009E73` | cuadrado con **contorno blanco interior** |
| Hembra en búsqueda de huésped | `#ffbe3c` | Okabe naranja `#E69F00` | disco **liso** |
| Hembra alimentada con sangre | `#be6ef0` | Okabe púrpura rojizo `#CC79A7` | disco con **punto negro central** |
| Hembra grávida | `#ff3ca0` | Okabe azul `#0072B2` | disco con **doble anillo** interior (negro y blanco) |
| Macho | `#e2dccd` | Okabe negro `#000000` | triángulo con **contorno blanco** |
| Infecciosa | anillo `#ff2828` | **blanco** `#ffffff`, anillo **grueso** con contorno negro exterior | anillo grueso (no depende de un color) |
| Inseminada | anillo punteado `#e2dccd` | blanco, anillo punteado fino | anillo punteado |
| Charca húmeda | `#1e78d2` | Trubetskoy cian `#42d4f4` | círculo **lleno** |
| Charca seca | `#dec48c` (arena) | **gris claro** `#e4e7ee` (neutro) | círculo **hueco y punteado** |
| Charca de ciudad (`urban`) | cuadrado azul | círculo **rayado** (líneas a 45°, recortadas al círculo), con el color de su estado | rayas |
| Inmaduros en la charca | punto `#ff9628` | punto blanco con contorno negro | punto |
| Grupo de charcas o individuos | cuenta sobre el color del grupo | cuenta `xN` en blanco | círculo con la cuenta |
| Enjambre | rombo punteado `#e2dccd` | Trubetskoy lima `#bfef45` **sólido** | rombo sólido con contorno negro |
| Picadura | cruz `#ffd25a` | **gris** `#b8c0cc` (neutro) | cruz |
| Vuelo | línea `#ffbe3c` tenue | Trubetskoy albaricoque `#ffd8b1` | línea **discontinua**, más gruesa y opaca |
| Individuo enfocado | halo blanco | blanco | anillo blanco |

Okabe-Ito cubre personas (4), hembras (3) y macho (1, el negro): los ocho colores. Trubetskoy: cian, lima y
albaricoque. Neutros: blanco (infecciosa), gris claro (charca seca) y gris (picadura).

Mapa y series:

| Elemento | Antes | Después |
|---|---|---|
| Densidad por celda | viridis | rampa azul (sección 2) |
| Humedad por celda | `#dbe9f7` → `#08306b` | misma rampa azul |
| Celda sin adultos / sin charcas | `#3a3e46` / `#262a31` | `#1c2026` |
| Humanos (transmisión) | gris → `#d63030`; expuestos amarillo tenue | gris oscuro → bermellón; expuestos amarillo |
| Series de población (adultos, huevos, larvas, pupas) | `#ffd680`, `#ffaa28`, `#3cc878`, `#e650b4` | naranja, azul cielo, verde azulado, púrpura rojizo |
| Series SEIR (S, E, I, R) | las de las personas | las de las personas |
| Picaduras (barras) | `#ffd25a` | gris `#b8c0cc` |
| Infecciosos (serie) | `#ff2828` | bermellón `#D55E00` |
| Lluvia / temperatura | `rgba(70,130,220,.75)` / `#ff785a` | azul `#0072B2` / amarillo `#F0E442` |
| Gráficos SVG, tema claro | `#1f5fa8 #b4530a #0d6b43 #7142c9` (por índice) | por nombre de serie (sección 4) |
| Gráficos SVG, tema oscuro | `#8ec0ff #ffb47c #76e4a8 #c7aaff` (por índice) | por nombre de serie (sección 4) |

Sin cambios (cromo de la interfaz, no datos): colores de estado (`--st-*`), errores, tooltips
(`rgba(11,16,23,.94)`), la caja de selección del zoom (`#fbbf24`), el foco y los textos de la página.

## 2. La rampa de la densidad

Tres paradas: `#e6f5fd` (azul muy claro) en 0, `#56B4E9` (azul cielo) en 0,6 y `#0072B2` (azul Okabe) en 1. La
luminosidad CIE L* baja en cada paso: 96 → 70 → 46. Se eligió por tres razones:

- **Monótona en luminosidad**: más adultos, más oscuro. Se lee en escala de grises y con las deficiencias de visión
  de color.
- **Escalones separados**: la parada intermedia está en 0,6 y no en 0,5. Así 100k (0,83) y 1M (1) difieren al menos
  8 L* (`palette.test.ts`; hoy son 10,1). Con la parada en 0,5 la diferencia era menor.
- **Sin arcoíris**: el viridis anterior tenía verdes y amarillos que se confunden en deuteranopia y protanopia.

El extremo oscuro (`#0072B2`) contrasta 3,2:1 con la celda vacía (`#1c2026`).

## 3. Charcas

- **Siempre círculos.** `gif.ts` no tiene ninguna forma cuadrada para charcas. `poolMark` decide dos cosas, rayada
  (`habitat === "urban"`) y llena (`wet`). Lo comprueba `palette.test.ts`.
- **Ciudad** = `habitat === "urban"`, el valor que emite el motor (`mal-core/src/mal_core/abm/src/state_read.cpp`,
  `tn = {"open","crop","urban","surface","wetland"}`).
- **Rayado**: líneas diagonales cada 3,5 px (`PATTERN.hatchStep`), recortadas al círculo con `clip()`.
- **Húmeda o seca sin depender del color**: húmeda = lleno; seca = hueco con contorno punteado (`PATTERN.dash`).
- **Grupo de charcas**: círculo con la cuenta `xN`; húmedo lleno, seco hueco.

## 4. Series de los gráficos SVG

Cada serie tiene su clave por nombre (`seriesKey`). Su color sale de `SERIES_LIGHT` o `SERIES_DARK` y llega a la
página como `--ser-<clave>`.

- **Tema claro**: el azul cielo y el amarillo no llegan a 3:1 sobre blanco. La serie E va en púrpura rojizo (3,06:1)
  y la S en azul Okabe. El fondo del gráfico es la superficie del tema (blanco en claro).
- **Tema oscuro**: azul cielo, amarillo, naranja y bermellón (todos ≥ 3:1 sobre `#131a24`).
- **Redundancia**: algunas series van discontinuas (`SERIES_DASH`): huevos punteados, E discontinua, pupas en
  trazo-punto y humedad discontinua. Cada gráfico lista el nombre de sus series junto a la muestra de color.

## 5. Por qué Trubetskoy, y qué es neutro

La vista de zoom puede mostrar a la vez más categorías que colores Okabe-Ito legibles. En un fondo oscuro el negro no
se ve, así que quedan siete cromáticos. Okabe cubre personas (4), hembras (3) y macho (negro con contorno blanco).
Quedan tres categorías que Okabe no cubre: **charca húmeda**, **enjambre** y **vuelo**. Trubetskoy les da cian,
lima y albaricoque. Otras tres se resuelven con neutros, porque una cuarta paleta de color habría competido con las
personas: **infecciosa** (blanco), **charca seca** (gris claro) y **picadura** (gris).

**Advertencia sobre los hexadecimales de Trubetskoy**: no están verificados contra la fuente. La página de
origen (sashamaps.net) no devolvió la tabla en la sesión que los escribió. Los valores son los publicados en su
paleta de 20 colores, según ese conocimiento, y **el autor debe comprobarlos**.

## 6. Contrastes (fondo oscuro `#0d0f13`)

| Elemento | Color | Contraste |
|---|---|---|
| Persona E / hembra en búsqueda | `#F0E442` / `#E69F00` | 14,5 / 8,5 |
| Persona S / I / R | `#56B4E9` / `#D55E00` / `#009E73` | 8,3 / 5,0 / 5,6 |
| Hembra alimentada / grávida | `#CC79A7` / `#0072B2` | 6,3 / 3,7 |
| Charca húmeda / seca | `#42d4f4` / `#e4e7ee` | 10,9 / 15,5 |
| Infecciosa / picadura / vuelo / enjambre | `#ffffff` / `#b8c0cc` / `#ffd8b1` / `#bfef45` | 19,2 / 10,5 / 14,3 / 14,3 |
| Macho (negro, con contorno blanco) | `#000000` | 1,1 sobre el fondo; contorno blanco 19:1 |
| Rampa, extremo oscuro sobre celda vacía | `#0072B2` / `#1c2026` | 3,2 |
| Texto sobre el panel | `#e4e7ee` / `#171a20` | 14,1 |

Los tests exigen ≥ 3:1 para gráficos (WCAG 1.4.11) y ≥ 4,5:1 para texto.

## 7. Leyenda

La leyenda de la vista de zoom nombra cada símbolo **por su forma y su estado**, no por su color (p. ej. «person I
(white outer edge)», «infectious (thick ring)»). Va sobre una tarjeta oscura para que el macho y el anillo blanco se
vean en tema claro y oscuro. Incluye las entradas de inseminada, el contador `xN`, la charca rayada (ciudad), la
charca seca y el halo del individuo enfocado.

## 8. Qué no se ha tocado

- **GIF del CLI** (`malariasim abm --gif`): su paleta vive en `mal-core/src/mal_core/abm/src/viz.cpp` y `viz_tx.cpp`
  (viridis para la densidad, colores propios). No se cambió; si quieres unificarla, esta paleta es la referencia.
- Los escenarios [UI] (L1–L55, DA1–DA13) y sus selectores no se han tocado ni ejecutado.

## 9. Imágenes de revisión

`mal-ui/tools/palette_preview.py` dibuja una escena sin simulación (una celda con individuos colocados a mano, con su
leyenda, y el mapa de densidad con su escala). Los colores y los tamaños no se copian: se leen de `palette.ts` y
`gif.ts` con node (`--experimental-strip-types`), los mismos módulos que importa la página. Las formas siguen a
`gif.ts` (`drawPerson`, `drawMosquito`, `drawPool`, `drawDetail`); si cambia el dibujo, hay que cambiar también la
herramienta.

```bash
python3 mal-ui/tools/palette_preview.py          # escribe mal-ui/tools/out/preview_*.png
```

Salidas: `preview_normal.png`, `preview_protanopia.png`, `preview_deuteranopia.png`, `preview_tritanopia.png`,
`preview_grayscale.png`. Las deficiencias usan las matrices de Machado, Oliveira y Fernandes (2009), severidad 1,0, en
RGB lineal. La escala de grises usa la luminancia de WCAG.
