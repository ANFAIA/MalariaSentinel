# src/CMakeLists.txt — mal_abm_fast core library. There is no CLI binary: the command-line run is
# run_cli.cpp, driven by the state API (mal_abm_state).

set(CMAKE_POSITION_INDEPENDENT_CODE ON)   # the shared library of the C ABI embeds the static ones

add_library(mal_abm_fast_core STATIC
    run_cli.cpp
    run_config.cpp
    config_json.cpp
    env_reader.cpp
    prng.cpp
    eip.cpp
    climate.cpp
    mosquito_state.cpp
    mosquito_submodel.cpp
    coordinator.cpp
    output_contract.cpp
    engine.cpp
    seeding.cpp
    host_landscape.cpp
    host_cascade.cpp
    wind_field.cpp
    species_params.cpp
    config.cc
    human_state.cpp
    transmission.cpp
    transmission_output.cpp
    transmission_debug_log.cpp
    viz.cpp
    viz_common.cpp
    viz_tx.cpp
    debug_parquet_writer.cpp
    state_view.cpp
    pool_runtime.cpp
    swarm_site_field.cpp
    round_model.cpp
)
target_include_directories(mal_abm_fast_core
    PUBLIC
        ${CMAKE_CURRENT_SOURCE_DIR}/../include
        ${CMAKE_CURRENT_SOURCE_DIR}/../include/mal_abm_fast
)
target_link_libraries(mal_abm_fast_core
    PUBLIC mal_abm_fast::warnings
)
# F1.b deps: GDAL (env_reader, climate, habitat_engine, output_contract),
# netCDF (env_reader static-band fallback independent of GDAL drivers),
# nlohmann_json (output_contract sidecar), Eigen (numerical helpers in F2).
target_link_libraries(mal_abm_fast_core
    PUBLIC GDAL::GDAL netCDF::netcdf nlohmann_json::nlohmann_json Eigen3::Eigen
)
# Paso 2b: the --debug Parquet files are written with Apache Arrow C++.
target_link_libraries(mal_abm_fast_core PUBLIC Arrow::arrow_shared Parquet::parquet_shared)
if(OpenMP_CXX_FOUND)
    target_link_libraries(mal_abm_fast_core PUBLIC OpenMP::OpenMP_CXX)
endif()

# Plan constants-yaml test 4: config parity tool (JSON dump of the parsed
# model constants for the py⇄C++ parity test).
add_executable(config_dump config_dump.cpp)
target_link_libraries(config_dump
    PRIVATE mal_abm_fast_core mal_abm_fast::warnings nlohmann_json::nlohmann_json
)

# ---------------------------------------------------------------------------
# Individual breeding pools (plan charcas-individuales). One static library per
# package so that a half-written file of another package never breaks a build.
# ---------------------------------------------------------------------------
add_library(mal_pool_geo STATIC
    pool_registry.cpp
    pool_search_index.cpp
    pool_world.cpp
    pool_artifact_reader.cpp
)
target_link_libraries(mal_pool_geo PUBLIC mal_abm_fast_core)

add_executable(pools_dump pools_dump.cpp)
target_link_libraries(pools_dump PRIVATE mal_pool_geo mal_abm_fast::warnings)

add_library(mal_pool_aquatic STATIC
    pool_cohort_bank.cpp
    pool_aquatic.cpp
)
target_link_libraries(mal_pool_aquatic PUBLIC mal_abm_fast_core)

add_library(mal_pool_female STATIC
    pool_oviposition.cpp
    exploration.cpp
)
target_link_libraries(mal_pool_female PUBLIC mal_abm_fast_core)

# The engine (core) drives the three packages when the pool route; they use
# the core in turn (CMake allows the cycle between static libraries).
target_link_libraries(mal_abm_fast_core PUBLIC mal_pool_geo mal_pool_aquatic mal_pool_female)

# ---------------------------------------------------------------------------
# State API core (plan abm-en-directo, F0a): the whole logic of the state API as plain C++, JSON in and
# out, StateError for the refusals. NO pybind11 or Python here: the Python binding below and the C ABI of
# F0b (plan abm-en-directo) are thin layers over this library.
# ---------------------------------------------------------------------------
add_library(mal_abm_state_core STATIC
    state_error.cpp
    state_handle.cpp
    state_read.cpp
    state_constants.cpp
    state_entities.cpp
)
target_compile_definitions(mal_abm_state_core PRIVATE
    MAL_UNUSED_CONSTANTS_FILE="${CMAKE_CURRENT_SOURCE_DIR}/constants_unused.txt"
    MAL_PYTHON_ONLY_CONSTANTS_FILE="${CMAKE_CURRENT_SOURCE_DIR}/constants_python_only.txt"
    MAL_CONSTRUCTION_CONSTANTS_FILE="${CMAKE_CURRENT_SOURCE_DIR}/constants_construction.txt"
    MAL_IDENTITY_CONSTANTS_FILE="${CMAKE_CURRENT_SOURCE_DIR}/constants_identity.txt"
    MAL_API_FIXED_CONSTANTS_FILE="${CMAKE_CURRENT_SOURCE_DIR}/constants_api_fixed.txt")
target_include_directories(mal_abm_state_core PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(mal_abm_state_core PUBLIC mal_abm_fast_core PRIVATE mal_abm_fast::warnings)

# ---------------------------------------------------------------------------
# State API binding (plan abm-state-api, P1a). Additive and optional: built only
# when pybind11 is available (`pip install pybind11`; pass -Dpybind11_DIR=...).
# A thin layer: Python <-> JSON conversion (pybind_json.hpp) and calls into mal_abm_state_core.
# ---------------------------------------------------------------------------
find_package(Python 3.12 COMPONENTS Interpreter Development.Module QUIET)
find_package(pybind11 CONFIG QUIET)
if(pybind11_FOUND AND Python_FOUND)
    pybind11_add_module(mal_abm_state pybind_module.cpp)
    target_link_libraries(mal_abm_state PRIVATE mal_abm_state_core mal_abm_fast_core mal_abm_fast::warnings)
endif()

# ---------------------------------------------------------------------------
# The plain C ABI of the state API (plan abm-en-directo, F0b): include/mal_abm_state.h. JSON text in and out, no
# Python, no C++ exception across the boundary. Built twice from one source: a static library for the consumers
# that link everything themselves (the transitive link interface of the target carries the engine and its
# dependencies) and a shared library (libmal_abm_state_capi.dylib/.so) that carries the engine inside it and
# exports only the mal_abm_state_* functions of the header.
# ---------------------------------------------------------------------------
add_library(mal_abm_state_capi STATIC state_capi.cpp)
target_include_directories(mal_abm_state_capi PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/../include)
target_link_libraries(mal_abm_state_capi PUBLIC mal_abm_state_core PRIVATE mal_abm_fast::warnings)

add_library(mal_abm_state_capi_shared SHARED state_capi.cpp)
set_target_properties(mal_abm_state_capi_shared PROPERTIES
    OUTPUT_NAME mal_abm_state_capi
    CXX_VISIBILITY_PRESET hidden
    VISIBILITY_INLINES_HIDDEN ON)
target_include_directories(mal_abm_state_capi_shared PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/../include)
target_link_libraries(mal_abm_state_capi_shared PRIVATE mal_abm_state_core mal_abm_fast::warnings)
