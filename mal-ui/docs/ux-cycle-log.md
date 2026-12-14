# Registro del ciclo de mejora de UX (mal-ui)

Rama `sim/M-ux`. Gestor del ciclo: agente de coordinación. Cada ronda: buscador limpio (lente:
ui-ux-pro-max-skill) -> implementador (lote de defectos alta/media) -> verificación del gestor.
Parada: dos buscadores limpios consecutivos que digan "la UX está bien", o 5 rondas.

## Ronda 1

- Buscador: agente nuevo (haiku). Semilla del autor: zoom por clic en celda con bocadillo.
- Buscador (aeccade14c99520ee, navegador headless con ?mock=1, no nativa): veredicto "LA UX NO ESTÁ BIEN".
  Defectos: U1 alta (semilla: clic en celda sin respuesta), U2 alta (celdas no accesibles por teclado ni lector),
  U3 media (zoom invertido deja mapa vacío sin aviso), U4 media (errores arriba y desplazan el diseño),
  U5 media (pista obsoleta en modo añadir, coordenadas ilegibles), U6 media (campo "continue until" sin etiqueta),
  U7 media (en 390 px el formulario tapa el mapa), U8 media (formulario muestra un solo error a la vez),
  U9 baja (snake_case visible), U10 baja (series sin ejes, colores parecidos), U11 baja (escala colisionada),
  U12 baja (botones de 32 px en estrecho), U13 baja (Launch no se bloquea con simulación activa),
  U14 baja (texto duplicado en fila de persona).
- Implementador (a70325aea3051f412, haiku): lote U1, U2, U3, U4, U5, U6, U8, U7. U9-U14 quedan para rondas siguientes.
- Commits del implementador (base 9533312): db3f84c (U1), 3932d1c (U2), f68a564 (U3), 34a8d63 (U4),
  67411d8 (U5), 30af8c4 (U6), a5e1147 (U8), 87a656c (U7). Sin push ni PR.
- Verificación del gestor:
  - `npm test` (mal-ui/frontend): 119 pass, 0 fail. `npm run typecheck`: sin errores. `npm run build`: compila.
  - Contenedor, `cargo test` (src-tauri): 18 + 9 + 2 pass, 0 fail. La primera pasada falló por entorno
    (no había intérprete del workspace antes de `build-app.sh`); relanzada tras el build: verde.
  - `build-app.sh`: salida 0.
  - Escenarios [UI] (`-k "L3_ or L5_ or L7_ or L14_ or L18_ or L22_ or L26_ or L34_ or L37_"`): 13 passed, 0 failed
    (474 s). La primera pasada se cortó por `unexpected EOF` del contenedor; la segunda no pudo arrancar porque el
    daemon de Docker (OrbStack) estaba caído: se levantó con `orb start` y se relanzó.
  - Capturas propias (dist nuevo, mock): el bocadillo sale a la derecha de la celda con sus cuatro opciones; "hasta el
    día" visible; formulario plegado; a 390 px scrollWidth = 390 y la hoja del bocadillo queda en la parte inferior.
- Resultado ronda 1: U1-U8 arreglados y verificados. Quedan U9-U14 (baja).

## Ronda 2

- Buscador (a526022a09d0a32a2, Chromium headless con ?mock=1, no nativa): veredicto "LA UX NO ESTÁ BIEN".
  Defectos: N1 alta (idioma mezclado en pantalla), N2 media (etiquetas snake_case), N3 media (estados vacíos sin
  mensaje), N4 media (series de población ilegibles), N5 baja (franja vacía bajo el estado), N6 baja (mapa sin
  coordenadas), N7 baja (texto repetido en la fila de persona), N8 baja (resumen del formulario plegado sin pista),
  N9 baja (región por defecto "ghana").
- Implementador (aed1edbfe3f5de4d0, haiku): lote N1, N2, N3, N4, N7. N5, N6, N8, N9 quedan. Decisión del gestor:
  toda la interfaz en inglés (existente en la app y en el contrato); los textos en español de la ronda 1 se tradujeron.
- Commits (base 87a656c): 50a841f (N1), 00d1c4c (N2), a395000 (N3), a1b02e6 (N4), d06d797 (N7).
- Pendiente de decisión del autor: el aria-label de la celda ("fila R, columna C, N adultos") sigue en español porque
  el contrato §4 lo fija y real_ui.py depende de él; N9 (región por defecto) es decisión de producto.
- Verificación del gestor:
  - `npm test`: 128 pass, 0 fail. `npm run typecheck`: sin errores. `npm run build`: compila.
  - Contenedor: `build-app.sh` salida 0; `cargo test` salida 0; escenarios [UI] (mismo filtro): 13 passed, 0 failed (476 s).
  - Capturas propias (mock, pausado en el día 13): métricas con etiqueta legible; series de población separadas con
    valores en los ejes; "No changes yet" visible; "until day" visible.
- Resultado ronda 2: N1-N4 y N7 arreglados y verificados. Quedan N5, N6, N8, N9 (baja) y U9-U14 (baja).

## Ronda 3

- Buscador (a31b8c558829d9c25, Chromium headless con ?mock=1 sobre copia del frontend, no nativa): veredicto "LA UX NO
  ESTÁ BIEN". Defectos: M1 media (alerta obsoleta tras otras acciones), M2 media (aviso de zoom que no nombra el campo
  ni marca el orden invertido), M3 media (botón "remove" en personas que siempre falla), M4 baja (texto "bars" en un
  gráfico de líneas), M5 baja (huecos y escala vacía), M6 baja (columna "Options shown" muy larga).
- Implementador (a01541d169413fd44, haiku): lote M1, M2, M4. M3 NO implementado: el contrato §4 exige el botón
  "remove" en cada individuo y L40 (capa 3, no tocable) espera el rechazo al pulsarlo; quitarlo rompe ambos. Decisión
  del autor. M5 y M6 quedan.
- Commits (base d06d797): 99d0d6c (M1), c1ac453 (M2), d9a6231 (M4).
- Verificación del gestor:
  - `npm test`: 137 pass, 0 fail. `npm run typecheck`: sin errores. `npm run build`: compila.
  - Contenedor: `build-app.sh` salida 0; `cargo test` salida 0; escenarios [UI] (mismo filtro): 12 passed, 1 failed.
    El fallo fue L3: `Remote end closed connection without response` (corte de conexión con el driver, no una aserción).
    Relanzado solo: `L3_` 1 passed (14.7 s). Ronda verde.
  - Captura propia (zoom 5→2 con columnas vacías): el aviso muestra ambos mensajes y los cuatro campos quedan marcados.
- Resultado ronda 3: M1, M2 y M4 arreglados y verificados. Quedan M5, M6 (baja), M3 (decisión del autor), N5, N6,
  N8, N9 (baja) y U9-U14 (baja).

## Ronda 4

- Buscador (a6052190c7f4ede54, nativa con run-app.sh --check para el arranque, y navegador headless con ?mock=1):
  veredicto "LA UX NO ESTÁ BIEN". Defectos: P1 media (botón "remove" en personas que siempre falla; igual que M3),
  P2 media (todos los botones "remove" tienen el mismo aria-label "remove", que no coincide con el texto visible),
  P3 media (añadir sin celda no avisa), P4 media (la rejilla se satura visualmente; el valor solo en el menú),
  P5 baja (aviso nativo en español en el formulario de constante), P6 a P14 baja (series solo por color, hueco bajo el
  estado, contraste de controles deshabilitados, filas sin separación, encabezados vacíos, opciones largas, fecha
  "2024-1", margen de "Series"; P14 a confirmar).
- Decisiones del autor pendientes: P1 (= M3) y P2, porque el contrato §3 y §4 y L40 fijan el botón "remove" de cada
  individuo con aria-label "remove" y el rechazo al pulsarlo. Paleta de P4 (juicio de diseño).
- Implementador (adb61d5ae2ccf7e8c, haiku): lote P3, P4 (solo el tooltip `title` de la celda), P5. Se detuvo por el
  límite de uso de la API (5 h, restablecido a las 13:30 Europe/Madrid) sin commits.
- Merge del coordinador: `git merge sim/abm-state-api` -> 0845d03. Conflictos resueltos: ui.ts (imports de ambas ramas) y
  ui-contract.md (fila de métrica: se conserva `data-label` de N2). Prueba de idioma: excluye el panel de constantes,
  cuyo texto son las descripciones en español de model_constants.yaml (datos de configuración, no chrome). Frontend
  tras el merge: 152 pass, 0 fail; typecheck limpio.
- Implementador relanzado (a5c1f43f0ad40ac91, haiku): 3520ec7 (P3: aviso "choose a cell first" junto al formulario de
  añadir y foco a la rejilla), 651d7f8 (P4: `title` con los adultos de cada celda, paleta sin cambios), 8f07365 (P5:
  `noValidate` en el formulario de constante). Cambió una prueba existente de M1 (`ui.stale-alert.test.ts`): ahora
  espera el aviso nuevo, consecuencia directa de P3.
- Verificación del gestor (ronda 4):
  - `npm test`: 156 pass, 0 fail. `npm run typecheck`: sin errores. `npm run build`: compila.
  - Contenedor: `build-app.sh` salida 0; `cargo test` salida 0; escenarios [UI] del filtro: 13 passed, 0 failed (443 s).
- Resultado ronda 4: P3, P4 (tooltip) y P5 arreglados y verificados. Quedan P1/M3 y P2 (decisiones del autor), la paleta
  de P4 (decisión del autor) y P6 a P14 (baja).

## Ronda 5 (última del límite de cinco)

- Buscador (a6dba1e69c0cfbc54, Chrome headless con ?mock=1 sobre copia del frontend, MockBackend, no nativa, no motor
  real): veredicto "LA UX NO ESTÁ BIEN". Defectos: Q1 media (scroll horizontal a 360 px con la simulación en marcha;
  scrollWidth 529), Q2 media (descripciones de constantes concatenadas y en inglés/español mezclado), Q3 media (edición
  deshabilitada en "finished" sin explicación), Q4 media (botones "open" con aria-label distinto del texto visible),
  Q5 media (axe: `dl` sin `dt`, serio), Q6 media (axe: aria-label en un `div` sin rol, serio), Q7 baja (saltos de
  encabezado), Q8 baja (edit y remove ofrecidos sin efecto, según el contrato F5), Q9 baja (cifras sin separador de
  miles), Q10 baja (404 no identificado en carga).
- Decisión del gestor: máximo de cinco rondas alcanzado; no se lanza implementador de la ronda 5. Q1 a Q6 quedan
  para el autor. Q4 y Q6 chocan con el contrato §4 (aria-label fijados), igual que P1/P2.
- Parada: ninguna ronda ha dado dos veredictos "LA UX ESTÁ BIEN" seguidos; se para por máximo de rondas.
- Lista verde completa (55 escenarios L1-L55, una vez, con build de la app): 59 passed, 4 failed (40 min).
  - L1 y L4: falta el módulo pybind `mal_abm_state` (entorno). Arreglado con `malariasim abm --compile` en el
    contenedor (compilado OK).
  - L6 (segunda simulación rechazada): REGRESIÓN de U7 (ronda 1). El formulario se plegaba al lanzar y L6 escribe en
    sus campos sin abrirlo ("element not interactable"). Corregido en ca54a0b: el formulario se pliega al lanzar solo
    en 720 px o menos; en escritorio queda abierto. Frontend 157 pass.
  - L35[pausing]: carrera de temporización (`state is pausing, expected pausing`): dos lecturas del estado distintas.
    Se relanza.
- Relanzados tras ca54a0b: L1, L4, L6, L35 y la regresión de ronda (L3, L5, L7, L14, L18, L22, L26, L34, L37).
  Resultado: 18 passed, 0 failed (810 s), con build de la app. Frontend 157 pass. La lista completa se corrió UNA vez,
  antes del arreglo de L6: los escenarios afectados por ese arreglo se relanzaron, no hubo una lista completa nueva.
