// SPDX-License-Identifier: MIT
// host_cascade.hpp — Perception cascade and emergent movement of the female
// (plan individualization-and-movement, §4 and §5, Paso 5).
//
// Replaces the per-cell attraction field of the previous version. The female has
// a continuous metric position and senses the NEAREST PERSON through bands of
// distance taken from `species.<row>`:
//
//   EXPLORATION  no stimulus: correlated random walk (+ casting across the
//                wind), steps inside the exploration disk
//   ACTIVATION   a person within co2_activation_radius_m: CO2 activates her,
//                she orients upwind (no direction without wind)
//   PLUME        within olfactory_radius_m: optomotor anemotaxis towards the
//                source with intermittent casting; micro-step dt_olfactory_s
//   VISUAL       within visual_radius_m: fine micro-step dt_terminal_s
//   CONTACT      within terminal_radius_m, then the landing gate
//                (v < landing_speed_mm_s held landing_speed_hold_s)
//
// Entering a band is decided on d_min, the minimum distance of the SWEPT
// SEGMENT to the person, never on the end point of the step, and a step never
// exceeds the radius of the next band (the step is truncated where the band
// is entered). The day is bounded by a flight-time budget (consumable per
// day, not per phase) and by the daily path length daily_move_capacity_m.
//
// Paso 8c (plan §4.1): the male swarm is a SECOND SOURCE of stimulus next to the
// people, with three bands of its own (olfactory 30 m, visual 10 m, capture 5 m;
// all [EP]: no study measures the distance from which a female detects a swarm).
// People and swarm compete by DEPTH of band (contact > visual > olfactory > CO2
// > nothing); on a tie of band a roulette w_i / sum(w) decides (a person weighs
// pref.human, a swarm w_swarm x (M/ref)^beta). Only a female that is not
// inseminated, in the swarm window, has a swarm among her candidates (see
// SwarmStimulus); without a stimulus the flight is the one of Paso 5, bit by bit.
#pragma once

#include <array>
#include <cstdint>
#include <string>

#include <vector>

#include "human_state.hpp"
#include "prng.hpp"
#include "species.hpp"
#include "swarm_site_field.hpp"

namespace mal_abm_fast {

enum class CascadeStage : uint8_t {
    NONE        = 0,
    EXPLORATION = 1,
    ACTIVATION  = 2,
    PLUME       = 3,
    VISUAL      = 4,
    CONTACT     = 5,
    LANDED      = 6,
};

const char* cascade_stage_name(CascadeStage s);

/// Everything the cascade reads from model_constants.yaml, resolved for one
/// species (`species.<row>` + `integration:`).
struct CascadeParams {
    double co2_activation_radius_m = 0.0;
    double olfactory_radius_m = 0.0;
    double visual_radius_m = 0.0;
    double terminal_radius_m = 0.0;
    double flight_speed_ms = 0.0;
    double exploration_range_m = 0.0;
    double exploration_step_m = 0.0;
    double exploration_step_correlation = 0.0;
    double casting_probability = 0.0;
    double casting_angle_deg = 0.0;
    double plume_memory_s = 0.0;
    double anemotaxis_deviation_deg = 0.0;
    double wind_block_threshold_ms = 0.0;
    double daily_move_capacity_m = 0.0;
    double directed_flight_budget_h = 0.0;
    double dt_terminal_s = 0.0;
    double dt_olfactory_s = 0.0;
    double landing_speed_mm_s = 0.0;
    double landing_speed_hold_s = 0.0;
    std::array<double, 4> phase_duration_hours{};   // [DAY, EVENING, NIGHT, DAWN]
    std::array<double, 4> activity_weights{};       // [DAY, EVENING, NIGHT, DAWN]

    /// Resolve the row of `id`. The species row wins over `integration:` for
    /// plume_memory_s and directed_flight_budget_h (plan §12 duplication rule).
    static CascadeParams for_species(MosquitoSpeciesId id);

    /// Scenario overrides (plan 13.2): set the cascade key `name` to `value`.
    /// Returns false for a name that is not an overridable cascade key.
    /// Throws std::invalid_argument when the result breaks an invariant
    /// (radii must nest: terminal < visual < olfactory <= co2_activation; equal radii mean an empty ACTIVATION band).
    bool apply_override(const std::string& name, double value);
    static bool is_overridable(const std::string& name);

    /// Seconds of directed flight a phase may use: its share of the daily
    /// budget by activity weight, never more than the phase itself lasts.
    double phase_flight_seconds(int phase) const;
};

/// Horizontal wind at the mosquito (m/s); (0, 0) = no wind field.
struct WindSample {
    double u = 0.0;   // east
    double v = 0.0;   // north
};

/// Index of the EVENING phase in [DAY, EVENING, NIGHT, DAWN]: the one that holds the
/// swarm window (5-33 min after sunset, plan §8.1).
inline constexpr int kEveningPhase = 1;

/// The swarm as a source of stimulus (plan §4.1, Paso 8c). Passed to `fly_phase`
/// only for a female that is a candidate of the swarm (not inseminated); the
/// stimulus is active only in the phase that holds the swarm window.
struct SwarmStimulus {
    const SwarmSiteField* field = nullptr;   ///< the static field of sites (nullptr or empty: no swarm)
    double olfactory_radius_m = 0.0;         ///< `mating.swarm_olfactory_radius_m` [EP]
    double visual_radius_m = 0.0;            ///< `mating.swarm_visual_radius_m` [EP]
    double capture_radius_m = 0.0;           ///< `mating.swarm_capture_radius_m` [EP]: arrival = presence
    double weight = 0.0;                     ///< w_swarm = `mating.swarm_attraction_weight` [EP]
    double size_exponent = 0.0;              ///< beta = `mating.swarm_attraction_size_exponent` [EP]
    double reference_size = 1.0;             ///< `mating.male_swarm_reference_size`
    const std::vector<int64_t>* sizes = nullptr;   ///< M(s) per site index; nullptr = factor 1
    /// Males (loose or in a site) of each site index tonight, and the capacity K(s) of each: a site with
    /// occupancy >= capacity is NO stimulus (the males' swarm-only flight; the females are not limited).
    /// nullptr = no capacity rule (the females' stimulus).
    const std::vector<int64_t>* occupancy = nullptr;
    const std::vector<int64_t>* capacity = nullptr;
    double person_weight = 1.0;              ///< pref.human of the species (the person's side of the roulette)
    int    window_phase = kEveningPhase;                 ///< TimePhase that holds the swarm window (EVENING)
    bool   swarm_only = false;               ///< ignore the people (a female without a human round, mode `approx`)

    bool usable() const { return field != nullptr && !field->empty() && weight > 0.0; }
    /// w_swarm x (M(s)/ref)^beta for the site of this index.
    double site_weight(size_t k) const;
};

/// State of one female's flight during one day.
struct FlightState {
    double x = 0.0;
    double y = 0.0;
    double heading = 0.0;          // rad, 0 = east, counter-clockwise
    bool   has_heading = false;
    double path_used_m = 0.0;      // path length flown today
    double flight_used_s = 0.0;    // flight time used today
    int64_t locked_person = -1;    // person being tracked inside the olfactory band
    int32_t locked_site = -1;      // swarm site (index in the field) being tracked, Paso 8c
    CascadeStage stage = CascadeStage::NONE;   // highest stage reached
};

struct PhaseOutcome {
    bool     landed = false;
    int64_t  person = -1;          // the person she landed on
    int64_t  micro_ticks = 0;      // olfactory + terminal ticks spent (cost accounting)
    int32_t  swarm_site = -1;      // Paso 8c: index of the site whose capture disc she reached, -1 = none
};

/// Fly ONE phase: at most `params.phase_flight_seconds(phase)` of flight and
/// the path left of the day. Moves `fs`; returns whether she landed on a
/// person. `width_m`/`height_m` bound the AOI (the walk reflects nowhere: it
/// stops at the border). Deterministic given `rng`. `swarm` (Paso 8c) adds the
/// swarm as a source of stimulus in the phase `swarm->window_phase`; reaching its
/// capture disc ends the phase (`PhaseOutcome::swarm_site`).
PhaseOutcome fly_phase(const CascadeParams& params,
                       const HumanCompartmentGrid& humans,
                       FlightState& fs, int phase,
                       const WindSample& wind,
                       double width_m, double height_m, Prng& rng,
                       const SwarmStimulus* swarm = nullptr);

}  // namespace mal_abm_fast
