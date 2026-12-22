# Paleta de la simulación

Decisión del autor: los colores de la simulación deben ser accesibles para personas con daltonismo. La paleta
es **Okabe-Ito** (Okabe y Ito, 2008). **Trubetskoy** cubre tres categorías de la vista de zoom que Okabe-Ito no
puede cubrir, y tres categorías más son **neutras** (blanco y grises). Las charcas se dibujan **siempre como
círculos**; las de ciudad, como círculos rayados.

Regla de diseño de las revisiones: **el color no es la única clave**. Cada categoría tiene además una forma o una
marca propia, y las categorías que comparten familia de tono están separadas por luminosidad (L*, CIE).

El código es la fuente: `mal-ui/frontend/src/palette.ts`. Ningún otro archivo escribe un hex de categoría, serie o
rampa. `style.css` repite los valores que pinta como tokens `--pal-*` y `--ser-*`, y `palette.test.ts` comprueba que
coinciden y que se cumplen las distancias de luminosidad.

## 1. Individuos de la vista de zoom: color, luminosidad y marca

| Elemento | Antes (color) | Después (color, L*) | Marca propia |
|---|---|---|---|
| Persona S (susceptible) | `#7896c8` | Okabe azul cielo `#56B4E9` (70) | cuadrado, contorno fino negro |
| Persona E (expuesta) | `#ebb43c` | Okabe bermellón `#D55E00` (54) | cuadrado, contorno **grueso** negro |
| Persona I (infecciosa) | `#dc3c3c` | Okabe azul `#0072B2` (46), el más oscuro | cuadrado, **contorno blanco exterior** |
| Persona R (recuperada) | `#5abe78` | Okabe púrpura rojizo `#CC79A7` (61) | cuadrado, **contorno blanco interior de 2,2 px** |
| Hembra en búsqueda de huésped | `#ffbe3c` | Okabe naranja `#E69F00` (71) | disco, **contorno negro grueso** |
| Hembra alimentada con sangre | `#be6ef0` | Okabe amarillo `#F0E442` (89) | disco con **punto negro central** |
| Hembra grávida | `#ff3ca0` | Okabe verde azulado `#009E73` (58) | disco con **doble anillo** interior y **halo blanco** |
| Macho | `#e2dccd` | Okabe negro `#000000` | triángulo con **contorno blanco** |
| Infecciosa | anillo `#ff2828` | blanco `#ffffff` (100), **banda de 4 px** con línea negra interior | banda gruesa |
| Inseminada | anillo punteado | blanco, **puntos finos** y punto central | puntos |
| Charca húmeda | `#1e78d2` | Trubetskoy rosa `#fabed4` (83), **contorno blanco** | círculo **lleno**, **sin marca interior**, mínimo **7 px** (mayor que la hembra) |
| Charca seca | `#dec48c` (arena) | gris claro `#e4e7ee` (neutro) | círculo **hueco, trazo largo** (6 y 3 px) con rayas **finas** |
| Charca de ciudad húmeda (`urban`) | cuadrado azul | círculo con rayas **gruesas y sólidas** (2,2 px cada 5 px) | rayas gruesas |
| Charca de ciudad seca (`urban`) | — | hueco punteado con rayas **finas** (0,8 px cada 3 px) | rayas finas |
| Inmaduros en la charca | punto `#ff9628` | punto blanco con contorno negro en el **borde** superior derecho (no en el centro), radio mínimo 3 px | punto en el borde |
| Grupo de charcas o individuos | cuenta sobre el color del grupo | cuenta `xN` en blanco | círculo con la cuenta |
| Enjambre | rombo punteado | Trubetskoy menta `#aaffc3` (94), **sólido** | rombo con contorno negro de **2 px** |
| Picadura | cruz `#ffd25a` | gris `#b8c0cc` (neutro) | cruz |
| Vuelo | línea tenue | Trubetskoy albaricoque `#ffd8b1` (89) | línea **discontinua** de 1,8 px, opacidad 0,85 |
| Individuo enfocado | halo blanco | blanco | anillo **discontinuo** de trazo 3/3 px |

Distancias de luminosidad que cumple la paleta (`palette.test.ts`):

| Grupo | Pares | Mínimo |
|---|---|---|
| Familia amarillo-oliva | E (54) / hembra en búsqueda (71) / enjambre (94) | ≥ 15 L* (17, 23, 39) |
| Familia azul | S (70) / charca húmeda (83) / grávida (58) | ≥ 12 L* (13, 12, 25) |
| Persona I frente a R | R (61) − I (46) | ≥ 15 L* |
| Tritanopía, rosa-salmón | búsqueda (71) / alimentada (89) / I (46) | ≥ 10 L* |

Tamaños mínimos (`gif.ts`, fijos en píxeles, valen en cualquier zoom): persona 14 px en la celda (`PERSON_HALF`), con
su letra de 10 px; charca mínimo 7 px en la celda (un disco de hembra mide 5,5 px) y 4,5 px en el grupo; punto de
inmaduros 3 px; iconos de la leyenda 18 px.

Mapa y series:

| Elemento | Antes | Después |
|---|---|---|
| Densidad por celda | viridis | rampa azul (sección 2) |
| Humedad por celda | `#dbe9f7` → `#08306b` | misma rampa azul |
| Celda sin adultos / sin charcas | `#3a3e46` / `#262a31` | `#1c2026` |
| Humanos (transmisión) | gris → `#d63030`; expuestos amarillo tenue | gris oscuro → bermellón; expuestos amarillo |
| Series de población (adultos, huevos, larvas, pupas) | `#ffd680`, `#ffaa28`, `#3cc878`, `#e650b4` | naranja, azul cielo, verde azulado, púrpura rojizo |
| Series SEIR (S, E, I, R) | las de las personas | las de las personas (E bermellón, I azul, R púrpura) |
| Picaduras en personas (línea, sólida) | gris `#b8c0cc` (barra única) | canvas naranja `#E69F00`; SVG claro `#D55E00`, oscuro `#E69F00` |
| Picaduras en animales (línea, discontinua `6 3`) | (no existía: el total iba en gris) | canvas azul cielo `#56B4E9`; SVG claro `#0072B2`, oscuro `#56B4E9` |
| Picaduras totales (barra; solo grabaciones sin el reparto) | gris `#b8c0cc` | sin cambio |
| Infecciosos (serie) | `#ff2828` | bermellón `#D55E00` |
| Lluvia / temperatura | `rgba(70,130,220,.75)` / `#ff785a` | azul `#0072B2` / amarillo `#F0E442` |
| Gráficos SVG, tema claro | `#1f5fa8 #b4530a #0d6b43 #7142c9` (por índice) | por nombre de serie (sección 4) |
| Gráficos SVG, tema oscuro | `#8ec0ff #ffb47c #76e4a8 #c7aaff` (por índice) | por nombre de serie (sección 4) |

Sin cambios (cromo de la interfaz, no datos): colores de estado (`--st-*`), errores, tooltips
(`rgba(11,16,23,.94)`), la caja de selección del zoom (`#fbbf24`), el foco y los textos de la página.

## 2. La rampa de la densidad

Tres paradas: `#e6f5fd` (azul muy claro) en 0, `#56B4E9` (azul cielo) en 0,75 y `#0072B2` (azul Okabe) en 1. La
luminosidad CIE L* baja en cada paso: 96 → 70 → 46.

- **100k y 1M separados 15,9 L*** (≥ 15 pedidos). La parada intermedia está en 0,75: con 0,6 la diferencia era de
  10 L*, y con 0,5 era menor. Así 100k (0,83) queda en 62 L* y 1M en 46 L*.
- **Monótona en luminosidad**: más adultos, más oscuro. Se lee en escala de grises y con deficiencias de color.
- **Celda vacía**: el extremo oscuro (`#0072B2`) contrasta 3,2:1 con `#1c2026`, y la celda vacía sigue contrastando.
- **Sin arcoíris**: el viridis anterior tenía verdes y amarillos que se confunden en deuteranopia y protanopia.

## 3. Charcas

- **Siempre círculos.** `gif.ts` no tiene ninguna forma cuadrada para charcas. `poolMark` decide dos cosas, rayada
  (`habitat === "urban"`) y llena (`wet`).
- **Ciudad** = `habitat === "urban"`, el valor que emite el motor (`mal-core/src/mal_core/abm/src/state_read.cpp`,
  `tn = {"open","crop","urban","surface","wetland"}`).
- **Rayado**: líneas diagonales cada 3,5 px (`PATTERN.hatchStep`), recortadas al círculo con `clip()`.
- **Húmeda**: lleno con contorno blanco, sin marca interior. **Seca**: hueco con trazo largo (`PATTERN.dryDash`).
- **Ciudad húmeda**: rayas gruesas y sólidas (`hatchWetStep` 5, `hatchWetWidth` 2,2). **Ciudad seca**: rayas finas sobre
  el hueco (`hatchDryStep` 3, `hatchDryWidth` 0,8). En grises se distinguen por la textura, no por el tono.
- **Grupo de charcas**: círculo con la cuenta `xN`; húmedo lleno, seco hueco.

## 4. Series de los gráficos SVG

Cada serie tiene su clave por nombre (`seriesKey`). Su color sale de `SERIES_LIGHT` o `SERIES_DARK` y llega a la
página como `--ser-<clave>`.

- **Tema claro**: el azul cielo y el amarillo no llegan a 3:1 sobre blanco. La serie E va en bermellón, la I en
  púrpura rojizo (3,06:1), la S en azul Okabe y la R en verde azulado.
- **Tema oscuro**: azul cielo, bermellón, púrpura rojizo, verde azulado, amarillo y naranja (≥ 3:1 sobre `#131a24`).
- **Redundancia**: algunas series van discontinuas (`SERIES_DASH`): huevos punteados, E discontinua, pupas en
  trazo-punto, humedad discontinua y picaduras en animales discontinuas (la serie de personas va sólida).
- **Picaduras**: las de personas y las de animales son dos series con su color y su nombre en la clave; el mapa del
  canvas (la vista de transmisión) usa naranja y azul cielo, que se leen sobre su fondo oscuro (el azul Okabe da
  2,5:1 sobre él). La barra gris queda para las grabaciones anteriores al reparto.

## 5. Trubetskoy y los neutros

Okabe-Ito tiene siete cromáticos legibles en fondo oscuro (el negro no se ve). Cubre las personas (4), las hembras
(3) y el macho (negro con contorno blanco). Quedan tres categorías que Okabe no cubre con la separación pedida:
**charca húmeda** (rosa), **enjambre** (menta) y **vuelo** (albaricoque). Tres más son neutras: **infecciosa**
(blanco), **charca seca** (gris claro) y **picadura** (gris).

El enjambre no puede ser amarillo-oliva ni azul: debe quedar a ≥ 15 L* de E (54) y de la hembra en búsqueda (71), y
las únicas opciones libres con esa distancia son claras (≥ 86 L*) u oscuras (≤ 39 L*, ilegibles sobre el fondo). La
menta (94 L*) es la única clara que no pertenece a la familia amarilla.

**Advertencia sobre los hexadecimales de Trubetskoy**: no están verificados contra la fuente. La página de
origen (sashamaps.net) no devolvió la tabla en la sesión que los escribió. Los valores (`#fabed4`, `#aaffc3`,
`#ffd8b1`) son los publicados en su paleta de 20 colores, según ese conocimiento, y **el autor debe comprobarlos**.

## 6. Contrastes (fondo oscuro `#0d0f13`)

| Elemento | Color | Contraste |
|---|---|---|
| Persona E / hembra en búsqueda | `#D55E00` / `#E69F00` | 5,0 / 8,5 |
| Persona S / I / R | `#56B4E9` / `#0072B2` / `#CC79A7` | 8,3 / 3,7 / 6,3 |
| Hembra alimentada / grávida | `#F0E442` / `#009E73` | 14,5 / 5,6 |
| Charca húmeda / seca | `#FABED4` / `#e4e7ee` | 12,2 / 15,5 |
| Infecciosa / picadura / vuelo / enjambre | `#ffffff` / `#b8c0cc` / `#ffd8b1` / `#aaffc3` | 19,2 / 10,5 / 14,3 / 16,3 |
| Macho (negro, con contorno blanco) | `#000000` | 1,1 sobre el fondo; contorno blanco 19:1 |
| Rampa, extremo oscuro sobre celda vacía | `#0072B2` / `#1c2026` | 3,2 |
| Texto sobre el panel | `#e4e7ee` / `#171a20` | 14,1 |

Los tests exigen ≥ 3:1 para gráficos (WCAG 1.4.11) y ≥ 4,5:1 para texto. El azul de la persona I (3,7:1) y de la
rampa (3,2:1) cumplen el mínimo de gráficos.

## 7. Leyenda

La leyenda de la vista de zoom nombra cada símbolo **por su forma y su estado**, no por su color, con iconos de 18 px
(p. ej. «person I (white outer edge)», «infectious (thick band)», «focus (dashed white ring)»). Va sobre una tarjeta
oscura para que el macho y el anillo blanco se vean en tema claro y oscuro.

## 7 bis. Última ronda: lo que se corrigió y lo que queda

- **Graves**: (1) charcas urbanas húmeda y seca distinguibles en grises por textura (ver sección 3); (2) la charca
  húmeda ya no tiene punto central, su mínimo es 7 px (la hembra alimentada conserva su punto negro).
- **Menores**: grávida con halo más grueso (1,4 px); infecciosa con banda de 4 px; foco discontinuo de trazo 3/3; vuelo
  de 1,8 px y opacidad 0,85; enjambre con contorno negro de 2 px; persona R con contorno interior de 2,2 px.
- **No tocados** (por la regla de la ronda): colores de categoría, Okabe-Ito asignada, personas, hembras y las
  distancias de luminosidad de la sección 1.
- **Pendiente, a juicio del autor**: el enjambre frente a la hembra alimentada se separa por contorno y por luminosidad
  (94 frente a 89 L*), pero la separación es escasa; la persona E frente a la hembra en búsqueda se separa por forma
  (cuadrado frente a disco) y por luminancia (17 L*).

## 8. Qué no se ha tocado

- **GIF del CLI** (`malariasim abm --gif`): su paleta vive en `mal-core/src/mal_core/abm/src/viz.cpp` y `viz_tx.cpp`
  (viridis para la densidad, colores propios). No se cambió; si quieres unificarla, esta paleta es la referencia.
- Las pruebas [UI] (L1–L55, DA1–DA13) y sus selectores no se han tocado ni ejecutado.

## 9. Imágenes de revisión

`mal-ui/tools/palette_preview.py` dibuja una escena sin simulación (una celda con individuos colocados a mano, con su
leyenda, y el mapa de densidad con su escala). Los colores y los tamaños se leen de `palette.ts` y `gif.ts` con node
(`--experimental-strip-types`), los mismos módulos que importa la página. Las formas y los mínimos siguen a `gif.ts`
(`drawPerson`, `drawMosquito`, `drawPool`, `drawDetail`); si cambia el dibujo, hay que cambiar también la herramienta.

```bash
python3 mal-ui/tools/palette_preview.py          # escribe mal-ui/tools/out/preview_*.png
```

Salidas: `preview_normal.png`, `preview_protanopia.png`, `preview_deuteranopia.png`, `preview_tritanopia.png`,
`preview_grayscale.png`. Las deficiencias usan las matrices de Machado, Oliveira y Fernandes (2009), severidad 1,0, en
RGB lineal. La escala de grises usa la luminancia de WCAG.
