// SPDX-License-Identifier: MIT
// pool_oviposition.hpp — daily search of the gravid female without a target
// (plan charcas-individuales, TP §4, DIP §4 package E).
//
// Once a day, at the start of the site-search phase, the gravid female queries
// the WET pools within r_p of her position and draws ONE option among the
// pools and "none":
//
//   W_j = (w_type(j) / w_max) * exp(-d_j / s),  s = r_p / ln(1/edge_weight)
//   W_j = 0 when the salinity of the pool's cell >= salinity_hi_tol_ppt
//   W_0 = none_weight;   P(j) = W_j / (W_0 + sum_k W_k)
//
// A pool j* chosen => committed flight: she arrives the same day (the water
// state is not queried again) and the whole lot goes to j*. "None" => the
// nightly exploration (n = daily_move_capacity_m / exploration_step_m steps of
// exploration_step_m, correlated random walk, kept inside the disc of radius
// exploration_range_m centred where the night starts) and a new draw the next
// day from where she ended; after oviposition.timeout_days days of searching
// the batch is abandoned.
#pragma once

#include <array>
#include <cstdint>
#include <limits>
#include <string>
#include <vector>

#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/exploration.hpp"
#include "mal_abm_fast/pool_interfaces.hpp"
#include "mal_abm_fast/prng.hpp"

namespace mal_abm_fast {

/// "No target" marker of the search state.
inline constexpr uint32_t kNoPool = 0xFFFFFFFFu;

/// Everything the search reads from model_constants.yaml. No literals.
struct GravidSearchParams {
    double perception_radius_m = 0.0;   ///< r_p (oviposition.perception_radius_m)
    double edge_weight = 0.0;           ///< weight at r_p relative to distance 0
    double none_weight = 0.0;           ///< W_0
    int timeout_days = 0;               ///< oviposition.timeout_days
    double salinity_hi_tol_ppt = 0.0;   ///< species row: W_j = 0 at or above it
    double daily_move_capacity_m = 0.0; ///< species row
    double exploration_step_m = 0.0;    ///< species row
    double exploration_step_correlation = 0.0;  ///< species row
    /// species row: radius of the disc, centred where the night starts, that the
    /// nightly exploration cannot leave (TP section 4). 0 = unbounded.
    double exploration_range_m = 0.0;
    /// species.neutral.weights per PoolType (index = uint8_t(PoolType)).
    std::array<double, 5> type_weight{};
    double w_max = 0.0;                 ///< max of the five used weights

    /// Decay scale s = r_p / ln(1/edge_weight).
    double decay_scale_m() const;
    /// Steps of the nightly exploration, floor(daily_move_capacity_m / exploration_step_m).
    int exploration_steps() const;

    /// Resolve from the configuration and the species row `row_name`
    /// (empty = `species.default_species`).
    static GravidSearchParams from_config(const ModelConfig& cfg, const std::string& row_name = "");
};

/// Per-female search state (W2 stores it in the mosquito SoA).
struct GravidSearchState {
    int32_t days_searched = 0;          ///< days of search with no pool chosen so far
    uint32_t target_pool_id = kNoPool;  ///< chosen pool (kNoPool = none)
};

/// What the female did today.
struct GravidSearchOutcome {
    enum class Kind : uint8_t {
        Oviposited,   ///< a pool was chosen: she arrives today, `lot` goes to it
        Explored,     ///< "none": she explored; searches again tomorrow
        Abandoned,    ///< timeout reached after exploring: the batch is lost
    };
    Kind kind = Kind::Explored;
    bool arrives_today = false;
    uint32_t target_pool_id = kNoPool;
    Lot lot{};                          ///< valid when kind == Oviposited
};

/// Position and heading of the female; updated by the search.
using FemaleWalk = WalkState;

/// Normalised choice probabilities at a position (diagnostics and tests):
/// `ids` (ascending) and `p` (same order) of the candidate pools, plus `p_none`.
/// Pools with W_j = 0 (salinity) are listed with p = 0.
struct ChoiceProbabilities {
    std::vector<uint32_t> ids;
    std::vector<double> p;
    double p_none = 1.0;
};
ChoiceProbabilities gravid_choice_probabilities(const GravidSearchParams& prm, const IPoolWorld& world,
                                                double x, double y);

/// One day of search of a gravid female without a target.
///   * draws once (candidates ascending id, then "none"), consuming ONE
///     uniform of `rng` (plus the exploration draws on "none");
///   * chosen pool: `walk` moves to the pool, the outcome carries the Lot
///     {pool, day, eggs, is_eggs = true}, the state is reset;
///   * "none": `walk` explores n steps (clamped to [0,width) x [0,height) when
///     given), `state.days_searched` grows and, on reaching timeout_days, the
///     outcome is Abandoned and the state is reset.
GravidSearchOutcome gravid_search_day(const GravidSearchParams& prm, const IPoolWorld& world,
                                      GravidSearchState& state, FemaleWalk& walk, int day, float eggs,
                                      Prng& rng,
                                      double width_m = std::numeric_limits<double>::infinity(),
                                      double height_m = std::numeric_limits<double>::infinity());

}  // namespace mal_abm_fast
