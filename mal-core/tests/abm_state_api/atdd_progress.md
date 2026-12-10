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
