# Población de mosquitos en las charcas: qué regula el motor y qué decidir

*   **Estado:** propuesta para decisión del autor. No modifica código ni datos.
*   **Fecha:** 2026-12-01.
*   **Commit de referencia:** `1515f5c7a849b90b5f63d7f10a3c9deaa86ca6f2` (rama `sim/charcas-individuales`, árbol `MalariaSentinel-wt-charcas`). Las líneas de código citadas corresponden a este commit.
*   **Datos:** AOI `accra-coastal-test`, año 2024 (`data/accra-coastal-test/`, sin versionar). Lluvia de su manifiesto: CHIRPS-2.0 (el plan original pedía v3.0). Ventana de medición: 4 × 4 km, 9 149 charcas en 16 celdas, 54 836 personas.
*   **Sustituye a:** `charcas_regulacion_v2.md` (borrador). Las cifras de equilibrio de campo medio de la v1 se retiran.
*   **Relación con otros planes:** `charcas-individuales.md` (base del diseño) y `rendimiento-abm.md` (plan de rendimiento). El orden de trabajo entre ambos está al final de esta sección.

---

## Estado

*Aplicado en `sim/charcas-individuales` (2026-12-01), sin subir a remoto:*

*   **Bug del lote (§7, paso 1 de §10):** commit `04f3e30`. Un sorteo de 0 huevos queda en 0; `gonotrophic.egg_batch_min` solo se aplica a sorteos positivos. El sorteo pasa a la función libre `draw_egg_batch`, con la misma llamada al RNG. Un sorteo de 0 no añade lote ni registro de puesta. Prueba: a 36 °C, 0 en 1000 sorteos. El texto de ODD se corrige en `cf9d265`.
*   **Claves sin uso (§7, paso 2 de §10):** commit `d11eeee`. Se retiran `probing_success_rate` y `gonotrophic_arrest_prob_dry` del YAML, del parser y del volcado C++, del esquema Python, de la lista de claves y de la regla de aestivación. Rechazo: el esquema Python (`extra=forbid`) las reporta como no reconocidas; hay prueba. `gonotrophic.feeding_success_rate` se conserva porque el motor la usa. Se regeneran `macros.tex` y `params-abm.tex`.

*Aplicado después, como aproximación (decisión del autor: no se obtendrán datos de menos de 100 m):*

*   **Geometría de orilla (P1):** el área de la charca permanente es `L × pools.shoreline_width_m` (0,5 m). `L` se estima en el motor y en el espejo Python con los recuentos de 100 m: bloque mixto `L = min(S, 4·(S/10)·√min(n, 100−n))`, con `S` el lado del bloque y `n` los píxeles de agua más humedal inundado; bloque lleno, `S` por cada vecino de tierra sin agua; agua abierta, sin charca. No cambia la ingesta ni el contrato `habitat`. **No está validada contra datos de 10 m.** Los vecinos fuera del artefacto no cuentan, así que un bloque lleno en el borde puede variar entre dos AOI. Las charcas siguen colocadas al azar en el bloque (decisión 9, sin hacer).

*Medido:* no hay medición nueva. No se ejecutó ninguna simulación en esta sesión. La cifra de §7 (36 °C, el mínimo infla las larvas) viene del binario anterior al cambio.

*Verificación:* ctest 321/321 (319 previas y 2 nuevas). Python con la configuración del repositorio (sin los dos módulos de torch): 675 passed; 1 failed, `test_prediction_pipeline::test_state_loader_fallback_and_shape`, que ya fallaba; 61 errors en `test_scenarios.py`, porque `data/accra-coastal-test/` no existe en este worktree. `tools/gen_concepts_values.py --check`: correcto. Comprobación posterior: el wrapper prefería una copia antigua en `abm/bin/`; tras sustituirla por el binario nuevo, y con `MAL_SYNTHETIC_SRC` apuntando a los datos del checkout principal (el fixture escribe en `runs/synthetic`, no en `data/`), las pruebas Python del motor (`abm/tests`) dan 105 passed y las puertas E20, E21, E22 y E26 pasan.

---

## Para decidir

Lo que sigue es lo que el autor debe decidir. Cada decisión tiene una recomendación y lo que pasa si no se toma.

| # | Decisión | Recomendación | Si no se decide |
|---|---|---|---|
| 1 | ¿Se aprueba la opción **P1** (margen de orilla para el agua permanente) como **corrección de fidelidad**? | Sí. Es una corrección de geometría, no una solución: la explosión sigue (crecimiento 0,052 adultos por día en julio, frente a 0,063). | El motor sigue tratando toda el área de agua permanente como hábitat de cría. |
| 2 | ¿Se añade un **contador de supervivencia desde huevo** y de lotes de puesta antes de cualquier cifra de abundancia? | Sí, es el paso 0. La métrica actual (`survival_to_pupa`) no mide eso. | Ninguna cifra de abundancia es comparable con el campo. |
| 3 | ¿Se prueba que la **pérdida por lluvia** no debe aplicarse a las charcas permanentes? | Sí, en una copia del código. Es el supuesto del que depende el titular (§4). | El titular "la lluvia frena la población" se queda sin comprobar. |
| 4 | ¿Qué **supervivencia adulta** diaria se usa? | Mientras no se verifique la fuente de 0,87, usar 0,80 a 0,91 como sensibilidad (0,911 de Depinay 2004). | El resultado depende de un número sin respaldo. |
| 5 | ¿Se implementa la **predación explícita** (P2) o la **supervivencia de campo como s0** (P3)? | P1 ahora. P3 no (es circular con la verificación). P2 solo con datos de depredadores en Accra. | Se queda P1 sin mecanismo de mortalidad en las charcas permanentes. |
| 6 | ¿Qué mortalidad larvaria se calibra, la de **contenedor** (Muriu) o la de **campo** (Orondo)? | Campo para la verificación de supervivencia; contenedor para la forma de la competencia (Beverton-Holt). | La verificación de supervivencia no tiene referencia definida. |
| 7 | ¿De dónde sale la **tasa de picadura humana** de Accra? | Buscar un estudio de capturas en Accra o medirla. | No se puede comparar la abundancia del motor con datos de campo. |
| 8 | ¿Se publican **cifras de abundancia**? | No, hasta tener datos de campo para la comparación (decisión 7) y el contador de la decisión 2. | Las cifras de este documento se leen como sensibilidad, no como resultado. |
| 9 | ¿Dónde se colocan las **charcas permanentes**? | Sobre la orilla, con una regla geométrica simple, antes de medir el margen. | El margen de P1 no es comparable entre corridas. |

---

## Glosario

*   **Charca (pool):** unidad de agua donde se desarrollan los inmaduros. Puede ser de lluvia (se llena y se seca) o permanente.
*   **Agua permanente:** charcas que no se secan. Aquí, el área de agua de cada bloque de 100 m.
*   **Margen (orilla):** franja de agua junto a la orilla de un cuerpo de agua. Es el hábitat de cría que P1 usa en lugar de toda la superficie.
*   **Supervivencia s0:** fracción de larvas que llegan a pupa en condiciones sin competencia (0,532, de Muriu, en contenedor).
*   **Beverton-Holt (BH):** forma de la competencia larvaria. κ es la capacidad (larvas por m²): 1 605 con Muriu.
*   **Pérdida por lluvia:** mortalidad larvaria por el lavado de las charcas con lluvia (Paaijmans; ajuste en recipientes de 16 cm).
*   **Desecación:** muerte de inmaduros por secado de la charca. El motor la modela con días de gracia y tasas (Koenraadt 2003).
*   **Instar:** estadio larvario (L1 a L4). Las larvas sembradas entran en instares avanzados.
*   **Lote de puesta (lote):** huevos que una hembra pone en una charca de una vez.
*   **Ciclo gonotrófico:** ciclo de búsqueda, alimentación, puesta y reposo de la hembra.
*   **HBR (tasa de picadura humana):** picaduras exitosas en personas por persona y noche.
*   **Precalentamiento (warm-up):** bandas de forzamiento anteriores al día 0, que llenan el estado de lluvia antes de empezar.
*   **Puerta (gate):** criterio de verificación con una referencia independiente, que no se usó para calibrar.
*   **uid:** identificador de cada adulto. Se asigna al emerger (`next_uid++` en `emerge_from_pools_`).

---

## Etiquetas de evidencia

| Etiqueta | Significado |
|---|---|
| **[M]** | Medido con el motor en esta sesión (5 semillas salvo que se diga otra cosa). |
| **[F]** | Tomado de una fuente. La verificación está en la sección 5. |
| **[K]** | Verificado leyendo el código (archivo y línea). |
| **[C]** | Cálculo propio a partir de constantes o de medidas. |
| **[EP]** | Supuesto sin respaldo. No se usa como resultado. |

---

## Orden de trabajo entre los dos planes

Los dos planes se tocan entre sí. Este orden se aplica a ambos y es idéntico en los dos documentos.

1. **La población de diseño es desconocida hasta decidir el plan de charcas.** La memoria y el tiempo de Accra dependen del número de adultos en el pico. El plan de rendimiento no lo conoce; hasta que el plan de charcas fije el escenario, sus cifras de memoria son condicionales.
2. **Primero el plan de charcas, luego la línea base de rendimiento.** La corrección del lote de huevos (`draw_egg_batch_`) y los contadores nuevos cambian el resultado de la simulación, y con ello el checksum del paso 0 del rendimiento. Si la línea base se toma antes, hay que repetirla.
3. **Archivos compartidos.** Los dos planes tocan `mosquito_submodel.cpp` (lote de huevos, contadores, emergencia), `pool_cohort_bank.cpp` (contador de supervivencia, siembra, ordenaciones) y `pool_runtime.cpp` (métricas, colocación, siembra). Se hacen en una sola rama y en este orden: primero el plan de charcas; el plan de rendimiento se aplica después sobre ese resultado.
4. **Cada cambio que altera el checksum se anota** en el plan que lo causa, con el checksum nuevo, para que la otra línea base pueda compararse.

---

## 1. Resumen

1.  **La pérdida por lluvia es el freno de la población en la ventana enero–mayo.** Quitarla multiplica el crecimiento de adultos por 3,6 (0,019 a 0,070 por día). Esto depende de un supuesto no probado: que la pérdida se aplica también a las charcas permanentes (§4). `[M]` + `[EP]`
2.  **La competencia larvaria y la desecación no tienen efecto medible a la densidad y el tiempo probados** (150 días, ventana pequeña). La competencia solo se hará vinculante cerca de la capacidad. `[M]`
3.  **Las charcas de agua permanente aportan casi todos los adultos.** Quitarlas reduce los adultos a 120 días un 89 % en la ventana julio–noviembre (1,2·10⁵ a 1,3·10⁴). `[M]`
4.  **La explosión de la corrida de un año se reproduce en la ventana de 150 días cuando la población empieza en julio.** El crecimiento es 0,063 por día (se duplica cada ≈11 días `[C]`). Empezando en enero sin precalentamiento es 0,019. El control de §3.1 muestra que la diferencia viene del mes de inicio y no del precalentamiento. `[M]`
5.  **La supervivencia adulta es el parámetro que más mueve el resultado.** Con 0,80 el crecimiento de enero es negativo; con 0,90 es 0,032 por día; con 0,87 (base) es 0,019. El valor 0,87 no está verificado. `[M]` + `[F]`
6.  **Opción P1 es una corrección de fidelidad, no una solución de la explosión.** Reduce el nivel a un 20–30 % y el crecimiento un 18–23 %, pero el crecimiento sigue siendo 0,052 por día en julio. `[M]`
7.  **Ningún contraste independiente pasa.** La métrica que se llamaba "supervivencia larvaria" (`survival_to_pupa`) no es supervivencia desde huevo (§3.4). La picadura humana del motor es 0,003 (enero) a 0,16 (julio), frente a 5 a 37 en el norte de Ghana. `[M]` + `[F]`
8.  **Recomendación:** P1 como corrección, con las decisiones 2 y 3 antes de cualquier cifra de abundancia.

---

## 2. Método, datos y controles

**Ventana.** 4 × 4 km del AOI `accra-coastal-test` (celdas de 1 km de la fila 4 a la 7 desde el sur, columnas 8 a 11). Agua más humedal 30 %, suelo 67 %. Son 9 149 charcas en 16 celdas: **≈570 charcas por km²** `[M]`.

**Recorte y caja.** El artefacto de 100 m y el forzamiento diario se recortan a la ventana. La caja del motor es `--bbox -0.378,5.5359,-0.342,5.5718` con celdas de 1 000 m, y la altura se acorta a 0,0359° para que el motor no redondee a 5 filas. `[M]`

**Forzamiento de la ventana.** En los 150 días desde el 1 de enero: 538 mm de lluvia con 47 días ≥ 1 mm. En los 150 días desde el 1 de julio (bandas 182 a 331): 262 mm con 31 días ≥ 1 mm. Temperatura media mensual de 24 a 28 °C. `[M]`

**Cómo se elige el arranque.** `--month` solo cambia la etiqueta de fecha. El arranque lo fija `--warmup-bands`: el motor integra esas bandas de lluvia antes del día 0. Como el archivo de 2024 tiene 366 días, `--warmup-bands 182` arranca siempre el 1 de julio. `[M]` + `[K]`

**Control 1: enero con precalentamiento.** Para separar mes de inicio y precalentamiento hacía falta un enero con 182 bandas antes. El archivo de 2024 no tiene diciembre de 2023, así que se construyó un caso (`base_prepjan`) con 182 bandas de enero a junio de 2024 copiadas delante. Así el día 0 es el 1 de enero y el precalentamiento tiene el mismo contenido que el de julio. Es historia sintética: el precalentamiento de enero no es un dato real. `[M]`

*Hallazgo de la herramienta:* la corrida "enero con 182 bandas" sobre el archivo original (`base_w182`) sale idéntica, adulto a adulto, a la de julio en las 5 semillas. El motor ignora la etiqueta de mes y arranca en la banda 182. Por eso el control necesitó el archivo ampliado. `[M]`

**Control 2: julio con la opción P1.** Se corrió `shoreline_approx` con arranque el 1 de julio y precalentamiento real. `[M]`

**Diseño.** 5 semillas por caso, 150 días, transmisión activa. El crecimiento es la pendiente de ln(adultos) entre el día 60 y el último día. HBR es el promedio de los días 60 a 149. Ninguna corrida llegó al tope de 5·10⁶ adultos.

**Ablaciones.** Cada una cambia una sola cosa en una copia de las constantes o del artefacto:

| Caso | Qué cambia |
|---|---|
| `base` | Nada. |
| `norain_env` | Lluvia = 0 (solo queda el agua permanente). |
| `rainloss_off` | Sin pérdida por lluvia. |
| `nodesic` | Sin desecación (gracia y tasas a cero). |
| `desicc_hard` | Desecación muy dura (gracia 0 y tasa 1,0 por día). |
| `no_bh_competition` | Sin competencia (capacidad 10⁹ por m²). |
| `kappa10` | Competencia fuerte: κ = 10 larvas por m² (160 veces más fuerte que κ de Muriu). |
| `lay_guaranteed` | `none_weight` = 10⁻⁹ y radio de percepción 2 000 m (ver §3.3). |
| `one_random_class` | Cultivo y urbano pasan a "abierta". |
| `no_perm_water` | Clases de agua y humedal a cero. |
| `shoreline_approx` (P1) | Agua solo en bloques mixtos (5 a 95 %) y con 1 píxel (100 m²). Es cota superior del margen (50 m² reales). |
| `adult_surv_080`, `adult_surv_090` | Supervivencia adulta diaria 0,80 y 0,90. |
| `egg_batch_min0` | Mínimo del lote a 0 (ver §7). |
| `arrest_dry_on`, `probing_low` | Claves sin uso (ver §7). |
| `hot36`, `hot36_minbatch0` | Temperatura constante de 36 °C, con y sin el mínimo del lote. |

---

## 3. Resultados

### 3.1 Control de arranque: mes de inicio frente a precalentamiento

| Condición | Arranque | Precalentamiento | Crecimiento adultos/día | Larvas a día 120 | Adultos a día 120 |
|---|---|---|---|---|---|
| Enero, frío (`base`) | 1 ene | Ninguno | 0,0194 ± 0,0013 | 36 000 ± 11 000 | 1 608 ± 510 |
| Enero, con precalentamiento (control 1, `base_prepjan_w182`) | 1 ene | 182 bandas de ene–jun (sintéticas) | 0,0186 ± 0,0012 | 35 000 ± 18 000 | 1 352 ± 560 |
| Julio, con precalentamiento (`base_m7`) | 1 jul | 182 bandas de ene–jun (reales) | 0,0634 ± 0,0014 | 816 000 ± 112 000 | 120 100 ± 15 000 |

**Lectura.** El precalentamiento no cambia el resultado de enero (0,0186 frente a 0,0194, dentro de la desviación). La diferencia entre enero y julio (×3,4 en el crecimiento, de 0,0186 a 0,0634) viene del mes de inicio. `[M]`

### 3.2 Ablaciones (crecimiento adultos/día, media ± desviación de 5 semillas)

| Caso | Enero (frío) | Julio (precalentado) | Lectura |
|---|---|---|---|
| `base` | 0,0194 ± 0,0013 | 0,0634 ± 0,0014 | Referencia. |
| `norain_env` (sin lluvia) | 0,0707 ± 0,0009 | 0,0834 ± 0,0071 | Solo el agua permanente. |
| `rainloss_off` (sin pérdida por lluvia) | 0,0697 ± 0,0005 | 0,0749 ± 0,0068 | Enero ×3,6. Julio: dentro del ruido. |
| `nodesic` (sin desecación) | 0,0189 ± 0,0008 | no medido | Sin efecto. |
| `desicc_hard` (desecación muy dura) | 0,0199 ± 0,0010 | no medido | Sin efecto. |
| `no_bh_competition` | 0,0195 ± 0,0007 | 0,0640 ± 0,0016 | Sin efecto. |
| `kappa10` (competencia fuerte) | 0,0191 ± 0,0017 | 0,0591 ± 0,0019 | Enero sin efecto; julio −7 %. |
| `lay_guaranteed` | 0,0159 ± 0,0017 | no medido | −18 %; adultos a día 120: 743 frente a 1 608. |
| `one_random_class` | 0,0188 ± 0,0012 | no medido | Sin efecto. |
| `no_perm_water` | 0,0136 ± 0,0034 | 0,0468 ± 0,0024 | Julio −26 %. |
| `shoreline_approx` (P1) | 0,0150 ± 0,0020 | 0,0519 ± 0,0035 | Julio −18 %; nivel ×0,20. |
| `adult_surv_080` | −0,0108 ± 0,0043 | no medido | Signo negativo. |
| `adult_surv_090` | 0,0318 ± 0,0006 | no medido | Duplica el crecimiento. |
| `egg_batch_min0`, `arrest_dry_on`, `probing_low` | idéntico a `base` | no medido | Ver §7. |
| `hot36` (36 °C constante) | Extinción: 3 adultos a día 30, 0 a día 120 | no medido | Ver §7. |

**Niveles a día 120 en la ventana de 16 km²** `[C]`: enero base 100 adultos/km²; julio base 7 500/km²; julio con P1 1 500/km².

### 3.3 Competencia, desecación y lluvia

*   **Competencia.** Con κ = 10 (160 veces más fuerte que κ de Muriu) el crecimiento de enero no cambia (0,0191 frente a 0,0194). En julio baja un 7 % (0,0591 frente a 0,0634). **La competencia no tiene efecto detectable a la densidad y el tiempo probados (150 días, ventana pequeña); se hará vinculante solo cerca de la capacidad.** `[M]`
*   **Desecación.** Sin desecación (`nodesic`) o con desecación muy dura (`desicc_hard`), el crecimiento de enero no cambia (0,0189 y 0,0199 frente a 0,0194). **No hay contador de muertes por desecación, así que no se puede decir si la desecación actúa y no se nota, o si no actúa.** `[M]`
*   **Pérdida por lluvia.** Sin ella, enero pasa de 0,019 a 0,070. **Supuesto no probado:** la pérdida de Paaijmans se aplica a todas las charcas con agua, también a las permanentes, y su ajuste viene de recipientes de 16 cm. El titular de §1 (punto 1) depende de este supuesto; falta la prueba de excluir las charcas permanentes. `[M]` + `[EP]`
*   **Puesta garantizada (`lay_guaranteed`).** El resultado va en sentido contrario a lo que se esperaría (más puestas, menos crecimiento): −18 % en enero y −54 % en adultos a día 120. El caso cambia dos parámetros a la vez. La escala de distancia de la elección de charca es `r / ln(1/0,3)`: con el radio por defecto (70 m) es ≈58 m; con 2 000 m es ≈1,66 km (×28). Así, las hembras reparten los lotes entre charcas mucho más lejanas. **Hipótesis, no medida:** parte de los lotes va a charcas de tipo menos productivo. Sin contador de lotes por hembra no se puede comprobar. Prueba propuesta: cambiar `none_weight` y el radio por separado.

### 3.4 Métrica de supervivencia: qué mide y qué no

`survival_to_pupa` es `pupated_ / larvae_entered_` (`pool_runtime.cpp:297`, `pool_cohort_bank.cpp`). Ambos contadores solo cuentan los inmaduros sembrados (`seeded`), que entran en instares avanzados. El numerador sube solo para esos inmaduros. **No es supervivencia desde huevo:** un valor puede superar s0 = 0,532 (el valor medido en la semilla 1 de enero es 0,736). Para medir supervivencia desde huevo hace falta añadir un contador nuevo, antes de cualquier decisión. `[K]` + `[M]`

---

## 4. Qué regula el motor (y qué no)

1.  **Lluvia (pérdida por lluvia).** Es el freno principal en la ventana de enero: sin ella el crecimiento sube 3,6 veces. En julio su efecto es menor y dentro del ruido. Supuesto no probado (§3.3). `[M]` + `[EP]`
2.  **Competencia larvaria (Beverton-Holt).** No regula con κ de Muriu ni con κ = 10 en la ventana probada (§3.3). `[M]`
3.  **Desecación.** Sin efecto medible; no se sabe si actúa (§3.3). `[M]`
4.  **Agua permanente.** Fija el nivel de población y aporta la mayor parte de los adultos en julio. Quitarla reduce los adultos a 120 días un 89 % (1,2·10⁵ a 1,3·10⁴). `[M]`
5.  **Supervivencia adulta.** Es el único mecanismo de densidad cero que cambia el signo del crecimiento. `[M]`
6.  **No hay regulación por densidad dentro de 150 días y esta ventana.** La competencia larvaria no frena, y la adulta no existe en el motor. `[M]`

**Lectura.** Dos resultados se compensan. La supervivencia larvaria del motor hasta pupa es ≈0,7, mientras que el campo de Kenia (Orondo 2023) da ≤0,03 en hábitats permanentes (con la advertencia de §5, fila 2). La población adulta, en cambio, es baja frente a la picadura humana de referencia del norte de Ghana (0,003 a 0,16 frente a 5 a 37). Ninguna de las dos comparaciones es directa para Accra. `[M]` + `[F]`

---

## 5. Correcciones de fuentes

Fuente: `verificacion_fuentes.md`, basada en PubMed. Las correcciones son de esa verificación; no se volvieron a leer los textos completos salvo donde se indica.

| # | Afirmación de la v1 | Corrección | Verificación |
|---|---|---|---|
| 1 | Mwangangi 2006: «mortalidad total de 98,3 % entre L1 y adulto (supervivencia 1,7 %)». En la v2 se citaba como referencia de G1: «1,7 % de mortalidad global en campo». | 98,3 % es la **mortalidad global de inmaduros** en cinco arrozales de campo (tablas de vida verticales, todas las etapas). El 1,7 % es la **supervivencia** total de esas etapas, no una mortalidad. La supervivencia de L1 a adulto en tamiz semicampo es **69,4 %**. Ninguna cifra es de larva a pupa, así que no sirve como referencia de `survival_to_pupa`. | Texto completo |
| 2 | Orondo 2023: depredación 75,8 % (pez), 69 % (chinche), 69,5 % (ninfa) «Kenia, campo». | Esos porcentajes son de **laboratorio**. El campo da mortalidad larva–pupa >97 % (*An. arabiensis*) y 100 % (*An. funestus*) en cuatro hábitats permanentes. | Resumen |
| 3 | Desecación «Gimnig 2003». | Es **Koenraadt et al. 2003**, *Malar J* 2:20, DOI 10.1186/1475-2875-2-20. Gimnig 2002 es otro artículo. | Resumen |
| 4 | Costantini 1996: 3·10⁵ hembras por km² como «extremo superior». | Consenso de **150 000 a 350 000** hembras de *An. gambiae* s.l. **por aldea** (Burkina Faso). No da área. | Resumen |
| 5 | Mattah 2017: «61,3 % de la producción de criaderos permanentes». | No está en el resumen. El resumen dice que el **66 % de los hábitats** eran permanentes (hábitats, no producción). | Resumen |
| 6 | Kibret 2019: 0,5 m como ancho productivo. | Es un **criterio de profundidad** (charcos de menos de 0,5 m) que el modelo usa como anchura. No es una anchura medida. | Texto completo |
| 7 | 70–90 % de hábitat en charcos de orilla. | El 70–90 % cita a Kibret et al. 2018. El 70–80 % de Kesem y Koka es de Kibret 2017. | Texto completo |
| 8 | Coleman 2023: HBR 10,6–18,8; EIR 13,6–16,3. | Las HBR son **en interior**; en exterior, 11,3 y 16,4. EIR 16,3 es medida; 13,6 es ajustada. | Resumen |
| 9 | Depinay 2004: mortalidad de huevo ≈0,01 por día. | La supervivencia de huevo de 0,99 es un **supuesto arbitrario** de la fuente, no una estimación. Depinay usa 0,911 de supervivencia adulta diaria. | Texto completo |
| 10 | Adulto 0,87 (Lardeux, citado en el YAML). | **No verificado.** Depinay da 0,911; Costantini da 80–88 % por día. | No verificado |
| 11 | Ong'wen 2020, 88,3 % a 24 h «en laboratorio». | El valor coincide; el ámbito «laboratorio» no está en el resumen. | Parcial |
| 12 | Koga 2–4 larvas/m² (Kibret 2017). | Koga es 1,9 larvas/m². | Texto completo |
| 13 | Muriu «154 larvas por maceta». | La cifra sale de κ = 1 605 × 0,096 m², no de Muriu. | Texto completo |

Verificado sin cambio: Minakawa 2012; Kibret 2017 (70–80 %); Gimnig 2002 (+0,020 días por larva); Muriu (0,43, 0,32, 0,09); Appawu 2004 (HBR 36,7 y 5,2; EIR 418). `[F]`

---

## 6. Fallos de diseño

| Ítem | Estado | Evidencia |
|---|---|---|
| **F1** término `m` residual | Eliminado. Añadirlo duplicaría una pérdida que el motor ya modela. | `[M]` |
| **F5** campo medio sin lluvia, desecación ni temperatura | Sustituido por ablaciones del motor. Los equilibrios de la v1 se retiran. | `[M]` |
| **F6** fracción húmeda por número y no por área | Confirmado. Con ρ_c = 0,9 y z = 0,17, la fracción húmeda por número es 0,17 y por área es **0,57**. | `[C]` (`wet_area.py`) |
| **F7** lotes por hembra y día | **No medido**: el registro no cuenta ovipostiones. Cálculo con constantes: 1 lote cada 2 días tras el primer ciclo de 4 días, 120 huevos y éxito de sondeo de alimentación 0,825 (valor que usa el motor; ver §7), ≈0,4 lotes por hembra y día. | `[C]` |
| **F8** elección de charca ciega al área | Confirmado en código: el peso es `(w_tipo/w_max)·e^(−d/s)` y no contiene el área (`pool_oviposition.cpp:88`). Las charcas pequeñas se saturan pronto. Con κ = 10 la saturación casi no pesa en la ventana. | `[K]` + `[M]` |
| **F9** termofunciones y supervivencia adulta como sensibilidad | Hecho (§3.2). Temperatura de la ventana: 24–28 °C; solo se probó 36 °C. | `[M]` |
| **F10** cota inferior del lote en temperaturas extremas | Bug confirmado (§7). | `[M]` + `[K]` |
| **F11** claves sin uso | Confirmado (§7). | `[M]` + `[K]` |
| **F17** perímetro frente a superficie | La decisión que cambia el nivel es margen frente a superficie, no el perímetro. Con un píxel por bloque mixto: nivel ×0,30 y crecimiento −23 % en enero. Recomendación: 100 m ahora; 10 m solo si las puertas lo exigen. | `[M]` |
| **F18** colocación uniforme de charcas permanentes en el bloque | Confirmado en `place()` (`pool_registry.cpp`): puntos uniformes en el bloque de 100 m. Una charca permanente puede quedar lejos de la orilla. Efecto no medido. | `[K]` |
| **F20** circularidad de la puerta | Los contrastes usados no sirven para calibrar (s0 y κ de Muriu; ℓ de Paaijmans; desecación de Koenraadt). La supervivencia de campo (Orondo, Mwangangi) no se usa para calibrar, pero la adulta (0,87) no está verificada. | §9 |
| **F21** estacionalidad y semillas | Hecho: 5 semillas; arranques en enero (con y sin precalentamiento) y julio (§3.1). | `[M]` |
| **F22** efectos de borde | No hecho. Toda la ventana se mide, incluidos los bordes. Recomendación: medir solo celdas centrales con un anillo de 1 km. | — |

---

## 7. Errores del motor y claves sin uso

**Bug del lote mínimo** (`mosquito_submodel.cpp:483`, en `draw_egg_batch_`). El código dice que las temperaturas extremas anulan el lote, pero después `if (eggs < egg_batch_min) eggs = egg_batch_min;` sube un 0 a 30 huevos. La intención del comentario es anular. `[K]`

*Medición:* con 36 °C constantes, el mínimo infla las larvas acumuladas de 150 días: 2 662 frente a 1 573 (semilla 1) y 4 235 frente a 1 225 (semilla 2) con `egg_batch_min` = 0. La población se extingue en ambos casos, así que el efecto es un exceso de larvas en una población que ya colapsa. El número de sorteos de 30 no se contó. `[M]`

*Alcance:* en la ventana (24–28 °C) el bug no se activa: `egg_batch_min0` es idéntico a `base`. Es un bug latente para Accra, no para el norte ni para altitudes frías.

**Claves sin uso.** Se leen en `config.cc` y se vuelcan en `config_dump.cpp`, pero ninguna función de la simulación las usa. `[K]`

| Clave | Valor | Estado | Medido |
|---|---|---|---|
| `species.<fila>.probing_success_rate` | 0,7275 (rango 0,465–0,99) | **Sin uso.** | `probing_low` (0,465) = `base` exacto. `[M]` |
| `species.<fila>.gonotrophic_arrest_prob_dry` | 0,2704 (y otros por especie) | **Sin uso.** | `arrest_dry_on` (0,27) = `base` exacto. `[M]` |
| `gonotrophic.feeding_success_rate` | 0,825 | **Es la que usa el motor** (transición PROBING → BLOOD_FED, `gonotrophic_cycle.hpp:57, 71`). | — |

Decisión pendiente: implementar el arresto gonotrófico en estación seca (que es un mecanismo independiente de la densidad y tiene un dato publicado) o retirar la clave del YAML con la regla de rechazo de claves.

---

## 8. Opciones P1 a P3

Las opciones se nombran P1, P2 y P3 solo en este documento. Las del plan de rendimiento se nombran R1 a R11.

### P1: geometría del margen (recomendada, como corrección de fidelidad)

*   **Qué cambia:** el hábitat de agua permanente pasa de la superficie a la franja de orilla (perímetro × 0,5 m, con 1 píxel por bloque mixto como aproximación). Corrección del bug de §7 y decisión sobre las claves sin uso.
*   **Qué se conserva:** Beverton-Holt con s0 = 0,532 y κ = 1 605 (Muriu); pérdida por lluvia (Paaijmans); desecación (Koenraadt); supervivencia adulta (con su verificación pendiente); la forma de elección de charca.
*   **Medido:** nivel ×0,20 a ×0,30 y crecimiento −18 % a −23 % (§3.2). Es cota superior del margen (100 m² por bloque frente a ≈50 m²). `[M]`
*   **Lo que no hace:** **no corrige la explosión.** El crecimiento de julio sigue en 0,052 por día (dobla cada ≈13 días `[C]`). No pasa las puertas G2 ni G3 (§9). Es la opción mínima y fiel al diseño, no una solución.

### P2: predación explícita en hábitat permanente

*   **Qué cambia:** un término de mortalidad larvaria por depredadores en las charcas permanentes, con la estructura de Onen 2025 (semicampo: 3,2, 7,0 y 9,6 larvas por día y depredador) y de Orondo 2023 (campo: >97 % larva–pupa).
*   **Bloqueo:** exige densidades de depredadores en Accra, que no existen. Si el término se ajusta a la supervivencia de campo, se convierte en un `m` con nombre, y eso reabre la objeción F1. Debe decidirlo el autor.
*   **Lógica publicada:** alta (añade un mecanismo con fuente), pero no se puede parametrizar hoy.

### P3: supervivencia de campo como s0

*   **Qué cambia:** s0 pasa de 0,532 (contenedor, Muriu) a ≈0,03 (campo, Orondo).
*   **Lógica publicada:** baja. Pierde el ajuste de Muriu, y pasaría la puerta de supervivencia **por construcción**, porque usa el mismo dato: sería circular.
*   **No se recomienda.**

**Orden:** P1 (conserva todo lo publicado) > P2 (añade un mecanismo publicado, sin datos) > P3 (cambia el calibrado y queda circular).

---

## 9. Puertas de verificación

La puerta G1 de la versión anterior (supervivencia larvaria en hábitat permanente) **se retira**. Medía `survival_to_pupa`, que no es supervivencia desde huevo (§3.4), y su referencia de Mwangangi no es larva–pupa (§5, fila 1). Se restituirá cuando exista el contador de supervivencia desde huevo.

| Puerta | Qué mide | Referencia independiente (no usada para calibrar) | Criterio | Resultado | Estado |
|---|---|---|---|---|---|
| **G2** abundancia adulta | Picaduras exitosas en humanos por persona y noche. | Accra: no hay referencia publicada encontrada. Norte de Ghana: Appawu 2004 (5,2 a 36,7); Coleman 2023 (10,6 a 18,8 en interior). | Solo se evalúa con un dato de Accra. Con la referencia del norte, pasa si está a un factor 10. | 0,003 (enero), 0,16 (julio), 0,90 (julio sin lluvia). | **No evaluable** (con la referencia del norte, no pasa). |
| **G3** estacionalidad | Densidad larvaria de la ventana julio–noviembre frente a la de enero–mayo, con el mismo precalentamiento. | Sabtiu 2025: 77 % de las larvas de agricultura urbana de Accra en la estación lluviosa. Reserva: es una proporción de capturas, no una densidad. | Pasa si la densidad larvaria de enero–mayo (538 mm, 47 días ≥ 1 mm) es mayor que la de julio–noviembre (262 mm, 31 días ≥ 1 mm), con el mismo precalentamiento en ambos arranques. | Enero–mayo ≈3,5·10⁴ larvas a día 120; julio–noviembre ≈8,2·10⁵ (cociente ≈0,04). | **No pasa** (signo invertido). |
| **G4** no circularidad | Ningún dato de G2–G3 se usa para calibrar s0, κ, ℓ, desecación ni supervivencia adulta. | Muriu, Paaijmans y Koenraadt son de calibración; Orondo, Sabtiu, Appawu y Coleman no. | Se cumple si G2 y G3 usan solo fuentes no calibradoras. | Cumple. La supervivencia adulta (0,87) no está verificada: no puede servir de puerta. | Cumple con reserva. |

**Falsabilidad.** Si G2 o G3 no pasan con la opción elegida, las cifras de abundancia no se usan como resultado. Esta es la situación actual.

**Lo que no hace la puerta:** no mide el efecto de borde (F22) ni la abundancia de Accra en el terreno. Las referencias de picadura son del norte y de contextos rurales: la comparación da un orden de magnitud, no una calibración.

---

## 10. Pasos de implementación (si el autor aprueba P1)

0.  **Contadores** (paso previo a todo lo demás): supervivencia desde huevo por etapa, lotes de puesta por hembra y día, muertes por lluvia y por desecación por etapa. Renombrar o definir `survival_to_pupa` con su numerador y denominador reales. Prueba: el contador de supervivencia desde huevo cuadra con la suma de muertes por etapa.
1.  **Bug del lote** (`mosquito_submodel.cpp:483`): que un sorteo de 0 siga siendo 0 (el mínimo solo si el sorteo es positivo, o eliminarlo si no hay dato). Prueba: `hot36` da 0 huevos por lote.
2.  **Claves sin uso**: implementar (arresto en estación seca, sondeo) o retirar del YAML con la regla de rechazo de claves. Prueba: cambiar la clave cambia la salida.
3.  **Margen** (ingesta y `pool_registry.cpp`): campo `shoreline_m` por bloque mixto, `A_hab = shoreline·w` para `surface` y `wetland`, con `w` = 0,5 m. Contrato `habitat` 5.0 → 5.1. Prueba: un bloque con 50 píxeles de agua da A_hab = 50 m².
4.  **Colocación de charcas permanentes** sobre la orilla (no uniforme en el bloque). Regla por definir (decisión 9).
5.  **Prueba de la pérdida por lluvia** en charcas permanentes: copia del código que la excluye. Es la decisión 3.
6.  **Puertas G2 a G4** en `tests/scenarios`, con 5 semillas, celdas centrales con anillo de 1 km y precalentamiento en ambos arranques.
7.  **Documentación:** `docs/concepts/abm/` (ODD): forzamiento de `--warmup-bands` (el arranque lo fija el precalentamiento), límite de la competencia en la ventana probada, pérdida por lluvia aplicada también al agua permanente, correcciones de §5. Corregir la fila 17 de TP §11 (83 frente a 53 frente a 52,8).

No se propone ningún parámetro nuevo con el nombre `m`.

---

## 11. Preguntas abiertas

1.  **Calibración larvaria:** ¿campo o contenedor? (decisión 6).
2.  **Arresto gonotrófico en estación seca (0,27):** ¿se implementa? Recomendación: sí, si hay fuente de Accra para esa ventana.
3.  **Pérdida por lluvia en permanentes:** ¿se aplica? Recomendación: probarlo antes de cualquier cifra (decisión 3).
4.  **Supervivencia adulta:** ¿qué valor? Recomendación: 0,80 a 0,91 como sensibilidad hasta verificar la fuente de Lardeux (decisión 4).
5.  **Colocación de charcas permanentes:** decisión 9.
6.  **Elección de charca por área:** ¿debe depender del área? Recomendación: no ahora; probarlo como ablación (no medido). En la ventana su efecto es pequeño (κ = 10 cambia el crecimiento un 7 %).
7.  **Qué mide `survival_to_pupa`:** resuelto en el texto (§3.4); falta el contador desde huevo (paso 0).
8.  **HBR de referencia para Accra:** decisión 7.
9.  **Arranque de enero:** ya medido con un precalentamiento sintético (§3.1). Repetirlo con lluvia real de diciembre de 2023 si existe.

---

## 12. Qué no se pudo medir

*   Lotes de puesta por hembra y día (no hay contador).
*   Muertes por desecación y por lluvia por etapa (no hay contador): no se sabe si la desecación actúa.
*   Supervivencia desde huevo (no hay contador).
*   Efecto de colocar las charcas permanentes sobre la orilla (F18).
*   Efecto de excluir la pérdida por lluvia solo en charcas aleatorias (requiere cambiar el código).
*   Efecto de borde (F22).
*   HBR de Accra: no hay referencia publicada y no se midió en campo.
*   Mortalidad de huevo (0,08 frente a 0,01) y sus efectos: no se hizo barrido.
*   Corrida de un año de Accra con el estado actual del repositorio: no se repitió; las comparaciones usan la ventana de 150 días.
*   Tiempo de la corrida del AOI completo: no medido aquí (ver el plan de rendimiento).

---

## 13. Reproducibilidad

*   **Binario:** copia de `mal_abm_fast_darwin` en `scratchpad/plans/bin/`, compilada del commit de referencia. Constantes por caso en `scratchpad/abm_ablation/cases/<caso>/model_constants.yaml`, con `MAL_MODEL_CONSTANTS`.
*   **Scripts:** `scratchpad/abm_ablation/` (`build.py`, `run_case.py`, `run_matrix.py`, `make_prepjan.py`, `agg.py`, `controls.sh`).
*   **Resultados:** `scratchpad/plans/abm_runs/<caso>/seed<n>/summary.json` (un resumen por caso y semilla). Los controles de §3.1 y §3.2 son `base_prepjan_w182` y `shoreline_approx_m7`. El caso `base_w182` es la corrida de julio con la etiqueta de enero (ver §2).
*   **Datos:** `accra-coastal-test` (2024). Los archivos de caso `env.nc` de `base_prepjan` se construyeron anteponiendo 182 bandas de enero a junio de 2024; los demás casos usan el archivo original recortado.
*   **Sin cambios en el repositorio.** Esta propuesta no modifica código ni datos de `MalariaSentinel-wt-charcas`.
