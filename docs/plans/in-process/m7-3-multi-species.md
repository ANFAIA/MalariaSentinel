# M7.3 — Multi-Species Support (STUB)

> **Status**: Stub (2026-08-05). Full plan to be drafted when M7.2 (gonotrophic cycle) ships.
>
> **Predecessor**: M7.2 — Gonotrophic cycle (`docs/plans/completed/m7-2-gonotrophic-cycle-plan.md` if present; otherwise `docs/plans/`).
>
> **Scope (preview only)**: 4 Anopheles species (gambiae, coluzzii, arabiensis, funestus) with species-specific HBI, thermal optimum, habitat, exo/endo, and EIP. Detail deferred to M7.3 full plan when M7.2 acceptance criteria are met.

## Goal

Support 4 Anopheles species with species-specific parameters. M1.5 currently only models *An. gambiae s.s.*

## Species parameters (preview)

| Species | HBI | Thermal opt | Habitat | Exo/Endo | EIP |
|---|---|---|---|---|---|
| *An. gambiae* s.s. | 0.95 | 25°C | ephemeral puddles | endophilic | 12d@25°C |
| *An. coluzzii* | 0.90 | 26°C | permanent water | endophilic | 12d@25°C |
| *An. arabiensis* | 0.50 | 27°C | arid pools | exophilic | 11d@25°C |
| *An. funestus* | 0.85 | 25°C | permanent/semi-permanent | endophilic | 13d@25°C |

## Why this exists as a stub now

1. M7.2 (gonotrophic cycle) defines host-seeking + oviposition hooks that M7.3 species logic will read from (HBI per species).
2. Calibration scorers (D-series) need species-tagged outputs to split per-species deltas vs the composite.
3. M7.5 host layer assumes species-specific biting times — the M7.3 species field is required for M7.5 to compile.

## Acceptance criteria (preview)

- All 4 species co-exist in a single simulation.
- Species-specific thermal response curves verified against Mordecai 2013.
- HBI consumed by M7.5 host selection.
- Species-specific biting times and exo/endo behavior.

## Reference

- Issue: ANFAIA/MalariaSentinel#17 (M7.3: Multi-species support)
- KB ref (if present): `inv-m7-3-multi-species` (placeholder; promote when promoted).
- Papers: `papers/anopheles-dynamics/`, `papers/perplexity-investigations/` §1.3.

## Files (target, when promoted)

- `mal-abm-fast/include/mal_abm_fast/species.hpp` (new)
- `mal-abm-fast/include/mal_abm_fast/mosquito_state.hpp` (species field)
- `mal-abm-fast/src/mosquito_submodel.cpp` (species-aware operators)
- `mal-abm-fast/tests/test_species.cpp` (new)

## Salinidad por especie (diferida desde `charcas-individuales.md`)

El plan `charcas-individuales.md` conserva el comportamiento actual de la salinidad con la fila `default_species` (filtro duro de atracción `salinity_hi_tol_ppt` y factor de supervivencia larvaria `salinity_suitability`; la charca toma la salinidad de su celda). El diseño por especie se hace aquí, a partir del estudio del autor (`~/Downloads/Efecto de la salinidad sobre los mosquitos Anopheles_ oviposición y larvas.md`), que habrá que copiar al repositorio como fuente.

**Lo que el estudio permite afirmar**
- **Oviposición:** evitación graduada, no exclusión. *An. coluzzii* (Nwaefuna 2019: ≈60 % de los huevos entre 0 y 11,7 ppt, puesta en todos los niveles incluido agua de mar; Maia 2026: misma dirección, no significativa), *An. aquasalis* y *An. farauti*. Sin ensayos de elección en *arabiensis*, *merus* ni *melas*. Por eso un tope duro de atracción no tiene respaldo: el diseño debe usar un peso decreciente con la salinidad y aceptar que parte de los huevos cae en agua letal.
- **Larvas:** CL50 de *coluzzii* ≈ 6–15 g/L según método y población (Nwaefuna 2019: 17,5 % agua de mar en L3 y 23,4 % en L4; Kengne 2019: 38 %; Maia 2026: 11–15,8 ppt); *gambiae* s.s. ≈ 8–12 g/L (Tene Fossog 2015, con variación entre poblaciones urbanas y rurales); 15,85 g/L de NaCl mata *gambiae* y *coluzzii* en 24 h (White 2013); *arabiensis* 75 % de supervivencia a 17,5 g/L en Nuakchot (Ould Lemrabott 2020, depende del hábitat de origen); *funestus* sin pupas desde el 15 % de agua de mar (Koekemoer 2014, solo resumen); *stephensi* mortalidad total de L1 desde 25 ppt (Jude 2022, solo resumen); *merus* euriahalina.
- **Respuesta en U:** *melas* tiene mejor supervivencia (86,5 % a 10 g/L frente a 71 % en agua dulce y 74 % a 18 g/L) y desarrollo más rápido a 10 g/L (Nourdine 2026, ensayos preliminares); *coluzzii* de Santo Tomé también acelera a 10 ppt. Un multiplicador monótono de la mortalidad no cubre estos casos.
- **Eclosión:** *coluzzii* pasa de 73 % en agua dulce a 0,4 % con 10,5 ppt. Es un efecto separado del de las larvas y hoy no está modelado.
- **Desarrollo:** retraso en *gambiae*, *coluzzii* y *merus* (White 2013, Singh 2022); sentido contrario en poblaciones adaptadas.
- **Composición iónica:** el NaCl puro es más tóxico que el agua de mar; carbonatos y K⁺ más tóxicos; sulfatos mucho menos. La salinidad total es un predictor de primer orden, no más.

**Decisiones abiertas para el plan completo**
1. Forma del peso de atracción por salinidad (curva decreciente por especie) y si la eclosión se modela como una fracción de huevos que no eclosiona.
2. Forma de la mortalidad larvaria (monótona o en U) y su calibración por algoritmo con los puntos publicados, como en `charcas-individuales.md`; tabla por fila del YAML con fuente y nivel (`[M]`, `[P]`, `[A]`, `[EP]`).
3. Qué hacer con los datos que solo se leyeron en resumen (*funestus*, *stephensi*, White 2013) y con las cifras de citas secundarias no verificadas (Lukwa 2017, Mosha y Subra), que no deben usarse.
4. Límite de la entrada: la salinidad viene de una celda SMAP de ≈40 km de superficie marina y solo es fiable en la costa; sin una fuente mejor, el efecto por especie solo se verá en celdas costeras.
5. Los valores actuales del YAML de `salinity_hi_tol_ppt` (30, 20, 15, 15, 38 y 20 para `coluzzii`, `gambiae_ss`, `funestus`, `arabiensis`, `melas` y `stephensi`) están por encima de la salinidad letal publicada para `coluzzii`, `gambiae_ss` y `funestus`; revisarlos aquí.
