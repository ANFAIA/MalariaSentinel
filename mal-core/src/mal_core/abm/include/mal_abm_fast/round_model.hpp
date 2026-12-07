// SPDX-License-Identifier: MIT
// round_model.hpp — Phase 1 of the non-human biting mechanism: "will there be a
// human round today?" (plan individualization-calibracion-picaduras, sections 3, 5, 6).
//
// Two implementations, and only these two:
//
//   oracle  the full perception cascade decides the human round; the engine also
//           records the reference truth. Expensive (L12): calibration only, never
//           for field-size scenarios.
//   approx  a trained model q(x) in [0, 1]: the female has a human round when
//           U < q. The model comes from the calibration package of stage C2
//           (mal_core.abm.calibration.q_package): `LogisticRoundModel`, a logistic
//           regression (decision D-B, default) loaded with `set_round_model` from a
//           file the package wrote. `approx` WITHOUT a registered model is an
//           explicit error (never a made-up q). `approx` is the default mode of the
//           YAML (decision 19).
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

#include <array>
#include <cstdint>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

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

// ---------------------------------------------------------------------------
// The inputs of q (plan section 6, point 3). RAW values, shared by the model and
// by the reference log of the oracle (the package trains on the same numbers the
// model will read: there is no second implementation of the features to keep in
// step). The transforms below turn them into the named features of a model.
// ---------------------------------------------------------------------------

/// The radii of D-A (m): people within each one are the base inputs.
inline constexpr std::array<double, 7> kRoundRadiiM = {50.0, 70.0, 100.0, 150.0, 200.0, 250.0, 300.0};
/// Radius of the disc over which the "local density in the bins" is read (m) [A].
inline constexpr double kRoundCrowdRadiusM = 100.0;
/// The largest radius of the vocabulary: the cap of `d_near`.
inline constexpr double kRoundMaxRadiusM = 300.0;

struct RoundInputs {
    std::array<int32_t, 7> n{};      ///< people within kRoundRadiiM[i] (0 beyond the radius scanned)
    float d_nearest_m = -1.0f;       ///< nearest person within the radius scanned, -1 = nobody
    float crowd = 0.0f;              ///< people per occupied index bin within kRoundCrowdRadiusM (0 if nobody)
    float wind_u = 0.0f;             ///< east (m/s)
    float wind_v = 0.0f;             ///< north (m/s)
    float animals_per_km2 = 0.0f;
};

/// Reads the inputs of q at (x, y): one scan of the people index up to
/// `scan_radius_m` (<= kRoundMaxRadiusM; the counts of larger radii stay 0).
/// `people` may be null (then only the wind and the animals are filled).
/// `want_crowd` also reads the bins of kRoundCrowdRadiusM (a scan of that disc).
void compute_round_inputs(const HumanCompartmentGrid* people, double x, double y,
                          const WindSample& wind, double animals_per_km2,
                          double scan_radius_m, bool want_crowd, RoundInputs& out);

/// The value of the feature called `name` ("ln_n_<r>", "d_near", "crowd",
/// "wind_u", "wind_v", "wind_speed", "ln_animals") from raw inputs; `d_near` is
/// the nearest distance capped at `query_radius_m` over it. Throws for an
/// unknown name.
double round_feature_value(const std::string& name, const RoundInputs& in, double query_radius_m);

/// True when `name` is a feature of the vocabulary.
bool is_round_feature(const std::string& name);

/// Hash of the parameters of the cascade of a run (every number of CascadeParams),
/// as 16 hex digits. The calibration package stores it with the trained model;
/// the engine refuses a model whose hash differs from the cascade it runs (a
/// trained q is valid for ONE cascade, plan section 6, point 10).
std::string cascade_params_hash(const CascadeParams& p);

/// What every trained model carries (the file written by the calibration package).
struct RoundModelMeta {
    std::string family;                      ///< "logistic" | "tree"
    std::string model_id;                    ///< version() = family + ":" + model_id
    std::string species;                     ///< `species.<row>` the model was trained for
    std::string cascade_version;             ///< kCascadeVersion[Mobility] it was trained under
    std::string cascade_hash;                ///< cascade_params_hash of that cascade
    std::string trained_heuristic_mode;      ///< mode of the training runs ("oracle")
    std::vector<std::string> features;
    double query_radius_m = kRoundMaxRadiusM;///< scan radius (the largest radius of the model)
};

/// A model loaded from the package's JSON (schema `malaria-sentinel.round-model`, version 1):
/// the people scan, the wind and the animal density are read once, and the family evaluates q.
class TrainedRoundModel : public RoundModel {
public:
    /// Reads and validates a file; the family decides the class (D-B: `logistic` is the default
    /// form, `tree` the small alternative). Throws std::invalid_argument / std::runtime_error.
    static std::shared_ptr<TrainedRoundModel> from_file(const std::string& path);
    static std::shared_ptr<TrainedRoundModel> from_json_text(const std::string& text);

    double q(const RoundContext& ctx) const final;
    /// q from raw inputs already read (the package's parity test uses it).
    virtual double q_from_inputs(const RoundInputs& in) const = 0;
    std::string version() const override { return meta_.family + ":" + meta_.model_id; }
    const RoundModelMeta& meta() const { return meta_; }

protected:
    explicit TrainedRoundModel(RoundModelMeta meta);
    RoundModelMeta meta_;
    double scan_radius_m_ = kRoundMaxRadiusM;
    bool needs_crowd_ = false;
};

/// Logistic regression q = sigmoid(b + sum_i w_i (f_i - mean_i) / scale_i) over named
/// features (decision D-B, the default form).
class LogisticRoundModel : public TrainedRoundModel {
public:
    struct Spec : RoundModelMeta {
        std::vector<double> mean, scale, coef;
        double intercept = 0.0;
    };
    explicit LogisticRoundModel(Spec spec);          ///< validates (throws std::invalid_argument)
    static std::shared_ptr<LogisticRoundModel> from_json_text(const std::string& text);
    double q_from_inputs(const RoundInputs& in) const override;
    const Spec& spec() const { return spec_; }

private:
    Spec spec_;
};

/// Small regression tree over named features (decision D-B, the alternative): `feature[i] < 0`
/// marks a leaf holding `value[i]`; otherwise go to `left[i]` when float(f) <= threshold[i]
/// (the comparison of scikit-learn, which casts X to float32), else to `right[i]`.
class TreeRoundModel : public TrainedRoundModel {
public:
    struct Spec : RoundModelMeta {
        std::vector<int32_t> feature, left, right;
        std::vector<double> threshold, value;
    };
    explicit TreeRoundModel(Spec spec);              ///< validates the tree (throws std::invalid_argument)
    static std::shared_ptr<TreeRoundModel> from_json_text(const std::string& text);
    double q_from_inputs(const RoundInputs& in) const override;
    const Spec& spec() const { return spec_; }

private:
    Spec spec_;
};

}  // namespace mal_abm_fast
