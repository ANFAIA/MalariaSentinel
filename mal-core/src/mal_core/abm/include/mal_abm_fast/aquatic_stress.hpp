// SPDX-License-Identifier: MIT
// aquatic_stress.hpp — reference form of the desiccation stressor.
//
//   desiccation_rate(int days_dry)  — grace period + exponential ramp on the
//       consecutive days a breeding pool has been dry. The pool code
//       (pool_aquatic.hpp) applies the same formula per pool; this function
//       is the reference the pool tests check it against.
//
// Retired with the legacy patch route (W3 step 2): washout_fraction (the
// rain loss is `rain_loss.*`, see pool_aquatic.hpp).
#pragma once

#include <algorithm>
#include <cmath>

#include "mal_abm_fast/config.hpp"

namespace mal_abm_fast {

// Values live in model_constants.yaml (aquatic_stress section); these
// wrappers read the load_config() singleton (plan constants-yaml §4).

inline float desiccation_rate(const int days_dry) {
    const auto& aq = load_config().aquatic_stress;
    const float grace = static_cast<float>(aq.desicc_grace_days);
    if (static_cast<float>(days_dry) <= grace) return 0.0f;
    const float past_grace = static_cast<float>(days_dry) - grace;
    const float ramp = 1.0f - std::exp(
        -static_cast<float>(aq.desicc_ramp_decay) * past_grace);
    return static_cast<float>(aq.desicc_base_daily) * ramp;
}

}  // namespace mal_abm_fast
