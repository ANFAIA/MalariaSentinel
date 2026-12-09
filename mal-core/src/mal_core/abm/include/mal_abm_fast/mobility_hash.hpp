// SPDX-License-Identifier: MIT
// mobility_hash.hpp — Daily mobility of people: pure functions of
// (seed, human_id, phase, day, sex). Plan individualization-paso-2d (§4.1,
// §4.3, §4.4); the plan is the reference for every value and formula here.
//
//   * `u01` is the single hash every draw comes from: no `Prng` stream is
//     involved, so the result never depends on insertion order, on the number
//     of threads or on how many people exist (cases B and F).
//   * the sex, the displacement, the daily "who is out" mask and the
//     "indoors" bit are pure functions of that hash. Nothing is stored per
//     person except the sex (`HumanSoA::male`) and the indoor byte.
//   * the mechanism is a two-state one (home / home + displacement) with no
//     paths: a person is at home or at `home + o_i` for a whole phase.
//
// Phase order is DAY, EVENING, NIGHT, DAWN (the order of `activity_weights`);
// sex index 0 = female, 1 = male. Values come from `mobility:` in
// model_constants.yaml: Odero 2024 (Malar J 23:66) [P], Hast 2019 (Int J
// Health Geogr 18:19) [P]/[I], Searle 2017 (R Soc Open Sci 4:170046) [P]/[I];
// the destination is a prior to calibrate (D-2).
#pragma once

#include <cmath>
#include <cstdint>
#include <utility>

#include "config.hpp"
#include "prng.hpp"

namespace mal_abm_fast {

/// Salts of the hash, one per kind of draw (ASCII `ROUTINE1`, `SEX_0001`,
/// `OUTMASK1`, `INDOOR01`; plan §4.1).
inline constexpr uint64_t SALT_ROUTINE = 0x524F5554494E4531ULL;
inline constexpr uint64_t SALT_SEX     = 0x5345585F30303031ULL;
inline constexpr uint64_t SALT_OUT     = 0x4F55544D41534B31ULL;
inline constexpr uint64_t SALT_INDOOR  = 0x494E444F4F523031ULL;

inline constexpr int kMobilityPhases = 4;  // DAY, EVENING, NIGHT, DAWN

/// Runtime form of `mobility:` (floats, as in the plan §4.7). The default is
/// the mechanism OFF: no one is ever away and nobody is counted indoors;
/// `male_fraction_default` keeps the YAML value (0.50 [EP]) so a population
/// built without WorldPop data is not entirely of one sex.
/// PLAN-DEVIATION: this 0.5f is a compiled copy of the YAML default, only for a grid
/// that never receives `set_mobility` (unit-test fixtures); the engine always sets
/// the YAML value, and the plan has no such struct default.
struct MobilityConfig {
    float out_radius_person_m   = 0.0f;
    float male_fraction_default = 0.5f;
    float out_fraction[kMobilityPhases][2] = {};  // [phase][sex]
    float indoor_fraction[kMobilityPhases] = {};

    /// True when the displacement can move anyone: R > 0 and at least one
    /// away fraction > 0 (§4.4, "Apagado").
    bool enabled() const {
        if (!(out_radius_person_m > 0.0f)) return false;
        for (int p = 0; p < kMobilityPhases; ++p) {
            if (out_fraction[p][0] > 0.0f || out_fraction[p][1] > 0.0f) return true;
        }
        return false;
    }
};

/// Copy the parsed YAML section (`ModelConfig::mobility`) into the runtime form.
inline MobilityConfig make_mobility_config(const MobilityCfg& c) {
    MobilityConfig m;
    m.out_radius_person_m   = static_cast<float>(c.out_radius_person_m);
    m.male_fraction_default = static_cast<float>(c.male_fraction_default);
    for (int p = 0; p < kMobilityPhases; ++p) {
        m.out_fraction[p][0] = static_cast<float>(c.out_fraction[static_cast<size_t>(p)][0]);
        m.out_fraction[p][1] = static_cast<float>(c.out_fraction[static_cast<size_t>(p)][1]);
        m.indoor_fraction[p] = static_cast<float>(c.indoor_fraction[static_cast<size_t>(p)]);
    }
    return m;
}

/// The common hash (plan §4.1):
///   st = seed ^ (uint64(human_id) * 0x9E3779B97F4A7C15) ^ salt
///             ^ (uint64(k + 1) * 0xBF58476D1CE4E5B9)
///   u01 = (splitmix64(st) >> 11) * 2^-53
/// One extraction per call; a pure function of its arguments.
inline double u01(uint64_t seed, int64_t human_id, uint64_t salt, uint64_t k) {
    uint64_t st = seed
                ^ (static_cast<uint64_t>(human_id) * 0x9E3779B97F4A7C15ULL)
                ^ salt
                ^ ((k + 1ULL) * 0xBF58476D1CE4E5B9ULL);
    return static_cast<double>(splitmix64(st) >> 11) * (1.0 / 9007199254740992.0);
}

/// Sex of a person: 1 (male) with probability `male_fraction` (the fraction
/// of its cell). `male` is the field name because in the mosquitoes `sex == 1`
/// means female (mosquito_submodel.cpp).
inline uint8_t male_of(uint64_t seed, int64_t human_id, double male_fraction) {
    return u01(seed, human_id, SALT_SEX, 0) < male_fraction ? 1 : 0;
}

/// Fixed displacement `o_i` of a person, uniform in the disc of radius `R`
/// (D-15 B): rho = R * sqrt(u1), theta = 2 pi u2 [A]. The same in every
/// phase and day (D-2 a).
inline std::pair<double, double> displacement_of(uint64_t seed, int64_t human_id, double radius_m) {
    const double u1 = u01(seed, human_id, SALT_ROUTINE, 0);
    const double u2 = u01(seed, human_id, SALT_ROUTINE, 1);
    const double rho = radius_m * std::sqrt(u1);
    const double theta = 2.0 * 3.14159265358979323846 * u2;
    return {rho * std::cos(theta), rho * std::sin(theta)};
}

/// Whether the person is away from home in phase `phase` of day `day`
/// (D-12 B: the day enters the hash, so who is out changes every day while
/// the destination does not). Always false with the mechanism off
/// (R = 0).
/// PLAN-DEVIATION: the plan says R = 0 switches the mechanism off but does not
/// say what `is_out` returns then; the literal reading is "nobody moves", so
/// `is_out` is false (otherwise a person would be "away" at distance zero and
/// would count as not indoors).
inline bool is_out_of(uint64_t seed, int64_t human_id, bool male, int phase, int64_t day,
                      const MobilityConfig& cfg) {
    if (!(cfg.out_radius_person_m > 0.0f)) return false;
    const double frac = static_cast<double>(cfg.out_fraction[phase][male ? 1 : 0]);
    return u01(seed, human_id, SALT_OUT,
               static_cast<uint64_t>(phase) + 4ULL * static_cast<uint64_t>(day)) < frac;
}

/// Reflection at the AOI border along one axis of length `L`:
/// x' = L - |L - (x mod 2L)|, with a positive modulus. A clamp would put all
/// the people at the border on the same coordinate.
inline double reflect_axis(double x, double length) {
    double m = std::fmod(x, 2.0 * length);
    if (m < 0.0) m += 2.0 * length;
    return length - std::fabs(length - m);
}

/// Position of a person in phase `phase` of day `day`: `home` if it is not
/// out, otherwise `reflect(home + o_i)` inside the [0, width) x [0, height)
/// rectangle (metres from the SW corner of the AOI). No water mask (R-4).
inline std::pair<float, float> position_of(uint64_t seed, int64_t human_id, bool male,
                                           float home_x, float home_y,
                                           double width_m, double height_m,
                                           int phase, int64_t day,
                                           const MobilityConfig& cfg) {
    if (!is_out_of(seed, human_id, male, phase, day, cfg)) return {home_x, home_y};
    const auto o = displacement_of(seed, human_id, static_cast<double>(cfg.out_radius_person_m));
    auto inside = [](double v, double length) {
        float f = static_cast<float>(reflect_axis(v, length));
        const float up = static_cast<float>(length);
        // PLAN-DEVIATION: the plan's reflection can return exactly L (x mod 2L == L),
        // which is outside [0, L) and would index a bin past the grid; the literal formula
        // is kept and the float is moved to the previous representable value below L.
        if (f >= up) f = std::nextafter(up, 0.0f);
        if (f < 0.0f) f = 0.0f;
        return f;
    };
    return {inside(static_cast<double>(home_x) + o.first, width_m),
            inside(static_cast<double>(home_y) + o.second, height_m)};
}

/// Whether the person is at home AND inside the dwelling in phase `phase` of
/// day `day` (D-14 A): quien está fuera cuenta 0; quien está en casa lo está
/// con probabilidad `indoor_fraction[phase]` (Odero 2024, fig. 5).
inline bool is_indoor_of(uint64_t seed, int64_t human_id, bool male, int phase, int64_t day,
                         const MobilityConfig& cfg) {
    if (is_out_of(seed, human_id, male, phase, day, cfg)) return false;
    return u01(seed, human_id, SALT_INDOOR,
               static_cast<uint64_t>(phase) + 4ULL * static_cast<uint64_t>(day))
           < static_cast<double>(cfg.indoor_fraction[phase]);
}

}  // namespace mal_abm_fast
