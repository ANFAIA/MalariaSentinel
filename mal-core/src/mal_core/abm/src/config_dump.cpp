// SPDX-License-Identifier: MIT
// config_dump — dump the parsed model constants (plan constants-yaml
// test 4 / parity). Prints a flat JSON mapping "dotted.key" -> value; the
// Python parity test compares key-by-key (tolerance 1e-9) against the
// mal_core.habitat.config dump of the SAME file.
//
//   config_dump --yaml <path>     # dump the given file
//   config_dump                   # dump the resolved default path
#include <cstdio>
#include <iostream>
#include <string>

#include <nlohmann/json.hpp>

#include "mal_abm_fast/config_json.hpp"


int main(int argc, char** argv) {
    std::string path;
    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--yaml" && i + 1 < argc) {
            path = argv[++i];
        } else if (arg == "--help" || arg == "-h") {
            std::cout << "usage: config_dump [--yaml <model_constants.yaml>]"
                      << "\n";
            return 0;
        }
    }
    try {
        const auto cfg = path.empty()
                             ? mal_abm_fast::load_config()
                             : mal_abm_fast::parse_config_file(path);
        ::nlohmann::json out = mal_abm_fast::config_to_json(cfg);
        std::cout << out.dump() << "\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "config_dump: " << e.what() << "\n";
        return 1;
    }
}
