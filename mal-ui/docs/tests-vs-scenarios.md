# Tests vs scenarios

- **Tests** are `mal-ui/tests/live/**`. They verify that the app works. Run them with the pytest runners (`mal-ui/docker/run-tests.sh`). The app never lists them.
- **Scenarios** are the 29 ABM cases in `mal-core/src/mal_core/abm/tests/scenarios/` (`E00`, `E01A`, `E01B`, `E02`–`E22` without `E08`, `E10`, `E12` and `E17`, `E24`–`E28`, `E-DF`, `E40`–`E42`; `E01A` and `E01B` replace `E01`; `E08`, `E10`, `E12`, `E17` and `E23` are retired). The ones the engine does not implement yet are listed greyed and never run (`implemented: false` in `catalog.yaml`). They describe what the engine must do.
- The **Scenarios tab** lists and plays the scenarios. It records each run live when you press "Run scenario"; recordings and results are not committed.
- Regenerate the catalogue: `python mal-ui/tools/abm_scenarios_catalogue.py`.
- Run one scenario: `python mal-ui/tools/run_scenario.py --id E05 --out DIR`.
- A scenario with `targets` (E13, E24, E41) is reported, not gated: it runs its declared ten seeds, the first seed's run is the one recorded, and `result.json` gets a `mismatches` list and the status `reported`. The mismatch is computed by `mal-core/src/mal_core/abm/tests/scenarios/mismatch.py` from values the paper states; no band or tolerance is the team's.
