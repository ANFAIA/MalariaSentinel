// SPDX-License-Identifier: MIT
// round_model.cpp — inputs of q, the cascade hash and the logistic model of the
// calibration package (plan individualization-calibracion-picaduras, stage C2).
#include "mal_abm_fast/round_model.hpp"

#include <algorithm>
#include <cmath>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <sstream>

#include <nlohmann/json.hpp>

#include "mal_abm_fast/human_state.hpp"

namespace mal_abm_fast {

void compute_round_inputs(const HumanCompartmentGrid* people, double x, double y,
                          const WindSample& wind, double animals_per_km2,
                          double scan_radius_m, bool want_crowd, RoundInputs& out)
{
    out = RoundInputs{};
    out.wind_u = static_cast<float>(wind.u);
    out.wind_v = static_cast<float>(wind.v);
    out.animals_per_km2 = static_cast<float>(animals_per_km2);
    if (people == nullptr || !people->has_spatial_index()) return;
    double radii[kRoundRadiiM.size()];
    size_t nr = 0;
    for (const double r : kRoundRadiiM) {
        if (r <= scan_radius_m + 1e-9) radii[nr++] = r;
    }
    if (nr == 0) return;
    HumanCompartmentGrid::LocalPeople lp;
    people->local_people(x, y, radii, nr, want_crowd ? kRoundCrowdRadiusM : 0.0, lp);
    for (size_t i = 0; i < nr; ++i) out.n[i] = static_cast<int32_t>(lp.counts[i]);
    out.d_nearest_m = static_cast<float>(lp.d_nearest_m);
    out.crowd = lp.crowd_occupied_bins > 0
        ? static_cast<float>(static_cast<double>(lp.crowd_people) /
                             static_cast<double>(lp.crowd_occupied_bins))
        : 0.0f;
}

namespace {

// "ln_n_<r>" -> index into kRoundRadiiM, or -1.
int count_feature_index(const std::string& name) {
    if (name.rfind("ln_n_", 0) != 0) return -1;
    const std::string tail = name.substr(5);
    for (size_t i = 0; i < kRoundRadiiM.size(); ++i) {
        std::ostringstream os;
        os << static_cast<int>(kRoundRadiiM[i]);
        if (os.str() == tail) return static_cast<int>(i);
    }
    return -1;
}

}  // namespace

bool is_round_feature(const std::string& name) {
    return count_feature_index(name) >= 0 || name == "d_near" || name == "crowd" ||
           name == "wind_u" || name == "wind_v" || name == "wind_speed" ||
           name == "ln_animals";
}

double round_feature_value(const std::string& name, const RoundInputs& in, double query_radius_m) {
    const int ci = count_feature_index(name);
    if (ci >= 0) return std::log1p(static_cast<double>(in.n[static_cast<size_t>(ci)]));
    if (name == "d_near") {
        const double d = in.d_nearest_m < 0.0f ? query_radius_m
                                               : std::min(static_cast<double>(in.d_nearest_m), query_radius_m);
        return d / query_radius_m;
    }
    if (name == "crowd") return static_cast<double>(in.crowd);
    if (name == "wind_u") return static_cast<double>(in.wind_u);
    if (name == "wind_v") return static_cast<double>(in.wind_v);
    if (name == "wind_speed") return std::hypot(static_cast<double>(in.wind_u), static_cast<double>(in.wind_v));
    if (name == "ln_animals") return std::log1p(std::max(0.0, static_cast<double>(in.animals_per_km2)));
    throw std::invalid_argument("unknown round-model feature '" + name + "'");
}

std::string cascade_params_hash(const CascadeParams& p) {
    uint64_t h = 1469598103934665603ULL;   // FNV-1a
    auto mix = [&](double v) {
        uint64_t bits = 0;
        std::memcpy(&bits, &v, sizeof bits);
        for (int b = 0; b < 8; ++b) {
            h ^= (bits >> (8 * b)) & 0xFFu;
            h *= 1099511628211ULL;
        }
    };
    for (const double v : {p.co2_activation_radius_m, p.olfactory_radius_m, p.visual_radius_m,
                           p.terminal_radius_m, p.flight_speed_ms, p.exploration_range_m,
                           p.exploration_step_m, p.exploration_step_correlation,
                           p.casting_probability, p.casting_angle_deg, p.plume_memory_s,
                           p.anemotaxis_deviation_deg, p.wind_block_threshold_ms,
                           p.daily_move_capacity_m, p.directed_flight_budget_h, p.dt_terminal_s,
                           p.dt_olfactory_s, p.landing_speed_mm_s, p.landing_speed_hold_s}) {
        mix(v);
    }
    for (const double v : p.phase_duration_hours) mix(v);
    for (const double v : p.activity_weights) mix(v);
    std::ostringstream os;
    os << std::hex << std::setw(16) << std::setfill('0') << h;
    return os.str();
}

LogisticRoundModel::LogisticRoundModel(Spec spec) : spec_(std::move(spec)) {
    const size_t k = spec_.features.size();
    if (spec_.model_id.empty()) throw std::invalid_argument("round model: empty model_id");
    if (spec_.mean.size() != k || spec_.scale.size() != k || spec_.coef.size() != k) {
        throw std::invalid_argument("round model: mean, scale and coef must have one entry per feature");
    }
    if (!std::isfinite(spec_.intercept)) throw std::invalid_argument("round model: non-finite intercept");
    double rmax = 0.0;
    bool uses_d_near = false;
    for (size_t i = 0; i < k; ++i) {
        if (!is_round_feature(spec_.features[i])) {
            throw std::invalid_argument("round model: unknown feature '" + spec_.features[i] + "'");
        }
        if (!std::isfinite(spec_.mean[i]) || !std::isfinite(spec_.coef[i]) ||
            !(spec_.scale[i] > 0.0) || !std::isfinite(spec_.scale[i])) {
            throw std::invalid_argument("round model: non-finite or non-positive scale for '" +
                                        spec_.features[i] + "'");
        }
        const int ci = count_feature_index(spec_.features[i]);
        if (ci >= 0) rmax = std::max(rmax, kRoundRadiiM[static_cast<size_t>(ci)]);
        if (spec_.features[i] == "d_near") uses_d_near = true;
        if (spec_.features[i] == "crowd") needs_crowd_ = true;
    }
    if (!(spec_.query_radius_m >= 50.0) || spec_.query_radius_m > kRoundMaxRadiusM) {
        throw std::invalid_argument("round model: query_radius_m must be in [50, 300]");
    }
    if (rmax > spec_.query_radius_m + 1e-9) {
        throw std::invalid_argument("round model: a count feature exceeds query_radius_m");
    }
    scan_radius_m_ = spec_.query_radius_m;
    // A model with no people feature at all (wind/animals only) scans nothing.
    if (rmax == 0.0 && !uses_d_near && !needs_crowd_) scan_radius_m_ = 0.0;
}

double LogisticRoundModel::q_from_inputs(const RoundInputs& in) const {
    double z = spec_.intercept;
    for (size_t i = 0; i < spec_.features.size(); ++i) {
        const double f = round_feature_value(spec_.features[i], in, spec_.query_radius_m);
        z += spec_.coef[i] * (f - spec_.mean[i]) / spec_.scale[i];
    }
    return 1.0 / (1.0 + std::exp(-z));
}

double LogisticRoundModel::q(const RoundContext& ctx) const {
    RoundInputs in;
    compute_round_inputs(ctx.people, ctx.x, ctx.y, ctx.wind, ctx.animals_per_km2,
                         scan_radius_m_, needs_crowd_, in);
    return q_from_inputs(in);
}

std::shared_ptr<LogisticRoundModel> LogisticRoundModel::from_json_text(const std::string& text) {
    nlohmann::json j;
    try {
        j = nlohmann::json::parse(text);
    } catch (const std::exception& e) {
        throw std::invalid_argument(std::string("round model: invalid JSON: ") + e.what());
    }
    if (j.value("schema", "") != "malaria-sentinel.round-model") {
        throw std::invalid_argument("round model: schema must be 'malaria-sentinel.round-model'");
    }
    if (j.value("schema_version", 0) != 1) {
        throw std::invalid_argument("round model: unsupported schema_version (expected 1)");
    }
    if (j.value("family", "") != "logistic") {
        throw std::invalid_argument("round model: family '" + j.value("family", "") +
                                    "' is not implemented in the engine (only 'logistic', decision D-B)");
    }
    Spec s;
    try {
        s.model_id = j.at("model_id").get<std::string>();
        s.species = j.at("species").get<std::string>();
        s.cascade_version = j.at("cascade_version").get<std::string>();
        s.cascade_hash = j.at("cascade_params_hash").get<std::string>();
        s.trained_heuristic_mode = j.at("heuristic_mode").get<std::string>();
        s.features = j.at("features").get<std::vector<std::string>>();
        s.mean = j.at("mean").get<std::vector<double>>();
        s.scale = j.at("scale").get<std::vector<double>>();
        s.coef = j.at("coef").get<std::vector<double>>();
        s.intercept = j.at("intercept").get<double>();
        s.query_radius_m = j.at("query_radius_m").get<double>();
    } catch (const nlohmann::json::exception& e) {
        throw std::invalid_argument(std::string("round model: ") + e.what());
    }
    return std::make_shared<LogisticRoundModel>(std::move(s));
}

std::shared_ptr<LogisticRoundModel> LogisticRoundModel::from_file(const std::string& path) {
    std::ifstream f(path);
    if (!f.is_open()) throw std::runtime_error("round model: cannot open '" + path + "'");
    std::stringstream ss;
    ss << f.rdbuf();
    try {
        return from_json_text(ss.str());
    } catch (const std::invalid_argument& e) {
        throw std::invalid_argument(std::string(e.what()) + " (file " + path + ")");
    }
}

}  // namespace mal_abm_fast
