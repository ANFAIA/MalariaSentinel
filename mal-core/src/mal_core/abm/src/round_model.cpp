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

TrainedRoundModel::TrainedRoundModel(RoundModelMeta meta) : meta_(std::move(meta)) {
    if (meta_.model_id.empty()) throw std::invalid_argument("round model: empty model_id");
    double rmax = 0.0;
    bool uses_d_near = false;
    for (const std::string& f : meta_.features) {
        if (!is_round_feature(f)) throw std::invalid_argument("round model: unknown feature '" + f + "'");
        const int ci = count_feature_index(f);
        if (ci >= 0) rmax = std::max(rmax, kRoundRadiiM[static_cast<size_t>(ci)]);
        if (f == "d_near") uses_d_near = true;
        if (f == "crowd") needs_crowd_ = true;
    }
    if (!(meta_.query_radius_m >= 50.0) || meta_.query_radius_m > kRoundMaxRadiusM) {
        throw std::invalid_argument("round model: query_radius_m must be in [50, 300]");
    }
    if (rmax > meta_.query_radius_m + 1e-9) {
        throw std::invalid_argument("round model: a count feature exceeds query_radius_m");
    }
    scan_radius_m_ = meta_.query_radius_m;
    // A model with no people feature at all (wind/animals only) scans nothing.
    if (rmax == 0.0 && !uses_d_near && !needs_crowd_) scan_radius_m_ = 0.0;
}

double TrainedRoundModel::q(const RoundContext& ctx) const {
    // Nobody to find: a model trained on arrangements WITH people must not invent a human round
    // (it extrapolates a small positive q far from every person).
    if (ctx.people == nullptr || ctx.people->n_people() == 0) return 0.0;
    RoundInputs in;
    compute_round_inputs(ctx.people, ctx.x, ctx.y, ctx.wind, ctx.animals_per_km2,
                         scan_radius_m_, needs_crowd_, in);
    return q_from_inputs(in);
}

LogisticRoundModel::LogisticRoundModel(Spec spec) : TrainedRoundModel(spec), spec_(std::move(spec)) {
    const size_t k = spec_.features.size();
    if (spec_.mean.size() != k || spec_.scale.size() != k || spec_.coef.size() != k) {
        throw std::invalid_argument("round model: mean, scale and coef must have one entry per feature");
    }
    if (!std::isfinite(spec_.intercept)) throw std::invalid_argument("round model: non-finite intercept");
    for (size_t i = 0; i < k; ++i) {
        if (!std::isfinite(spec_.mean[i]) || !std::isfinite(spec_.coef[i]) ||
            !(spec_.scale[i] > 0.0) || !std::isfinite(spec_.scale[i])) {
            throw std::invalid_argument("round model: non-finite or non-positive scale for '" +
                                        spec_.features[i] + "'");
        }
    }
}

double LogisticRoundModel::q_from_inputs(const RoundInputs& in) const {
    double z = spec_.intercept;
    for (size_t i = 0; i < spec_.features.size(); ++i) {
        const double f = round_feature_value(spec_.features[i], in, spec_.query_radius_m);
        z += spec_.coef[i] * (f - spec_.mean[i]) / spec_.scale[i];
    }
    return 1.0 / (1.0 + std::exp(-z));
}

TreeRoundModel::TreeRoundModel(Spec spec) : TrainedRoundModel(spec), spec_(std::move(spec)) {
    const size_t n = spec_.feature.size();
    if (n == 0 || spec_.left.size() != n || spec_.right.size() != n || spec_.threshold.size() != n ||
        spec_.value.size() != n) {
        throw std::invalid_argument("round model: the tree arrays must have one entry per node");
    }
    const int32_t nf = static_cast<int32_t>(spec_.features.size());
    for (size_t i = 0; i < n; ++i) {
        if (spec_.feature[i] < 0) {                       // leaf
            if (!(spec_.value[i] >= 0.0 && spec_.value[i] <= 1.0)) {
                throw std::invalid_argument("round model: a leaf value is not a probability");
            }
            continue;
        }
        if (spec_.feature[i] >= nf || !std::isfinite(spec_.threshold[i])) {
            throw std::invalid_argument("round model: a split names a feature or threshold that does not exist");
        }
        // Children come after their parent (a tree has no cycle): a topological order check.
        if (spec_.left[i] <= static_cast<int32_t>(i) || spec_.right[i] <= static_cast<int32_t>(i) ||
            spec_.left[i] >= static_cast<int32_t>(n) || spec_.right[i] >= static_cast<int32_t>(n)) {
            throw std::invalid_argument("round model: a child index is out of order or out of range");
        }
    }
}

double TreeRoundModel::q_from_inputs(const RoundInputs& in) const {
    // Only the features on the path are computed (a name lookup per node would cost more than the walk).
    int32_t node = 0;
    while (spec_.feature[static_cast<size_t>(node)] >= 0) {
        const size_t i = static_cast<size_t>(node);
        const double f = round_feature_value(spec_.features[static_cast<size_t>(spec_.feature[i])], in,
                                             spec_.query_radius_m);
        node = static_cast<float>(f) <= spec_.threshold[i] ? spec_.left[i] : spec_.right[i];
    }
    return spec_.value[static_cast<size_t>(node)];
}

namespace {

RoundModelMeta read_meta(const nlohmann::json& j, const std::string& family) {
    RoundModelMeta m;
    m.family = family;
    m.model_id = j.at("model_id").get<std::string>();
    m.species = j.at("species").get<std::string>();
    m.cascade_version = j.at("cascade_version").get<std::string>();
    m.cascade_hash = j.at("cascade_params_hash").get<std::string>();
    m.trained_heuristic_mode = j.at("heuristic_mode").get<std::string>();
    m.features = j.at("features").get<std::vector<std::string>>();
    m.query_radius_m = j.at("query_radius_m").get<double>();
    return m;
}

nlohmann::json parse_checked(const std::string& text) {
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
    return j;
}

}  // namespace

std::shared_ptr<LogisticRoundModel> LogisticRoundModel::from_json_text(const std::string& text) {
    const nlohmann::json j = parse_checked(text);
    if (j.value("family", "") != "logistic") throw std::invalid_argument("round model: family is not 'logistic'");
    Spec s;
    try {
        static_cast<RoundModelMeta&>(s) = read_meta(j, "logistic");
        s.mean = j.at("mean").get<std::vector<double>>();
        s.scale = j.at("scale").get<std::vector<double>>();
        s.coef = j.at("coef").get<std::vector<double>>();
        s.intercept = j.at("intercept").get<double>();
    } catch (const nlohmann::json::exception& e) {
        throw std::invalid_argument(std::string("round model: ") + e.what());
    }
    return std::make_shared<LogisticRoundModel>(std::move(s));
}

std::shared_ptr<TreeRoundModel> TreeRoundModel::from_json_text(const std::string& text) {
    const nlohmann::json j = parse_checked(text);
    if (j.value("family", "") != "tree") throw std::invalid_argument("round model: family is not 'tree'");
    Spec s;
    try {
        static_cast<RoundModelMeta&>(s) = read_meta(j, "tree");
        s.feature = j.at("node_feature").get<std::vector<int32_t>>();
        s.threshold = j.at("node_threshold").get<std::vector<double>>();
        s.left = j.at("node_left").get<std::vector<int32_t>>();
        s.right = j.at("node_right").get<std::vector<int32_t>>();
        s.value = j.at("node_value").get<std::vector<double>>();
    } catch (const nlohmann::json::exception& e) {
        throw std::invalid_argument(std::string("round model: ") + e.what());
    }
    return std::make_shared<TreeRoundModel>(std::move(s));
}

std::shared_ptr<TrainedRoundModel> TrainedRoundModel::from_json_text(const std::string& text) {
    const std::string family = parse_checked(text).value("family", "");
    if (family == "logistic") return LogisticRoundModel::from_json_text(text);
    if (family == "tree") return TreeRoundModel::from_json_text(text);
    throw std::invalid_argument("round model: family '" + family +
                                "' is not implemented in the engine (only 'logistic' and 'tree', decision D-B)");
}

std::shared_ptr<TrainedRoundModel> TrainedRoundModel::from_file(const std::string& path) {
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
