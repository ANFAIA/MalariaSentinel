# Paleta de la simulación

Decisión del autor: los colores de la simulación deben ser accesibles para personas con daltonismo. La paleta
es **Okabe-Ito** (Okabe y Ito, 2008); **Trubetskoy** solo se usa en las categorías que la vista de zoom no puede
cubrir con Okabe-Ito. Las charcas se dibujan **siempre como círculos**; las de ciudad, como círculos rayados.

El código es la fuente: `mal-ui/frontend/src/palette.ts`. Ningún otro archivo escribe un hex de categoría, serie o
rampa. `style.css` repite los valores que pinta como tokens `--pal-*` y `--ser-*`, y `palette.test.ts` comprueba que
coinciden.

## 1. Qué elemento usa qué color (antes y después)

Lienzo oscuro: el mapa y el zoom se dibujan siempre sobre fondo oscuro, sea cual sea el tema de la página.

| Elemento | Antes | Después | Forma / redundancia |
|---|---|---|---|
| Persona S (susceptible) | `#7896c8` | Okabe azul cielo `#56B4E9` | cuadrado con la letra S |
| Persona E (expuesta) | `#ebb43c` | Okabe amarillo `#F0E442` | cuadrado con la letra E |
| Persona I (infecciosa) | `#dc3c3c` | Okabe bermellón `#D55E00` | cuadrado con la letra I |
| Persona R (recuperada) | `#5abe78` | Okabe verde azulado `#009E73` | cuadrado con la letra R |
| Hembra en búsqueda de huésped | `#ffbe3c` | Okabe naranja `#E69F00` | disco |
| Hembra alimentada con sangre (fed/resting/egg_maturing/blood_fed) | `#be6ef0` | Okabe púrpura rojizo `#CC79A7` | disco |
| Hembra grávida (oviposition_seeking/ovipositing/gravid) | `#ff3ca0` | Okabe azul `#0072B2` | disco |
| Macho | `#e2dccd` | Okabe negro `#000000` con contorno blanco | triángulo |
| Infecciosa (anillo) | `#ff2828` | Okabe bermellón `#D55E00` (igual que la persona I: mismo significado) | anillo rojo alrededor |
| Inseminada | `#e2dccd` (punteado) | blanco `#ffffff` (neutro) | anillo punteado |
| Charca húmeda | `#1e78d2` | Trubetskoy cian `#42d4f4` | círculo **lleno** |
| Charca seca | `#dec48c` (arena, relleno) | Trubetskoy marrón `#9A6324` | círculo **hueco** y punteado |
| Charca de ciudad (`urban`) | cuadrado, azul | círculo **rayado** (líneas a 45° recortadas al círculo), color de su estado | rayas |
| Charca con inmaduros | punto `#ff9628` | punto blanco con contorno negro | punto |
| Grupo de charcas | `#1e78d2` / `#dec48c` | cian lleno / marrón punteado | círculo con cuenta `xN` |
| Enjambre | `#e2dccd` punteado | Trubetskoy lima `#bfef45` punteado | rombo punteado |
| Picadura | `#ffd25a` | Trubetskoy magenta `#f032e6` | cruz |
| Vuelo | `#ffbe3c` | Trubetskoy albaricoque `#ffd8b1` (tenue por defecto, como antes) | línea |
| Grupo de personas / mosquitos | `#7896c8` / `#c9d1dd` | gris neutro `#c9d1dd` | cuadrado / disco con cuenta |
| Contorno de los símbolos | `#0a0a0c` | negro Okabe `#000000` | |
| Halo del individuo enfocado | `#ffffff` | blanco (neutro) | |
| Mapa de densidad (adultos/km²) | viridis (5 paradas) | rampa secuencial azul (sección 2) | escala de color |
| Celda sin adultos / sin charcas | `#3a3e46` / `#262a31` | `#1c2026` (un solo tono oscuro) | |
| Mapa de humedad (charcas húmedas) | azul `#dbe9f7` → `#08306b` | misma rampa azul que la densidad | escala de color |
| Humanos (mapa de transmisión) | gris → `#d63030` (infección) | gris oscuro → bermellón `#D55E00`; expuestos: amarillo transparente | |
| Serie población: adultos / huevos / larvas / pupas | `#ffd680` / `#ffaa28` / `#3cc878` / `#e650b4` | naranja / azul cielo / verde azulado / púrpura rojizo | cuatro colores distintos |
| Serie SEIR: S / E / I / R | las de las personas | igual que las personas | |
| Serie picaduras (barras) | `#ffd25a` | magenta Trubetskoy `#f032e6` (como la picadura) | barras |
| Serie mosquitos infecciosos | `#ff2828` | bermellón `#D55E00` | |
| Serie lluvia (barras) | `rgba(70,130,220,.75)` | azul `#0072B2` | barras |
| Serie temperatura | `#ff785a` | amarillo `#F0E442` | línea |
| Gráficos SVG, tema claro (`--ser-*`) | `--s1..--s4` `#1f5fa8 #b4530a #0d6b43 #7142c9` | por nombre de la serie (sección 4) | línea discontinua en algunas |
| Gráficos SVG, tema oscuro | `#8ec0ff #ffb47c #76e4a8 #c7aaff` | por nombre (sección 4) | |
| Barra de la lista de días (`--bar`) | `#c0392b` / `#ff8a7a` | `#0072B2` / `#56B4E9` | |
| Leyenda de la zona (símbolos) | `.sw-*` con los hex de arriba | misma forma y color que el mapa; la leyenda va sobre una tarjeta oscura | |
| Leyenda de la escala de densidad | gradiente viridis | gradiente de la rampa (`--pal-ramp0..2`) | |
| Leyenda de humedad | gradiente azul | gradiente de la rampa | |

Sin cambios (cromo de la interfaz, no datos): colores de estado (`--st-*`), errores (`--bad`), tooltips
(`rgba(11,16,23,.94)`), la caja de selección del zoom (`#fbbf24`), el foco y los textos de la página.

## 2. La rampa de la densidad, y por qué

Tres paradas, de azul muy claro a azul Okabe: `#e6f5fd` (claro, tinte de azul cielo) → `#56B4E9` (azul cielo) →
`#0072B2` (azul Okabe). La luminosidad L* baja en cada paso: 96 → 70 → 46 (`palette.test.ts` lo comprueba en 41
muestras). Se eligió por tres razones:

- **Monótona en luminosidad**: más adultos, más oscuro. Se lee en escala de grises y con las deficiencias de visión
  de color (véase la imagen de escala de grises).
- **Sin arcoíris**: el viridis anterior tenía tonos verdes y amarillos que se confunden en deuteranopia y protanopia.
- **Desde la paleta**: solo usa azul cielo y azul Okabe. Los extremos son los que el contraste permite.

El extremo oscuro (`#0072B2`) contrasta 3,2:1 con la celda vacía (`#1c2026`); por eso el fondo de celda vacía es
oscuro pero no negro. La escala de la leyenda usa las mismas paradas (`densityRamp()`).

## 3. Charcas

- **Siempre círculos.** `gif.ts` ya no tiene ninguna forma cuadrada para charcas: `poolMark` decide solo dos cosas,
  rayada (`habitat === "urban"`) y llena (`wet`). Lo prueba `palette.test.ts`.
- **Ciudad** = `habitat === "urban"`. Es el valor que emite el motor (`mal-core/src/mal_core/abm/src/state_read.cpp`,
  `tn = {"open","crop","urban","surface","wetland"}`). Los tipos `urban_persistent`… de `model_constants.yaml` son
  las clases de hábitat del motor, no el valor que llega a la interfaz.
- **Rayado**: líneas diagonales cada 3,5 px (`PATTERN.hatchStep`), recortadas al círculo con `clip()`. No se usa un
  `CanvasPattern` (no hay DOM en `gif.ts`).
- **Húmeda o seca sin depender del color**: húmeda = relleno lleno; seca = hueco con contorno punteado (`PATTERN.dash`).
- En la leyenda, la charca húmeda es un círculo lleno, la seca un círculo hueco punteado, la urbana un círculo con rayas.

## 4. Series de los gráficos SVG

Cada serie tiene su clave por nombre (`seriesKey`: `S`, `E`, `I`, `R`, `eggs`, `adults`, `rain mm`→`rain`…). Su color
sale de `SERIES_LIGHT` o `SERIES_DARK` y llega a la página como `--ser-<clave>`.

- **Tema claro**: el azul cielo y el amarillo no llegan a 3:1 sobre blanco; la serie E va en púrpura rojizo
  (3,06:1) y la S en azul Okabe. El fondo del gráfico pasa a la superficie del tema (blanco en claro).
- **Tema oscuro**: azul cielo, amarillo, naranja y bermellón (todos ≥ 3:1 sobre `#131a24`).
- **Redundancia**: algunas series van discontinuas (`SERIES_DASH`): huevos punteados, E discontinua, pupas en trazo-punto
  y humedad discontinua. Cada gráfico lista el nombre de sus series junto a la muestra de color.

## 5. Por qué Trubetskoy (y solo para esto)

Okabe-Ito tiene ocho colores. En un fondo oscuro, el negro no se ve, así que quedan siete cromáticos que se leen.
La vista de zoom puede mostrar a la vez 13 categorías que necesitan color propio: cuatro personas, tres hembras
(estados), un macho, charca húmeda, charca seca, enjambre, picadura y vuelo.

- Okabe-Ito cubre **personas** (4) y **hembras** (3) y el **macho** (negro con contorno blanco): los ocho colores.
- Trubetskoy cubre las **cinco** categorías restantes (cian, marrón, lima, magenta, albaricoque). `palette.test.ts`
  comprueba que son exactamente esas cinco.

No se reutiliza un color para dos categorías que conviven, salvo el par ya dicho (infecciosa y persona I: mismo
significado, la misma sangre roja). Así lo prueba `SAME_MEANING`.

## 6. Contrastes medidos (sobre el fondo oscuro `#0d0f13`)

| Categoría | Color | Contraste |
|---|---|---|
| Persona E / Hembra en búsqueda | `#F0E442` / `#E69F00` | 14,5 / 8,5 |
| Persona S / Persona I / Persona R | `#56B4E9` / `#D55E00` / `#009E73` | 8,3 / 5,0 / 5,6 |
| Hembra alimentada con sangre / grávida | `#CC79A7` / `#0072B2` | 6,3 / 3,7 |
| Charca húmeda / seca | `#42d4f4` / `#9A6324` | 10,9 / 3,8 |
| Picadura / vuelo / enjambre | `#f032e6` / `#ffd8b1` / `#bfef45` | 5,8 / 14,3 / 14,3 |
| Macho (negro; se lee por su contorno blanco) | `#000000` | 1,1 sobre el fondo; contorno blanco 19:1 |
| Rampa, extremo oscuro sobre celda vacía | `#0072B2` / `#1c2026` | 3,2 |
| Texto de la página sobre el panel | `#e4e7ee` / `#171a20` | 14,1 |

Los tests exigen ≥ 3:1 para gráficos (WCAG 1.4.11) y ≥ 4,5:1 para texto.

## 7. Qué no se ha tocado

- **GIF del CLI** (`malariasim abm --gif`): su paleta vive en `mal-core/src/mal_core/abm/src/viz.cpp` y `viz_tx.cpp`
  (viridis para la densidad, colores propios para personas, mosquitos y charcas). No se cambió; si quieres unificarla,
  esta paleta es la referencia.
- Los escenarios [UI] (L1–L55, DA1–DA13) y sus selectores no se han tocado ni ejecutado. `tests/live/test_04_completeness.py`
  menciona «square metres» en un paso de Gherkin ajeno a la paleta.

## 8. Imágenes de revisión

`mal-ui/tools/palette_preview.py` dibuja una escena sin simulación (una celda con individuos colocados a mano, con su
leyenda, y el mapa de densidad con su escala). Los colores y el tamaño no se copian: se leen de `palette.ts` y `gif.ts`
con node (`--experimental-strip-types`), los mismos módulos que importa la página.

```bash
python3 mal-ui/tools/palette_preview.py          # escribe mal-ui/tools/out/preview_*.png
```

Salidas: `preview_normal.png`, `preview_protanopia.png`, `preview_deuteranopia.png`, `preview_tritanopia.png`,
`preview_grayscale.png`. Las deficiencias usan las matrices de Machado, Oliveira y Fernandes (2009), severidad 1,0, en RGB lineal.
La escala de grises usa la luminancia de WCAG.

## 9. Limitaciones conocidas

- Los hexadecimales de Trubetskoy no se han comprobado contra la fuente en esta sesión: la página de origen no
  devolvió la tabla. Están tomados de la paleta de 20 colores publicada; conviene verificarlos.
- Las escenas [UI] no se han ejecutado (Docker cerrado).
