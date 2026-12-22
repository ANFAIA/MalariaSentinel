# abm — question set

This file is the question set for the conceptual document of the **abm
stage** of the MalariaSentinel pipeline (the stage that runs the C++ agent
based model of the vector and of malaria transmission on the AOI grid). The
other stages keep their question set beside their document in this shape
(`questions.md`); for `abm` the reference document, the ODD
(`docs/concepts/abm/odd-2010-malariasentinel.tex`), follows the official
`docs/concepts/abm/odd-2010-template.tex`, which is the structural question
set of the seven ODD elements. This file is the complement: the questions the
template does not ask and that the engine's change to **individual breeding
pools** (plan `docs/plans/completed/charcas-individuales.md`) makes
necessary — what the unit of water supply is, how a pool gets its water, how
larvae compete, how a female chooses, and what the model deliberately does
not contain.

It was compiled by reading the implementation under
`mal-core/src/mal_core/abm/` (`include/mal_abm_fast/` and `src/`, in
particular `pool_interfaces.hpp`, `pool_registry.hpp`, `pool_world.hpp`,
`pool_cohort_bank.hpp`, `pool_aquatic.hpp`, `pool_oviposition.hpp`,
`exploration.hpp`, `habitat_availability.hpp`, `config.hpp`), the constants
file `mal-core/config/model_constants.yaml` and its validator
`mal-core/src/mal_core/config_validation.py`, the pool mirror in
`mal-core/src/mal_core/habitat/`, and the plan above (Technical Plan, TP,
and Detailed Implementation Plan, DIP). The stance the document must answer
is the one in `docs/concepts/README.md` (S1–S10); contract names and
versions come from `docs/concepts/contracts.yaml` and
`model_constants.yaml`, never from prose.

**Current versus planned.** The engine executes the pool design only when
`pools.enabled` is true, which is the case from the cutover wave of the
plan. Until then the document must say, for each statement about pools, that
it is the design and not yet the default path. Questions marked
**(cutover)** have an answer that changes at that wave; the others hold from
the first wave on.

---

## (a) Question set

### Purpose and boundary

**1. What question does the abm stage exist to answer, and what would count
as it having answered it? What is explicitly *not* its job?**

- Citation: `docs/concepts/abm/odd-2010-malariasentinel.tex` (Element 1,
  Purpose); `mal-core/src/mal_core/abm/README.md`.
- Answer: it answers "given a daily rainfall and temperature series on the
  AOI grid, a static land-cover description and the people, what is the
  adult-vector abundance and the transmission it produces, day by day?". It
  is the ground-truth generator for the surrogate and the engine of the
  calibration and scoring pipeline, not an operational forecast. Not in
  scope: vector control, drugs, genetics, human demography, hydrology with
  a water balance (the pool design has none), sub-daily flight.

**2. What does the stage take in, and what does it hand to the next stages?**

- Citation: `mal-core/src/mal_core/abm/runner.py` (manifest-driven run),
  `mal-core/src/mal_core/abm/wrapper.py` (engine launch through the Handle, in process),
  `docs/concepts/generated/contracts.tex`.
- Answer: in: the daily environment NetCDF, the host grid, the optional wind
  field, and — **(cutover)** — the 100 m class-count artefact from which the
  pools are generated, in place of the habitat GeoPackage. Out: the state COG
  and its sidecar, the daily aquatic and transmission logs. Versions come
  from the generated contract table.

### The unit of water supply: the pool

**3. What is a pool, and why is the pool and not the cell the unit of water
supply?**

- Citation: `include/mal_abm_fast/pool_interfaces.hpp` (`Pool`, `PoolType`,
  `IPoolWorld`); TP §0, §3.
- Answer: a pool is an individual water body with an id, a local-metre
  position, an area, a threshold `ξ` in `[0,1)`, a type (open, crop, urban,
  surface, wetland) and its grid cell. The field data (pool sizes, pool
  durations, a female's choice) are about pools, and a per-cell potential
  hides all three. The document must say what the cell still is: an index
  for forcing (rain, temperature, salinity) and for output.

**4. How is the pool registry generated, and what makes it reproducible?**

- Citation: `include/mal_abm_fast/pool_registry.hpp`,
  `include/mal_abm_fast/prng.hpp` (`mix64`), TP §3, DIP §2.
- Answer: per 100 m block of a fixed geographic lattice
  (`pools.block_degrees`) and per type, a Poisson number of random pools
  with mean `pools.n0_per_km2` times the block's area and class fraction;
  one permanent pool per block of water or wetland above
  `pools.water_block_min_fraction` that has a shore: its area is the estimated
  shore length times `pools.shoreline_width_m`. The seed of a pool is `mix64` of the run
  seed, the block index, the type and the pool index, so the registry does
  not depend on the AOI bounding box or on the thread count. Four uniform
  numbers per pool give the position, the area percentile and the residual.

**5. How does a pool get its area and its threshold, and what is the
residual `ε`?**

- Citation: TP §3 (`Area`, `Threshold`), `mal-core/config/model_constants.yaml`
  (`pools.*`).
- Answer: a truncated lognormal area (`pools.area_ln_mu`,
  `pools.area_ln_sigma`, `pools.area_min_m2`, `pools.area_max_m2`), and a
  threshold that is the normal-score mix of the area percentile and an
  independent residual `ε` with weight set by `pools.area_xi_correlation`.
  `ε` is not a physical quantity and not a depth: it stands for everything
  that makes two pools of the same size last differently and that the model
  does not measure. The mix keeps `ξ` uniform on `(0,1)`.

**6. What does "moisture" mean in the model?**

- Citation: `include/mal_abm_fast/habitat_availability.hpp` (the `z`
  recursion), TP §2.
- Answer: only `z`: an index in `[0,1]` of how much recent rain the cell
  has had (`pluvial.rain_scale_mm`, `pluvial.dry_memory_days`). It is not
  soil moisture, air humidity or the water table. The document's habitat
  section must say so in its first sentence.

**7. When does a pool hold water, and what is kept as state?**

- Citation: `include/mal_abm_fast/pool_world.hpp` (`is_wet`,
  `dry_streak_days`), TP §1, §3.
- Answer: a pool holds water on a day when `z` of its cell is at least its
  `ξ`; a pool with `ξ = 0` is permanent. The consecutive dry days of every
  pool are state; the positions never change, so the spatial index is built
  once and a query filters by the water state of the day.

**8. Why is there no soil moisture and no water table? (design decision)**

- Citation: TP §12; `mal-core/src/mal_core/abm/src/config.cc` (the
  forbidden keys); `mal-core/src/mal_core/abm/tests/test_config.cpp`.
- Answer: six reasons, which the document states in full: no causal relation
  to apply; the water-table evidence is context-bound and the project has no
  depth data for Ghana; it is not identifiable (several parameters for one
  calibration target); its constants do not transfer; it does not solve the
  problem (soil moisture raises `z`, and the target asks for a smaller wet
  fraction); it costs a new coarse dataset, a loader and a channel. The
  document also states when the decision is reopened.

### Aquatic phase

**9. How do larvae compete, and where does the density come from?**

- Citation: `include/mal_abm_fast/pool_cohort_bank.hpp`
  (`add_lot`, `resolve_arrivals`, `larvae_alive`), TP §5, `larva.*` keys.
- Answer: once per batch of eggs, at arrival, the survival to pupa is a
  Beverton–Holt function `p = s0·K/(K+N)` with `K = κ·A` (the capacity is
  proportional to the pool's area) and `N` the number of larvae in the pool
  that day, counting the day's other batches. All batches of a day in a pool
  share `N` and `p`; a batch does not see later ones (declared limitation).

**10. How is the survival of the phase spread over the days of development?**

- Citation: TP §5 (daily application), `pool_cohort_bank.hpp`.
- Answer: as `n(φ) = n0·p^φ` with `φ` the progress through the four larval
  instars, so the cumulative survival is `p` whatever the temperature and the
  duration; the day's survival is `p^Δφ`.

**11. How do larvae die when it rains, and what replaced the threshold?**

- Citation: `include/mal_abm_fast/pool_aquatic.hpp` (`rain_loss`), TP §6,
  `rain_loss.*` keys.
- Answer: on a day with rain, each larval sub-cohort of a pool with water
  loses a binomial number with probability `ℓ(R)·r_stage`, where `ℓ` is a
  saturating exponential of the daily rainfall, with a ceiling and a scale
  and a relative loss per instar. There is no threshold: the earlier washout
  threshold and fraction are retired. The daily CHIRPS total is used as the
  experimental night's rain, without rescaling hours.

**12. What happens in a pool without water?**

- Citation: `pool_aquatic.hpp` (desiccation), `aquatic_stress.*` keys,
  TP §5.
- Answer: development pauses; eggs and the early instars follow the
  existing grace-plus-ramp curve; later larvae and pupae lose a fixed
  fraction per dry day after a short grace (`aquatic_stress.desicc_late_*`),
  harder than the early ones, an engineering prior with a single
  upper-bound anchor, swept in sensitivity runs.

**13. What stays from the previous salinity rule?**

- Citation: TP §5 (salinity), `species.<row>.salinity_*` keys.
- Answer: above the high tolerance of the default species row a pool does
  not attract; below it, the same factor on larval survival as before. The
  pool takes the salinity of its cell. A per-species tolerance, graded
  oviposition, hatching and ionic composition are deferred.

### The female's choice

**14. How does a gravid female choose where to lay?**

- Citation: `include/mal_abm_fast/pool_oviposition.hpp`,
  `include/mal_abm_fast/pool_search_index.hpp`, TP §4.
- Answer: once a day, at the start of the site-search phase, she queries the
  pools that hold water within the perception radius
  (`oviposition.perception_radius_m`), weights each by its type weight and
  distance (`oviposition.edge_weight` sets the distance scale), adds an
  explicit "none" option (`oviposition.none_weight`), and draws. The type
  weights come from the neutral species row and act only here.

**15. What happens after the choice?**

- Citation: TP §4; `pool_oviposition.hpp`.
- Answer: committed flight: she stores the pool and does not re-evaluate on
  the way; inside the radius the flight fits the daily path budget, so she
  arrives the same day, in the arrivals step. The pool has water by
  construction, so she always arrives and the whole batch goes to that one
  pool. If she chooses none she explores (a correlated walk) and repeats the
  draw next day; after `oviposition.timeout_days` she abandons the batch.

**16. Which assumptions of the choice are not data, and how are they
handled?**

- Citation: TP §11 (rows 2–4, 28).
- Answer: the radius (a ceiling by analogy with host odour), `edge_weight`,
  `none_weight`, and the exploration range are engineering priors, swept in
  scenario E25 without threshold; one draw per day is a declared limitation
  without a sweep key.

### Order, scale and equilibrium

**17. In what order does a day run, and what does that order decide?**

- Citation: TP §8; the schedule table of the ODD (Element 3).
- Answer: forcing; rain state and water state of every pool (used by all later
  steps); loss to rain; desiccation; mortality, survival, development and
  merging; emergence at the pool; adults; arrivals (the `N` and `p` of each
  pool); outputs. Consequence: a batch laid today competes today and counts
  as larvae in the `N` of later batches from tomorrow.

**18. Does the capacity regulate the adult population, and what does the
document claim about absolute abundance?**

- Citation: `tools/equilibrium_check.py`; TP §11 row 17;
  `docs/plans/completed/charcas-individuales.md` (Open Questions, the
  equilibrium result).
- Answer: no. The analysis made before the engine work concludes that the
  adult side regulates and not the pools' capacity, so absolute abundance is
  not interpretable: the document states this and reports abundance relative
  to a reference run.

**19. What is the memory and time cost of the registry, and where is it
stated?**

- Citation: TP §3 (memory `[EP]`).
- Answer: a calculation, not a measurement, stated as such in the evidence
  appendix; the registry and the per-pool dry streak are the large arrays.

### Inputs

**20. Where does the rainfall come from?**

- Citation: `mal-commonlib/src/mal_commonlib/data/loaders/chirps.py`,
  `docs/concepts/ingest/ingest.tex` (the pool-design section).
- Answer: CHIRPS v3.0 (0.05°) by default, with v2.0 selectable; a pixel is
  much larger than a cell, so cells of a pixel share rain and `z`. A rollout
  on an environment file built with v2.0 is a different forcing, so the
  document says which version built it.

**21. What is the 100 m class-count artefact, and what does the engine do
without it?**

- Citation: `include/mal_abm_fast/pool_artifact_reader.hpp`, TP §7.
- Answer: nine counts of 10 m pixels per 100 m block, static per AOI and
  year; the engine fails at start-up with a clear message if it is missing
  or its version differs, because without it no pools can be generated.

### Scenarios and verification

**22. Which scenarios calibrate or verify the pool design, and what class is
each?**

- Citation: `mal-core/src/mal_core/abm/tests/scenarios/catalog.yaml`,
  `docs/concepts/generated/scenarios-abm.tex`, TP §10.
- Answer: calibration (competition curve, rain-loss excess, persistence of
  pools against the observed wet fraction), unit-test class (fraction of
  pools with water equals `z`; salinity and late desiccation non-regression)
  and report class (the fraction that lays, swept over radius, none weight
  and exploration range, with no threshold). The document must state each
  class and must not present a report as a gate.

**23. What does the engine's `pools.enabled` switch mean for reproducibility?**

- Citation: `mal-core/config/model_constants.yaml` (`pools.enabled`).
- Answer: with the option off the previous path is untouched and the base
  scenarios are identical bit for bit; with it on, two runs with the same
  seed give byte-identical output. The option is removed from the old path at
  the cutover.

### Declaration of absences

**24. What does the model not contain?**

- Citation: TP §12, `docs/concepts/abm/odd-2010-malariasentinel.tex`
  (Element 1, Element 7 appendix).
- Answer: no soil moisture, no water table, no per-pool water balance in
  millimetres, no depth, no conspecific-larva signal in the choice, no
  splitting of a batch among pools, no death in flight before arrival, no
  vector control, no trips or paths of people (only the two-state daily mobility of
  Q29), no demography.

### Non-human bites

**25. What does a host-seeking female do about animals?**

- Citation: `include/mal_abm_fast/animal_feeding.hpp`,
  `src/mosquito_submodel.cpp` (`cascade_feeding_pass`), plan
  `docs/plans/in-process/individualization-calibracion-picaduras.md` §3.
- Answer: two phases. Phase 1 decides whether there is a human round (mode
  `host_seeking.heuristic_mode`: `oracle` = the full cascade; `approx` (the
  default) draws the split to an animal first and flies the cascade only for the females not
  split; a trained model q (a small tree over the people near the female and the wind, loaded with
  `--round-model` / `--round-model-dir` and refused unless trained for this species and cascade)
  decides only whether a split female's animal round exists).
  Phase 2, only in a human round, sends the
  round to an animal with probability `min(1, P_animal · m)`
  (`species.<row>.p_animal`; `m` = animals per person of the cell over
  `host_seeking.animal_ratio_reference`), by a jump of a uniform disc of radius
  `host_seeking.animal_jump_radius_m`. A female with no human round bites an
  animal of her cell with probability `1 − exp(−ρ π R_a²)` (rule D-F,
  `host_seeking.animal_search_radius_m`). The old "animal day" is gone.

**26. Which assumptions of the non-human bites are not data, and which
limitation must the document state?**

- Citation: plan §2 (S1–S5) and §8 bis (L1–L12); scenario catalogue E28 and
  E-DF.
- Answer: S1 (finding an animal is biting it), S2 (50 m, uniform disc, animals
  with no position: L2), S3/S4/L4 (every head weighs one; the chicken
  dominates), L3 (static density), L5 (the attraction literature measures trap
  captures), L6 (the cycle constants have no source), L7 (no feedback of
  livestock on the vector), L8 (wildlife is not counted), L10 (one species per
  run), L11 (no validation against the field; `P_animal` is adjusted to the
  field `h` in E28, which cannot validate it), L12 (the oracle is expensive), L13 (the loss of meals in `approx`, q x P(land)) and L14 (the swarm outside q) are resolved by the reorder of the draws; q is still trained on inseminated females.

**27. What does a run record about the non-human bites?**

- Citation: `src/engine.cpp` (`Engine::write_run_manifest`).
- Answer: `<stem>_run_manifest.json`: the mode, the model (family and id, null with
  none), the version of the cascade and the hash of its parameters, the seeds and the
  counters of the rounds (human rounds, animal splits, D-F bites); with `--debug`, one
  record per female and day in `<stem>_rounds_reference.jsonl` (position, truth, q and the
  raw inputs of q that the calibration package trains on).

**28. How do the males and the mating work, and what is not in the model yet?**

- Citation: `docs/concepts/abm/odd-2010-malariasentinel.tex` (Submodels, "Assign
  swarm sites and mate at the swarm"), `mal-core/src/mal_core/abm/src/swarm_site_field.cpp`,
  `mosquito_submodel.cpp`.
- Answer: a static field of swarm sites (a Poisson process with minimum separation
  `mating.swarm_min_separation_m`, 0 m by default, so no hard core; a value above 0
  gives a Poisson disk, 11.32 m apart [M, Ouédraogo 2025]; density
  `mating.swarm_markers_per_km2` [EP]) is read from `swarm_sites.json` or generated
  from the seed. A male chooses a site within 50 m [EP] when he appears, with weight
  (females in reach) x (1 + males already there) against a "loose" option, and stays at
  it; he has his own survival (0.773 [M, Epopa 2017]). Each night, each female that reached
  the 5 m disc of a site in the swarm window (the swarm stimulus of the cascade, Q29) is
  inseminated with probability `1 - (1 - q_det)^M`, where `M` is the number of males of the
  site and `q_det` = `mating.male_detection_q` (0.00706, calibrated to Diabaté et al. 2009).
  Each male has `male_females_per_night_max` = 3 slots a night (laboratory sources, Ekechukwu
  & Tripet 2019; [M] in the field); a female takes a slot drawn without replacement, and only
  females become `inseminated` (monandry: Tripet et al. 2003 [P]).
  Insemination gates the cycle after a meal (`gonotrophic.require_insemination`): an unmated female that feeds stays host-seeking and lays no eggs. Not yet: the rain suppression, the window times and the swarm height
  are keys that no code reads. The accumulation of males in few sites is measured
  (study E43: 150 days over the Accra test AOI, no monotonic growth, largest swarm under
  about 200 males), not corrected. The default density of 1 marker per km2 is a placeholder:
  it leaves about 99 % of the males without a site (1, 18, 55 and 95 % with a site at 1, 25,
  100 and 400 markers per km2) and, in that run, 4 % of the females inseminated at 400.

**29. How does a female find a swarm, and who wins between a person and a swarm?**

- Citation: `docs/concepts/abm/odd-2010-malariasentinel.tex` (Submodels, "Seek hosts and
  feed", paragraph "The swarm is a second source of stimulus"),
  `mal-core/src/mal_core/abm/src/host_cascade.cpp` (`fly_phase`, `track_swarm_step`),
  `mosquito_submodel.cpp` (`cascade_feeding_pass`, `swarm_night_pass`).
- Answer: the swarm is a second source of the same cascade, with an olfactory band of 30 m,
  a visual band of 10 m and a capture disc of 5 m, all [EP]: no study measures the distance
  from which a female detects a swarm (Mozūraitis 2020 tested up to 2.9 m; the 2021 review
  says long-range pheromones are only presumed; Feugère 2021 give 0.8 m for sound only;
  Poda 2024 measured males, and the use of the marker by females is their assumption).
  A person and a swarm compete by the DEPTH of the band reached (contact > visual >
  olfactory > CO2 > nothing); on a tie a roulette `pref.human` against
  `swarm_attraction_weight x (M/100)^beta` (1.0 and 0, [EP]) decides, and she keeps her
  target until she loses the band or a deeper one appears. Only a female that is not
  inseminated has the swarm among her candidates, and only in the swarm window; with no
  clock inside a phase the window is the EVENING phase (a deviation, documented). Reaching the
  disc is the presence the night reads. How many mate before their first bite is not set:
  E41 reports it against Charlwood 2003 (about half: 49 % of the first-feeding
  females were virgins, 43 % of the females in copula had fed first; the paper states the 49 and
  the 51 both ways; Stone 2011, in a mesocosm with sugar, is the contrary bound), E40 gates the
  competition rule and E42 reports the queue of the not inseminated. Measured with the male
  detection rule (10 replicas): the fraction that mates first is 0.466 at the default weight, which
  follows w / (w + pref.human) x (1 - (1 - q)^M), so the default is kept [EP]. Over the mated
  females 0.79 had not bitten yet (Charlwood 2003: 0.57 in copula): a female that bit first flies
  the swarm window alone on later evenings and mates if she chances on the disc. The males detect a female with q = 0.00706, a
  value calibrated to Diabate et al. 2009. The queue of E42 (64 % not inseminated after 14 nights
  in the village, 92 % without the swarm-only flight of the digesting females; 42 % with the
  reach at the top of its bands) is limited by the number of females
  that reach a site in the window, not by the weights. It is not the prevalence of Nambunga 2021,
  which studies An. funestus and An. arabiensis and is not a cohort curve; the cohort references
  are Charlwood et al. 2003 (49 % mated on the second night before feeding) and Dao et al. 2008
  (38-69 % inseminated in traps). The 4 % at 400 markers per km2 of E43 was measured under the
  quota rule, before the detection rule, and has not been run again.

**29. How do people move, and what does the cascade see of it?**

- Citation: `docs/concepts/abm/odd-2010-malariasentinel.tex` (Submodels, "Sex and
  daily mobility of people"; the host-seeking submodel), `include/mal_abm_fast/mobility_hash.hpp`,
  `human_state.cpp` (`set_phase`), `mosquito_submodel.cpp` (`cascade_feeding_pass`),
  `mal-core/config/model_constants.yaml` (`mobility`).
- Answer: each person has a sex and a fixed displacement inside a disc of
  `mobility.out_radius_person_m` [A/EP, prior to calibrate: Hast 2019 and
  Vazquez-Prokopec 2013 give the order of magnitude]; in each of the four phases a
  fraction of the people, drawn again every day, is at home plus the displacement and
  the rest at home. The fractions are by phase and, in DAY and EVENING, by sex
  (EVENING, NIGHT, DAWN from figure 2 of Odero 2024 [P, read from the figure]; DAY an
  inference from Hast 2019 and Searle 2017 [I]). With the mechanism on the day is
  flown phase by phase: the people are moved and the index of the cascade is
  rebuilt in each phase (four times a day), the state of every flight is kept
  between phases, and a bite is recorded at the position of the person in the phase of
  the landing and in the cell of her home. A lock on a person who has gone farther than
  the olfactory radius is lost. With the mechanism off nothing of this runs and the
  output is byte-identical to the run without mobility. E27 measures how the
  concentration of the bites on the ten most bitten people changes; it is informative.
- Measured (informative, `mal-core/src/mal_core/abm/calibration/mobility_2d/results/`): in the
  Accra AOI (5.64 million people; about 41 000 females seeded uniformly because the pool route
  does not reproduce the 34 756 females of the first reference run; 60 days; seeds 42 to 46)
  the share `s` of the human bites on the ten most bitten people is 0.027 (sd 0.003) with the
  mechanism off and 0.0185 (sd 0.0017) on, in the same `oracle` mode (the shipped `approx` mode:
  0.0172, sd 0.0012); 28 % of the bites fall outside the home cell. At the start of the day 76 %
  of the females have a person within 50 m (median 10 m) but only 43 % of the landings are on the
  nearest one; 27 % of the locks carried into NIGHT or DAWN are lost because the person
  moved. The cost over the
  run without mobility is 15 s (10 to 18) of wall time and 73 MB (52 to 98) of peak memory.
  The fraction of men between the 2 377 cells of Accra with people has an interquartile range
  of 0.7 points (1.0 weighted). The land cover of this AOI is derived from the 1 km habitat
  statics, not Dynamic World at 100 m.
- Not in the model: paths, trips between days, memory of places, a different radius
  by sex or phase, modulation by urban class, age or season, protection by dwelling
  (the `indoor_mask` byte holds data and nobody reads it yet). The values come from Kenya
  and Zambia, not Ghana.

**30. How is the model q of the approximate round calibrated, and what does it not guarantee?**

- Citation: `mal-core/src/mal_core/abm/calibration/q_package/` (`design.py`, `collect.py`,
  `sweep.py`, `aggregate.py`, `pipeline.py`), `include/mal_abm_fast/round_model.hpp`, the versioned
  report `mal-core/config/round_models/q-package-report.json` and the check of the reorder
  `q-package-option4-check.json`, plan
  `docs/plans/in-process/individualization-calibracion-picaduras.md` §6.
- Answer: outside the scenario catalogue, the package runs the engine in `oracle` mode (mobility on, common
  random numbers, fixed registered seeds, a reserved block of seeds for the test partition) over a Latin
  hypercube of layouts of people (log density up to 25 000 per km^2, clustering, wind) with K females at each of
  several positions: the soft label is the fraction that the full cascade lands on a person. The inputs are the
  ones the engine logs (people within the radii 50-300 m, nearest distance, local bin density) and, as
  candidates, the local wind and the animal density. Table, logistic regression and small tree are fitted on the
  same group-wise partitions; the sweep radii x variables gives the Pareto curve of log-loss on the reserved
  Accra layout against the measured cost of a query. **The author chose the point R50+wind with a tree on
  2026-12-07 (about 1.1 us per query; ECE on the Accra layout 0.021 for the gambiae group and 0.034 for
  coluzzii).** Since the reorder of the draws q governs only the animal round of the females split to an
  animal. The criteria are an ECE of at most 0.02 (met for neither group at the chosen point: a documented limit for
  coluzzii and a marginal one for the gambiae group), a margin of 5 % (or twice the deviation between seeds of the full model) on the
  human and animal bites per female and day, and 1 % of log-loss. It does not validate the cascade against the field
  (L11); q is valid for ONE cascade (the engine checks the species, the version and the hash of the parameters).

---

## (b) Done-checklist

The abm document is done when a reviewer who has never opened the code can
check each of the following against the cited file:

1. **The purpose and the negative purpose are stated** (Q1).
2. **The unit of water supply is the pool**, and the document says what the
   cell still is (Q3).
3. **The registry generation is described** with its seed discipline and
   what the residual `ε` is not (Q4, Q5).
4. **"Moisture" is defined in the first sentence of the habitat section as
   `z` only**, and the decision against soil moisture and groundwater is
   stated with its six reasons and its reopening conditions (Q6, Q8).
5. **The water rule and the state kept per pool are stated** (Q7).
6. **Competition, its application over development, the loss to rain without
   a threshold, and desiccation are each stated** with their provenance tier
   (Q9–Q12), and the unresolved items of the previous version (the capacity
   scale, the 40 mm threshold) are marked as resolved.
7. **The choice, the committed flight and the "none" option are stated**,
   with the assumptions that are not data and how each is swept (Q14–Q16).
8. **The daily order is given as pseudocode plus a table**, with its
   consequences (Q17).
9. **Every constant is generated** from the constants file or the contract
   table, no removed key appears, and a statement about the unmeasured
   adult regulation is made only as the equilibrium analysis gives it
   (Q18).
10. **Current versus planned is marked** for every statement that depends on
    the cutover (Q2, Q20, Q21, Q23).
11. **The declaration of absences is present** (Q24).
12. **Every claim carries a file-and-line citation**, and no citation points
    at a retired specification as authority.

---

## (c) Open questions

1. **The adult side regulates.** The equilibrium analysis says that the
   capacity of the pools does not bound the adult population in a plausible
   range. Which adult-side process or datum would make absolute abundance
   interpretable?
2. **One draw per day for the choice.** It is a declared limitation with no
   sweep key. Is a key worth adding if E25 shows that the fraction that lays
   is sensitive to the draw frequency?
3. **Position uniform inside a 100 m block.** The block is the resolution of
   the class fraction; the distance between pools is therefore mis-estimated
   at the scale of the radius of perception. Is a finer or a clustered
   position justified by any data?
4. **One pool per block for water and wetland.** A lake becomes many
   permanent pools. The share of eggs laid in water bodies against the total
   is reported, not constrained. Is there a field datum for it?
5. **The same area-to-threshold map for every type.** There is no evidence
   that open, crop and urban pools differ; a per-type study would change it.
