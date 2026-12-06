// SPDX-License-Identifier: MIT
// animal_feeding.hpp — Non-human bites: the pure rules of the two-phase
// mechanism (plan individualization-calibracion-picaduras, section 3 and D-E, D-F).
//
// A host-seeking female spends her day in two phases:
//
//   Phase 1  "is there a human round?": the full cascade (heuristic_mode =
//            oracle) or the trained model q (approx).
//   Phase 2  only with a human round: with probability P_c = min(1, P_animal * m_c)
//            she jumps to an animal and feeds on it (HostType::OTHER); otherwise
//            the cascade's person gets the meal.
//   D-F      no human round: she finds an animal in her cell with probability
//            1 - exp(-lambda), lambda = rho_cell * pi * R_a^2, and bites it.
//
// Everything here is a pure function of its arguments: the engine wiring (the
// streams, the landscape, the ledger) lives in mosquito_submodel.cpp, and the
// tests (test_animal_feeding.cpp) pin each rule on its own.
//
// Limitations of the plan (section 8 bis) that live in this file:
//   L2  animals have no individual position: the search is by cell, with no
//       distance and no wind.
//   L3  the animal density is static (host_static.nc does not change in time).
//   L4  every head weighs the same (S3) and the chicken dominates the count (S4).
//   L7  no feedback of the livestock on the mosquito population (Chan 2022 finds
//       more livestock with fewer mosquitoes; the model does not represent it).
//   L8  wildlife_host_proxy is an index in [0, 1], not a count: it is NOT summed.
#pragma once

#include <algorithm>
#include <cmath>

#include "mal_abm_fast/host_landscape.hpp"

namespace mal_abm_fast {

/// w_k: the weight of one head of ANY counted animal class (cattle, goats,
/// sheep, pigs, chickens) in the single animal number of a cell (decision 14,
/// assumption S3, limitation L4). There is no measured human:animal ratio for
/// goat, sheep, pig or chicken (D-E): any other weight would be a hypothesis
/// without a source. Pinned by test_animal_feeding.cpp. With w_k = 1 the chicken
/// (83.5 % of the heads of the calibration AOI, S4) dominates lambda in D-F.
inline constexpr double kAnimalHeadWeight = 1.0;

/// Animals of a cell, in heads: cattle + goats + sheep + pigs + chickens, each
/// weighted by kAnimalHeadWeight. `wildlife_proxy` is NOT counted (L8): it is a
/// habitat-suitability index in [0, 1], not a count; summing it would invent
/// animals (its share of the total would be 0.03 %).
inline double animal_heads(const HostCell& c) {
    return kAnimalHeadWeight *
           (static_cast<double>(c.cattle_present) + static_cast<double>(c.goats_present) +
            static_cast<double>(c.sheep_present) + static_cast<double>(c.pigs_present) +
            static_cast<double>(c.chickens_present));
}

/// rho_cell in animals per m^2 (heads of the cell over the cell area).
inline double animal_density_per_m2(double heads, double cell_area_m2) {
    return cell_area_m2 > 0.0 ? heads / cell_area_m2 : 0.0;
}

/// D-F: probability that a female with no people in reach finds an animal in
/// her cell, `1 - exp(-lambda)` with `lambda = rho * pi * R_a^2`.
///
/// ASSUMPTION S1 (limitation L1): a female that finds an animal BITES it
/// (probability 1). There is no datum of bite per encounter without people. The
/// risk is high where the density is high: in a cell of the median density of the
/// calibration AOI (816 heads per km^2, measured on host_static.nc) lambda is about
/// 6.4 and 1 - exp(-lambda) about 0.998 (the plan's example, lambda about 2.7 and
/// 0.93, corresponds to 344 heads per km^2: an inconsistency of the plan); if the
/// animal density is overestimated the model creates animals that do not exist and
/// overestimates her capacity to feed.
/// ASSUMPTION S2: R_a is 50 m (disc, no distance data for the simulated fauna;
/// Gillies and Wilkes 1972 give trap-capture ranges, not bite ranges; L5).
inline double animal_encounter_probability(double rho_per_m2, double search_radius_m) {
    constexpr double kPi = 3.14159265358979323846;
    const double lambda = rho_per_m2 * kPi * search_radius_m * search_radius_m;
    return lambda > 0.0 ? 1.0 - std::exp(-lambda) : 0.0;
}

/// D-E: the density multiplier of phase 2, `m_c = r_c / r_bar` with
/// `r_c = animals_c / people_c` (animals per person of the cell) and r_bar the
/// reference ratio of the calibration AOI (host_seeking.animal_ratio_reference).
///
/// A cell with no animals has m = 0: there is nothing to jump to, so a human
/// round is never split there.
///
/// PLAN-DEVIATION: a cell with animals and no people in the landscape has an
/// undefined r_c (the plan says it "does not apply": the multiplier is only used
/// with a human round). A human round can still exist there when a scenario
/// places a person in a cell whose host_static count is 0; the neutral multiplier
/// 1 is returned, so P_animal applies unmodulated.
inline double animal_multiplier(double heads, double people, double ratio_reference) {
    if (!(heads > 0.0)) return 0.0;
    if (!(people > 0.0) || !(ratio_reference > 0.0)) return 1.0;
    return (heads / people) / ratio_reference;
}

/// D-E: `P_c = min(1, P_animal * m_c)`, the probability that a human round is
/// split to an animal in phase 2 (linear with a cap, decision 12).
inline double animal_split_probability(double p_animal, double multiplier) {
    return std::min(1.0, std::max(0.0, p_animal * multiplier));
}

/// Offset of the jump towards the animal (decision 4, assumption S2): a point
/// uniform in the disc of radius `jump_radius_m`, `r = R * sqrt(U1)`,
/// `theta = 2 pi U2`. The radius is that of the jump, not that of the search of
/// people.
struct JumpOffset {
    double dx = 0.0;
    double dy = 0.0;
};

inline JumpOffset animal_jump_offset(double u1, double u2, double jump_radius_m) {
    constexpr double kTwoPi = 6.28318530717958647692;
    const double r = jump_radius_m * std::sqrt(u1);
    const double theta = kTwoPi * u2;
    return {r * std::cos(theta), r * std::sin(theta)};
}

}  // namespace mal_abm_fast
