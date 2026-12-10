// SPDX-License-Identifier: MIT
#pragma once
#include <nlohmann/json.hpp>

#include "mal_abm_fast/config.hpp"

namespace mal_abm_fast {

/// The parsed constants as a flat "dotted.key" -> value JSON object.
::nlohmann::json config_to_json(const ModelConfig& cfg);

}  // namespace mal_abm_fast
