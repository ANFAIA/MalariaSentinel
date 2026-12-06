// SPDX-License-Identifier: MIT
// round_model.hpp — Phase 1 of the non-human biting mechanism: "will there be a
// human round today?" (plan individualization-calibracion-picaduras, sections 3, 5, 6).
//
// Two implementations are planned, and only these two:
//
//   oracle  the full perception cascade decides the human round; the engine also
//           records the reference truth. Expensive (L12): calibration only, never
//           for field-size scenarios. Complete in stage C1.
//   approx  a trained model q(x) in [0, 1]: the female has a human round when
//           U < q. The model comes from the calibration package (stage C2), which
//           does not exist yet. In C1 this file only fixes the SEAM: the
//           interface of q and the registration point. `approx` WITHOUT a
//           registered model is an explicit error (never a made-up q), and the
//           default mode of the YAML is therefore "oracle" until C2 restores
//           "approx" (PLAN-DEVIATION; decision 19 asks for approx by default).
//
// Seam for individualization-paso-2d.md (phase 2, mobility): the people MOVE by
// phase and the spatial index is rebuilt in every phase. Both implementations
// must read the index of the PHASE IN COURSE, not the home one. The context
// below carries the index it must query (`people`); MosquitoSubmodel::
// round_people_index() is the single place that chooses it. With the mobility on
// (F2) the grid it returns IS rebuilt in place by `set_phase`, so it is always the
// index of the phase in course; a round (oracle or approx) reads it at the start of
// the day, which is phase DAY.
#pragma once

#include <stdexcept>
#include <string>

#include "mal_abm_fast/host_cascade.hpp"
#include "mal_abm_fast/species.hpp"

namespace mal_abm_fast {

class HumanCompartmentGrid;

/// `host_seeking.heuristic_mode`.
enum class HeuristicMode : uint8_t {
    APPROX = 0,
    ORACLE = 1,
};

inline const char* heuristic_mode_name(HeuristicMode m) {
    return m == HeuristicMode::ORACLE ? "oracle" : "approx";
}

inline HeuristicMode parse_heuristic_mode(const std::string& s) {
    if (s == "oracle") return HeuristicMode::ORACLE;
    if (s == "approx") return HeuristicMode::APPROX;
    throw std::invalid_argument(
        "host_seeking.heuristic_mode must be 'approx' or 'oracle', got '" + s + "'");
}

/// Version of the perception cascade, written to the run manifest next to the
/// mode and the seeds (plan section 6, point 10: a trained q is valid for ONE
/// cascade; if it changes, the package is run again). Bump it whenever the
/// behaviour of fly_phase / CascadeParams changes.
inline constexpr const char* kCascadeVersion = "cascade-paso8c-v1";
/// The cascade over MOVING people (daily mobility, individualization-paso-2d): the
/// result of the same cascade differs, so a q trained with fixed people is not
/// valid. Runs with the mechanism off keep `kCascadeVersion`.
inline constexpr const char* kCascadeVersionMobility = "cascade-paso8c-v1+mobility-2d";

/// What q may read: the female's position at the start of the round, the people
/// of the phase in course, the local wind and the animal density (the two
/// candidate variables of section 6, point 3: each one enters or not).
struct RoundContext {
    double x = 0.0;                              ///< metric position of the female
    double y = 0.0;
    MosquitoSpeciesId species = MosquitoSpeciesId::ANOPHELES_COLUZZII;
    const HumanCompartmentGrid* people = nullptr;///< index of the PHASE IN COURSE (2d seam)
    WindSample wind;                             ///< wind at the female (0 = none)
    double animals_per_km2 = 0.0;                ///< single animal number of the cell (S3)
};

/// q(x): probability that the full cascade, with no animals, ends on a person,
/// from the position and the local arrangement of people. Probability, not class,
/// trained with log-loss (D-D); there is no threshold. Implementations are
/// immutable and thread-safe: q is called from the parallel flight pass.
class RoundModel {
public:
    virtual ~RoundModel() = default;
    /// Probability in [0, 1] (the engine clamps it).
    virtual double q(const RoundContext& ctx) const = 0;
    /// Identifier written to the run manifest (model family, training version).
    virtual std::string version() const = 0;
};

}  // namespace mal_abm_fast
