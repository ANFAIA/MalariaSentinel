#!/usr/bin/env python3
"""Classify the constants (dotted keys of config_dump) by who reads them.

Two lists are written, one key per line, sorted:

* ``constants_unused.txt``      no reader at all: neither the engine (C++) nor the
  Python pipeline reads the constant in a way that reaches a computation or an output.
* ``constants_python_only.txt`` the engine never reads it; the Python pipeline does.
* ``constants_identity.txt``   the engine copies it only into the identity of a loaded artefact (a hash),
  and no computation reads it. Refused on edit with the reason that says so.
* ``constants_api_fixed.txt``  one line per constant that the state API refuses whatever the value, with the
  reason (``path<TAB>reason``): the reason the binding gives (API_FIXED below).

Reading rules (the name of a key is its last component; ``species.<row>.x`` is ``x``):

* C++: the name appears as a word in ``src/`` or ``include/``, except the files that only
  parse or dump the configuration (SKIP). A name shared with unrelated code counts as used.
* Python: the name appears as a quoted key (``"x"``, ``"group.x"``) or as an attribute
  (``.x``) in code, in the Python roots below. Comment lines are not code. The files of
  PY_NOT_A_USE are not readers: their matches check or write a value and feed no computation.
* CPP_IGNORES, NO_READER, PYTHON_ONLY_ITEMS and DERIVED are hand-marked, because the word test cannot tell
  them apart: the engine copies the field and never reads the copy, or the value is computed from
  another constant. NO_READER marks what the word test takes for a read (the name is a word
  of the engine) and no reader takes at all, Python included (or the read cancels out). PYTHON_ONLY_ITEMS are the items of a
  list that the word test takes for the list's name.

Usage (rewrites both lists in src/; a second run must leave an empty git diff):

    python tools/gen_unused_constants.py build/src/config_dump src
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ABM = Path(__file__).resolve().parents[1]          # mal-core/src/mal_core/abm
REPO = Path(__file__).resolve().parents[5]         # repository root

# C++ files that parse or dump the configuration; their words are not a read by the engine. The state API (the
# binding and the pybind-free library it calls, plan abm-en-directo F0a) names constants as strings to edit
# or re-derive them: that is not a read of the dynamics either.
SKIP = {"config.cc", "config.hpp", "config_json.cpp", "config_json.hpp", "config_dump.cpp", "pybind_module.cpp",
        "pybind_json.hpp", "state_api.hpp", "state_internal.hpp", "state_error.hpp", "state_error.cpp",
        "state_handle.cpp", "state_read.cpp", "state_constants.cpp", "state_entities.cpp"}

# Python roots scanned for readers (relative to the repository root).
PY_ROOTS = ["mal-core/src", "mal-commonlib/src", "mal-execution", "tools"]
# Python files that are not readers, with the reason (relative to the repository root).
PY_NOT_A_USE = {
    "mal-core/src/mal_core/config_validation.py":
        "validation: checks ranges and equalities, feeds no computation",
    "mal-core/src/mal_core/habitat/config.py":
        "parity dump (dump_raw) and the name list of the species rows",
    "tools/eleccion/suites.py":
        "experiment suites: write overrides of the species rows",
}
# Directories that are not readers (relative to the repository root, with the trailing slash).
PY_NOT_A_USE_DIRS = ("mal-core/src/mal_core/abm/calibration/",   # sweeps write overrides
                     )
PY_SKIP_DIR_NAMES = {"tests", "build", "fixtures"}
PY_SKIP_FILES = {"mal-core/src/mal_core/abm/tools/gen_unused_constants.py"}

# Hand-marked. The engine copies these fields and no production code reads the copy: the
# gonotrophic cycle (feeding_success_rate) and the species row, which wins over the integration
# section (directed_flight_budget_h, plume_memory_s; host_cascade.cpp CascadeParams::for_species).
#   The indoor fractions of the people (mobility.indoor_fraction.<PHASE>): fill_indoor_mask writes the
#   indoor_mask of every person and nothing reads it (only its size is validated); the phase names are
#   also C++ enum words, so the word test cannot tell the read apart.
#   urban.beta_urban: habitat_potential computes the urban persistent habitat from it, but that zone is
#   persistent and ensure_pluvial_mask (the only caller of habitat_potential, the GIF) skips persistent zones:
#   no state and no output receives the value.
CPP_IGNORES = {"gonotrophic.feeding_success_rate", "integration.directed_flight_budget_h",
               "integration.plume_memory_s",
               "mobility.indoor_fraction.DAWN", "mobility.indoor_fraction.DAY",
               "mobility.indoor_fraction.EVENING", "mobility.indoor_fraction.NIGHT",
               "urban.beta_urban"}
# Read by the configuration validation only (config_validation.py, a check of ranges and of equalities, not a
# computation). The engine does not read them: no reader of them reaches the state or an output, so they are
# refused with that reason (API_FIXED below), and the same reason is the one of the unused list.
VALIDATION_ONLY_REASON = ("only read by the configuration validation: no reader of it reaches the state "
                          "or an output")
VALIDATION_ONLY = {
    # config_validation.py:355 and :615-616: a probability in [0, 1] (the validator checks the range only).
    "mating.p_mate_male_fraction": "a probability of the male offer, checked to lie in [0, 1]",
    # config_validation.py:356 and :615-616: a probability in [0, 1].
    "mating.p_mate_pairs_per_individual": "a probability of the pairs per individual, checked to lie in [0, 1]",
    # config_validation.py:366 and :616: a factor in [0, 1] of the local swarm offer.
    "mating.local_swarm_male_offer_factor": "a factor of the local swarm offer, checked to lie in [0, 1]",
    # config_validation.py:357 and :627-629: an exponent checked to be >= 0.
    "mating.p_mate_size_exponent": "an exponent of the offer, checked to be >= 0",
    # config_validation.py:374 and :631-632: the intercept of the pairs law, checked to be >= 0.
    "mating.pairs_intercept": "the intercept of the pairs law, checked to be >= 0",
    # config_validation.py:373 and :630-632: the slope of the pairs law, checked to be >= 0.
    "mating.pairs_per_male_slope": "the slope of the pairs law, checked to be >= 0",
    # config_validation.py:375, :621 and :638-644: the radius that makes up the pairing zone Z, checked to be > 0 and
    # to add up with male_female_detection_distance_m to mating.swarm_capture_radius_m (the engine reads the capture
    # radius, not this one).
    "mating.swarm_radius_m": "a part of the pairing zone, checked to add up with the capture radius",
    # config_validation.py:376, :621 and :638-644: the other part of the pairing zone Z (same check).
    "mating.male_female_detection_distance_m": "a part of the pairing zone, checked to add up with the capture radius",
    # config_validation.py:680 (the range check of the derived count) and :931 (its property); the dumps
    # (config_json.cpp, habitat/config.py) write it and nothing computes with it.
    "habitat_types.num_persistent": "a derived count of the persistent habitat types, checked to lie in [1, the number of types]",
}
# Constants the state API refuses whatever the value, with the reason the binding gives (path -> reason).
# The string constants are refused as a class (change_constant); the one with its own reason is listed here.
API_FIXED = {
    # The GIF renderer alone reads the dynamics of the habitat types (the persistent-zone mask of viz.cpp,
    # cached at the first frame); the simulation does not read them (grep persistent_zone: viz.cpp only).
    **{f"habitat_types.dynamics.{k}": "read only by the GIF renderer"
       for k in ("crop_pluvial", "open_pluvial", "surface_persistent", "urban_persistent")},
    "host_seeking.heuristic_mode":
        "a string constant: the heuristic mode is chosen when the engine is built "
        "(oracle for create_engine; --heuristic-mode for create_engine_cli)",
    # The weights of the host-weighted seeding (build_seed_instructions_host_weighted, coordinator.cpp): read only
    # when the engine is built with --seeding-mode host-weighted and a hosts landscape.
    **{k: ("only read by the host-weighted seeding (--seeding-mode host-weighted with a hosts landscape), "
           "which runs once when the engine is built")
       for k in ("host_seeking.indoor_attraction_add", "host_seeking.indoor_fraction_rural",
                 "host_seeking.indoor_fraction_urban", "host_seeking.urbanicity_add")},
    # The GIF renderer caches the pluvial mask at the first frame (viz.cpp ensure_pluvial_mask): an edit after
    # that frame reaches no picture, and no state reads it.
    "urban.rain_pools_built_damage":
        "read only by the GIF renderer: its pluvial mask is cached at the first frame",
    # The default cell size of the AOI and of the command line (wire.hpp AOI::resolution_m, run_cli.cpp): the AOI
    # is built with its resolution when the engine is built; the grids and the cells of the pools follow it.
    "ingest.cell_size_hint_m": "the default cell size of the AOI and the command line: the grid is built with the resolution of the AOI when the engine is built",
    # The contract strings are not edited by the state API (a string). The habitat version is read with the pool
    # artefact by the PoolRuntime constructor (pool_runtime.cpp); the cogs version is written into the sidecar of every
    # output (CONTRACT_VERSION, wire.hpp), so an edit would be a new feature, not a read fix.
    "contracts.habitat": "a string, chosen when the engine is built: the pool artefact is read with this contract version by the PoolRuntime constructor",
    "contracts.cogs_state": "a string the state API does not edit: the version is written into the sidecar of every output (CONTRACT_VERSION)",
    # The block size is the identity of the artefact: the registry is generated on the blocks of the artefact (the
    # generator refuses another size, pool_registry.cpp), and a block of another size moves every pool.
    "pools.block_degrees": "the block size is the identity of the artefact: the pools are generated on its blocks",
    # The engine is built for one species (the row of default_species, read when the process loads the
    # configuration): the state API cannot choose another one on an engine that runs.
    "species.default_species":
        "the active species is chosen when the process loads the configuration",
    # The validation-only constants (VALIDATION_ONLY above): refused whatever the value, with the same reason.
    **{k: VALIDATION_ONLY_REASON for k in VALIDATION_ONLY},
}
# Computed from geodesy.earth_radius_m by kMetresPerDegLat(); the stored copy is only checked by
# config_validation.
DERIVED = {"geodesy.metres_per_deg_lat"}
# The zone weights of each species row: default_species_weights(SpeciesId) (habitat_availability.hpp) is the
# only C++ reader and nothing calls it. The Python side checks their sum (config_validation) and the habitat
# writer copies them (habitat/config.py); neither feeds a computation. The live weights are species.neutral.weights.
NO_READER = {f"species.{row}.weights" for row in
             ("arabiensis", "coluzzii", "funestus", "gambiae_ss", "melas", "stephensi")}
# The residential fraction of a host cell is copied from the indoor fraction when the landscape is loaded
# (host_landscape.cpp, HostLandscape::load_from_nc), into HostCell::residential_fraction, which no code reads:
# the value reaches no computation and no output (the word test takes the copy for a read).
NO_READER.add("ingest.residential_from_indoor_frac")
# The schema marker of the YAML: checked by the Python validation (range) and written by the two dumps
# (config_json.cpp, habitat/config.py); nothing else reads it.
NO_READER.add("version")
# The name of the swarm-site marker source is written to the log of the command line only (run_cli.cpp).
NO_READER.add("mating.swarm_markers_source")
# The items of the frozen habitat order: habitat/config.py (habitat_names, exported as HABITAT_TYPES) and the
# validator read them; the engine loads and serialises them only (config.cc, config_json.cpp, skipped by the word test).
PYTHON_ONLY_ITEMS = {f"habitat_types.types.{i}" for i in range(6)}
# The engine copies it into the identity of the cascade (cascade_params_hash, round_model.cpp), which
# validates the loaded round model and is written to the run manifest; no dynamic reads it (the speed
# gate of host_cascade.hpp is not implemented, only landing_speed_hold_s acts). Editing it would leave
# the trained q desaligned without a sign, so it is refused with that reason (identity category).
IDENTITY_ONLY = {"integration.landing_speed_mm_s"}


def _py_pattern(tail: str) -> re.Pattern:
    t = re.escape(tail)
    return re.compile(r"""["'](?:[^"'\n]*\.)?%s["']|\.%s\b""" % (t, t))


def _code_text(path: Path) -> str:
    """The text of a Python file without its comment lines."""
    return "\n".join(line for line in path.read_text(errors="ignore").splitlines()
                     if not line.lstrip().startswith("#"))


def _python_readers() -> list[str]:
    codes = []
    for root in PY_ROOTS:
        for p in sorted((REPO / root).rglob("*.py")):
            rel = p.relative_to(REPO).as_posix()
            if set(p.parts) & PY_SKIP_DIR_NAMES or rel in PY_SKIP_FILES or rel in PY_NOT_A_USE:
                continue
            if rel.startswith(PY_NOT_A_USE_DIRS):
                continue
            codes.append(_code_text(p))
    return codes


def _cpp_words() -> set[str]:
    text = ""
    for d in ("src", "include"):
        for p in sorted((ABM / d).rglob("*")):
            if p.suffix in (".cpp", ".cc", ".hpp", ".h") and p.name not in SKIP:
                text += p.read_text(errors="ignore") + "\n"
    return set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text))


def classify(dump_bin: str) -> tuple[list[str], list[str], list[str]]:
    keys = json.loads(subprocess.run([dump_bin], capture_output=True, text=True, check=True).stdout)
    words = _cpp_words()
    readers = _python_readers()
    unused, python_only, identity = [], [], []
    for k in sorted(keys):
        if k in IDENTITY_ONLY:
            identity.append(k)
            continue
        if k in NO_READER:
            unused.append(k)
            continue
        if k in PYTHON_ONLY_ITEMS:
            python_only.append(k)
            continue
        parts = k.split(".")
        tail = parts[-2] if parts[-1].isdigit() else parts[-1]
        cpp_read = tail in words and k not in CPP_IGNORES and k not in DERIVED
        if cpp_read:
            continue
        pattern = _py_pattern(tail)
        if any(pattern.search(code) for code in readers):
            python_only.append(k)
        else:
            unused.append(k)
    return unused, python_only, identity


def main(dump_bin: str, out_dir: str) -> None:
    unused, python_only, identity = classify(dump_bin)
    out = Path(out_dir)
    (out / "constants_unused.txt").write_text("".join(f"{k}\n" for k in unused))
    (out / "constants_python_only.txt").write_text("".join(f"{k}\n" for k in python_only))
    (out / "constants_identity.txt").write_text("".join(f"{k}\n" for k in identity))
    (out / "constants_api_fixed.txt").write_text("".join(f"{k}\t{API_FIXED[k]}\n" for k in sorted(API_FIXED)))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
