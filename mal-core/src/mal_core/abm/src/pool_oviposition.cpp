// SPDX-License-Identifier: MIT
// pool_oviposition.cpp — daily search of the gravid female (TP §4). See the header.
#include "mal_abm_fast/pool_oviposition.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

#include "mal_abm_fast/zone_id.hpp"

namespace mal_abm_fast {

namespace {

// PoolType -> habitat key of species.neutral.weights (DIP §2):
// Open->open_pluvial, Crop->crop_pluvial, Urban->urban_persistent,
// Surface->surface_persistent, Wetland->wetland_persistent.
// The engine stores those weights by ZoneId.
constexpr std::array<ZoneId, 5> kZoneOfPoolType = {
    ZoneId::OPEN_PLUVIAL,      // PoolType::Open
    ZoneId::CROP,              // PoolType::Crop
    ZoneId::URBAN_PERSISTENT,  // PoolType::Urban
    ZoneId::JRC_PERSISTENT,    // PoolType::Surface (surface_persistent)
    ZoneId::WETLAND,           // PoolType::Wetland (wetland_persistent)
};

}  // namespace

double GravidSearchParams::decay_scale_m() const {
    if (edge_weight >= 1.0) return std::numeric_limits<double>::infinity();   // no decay
    return perception_radius_m / std::log(1.0 / edge_weight);
}

int GravidSearchParams::exploration_steps() const {
    return static_cast<int>(std::floor(daily_move_capacity_m / exploration_step_m));
}

GravidSearchParams GravidSearchParams::from_config(const ModelConfig& cfg, const std::string& row_name) {
    GravidSearchParams p;
    const std::string& key = row_name.empty() ? cfg.species.default_species : row_name;
    const auto it = cfg.species.rows.find(key);
    if (it == cfg.species.rows.end()) {
        throw std::invalid_argument("GravidSearchParams: unknown species row '" + key + "'");
    }
    const SpeciesRow& row = it->second;
    p.perception_radius_m = cfg.oviposition.perception_radius_m;
    p.edge_weight = cfg.oviposition.edge_weight;
    p.none_weight = cfg.oviposition.none_weight;
    p.timeout_days = cfg.oviposition.timeout_days;
    p.salinity_hi_tol_ppt = row.salinity_hi_tol_ppt;
    p.daily_move_capacity_m = row.daily_move_capacity_m;
    p.exploration_step_m = row.exploration_step_m;
    p.exploration_step_correlation = row.exploration_step_correlation;
    p.exploration_range_m = row.exploration_range_m;
    p.w_max = 0.0;
    for (size_t t = 0; t < p.type_weight.size(); ++t) {
        p.type_weight[t] = cfg.species.neutral_weights[static_cast<size_t>(kZoneOfPoolType[t])];
        p.w_max = std::max(p.w_max, p.type_weight[t]);
    }
    if (!(p.perception_radius_m > 0.0) || !(p.edge_weight > 0.0) || !(p.none_weight > 0.0) ||
        !(p.w_max > 0.0) || !(p.exploration_step_m > 0.0) || p.timeout_days < 1) {
        throw std::invalid_argument("GravidSearchParams: oviposition / species keys out of range");
    }
    return p;
}

namespace {

// Weights W_j of the candidate pools (ascending id).
struct Weights {
    std::vector<uint32_t> ids;
    std::vector<double> w;
};

Weights candidate_weights(const GravidSearchParams& prm, const IPoolWorld& world, double x, double y) {
    Weights out;
    std::vector<uint32_t> cand;
    world.wet_pools_within(static_cast<float>(x), static_cast<float>(y),
                           static_cast<float>(prm.perception_radius_m), cand);
    const double s = prm.decay_scale_m();
    out.ids.reserve(cand.size());
    out.w.reserve(cand.size());
    for (const uint32_t id : cand) {
        const Pool& pl = world.pool(id);
        double w = 0.0;
        if (static_cast<double>(world.salinity_psu(id)) < prm.salinity_hi_tol_ppt) {
            const double d = std::hypot(static_cast<double>(pl.x) - x, static_cast<double>(pl.y) - y);
            w = (prm.type_weight[static_cast<size_t>(pl.type)] / prm.w_max) * std::exp(-d / s);
        }
        out.ids.push_back(id);
        out.w.push_back(w);
    }
    return out;
}

}  // namespace

ChoiceProbabilities gravid_choice_probabilities(const GravidSearchParams& prm, const IPoolWorld& world,
                                                double x, double y) {
    const Weights c = candidate_weights(prm, world, x, y);
    double total = prm.none_weight;
    for (const double w : c.w) total += w;
    ChoiceProbabilities r;
    r.ids = c.ids;
    r.p.reserve(c.w.size());
    for (const double w : c.w) r.p.push_back(w / total);
    r.p_none = prm.none_weight / total;
    return r;
}

GravidSearchOutcome gravid_search_day(const GravidSearchParams& prm, const IPoolWorld& world,
                                      GravidSearchState& state, FemaleWalk& walk, int day, float eggs,
                                      Prng& rng, double width_m, double height_m) {
    GravidSearchOutcome out;
    const Weights c = candidate_weights(prm, world, walk.x, walk.y);
    double total = prm.none_weight;
    for (const double w : c.w) total += w;

    // One draw per day: pools in ascending id, "none" last.
    const double u = rng.uniform_double() * total;
    double cum = 0.0;
    for (size_t k = 0; k < c.ids.size(); ++k) {
        cum += c.w[k];
        if (c.w[k] > 0.0 && u < cum) {
            const uint32_t id = c.ids[k];
            const Pool& pl = world.pool(id);
            walk.x = static_cast<double>(pl.x);
            walk.y = static_cast<double>(pl.y);
            out.kind = GravidSearchOutcome::Kind::Oviposited;
            out.arrives_today = true;
            out.target_pool_id = id;
            out.lot = Lot{id, day, eggs, true};
            state = GravidSearchState{};   // the batch is laid: search over
            return out;
        }
    }

    // "None": nightly exploration from where she is, search again tomorrow.
    const int n = prm.exploration_steps();
    const double x0 = walk.x;
    const double y0 = walk.y;
    for (int i = 0; i < n; ++i) {
        walk = explore_step(walk, prm.exploration_step_m, prm.exploration_step_correlation, rng);
        // The night stays inside the exploration disc: a step that leaves it
        // ends on its border (the heading is kept).
        if (prm.exploration_range_m > 0.0) {
            const double d = std::hypot(walk.x - x0, walk.y - y0);
            if (d > prm.exploration_range_m) {
                walk.x = x0 + (walk.x - x0) * prm.exploration_range_m / d;
                walk.y = y0 + (walk.y - y0) * prm.exploration_range_m / d;
            }
        }
        if (std::isfinite(width_m)) walk.x = std::clamp(walk.x, 0.0, std::nextafter(width_m, 0.0));
        if (std::isfinite(height_m)) walk.y = std::clamp(walk.y, 0.0, std::nextafter(height_m, 0.0));
    }
    state.target_pool_id = kNoPool;
    state.days_searched += 1;
    out.kind = GravidSearchOutcome::Kind::Explored;
    if (state.days_searched >= prm.timeout_days) {
        out.kind = GravidSearchOutcome::Kind::Abandoned;
        state = GravidSearchState{};
    }
    return out;
}

}  // namespace mal_abm_fast
