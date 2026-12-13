# ATDD progress: ABM en directo

Plan: `docs/plans/in-process/abm-en-directo.md` (layer 1 frozen, tag `atdd-layer1-frozen-abm-en-directo`).

## Red harness (2026-12-13)

- Layer 2 (DSL): `dsl.py`. Layer 3 (drivers and empty SUT): `drivers.py`, wired in `conftest.py`.
- 46 scenarios (L1-L46) mirrored in `test_01…03_*.py`: ID in the test name, Gherkin in the docstring.
  Parametrised scenarios (L2, L5, L12, L13, L35) expand to 55 tests.
- `uv run --no-project --with pytest python mal-ui/tests/live/red_check.py` -> all 55 red, each with the
  empty SUT's `NotImplementedError`.

## Open point for change control (plan section 8)

L42 says "add 5 mosquitoes" and expects 2 entries in the list of changes; L37 places each mosquito at a
position chosen with the mouse. The harness reads "add 5 mosquitoes" as ONE change that carries 5 positions.
Resolved: amendment approved 2026-12-13 (one action = one change).

## Green loop

Rules: one scenario at a time; add only what it needs; never edit layers 1-3 to make a test pass.
Order per the phases of the plan (P0 data -> F-1 spike -> F0a/F0b -> F1 ...). Green so far: L17, L19, L20, L21, L27 (level `[vista]`, `green.txt`).

### [vista] scenarios green (2026-12-13)

- Logic: `mal-ui/frontend/src/view.ts` (pure TypeScript, no DOM) with `node:test` unit tests
  (`npm test`, `npm run typecheck` in `mal-ui/frontend`; Node runs `.ts` natively, `tsc` only type-checks).
- Layer 3: `real_drivers.py` (`ViewDriver` over `frontend/tools/view_rpc.ts`, JSON lines; `PartialHostDriver.region_size`
  from `AOI.cells_per_side()`, same ceil formula as the engine). `conftest.py` composes real operation or empty SUT.
- Unspecified, to confirm: moving the view clips at the map edge (the window shrinks, it does not keep its size);
  a zoom wholly outside the map holds no cell (mode `aggregates`).

## Second Goldfish review (DSL and drivers only), 2026-12-13

No blockers; 8 majors, all fixed in layers 2-3 (layer 1 untouched):
domain reasons instead of engine codes; tests reach drivers only through the DSL; vacuous assertions
(`then_listed`, `then_state_can_be_read`, `then_equal_series`, `then_equal_cells`, `then_not_listed`) made able to fail;
L8 reads the day after the pause is taken; L35 observes "pausing"; `[vista]` scenarios run against their own driver;
`EmptyDriver` rejects undeclared operations; `red_check.py` also checks the contract statically.
Three amendments to layer 1 (L1, L37, L42) were approved by the author and recorded in section 8 of the plan.
