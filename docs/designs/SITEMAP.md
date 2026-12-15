# Design Sitemap

Registry of design documents in this directory. Updated by the EGM
brainstorm and draft skills.

**A design in this directory is temporary.** The EGM flow is: brainstorm →
RFC brief here → drafted plan → implementation. The brief is consumed by the
drafting step and deleted; the plan is the durable artefact, and it lives in
`docs/plans/in-process/<feature>.md` until it is executed, then moves to
`docs/plans/completed/<feature>.md`. A brief that has already been drafted has
no reason to stay in this directory — keeping it produces two documents stating
the same thing with different wording, which is how drift starts.

| Document | Date | Author | Status | Components | Description |
| --- | --- | --- | --- | --- | --- |
| _(none)_ | | | | | |

## Drafted plans (their briefs are gone)

| Plan | Date | Author | Brief deleted | Description |
| --- | --- | --- | --- | --- |
| [Charcas individuales, humedad como duración y competencia calibrada](../plans/completed/charcas-individuales.md) | 2026-11-29 | david-fm | sí (borrador intermedio borrado) | Sustituye el modelo de agua por celda por charcas individuales con posición, área y un umbral de humedad derivado del área (correlación `ρ_c` con un residuo `ε_j`); `z` solo de lluvia (CHIRPS v3.0), sin humedad del suelo ni nivel freático; oferta de charcas por fracción medida de Dynamic World (`N_0` de Minakawa 2005); elección estocástica con radio de percepción ≤70 m y vuelo comprometido; cohortes por charca y día de llegada; competencia Beverton-Holt de toda la fase por lote (Muriu 2013); pérdida por lluvia ajustada por algoritmo a Paaijmans 2007. Sustituye a `criaderos-subcelda-10m.md` y a los pasos 7, 9 y 11 y la §9 de individualization-and-movement. |
| [Criaderos a 10 m (subcelda)](../plans/completed/criaderos-subcelda-10m.md) (sustituido por `charcas-individuales.md`) | 2026-11-21 | david-fm | sí (`concepts_brief.md` y `design_draft.md` borrados de la raíz; quedan en el historial de git) | Sustituye la celda de 1 km por la subcelda de 10 m. Pozas con cuenta de agua propia, rebose por evento, competencia Beverton-Holt por poza, búsqueda de la hembra con rejilla de 60 m, ingest que deja NetCDF y el ABM que genera las pozas al arrancar. Sustituye los pasos 7, 8, 9 y 11 de individualization-and-movement. |
| [Individualization and Movement](../plans/in-process/individualization-and-movement.md) | 2026-11-17 | david-fm | git (brief borrado) | Pasos 7, 9 y 11 y §9 sustituidos por `charcas-individuales.md`. Individualiza las personas (agentes con posición propia en vez de densidad por celda) y rediseña el movimiento de los mosquitos (ley por tramos de distancia con radios y velocidades medidos, micro-integrador de dos bandas en vez de ticks de 1 s), añade la capa macho con sitio de enjambre asignado, el registro acuático por celda con la posición de la madre, un arnés de escenarios sintéticos sobre manifiesto y un ledger de eventos. |
| [Per-Stage Conceptual Documentation](../plans/completed/per-stage-conceptual-documentation.md) | 2026-11-16 | david-fm | git `75dc50c` | Replaces the nine per-domain contract specifications with six per-stage conceptual LaTeX documents (`download`, `ingest`, `abm`, `scoring`, `training`, `prediction`), one shared "how to write a conceptual document" note, a generated technical reference for Python and C++, and a warnings-only coherence review on pull requests. The ODD 2010 description of the ABM becomes the base of `docs/concepts/abm/`. |
