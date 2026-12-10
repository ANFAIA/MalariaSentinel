# ATDD progress: ABM state API

Plan: `docs/plans/in-process/abm-state-api/abm-state-api.md` (layer 1 frozen, tag `atdd-layer1-frozen-abm-state-api`).

## Red harness (2026-12-10)

- Layer 2 (DSL): `abm_state_dsl.py`. Layer 3 (driver and empty SUT): `abm_state_drivers.py`.
- 104 scenarios mirrored in `test_01…06_*.py` (ID in the test name, Gherkin in the docstring).
- `uv run python tests/abm_state_api/red_check.py` → all 104 red, every one with the empty SUT's `NotImplementedError`.

## Green loop

Rules: one scenario at a time; add only what it needs; never edit layers 1–3 to make a test pass (change control in §14 of the plan). Tick below when green.

Phase P1a first: S0a ▢ S1 ▢ (walking skeleton), then S0b, S0c, S2–S20d, S22–S23b, S26, S44a, S45a, S45b.
P1b: S21a–c, S43d. P2: S24, S25. P4: S27–S42k, S43a–c, S43e–h, S44b, S46.

(none green yet)

## Review of layers 2 and 3 (2026-12-10)

Fixed after the Goldfish review: tautological tests (S0b, S11, S32a, S37e), vacuous skips (S38d, S38f), `Refused` sentinel instead of `TypeError` after a rejection, teardown fixture, DSL wrappers instead of direct driver calls, domain option vocabulary documented in §8, median-ratio statistic for S26, deterministic ordering in S9b and S44a.

Open items to settle during the green loop (each is a decision, not a bug of the harness):
- S21c: an oracle lat/lon → metric cell independent of the engine does not exist yet (needs P1b). The test checks consistency of cell and position only.
- S20c needs an empty cell in the 20.000-mosquito field; if none exists the precondition fails and the scenario needs a decision.
- Preconditions that depend on the seed-7 run (S11, S12, S13b, S42d/e/g, S43a–c): they fail with a clear message if the seed does not produce them.
- Reading contract (field names such as `home_x_m`, `swarm_status`, `immatures_total`) lives in `abm_state_drivers.StateApi` and is defined by the first scenario that needs it.
