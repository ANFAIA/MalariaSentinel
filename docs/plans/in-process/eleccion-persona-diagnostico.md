# Elección de persona y concentración de picaduras: diagnóstico cuantitativo (D-4)

*   **Estado:** medición terminada; no hay regla nueva ni cambio en el motor. Es el insumo para decidir qué diseñar después, no un plan de implementación.
*   **Rama:** `sim/eleccion` (desde `sim/integracion-individualizacion`, `fc9634c`). **Fecha:** 2026-12-07.
*   **Pregunta:** el escenario E27 mostró que la movilidad (Paso 2d) baja la concentración `s` sólo de 0,928 a 0,862. El plan 2d llama a la regla de elección de persona D-4 y no tiene plan. ¿Por qué se concentran las picaduras en pocas personas dentro de la cascada actual del agente, y cuánto explica cada mecanismo?
*   **Regla del autor que rige todo el documento:** la persona picada sale siempre del vuelo de la cascada. Ningún experimento aquí sustituye la cascada por una asignación explícita. Los únicos «controles» que no pasan por el motor son modelos estadísticos de referencia sobre los datos de salida (§ 8), rotulados como control.

Leyenda de tiers: **[M]** medido en este repo (corridas de este informe); **[P]** publicado, verificado en PubMed; **[I]** inferencia (aritmética sobre [M] o [P]); **[EP]** supuesto sin fuente.

---

## 1. Resumen

1.  **El origen común de las hembras explica casi todo.** En E27 las 1 000 hembras parten del mismo punto. En el día 1 el 100 % de las picaduras cae en la persona más cercana a ese punto (mediana 17 m, unas 30 personas a ≤ 100 m) [M]. Repartir los mismos 1 000 puntos de partida en un disco de 1 000 m baja `s` de 0,927 a 0,091 y sube las personas efectivas de 4,3 a 767. El efecto principal en el factorial es ×107 en personas efectivas [M] (§ 5.2).
2.  **La movilidad actúa sobre el mecanismo correcto pero por una palanca débil.** Hace rotar *quién* es la más cercana presente, y eso reparte entre unas pocas personas (`s` 0,927 → 0,849, ×1,24 en personas efectivas), no entre cientos. Aporta ≈ 6 % del efecto del origen en escala logarítmica, y su efecto se satura a ≈ 300 m de radio [M] (§ 5.3). No es un fallo de 2d: con un origen puntual la cascada sólo puede elegir entre los vecinos más cercanos.
3.  **La cascada elige siempre a la persona más cercana al punto de partida del día** (rango 1 en el 100 % de las picaduras del día 1; 99,98 % en la aldea de 1 hembra por origen) [M]. Ni el alcance sensorial (CO₂ 30–200 m, olfativo 30–100 m), ni la persistencia (150–2 400 m/día, paso, correlación, casting, desviación), ni el viento débil, ni la duración del reposo cambian `s` (|Δs| < 0,01, sin efecto práctico) [M]. Las únicas excepciones: un radio olfativo ≤ 20 m (fuera de la banda publicada de 30–70 m) y un ciclo gonotrófico más corto o largo, que cambian el número de picaduras de segundo ciclo.
4.  **Con orígenes dispersos la heterogeneidad que queda se explica por dos cosas: la geometría del vecino más cercano y el reparto a animal por celda de 1 km.** Sin reparto a animal, la sobredispersión de la aldea (índice 2,96) coincide con el control de sólo geometría (3,02) y el 20 % más picado recibe 0,40 (control 0,40). Con reparto a animal, el 43 % de la varianza es entre celdas (CV de las medias por celda 1,06 frente a 0,04) [M] (§ 6).
5.  **Contra la literatura.** El objetivo publicado es que el 20 % más expuesto reciba entre el 76 % y el 96 % de las picaduras (Guelbéogo 2018) y ≥ 80 % del potencial de transmisión (Woolhouse 1997) [P]. El motor cae en ese intervalo sólo si cada origen reparte ≈ 10 hembras (0,80); con 1 por origen da 0,64 y con ≥ 100 por origen da ≥ 0,99, es decir, un puñado de personas recibe todo. **El parámetro que decide el resultado es el tamaño de la cohorte por origen (hembras que parten del mismo punto), que el motor no controla con ningún parámetro del agente** (§ 5.4).
6.  **No hay evidencia de que haga falta cambiar la regla de elección para acercarse a la literatura.** Lo que sí se sabe poco es de dónde parten las hembras en una AOI real (emergencia por charca, posición tras la oviposición). Ver la recomendación abierta (§ 10).

---

## 2. Qué se midió y con qué corridas

**Motor:** binario `mal_abm_fast` de la integración (`fc9634c`), sin cambios; valores por defecto intactos (`version: 7`). **Escenario:** variantes de E27 (AOI sintética `accra-synth-10x10`, 10 × 10 km, `N = 100 000` personas uniformes, 800 charcas en 1 km², 5 mm/día, 1 000 hembras en el centro, 30 días), vía el arnés de escenarios y copias del YAML con `config_overrides`. Brazos de control: `heuristic_mode = oracle` y movilidad apagada (los mismos de E27); el brazo de tratamiento oficial (`approx`, movilidad activa) sólo en la referencia (§ 4.1).

**Réplicas:** 20 semillas comunes `20261202 … 20261221` en todos los brazos (diferencias pareadas por semilla; IC 95 % con la t de Student sobre las 20 diferencias). Una corrida de E27 tarda ≈ 1,3 s; una de la aldea (200 000 hembras, 15 días) ≈ 7–12 s. En total ≈ 2 200 corridas en un M1 Pro, 8 procesos.

**Scripts** (`tools/eleccion/`): `lib.py` (corredor sobre el arnés), `suites.py` (los brazos), `run_arms.py` (corre y resume), `analysis.py` (métricas por corrida y diagnóstico por picadura), `geometry_null.py` y `null_table.py` (controles estadísticos), `cell_decomp.py`, `make_report.py` (tablas y figuras). Tablas CSV y figuras en `docs/plans/in-process/eleccion-persona/`.

**Reconstrucción de las personas.** `human_id = (cell_id << 32) | slot`, con `slot` el orden de la persona dentro de su celda en la lista de entrada; reproduce las posiciones de las picaduras con error < 3·10⁻⁴ m [M]. Eso permite, para cada picadura, calcular la posición de partida del día de la hembra (instantánea del día anterior, o el punto sembrado, o la charca natal si emergió) y el rango de la persona picada por distancia a ese punto.

### Métricas

| Métrica | Definición | Para qué |
|---|---|---|
| `s` (`s_top10`) | fracción de las picaduras humanas sobre las 10 personas más picadas (la del arnés) | continuidad con E27. **Depende del número de picaduras `n`** (piso `10/n`) y de `N`: no es comparable entre brazos con `n` distinto. |
| Personas efectivas `1/colisión` | colisión = P(dos picaduras al azar caen en la misma persona) | escala bien con `n`; la medida principal aquí. |
| Gini, top 1/5/20 % | sobre las personas **picadas** y sobre las **en riesgo** (todas las del conjunto de referencia, ceros incluidos) | el top 20 % sobre el conjunto en riesgo es la métrica de la regla 20/80. |
| Índice de dispersión `var/media` | por persona en riesgo; Poisson = 1; `k` binomial negativa por momentos | separa heterogeneidad real de azar. |
| Rango por distancia | puesto de la persona picada entre todas por distancia al punto de partida del día | mide directamente «la más cercana». Con movilidad se calcula con las casas, así que allí sólo es indicativo. |
| Conjunto en riesgo | personas a ≤ 1 km de la hembra sembrada más cercana (E27 y derivados) o a ≤ 1 500 m del centro (aldea) | referencia de la población para los porcentajes tipo 20/80. |

---

## 3. Qué dice la literatura (verificada en PubMed)

| Fuente | Qué establece | Ojo al compararlo |
|---|---|---|
| Woolhouse et al. 1997, *PNAS* 94:338-342 ([10.1073/pnas.94.1.338](https://doi.org/10.1073/pnas.94.1.338)) [P] | típicamente el 20 % de la población de hospedadores aporta al menos el 80 % del potencial de transmisión neto (`R0`); aplica a parásitos transmitidos por vectores | es la contribución a `R0`, no el recuento de picaduras |
| Guelbéogo et al. 2018, *eLife* 7:e32625 ([10.7554/eLife.32625](https://doi.org/10.7554/eLife.32625)) [P] | en Burkina Faso, con genotipado de sangre de 1 066 mosquitos, la distribución de picaduras superó la regla 20/80 en dos de tres encuestas: 20/85, 76 y 96 | es la medida directa de picaduras; depende de la ventana y de la media por persona, que el artículo no fija aquí |
| Smith et al. 2005, *Nature* 438:492-495 ([10.1038/nature04024](https://doi.org/10.1038/nature04024)) [P] | del ajuste a datos de comunidades: el 20 % de las personas recibe el 80 % de las infecciones; atribuye el efecto a picadura heterogénea **o** susceptibilidad heterogénea | no separa las dos causas, no es un dato de picaduras |
| Smith, Dushoff y McKenzie 2004, *PLoS Biol* 2:e368 ([10.1371/journal.pbio.0020368](https://doi.org/10.1371/journal.pbio.0020368)) [P] | modelos: la tasa de picadura humana es máxima poco después del pico de densidad, **cerca de los criaderos donde emergen los adultos** y en los bordes de las áreas pobladas | apoya cualitativamente el hallazgo del origen; es un modelo |
| Lindsay et al. 1993, *J Med Entomol* 30:368-373 ([10.1093/jmedent/30.2.368](https://doi.org/10.1093/jmedent/30.2.368)) [P] | en Gambia, hombres distintos difieren de forma consistente en atractivo para *An. gambiae* | cinco ensayos, seis cabañas; no da una distribución |

**No verificada:** la cita «Kelly/Hughes et al.» del encargo. La búsqueda en PubMed por esos autores y tema no devolvió ningún artículo, y el trabajo de Kelly del repositorio (`papers/spatial-analysis/…`, SDSS) no es un dato de heterogeneidad de picadura. No se cita nada de ellos aquí.

**Objetivo razonable [I].** Una distribución con el 20 % de las personas en riesgo recibiendo entre el 76 % y el 96 % de las picaduras (Guelbéogo, más la regla 20/80 como mínimo). Ni la literatura citada ni esta medición fijan un `k` de binomial negativa ni una media de picaduras por persona de referencia; por eso las comparaciones de § 5.4 se hacen a media ≈ 2,5 picaduras/persona y se declaran como orden de magnitud.

---

## 4. Referencia: E27 y el motor tal cual

### 4.1 Replicación de E27 con 20 semillas [M]

| Brazo | `s` (±IC95) | Personas picadas | Personas efectivas | Rango 1 |
|---|---|---|---|---|
| control (`oracle`, sin movilidad) | 0,927 ± 0,010 | 32,7 | 4,26 ± 0,46 | 0,69 |
| tratamiento (`approx`, movilidad) | 0,849 ± 0,018 | 52,3 | 5,16 ± 0,36 | 0,42* |
| tratamiento con `oracle` | 0,849 ± 0,018 | 52,4 | 5,17 ± 0,36 | 0,42* |

El informe de E27 (10 semillas) dio 0,928 y 0,862; con 20 semillas 0,927 y 0,849 (Δ pareada −0,077 ± 0,020). `approx` y `oracle` dan lo mismo con movilidad, así que la diferencia de E27 entre brazos no viene del modo de la heurística. (*) Con movilidad el rango usa las casas y es indicativo.

### 4.2 Lo que la cascada hace con cada picadura (control, 20 semillas) [M]

| Bloque de días | Picaduras | Rango 1 | Rango ≤ 3 | Rango mediano | Distancia mediana al punto de partida |
|---|---|---|---|---|---|
| día 1 (punto sembrado) | 5 491 | **1,000** | 1,000 | 1 | 17 m |
| días 6–10 (tras oviponer) | 3 115 | 0,136 | 0,316 | 6 | 45 m |
| días 11–30 (emergidas) | 6 599 | 0,701 | 0,758 | 1 | 19 m |

La primera picadura de cada hembra es el 83 % del total y `s` calculado sólo con primeras picaduras es 0,953: las repeticiones no explican la concentración. Picaduras consecutivas de una hembra sobre la misma persona: 0,8 % en E27 control. En la corrida de referencia de Accra (`runs/step5-2b`, sólo lectura) es el **51,5 %** [M]: en Accra las hembras repiten persona 60 veces más; ver § 9.

---

## 5. Atribución por mecanismo

### 5.1 Resultados nulos

Todos con el control de E27 como base (pareado, 20 semillas, IC 95 % sobre Δ de `s`). Tabla completa: `t4_sensibilidad.csv`; figura: `f3_sensibilidad.png`.

| Mecanismo (parámetro) | Valores probados | Δ`s` | Lectura |
|---|---|---|---|
| Alcance de CO₂ (`co2_activation_radius_m`) | 30, 50, 75, 100 (ref), 150, 200 m | −0,008 a +0,000 | sin efecto práctico |
| Alcance olfativo (`olfactory_radius_m`) | 10, 20, 30, 50 (ref), 70, 100 m | 10 m: **−0,187 ± 0,024**; 20 m: −0,053 ± 0,017; ≥ 30 m: |Δ| < 0,01 | sólo por debajo de la banda publicada (30–70 m [P]) |
| Capacidad de vuelo diaria | 150, 300, 590 (ref), 1 200, 2 400 m | |Δ| ≤ 0,004 | sin efecto |
| Paso, correlación, casting, desviación de anemotaxis | 10–100 m; 0–0,9; 0–0,6; 0–90° | |Δ| ≤ 0,005 | sin efecto |
| Viento débil (E19) | por debajo del umbral de bloqueo | 0,000 | sin efecto |
| Viento fuerte (E18) | bloquea el avance | +0,068 ± 0,011 con 164 picaduras (frente a 760) | no es un mecanismo de elección: casi no hay picaduras |
| Reposo (`resting_duration_days`) | 0,5 (ref), 1 d | 0,000 | sin efecto |
| Ciclo gonotrófico (`cycle_duration_days`) | 1, 2 (ref), 4 d | −0,043 ± 0,008 (1006 picaduras); +0,033 ± 0,007 (440) | actúa por el reparto entre ciclos (§ 4.2) |
| Fase de actividad (pesos DAY/EVENING/NIGHT/DAWN) | sólo EVENING, sólo NIGHT, plano | 0,000 a +0,001 sin movilidad | sin efecto sin movilidad |
| Densidad local, origen puntual (`N`) | 1 500 a 100 000 | `s` 0,92–0,97 en todo el rango; personas efectivas 2,8–5,9 | sin efecto: da igual cuántas personas haya cerca, gana la más cercana |

**Lectura.** En la cascada actual, mientras haya alguien dentro de la banda olfativa de la posición de partida (con 1 500 personas en 100 km² sólo 0,74 personas a ≤ 100 m, y aun así `s` = 0,95), la hembra se posa en la más cercana. Los parámetros de percepción y persistencia sólo importan cuando nadie está en la banda al inicio (radio olfativo ≤ 20 m).

### 5.2 El origen de las hembras (sitio de partida)

Mismas 1 000 hembras, repartidas en un disco de radio `ρ` (los mismos 100 000 habitantes). `t2_sitio_de_partida.csv`, `f1_sitio_de_partida.png`.

| `ρ` (m) | `s` sin movilidad | Personas efectivas sin mov. | `s` con movilidad | Personas efectivas con mov. | `s` del día 1 |
|---|---|---|---|---|---|
| 0 (E27) | 0,927 ± 0,010 | 4,3 ± 0,5 | 0,849 ± 0,018 | 5,2 ± 0,4 | 1,000 |
| 100 | 0,550 ± 0,029 | 24 ± 2 | 0,444 ± 0,021 | 35 ± 3 | 0,582 |
| 300 | 0,175 ± 0,005 | 144 ± 4 | 0,141 ± 0,005 | 207 ± 7 | 0,136 |
| 600 | 0,104 ± 0,004 | 373 ± 17 | 0,082 ± 0,003 | 556 ± 27 | 0,059 |
| 1 000 | 0,091 ± 0,003 | 767 ± 45 | 0,076 ± 0,004 | 1 133 ± 87 | 0,031 |

El piso de `s` es `10/n` (≈ 0,013–0,04 según `n`), de modo que con `ρ ≥ 600 m` `s` ya no distingue. Con el factorial 2 × 2 × 2 (origen × movilidad × densidad 100 k/10 k, 20 semillas, `t3b_efectos_principales.csv`), los efectos principales sobre `ln` de las personas efectivas son:

| Factor | Cambio | Efecto en `ln(personas efectivas)` | Equivale a |
|---|---|---|---|
| origen | punto → disco de 1 000 m | **+4,67 ± 0,12** | ×107 |
| movilidad | apagada → activa | +0,30 ± 0,07 | ×1,35 |
| densidad | 100 k → 10 k personas | −0,96 ± 0,12 | ×0,38 (hay menos personas que picar) |

Sobre `s`: origen −0,789 ± 0,008; movilidad −0,044 ± 0,008. **El origen aporta ≈ 94 % del efecto combinado (origen + movilidad) en escala logarítmica y ≈ 95 % en `s` [M].**

Origen por charca. En corridas de 60 días (`t7_poza_y_segunda_generacion.csv`), las hembras emergidas en la simulación (no sembradas) dan `s` = 0,758 ± 0,020 en el control y 0,589 ± 0,022 con movilidad, con 58 y 101 personas picadas: salir de una charca es otro origen puntual. Si los 1 000 puntos sembrados se dispersan en 1 000 m, las emergidas pasan a 0,191.

### 5.3 La movilidad (2d)

`t4_sensibilidad.csv`. Con el origen puntual de E27:

| Radio de salida | 0 | 100 m | 300 m | 1 000 m (ref) | 3 000 m | 50 % fuera siempre | 90 % fuera en EVENING |
|---|---|---|---|---|---|---|---|
| Δ`s` | 0 | −0,051 | −0,071 | −0,078 | −0,084 | −0,099 | −0,038 |
| `ln` personas efectivas | 0 | +0,14 | +0,20 | +0,21 | +0,22 | +0,30 | +0,11 |

El efecto se satura a unos 300 m; 1 000 m, el valor por defecto, no añade casi nada sobre 300 m. Cuando la «más cercana presente» rota entre los vecinos del punto con fracción ausente `q`, un reparto geométrico `(1−q)q^{k−1}` da `(1+q)/(1−q)` personas efectivas por fase (1,7 con `q` = 0,27; 3 con `q` = 0,5) [I]; lo observado (5,2 y 5,6) es el mismo orden de magnitud y ya explica por qué «sólo unas pocas». La movilidad no puede repartir más allá de los pocos vecinos más cercanos al origen mientras la cascada elija al más cercano.

El efecto depende de la fase: con la actividad sólo de noche la movilidad baja `s` sólo 0,027 (NIGHT: sólo el 6 % está fuera), con actividad plana 0,067, y con la de referencia (EVENING dominante) 0,078 [M]. Los porcentajes fuera de casa son los de la tabla de § 4.4 del plan 2d (priors).

### 5.4 Heterogeneidad en una población dispersa («aldea») y tamaño de cohorte por origen

Para poder comparar con la regla 20/80 hay que tener varias picaduras por persona. La «aldea»: 200 000 hembras en orígenes uniformes en un disco de 3 000 m de radio, **`m` hembras por origen** (`m` = 1, 10, 100, 1 000), 15 días, 100 000 personas, conjunto en riesgo = personas a ≤ 1 500 m del centro (6 950 personas, media 2,2–2,6 picaduras/persona). `t5_aldea.csv`, `f2_lorenz_aldea.png`, controles en `t11_nulos.csv`.

| `m` (hembras por origen) | Índice de dispersión (Poisson = 1) | Gini en riesgo | Top 5 % | **Top 20 %** | Con movilidad: top 20 % |
|---|---|---|---|---|---|
| 1 | 4,59 ± 0,06 | 0,651 | 0,251 | **0,636** ± 0,002 | 0,620 |
| 10 | 8,49 ± 0,08 | 0,773 | 0,343 | **0,804** ± 0,003 | 0,794 |
| 100 | 43,0 ± 0,4 | 0,941 | 0,870 | **0,988** | 0,982 |
| 1 000 | 432 ± 3 | 0,984 | 0,951 | **1,000** | 1,000 |
| *control Poisson uniforme (media 2,1)* | *1,00* | *0,377* | *0,133* | *0,406* | |
| *control sólo geometría (media 2,1)* | *1,60* | | | *0,476* | |
| *literatura* | | | | *0,76–0,96 (Guelbéogo); ≥ 0,80 (Woolhouse)* | |

Controles: media de 6 semillas (`null_table.py`); el CSV `t11_nulos.csv` da todos los valores.

Con el origen disperso (`m` = 1) el motor da menos concentración que el campo (0,64 frente a ≥ 0,76); con `m` ≈ 10 queda dentro del intervalo; con `m` ≥ 100 lo excede con holgura. **El resultado depende de `m`, un parámetro ambiental (cuántas hembras salen de cada charca o de cada sitio de reposo), no de ninguno del agente.** La movilidad apenas lo cambia (−0,016 y −0,011 en el top 20 % para `m` = 1 y 10).

---

## 6. Qué queda cuando el origen está disperso: geometría y reparto a animal

En la aldea con `m` = 1 (20 semillas, `t8_celdas.csv`, `t11_nulos.csv`), sobre las picaduras del día 1 (media ≈ 2,1 por persona):

| Componente | Índice de dispersión | Exceso sobre Poisson (1,00) | Parte |
|---|---|---|---|
| Observado | 3,51 | 2,51 | 100 % |
| Control sólo geometría (persona más cercana, campo uniforme de partida) | 1,60 | 0,60 | ≈ 24 % |
| Resto dentro de la celda de 1 km | 2,01 − 1,60 | 0,41 | ≈ 16 % (no atribuido) |
| Entre celdas de 1 km | 3,51 − 2,01 | 1,50 | ≈ 60 % |

La parte entre celdas es el cociente animales/personas de la celda (`P_c = P_animal · m`, plan de calibración de picaduras): con `p_animal = 0` el CV de las medias por celda baja de **1,06 a 0,04**, la parte entre celdas del 43 % de la varianza al 0,2 %, y la sobredispersión observada (índice 2,96, media 7,1) coincide con la del control de sólo geometría a esa media (3,02) con el top 20 % en 0,402 frente a 0,404 [M]. Es decir, con orígenes dispersos y sin reparto a animal el motor coincide con lo que da el «más cercano» sobre un campo uniforme, y su variabilidad es la del diagrama de Voronoi (CV² del área ≈ 0,28 [I]).

Aviso: en la AOI sintética el cociente animales/personas viene de `host_static` (derivado de Accra, no de los 100 000 habitantes del escenario), de modo que la **magnitud** del componente entre celdas es propia de esta AOI y no se ha verificado contra datos de campo. Lo que se mide es que el mecanismo existe y que es el segundo en importancia.

---

## 7. Cuánto explica cada mecanismo (escenario E27 y aldea)

| Mecanismo | Evidencia | Cuánto explica |
|---|---|---|
| **Origen común de las hembras (cohorte por origen)** | § 5.2, § 5.4 | **dominante**: en E27 ≈ 94–95 % de la caída posible de `s` (0,927 → 0,09); en la aldea decide si el top 20 % es 0,64, 0,80 o ≥ 0,99 |
| Persona más cercana en la banda olfativa (geometría de la cascada) | § 4.2, § 6 | es el mecanismo que transforma el origen en concentración (rango 1 = 100 % el día 1); con orígenes dispersos explica ≈ 24 % del exceso de dispersión y, sin animales, todo |
| Reparto a animal por celda | § 6 | ≈ 60 % del exceso de dispersión en la aldea; magnitud propia de la AOI |
| Movilidad 2d | § 5.3 | −0,078 en `s` de E27 (≈ 6 % del efecto del origen); se satura a 300 m |
| Segundo ciclo y estructura temporal | § 4.2, § 5.1 | rango 1 de sólo 14 % en los días 6–10: dispersa; acortar el ciclo a 1 día baja `s` 0,043 |
| CO₂, olor, viento débil, persistencia, exploración, reposo, densidad local | § 5.1 | sin efecto práctico (|Δ`s`| < 0,01) |
| Radio olfativo ≤ 20 m | § 5.1 | −0,05 a −0,19, pero fuera de la banda publicada |

---

## 8. Controles estadísticos (no son del motor)

*   **Poisson uniforme:** las mismas picaduras repartidas al azar sobre el conjunto en riesgo (`null_table.py`).
*   **Sólo geometría:** se lanzan 2 000 000 de puntos uniformes en el núcleo, cada uno se asigna a la persona más cercana, y la exposición relativa de cada persona es su fracción; las picaduras esperadas son Poisson(media · exposición). Reproduce lo que daría la cascada si **sólo** actuara «la más cercana» con un campo uniforme de partida. Es una expectativa sobre los datos, no una regla incorporada al motor ni una propuesta (`geometry_null.py`).

No se ha escrito ninguna asignación explícita de persona en el motor ni como variante de corrida.

---

## 9. Límites y lo que no se pudo hacer

1.  **No se corrió Accra completa.** Las comparaciones con Accra son sobre la corrida de referencia ya existente (`runs/step5-2b`, 60 días, semilla 42, sólo lectura): `s` = 0,579, 155 personas picadas de 5 640 276, 24,8 personas efectivas, top 20 % de las picadas 0,864 (sólo picadas; no comparable con la regla 20/80, que es sobre la población), primeras picaduras 0,607 (`t10_accra_referencia.csv`). La diferencia llamativa con E27 es la repetición de persona entre picaduras consecutivas, 51,5 % frente a 0,8 %: no se investigó (hay que mirar por qué las hembras de Accra no se desplazan entre ciclos).
2.  **Atributos de persona.** El atractivo individual (Lindsay 1993 [P]) no está en el motor y no se midió: requeriría tocarlo. Sólo se puede decir que no es necesario para explicar la concentración actual, que ya es excesiva con orígenes puntuales.
3.  **El rango con movilidad es indicativo**: la posición de cada persona por fase se calcula con una función hash del motor que no se replicó; se usan casas.
4.  **El brazo de viento** sólo cubre dos regímenes (débil/fuerte, E18 y E19); no hay brazo con viento moderado que oriente sin bloquear.
5.  **`s_top10` no es una métrica estable** entre brazos con `n` o `N` distintos (piso `10/n`); las conclusiones se apoyan en personas efectivas, dispersión y top 20 % sobre el conjunto en riesgo.
6.  Comparación con la literatura a una media de ≈ 2,5 picaduras/persona y 15 días; no hay media de referencia en las fuentes verificadas.
7.  No se cambió ningún valor por defecto ni la versión del YAML (7). No se re-registraron golden files.

---

## 10. Recomendación abierta (no implementada)

Ordenadas por lo que más reduce la incertidumbre del diagnóstico:

1.  **Medir el origen real en Accra** (medición F de 2d, § 7.4): para cada hembra, posición de partida del día y de la picadura, número de hembras por charca natal, distancia charca → persona más cercana y qué parte de las picaduras cae en la más cercana a la charca. Es el dato que decide `m` y, con él, si Accra está en el intervalo 0,76–0,96 o por encima. Con `--debug` ya salen `agents.parquet` y `bites.parquet`; falta sólo el análisis (el de `analysis.py` sirve tal cual).
2.  **Investigar por qué en Accra las hembras repiten persona en el 51,5 % de los pares** y en E27 en el 0,8 %: la posición de la hembra tras la picada y tras la oviposición, y si busca charca. Hipótesis: en Accra no hay charca alcanzable, y la hembra reinicia la búsqueda desde la persona que acaba de picar.
3.  **Si se quiere dispersión de origen, hacerlo por el agente:** un desplazamiento previo a la búsqueda (vuelo de la hembra tenera o reposo lejos de la charca natal) es un comportamiento del agente. Con `ρ` de 100 m ya `s` baja de 0,93 a 0,55 y con 300 m a 0,18 [M]; el valor realista de `ρ` es un dato de campo que no se ha buscado en este informe.
4.  **Estímulo por persona como hipótesis para después,** no ahora: un atractivo individual que escale el alcance olfativo (Lindsay 1993) actuaría a través de la cascada, sin elegir a nadie; sólo tiene sentido una vez resuelta la dispersión de origen, porque con orígenes puntuales la concentración ya es excesiva.
5.  **Validar el reparto a animal por celda** (≈ 60 % del exceso de dispersión de la aldea) con la AOI real, no con la sintética.
6.  **Fijar para E27 una métrica estable** (personas efectivas y top 20 % sobre el conjunto en riesgo) en vez de, o además de, `s_top10`.

---

## Reproducibilidad

```bash
uv sync --all-packages
export MAL_SYNTHETIC_SRC=/ruta/a/data/accra-coastal-test    # sólo lectura
uv run python mal-execution/scripts/make_synthetic_aoi.py --out runs/synthetic/accra-synth-10x10 --scenario E00 --src $MAL_SYNTHETIC_SRC
for s in ref start density sense flight wind mob cycle phase gen2 village vdiag fact; do
  uv run python tools/eleccion/run_arms.py $s --reps 20 --workers 8 ; done
uv run python tools/eleccion/make_report.py && uv run python tools/eleccion/cell_decomp.py && uv run python tools/eleccion/null_table.py
```
Para el diagnóstico por picadura: `run_arms.py start --only start0000_ctl,start0300_ctl,start1000_ctl --keep --tag _keep`. Los resultados por corrida van a `runs/eleccion/res/` (no versionado).
