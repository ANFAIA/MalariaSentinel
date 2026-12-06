# Calibración de las picaduras no humanas (sustituye al Paso 2c)

**Estado:** borrador EGM **v8 (2026-12-05)**. Sustituye al v7. Cerrado salvo lo marcado [abierta]. **[decidido]** lo tomó el autor; **[cerrado]** lo resolví yo al autorizar el cierre, con la razón escrita; **[supuesto]** asunción del modelo sin dato, para revisión futura; **[abierta]** pendiente.
**Rama de trabajo:** `docs/individualization-remaining-steps` (worktree `MalariaSentinel-wt-individ`).
**Plan madre:** `docs/plans/in-process/individualization-and-movement.md` (§15.0, §15.2, Apéndice A).
**Documento vecino:** `individualization-modelo-conducta-mosquito.md`.

Leyenda de tiers: **[M]** medido en el repo; **[P]** publicado; **[A]** ajuste de ingeniería; **[EP]** estimación o supuesto propio; **[supuesto]** asunción sin dato; **[no verificado]** fuente no abierta.

---

## 1. Objetivo

Reproducir que una fracción de las picaduras de *Anopheles* va a animales, según la especie, y que esa fracción sube donde hay más animales en proporción a las personas. La literatura llama a esto **zooprofilaxis**. Asale 2017 (`papers/anopheles-dynamics/asale-2017-zooprophylaxis-systematic-review.md`) dice que depende de tres condiciones: vector zoófilo y exófilo, separación de hábitat, y refuerzo con insecticida en los animales. Tirados 2011 (`tirados-2011-zooprophylaxis-arabiensis-herders.md`) es el experimento con pastores.

El plan produce la fracción de comidas no humanas. No estima cuántas picaduras evitan los animales ni cómo se traduce en transmisión.

## 2. Decisiones

### Cerradas

1. **[decidido] Una picadura a un animal es una picadura normal.** Las mismas fases y la misma regla de volumen que una humana. Tras la comida, la hembra sigue igual.
2. **[decidido] Una sola clase de animal.** Ganado y otros animales de recuento son la misma clase, `HostType::OTHER` (`config.hpp:139`). **Fauna silvestre (`wildlife_host_proxy`) desconectada**: es un índice de idoneidad de hábitat en [0, 1], no un recuento.
3. **[decidido] Movimiento continuo.** Las celdas solo agregan datos; no hay movimiento por celdas.
4. **[decidido] Salto hacia el animal: 50 m, disco uniforme** (`r = 50·√U₁`, `θ = 2π·U₂`). Es el radio del salto, no el de la búsqueda de personas. [EP] (`olfactory_radius_m` = 50 m). Sensibilidad: 30 m.
5. **[decidido] Búsqueda espacial.** Se usa el índice que ya existe (`HumanCompartmentGrid::nearest_to_segment`, `human_state.hpp`). Hoy las personas no se mueven; con `individualization-paso-2d.md` (fase 2) se mueven por fase y el índice se reconstruye en cada fase: la heurística y el modo oráculo deben consultar **el índice de la fase en curso**, no el de casa (nota 2026-12-06; las dos implementaciones son las únicas planeadas, y el 2d va después de este plan).
6. **[decidido] Calibración en dos pasos.** (i) probabilidad de picar a un animal por especie, sin densidad de animales (`P_animal`); (ii) multiplicador por densidad de animales de la celda.
7. **[decidido] Hembra repleta u otra fase.** No hay regla nueva; se resuelve igual que con personas, cuando se implemente la acumulación de sangre.
8. **[decidido] Radio de la heurística de personas (D-A).** Hiperparámetro de la calibración, rango 50–300 m, con curva de Pareto coste–beneficio.
9. **[decidido] Variables de la heurística como hiperparámetro (viento, densidad animal).** Cada variable entra o no entra; se compara en la misma curva de Pareto.
10. **[decidido] Human in the loop.** El paquete entrega la curva de Pareto completa; el autor escoge el punto.
11. **[decidido] Salida de la heurística: probabilidad `q`, con log-loss (D-D).** No hay umbral.
12. **[decidido] Multiplicador por densidad (D-E): razón animales/personas, lineal con tope, referencia el AOI de calibración** (`r̄ = 0,406`).
13. **[decidido] Animales contados en cabezas: vacas, cabras, ovejas, cerdos y pollos, en un único número por celda.**
14. **[decidido] Ponderación por tipo de animal = 1 (D-E).** Ver S3.
15. **[decidido] Hembra sin personas al alcance (D-F): fórmula cerrada** `P(encuentra animal) = 1 − exp(−λ)`, con `λ = ρ_celda · π · R_a²`, `R_a = 50 m`, y picadura = 1 si encuentra (S1).
16. **[decidido] `P_animal` por especie se calibra en ejecución** contra `h` (E28, sección 8). Es un ajuste, no una validación (ver regla de dos objetivos).
17. **[decidido] Gate de humo para D-F (E-DF)** (sección 8). Sin humanos, con lluvia: hay charcas, hembras pican animales, ponen, y aparecen huevos o larvas.
18. **[cerrado] Dos objetivos distintos, no mezclados.** Objetivo A: `q` debe reproducir la cascada completa (ECE contra el oráculo). Objetivo B: `P_animal` debe reproducir `h` de campo (E28, un ajuste). Validar A no valida B, y comprobar que `P_animal` vale lo que se fijó es A = A y no se hace.
19. **[cerrado] Modo de la heurística como flag de corrida.** `heuristic_mode ∈ {approx, oracle}`, con `approx` por defecto. `oracle` ejecuta la cascada completa y registra la verdad de referencia para calibrar; es caro y solo se usa para calibración. El modo queda registrado en el manifiesto de la corrida. Ver sección 6, punto 2bis.
20. **[cerrado] Números aleatorios.** Para la comparación pareada `approx` frente a `oracle` se usa la **misma semilla** (números aleatorios comunes), para que la diferencia venga de la heurística y no del ruido. Para la partición de prueba se usa un **conjunto de semillas reservado**, distinto del de entrenamiento.

### Supuestos [supuesto]

- **S1. Picadura al animal encontrado = 1 (D-F).** No hay dato de picadura por encuentro sin personas. Impacto alto: en celdas medianas sin personas, `λ ≈ 2,7` y `1 − exp(−λ) ≈ 0,93`. Riesgo principal de D-F: si la densidad animal está sobreestimada, se generan animales que no existen y se sobreestima la capacidad de picar.
- **S2. Distancia de búsqueda de animal = 50 m, disco uniforme (D-F).** No hay datos de distancia para la fauna simulada. Gillies & Wilkes 1972 da alcances de captura en trampa, no de picadura.
- **S3. Ponderación de tipos de animal = 1.** No hay cocientes medidos para cabra, oveja, cerdo ni pollo. Cualquier otro peso sería una hipótesis sin fuente.
- **S4. Pollo dominante.** El pollo es el 83,5 % de las cabezas del AOI (mediana de todas las celdas ≈ 816/km²). Como `λ` depende de la densidad total, el pollo domina la probabilidad de encontrar animal en D-F. Consecuencia de S3 y de contar cabezas.
- **S5. Constantes del ciclo como entrada.** Las duraciones de `model_constants.yaml` (sección `gonotrophic`) no tienen fuente citada en el repo. El gate E-DF no valida la biología.

### Abiertas

- Ninguna de diseño. Quedan verificaciones de datos (sección 11).

## 3. Mecanismo de dos fases [decidido en la forma]

**Fase 1: heurística "¿habrá ronda humana?"** Desde la posición actual de la hembra, `q` es la probabilidad de que, tras los micropasos de búsqueda, la hembra terminaría picando a una persona. Entradas: posiciones de personas dentro de un radio de búsqueda mayor de 50 m (D-A), su distribución y las variables de la sección 6. La ronda humana se sortea con `U < q`.

**Fase 2: solo si hay ronda humana.** Se sortea `P_animal[especie] · m(celda)`:
- Si sale **animal**: salto de 50 m (disco uniforme), comida normal sobre animal, la hembra termina el día.
- Si sale **persona**: comida humana, con la cascada normal.

**Ronda sin personas (D-F).** Si no hay ronda humana, la hembra busca animal en su celda: encuentra animal con probabilidad `1 − exp(−λ)` y lo pica (S1). Si no encuentra, no hay picadura en esa ronda.

```
para cada hembra en HOST_SEEKING, cada día:
    si U >= q(x, y, personas cercanas):                       # fase 1: sin ronda humana
        si U' < 1 − exp(−λ_celda):                             # D-F: encuentra animal (S1: pica)
            comida de animal → salir
        si no: sin picadura esta ronda; salir
    si U < P_animal[especie] · m(celda):                       # fase 2: ronda humana, reparto
        salto de 50 m (disco uniforme) → comida de animal → salir
    si no:
        cascada normal hacia la persona → comida humana → salir
```

En modo `oracle` (decisión 19), la fase 1 se sustituye por la cascada completa: la ronda humana se toma de la cascada, con la misma semilla que en `approx`.

La heurística nunca decide la fracción de animales. Solo decide si hay ronda humana. El reparto animal/humano lo decide `P_animal`.

## 4. Qué pasa con `p_det` y con `h`

- **`p_det` desaparece.** La heurística de la fase 1 lo sustituye.
- **`h` es la meta de campo.** Es la fracción de sangre humana. Con `P_animal` como única probabilidad de reparto por especie, se cumple `h = 1 − P_animal` condicionada a que haya ronda humana. La fase 1 cambia cuántas rondas hay, no la fracción.
- **D-F no cambia `h`.** Las picaduras sin personas no entran en el reparto condicionado a ronda humana. D-F afecta al ciclo gonotrófico.

## 5. Regla de dos objetivos

- **Objetivo A: `q` frente a la cascada completa.** Pregunta: cuando la cascada dice "ronda humana", ¿con qué frecuencia lo dice `q`? La referencia es la cascada del propio modelo. Se mide con ECE y con el agregado de la sección 6. Es lo que el paquete valida.
- **Objetivo B: `P_animal` frente a `h`.** Pregunta: ¿la fracción de comidas humanas coincide con el dato de campo? `P_animal` se ajusta hasta que coincida. Es un ajuste, no una validación: el 0,30 de campo se usa para fijar el parámetro, así que no puede después validarlo.
- **Test de regla de conversión (no es objetivo B).** En las rondas en que el oráculo dice "persona", la fracción que pasa a animal en la fase 2 debe ser `P_animal`. Es un test de integración: comprueba que el código aplica la regla, no que la regla sea realista.

El paquete no valida la cascada contra campo. Eso queda como limitación (L11).

## 6. Paquete de calibración de `q` (fuera del catálogo)

Muchas corridas, no una entrada del catálogo. Vive en un módulo de calibración de `mal-core`. Diseño:

**1. Qué se aprende.** `q(x)` = probabilidad de que la cascada completa, sin animales, termine en aterrizaje sobre una persona, dada la posición inicial `x` de la hembra y la disposición local de personas. Probabilidad, no clase, con log-loss (D-D).

**2. Etiqueta (objetivo blando).** Para cada configuración (posición, disposición de personas, viento, especie) se corre la cascada completa `K` veces con semillas distintas del conjunto de entrenamiento. El objetivo es la fracción de corridas que aterrizan en una persona. `K` se fija en implementación según el error de estimación deseado.

**2bis. Modo oráculo.** Con `heuristic_mode = oracle`, cada ronda de cada hembra se resuelve con la cascada completa, y se registra el resultado. Es la etiqueta de referencia del objetivo A. Con números aleatorios comunes (decisión 20), la misma semilla da la misma ronda en `approx` y en `oracle`.

**3. Entradas (variables como hiperparámetro).** Cada variable es opcional y se prueba con y sin ella:
- **Base:** número de personas dentro de cada radio del conjunto de D-A (50 a 300 m), distancia a la persona más cercana y densidad local en los bins.
- **Candidatas:** viento local en la posición de la hembra (`wind_field_`), y densidad de animales de la celda (número único, S3). Cada candidata entra o no entra.
- **Excluidas:** la cascada en sí. La heurística existe para no pagarla.

**3bis. Human in the loop.** El paquete entrega el conjunto completo de resultados (cada combinación de radio y variables, con coste y log-loss) como curva de Pareto. El autor escoge el punto.

**4. Diseño de muestreo.** Hipercubo latino sobre: densidad de personas (escala logarítmica, 0 a unos 25 000 por km², el máximo del AOI de prueba), agrupación espacial, posición de la hembra respecto a esa disposición, y viento (campo del AOI o un conjunto fijo de casos). Una especie por fila de `species`. Semillas fijas y registradas.

**5. Particiones.** Validación por grupos: se separan por disposición (AOI y densidad), no por muestra. Conjunto de prueba reservado: una disposición de Accra que no entra en el entrenamiento, con **semillas reservadas** (decisión 20).

**6. Modelo candidato.** Candidatos de D-B sobre las mismas particiones. Criterio: el modelo más simple cuyo log-loss esté dentro de la tolerancia del mejor.

**7. Barrido y curva de Pareto.** Rejilla de radios de D-A × combinaciones de variables de la sección 3. Para cada punto: (a) log-loss en la partición de prueba (beneficio); (b) coste por consulta: el del radio (tabla de D-A) más el de cada variable extra. El autor escoge el punto (3bis).

**8. Criterios de aceptación del paquete.** Fijados por cierre [cerrado, con la razón]. Son decisiones de diseño, no datos de la literatura:
- **(a) Calibración: ECE ≤ 0,02** en la partición de prueba, frente al oráculo. Razón: un ECE de 0,02 significa que, de media, `q` se equivoca en dos puntos de probabilidad.
- **(b) Agregado: ±5 %** de picaduras humanas por hembra y día frente al modelo completo. Si la desviación entre semillas del modelo completo es mayor que el 5 %, el margen pasa a ser el doble de esa desviación. La desviación se mide en un piloto sin la heurística, antes de correr el paquete. Razón: el margen no puede quedar por debajo del ruido.
- **(c) Tolerancia de log-loss: 1 %** respecto al mejor radio. Un radio más grande solo se justifica si mejora al menos ese 1 %.
- **Lo que no validan:** la cascada frente a campo (L11).

**9. Limitaciones del paquete.** La etiqueta es el modelo completo, no mosquitos reales: la heurística hereda cualquier error de la cascada (L11).

**10. Versionado.** El modelo entrenado y el informe se guardan con la versión de la cascada, de los parámetros de especie y del `heuristic_mode`. Si cambian, el paquete se vuelve a correr.

## 7. Decisiones de detalle

**D-A. Radio de la heurística de personas. [decidido: hiperparámetro, 50–300 m]** Coste medido en la consulta espacial (`human_state.cpp:235–250`): bins de 25 m (`co2_activation_radius_m / 4`, `engine.cpp:139`). La consulta recorre la caja de lado `2r + 25 m`. El coste crece con el cuadrado del radio.

Coste con la densidad de personas del AOI de prueba (`data/accra-coastal-test/accra-coastal-test_host_static.nc`, variable `human`: mediana 537, media de celdas pobladas 2 339, p90 5 504 personas/km²):

| Radio (m) | Bins por consulta | Coste relativo a 50 m | Personas escaneadas (mediana / media / p90) |
|---|---|---|---|
| 50 | 25 | 1,0× | 8 / 37 / 86 |
| 70 | 44 | 1,7× | 15 / 64 / 150 |
| 100 | 81 | 3,2× | 27 / 118 / 279 |
| 150 | 169 | 6,8× | 57 / 247 / 581 |
| 200 | 289 | 11,6× | 97 / 422 / 994 |
| 250 | 441 | 17,6× | 148 / 645 / 1 517 |
| 300 | 625 | 25,0× | 210 / 914 / 2 150 |

**Alcance documentado** (`~/Downloads/PapersMalaria/Busquedas/alcance_sensorial_anopheles.md`, fuera del repo): atracción de olor humano + CO₂ hasta 70 m en semicampo; CO₂ solo hasta 50 m; activación por CO₂ hasta 100 m (Lorenz 2013). Por tanto 200 y 300 m superan cualquier alcance medido: el paquete debe mostrar si el beneficio se satura.

**D-B. Forma de la heurística de personas. [cerrado]** Candidatos: (a) tabla de búsqueda, línea base; (b) regresión logística en C++, por defecto; (c) árbol pequeño. Red neuronal descartada: no hay datos que justifiquen su coste de implementación, y el paquete ya compara candidatos con el criterio de la sección 6, punto 6.
- LiteRT/TensorFlow Lite no documenta delegado GPU para macOS ni CUDA (solo Android/iOS, y Core ML para iPhone/iPad). Se descarta como motor.
- El código ya usa OpenMP en el bucle de vuelo (`mosquito_submodel.cpp:869`, `schedule(dynamic, 64)`). La heurística entra en ese bucle sin hilos nuevos.
- La consulta espacial (`nearest_to_segment`) es el coste dominante; se mide en implementación.

**D-D. Coste de los errores. [decidido]** `q` es probabilidad, la fase 1 sortea con `U < q`, y la calibración minimiza log-loss. No hay umbral.

**D-E. Multiplicador y animales incluidos. [decidido]**
- **Razón por celda:** `r_c = animales_c / personas_c`. Referencia `r̄ = 0,406` (AOI de calibración, celdas pobladas; recalculado sin `wildlife_host_proxy`, sin cambio: 2 974 867 cabezas, 5 640 266 personas, 2 411 celdas pobladas).
- **Forma:** `m_c = r_c / r̄`, `P_c = min(1, P_animal · m_c)`. Lineal con tope, decisión del autor.
- **Celda sin personas:** `r_c` no está definido. El multiplicador solo se usa en fase 2 (con ronda humana), así que no aplica. D-F usa solo la densidad de la celda.
- **Unidad:** animales por km².
- **Animales incluidos:** vacas, cabras, ovejas, cerdos y pollos, en un único número por celda, con `w_k = 1` (S3).
- **Wildlife excluida:** `wildlife_host_proxy` es un índice (mediana 0,35), no un recuento. Sumarla inventaría animales. Su peso en el total es del 0,03 %.
- **Evidencia para los pesos (subagente, 2026-12-05):** cocientes humano:ternera para *An. arabiensis* (≈ 1,0, Meza 2019), *An. funestus* s.s. (≈ 3,1, Meza) y *An. gambiae* s.s. (≈ 48, Killeen 2001, modelo). Son cocientes de trampa, no de picadura, sin corregir por trampa ni CO₂. No hay ninguno para cabra, oveja, cerdo ni pollo.

**D-F. Hembra sin personas al alcance. [decidido: fórmula cerrada, S1 y S2]**
- **Fórmula:** `P(encuentra animal) = 1 − exp(−λ)`, `λ = ρ_celda · π · R_a²`, `ρ_celda` en animales/m² (animales/km² ÷ 10⁶), `R_a = 50 m`.
- **Búsqueda en la celda de la hembra.** Si encuentra animal, lo pica (S1).
- **Descartado:** núcleo de distancia `w(d)`, validación con el criterio de 1,5 veces de Gillies & Wilkes, calibración de forma. No hay datos de distancia para la fauna simulada (S2).
- **Verificación:** gate E-DF (sección 8).

*Antecedente de datos (no son objetivos de calibración):*
- **Gillies & Wilkes 1972** (DOI 10.1017/S0007485300047295; PDF fuera del repo; revisar licencia antes de compartir). Campo, Gambia, 1970; 36 trampas *ramp* a 7,5–60 m; 66 noches; hembras no alimentadas. **"Distancia de atracción" = distancia hasta la que la captura cerca del cebo supera 1,5 veces la captura media de las trampas de 15 a 60 m.** Mide captura en trampa de vuelo, no picadura. Tabla I, página 394: *A. ziemanni* con ternera 21,81 a 7,5 m; fila *Anopheles* spp. con ternera 5,79 a 7,5 m (ambas correctas; la segunda agrupa especies sin desglose, no se usa como peso). Dos terneros: *A. ziemanni* 22,5–30 m; CO₂ solo 15–22,5 m; un ternero, *A. melas* 14–18 m (cita de 1969 y 1970).
- **Kemibala 2020** (DOI 10.1186/s12936-020-3136-9). Semicampo, *An. gambiae* s.s. Elección con pares: cabra sin tratar frente a persona, 23,4 % frente a 76,6 %; cabra tratada frente a sin tratar, 70,2 % frente a 29,8 %. La discrepancia del propio artículo (55 % en el texto, 52,7 % en el resumen) no se usa como dato.
- **Busula 2015** (DOI 10.1186/s12936-015-0635-1). *An. arabiensis* responde a olor de vaca y de pollo, menos que al humano. En campo, su sangre era 87 % de vaca, pero refleja disponibilidad, no preferencia.
- **Búsqueda ampliada (2026-12-04 y 05):** no hay ningún estudio que mida captura o picadura de *Anopheles* en función de la distancia a un animal vivo cuando no hay personas. Katusi 2023 (ternero frente a persona; texto completo); Abong'o 2018 (resumen; confundido por CO₂); Chan 2022 (texto completo; más ganado se asocia con menos mosquitos totales; ver L7); Minakawa 2002 (resumen); Meza 2019, Killeen 2001, Tirados 2011, Mlacha 2020, Ndiath 2008 (cocientes de trampa o comidas; algunos sin texto completo); Mahande 2007 (no citar sin texto completo); Gilbert 2018 (no se usa).

## 8. Escenarios de prueba (pre-registrados, no implementados)

- **E28 (ajuste de `P_animal`, objetivo B):** fracción de comidas no humanas por especie frente a `h`. Calibra `P_animal`; no valida. `gate`: cada fila dentro del rango de campo del test. `report`: diferencia con la corrida actual.
- **Paquete de calibración de `q` (objetivo A):** sección 6. Criterios de aceptación: sección 6, punto 8. Modo oráculo con números aleatorios comunes.
- **Test de regla de conversión:** en las rondas en que el oráculo dice persona, la fracción que pasa a animal debe ser `P_animal` (sección 5).
- **Sensibilidad del salto:** 30 m frente a 50 m.
- **E-DF, gate de humo del ciclo con animales (sin humanos).**
  - **Entrada:** una celda sin personas, con animales de `host_static.nc`, con lluvia (las charcas se generan a partir de la lluvia en `pool_cohort_bank` y `coordinator.update_habitat_day`), y **N hembras** [propuesta: 100] con semilla fija.
  - **Qué se hace:** las hembras buscan, pican animales (D-F), ponen y sus huevos maduran y nacen larvas.
  - **Gate:** al final de la corrida, `huevos > 0` y `larvas > 0`. Es binario: basta con que aparezcan.
  - **Qué no comprueba:** ni intervalos, ni número de puestas, ni que la biología sea realista. Solo que el ciclo se ejecuta de punta a punta. Esto es S5.

## 8 bis. Limitaciones explícitas

Cada limitación debe aparecer en el código (comentario en la rama de animal de `mosquito_submodel.cpp` o en el config) y en la documentación del ABM al implementar. Si una limitación no está en el código, la implementación no está terminada.

- **L1. Picadura al animal encontrado = 1 (S1).** Sobreestima la picadura sin personas si la densidad es alta. En código: comentario `ASSUMPTION S1` junto a la fórmula de D-F.
- **L2. Animales sin posición individual.** La búsqueda de animal es por celda: no hay distancia real ni viento. En código y en la documentación del ABM.
- **L3. Densidad animal estática.** `host_static.nc` no cambia en el tiempo; no hay respuesta de la población animal. En la documentación del ABM.
- **L4. Ponderación 1 (S3) y pollo dominante (S4).** En config: constante con comentario. Test que fija `w_k = 1`.
- **L5. Datos de atracción solo de trampa.** Gillies & Wilkes, Killeen 2001 y Meza 2019 miden captura, no picadura. No se usan para calibrar. En la documentación de calibración.
- **L6. Constantes del ciclo sin fuente citada (S5).** El gate E-DF no valida la biología. En la documentación del escenario.
- **L7. Sin retroalimentación del ganado sobre la población.** Chan 2022 encuentra más ganado con menos mosquitos totales; el modelo no lo representa. En la documentación del ABM.
- **L8. Fauna silvestre fuera del modelo.** `wildlife_host_proxy` es un índice, no un recuento. La sección `wildlife` del config no se consume.
- **L9. Licencia de fuentes.** El PDF de Gillies & Wilkes queda fuera del repo.
- **L10. Una especie por ejecución.** Las fracciones por especie no se mezclan en una corrida.
- **L11. La heurística hereda los errores de la cascada, y no hay validación contra campo.** En la documentación del paquete de calibración.
- **L12. Modo oráculo caro.** Solo para calibración, nunca para escenarios de tamaño de campo. Registrado en el manifiesto.

## 9. Archivos que tocaría (cuando se implemente)

- `mal-core/src/mal_core/abm/src/mosquito_submodel.cpp`: se quita la tirada de clase al inicio del día (~735–741) y la rama `f.animal` (~776–807), que hoy come del ganado de la celda con `CATTLE/GOAT/SHEEP`. Se añaden: fase 1 (o cascada en modo oráculo), rama sin personas de D-F, y la tirada de fase 2 con el salto de 50 m.
- `mal-core/src/mal_core/abm/include/mal_abm_fast/config.hpp`: campo `heuristic_mode` (approx por defecto) y las constantes de D-F.
- `mal-core/src/mal_core/abm/include/mal_abm_fast/`: el modelo de `q` (tabla, regresión o árbol, según D-B) y el módulo de calibración en `mal-core/src/`, fuera del catálogo.
- `mal-core/config/model_constants.yaml`: `P_animal` por fila; sin `p_det`. La sección `wildlife` queda sin consumir. Por confirmar si cambian claves.
- Manifiesto de corrida: registra `heuristic_mode`, la versión de la cascada y las semillas.

## 10. Cambios en el plan madre (a aplicar por el autor)

- §15.0 y §15.2: la fila 2c sustituye a "Ganado individual" por "Calibración de las picaduras no humanas".
- Apéndice A: sin cambios de contrato hasta cerrar D-B; D-B queda cerrado en este plan, así que el cambio de contrato depende del autor.

## 11. Verificaciones de datos pendientes (fuera de este plan)

1. Valores de campo por especie en Ghana: `gambiae_ss` con 26 mosquitos en una zona; `funestus` solo reposo; `arabiensis` sin Ghana.
2. "Interior" de Abdulai y Hamid-Adiamoh es reposo, no picadura.
3. El ABM corre una especie por ejecución (`default_species`); la mezcla depende de `m7-3-multi-species.md`.
4. **Gillies & Wilkes 1970** (cebo único, *Bull. Entomol. Res.* 60:225–235): sin texto completo, DOI no confirmado. No bloquea el plan.
5. **Fuentes sin texto completo:** Tirados 2011, Mlacha 2020, Ndiath 2008, Takken & Verhulst 2013, Fontenille 1997, Noutcha 2009, Asale 2017. No se usan como objetivo.

## 12. Tiers usados

[M] corrida de referencia de Accra; `host_static.nc` de `data/`; charcas y lluvia del modelo (`pool_cohort_bank`, `coordinator`). [P] Orsborne 2018 y 2019; Ashine 2024; Tirados 2011; Mlacha 2020; Asale 2017 (resumen); Sherrard-Smith 2019; Abdulai 2026; Hamid-Adiamoh 2020; Osae 2015; Debrah 2021; Lorenz 2013; Spitzen 2013; Cummins 2012 (solo para el modelo); texto completo de Gillies & Wilkes 1972, Kemibala 2020, Busula 2015, Katusi 2023 y Chan 2022. [EP] el radio de la heurística, el salto de 50 m, `P_animal`, el multiplicador y su tope, `R_a = 50 m`, criterios de aceptación (sección 6, punto 8), N de hembras del gate. [supuesto] S1–S5. [cerrado] decisiones 18–20. [no verificado] las fuentes de la sección 11.
