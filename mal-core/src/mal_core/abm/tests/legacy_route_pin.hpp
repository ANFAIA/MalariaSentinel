// SPDX-License-Identifier: MIT
// legacy_route_pin.hpp — pins a test binary to the LEGACY patch route.
//
// W3 step 1 made `pools.enabled = true` the default. The tests that include
// this header were frozen on the legacy route (tiny fixtures, no 100 m
// class-fraction artefact, patch habitat gpkg). They keep running on it: at
// static-initialisation time the canonical constants are copied with
// `pools.enabled: false` into a temp file and `MAL_MODEL_CONSTANTS` points
// the engine at that copy. This header is removed together with the legacy
// code (next step of W3); do not add it to new tests.
#pragma once

#include <unistd.h>

#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <string>

#include "mal_abm_fast/config.hpp"

namespace legacy_route_pin {

inline bool pin_to_legacy_route() {
    namespace fs = std::filesystem;
    std::ifstream in(mal_abm_fast::resolve_config_path());
    if (!in.good()) return false;
    std::string text;
    std::string line;
    bool in_pools = false;
    bool pinned = false;
    while (std::getline(in, line)) {
        if (line.rfind("pools:", 0) == 0) {
            in_pools = true;
        } else if (in_pools && !line.empty() && line[0] != ' ' && line[0] != '#') {
            in_pools = false;
        }
        if (in_pools && !pinned && line.rfind("  enabled:", 0) == 0) {
            const auto at = line.find("true");
            if (at != std::string::npos) line.replace(at, 4, "false");
            pinned = true;
        }
        text += line + "\n";
    }
    if (!pinned) return false;
    const fs::path dir = fs::temp_directory_path() /
                         ("mal_abm_legacy_constants_" + std::to_string(::getpid()));
    fs::create_directories(dir);
    const fs::path dst = dir / "model_constants.yaml";
    {
        std::ofstream out(dst);
        out << text;
    }
    return ::setenv("MAL_MODEL_CONSTANTS", dst.c_str(), 1) == 0;
}

// Static initialisation runs before main(), so every test of the binary sees
// the pinned constants (gtest_discover_tests runs each test in its own
// process, which repeats the pin).
inline const bool kPinned = pin_to_legacy_route();

}  // namespace legacy_route_pin
