# Paso 6 — Estación seca (estivación): diferido, no se ejecuta

**Estado: diferido. Este paso no se ejecuta y no tiene fecha.** Este documento conserva solo la parte conceptual para retomarla si hace falta. No describe cómo implementarlo; la única excepción es el apéndice final, una lista de advertencias.

**Contexto mínimo.** Es uno de los pasos del plan madre `docs/plans/in-process/individualization-and-movement.md` (individualización de los agentes del ABM). *E12* es el escenario de prueba de este paso en `mal-core/src/mal_core/abm/tests/scenarios/catalog.yaml`. *Paso 3* (`individualization-paso-3.md`, mismo directorio) reforma el ciclo gonotrófico de la hembra y añade el valor vacío `ARRESTED` al enum `GonotrophicState` (`gonotrophic_cycle.hpp`). *El autor* es el responsable del proyecto. Disociación gonotrófica: la hembra se alimenta pero sus ovarios no maduran; estadio 2 de Christophers: estadio ovárico intermedio de esa escala.

**Nota de 2026-12-22.** E12 (y E17, del mismo plan madre) están retirados del catálogo por decisión del autor: sus ids no se reutilizan y sus JSON y tests se han eliminado. Las menciones de E12 en este documento describen el diseño de entonces y son históricas.

**Origen de la decisión.** El autor (2026-12-03) retira el paso de las mejoras actuales: «es algo tremendamente específico que depende demasiado de especies y que es añadir demasiada especificidad». Se deja como versión reducida, sin detalles de implementación.

**Leyenda de tiers:** **[M]** medido en el repositorio; **[P]** publicado, con resumen en `papers/anopheles-dynamics/`; **[A]** ajustado a un dato; **[EP]** estimación propia, sin respaldo directo.

---

## Qué es y por qué importa

En el Sahel la estación seca dura varios meses sin charcas. Varias hipótesis sostienen que algunas hembras de *Anopheles gambiae* s.l. sobreviven a la seca en el estado adulto, con el desarrollo de los huevos detenido (estivación, o arresto gonotrófico), y reanudan la reproducción con las primeras lluvias. Si es así, esas hembras son el puente que reinicia la población y, con ella, la transmisión al empezar la estación húmeda, sin necesidad de recolonización desde otras zonas.

Un modelo sin este mecanismo trata la seca como una caída de población sin recuperación local: las hembras mueren a la tasa diaria normal y la población solo vuelve por inmigración o por charcas permanentes. Para una región como Ghana, donde la seca del norte es marcada, esto subestima la persistencia local. Cuánto la subestima no está medido en este repositorio.

## Evidencia (resúmenes en `papers/anopheles-dynamics/`)

| Fuente | Qué aporta | Tier | Límite |
|---|---|---|---|
| Lehmann et al. 2010 (*AJTMH* 83:601; DOI 10.4269/ajtmh.2010.09-0779) | Una hembra marcada de *An. gambiae* s.s. recapturada a 212 días, tras la seca. | [P] | Es un individuo recapturado, no una fracción de supervivencia. |
| Yaro et al. 2012 (*J Insect Physiol* 58:1050; DOI 10.1016/j.jinsphys.2012.04.002) | En la forma M del Sahel (Mali) la respuesta de oviposición baja de 70 % a 20 % en la seca; entre las hembras que no ponen, 35–50 % muestran disociación gonotrófica y el resto tiene huevos maduros que no pone. | [P] | Población de Mali; no se extrapola a Ghana. |
| Dao et al. 2014 (*Nature* 516:387; DOI 10.1038/nature13987) | Cinco años de muestreo en Thierola (Mali): *coluzzii* persiste en la seca en el lugar; *gambiae* s.s. y *arabiensis* reaparecen con un retraso de dos meses, compatible con migración de larga distancia. | [P] | Un pueblo de Mali; sin cifras de supervivencia en arresto. |
| Mamai et al. 2026 (*Parasite* 33:9; DOI 10.1051/parasite/2026010; PMID 41738614) | En Burkina Faso, 19,23–68,64 % de las hembras alimentadas no pasan del estadio 2 de Christophers a los 14 días (disociación). *coluzzii* aumenta en la entrada de la seca; *gambiae* y *arabiensis* no varían significativamente. | [P] | Cifra de todas las localidades y temporadas. Solo hay resumen; el texto completo no se leyó. |
| Supervivencia diaria 0,986 en arresto (≈ 5 % a 212 días) | Valor ya presente en `model_constants.yaml` por especie. | **[EP]** | Sale de suponer que el 5 % sobrevive 212 días; Lehmann 2010 no da esa fracción. El comentario del YAML la marca [P] y debería decir [EP]. |

Las fuentes no coinciden en qué especies estivan: Yaro y Lehmann describen *gambiae* (sin separar siempre *coluzzii* de *gambiae* s.s.); Mamai y Dao dicen que solo *coluzzii* estiva. Mamai y Yaro tampoco miden lo mismo (huevos que no maduran frente a huevos maduros que no se ponen).

## Qué deja de resolverse al diferirlo

- **Persistencia en la seca.** Ninguna hembra espera la lluvia con huevos retenidos: con la supervivencia diaria normal y su techo actual (apéndice, 1), ninguna llega a 212 días.
- **E12.** Su mecanismo no existe. Propuesta para el plan madre: marcarlo como diferido en el catálogo y retirarlo como criterio de cierre del Paso 6.
- **Claves y estado huérfanos.** Las claves por especie de supervivencia en arresto y de soporte de estivación existen en la configuración, pero el motor no las lee; el valor `ARRESTED` que añade el Paso 3 queda sin ruta de entrada. Se documentan como sin efecto; no se retiran en este paso.
- **Otros pasos.** Sin dependencias duras: los Pasos 2c, 2d, 7 y 8 no se ven afectados.

## Preguntas conceptuales abiertas

1. ¿Qué especies estivan en la región objetivo? Las fuentes se contradicen y ninguna cubre Ghana.
2. ¿Qué fracción de las hembras arrestadas sobrevive la seca completa, y con qué ley? El 5 % a 212 días es una suposición.
3. ¿Dónde se detiene el ciclo (antes de madurar los huevos, o con huevos maduros que no se ponen), qué lo dispara y si la hembra arrestada busca hospedador? No hay medida directa.
4. ¿Cuánto pesa la estivación frente a la migración y a las charcas permanentes en la reaparición de la población? Decide si el mecanismo vale su coste.

## Condición para retomarlo

Se retoma solo si el autor lo decide y se cumplen **las dos** condiciones:

- Una simulación de la seca en una región objetivo (con las charcas permanentes y la migración eólica ya disponibles en el modelo, que son las alternativas a la estivación) no reconstituye la población al empezar las lluvias, frente a lo observado por la vigilancia entomológica de esa región. El umbral de «no reconstituye» lo fija el autor en ese momento.
- Existe una fuente para esa región que fija qué especies estivan y con qué fracción, de modo que el mecanismo no dependa de suposiciones [EP].

Mientras tanto, la limitación (posible subestimación de la abundancia al inicio de las lluvias en zonas de seca marcada) se declara en `docs/concepts/abm/`. El sentido del sesgo es una inferencia [EP], no una medida.

---

## Apéndice. Advertencias para un futuro implementador

Hallazgos de una revisión previa (borrador 1, ya sustituido) que no están reflejados en el código. Es la única parte del documento que mira a la implementación.

1. **El techo de supervivencia diaria impide el arresto largo.** `adult_mortality()` (`mal-core/src/mal_core/abm/src/mosquito_submodel.cpp`) recorta la supervivencia diaria de todos los adultos a `[adults.mort_floor, adults.mort_cap]` = [0,60; 0,93] (`mal-core/config/model_constants.yaml`; en C++ `ADULT_MORT_CAP()`). Con 0,93 la supervivencia a 212 días es ≈ 2·10⁻⁷, no 0,05. Las claves `mort_*` son supervivencia, no mortalidad, y una prueba sobre una función pura no ve el recorte.
2. **E12 con la métrica del catálogo no mediría biología.** Si el escenario fija la probabilidad de arresto y mide la fracción de arrestos, mide la entrada, salvo ruido de muestreo. La métrica debe depender del mecanismo.
3. **La cifra 34,85 % de E12 no está en el resumen de Mamai del repositorio** (que da 19,23–68,64 %): verificar contra el texto completo antes de usarla. El estadio 2 de Christophers tampoco corresponde a ninguna clase de `ovarian_stage` sin definirlo.
4. **El orden dentro del día importa.** Si el abandono del lote de huevos (a los 7 días sin charca) ocurre antes del sorteo de arresto, el arresto casi nunca ocurre.
5. **Valores ya presentes que contradicen a Mamai y Dao.** `aestivation_supported` vale `true` en *gambiae_ss* y *arabiensis*, y el comentario de `arrested_daily_survival` dice [P] cuando su derivación es [EP]. Cambiarlos altera el golden de configuración.
