// SPDX-License-Identifier: MIT
// test_human_routines.cpp — daily mobility of people (plan
// individualization-paso-2d, F1): sex, fixed displacement, who is away per
// phase and day, and the indoor mask. Cases of section 7.2 of the plan:
// B, C, D, E, F, G, H, L, M, Q, R and S (F1), and A, I, J, K, N and P (F2:
// `set_phase`, the phase-major flight loop and the bite event position).
//
// The proportions are compared with the table of the plan at +-3 sigma of a
// binomial; the hash is deterministic, so a failure is a defect, not noise.
#include <gtest/gtest.h>

#include <netcdf.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <numeric>
#include <random>
#include <set>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

#include "mal_abm_fast/aoi.hpp"
#include "mal_abm_fast/bite_ledger.hpp"
#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/host_cascade.hpp"
#include "mal_abm_fast/host_landscape.hpp"
#include "mal_abm_fast/human_state.hpp"
#include "mal_abm_fast/mobility_hash.hpp"
#include "mal_abm_fast/mosquito_submodel.hpp"
#include "mal_abm_fast/prng.hpp"
#include "mal_abm_fast/round_model.hpp"
#include "mal_abm_fast/species_params.hpp"
#include "mal_abm_fast/wire.hpp"

namespace mal_abm_fast {
namespace {

constexpr uint64_t kSeed = 20261206ULL;
constexpr double kCellM = 1000.0;

// The mobility configuration of the canonical YAML (the table of section 4.4).
MobilityConfig yaml_mobility() {
    return make_mobility_config(load_config().mobility);
}

// A grid of h x w cells with `per_cell` people each, mobility already set.
HumanCompartmentGrid make_grid(int32_t h, int32_t w, float per_cell, const MobilityConfig& cfg,
                               const std::vector<float>& male_fraction = {},
                               uint64_t seed = kSeed) {
    HumanCompartmentGrid g;
    g.init(h, w, std::vector<float>(static_cast<size_t>(h) * static_cast<size_t>(w), per_cell), 12, 20, 180, false,
           0.0, kCellM, seed, male_fraction);
    g.set_mobility(cfg);
    return g;
}

// +-3 sigma of a binomial proportion p over n draws.
double three_sigma(double p, double n) { return 3.0 * std::sqrt(p * (1.0 - p) / n); }

// ---------------------------------------------------------------------------
// The constants of the hash (plan 4.1)
// ---------------------------------------------------------------------------

TEST(HumanRoutines, SaltsAreTheAsciiTagsOfThePlan) {
    auto tag = [](const char (&s)[9]) {
        uint64_t v = 0;
        for (int i = 0; i < 8; ++i) v = (v << 8) | static_cast<uint8_t>(s[i]);
        return v;
    };
    EXPECT_EQ(SALT_ROUTINE, tag("ROUTINE1"));
    EXPECT_EQ(SALT_SEX, tag("SEX_0001"));
    EXPECT_EQ(SALT_OUT, tag("OUTMASK1"));
    EXPECT_EQ(SALT_INDOOR, tag("INDOOR01"));
}

TEST(HumanRoutines, U01FollowsTheFormulaOfThePlan) {
    const uint64_t seed = 42, k = 7;
    const int64_t id = (int64_t{3} << 32) | 5;
    uint64_t st = seed ^ (static_cast<uint64_t>(id) * 0x9E3779B97F4A7C15ULL) ^ SALT_OUT ^
                  ((k + 1) * 0xBF58476D1CE4E5B9ULL);
    const double expect = static_cast<double>(splitmix64(st) >> 11) * (1.0 / 9007199254740992.0);
    EXPECT_EQ(u01(seed, id, SALT_OUT, k), expect);
    // Distinct salts and distinct k give distinct draws.
    EXPECT_NE(u01(seed, id, SALT_OUT, k), u01(seed, id, SALT_INDOOR, k));
    EXPECT_NE(u01(seed, id, SALT_OUT, k), u01(seed, id, SALT_OUT, k + 1));
    for (uint64_t j = 0; j < 1000; ++j) {
        const double u = u01(seed, id, SALT_SEX, j);
        EXPECT_GE(u, 0.0);
        EXPECT_LT(u, 1.0);
    }
}

// ---------------------------------------------------------------------------
// B. Determinism
// ---------------------------------------------------------------------------

TEST(HumanRoutines, B_SameSeedTwoGenerationsAreIdentical) {
    const MobilityConfig cfg = yaml_mobility();
    const std::vector<float> mf(6 * 6, 0.4f);
    HumanCompartmentGrid a = make_grid(6, 6, 30.0f, cfg, mf);
    HumanCompartmentGrid b = make_grid(6, 6, 30.0f, cfg, mf);
    ASSERT_EQ(a.n_people(), b.n_people());
    ASSERT_GT(a.n_people(), 0);
    for (size_t i = 0; i < static_cast<size_t>(a.n_people()); ++i) {
        EXPECT_EQ(a.people().male[i], b.people().male[i]);
        EXPECT_EQ(a.people().indoor_mask[i], b.people().indoor_mask[i]);
        EXPECT_EQ(a.displacement(i), b.displacement(i));
        for (int p = 0; p < kMobilityPhases; ++p) {
            for (int64_t d = 0; d < 3; ++d) {
                EXPECT_EQ(a.is_out(i, p, d), b.is_out(i, p, d));
                EXPECT_EQ(a.is_indoor(i, p, d), b.is_indoor(i, p, d));
                EXPECT_EQ(a.position(i, p, d), b.position(i, p, d));
            }
        }
    }
}

TEST(HumanRoutines, B_ADifferentSeedChangesTheDraws) {
    const MobilityConfig cfg = yaml_mobility();
    HumanCompartmentGrid a = make_grid(6, 6, 30.0f, cfg, {}, 1);
    HumanCompartmentGrid b = make_grid(6, 6, 30.0f, cfg, {}, 2);
    size_t differ = 0;
    for (size_t i = 0; i < static_cast<size_t>(a.n_people()); ++i) {
        if (a.displacement(i) != b.displacement(i)) ++differ;
    }
    EXPECT_GT(differ, static_cast<size_t>(a.n_people()) * 9 / 10);
}

// ---------------------------------------------------------------------------
// C. Closure: whoever is not away is at home
// ---------------------------------------------------------------------------

TEST(HumanRoutines, C_NotAwayMeansAtHome) {
    const MobilityConfig cfg = yaml_mobility();
    HumanCompartmentGrid g = make_grid(10, 10, 50.0f, cfg);
    size_t away = 0, home = 0;
    for (size_t i = 0; i < static_cast<size_t>(g.n_people()); ++i) {
        const std::pair<float, float> h{g.people().home_x[i], g.people().home_y[i]};
        for (int p = 0; p < kMobilityPhases; ++p) {
            for (int64_t d = 0; d < 2; ++d) {
                if (!g.is_out(i, p, d)) {
                    EXPECT_EQ(g.position(i, p, d), h);
                    ++home;
                } else {
                    ++away;
                }
            }
        }
    }
    EXPECT_GT(away, 0u);
    EXPECT_GT(home, away);
}

TEST(HumanRoutines, C_ThePositionFunctionDoesNotMoveTheStoredPosition) {
    // F1 changes nothing in the engine: `cur_x/cur_y` stay at the home.
    const MobilityConfig cfg = yaml_mobility();
    HumanCompartmentGrid g = make_grid(4, 4, 20.0f, cfg);
    for (size_t i = 0; i < static_cast<size_t>(g.n_people()); ++i) {
        (void)g.position(i, 1, 0);
        EXPECT_EQ(g.people().cur_x[i], g.people().home_x[i]);
        EXPECT_EQ(g.people().cur_y[i], g.people().home_y[i]);
    }
}

// ---------------------------------------------------------------------------
// D. Reflection at the border
// ---------------------------------------------------------------------------

TEST(HumanRoutines, D_ReflectAxisIsTheFormulaOfThePlan) {
    EXPECT_DOUBLE_EQ(reflect_axis(300.0, 1000.0), 300.0);
    EXPECT_DOUBLE_EQ(reflect_axis(-300.0, 1000.0), 300.0);    // mirrored at 0
    EXPECT_DOUBLE_EQ(reflect_axis(1200.0, 1000.0), 800.0);    // mirrored at L
    EXPECT_DOUBLE_EQ(reflect_axis(2300.0, 1000.0), 300.0);    // second period
    EXPECT_DOUBLE_EQ(reflect_axis(-1700.0, 1000.0), 300.0);   // positive modulus
    EXPECT_DOUBLE_EQ(reflect_axis(0.0, 1000.0), 0.0);
    EXPECT_DOUBLE_EQ(reflect_axis(1000.0, 1000.0), 1000.0);
}

TEST(HumanRoutines, D_PositionsStayInsideTheAoiAndBorderPeopleDoNotCollapse) {
    // Everyone away, a displacement much larger than the AOI.
    MobilityConfig cfg;
    cfg.out_radius_person_m = 10000.0f;
    for (int p = 0; p < kMobilityPhases; ++p) cfg.out_fraction[p][0] = cfg.out_fraction[p][1] = 1.0f;
    HumanCompartmentGrid g;
    g.init(3, 3, std::vector<float>(9, 0.0f), 12, 20, 180, false, 0.0, kCellM, kSeed);
    g.set_mobility(cfg);
    // 300 people in the south-west corner of the AOI and 300 on the north-east edge.
    std::vector<HumanSeed> people;
    for (int k = 0; k < 300; ++k) {
        HumanSeed sw; sw.x = 0.5; sw.y = 0.5; people.push_back(sw);
        HumanSeed ne; ne.x = 2999.0; ne.y = 2999.0; people.push_back(ne);
    }
    g.set_individuals(people);
    const double width = 3.0 * kCellM, height = 3.0 * kCellM;
    std::set<std::pair<float, float>> distinct;
    for (size_t i = 0; i < static_cast<size_t>(g.n_people()); ++i) {
        for (int p = 0; p < kMobilityPhases; ++p) {
            const auto pos = g.position(i, p, 0);
            EXPECT_GE(pos.first, 0.0f);
            EXPECT_LT(static_cast<double>(pos.first), width);
            EXPECT_GE(pos.second, 0.0f);
            EXPECT_LT(static_cast<double>(pos.second), height);
            EXPECT_EQ(pos, g.position(i, p, 0));   // no hidden state: same call, same answer
            if (p == 0) distinct.insert(pos);
        }
    }
    // A clamp would put the 600 border people on at most 2 coordinates.
    EXPECT_GT(distinct.size(), 500u);
}

TEST(HumanRoutines, D_ReflectionUpperEdgeIsExcluded) {
    // Home at the upper edge, displacement that lands exactly on L: still < L.
    const MobilityConfig cfg = yaml_mobility();
    const auto pos = position_of(1, 7, false, 999.9f, 999.9f, 1000.0, 1000.0, 1, 0, [&] {
        MobilityConfig c = cfg;
        c.out_fraction[1][0] = 1.0f;
        return c;
    }());
    EXPECT_LT(static_cast<double>(pos.first), 1000.0);
    EXPECT_LT(static_cast<double>(pos.second), 1000.0);
}

// ---------------------------------------------------------------------------
// E. Displacement: uniform in the disc, fixed
// ---------------------------------------------------------------------------

TEST(HumanRoutines, E_DisplacementIsUniformInTheDiscOfRadiusR) {
    const MobilityConfig cfg = yaml_mobility();
    const double R = static_cast<double>(cfg.out_radius_person_m);
    HumanCompartmentGrid g = make_grid(40, 40, 100.0f, cfg);   // 160 000 people
    const double n = static_cast<double>(g.n_people());
    double sum_r = 0.0, sum_r2 = 0.0;
    std::array<double, 4> quadrant{};
    for (size_t i = 0; i < static_cast<size_t>(g.n_people()); ++i) {
        const auto o = g.displacement(i);
        const double r = std::hypot(o.first, o.second);
        EXPECT_LE(r, R * (1.0 + 1e-12));
        sum_r += r;
        sum_r2 += r * r;
        ++quadrant[(o.first >= 0 ? 0 : 1) + (o.second >= 0 ? 0 : 2)];
    }
    // Mean |o| = 2R/3 with sigma_mean = R / sqrt(18 n); E|o|^2 = R^2 / 2.
    const double sigma_mean = R / std::sqrt(18.0 * n);
    EXPECT_NEAR(sum_r / n, 2.0 * R / 3.0, 3.0 * sigma_mean);
    EXPECT_NEAR(sum_r2 / n, R * R / 2.0, 3.0 * R * R / std::sqrt(12.0 * n));   // Var(r^2) = R^4/12
    for (double q : quadrant) EXPECT_NEAR(q / n, 0.25, three_sigma(0.25, n));
}

TEST(HumanRoutines, E_TheSameDisplacementServesEveryPhaseAndDay) {
    const MobilityConfig cfg = yaml_mobility();
    HumanCompartmentGrid g = make_grid(40, 40, 20.0f, cfg);
    const float R = cfg.out_radius_person_m;
    const float width = 40.0f * static_cast<float>(kCellM);
    size_t checked = 0;
    for (size_t i = 0; i < static_cast<size_t>(g.n_people()); ++i) {
        const float hx = g.people().home_x[i], hy = g.people().home_y[i];
        // Far from the border, so that no reflection alters the offset.
        if (hx < R + 1 || hy < R + 1 || hx > width - R - 1 || hy > width - R - 1) continue;
        const auto o = g.displacement(i);
        for (int p = 0; p < kMobilityPhases; ++p) {
            for (int64_t d = 0; d < 4; ++d) {
                if (!g.is_out(i, p, d)) continue;
                const auto pos = g.position(i, p, d);
                EXPECT_NEAR(static_cast<double>(pos.first) - hx, o.first, 0.01);
                EXPECT_NEAR(static_cast<double>(pos.second) - hy, o.second, 0.01);
                ++checked;
            }
        }
    }
    EXPECT_GT(checked, 1000u);
}

// ---------------------------------------------------------------------------
// F. Pure function: the order of evaluation does not matter
// ---------------------------------------------------------------------------

TEST(HumanRoutines, F_FreeFunctionsAgreeWithTheGridInAnyOrder) {
    const MobilityConfig cfg = yaml_mobility();
    const std::vector<float> mf(5 * 5, 0.37f);
    HumanCompartmentGrid g = make_grid(5, 5, 40.0f, cfg, mf);
    std::vector<size_t> order(static_cast<size_t>(g.n_people()));
    std::iota(order.begin(), order.end(), size_t{0});
    std::mt19937 rng(7);
    std::shuffle(order.begin(), order.end(), rng);
    for (size_t i : order) {
        const int64_t id = g.people().human_id[i];
        EXPECT_EQ(g.people().male[i], male_of(kSeed, id, 0.37f));
        EXPECT_EQ(g.displacement(i), displacement_of(kSeed, id, cfg.out_radius_person_m));
        const bool male = g.people().male[i] != 0;
        for (int p = 0; p < kMobilityPhases; ++p) {
            EXPECT_EQ(g.is_out(i, p, 3), is_out_of(kSeed, id, male, p, 3, cfg));
            EXPECT_EQ(g.is_indoor(i, p, 3), is_indoor_of(kSeed, id, male, p, 3, cfg));
        }
    }
}

TEST(HumanRoutines, F_AnotherDeclarationOrderGivesTheSameDrawsPerId) {
    // The draws depend on (seed, human_id) only: the same people declared in a
    // different order, with the same ids, get the same sex and displacement.
    const MobilityConfig cfg = yaml_mobility();
    std::vector<HumanSeed> a, b;
    for (int k = 0; k < 50; ++k) {
        HumanSeed s; s.x = 100.0 + 10.0 * k; s.y = 100.0; a.push_back(s);
    }
    b.assign(a.rbegin(), a.rend());
    HumanCompartmentGrid ga = make_grid(2, 2, 0.0f, cfg), gb = make_grid(2, 2, 0.0f, cfg);
    ga.set_individuals(a);
    gb.set_individuals(b);
    // set_individuals is cell-major and declaration-ordered inside a cell, so
    // the slot of the same person differs: compare by human_id instead.
    std::set<std::pair<int64_t, uint8_t>> sa, sb;
    for (size_t i = 0; i < static_cast<size_t>(ga.n_people()); ++i) {
        sa.insert({ga.people().human_id[i], ga.people().male[i]});
        sb.insert({gb.people().human_id[i], gb.people().male[i]});
    }
    EXPECT_EQ(sa, sb);
}

// ---------------------------------------------------------------------------
// G. Fill: init and set_individuals
// ---------------------------------------------------------------------------

TEST(HumanRoutines, G_InitFillsMaleAndIndoorMaskWithThePureFunctions) {
    const MobilityConfig cfg = yaml_mobility();
    std::vector<float> mf(4 * 4);
    for (size_t c = 0; c < mf.size(); ++c) mf[c] = 0.1f * static_cast<float>(c % 10);
    HumanCompartmentGrid g = make_grid(4, 4, 25.0f, cfg, mf);
    const auto& p = g.people();
    ASSERT_EQ(p.male.size(), p.size());
    ASSERT_EQ(p.indoor_mask.size(), p.size());
    for (size_t i = 0; i < p.size(); ++i) {
        const double f = static_cast<double>(mf[static_cast<size_t>(p.cell_id[i])]);
        EXPECT_EQ(p.male[i], male_of(kSeed, p.human_id[i], f));
        uint8_t bits = 0;
        for (int ph = 0; ph < kMobilityPhases; ++ph) {
            if (is_indoor_of(kSeed, p.human_id[i], p.male[i] != 0, ph, 0, cfg)) bits |= 1u << ph;
        }
        EXPECT_EQ(p.indoor_mask[i], bits);
    }
    EXPECT_TRUE(g.validate_invariants());
}

TEST(HumanRoutines, G_SetIndividualsFillsAndKeepsADeclaredSex) {
    const MobilityConfig cfg = yaml_mobility();
    HumanCompartmentGrid g = make_grid(2, 2, 0.0f, cfg);
    std::vector<HumanSeed> people(200);
    for (size_t k = 0; k < people.size(); ++k) {
        people[k].x = 50.0 + 4.0 * static_cast<double>(k);
        people[k].y = 500.0;
    }
    people[0].male = 1;
    people[1].male = 0;
    g.set_individuals(people);
    const auto& p = g.people();
    ASSERT_EQ(p.size(), people.size());
    ASSERT_EQ(p.male.size(), p.size());
    ASSERT_EQ(p.indoor_mask.size(), p.size());
    // Slot 0 and 1 of the cell are the first two declared people.
    EXPECT_EQ(p.male[0], 1);
    EXPECT_EQ(p.male[1], 0);
    for (size_t i = 2; i < p.size(); ++i) {
        EXPECT_EQ(p.male[i], male_of(kSeed, p.human_id[i], static_cast<double>(cfg.male_fraction_default)));
    }
    for (size_t i = 0; i < p.size(); ++i) {
        for (int ph = 0; ph < kMobilityPhases; ++ph) {
            EXPECT_EQ(((p.indoor_mask[i] >> ph) & 1u) != 0, g.is_indoor(i, ph, 0));
        }
    }
    // A later set_mobility refreshes the undeclared people and keeps the declared ones.
    MobilityConfig other = cfg;
    other.male_fraction_default = 1.0f;
    g.set_mobility(other);
    EXPECT_EQ(g.people().male[1], 0);
    for (size_t i = 2; i < p.size(); ++i) EXPECT_EQ(g.people().male[i], 1);
    EXPECT_TRUE(g.validate_invariants());
}

// ---------------------------------------------------------------------------
// H. Fractions of people away, per phase and sex
// ---------------------------------------------------------------------------

TEST(HumanRoutines, H_AwayFractionsMatchTheTable) {
    const MobilityConfig cfg = yaml_mobility();
    HumanCompartmentGrid g = make_grid(40, 40, 100.0f, cfg);   // 160 000, half each sex
    const auto& p = g.people();
    std::array<double, 2> n_sex{};
    for (size_t i = 0; i < p.size(); ++i) n_sex[p.male[i]] += 1.0;
    ASSERT_GT(n_sex[0], 70000.0);
    ASSERT_GT(n_sex[1], 70000.0);
    for (int ph = 0; ph < kMobilityPhases; ++ph) {
        std::array<double, 2> out{};
        for (size_t i = 0; i < p.size(); ++i) {
            if (g.is_out(i, ph, 0)) out[p.male[i]] += 1.0;
        }
        for (int sex = 0; sex < 2; ++sex) {
            const double expect = static_cast<double>(cfg.out_fraction[ph][sex]);
            EXPECT_NEAR(out[static_cast<size_t>(sex)] / n_sex[static_cast<size_t>(sex)], expect,
                        three_sigma(expect, n_sex[static_cast<size_t>(sex)]))
                << "phase " << ph << " sex " << sex;
        }
    }
}

TEST(HumanRoutines, H_TheTableValuesAreTheYamlOnes) {
    const MobilityConfig cfg = yaml_mobility();
    EXPECT_FLOAT_EQ(cfg.out_radius_person_m, 1000.0f);
    EXPECT_FLOAT_EQ(cfg.out_fraction[0][0], 0.17f);
    EXPECT_FLOAT_EQ(cfg.out_fraction[0][1], 0.23f);
    EXPECT_FLOAT_EQ(cfg.out_fraction[1][0], 0.23f);
    EXPECT_FLOAT_EQ(cfg.out_fraction[1][1], 0.31f);
    EXPECT_FLOAT_EQ(cfg.out_fraction[2][0], 0.06f);
    EXPECT_FLOAT_EQ(cfg.out_fraction[3][1], 0.07f);
    EXPECT_TRUE(cfg.enabled());
}

TEST(HumanRoutines, H_SwitchedOffNobodyIsAway) {
    MobilityConfig radius_zero = yaml_mobility();
    radius_zero.out_radius_person_m = 0.0f;
    MobilityConfig fractions_zero = yaml_mobility();
    for (int p = 0; p < kMobilityPhases; ++p) fractions_zero.out_fraction[p][0] = fractions_zero.out_fraction[p][1] = 0.0f;
    EXPECT_FALSE(radius_zero.enabled());
    EXPECT_FALSE(fractions_zero.enabled());
    EXPECT_FALSE(MobilityConfig{}.enabled());
    for (const MobilityConfig& cfg : {radius_zero, fractions_zero, MobilityConfig{}}) {
        HumanCompartmentGrid g = make_grid(5, 5, 30.0f, cfg);
        for (size_t i = 0; i < static_cast<size_t>(g.n_people()); ++i) {
            for (int ph = 0; ph < kMobilityPhases; ++ph) {
                EXPECT_FALSE(g.is_out(i, ph, 2));
                EXPECT_EQ(g.position(i, ph, 2),
                          (std::pair<float, float>{g.people().home_x[i], g.people().home_y[i]}));
            }
        }
    }
}

// ---------------------------------------------------------------------------
// L. Configuration: ranges live only in Python
// ---------------------------------------------------------------------------

std::string write_temp_yaml(const std::string& name, const std::string& text) {
    const auto path = std::filesystem::temp_directory_path() / name;
    std::ofstream(path) << text;
    return path.string();
}

std::string replace_once(std::string text, const std::string& from, const std::string& to) {
    const auto at = text.find(from);
    EXPECT_NE(at, std::string::npos) << from;
    if (at != std::string::npos) text.replace(at, from.size(), to);
    return text;
}

TEST(HumanRoutines, L_CppParserDoesNotValidateRanges) {
    // Ranges are checked in config_validation.py only (the C++ loader forbids
    // duplicating that validation); the py<->C++ key parity is checked by
    // mal-core/tests/test_config_loader.py::test_cxx_dump_raw_parity.
    std::ifstream in(resolve_config_path());
    std::stringstream ss;
    ss << in.rdbuf();
    std::string text = ss.str();
    text = replace_once(text, "out_radius_person_m: 1000.0", "out_radius_person_m: -5.0");
    text = replace_once(text, "male_fraction_default: 0.50", "male_fraction_default: 1.7");
    text = replace_once(text, "female: 0.17", "female: 1.5");
    const ModelConfig cfg = parse_config_file(write_temp_yaml("mobility_ranges.yaml", text));
    EXPECT_DOUBLE_EQ(cfg.mobility.out_radius_person_m, -5.0);
    EXPECT_DOUBLE_EQ(cfg.mobility.male_fraction_default, 1.7);
    EXPECT_DOUBLE_EQ(cfg.mobility.out_fraction[0][0], 1.5);
}

TEST(HumanRoutines, L_MakeMobilityConfigKeepsThePhaseAndSexOrder) {
    MobilityCfg c;
    c.out_radius_person_m = 12.0;
    c.male_fraction_default = 0.4;
    for (size_t p = 0; p < 4; ++p) {
        c.out_fraction[p] = {0.1 * static_cast<double>(p), 0.1 * static_cast<double>(p) + 0.05};
        c.indoor_fraction[p] = 0.2 * static_cast<double>(p);
    }
    const MobilityConfig m = make_mobility_config(c);
    EXPECT_FLOAT_EQ(m.out_radius_person_m, 12.0f);
    EXPECT_FLOAT_EQ(m.male_fraction_default, 0.4f);
    EXPECT_FLOAT_EQ(m.out_fraction[2][0], 0.2f);
    EXPECT_FLOAT_EQ(m.out_fraction[2][1], 0.25f);
    EXPECT_FLOAT_EQ(m.indoor_fraction[3], 0.6f);
}

// ---------------------------------------------------------------------------
// M. Sex
// ---------------------------------------------------------------------------

TEST(HumanRoutines, M_SexFollowsTheCellFraction) {
    for (const float frac : {0.3f, 0.5f}) {
        const std::vector<float> mf(40 * 40, frac);
        HumanCompartmentGrid g = make_grid(40, 40, 100.0f, yaml_mobility(), mf);
        const double n = static_cast<double>(g.n_people());
        double men = 0.0;
        for (uint8_t m : g.people().male) men += m;
        EXPECT_NEAR(men / n, static_cast<double>(frac), three_sigma(static_cast<double>(frac), n));
    }
}

TEST(HumanRoutines, M_SexIsAPureFunctionOfTheHumanIdAndTheCell) {
    // Same ids, same fraction: the same sex even if the grid is built twice or
    // with a different density elsewhere.
    const std::vector<float> mf(3 * 3, 0.3f);
    HumanCompartmentGrid a = make_grid(3, 3, 50.0f, yaml_mobility(), mf);
    std::vector<float> density(9, 50.0f);
    density[8] = 7.0f;
    HumanCompartmentGrid b;
    b.init(3, 3, density, 12, 20, 180, false, 0.0, kCellM, kSeed, mf);
    b.set_mobility(yaml_mobility());
    for (size_t i = 0; i < static_cast<size_t>(b.n_people()); ++i) {
        // Cells 0..7 have the same ids in both grids.
        if (b.people().cell_id[i] < 8) {
            EXPECT_EQ(b.people().male[i], a.people().male[i]);
        }
    }
}

TEST(HumanRoutines, M_ExtremeFractionsAndTheDefault) {
    std::vector<float> mf(4, 0.0f);
    mf[1] = 1.0f;
    HumanCompartmentGrid g = make_grid(2, 2, 200.0f, yaml_mobility(), mf);
    for (size_t i = 0; i < static_cast<size_t>(g.n_people()); ++i) {
        EXPECT_EQ(g.people().male[i], g.people().cell_id[i] == 1 ? 1 : 0);
    }
    // Without a grid the default of the config applies.
    MobilityConfig cfg = yaml_mobility();
    cfg.male_fraction_default = 0.2f;
    HumanCompartmentGrid d = make_grid(40, 40, 100.0f, cfg);
    double men = 0.0;
    for (uint8_t m : d.people().male) men += m;
    const double n = static_cast<double>(d.n_people());
    EXPECT_NEAR(men / n, 0.2, three_sigma(0.2, n));
}

TEST(HumanRoutines, M_WrongSizedMaleFractionGridIsRejected) {
    HumanCompartmentGrid g;
    EXPECT_THROW(g.init(2, 2, std::vector<float>(4, 1.0f), 12, 20, 180, false, 0.0, kCellM, 1,
                        std::vector<float>(3, 0.5f)),
                 std::invalid_argument);
}

// ---------------------------------------------------------------------------
// Q. host_static.nc without human_male_fraction
// ---------------------------------------------------------------------------

AOI tiny_aoi() {
    AOI aoi;
    aoi.west = 0.0;
    aoi.south = 5.7;
    aoi.east = 0.07223082372340844;
    aoi.north = 5.771873683468865;
    aoi.resolution_m = 1000;
    aoi.crs = "EPSG:4326";
    aoi.slug = "golden-tiny";
    return aoi;
}

TEST(HumanRoutines, Q_AbsentVariableFillsTheDefaultFraction) {
    const std::filesystem::path nc =
        std::filesystem::path(MAL_ABM_TEST_FIXTURES_DIR) / "tiny_hosts.nc";
    ASSERT_TRUE(std::filesystem::exists(nc)) << nc;
    HostLandscape hl;
    hl.load_from_nc(nc.string(), tiny_aoi());
    ASSERT_TRUE(hl.has_data());
    ASSERT_GT(hl.h(), 0);
    const float dflt = static_cast<float>(load_config().mobility.male_fraction_default);
    for (int32_t r = 0; r < hl.h(); ++r) {
        for (int32_t c = 0; c < hl.w(); ++c) {
            EXPECT_FLOAT_EQ(hl.at(r, c).male_fraction, dflt);
        }
    }
    // And the population built from it is not all of one sex.
    std::vector<float> mf;
    for (int32_t r = 0; r < hl.h(); ++r)
        for (int32_t c = 0; c < hl.w(); ++c) mf.push_back(hl.at(r, c).male_fraction);
    HumanCompartmentGrid g;
    g.init(hl.h(), hl.w(), std::vector<float>(mf.size(), 400.0f), 12, 20, 180, false, 0.0,
           kCellM, kSeed, mf);
    double men = 0.0;
    for (uint8_t m : g.people().male) men += m;
    const double n = static_cast<double>(g.n_people());
    EXPECT_GT(men, 0.0);
    EXPECT_LT(men, n);
    EXPECT_NEAR(men / n, static_cast<double>(dflt), three_sigma(static_cast<double>(dflt), n));
}

// Writes a tiny host_static.nc with `human` and `human_male_fraction`.
std::string write_hosts_nc_with_sex(const std::string& name, int h, int w, float frac) {
    const std::string path = (std::filesystem::temp_directory_path() / name).string();
    int ncid = 0, dim_y = 0, dim_x = 0, v_human = 0, v_male = 0;
    EXPECT_EQ(nc_create(path.c_str(), NC_CLOBBER | NC_NETCDF4, &ncid), NC_NOERR);
    nc_def_dim(ncid, "y", static_cast<size_t>(h), &dim_y);
    nc_def_dim(ncid, "x", static_cast<size_t>(w), &dim_x);
    const int dims[2] = {dim_y, dim_x};
    nc_def_var(ncid, "human", NC_FLOAT, 2, dims, &v_human);
    nc_def_var(ncid, "human_male_fraction", NC_FLOAT, 2, dims, &v_male);
    nc_enddef(ncid);
    const std::vector<float> humans(static_cast<size_t>(h) * static_cast<size_t>(w), 10.0f);
    const std::vector<float> fracs(static_cast<size_t>(h) * static_cast<size_t>(w), frac);
    nc_put_var_float(ncid, v_human, humans.data());
    nc_put_var_float(ncid, v_male, fracs.data());
    nc_close(ncid);
    return path;
}

TEST(HumanRoutines, Q_PresentVariableIsRead) {
    const AOI aoi = tiny_aoi();
    const std::string nc =
        write_hosts_nc_with_sex("hosts_with_sex.nc", cells_per_side_h(aoi), aoi.cells_per_side(), 0.3f);
    HostLandscape hl;
    hl.load_from_nc(nc, aoi);
    ASSERT_TRUE(hl.has_data());
    for (int32_t r = 0; r < hl.h(); ++r) {
        for (int32_t c = 0; c < hl.w(); ++c) {
            EXPECT_FLOAT_EQ(hl.at(r, c).male_fraction, 0.3f);
            EXPECT_FLOAT_EQ(hl.at(r, c).humans_present, 10.0f);
        }
    }
}

TEST(HumanRoutines, Q_NoLandscapeKeepsTheHostCellDefault) {
    HostLandscape hl;
    hl.load_from_nc("/nonexistent/hosts.nc", tiny_aoi());
    EXPECT_FALSE(hl.has_data());
    EXPECT_FLOAT_EQ(hl.at(0, 0).male_fraction, 0.5f);
}

// ---------------------------------------------------------------------------
// R. The mask changes every day, the destination does not (D-12 B)
// ---------------------------------------------------------------------------

TEST(HumanRoutines, R_MasksDifferBetweenDaysAndEachDayMatchesTheTable) {
    const MobilityConfig cfg = yaml_mobility();
    HumanCompartmentGrid g = make_grid(40, 40, 100.0f, cfg);
    const auto& p = g.people();
    std::array<double, 2> n_sex{};
    for (size_t i = 0; i < p.size(); ++i) n_sex[p.male[i]] += 1.0;
    for (int ph = 0; ph < kMobilityPhases; ++ph) {
        size_t both = 0, either = 0;
        for (int64_t d : {3, 4}) {
            std::array<double, 2> out{};
            for (size_t i = 0; i < p.size(); ++i) {
                if (g.is_out(i, ph, d)) out[p.male[i]] += 1.0;
            }
            for (int sex = 0; sex < 2; ++sex) {
                const double expect = static_cast<double>(cfg.out_fraction[ph][sex]);
                EXPECT_NEAR(out[static_cast<size_t>(sex)] / n_sex[static_cast<size_t>(sex)], expect,
                            three_sigma(expect, n_sex[static_cast<size_t>(sex)]))
                    << "phase " << ph << " day " << d << " sex " << sex;
            }
        }
        for (size_t i = 0; i < p.size(); ++i) {
            const bool a = g.is_out(i, ph, 3), b = g.is_out(i, ph, 4);
            if (a && b) ++both;
            if (a || b) ++either;
        }
        // Independent days: the overlap is about the product of the fractions,
        // far below the "same people every day" a fixed mask would give.
        EXPECT_LT(static_cast<double>(both), 0.6 * static_cast<double>(either)) << "phase " << ph;
    }
    // The destination does not change with the day.
    for (size_t i = 0; i < 2000; ++i) {
        EXPECT_EQ(g.displacement(i), displacement_of(kSeed, p.human_id[i],
                                                     static_cast<double>(cfg.out_radius_person_m)));
    }
}

TEST(HumanRoutines, R_PhasesAreIndependentOfEachOther) {
    // [EP] a person away in DAY is neither more nor less likely to be away in
    // EVENING: the joint count is the sum of the products of the fractions.
    const MobilityConfig cfg = yaml_mobility();
    HumanCompartmentGrid g = make_grid(40, 40, 100.0f, cfg);
    double both = 0.0, expect = 0.0;
    for (size_t i = 0; i < static_cast<size_t>(g.n_people()); ++i) {
        const int sex = g.people().male[i];
        expect += static_cast<double>(cfg.out_fraction[0][sex]) *
                  static_cast<double>(cfg.out_fraction[1][sex]);
        if (g.is_out(i, 0, 0) && g.is_out(i, 1, 0)) both += 1.0;
    }
    EXPECT_NEAR(both, expect, 3.0 * std::sqrt(expect));
}

// ---------------------------------------------------------------------------
// S. Indoors
// ---------------------------------------------------------------------------

TEST(HumanRoutines, S_AwayMeansNotIndoorAndTheRestFollowsTheTable) {
    const MobilityConfig cfg = yaml_mobility();
    HumanCompartmentGrid g = make_grid(40, 40, 100.0f, cfg);
    for (int64_t day : {0, 5}) {
        g.fill_indoor_mask(day);
        EXPECT_EQ(g.indoor_mask_day(), day);
        const auto& p = g.people();
        for (int ph = 0; ph < kMobilityPhases; ++ph) {
            double home = 0.0, indoor = 0.0;
            for (size_t i = 0; i < p.size(); ++i) {
                const bool bit = ((p.indoor_mask[i] >> ph) & 1u) != 0;
                EXPECT_EQ(bit, g.is_indoor(i, ph, day));
                if (g.is_out(i, ph, day)) {
                    ASSERT_FALSE(bit);
                } else {
                    home += 1.0;
                    if (bit) indoor += 1.0;
                }
            }
            const double expect = static_cast<double>(cfg.indoor_fraction[ph]);
            EXPECT_NEAR(indoor / home, expect, three_sigma(expect, home))
                << "phase " << ph << " day " << day;
        }
    }
}

TEST(HumanRoutines, S_TheMaskIsAPureFunctionOfIdPhaseAndDay) {
    const MobilityConfig cfg = yaml_mobility();
    HumanCompartmentGrid g = make_grid(10, 10, 50.0f, cfg);
    const std::vector<uint8_t> day0 = g.people().indoor_mask;
    g.fill_indoor_mask(5);
    EXPECT_NE(day0, g.people().indoor_mask);
    g.fill_indoor_mask(0);
    EXPECT_EQ(day0, g.people().indoor_mask);
    // Nobody counted indoors with the default (off) configuration's zero fractions.
    HumanCompartmentGrid off = make_grid(3, 3, 10.0f, MobilityConfig{});
    for (uint8_t b : off.people().indoor_mask) EXPECT_EQ(b, 0);
}


// ===========================================================================
// F2: set_phase, the phase-major flight loop and the bite event position
// ===========================================================================

// Everybody away in the phases listed (fraction 1), nobody in the others.
MobilityConfig away_in(std::initializer_list<int> phases, float radius = 1000.0f) {
    MobilityConfig c;
    c.out_radius_person_m = radius;
    for (const int p : phases) c.out_fraction[p][0] = c.out_fraction[p][1] = 1.0f;
    return c;
}

HumanCompartmentGrid people_at(const std::vector<std::pair<double, double>>& xy, const MobilityConfig& cfg,
                               uint64_t seed = kSeed) {
    HumanCompartmentGrid g;
    g.init(10, 10, std::vector<float>(100, 0.0f), 12, 20, 180, false, 0.0, kCellM, seed);
    g.set_mobility(cfg);
    std::vector<HumanSeed> seeds;
    for (const auto& [x, y] : xy) {
        HumanSeed p;
        p.x = x;
        p.y = y;
        seeds.push_back(p);
    }
    g.set_individuals(seeds);
    g.build_spatial_index(25.0);
    return g;
}

bool at_home(const HumanCompartmentGrid& g) {
    const auto& p = g.people();
    return p.cur_x == p.home_x && p.cur_y == p.home_y;
}

TEST(HumanRoutines, I_TheIndexOfAPhaseHoldsThePeopleWhereThePhasePutsThem) {
    std::vector<std::pair<double, double>> xy;       // 9 people, 3 km apart: no overlap at R = 1 km
    for (int i = 0; i < 3; ++i)
        for (int j = 0; j < 3; ++j) xy.push_back({1500.0 + 3000.0 * i, 1500.0 + 3000.0 * j});
    HumanCompartmentGrid g = people_at(xy, away_in({1}));    // away in EVENING only
    ASSERT_TRUE(g.mobility().enabled());
    const int64_t builds0 = g.index_builds();
    g.set_phase(1, 3);
    EXPECT_EQ(g.index_builds(), builds0 + 1);
    EXPECT_EQ(g.index_phase(), 1);
    EXPECT_FALSE(g.index_stale());
    for (size_t i = 0; i < g.people().size(); ++i) {
        const auto pos = g.position(i, 1, 3);
        ASSERT_EQ(g.people().cur_x[i], pos.first);
        ASSERT_EQ(g.people().cur_y[i], pos.second);
        const double dist = std::hypot(pos.first - g.people().home_x[i], pos.second - g.people().home_y[i]);
        ASSERT_GT(dist, 5.0) << "person " << i << " must be away in EVENING";
        HumanCompartmentGrid::SegmentHit hit;
        ASSERT_TRUE(g.nearest_to_segment(pos.first, pos.second, pos.first, pos.second, 1.0, hit));
        EXPECT_EQ(hit.person, static_cast<int64_t>(i));
        EXPECT_DOUBLE_EQ(hit.d_min, 0.0);
        // Her home is empty in this phase.
        EXPECT_FALSE(g.nearest_to_segment(g.people().home_x[i], g.people().home_y[i],
                                          g.people().home_x[i], g.people().home_y[i], 1.0, hit));
    }
    // The same (phase, day) again is free; another day or phase rebuilds.
    g.set_phase(1, 3);
    EXPECT_EQ(g.index_builds(), builds0 + 1);
    g.set_phase(1, 4);
    EXPECT_EQ(g.index_builds(), builds0 + 2);
    // Nobody is away in DAY: the index holds the people at home.
    g.set_phase(0, 4);
    EXPECT_TRUE(at_home(g));
    for (size_t i = 0; i < g.people().size(); ++i) {
        HumanCompartmentGrid::SegmentHit hit;
        ASSERT_TRUE(g.nearest_to_segment(g.people().home_x[i], g.people().home_y[i],
                                         g.people().home_x[i], g.people().home_y[i], 1.0, hit));
        EXPECT_EQ(hit.person, static_cast<int64_t>(i));
    }
}

TEST(HumanRoutines, I_SetPhaseHomeRestoresThePositionsAndMarksTheIndexStale) {
    HumanCompartmentGrid g = people_at({{2000.0, 2000.0}, {6000.0, 6000.0}}, away_in({1, 2}));
    g.set_phase(1, 0);
    ASSERT_FALSE(at_home(g));
    const int64_t builds = g.index_builds();
    g.set_phase(HumanCompartmentGrid::kPhaseHome, 0);
    EXPECT_TRUE(at_home(g));                         // the debug dump, the viz and the tests see the house
    EXPECT_TRUE(g.index_stale());                    // ... but the index is not rebuilt for it
    EXPECT_EQ(g.index_phase(), HumanCompartmentGrid::kPhaseHome);
    EXPECT_EQ(g.index_builds(), builds);
    g.set_phase(0, 1);                               // the next day's DAY rebuilds it
    EXPECT_FALSE(g.index_stale());
    EXPECT_EQ(g.index_builds(), builds + 1);
}

TEST(HumanRoutines, I_SetPhaseWithTheMechanismOffNeverMovesNorRebuilds) {
    HumanCompartmentGrid g = people_at({{2000.0, 2000.0}, {6000.0, 6000.0}}, MobilityConfig{});
    const int64_t builds = g.index_builds();
    for (int p = 0; p < kMobilityPhases; ++p) g.set_phase(p, 2);
    g.set_phase(HumanCompartmentGrid::kPhaseHome, 2);
    EXPECT_EQ(g.index_builds(), builds);
    EXPECT_TRUE(at_home(g));
    EXPECT_FALSE(g.index_stale());
    EXPECT_THROW(people_at({{1.0, 1.0}}, away_in({1})).set_phase(4, 0), std::invalid_argument);
}

TEST(HumanRoutines, J_TheIndexOfAPhaseIsInvalidatedWhenThePeopleChange) {
    HumanCompartmentGrid g = people_at({{2000.0, 2000.0}, {6000.0, 6000.0}}, away_in({1}));
    g.set_phase(1, 0);
    ASSERT_TRUE(g.has_spatial_index());
    // set_individuals replaces the population: the index of the phase goes (R-9).
    g.set_individuals({HumanSeed{3000.0, 3000.0}});
    EXPECT_FALSE(g.has_spatial_index());
    EXPECT_EQ(g.index_phase(), HumanCompartmentGrid::kPhaseHome);
    EXPECT_FALSE(g.index_stale());
    HumanCompartmentGrid::SegmentHit hit;
    EXPECT_FALSE(g.nearest_to_segment(3000.0, 3000.0, 3000.0, 3000.0, 50.0, hit));
    EXPECT_TRUE(at_home(g));
}

TEST(HumanRoutines, J_AStaleIndexIsRefusedInDebugBuilds) {
    HumanCompartmentGrid g = people_at({{2000.0, 2000.0}}, away_in({1}));
    g.set_phase(1, 0);
    g.set_phase(HumanCompartmentGrid::kPhaseHome, 0);
    ASSERT_TRUE(g.index_stale());
    HumanCompartmentGrid::SegmentHit hit;
#ifndef NDEBUG
    EXPECT_DEATH(g.nearest_to_segment(2000.0, 2000.0, 2000.0, 2000.0, 50.0, hit), "stale");
#else
    GTEST_LOG_(INFO) << "release build: the stale-index assertion is compiled out; index_stale() is the observable";
#endif
    g.set_phase(1, 1);                               // a phase makes it usable again
    EXPECT_FALSE(g.index_stale());
}

TEST(HumanRoutines, K_ALockedPersonWhoMovedFarAwayIsLostAtTheFirstTrackStep) {
    const CascadeParams cp = CascadeParams::for_species(MosquitoSpeciesId::ANOPHELES_COLUZZII);
    // EVENING: at home; NIGHT: away (a displacement well beyond the olfactory band).
    MobilityConfig cfg = away_in({2});
    uint64_t seed = 1;
    HumanCompartmentGrid g = people_at({{5000.0, 5000.0}}, cfg, seed);
    while (std::hypot(g.displacement(0).first, g.displacement(0).second) < 3.0 * cp.olfactory_radius_m) {
        ASSERT_LT(++seed, 500u);
        g = people_at({{5000.0, 5000.0}}, cfg, seed);
    }
    const double budget_s = cp.directed_flight_budget_h * 3600.0;
    auto locked_female = [&]() {
        FlightState fs;
        fs.x = 5010.0;
        fs.y = 5000.0;
        fs.locked_person = 0;                        // locked in the previous phase
        fs.stage = CascadeStage::PLUME;
        fs.flight_used_s = budget_s - 0.01;          // 10 ms left: one decision, no more
        return fs;
    };
    Prng r1(5), r2(5);
    // Control: the person is where she was (EVENING) -> the lock holds.
    g.set_phase(1, 0);
    FlightState control = locked_female();
    const PhaseOutcome o1 = fly_phase(cp, g, control, 1, WindSample{}, 10000.0, 10000.0, r1);
    EXPECT_EQ(control.locked_person, 0);
    EXPECT_FALSE(o1.landed);
    // NIGHT: the person is > 3 * olfactory_radius_m away -> back to activation.
    g.set_phase(2, 0);
    FlightState moved = locked_female();
    const PhaseOutcome o2 = fly_phase(cp, g, moved, 2, WindSample{}, 10000.0, 10000.0, r2);
    EXPECT_EQ(moved.locked_person, -1);
    EXPECT_FALSE(o2.landed);
}

TEST(HumanRoutines, N_TwoPeopleAtTheSameExactPositionTheGreaterIndexWins) {
    HumanCompartmentGrid g = people_at({{4000.0, 4000.0}, {4000.0, 4000.0}, {4000.0, 4000.0}}, MobilityConfig{});
    HumanCompartmentGrid::SegmentHit hit;
    ASSERT_TRUE(g.nearest_to_segment(4010.0, 4000.0, 4010.0, 4000.0, 50.0, hit));
    EXPECT_EQ(hit.person, 2);                         // `d2 <= best_d2`: the last one visited
    EXPECT_DOUBLE_EQ(hit.d_min, 10.0);
    // The order of the visit is the order of the bin, i.e. of the index: stable.
    HumanCompartmentGrid::SegmentHit again;
    ASSERT_TRUE(g.nearest_to_segment(4010.0, 4000.0, 4010.0, 4000.0, 50.0, again));
    EXPECT_EQ(again.person, hit.person);
}

// -- The day pass on a small rig ---------------------------------------------

AOI rig_aoi() {
    AOI aoi;
    aoi.west = 0.0;
    aoi.east = 0.045;     // 5 cells of 1 km
    aoi.south = 0.0;
    aoi.north = 0.045;
    aoi.crs = "EPSG:4326";
    aoi.slug = "mobility-rig";
    aoi.resolution_m = 1000;
    aoi.scale = "regional";
    return aoi;
}

class StubQ : public RoundModel {
public:
    double q(const RoundContext&) const override { return 0.7; }
    std::string version() const override { return "stub-q-0.7"; }
};

struct Rig {
    AOI aoi = rig_aoi();
    std::unique_ptr<MosquitoSubmodel> sub;
    std::unique_ptr<HumanCompartmentGrid> grid;
    HostLandscape hosts;

    // `n_fem` females at the centre of the middle cell, `n_people` people spread
    // over a 600 m square around them, animals in every cell (the whole decision
    // tree of the day is exercised: person, animal jump, D-F).
    Rig(const MobilityConfig& cfg, HeuristicMode mode, int threads, int n_fem = 400, int n_people = 120,
        uint64_t seed = 77) {
        const int32_t H = cells_per_side_h(aoi), W = aoi.cells_per_side();
        std::vector<HostCell> cells(static_cast<size_t>(H) * static_cast<size_t>(W));
        for (auto& c : cells) {
            c.humans_present = 300.0f;
            c.chickens_present = 150.0f;
        }
        hosts = HostLandscape::from_cells(H, W, cells);
        ScenarioSpec spec;
        spec.id = "mobility-rig";
        spec.seed = seed;
        spec.days = 1;
        for (int i = 0; i < n_fem; ++i) {
            ScenarioAgent a;
            a.x = 2500.0;
            a.y = 2500.0;
            a.sex = AdultSex::FEMALE;
            a.state = GonotrophicState::HOST_SEEKING;
            spec.agents.push_back(a);
        }
        const AOI aoi_copy = aoi;
        auto locate = [aoi_copy](double x, double y) {
            ScenarioCell c;
            xy_to_cell(aoi_copy, x, y, c.row, c.col);
            const LonLat ll = xy_to_lonlat(aoi_copy, x, y);
            c.lon = ll.lon;
            c.lat = ll.lat;
            return c;
        };
        sub = std::make_unique<MosquitoSubmodel>(std::vector<SeedInstruction>{}, seed);
        sub->seed_scenario(spec, locate);
        sub->init_positions(aoi);
        grid = std::make_unique<HumanCompartmentGrid>();
        grid->init(H, W, std::vector<float>(static_cast<size_t>(H) * static_cast<size_t>(W), 0.0f), 12, 20, 180,
                   false, 0.0, 1000.0, 5);
        grid->set_mobility(cfg);
        std::vector<HumanSeed> people;
        Prng pr(99);
        for (int i = 0; i < n_people; ++i) {
            HumanSeed p;
            p.x = 2200.0 + 600.0 * pr.uniform_double();
            p.y = 2200.0 + 600.0 * pr.uniform_double();
            people.push_back(p);
        }
        grid->set_individuals(people);
        const CascadeParams cp = CascadeParams::for_species(MosquitoSpeciesId::ANOPHELES_COLUZZII);
        grid->build_spatial_index(cp.co2_activation_radius_m / 4.0);
        sub->set_human_compartment_grid(grid.get());     // the writable form: the mechanism moves the people
        sub->set_cascade(cp, 424242);
        sub->set_host_landscape(&hosts);
        SpeciesParams sp = species_params_for(MosquitoSpeciesId::ANOPHELES_COLUZZII);
        sp.p_animal = 0.3f;
        sub->set_species(sp);
        sub->set_flight_threads(threads);
        sub->set_heuristic_mode(mode);
        if (mode == HeuristicMode::APPROX) sub->set_round_model(std::make_shared<StubQ>());
    }

    void run_day(int day = 0) {
        int64_t att = 0, feeds = 0;
        sub->bite_ledger_mutable().reset_day();
        sub->cascade_feeding_pass(aoi, day, att, feeds);
    }
    std::vector<BiteEvent> events() const { return sub->bite_ledger().events_today(); }
};

bool same_event(const BiteEvent& a, const BiteEvent& b) {
    return a.day == b.day && a.phase == b.phase && a.mosquito_uid == b.mosquito_uid &&
           a.human_id == b.human_id && a.person_index == b.person_index && a.host == b.host &&
           a.row == b.row && a.col == b.col && a.x == b.x && a.y == b.y &&
           a.infectious_vector == b.infectious_vector && a.vector_infected == b.vector_infected;
}

void expect_same_events(const std::vector<BiteEvent>& a, const std::vector<BiteEvent>& b, const char* what) {
    ASSERT_EQ(a.size(), b.size()) << what;
    for (size_t k = 0; k < a.size(); ++k) EXPECT_TRUE(same_event(a[k], b[k])) << what << " event " << k;
}

void expect_same_stats(const RoundStats& a, const RoundStats& b) {
    EXPECT_EQ(a.female_days, b.female_days);
    EXPECT_EQ(a.human_rounds, b.human_rounds);
    EXPECT_EQ(a.no_human_rounds, b.no_human_rounds);
    EXPECT_EQ(a.split_person, b.split_person);
    EXPECT_EQ(a.split_animal, b.split_animal);
    EXPECT_EQ(a.df_encounters, b.df_encounters);
    EXPECT_EQ(a.df_misses, b.df_misses);
    EXPECT_EQ(a.human_meals, b.human_meals);
}

TEST(HumanRoutines, A_SwitchedOffRunsTheClassicPathWithoutSetPhase) {
    MobilityConfig radius_zero = yaml_mobility();
    radius_zero.out_radius_person_m = 0.0f;
    MobilityConfig fractions_zero = yaml_mobility();
    for (int p = 0; p < kMobilityPhases; ++p) fractions_zero.out_fraction[p][0] = fractions_zero.out_fraction[p][1] = 0.0f;
    for (const HeuristicMode mode : {HeuristicMode::ORACLE, HeuristicMode::APPROX}) {
        Rig base(MobilityConfig{}, mode, 1);
        base.run_day();
        ASSERT_GT(base.events().size(), 20u);
        for (const MobilityConfig& cfg : {radius_zero, fractions_zero}) {
            Rig off(cfg, mode, 1);
            off.run_day();
            expect_same_events(base.events(), off.events(), "off configurations");
            expect_same_stats(base.sub->round_stats(), off.sub->round_stats());
        }
        // No set_phase at all: the one index of the start is the only one ever built.
        EXPECT_EQ(base.grid->index_builds(), 1);
        EXPECT_EQ(base.grid->index_phase(), HumanCompartmentGrid::kPhaseHome);
        EXPECT_FALSE(base.grid->index_stale());
        EXPECT_TRUE(at_home(*base.grid));
    }
}

TEST(HumanRoutines, P_PhaseMajorLoopEqualsTheClassicLoopWhenNobodyMoves) {
    // The mechanism is "on" (R > 0, a fraction > 0) but the fraction is so small that
    // nobody is ever away: the phase-major loop must give exactly the classic day.
    MobilityConfig still = away_in({0, 1, 2, 3});
    for (int p = 0; p < kMobilityPhases; ++p) still.out_fraction[p][0] = still.out_fraction[p][1] = 1e-12f;
    ASSERT_TRUE(still.enabled());
    for (const HeuristicMode mode : {HeuristicMode::ORACLE, HeuristicMode::APPROX}) {
        Rig classic(MobilityConfig{}, mode, 1);
        classic.run_day();
        Rig major(still, mode, 1);
        major.run_day();
        ASSERT_GT(classic.events().size(), 20u);
        expect_same_events(classic.events(), major.events(), heuristic_mode_name(mode));
        expect_same_stats(classic.sub->round_stats(), major.sub->round_stats());
        for (int64_t i = 0; i < classic.sub->soa().n_alive; ++i) {
            const size_t si = static_cast<size_t>(i);
            ASSERT_EQ(classic.sub->soa().pos_x[si], major.sub->soa().pos_x[si]) << si;
            ASSERT_EQ(classic.sub->soa().pos_y[si], major.sub->soa().pos_y[si]) << si;
            ASSERT_EQ(classic.sub->soa().cascade_stage[si], major.sub->soa().cascade_stage[si]) << si;
        }
    }
}

TEST(HumanRoutines, P_TheOrderOfTheFemalesInTheParallelLoopDoesNotMatter) {
    // PLAN-DEVIATION: the plan asks for "two orders of the females"; the stream of
    // a female is keyed by her uid, which the SoA position assigns, so a permuted
    // SoA is a different population. What can change is the ORDER IN WHICH the flights
    // run: 1, 4 and 8 threads with dynamic scheduling give different orders, and
    // the apply pass is serial in SoA order.
    const MobilityConfig on = yaml_mobility();
    for (const HeuristicMode mode : {HeuristicMode::ORACLE, HeuristicMode::APPROX}) {
        Rig one(on, mode, 1);
        one.run_day();
        ASSERT_GT(one.events().size(), 20u);
        for (const int threads : {4, 8}) {
            Rig many(on, mode, threads);
            many.run_day();
            expect_same_events(one.events(), many.events(), "threads");
            expect_same_stats(one.sub->round_stats(), many.sub->round_stats());
        }
    }
}

TEST(HumanRoutines, A_OnTheEventCarriesThePositionOfThePhaseAndTheDayEndsAtHome) {
    MobilityConfig cfg = away_in({0, 1, 2, 3});
    for (int p = 0; p < kMobilityPhases; ++p) cfg.out_fraction[p][0] = cfg.out_fraction[p][1] = 0.5f;
    Rig r(cfg, HeuristicMode::ORACLE, 1);
    const int64_t builds0 = r.grid->index_builds();
    const int day = 6;
    r.run_day(day);
    // DAY (for q), then one per phase with flight; the idempotent set_phase absorbs a DAY with flight.
    const CascadeParams cp = CascadeParams::for_species(MosquitoSpeciesId::ANOPHELES_COLUZZII);
    int expected = 1;
    for (int p = 1; p < kMobilityPhases; ++p) expected += cp.phase_flight_seconds(p) > 0.0 ? 1 : 0;
    EXPECT_EQ(r.grid->index_builds() - builds0, expected);
    EXPECT_TRUE(at_home(*r.grid));                   // set_phase(HOME) at the end of the flight
    EXPECT_TRUE(r.grid->index_stale());
    int away = 0, human = 0;
    for (const BiteEvent& e : r.events()) {
        if (e.host != HostType::HUMAN) continue;
        ++human;
        const size_t pi = static_cast<size_t>(e.person_index);
        const auto pos = r.grid->position(pi, e.phase, day);
        EXPECT_EQ(e.x, pos.first);
        EXPECT_EQ(e.y, pos.second);
        // The cell of the event is the home cell (§4.5).
        const int32_t cell = r.grid->people().cell_id[pi];
        EXPECT_EQ(e.row, cell / r.grid->w());
        EXPECT_EQ(e.col, cell % r.grid->w());
        if (r.grid->is_out(pi, e.phase, day)) {
            ++away;
            EXPECT_TRUE(e.x != r.grid->people().home_x[pi] || e.y != r.grid->people().home_y[pi]);
        } else {
            EXPECT_EQ(e.x, r.grid->people().home_x[pi]);
            EXPECT_EQ(e.y, r.grid->people().home_y[pi]);
        }
    }
    EXPECT_GT(human, 20);
    EXPECT_GT(away, 0) << "no bite on a person who was away: the test does not exercise the mechanism";
    // The indoor mask is the one of the day.
    EXPECT_EQ(r.grid->indoor_mask_day(), day);
}

TEST(HumanRoutines, A_TwoDaysGiveTwoDifferentMasksAndTheSameDestination) {
    MobilityConfig cfg = away_in({0, 1, 2, 3});
    for (int p = 0; p < kMobilityPhases; ++p) {
        cfg.out_fraction[p][0] = cfg.out_fraction[p][1] = 0.5f;
        cfg.indoor_fraction[p] = 0.5f;
    }
    Rig r(cfg, HeuristicMode::ORACLE, 1);
    r.run_day(0);
    const std::vector<uint8_t> mask0 = r.grid->people().indoor_mask;
    const auto o0 = r.grid->displacement(3);
    r.run_day(1);
    EXPECT_EQ(r.grid->indoor_mask_day(), 1);
    EXPECT_NE(mask0, r.grid->people().indoor_mask);
    EXPECT_EQ(o0, r.grid->displacement(3));          // who is away changes; the destination does not
}

}  // namespace
}  // namespace mal_abm_fast
