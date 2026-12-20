# Escala y distancias de la vista de zoom

Decisión del autor (2026-12-19): las distancias y medidas que se ven en la vista de zoom deben ser coherentes con la
configuración y con la realidad del motor. Este documento audita cada elemento dibujado, dice qué se corrigió y cómo
funciona la escala ahora. Código: `frontend/src/scale.ts` (geometría pura), `frontend/src/gif.ts` (dibujo y aciertos),
`frontend/src/ui.ts` (la página). Escenarios: L56–L61 del plan `docs/plans/in-process/abm-en-directo.md`, Grupo J.

## 1. Hechos del motor que condicionan la vista

| Hecho | Dónde | Consecuencia |
|---|---|---|
| El marco local del motor es métrico, con celdas **cuadradas** de `resolution_m` metros: la celda (fila, col) ocupa x en `[col·res, (col+1)·res)` e y en `[(H−1−fila)·res, (H−fila)·res)`. | `mal-core/src/mal_core/abm/include/mal_abm_fast/aoi.hpp` | Una celda se dibuja cuadrada y su lado en metros es `resolution_m`. |
| La transformada en grados de `grid_spec.hpp` (`resolution_x = res / m_por_grado_lat`) es solo de exportación de rásters. | `grid_spec.hpp` | No afecta a la vista. |
| `cell_m` llega a la página desde `resolution_m` de la configuración. | `mal-ui/src-tauri/src/backend.rs` (`cell_size_m`) | `cell_m` es el lado real. El mock envía 1000. |
| Un macho que entra en un enjambre se coloca **exactamente** en el sitio del enjambre. | `mosquito_submodel.cpp`, `male_swarm_flight_pass`, `set_position_(si, aoi, site.x_m, site.y_m)` | La dispersión de los machos es solo de dibujo (ver §4). |
| `swarm_radius_m = 0,5 m` es la envolvente que contiene al 95 % de los machos; `swarm_capture_radius_m = 0,7 m`. | `model_constants.yaml` | Se leen del motor (`read_constants`) para el dibujo; respaldo: los mismos valores. |

**Discrepancia del motor, no tocada (fuera de la UI):** `habitat_availability.hpp`, `cell_area_km2`, calcula el área de
la celda como `(res·cos(lat)) · res`, es decir, con la longitud de la celda corregida por la latitud, mientras que el marco
métrico de `aoi.hpp` la trata como cuadrada. Es inconsistente con el marco de la misma celda. Se deja señalado para el
motor.

## 2. Auditoría de cada elemento

Medidas: la vista de celda entera de la página tiene una celda de 1 km en una caja de 600 px (1,67 m por px). Las medidas
del zoom métrico se dan para la ventana de 12 m de la vista previa (41 px por m).

| Elemento | Tamaño o posición real | Cómo se dibuja (antes) | Estado antes | Estado ahora |
|---|---|---|---|---|
| **Celda** | 1 000 m × 1 000 m (cuadrada) | cuadrada, ajustada en la caja | coherente | coherente; el tamaño se muestra en metros (`Cell size: 1 km × 1 km (square)`) |
| **Charca** (radio) | `r = √(área/π)`: 0,56 m (1 m²) a 5,64 m (100 m²); 2,8 m para 25 m² | `min(8, max(7, 0,6·√área + 2))` px: 7 a 8 px en la vista de celda | **Exagerada**: 25 m² = 2,8 m reales = 1,7 px, dibujada a 7 px (4× el radio, 17× el área). 1 m² y 100 m² casi iguales | Radio = `max(mínimo, √(área/π) · px_por_m)`. El mínimo de accesibilidad (7 px celda, 4,5 px varias celdas, fijado por `palette.test.ts`) se conserva: por debajo de él, la charca se dibuja en el mínimo, ampliada |
| **Leyenda de charcas** | — | «la más pequeña se muestra con 1 m²; la mayor, 100 m² o más» | **Falso**: 1 m² y 25 m² tenían el mismo radio, y el mínimo del motor es 0,02 m² (`area_min_m2`) | Texto reescrito: círculo de su área real, dibujado al menos en su mínimo |
| **Enjambre (rombo)** | Sitio sin tamaño propio | rombo de radio `max(4, 1,6·sz)` ≈ 6,7 px (≈11 m en la vista de celda) | Símbolo ampliado sin decirlo | Símbolo; la leyenda dice una vez que los símbolos se amplían |
| **Radio del enjambre** (0,5 m) | 0,5 m | no se dibujaba | — | Círculo sólido a escala si mide ≥ 2 px (ventanas de ≈120 m o menos); en la vista de celda queda por debajo de 1 px y no se dibuja |
| **Zona de captura** (0,7 m) | 0,7 m | no se dibujaba | — | Círculo discontinuo a escala, misma condición |
| **Machos en el enjambre** | Todos en el sitio (el motor), dispersos en 0,5 m (ilustrativo) | un punto en el sitio, con recuento | Coherente a escala de celda, sin dispersión en el zoom | Dispersos dentro de 0,5 m con la distribución de §4. A escala de celda siguen siendo un punto (subpíxel) |
| **Triángulo del macho** | Un mosquito macho mide unos 5 mm (≈0,2 px a 41 px/m) | triángulo de radio 4,2 × k px (≈5,5 px) | **Ampliado unas 50 veces** y no se decía. En el zoom de 12 m, 40 triángulos de 11 px forman una nube más densa que los 0,5 m reales | Sigue siendo símbolo (un mosquito no se ve a escala en ninguna vista). La leyenda lo dice una vez |
| **Hembras** (disco) | Un mosquito hembra: ≈5 mm | disco de radio 4,2 × k px | Símbolo ampliado, sin decirlo | Igual; la leyenda lo dice una vez |
| **Vuelos** (línea de punto a charca o enjambre) | Posiciones reales: origen en la hembra, destino en la charca o el sitio | línea discontinua entre los dos puntos | Coherente | Coherente; con el mismo punto de dibujo que los aciertos |
| **Picaduras** (aspa) | Posición real de la hembra | aspa de ±2,5 px (±4 px con foco) | Símbolo ampliado | Igual; la leyenda lo dice |
| **Personas** (cuadro) | Huella de unos 0,5 m de lado | cuadro de medio lado 7 px (≈23 m en la vista de celda) | Ampliada en la vista de celda | Medio lado = `max(mínimo, 0,25 m · px_por_m)`: a escala en el zoom métrico cuando cabe; el mínimo se conserva en la celda |
| **Halo de foco** | Ninguno (marca) | anillo a radio del símbolo + 3 px, o del radio real de la charca + 3 px | Coherente | Igual, con el radio real de la charca |
| **Rejilla y coordenadas** (`fila R, col C`) | Bordes reales de la celda | líneas a `s` px por celda | Coherente | Coherente; en el zoom métrico, el borde de la celda puede quedar fuera de la ventana |
| **Densidad** (adultos por km²) | Celda de 1 km² | `adultos / (cell_m/1000)²` | Coherente | Coherente (`cell_m`, no un 1 km fijo) |
| **Barra de escala** | — | no existía | — | Nueva: longitud redondeada a 1/2/5 × 10^n, en m o km, con su longitud en px reales. Siempre visible con el mapa |
| **Tamaño de la celda** | — | no existía | — | Nuevo: `Cell size: 1 km × 1 km (square)`, con `data-width-m` y `data-height-m`. Si el motor no lo envía, dice «1 km assumed» |
| **Textos de tooltip** | `Pool … · N m²` (área), `swarm N males of K` (sin distancia) | — | Unidades correctas (m², m) | Sin cambio |
| **Opciones `*_km`** (`detection_radius_km`, `host_seeding_radius_km`, `human_cluster_radius_km`) | km | etiqueta «… radius km», valor en km | Coherente: `cli.py` y `transmission.hpp` usan km | Sin cambio |
| **Constantes del panel** (`swarm_radius_m` m, `swarm_capture_radius_m` m, `pools.area_min_m2` m², …) | Unidades del YAML | unidad mostrada | Coherentes; `area_min_m2 = 0,02 m²` es la Ø 16 cm del recipiente | Sin cambio |
| **Pantalla de datos** | — | — | — | No se toca |

**Incoherencias encontradas y arregladas:** (1) radio de charca por encima de su área, y leyenda falsa sobre el mínimo;
(2) ausencia de escala, de tamaño de celda y de zoom a escala; (3) enjambre sin radio ni zona de captura a escala;
(4) machos todos en el punto del sitio en el zoom; (5) personas a tamaño fijo sin escala; (6) los símbolos ampliados sin
aviso. **No arregladas:** el triángulo y el disco del mosquito son símbolos ampliados por diseño (un mosquito no se ve a
escala; la leyenda lo dice una vez); la discrepancia `cell_area_km2` del motor (§1).

## 3. Cómo funciona la escala ahora

- **Metros por px:** `cell_m / s`, donde `s` es el lado de la celda en px de la vista. Vale para la vista de celda, para
  varias celdas (`s` de `fitRect`) y para el zoom métrico (`s` de la ventana).
- **Barra de escala:** `scaleBar(m_por_px, 120)` toma el mayor valor de 1/2/5 × 10^n que quepa en 120 px. Su longitud en px
  es esa longitud dividida entre los m por px: la barra mide lo que dice.
- **Celda cuadrada:** `windowFrame` ajusta una ventana cuadrada dentro de la caja (letterbox, centrada) y dibuja la celda
  con el mismo lado en px en ambos ejes. Una celda no se deforma.
- **Zoom métrico:** con una celda en vista, la ventana es un trozo de la celda, de la celda entera hasta 10 m de lado; la
  nota la muestra siempre. Se cambia con la rueda (arriba acerca, centrada en el puntero: el metro bajo él no se mueve), con
  el arrastre (desplaza la ventana) y con las teclas `+ -`, las flechas y `0`; `Escape` vuelve a la celda entera. No hay
  botones (2026-12-20). Un zoom a varias celdas la sale. Los clics, la selección y la colocación de una adición usan la
  misma transformación (`pointIn` con la ventana): el elemento que se pinza es el que se dibuja allí (`gif.scale.test.ts`).
- **Rueda y arrastre del mapa (2026-12-20):** la rueda acerca o aleja por mitades y dobles, centrada en el puntero, por la
  cadena territorio → rangos de celdas → una celda → su ventana métrica (hasta 10 m). El arrastre desplaza (nunca amplía): los
  rangos de celdas por celdas enteras, la ventana por metros. Un clic sin arrastre (menos de 6 px) es el de la celda.
- **Símbolos:** cada objeto tiene un radio real en px (si lo tiene) y un mínimo de la vista. Se dibuja el mayor de los dos.
  Cuando el mínimo gana, el símbolo está ampliado. La leyenda lo dice una sola vez.

## 4. Distribución de los machos del enjambre

Los machos se dibujan en una gaussiana 2-D (radial de Rayleigh) alrededor del sitio con desviación
`σ = R / √(−2 ln 0,05) = R / 2,448` (R = `swarm_radius_m`), de modo que su percentil 95 es R. Los sorteos fuera de R se
repiten (rechazo): ningún macho queda fuera de R, y la cola del 5 % se pliega dentro en lugar de descartarse. La posición
es determinista en (id del macho, id del enjambre), con una semilla de 32 bits y un generador mulberry32.

Por qué esta distribución: Feugère et al. (2021) miden que el 50 % de 1 000 machos está dentro de 0,20 m y el 95 % dentro
de 0,5 m (cociente R50/R95 ≈ 0,40). Un disco uniforme daría R50/R95 ≈ 0,71 (mediana 0,35 m): está demasiado relleno en
el borde. La gaussiana da R50/R95 ≈ 0,46 y una mediana de 0,23 m. Es la forma más cercana de las dos. Medido en la prueba:
mediana 0,23 m, P(r ≤ 0,20 m) ≈ 0,40, todos dentro de R.

La vista lo dice en la leyenda: las posiciones de los machos son ilustrativas, porque el motor guarda el sitio y no la
posición de cada macho.

## 5. Vista previa

`mal-ui/tools/scale_preview.py` regenera `mal-ui/tools/out/scale_cell.png` (celda entera, barra de 200 m) y
`mal-ui/tools/out/scale_metric.png` (ventana de 12 m con un enjambre de 40 machos, su zona de captura, una charca de
9 m² a escala, una hembra en vuelo y la barra de 2 m). Dibuja con el código de la app (`frontend/tools/scale_scene.ts`),
sobre un lienzo que escribe SVG.

## 6. Límites

- El triángulo del macho y los demás símbolos son ampliados, y así se dice. Un mosquito de 5 mm no se ve a escala en
  ninguna vista.
- La posición de cada macho en el enjambre es ilustrativa.
- La colocación de elementos pinchando dentro de la ventana métrica está cubierta por la transformación compartida, pero
  el clic real en el navegador no se ha comprobado (ver el informe y el Grupo J).
- Si la configuración no tiene `mating.swarm_radius_m` (el mock), se usa 0,5 m, el valor de `model_constants.yaml`.
