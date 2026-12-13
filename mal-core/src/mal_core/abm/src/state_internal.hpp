// SPDX-License-Identifier: MIT
// state_internal.hpp — helpers shared by the translation units of the state API (not part of the public header).
#pragma once

#include <string>

#include "mal_abm_fast/state_api.hpp"

namespace mal_abm_fast::state {

/// Public vocabulary of the gonotrophic state (reading and editing orders).
const char* public_state(uint8_t s);
/// Cell [row, col] of a position under the API's definition (origin SW; north and west borders belong to the cell).
Json api_cell(const AOI& aoi, double x, double y);
/// A cell given by a caller: an array of two integers (WRONG_TYPE otherwise).
std::pair<int, int> cell_of_json(const Json& c);

SwarmSizeLaw swarm_law_of(const MatingCfg& mc);
void regenerate_swarm_field_if_changed(CoordinatorModel& coord, MosquitoSubmodel& sub, const MatingCfg& mc);
ModelConfig pristine_config();

}  // namespace mal_abm_fast::state
