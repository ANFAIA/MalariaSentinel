# A malaria transmission-directed model of mosquito life cycle and ecology

**Authors:** Philip A. Eckhoff
**Journal:** Malaria Journal | **Year:** 2011 | **Volume:** 10: 303 | **DOI:** 10.1186/1475-2875-10-303 | **PMID:** 21999664 | **PMCID:** PMC3224385
**Verification:** abstract via PubMed and text of the PMC page read through a summarising fetch (2026-12-04, first 100 000 characters); the PDF could not be downloaded (PMC and publisher blocked automated download).
**File:** papers/anopheles-dynamics/eckhoff-2011-malaria-transmission-directed-mosquito-life-cycle.md

---

## Summary (own words)

Mosquito population model embedded in the EMOD individual-based malaria simulator. The adult female has no named
behavioural phases: a fixed fraction f*dt of each cohort attempts to feed in a time step (1/f = 2-4 days, Table 1 uses 3),
and each attempt falls through a decision tree (host choice, indoor/outdoor, death, survival without feeding).

## Key values (as read)

- Feeding interval 3 days (2-4); anthropophily 0.95 for *gambiae* s.s. and *funestus*; eggs per oviposition 100; adult
  life expectancy 10 days.
- Each female mates once after emergence; sterile-mated females feed but lay no viable eggs.
- Age and sugar feeding are not part of the default model.

## Relevance to MalariaSentinel

Tier **[P]** for the structure (not for values). It is the simplest published precedent of a "propensity" design: a rate
of feeding attempts with no physiological phases. It cannot represent a first cycle with several meals, the dependence
of re-feeding on meal size, or the interruption of the egg batch, which is why it is a lower bound of simplicity and not
the recommended design here.
