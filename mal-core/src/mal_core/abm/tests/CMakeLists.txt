# tests/CMakeLists.txt — GoogleTest + ctest ...
# Plan constants-yaml test 6: YAML-subset parser tests.
add_executable(test_config test_config.cpp)
target_link_libraries(test_config
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_config DISCOVERY_TIMEOUT 30)

# ConfigEngineGolden (plan constants-yaml test 7) is not a ctest any more: it
# drives mal_abm_state through create_engine_cli and runs under pytest, in
# mal-core/src/mal_core/abm/tests/test_config_engine_golden.py.

# All test executables for mal-abm-fast (F1.b scaffold + implementations).

include(GoogleTest)
set(CMAKE_GTEST_DISCOVER_TESTS_DISCOVERY_TIMEOUT 30)

# Find netCDF for the daily env NC tests
find_package(netCDF REQUIRED)

# F1.a: 2 smoke tests (VersionConstant, PrngStub).
add_executable(test_smoke test_smoke.cpp)
target_link_libraries(test_smoke
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_smoke DISCOVERY_TIMEOUT 30)

# F1.b: IO layer tests (env_reader, climate).
add_executable(test_env_reader test_env_reader.cpp)
target_link_libraries(test_env_reader
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings netCDF::netcdf
)
gtest_discover_tests(test_env_reader DISCOVERY_TIMEOUT 30)

add_executable(test_climate test_climate.cpp)
target_link_libraries(test_climate
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings netCDF::netcdf
)
gtest_discover_tests(test_climate DISCOVERY_TIMEOUT 30)

# D12: single-band (`--days 1`) climate path — clone carries the base band
# and set_day(0) still copies band 0.
add_executable(test_climate_single_band test_climate_single_band.cpp)
target_link_libraries(test_climate_single_band
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings netCDF::netcdf
)
gtest_discover_tests(test_climate_single_band DISCOVERY_TIMEOUT 30)

# F1.b: math primitives (prng, eip, dispersal).
add_executable(test_prng test_prng.cpp)
target_link_libraries(test_prng
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_prng DISCOVERY_TIMEOUT 30)

add_executable(test_eip test_eip.cpp)
target_link_libraries(test_eip
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_eip DISCOVERY_TIMEOUT 30)

# F1.b: per-day orchestrator.
add_executable(test_coordinator test_coordinator.cpp)
target_link_libraries(test_coordinator
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings netCDF::netcdf
)
gtest_discover_tests(test_coordinator DISCOVERY_TIMEOUT 30)

# contract v3.0: pool-capacity view tests (habitat_availability).
add_executable(test_pool_water test_pool_water.cpp)
target_link_libraries(test_pool_water
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_pool_water DISCOVERY_TIMEOUT 30)

# F1.b: mosquito submodel.
add_executable(test_mosquito_submodel test_mosquito_submodel.cpp)
target_link_libraries(test_mosquito_submodel
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_mosquito_submodel DISCOVERY_TIMEOUT 30)

# F1.b: state COG writer.
add_executable(test_state_cog test_state_cog.cpp)
target_link_libraries(test_state_cog
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings netCDF::netcdf
)
gtest_discover_tests(test_state_cog DISCOVERY_TIMEOUT 30)

# F1.b: end-to-end engine (AnophelesABM facade).
add_executable(test_engine test_engine.cpp)
target_link_libraries(test_engine
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_engine DISCOVERY_TIMEOUT 30)

# Detection-based seeding tests (RANDOM_VIABLE, EXPLICIT, UNIFORM).
add_executable(test_seeding test_seeding.cpp)
target_link_libraries(test_seeding
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_seeding DISCOVERY_TIMEOUT 30)

# G0: GridSpec spatial contract validation tests.
add_executable(test_grid_spec test_grid_spec.cpp)
target_link_libraries(test_grid_spec
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_grid_spec DISCOVERY_TIMEOUT 30)

# G3: Complete lifecycle tests (Egg → Larva L1-L4 → Pupa → Adult).
add_executable(test_lifecycle test_lifecycle.cpp)
target_link_libraries(test_lifecycle
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_lifecycle DISCOVERY_TIMEOUT 30)

# G4: Gonotrophic cycle + BiteLedger + multirate scheduler.
add_executable(test_gonotrophic test_gonotrophic.cpp)
target_link_libraries(test_gonotrophic
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_gonotrophic DISCOVERY_TIMEOUT 30)

# M7.8: Species identity + SpeciesParams registry.
add_executable(test_species test_species.cpp)
target_link_libraries(test_species
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_species DISCOVERY_TIMEOUT 30)

# M7.4: Spatial SEIR Human Compartment Grid.
add_executable(test_host_cascade test_host_cascade.cpp)
target_link_libraries(test_host_cascade
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_host_cascade DISCOVERY_TIMEOUT 30)

# Non-human bites (plan individualization-calibracion-picaduras, stage C1): the
# pure rules and the two-phase mechanism of the day pass.
add_executable(test_animal_feeding test_animal_feeding.cpp)
target_link_libraries(test_animal_feeding
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_animal_feeding DISCOVERY_TIMEOUT 30)

# Stage C2: the inputs of q, the logistic model and approx end to end.
add_executable(test_round_model test_round_model.cpp)
target_link_libraries(test_round_model
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_round_model DISCOVERY_TIMEOUT 30)

# Not a test: the cost per query of q that the calibration package reads (Pareto cost axis).
add_executable(bench_round_model bench_round_model.cpp)
target_link_libraries(bench_round_model PRIVATE mal_abm_fast_core mal_abm_fast::warnings)

add_executable(test_human_state test_human_state.cpp)
target_link_libraries(test_human_state
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_human_state DISCOVERY_TIMEOUT 30)

# Paso 2d (F1): daily mobility of people (sex, displacement, who is away, indoor mask).
add_executable(test_human_routines test_human_routines.cpp)
target_compile_definitions(test_human_routines PRIVATE
    MAL_ABM_TEST_FIXTURES_DIR="${CMAKE_CURRENT_SOURCE_DIR}/fixtures"
)
target_link_libraries(test_human_routines
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings netCDF::netcdf
)
gtest_discover_tests(test_human_routines DISCOVERY_TIMEOUT 30)

# M7.4: Transmission Model (SEIR-SEI).
add_executable(test_transmission test_transmission.cpp)
target_link_libraries(test_transmission
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_transmission DISCOVERY_TIMEOUT 30)

# BUG-3 regression: human -> vector -> human chain completes when the human
# focus is reachable from the vector population (task-05).
add_executable(test_transmission_chain test_transmission_chain.cpp)
target_link_libraries(test_transmission_chain
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_transmission_chain DISCOVERY_TIMEOUT 30)

# M7.4: Transmission Outputs (GeoTIFF 4-band + Sidecar).
add_executable(test_transmission_output test_transmission_output.cpp)
target_link_libraries(test_transmission_output
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_transmission_output DISCOVERY_TIMEOUT 30)

# Structured per-run transmission diagnostics (JSONL schema + daily records).
add_executable(test_transmission_debug_log test_transmission_debug_log.cpp)
target_link_libraries(test_transmission_debug_log
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_transmission_debug_log DISCOVERY_TIMEOUT 30)

# Plan 05: transmission GIF (mapa 2) — host classes, movement-flow
# diagnostics, seeded I_V series, and renderer lifecycle.
add_executable(test_viz_tx test_viz_tx.cpp)
target_link_libraries(test_viz_tx
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_viz_tx DISCOVERY_TIMEOUT 30)

# SCENARIO seeding (plan 13.2 / 13.3 / 13.4): strict scenario JSON loader,
# derive_substream_seed, seed_scenario, seed_streams, register_scenario_cell.
add_executable(test_scenario_seeding test_scenario_seeding.cpp)
target_link_libraries(test_scenario_seeding
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings netCDF::netcdf
)
gtest_discover_tests(test_scenario_seeding DISCOVERY_TIMEOUT 30)

# ---------------------------------------------------------------------------
# Individual breeding pools (plan charcas-individuales): one executable per test,
# linked against the library of its package. `pool_all` builds all of them.
# ---------------------------------------------------------------------------
set(POOL_TEST_TARGETS)
add_executable(test_pool_registry test_pool_registry.cpp)
target_link_libraries(test_pool_registry
    PRIVATE mal_pool_geo GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_pool_registry DISCOVERY_TIMEOUT 30)
list(APPEND POOL_TEST_TARGETS test_pool_registry)
add_executable(test_pool_search_index test_pool_search_index.cpp)
target_link_libraries(test_pool_search_index
    PRIVATE mal_pool_geo GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_pool_search_index DISCOVERY_TIMEOUT 30)
list(APPEND POOL_TEST_TARGETS test_pool_search_index)
add_executable(test_pool_world test_pool_world.cpp)
target_link_libraries(test_pool_world
    PRIVATE mal_pool_geo GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_pool_world DISCOVERY_TIMEOUT 30)
list(APPEND POOL_TEST_TARGETS test_pool_world)
add_executable(test_pool_artifact_reader test_pool_artifact_reader.cpp)
target_link_libraries(test_pool_artifact_reader
    PRIVATE mal_pool_geo GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_pool_artifact_reader DISCOVERY_TIMEOUT 30)
list(APPEND POOL_TEST_TARGETS test_pool_artifact_reader)
add_executable(test_lc_artifact_validation test_lc_artifact_validation.cpp)
target_link_libraries(test_lc_artifact_validation
    PRIVATE mal_pool_geo GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_lc_artifact_validation DISCOVERY_TIMEOUT 30)
list(APPEND POOL_TEST_TARGETS test_lc_artifact_validation)
add_executable(test_competition test_competition.cpp)
target_link_libraries(test_competition
    PRIVATE mal_pool_aquatic GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_competition DISCOVERY_TIMEOUT 30)
list(APPEND POOL_TEST_TARGETS test_competition)
add_executable(test_rain_loss test_rain_loss.cpp)
target_link_libraries(test_rain_loss
    PRIVATE mal_pool_aquatic GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_rain_loss DISCOVERY_TIMEOUT 30)
list(APPEND POOL_TEST_TARGETS test_rain_loss)
add_executable(test_cohort_merge test_cohort_merge.cpp)
target_link_libraries(test_cohort_merge
    PRIVATE mal_pool_aquatic GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_cohort_merge DISCOVERY_TIMEOUT 30)
list(APPEND POOL_TEST_TARGETS test_cohort_merge)
add_executable(test_desiccation test_desiccation.cpp)
target_link_libraries(test_desiccation
    PRIVATE mal_pool_aquatic GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_desiccation DISCOVERY_TIMEOUT 30)
list(APPEND POOL_TEST_TARGETS test_desiccation)
add_executable(test_gravid_search test_gravid_search.cpp)
target_link_libraries(test_gravid_search
    PRIVATE mal_pool_female GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_gravid_search DISCOVERY_TIMEOUT 30)
list(APPEND POOL_TEST_TARGETS test_gravid_search)
add_executable(test_exploration test_exploration.cpp)
target_link_libraries(test_exploration
    PRIVATE mal_pool_female GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_exploration DISCOVERY_TIMEOUT 30)
list(APPEND POOL_TEST_TARGETS test_exploration)
add_custom_target(pool_all DEPENDS ${POOL_TEST_TARGETS} pools_dump)

# The wind file is read by calendar date (valid_time), not by file position.
add_executable(test_wind_field test_wind_field.cpp)
target_link_libraries(test_wind_field
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings netCDF::netcdf
)
gtest_discover_tests(test_wind_field DISCOVERY_TIMEOUT 30)

# Paso 8a: the static swarm-site field (Poisson disk, artefact swarm_sites.json).
add_executable(test_swarm_site_field test_swarm_site_field.cpp)
target_link_libraries(test_swarm_site_field
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_swarm_site_field DISCOVERY_TIMEOUT 30)

# Paso 8b: the male layer (site assignment, swarm nights, quotas, own survival).
add_executable(test_mating test_mating.cpp)
target_link_libraries(test_mating
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_mating DISCOVERY_TIMEOUT 30)

# Paso 8c: the swarm as a source of stimulus of the perception cascade (plan §4.1).
add_executable(test_swarm_stimulus test_swarm_stimulus.cpp)
target_link_libraries(test_swarm_stimulus
    PRIVATE mal_abm_fast_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_swarm_stimulus DISCOVERY_TIMEOUT 30)

# Plan abm-en-directo F0a: the refusals of the state API and their stable codes. Links the state core, which has
# no pybind11 (a build of this test proves the core stands without Python).
add_executable(test_state_error test_state_error.cpp)
target_link_libraries(test_state_error
    PRIVATE mal_abm_state_core GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_state_error DISCOVERY_TIMEOUT 30)

# Plan abm-en-directo F0b: the plain C ABI (mal_abm_state.h): errors as JSON, the table of codes, the life of an
# engine through the C functions only, the operations callable from another thread.
add_executable(test_state_capi test_state_capi.cpp)
target_compile_definitions(test_state_capi PRIVATE
    MAL_ABM_TEST_FIXTURES_DIR="${CMAKE_CURRENT_SOURCE_DIR}/fixtures"
)
target_link_libraries(test_state_capi
    PRIVATE mal_abm_state_capi nlohmann_json::nlohmann_json GTest::gtest GTest::gtest_main mal_abm_fast::warnings
)
gtest_discover_tests(test_state_capi DISCOVERY_TIMEOUT 30)
