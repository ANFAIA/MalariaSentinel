# Paso 2d measurements on the full Accra AOI (A, C, F) and S

Plan `individualization-paso-2d.md`, section 7.4. Results in `results/`.

## Why a derived data root

`data/accra-coastal-test/manifest.json` cannot be run today: it requires the retired
mobility CSR artefacts (`mobility_day`, `mobility_night`, `livestock_mobility`) that
nothing reads any more, and it has no `lc_class_fractions_100m` (the 100 m Dynamic World
class counts that the pool route of the engine needs; produced by the download stage with Earth
Engine, `mal_core.download.lc_class_100m.run_lc_class_100m`).

`make_accra_root.py` builds, outside `data/`, a data root with links to the existing env, host and
wind files and an `lc_class_fractions_100m` DERIVED from the 1 km habitat statics of the env file with
the rule of `mal-execution/scripts/make_synthetic_aoi.py`. It is not Dynamic World at 100 m (the pools
follow the 1 km composition of the cell). To use the real artefact, a download run with Earth Engine credentials is needed
(`malariasim download --aoi accra-coastal-test --years 2024`, which registers it with contract 5.0).

## Reproduce

    ROOT=<scratch>/accra_root
    uv run python mal-core/src/mal_core/abm/calibration/mobility_2d/make_accra_root.py --src <data/accra-coastal-test> --out $ROOT
    # per seed and arm (control | treatment_oracle | treatment); `/usr/bin/time -l` gives the peak RSS
    uv run python .../run_accra.py --root $ROOT --arm control --days 60 --seed 42 --seeding-mode uniform --out <runs>/42/control
    # measurement F (lock trace): the engine hook MAL_ABM_LOCK_TRACE was removed after the measurement was
    # taken (its result is in results/); to repeat F, restore the hook from the git history of this directory
    uv run python .../analyze_accra.py --runs <runs> --out results
    uv run python mal-data-explorer/15_male_fraction_dispersion.py --cache-dir <rasters> --host-static <host_static.nc> --out results

`--seeding-mode uniform` is used because the default seeding of the pool route leaves only about 130
females in this AOI, too few to measure anything on people.
