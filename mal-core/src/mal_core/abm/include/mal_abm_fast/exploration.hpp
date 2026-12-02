// SPDX-License-Identifier: MIT
// exploration.hpp — correlated random walk of the female, as pure functions
// (plan charcas-individuales, TP §4, DIP §4 package E).
//
// Extracted from the host cascade (`host_cascade.cpp::explore_step`), which
// keeps using `crw_heading` for the heading of its exploration step. The
// functions here know nothing about wind, bands, time budgets or the AOI
// border: those belong to the callers.
//
// HEADER-ONLY on purpose: `mal_abm_fast_core` (host_cascade.cpp) includes it,
// and the core library cannot link against `mal_pool_female` (which links the
// core). The draw order is exactly the one the cascade always had: ONE
// uniform per call, `lo + (hi - lo) * u` with lo = -pi, hi = pi.
#pragma once

#include <cmath>

#include "mal_abm_fast/prng.hpp"

namespace mal_abm_fast {

/// Position (local metres) and heading (rad, 0 = east, counter-clockwise) of a
/// walker. `has_heading` is false before the first step.
struct WalkState {
    double x = 0.0;
    double y = 0.0;
    double heading = 0.0;
    bool has_heading = false;
};

/// New heading of a correlated random walk: the previous heading blended with
/// a fresh uniform one in (-pi, pi) with weight `correlation` (the first step
/// has no previous heading and takes the fresh one). Consumes ONE uniform.
inline double crw_heading(double prev_heading, bool has_prev, double correlation, Prng& rng) {
    constexpr double kPi = 3.14159265358979323846;
    const double fresh = -kPi + (kPi - (-kPi)) * rng.uniform_double();
    if (has_prev) {
        const double c = correlation;
        return std::atan2(c * std::sin(prev_heading) + (1.0 - c) * std::sin(fresh),
                          c * std::cos(prev_heading) + (1.0 - c) * std::cos(fresh));
    }
    return fresh;
}

/// One correlated-random-walk step of `step_m` metres: (pos, heading) ->
/// (pos', heading'). Pure given `rng`; no clamping at the AOI border.
inline WalkState explore_step(const WalkState& s, double step_m, double correlation, Prng& rng) {
    WalkState n;
    n.heading = crw_heading(s.heading, s.has_heading, correlation, rng);
    n.has_heading = true;
    n.x = s.x + std::cos(n.heading) * step_m;
    n.y = s.y + std::sin(n.heading) * step_m;
    return n;
}

}  // namespace mal_abm_fast
