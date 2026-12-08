// SPDX-License-Identifier: MIT
// test_mating.cpp — the male layer (plan §8, Paso 8b): site assignment at birth
// (reach, accumulation weight, loose, no site), the swarm night (M(s), M_disp(s),
// quotas, the pairing draw), retry without expiry, the male's own survival.
//
// The females are placed IN the site disc by the fixtures: the swarm stimulus of
// the perception cascade (plan §4.1, stage 8c) is not in this step, so nothing
// makes a female arrive by attraction yet. Presence = position inside the disc
// of `mating.swarm_capture_radius_m`, which is what the night pass reads.
#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <memory>
#include <vector>

#include "aoi.hpp"
#include "mosquito_submodel.hpp"
#include "pool_route_fixture.hpp"
#include "seeding.hpp"
#include "swarm_site_field.hpp"
#include "wire.hpp"

namespace {

using namespace mal_abm_fast;
using mal_abm_fast::testing::kPoolFixtureCellM;
using mal_abm_fast::testing::kPoolFixtureH;
using mal_abm_fast::testing::make_pool_fixture_aoi;
using mal_abm_fast::testing::make_pool_fixture_runtime;
using mal_abm_fast::testing::pool_fixture_begin_day;

constexpr double kX0 = 500000.0;   // fixture origin of the tests (metres from the SW corner)
constexpr double kY0 = 500000.0;

ScenarioCell locate(double x, double y) {
    ScenarioCell c;
    c.col = static_cast<int32_t>(x / kPoolFixtureCellM);
    c.row = kPoolFixtureH - 1 - static_cast<int32_t>(y / kPoolFixtureCellM);
    c.lon = x / kPoolFixtureCellM;
    c.lat = y / kPoolFixtureCellM;
    return c;
}

ScenarioAgent agent(double x, double y, AdultSex sex, int32_t site = kSwarmSitePending) {
    ScenarioAgent a;
    a.x = x; a.y = y; a.sex = sex; a.state = GonotrophicState::HOST_SEEKING;
    a.swarm_site_id = site;
    return a;
}

struct Rig {
    AOI aoi = make_pool_fixture_aoi();
    std::unique_ptr<PoolRuntime> pools = make_pool_fixture_runtime(aoi, 30);
    MosquitoSubmodel sub{std::vector<SeedInstruction>{}, 7};
    Rig(const std::vector<ScenarioAgent>& agents, const std::vector<SwarmSite>& sites,
        uint64_t seed = 7) {
        ScenarioSpec spec;
        spec.id = "mating-unit"; spec.seed = seed; spec.days = 5;
        spec.agents = agents;
        sub = MosquitoSubmodel(std::vector<SeedInstruction>{}, seed);
        sub.seed_scenario(spec, locate);
        sub.set_pool_runtime(pools.get());
        sub.set_swarm_field(std::make_shared<SwarmSiteField>(sites), seed ^ 0xABCDEFULL);
    }
    const MosquitoSoA& soa() const { return sub.soa(); }
    int count_site(int32_t id) const {
        int n = 0;
        for (int64_t i = 0; i < soa().n_alive; ++i)
            if (soa().sex[static_cast<size_t>(i)] == 0 && soa().swarm_site_id[static_cast<size_t>(i)] == id) ++n;
        return n;
    }
};

// 100 females in the disc of a site at (kX0, kY0), `n_males` males 20 m away.
std::vector<ScenarioAgent> swarm_population(int n_females, int n_males, double male_dx = 20.0) {
    std::vector<ScenarioAgent> v;
    for (int i = 0; i < n_females; ++i) {   // inside the 5 m capture disc
        const double a = 6.2831853 * i / n_females;
        v.push_back(agent(kX0 + 3.0 * std::cos(a), kY0 + 3.0 * std::sin(a), AdultSex::FEMALE));
    }
    for (int i = 0; i < n_males; ++i) v.push_back(agent(kX0 + male_dx, kY0, AdultSex::MALE));
    return v;
}

const std::vector<SwarmSite> kOneSite = {{0, kX0, kY0, "firewood_pile"}};

TEST(MatingAssignment, MaleBornWithinReachChoosesTheSiteAndFliesToIt) {
    Rig r(swarm_population(100, 60), kOneSite);
    r.sub.assign_pending_males(r.aoi);
    int at_site = 0, loose = 0;
    for (int64_t i = 0; i < r.soa().n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (r.soa().sex[si] != 0) { EXPECT_EQ(r.soa().swarm_site_id[si], kNoSwarmSite) << "a female has no site"; continue; }
        if (r.soa().swarm_site_id[si] == 0) {
            ++at_site;
            // The displacement is within the male budget (50 m/day) and he is AT the site.
            EXPECT_NEAR(r.soa().pos_x[si], kX0, 1.0);
            EXPECT_NEAR(r.soa().pos_y[si], kY0, 1.0);
            EXPECT_LE(20.0, load_config().mating.male_move_capacity_m);
        } else {
            EXPECT_EQ(r.soa().swarm_site_id[si], kNoSwarmSite);
            ++loose;
        }
    }
    // weight(site) = 100 x (1 + n) against w_suelto = 1: loose is rare (~1 % for the first male).
    EXPECT_GE(at_site, 55);
    EXPECT_EQ(at_site + loose, 60);
}

TEST(MatingAssignment, NoSiteWithinReachMeansNoSiteAndNoMovement) {
    Rig r(swarm_population(100, 40, /*male_dx=*/80.0), kOneSite);   // 80 m > 50 m
    r.sub.assign_pending_males(r.aoi);
    for (int64_t i = 0; i < r.soa().n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        EXPECT_EQ(r.soa().swarm_site_id[si], kNoSwarmSite);
        if (r.soa().sex[si] == 0) EXPECT_NEAR(r.soa().pos_x[si], kX0 + 80.0, 1e-3);
    }
}

TEST(MatingAssignment, WithoutFemalesInReachEveryMaleStaysLoose) {
    // weight = H x (1 + n) = 0 for H = 0: only the loose option (w_suelto = 1) is left.
    Rig r(swarm_population(0, 50), kOneSite);
    r.sub.assign_pending_males(r.aoi);
    EXPECT_EQ(r.count_site(0), 0);
}

TEST(MatingAssignment, SitesWithFemalesAttractTheMales) {
    // Two reachable sites; the females are only around site 1.
    const std::vector<SwarmSite> two = {{0, kX0 - 30.0, kY0, "well"}, {1, kX0 + 30.0, kY0, "well"}};
    std::vector<ScenarioAgent> v;
    for (int i = 0; i < 50; ++i) v.push_back(agent(kX0 + 30.0, kY0 + 2.0, AdultSex::FEMALE));
    for (int i = 0; i < 40; ++i) v.push_back(agent(kX0, kY0, AdultSex::MALE));
    Rig r(v, two);
    r.sub.assign_pending_males(r.aoi);
    EXPECT_EQ(r.count_site(0), 0);
    EXPECT_GE(r.count_site(1), 37);   // all but the rare loose
}

TEST(MatingAssignment, IsReproducibleAndDependsOnTheSeed) {
    auto run = [&](uint64_t seed) {
        const std::vector<SwarmSite> two = {{0, kX0 - 20.0, kY0, "well"}, {1, kX0 + 20.0, kY0, "well"}};
        std::vector<ScenarioAgent> v;
        for (int i = 0; i < 40; ++i) v.push_back(agent(kX0, kY0 + 1.0, AdultSex::FEMALE));
        for (int i = 0; i < 80; ++i) v.push_back(agent(kX0, kY0, AdultSex::MALE));
        Rig r(v, two, seed);
        r.sub.assign_pending_males(r.aoi);
        std::vector<int32_t> out;
        for (int64_t i = 0; i < r.soa().n_alive; ++i) out.push_back(r.soa().swarm_site_id[static_cast<size_t>(i)]);
        return out;
    };
    EXPECT_EQ(run(5), run(5));
    EXPECT_NE(run(5), run(6));
}

TEST(MatingAssignment, AccumulationFavoursTheSiteThatAlreadyHasMales) {
    // Two sites with the same females in reach: weights H x (1 + n) give a rich-get-richer
    // split, so over many seeds the split is far from even in most runs.
    int lopsided = 0;
    for (uint64_t seed = 1; seed <= 20; ++seed) {
        const std::vector<SwarmSite> two = {{0, kX0 - 15.0, kY0, "well"}, {1, kX0 + 15.0, kY0, "well"}};
        std::vector<ScenarioAgent> v;
        for (int i = 0; i < 30; ++i) v.push_back(agent(kX0, kY0 + 1.0, AdultSex::FEMALE));
        for (int i = 0; i < 100; ++i) v.push_back(agent(kX0, kY0, AdultSex::MALE));
        Rig r(v, two, seed);
        r.sub.assign_pending_males(r.aoi);
        const int a = r.count_site(0), b = r.count_site(1);
        if (std::abs(a - b) > 20) ++lopsided;
    }
    EXPECT_GE(lopsided, 10);
}

TEST(MatingAssignment, ExplicitScenarioSiteIsHonoured) {
    std::vector<ScenarioAgent> v = {agent(kX0 + 40.0, kY0, AdultSex::MALE, 0),
                                    agent(kX0 + 40.0, kY0, AdultSex::MALE, kNoSwarmSite)};
    Rig r(v, kOneSite);
    r.sub.assign_pending_males(r.aoi);
    EXPECT_EQ(r.soa().swarm_site_id[0], 0);
    EXPECT_EQ(r.soa().swarm_site_id[1], kNoSwarmSite);
}

TEST(MatingAssignment, EmptyFieldMeansNoSiteForEveryMale) {
    Rig r(swarm_population(10, 10), {});
    r.sub.assign_pending_males(r.aoi);
    EXPECT_EQ(r.count_site(0), 0);
    r.sub.swarm_night_pass(0);
    EXPECT_EQ(r.sub.last_day_stats().n_matings, 0);
    EXPECT_EQ(r.sub.last_day_stats().n_males_no_site, 10);
}

// ---- the swarm night ------------------------------------------------------

TEST(MatingNight, QuotasFollowTheFormulaOnAverage) {
    // 100 males at the site and 100 females in its disc, p_mate_male_fraction = 0,072:
    // cupos = 100 x 0,072 = 7,2; p(f) = 1 - exp(-7,2/100); expected pairs = 100 p(f) = 6,95.
    const double expected = 100.0 * (1.0 - std::exp(-100.0 * load_config().mating.p_mate_male_fraction / 100.0));
    double sum = 0.0;
    const int kTrials = 300;
    for (int t = 0; t < kTrials; ++t) {
        std::vector<ScenarioAgent> v = swarm_population(100, 0);
        for (int i = 0; i < 100; ++i) v.push_back(agent(kX0, kY0, AdultSex::MALE, 0));
        Rig r(v, kOneSite, 1000 + t);
        r.sub.swarm_night_pass(0);
        sum += static_cast<double>(r.sub.last_day_stats().n_matings);
        EXPECT_EQ(r.sub.mating_events_today().size(),
                  static_cast<size_t>(r.sub.last_day_stats().n_matings));
    }
    EXPECT_NEAR(sum / kTrials, expected, 0.45);
}

TEST(MatingNight, FewFemalesPresentAreAlmostAllInseminated) {
    // plan §8.1 (a): with fewer females present than quotas, almost all mate in the night.
    int mated = 0, total = 0;
    for (int t = 0; t < 100; ++t) {
        std::vector<ScenarioAgent> v = swarm_population(2, 0);
        for (int i = 0; i < 500; ++i) v.push_back(agent(kX0, kY0, AdultSex::MALE, 0));   // 36 quotas
        Rig r(v, kOneSite, 50 + t);
        r.sub.swarm_night_pass(0);
        mated += static_cast<int>(r.sub.last_day_stats().n_matings);
        total += 2;
    }
    EXPECT_GE(static_cast<double>(mated) / total, 0.95);
}

TEST(MatingNight, FemalesOutsideTheDiscNeverMateAndCountAsUninseminated) {
    std::vector<ScenarioAgent> v;
    for (int i = 0; i < 20; ++i) v.push_back(agent(kX0 + 12.0, kY0, AdultSex::FEMALE));   // 12 m > 5 m disc
    for (int i = 0; i < 300; ++i) v.push_back(agent(kX0, kY0, AdultSex::MALE, 0));
    Rig r(v, kOneSite);
    for (int night = 0; night < 5; ++night) r.sub.swarm_night_pass(night);
    EXPECT_EQ(r.sub.last_day_stats().n_matings, 0);
    EXPECT_EQ(r.sub.last_day_stats().n_females_uninseminated, 20);
    for (int64_t i = 0; i < 20; ++i) EXPECT_EQ(r.soa().nights_uninseminated[static_cast<size_t>(i)], 5);
}

TEST(MatingNight, MalesWithoutSiteDoNotReproduceAndAreCounted) {
    std::vector<ScenarioAgent> v = swarm_population(30, 0);
    for (int i = 0; i < 100; ++i) v.push_back(agent(kX0, kY0, AdultSex::MALE, kNoSwarmSite));
    Rig r(v, kOneSite);
    r.sub.swarm_night_pass(0);
    EXPECT_EQ(r.sub.last_day_stats().n_matings, 0);        // no offer: M_disp = 0
    EXPECT_EQ(r.sub.last_day_stats().n_males_no_site, 100);
    EXPECT_EQ(r.sub.last_day_stats().n_sites_occupied, 0);
}

TEST(MatingNight, RetryWithoutExpiryAndSpermLastsForLife) {
    std::vector<ScenarioAgent> v = swarm_population(100, 0);
    for (int i = 0; i < 100; ++i) v.push_back(agent(kX0, kY0, AdultSex::MALE, 0));
    Rig r(v, kOneSite, 31);
    int64_t previous = 100;
    std::vector<uint8_t> was_inseminated(100, 0);
    for (int night = 0; night < 20; ++night) {
        r.sub.swarm_night_pass(night);
        const int64_t now = r.sub.last_day_stats().n_females_uninseminated;
        EXPECT_LE(now, previous);   // the uninseminated pool only shrinks: no caducity
        previous = now;
        for (size_t f = 0; f < 100; ++f) {
            if (was_inseminated[f]) EXPECT_EQ(r.soa().inseminated[f], 1);   // never reverts
            was_inseminated[f] = r.soa().inseminated[f];
        }
    }
    EXPECT_LT(previous, 100);   // somebody mated over 20 nights
    // A female still unmated has counted every night; an inseminated one stopped counting.
    for (size_t f = 0; f < 100; ++f) {
        if (r.soa().inseminated[f] == 0) EXPECT_EQ(r.soa().nights_uninseminated[f], 20);
        else EXPECT_LE(r.soa().nights_uninseminated[f], 20);
    }
}

TEST(MatingNight, InseminatedMalesStayInTheSwarmButOfferNoQuota) {
    std::vector<ScenarioAgent> v = swarm_population(50, 0);
    for (int i = 0; i < 100; ++i) {
        ScenarioAgent m = agent(kX0, kY0, AdultSex::MALE, 0);
        m.inseminated = true;   // already mated: counts in M(s), not in M_disp(s)
        v.push_back(m);
    }
    Rig r(v, kOneSite);
    r.sub.swarm_night_pass(0);
    EXPECT_EQ(r.sub.last_day_stats().n_matings, 0);
    EXPECT_EQ(r.sub.last_day_stats().n_sites_occupied, 1);
    EXPECT_EQ(r.sub.last_day_stats().swarm_size_max, 100);
}

TEST(MatingNight, AMalePairsAtMostOncePerNightAndPairsAreRecordedOnce) {
    // 3 males, 50 females in the disc: quotas 3 x 0,072 ~ 0,2, pairs can never exceed 3.
    for (int t = 0; t < 60; ++t) {
        std::vector<ScenarioAgent> v = swarm_population(50, 0);
        for (int i = 0; i < 3; ++i) v.push_back(agent(kX0, kY0, AdultSex::MALE, 0));
        Rig r(v, kOneSite, 900 + t);
        r.sub.swarm_night_pass(0);
        EXPECT_LE(r.sub.last_day_stats().n_matings, 3);
        std::vector<int64_t> males, females;
        for (const auto& e : r.sub.mating_events_today()) { males.push_back(e.male_uid); females.push_back(e.female_uid); }
        std::sort(males.begin(), males.end()); std::sort(females.begin(), females.end());
        EXPECT_EQ(std::adjacent_find(males.begin(), males.end()), males.end());
        EXPECT_EQ(std::adjacent_find(females.begin(), females.end()), females.end());
    }
}

TEST(MatingNight, SwarmSizeIsTheAggregateOverTheAssignedMales) {
    // The result depends on the OFFER per site (M, M_disp), not on how the swarm is
    // laid out inside the site: two swarms of equal M give the same quota whatever the
    // positions of their males (option 2 vs option 3, plan §8.3).
    auto pairs_with_male_offset = [&](double dx) {
        double sum = 0.0;
        for (int t = 0; t < 120; ++t) {
            std::vector<ScenarioAgent> v = swarm_population(100, 0);
            for (int i = 0; i < 100; ++i) v.push_back(agent(kX0 + dx, kY0, AdultSex::MALE, 0));
            Rig r(v, kOneSite, 2000 + t);
            r.sub.swarm_night_pass(0);
            sum += static_cast<double>(r.sub.last_day_stats().n_matings);
        }
        return sum / 120.0;
    };
    EXPECT_NEAR(pairs_with_male_offset(0.0), pairs_with_male_offset(40.0), 0.5);
}

// ---- Pairing rule "male_detection" (plan §8.1, new) -------------------------------------

TEST(MatingRule, ProbabilityFormulasForBothRules) {
    MatingCfg quota = load_config().mating;
    quota.pairing_rule = "quota";
    MatingCfg md = quota;
    md.pairing_rule = "male_detection";
    md.male_detection_q = 0.01;
    // male_detection: 1 - (1 - q)^M_disp, whatever the number of females present
    EXPECT_NEAR(swarm_pairing_probability(md, 13, 13, 1), 1.0 - std::pow(0.99, 13.0), 1e-12);
    EXPECT_NEAR(swarm_pairing_probability(md, 13, 13, 100), 1.0 - std::pow(0.99, 13.0), 1e-12);
    EXPECT_NEAR(swarm_pairing_probability(md, 500, 0, 5), 0.0, 1e-12);   // no free male, no pair
    // quota: cupos = M_disp x p x (M/ref)^(-e), shared by the females present
    const double cupos = 100.0 * quota.p_mate_male_fraction *
        std::pow(100.0 / quota.male_swarm_reference_size, -quota.p_mate_size_exponent);
    EXPECT_NEAR(swarm_pairing_probability(quota, 100, 100, 100), 1.0 - std::exp(-cupos / 100.0), 1e-12);
    EXPECT_NEAR(swarm_pairing_probability(quota, 100, 100, 2), 1.0 - std::exp(-cupos / 2.0), 1e-12);
}

TEST(MatingRule, MaleDetectionOneFemaleAgainstThirteenMales) {
    // Diabaté 2009 design in miniature: one tethered female inside a swarm of 13 free males.
    MatingCfg md = load_config().mating;
    md.pairing_rule = "male_detection";
    const double expected = 1.0 - std::pow(1.0 - md.male_detection_q, 13.0);
    int mated = 0;
    const int kTrials = 3000;
    for (int t = 0; t < kTrials; ++t) {
        std::vector<ScenarioAgent> v = swarm_population(1, 0);
        for (int i = 0; i < 13; ++i) v.push_back(agent(kX0, kY0, AdultSex::MALE, 0));
        Rig r(v, kOneSite, 7000 + t);
        r.sub.set_mating_override(md);
        r.sub.swarm_night_pass(0);
        mated += static_cast<int>(r.sub.last_day_stats().n_matings);
    }
    EXPECT_NEAR(static_cast<double>(mated) / kTrials, expected, 0.02);
}

TEST(MatingRule, Diabate2009ReplicaOnTheEngine) {
    // 1:1 replica of Diabaté et al. 2009: 455 tethered females released into 94 M-form
    // swarms; 47 (10,33 %) inseminated. Swarm sizes: log-normal with median 13 males and
    // σ = 0,7 (the paper reports 5–74), taken at stratified quantiles so the design is
    // deterministic; 79 swarms receive 5 females and 15 receive 4 (total 455).
    MatingCfg md = load_config().mating;
    md.pairing_rule = "male_detection";
    const double q = md.male_detection_q;
    const int kSites = 94;
    auto phi = [](double z) { return 0.5 * std::erfc(-z / std::sqrt(2.0)); };
    std::vector<int> M(kSites), n(kSites);
    std::vector<SwarmSite> sites;
    double expected = 0.0;
    for (int i = 0; i < kSites; ++i) {
        const double u = (i + 0.5) / kSites;
        double lo = -8.0, hi = 8.0;
        for (int it = 0; it < 80; ++it) {
            const double mid = 0.5 * (lo + hi);
            if (phi(mid) < u) lo = mid; else hi = mid;
        }
        const double z = 0.5 * (lo + hi);
        M[i] = std::clamp(static_cast<int>(std::lround(13.0 * std::exp(0.7 * z))), 5, 74);
        n[i] = i < 79 ? 5 : 4;
        expected += n[i] * (1.0 - std::pow(1.0 - q, M[i]));
        sites.push_back({i, kX0 + 25.0 * (i % 10), kY0 + 25.0 * (i / 10), "firewood_pile"});
    }
    // The configured q reproduces the paper's fraction (calibration check, absolute ±0,001).
    EXPECT_NEAR(expected / 455.0, 47.0 / 455.0, 0.001);

    double sum = 0.0;
    const int kTrials = 150;
    for (int t = 0; t < kTrials; ++t) {
        std::vector<ScenarioAgent> v;
        for (int i = 0; i < kSites; ++i) {
            const double sx = kX0 + 25.0 * (i % 10), sy = kY0 + 25.0 * (i / 10);
            for (int j = 0; j < n[i]; ++j) {
                const double a = 6.2831853 * j / n[i];
                v.push_back(agent(sx + 3.0 * std::cos(a), sy + 3.0 * std::sin(a), AdultSex::FEMALE));
            }
            for (int j = 0; j < M[i]; ++j) v.push_back(agent(sx, sy, AdultSex::MALE, i));
        }
        Rig r(v, sites, 9000 + t);
        r.sub.set_mating_override(md);
        r.sub.swarm_night_pass(0);
        sum += static_cast<double>(r.sub.last_day_stats().n_matings);
    }
    const double mean = sum / kTrials;
    EXPECT_NEAR(mean, expected, 2.5);   // about 5 standard errors of the mean over 150 trials
    EXPECT_NEAR(mean / 455.0, 47.0 / 455.0, 0.012);
}

// ---- the male's own survival ----------------------------------------------

TEST(MaleSurvival, MalesDieFasterThanFemalesWithTheirOwnRate) {
    const int kN = 3000;
    std::vector<ScenarioAgent> v;
    for (int i = 0; i < kN; ++i) {
        v.push_back(agent(kX0, kY0, AdultSex::MALE, kNoSwarmSite));
        v.push_back(agent(kX0, kY0, AdultSex::FEMALE));
    }
    Rig r(v, {});
    pool_fixture_begin_day(*r.pools, 0);
    r.sub.advance_day(r.aoi);
    int64_t males = 0, females = 0;
    for (int64_t i = 0; i < r.soa().n_alive; ++i) {
        (r.soa().sex[static_cast<size_t>(i)] == 0 ? males : females)++;
    }
    const double ratio = static_cast<double>(males) / static_cast<double>(females);
    // basal survival 0,773 (male) / 0,87 (female), same thermal curve: ratio ~ 0,889.
    const double expected = load_config().species.rows.at("coluzzii").male_daily_survival /
                            load_config().adults.daily_mort_basal;
    EXPECT_LT(males, females);
    EXPECT_NEAR(ratio, expected, 0.05);
}

TEST(MaleSurvival, AMaleWithASiteDoesNotDieForHavingNone) {
    // Survival does not depend on the site (§8.2): with site and without site agree.
    const int kN = 4000;
    std::vector<ScenarioAgent> v;
    for (int i = 0; i < kN; ++i) {
        v.push_back(agent(kX0, kY0, AdultSex::MALE, 0));
        v.push_back(agent(kX0, kY0, AdultSex::MALE, kNoSwarmSite));
    }
    Rig r(v, kOneSite);
    pool_fixture_begin_day(*r.pools, 0);
    r.sub.advance_day(r.aoi);
    int64_t with = 0, without = 0;
    for (int64_t i = 0; i < r.soa().n_alive; ++i) {
        (r.soa().swarm_site_id[static_cast<size_t>(i)] == 0 ? with : without)++;
    }
    EXPECT_NEAR(static_cast<double>(with) / static_cast<double>(without), 1.0, 0.06);
}

TEST(MaleSurvival, SoaFieldsFollowTheirAgentThroughCompaction) {
    std::vector<ScenarioAgent> v;
    for (int i = 0; i < 400; ++i) {
        ScenarioAgent m = agent(kX0, kY0, AdultSex::MALE, i % 2 == 0 ? 0 : kNoSwarmSite);
        m.inseminated = (i % 3 == 0);
        v.push_back(m);
    }
    Rig r(v, kOneSite);
    pool_fixture_begin_day(*r.pools, 0);
    r.sub.advance_day(r.aoi);   // deaths compact the SoA
    for (int64_t k = 0; k < r.soa().n_alive; ++k) {
        const size_t si = static_cast<size_t>(k);
        const int64_t uid = r.soa().uid[si];
        EXPECT_EQ(r.soa().swarm_site_id[si], uid % 2 == 0 ? 0 : kNoSwarmSite) << "uid " << uid;
        if (uid % 3 == 0) EXPECT_EQ(r.soa().inseminated[si], 1) << "uid " << uid;
    }
    EXPECT_EQ(r.soa().swarm_site_id.size(), r.soa().uid.size());
    EXPECT_EQ(r.soa().inseminated.size(), r.soa().uid.size());
    EXPECT_EQ(r.soa().nights_uninseminated.size(), r.soa().uid.size());
}

TEST(MaleSurvival, SpeciesRowCarriesTheMaleRates) {
    const SpeciesParams sp = species_params_for(MosquitoSpeciesId::ANOPHELES_COLUZZII);
    EXPECT_DOUBLE_EQ(sp.male_daily_survival, 0.773);
    EXPECT_DOUBLE_EQ(sp.male_ratio, 0.5);
}

// ---- diagnostics (E43, §8.7) -----------------------------------------------

TEST(SwarmStudy, ConcentrationAndTurnoverAreMeasured) {
    // Two sites, 90 males on one and 10 on the other: gini = 0,4 over the two sites.
    const std::vector<SwarmSite> two = {{0, kX0, kY0, "well"}, {1, kX0 + 100.0, kY0, "well"}};
    std::vector<ScenarioAgent> v;
    for (int i = 0; i < 90; ++i) v.push_back(agent(kX0, kY0, AdultSex::MALE, 0));
    for (int i = 0; i < 10; ++i) v.push_back(agent(kX0 + 100.0, kY0, AdultSex::MALE, 1));
    Rig r(v, two);
    r.sub.swarm_night_pass(0);
    const auto& s = r.sub.last_day_stats();
    EXPECT_EQ(s.n_sites_occupied, 2);
    EXPECT_EQ(s.swarm_size_max, 90);
    EXPECT_NEAR(s.swarm_gini, 0.4, 1e-9);
    EXPECT_EQ(s.n_sites_turnover, 2);   // both appear on the first night
    r.sub.swarm_night_pass(1);
    EXPECT_EQ(r.sub.last_day_stats().n_sites_turnover, 0);   // nothing changed
}

}  // namespace
