// SPDX-License-Identifier: MIT
// state_internal.hpp — helpers shared by the translation units of the state API (not part of the public header).
#pragma once

#include <string>

#include "mal_abm_fast/state_api.hpp"

namespace mal_abm_fast::state {

SwarmSizeLaw swarm_law_of(const MatingCfg& mc);
void regenerate_swarm_field_if_changed(CoordinatorModel& coord, MosquitoSubmodel& sub, const MatingCfg& mc);
ModelConfig pristine_config();

}  // namespace mal_abm_fast::state
