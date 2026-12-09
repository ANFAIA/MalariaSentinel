// SPDX-License-Identifier: MIT
// test_swarm_stimulus.cpp — the swarm as a source of stimulus of the perception
// cascade (plan individualization-and-movement §4.1, Paso 8c): bands of the swarm,
// competition with the people by DEPTH of band, roulette on a tie, the swarm window,
// the inseminated female (w = 0) and the emergent presence that feeds the swarm night.
#include <gtest/gtest.h>

#include <cmath>
#include <cstdint>
#include <memory>
#include <vector>

#include "mal_abm_fast/aoi.hpp"
#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/host_cascade.hpp"
#include "mal_abm_fast/human_state.hpp"
#include "mal_abm_fast/mosquito_submodel.hpp"
#include "mal_abm_fast/species_params.hpp"
#include "mal_abm_fast/swarm_site_field.hpp"
#include "pool_route_fixture.hpp"

namespace mal_abm_fast {
namespace {

constexpr double kCx = 5000.0, kCy = 5000.0;   // the female (a 10 x 10 km world)

HumanCompartmentGrid world(const std::vector<std::pair<double, double>>& people) {
    HumanCompartmentGrid g;
    g.init(10, 10, std::vector<float>(100, 0.0f), 5, 10, 30, false, 0.0, 1000.0, 1);
    std::vector<HumanSeed> seeds;
    for (const auto& [x, y] : people) {
        HumanSeed s; s.x = x; s.y = y; seeds.push_back(s);
    }
    g.set_individuals(seeds);
    g.build_spatial_index(25.0);
    return g;
}

CascadeParams params() { return CascadeParams::for_species(MosquitoSpeciesId::ANOPHELES_COLUZZII); }

SwarmStimulus stimulus(const SwarmSiteField& field) {
    const MatingCfg& mc = load_config().mating;
    SwarmStimulus s;
    s.field = &field;
    s.olfactory_radius_m = mc.swarm_olfactory_radius_m;
    s.visual_radius_m = mc.swarm_visual_radius_m;
    s.capture_radius_m = mc.swarm_capture_radius_m;
    s.weight = mc.swarm_attraction_weight;
    s.size_exponent = mc.swarm_attraction_size_exponent;
    s.reference_size = mc.male_swarm_reference_size;
    s.person_weight = static_cast<double>(species_params_for(MosquitoSpeciesId::ANOPHELES_COLUZZII).pref_human);
    return s;
}

SwarmSiteField one_site(double x, double y) { return SwarmSiteField({{0, x, y, "firewood_pile"}}); }

struct Result { bool swarm = false; bool person = false; };

// One female-evening (phase 1): who does she go to?
Result evening(const HumanCompartmentGrid& g, const SwarmStimulus* sw, uint64_t seed, int phase = kEveningPhase) {
    FlightState fs; fs.x = kCx; fs.y = kCy;
    Prng rng(seed);
    const PhaseOutcome o = fly_phase(params(), g, fs, phase, WindSample{}, 10000, 10000, rng, sw);
    return {o.swarm_site >= 0, o.landed};
}

struct Tally { int swarm = 0, person = 0, n = 0; };
Tally many(const HumanCompartmentGrid& g, const SwarmStimulus* sw, int n, int phase = kEveningPhase) {
    Tally t;
    for (int k = 0; k < n; ++k) {
        const Result r = evening(g, sw, 1000 + static_cast<uint64_t>(k), phase);
        t.swarm += r.swarm ? 1 : 0;
        t.person += r.person ? 1 : 0;
        ++t.n;
    }
    return t;
}

TEST(SwarmStimulus, ConfigKeysAreThePlanValues) {
    const MatingCfg& mc = load_config().mating;
    EXPECT_DOUBLE_EQ(mc.swarm_olfactory_radius_m, 30.0);
    EXPECT_DOUBLE_EQ(mc.swarm_visual_radius_m, 10.0);
    EXPECT_DOUBLE_EQ(mc.swarm_capture_radius_m, 0.7);
    EXPECT_DOUBLE_EQ(mc.swarm_attraction_weight, 1.0);
    EXPECT_DOUBLE_EQ(mc.swarm_attraction_size_exponent, 0.0);
}

TEST(SwarmStimulus, OlfactoryBandLeadsTheFemaleToTheCaptureDisc) {
    auto g = world({});
    const auto field = one_site(kCx + 22.0, kCy);   // olfactory band (10 < 22 <= 30)
    const SwarmStimulus sw = stimulus(field);
    const Tally t = many(g, &sw, 200);
    EXPECT_EQ(t.swarm, t.n);                         // all arrive: the swarm is the only stimulus
    EXPECT_EQ(t.person, 0);
}

TEST(SwarmStimulus, BeyondTheOlfactoryBandTheSwarmIsNotSensed) {
    auto g = world({});
    const auto field = one_site(kCx + 400.0, kCy);   // far beyond the 30 m band
    const SwarmStimulus sw = stimulus(field);
    EXPECT_EQ(many(g, &sw, 100).swarm, 0);           // only by chance of the walk, which is nil here
}

TEST(SwarmStimulus, ASweptStepEntersTheBandEvenIfItsEndPointDoesNot) {
    // The site is 40 m away (outside the 30 m band). A 50 m exploration step whose heading is
    // within asin(30/40) = 48 degrees of the site crosses the band: the step ends at the entry
    // and she is led to the disc, even when the step would end beyond the site. A walk judged by
    // its end point would only enter when the point of arrival fell inside the disc.
    auto g = world({});
    const auto field = one_site(kCx + 40.0, kCy);
    const SwarmStimulus sw = stimulus(field);
    const int n = 600;
    const Tally t = many(g, &sw, n);
    EXPECT_GT(static_cast<double>(t.swarm) / n, 0.22);   // ~27 % of the first steps cross the band
    EXPECT_LT(static_cast<double>(t.swarm) / n, 0.60);   // and not all of the walks
}

TEST(SwarmStimulus, DeeperBandWinsSwarmVisualOverPersonOlfactory) {
    // Swarm at 8 m (visual) and a person at 40 m (olfactory): the swarm wins whatever pref says.
    auto g = world({{kCx - 40.0, kCy}});
    const auto field = one_site(kCx + 8.0, kCy);
    const SwarmStimulus sw = stimulus(field);
    const Tally t = many(g, &sw, 300);
    EXPECT_EQ(t.swarm, t.n);
    EXPECT_EQ(t.person, 0);
}

TEST(SwarmStimulus, DeeperBandWinsPersonVisualOverSwarmOlfactory) {
    // A person at 0.3 m (visual band, 0.485 m) and a swarm at 20 m (olfactory): the person wins.
    auto g = world({{kCx - 0.3, kCy}});
    const auto field = one_site(kCx + 20.0, kCy);
    const SwarmStimulus sw = stimulus(field);
    const Tally t = many(g, &sw, 200);
    EXPECT_EQ(t.swarm, 0);
    EXPECT_EQ(t.person, t.n);
}

TEST(SwarmStimulus, SwarmOlfactoryBeatsPersonOnlyInTheCo2Band) {
    // Swarm at 20 m (olfactory) and a person at 80 m (CO2 only): the swarm wins.
    auto g = world({{kCx - 80.0, kCy}});
    const auto field = one_site(kCx + 20.0, kCy);
    const SwarmStimulus sw = stimulus(field);
    const Tally t = many(g, &sw, 200);
    EXPECT_EQ(t.swarm, t.n);
    EXPECT_EQ(t.person, 0);
}

TEST(SwarmStimulus, TieOfBandIsARouletteWeightedByPrefAndSwarmWeight) {
    // Person at 25 m and swarm at 25 m, both olfactory: P(swarm) = w / (w + pref.human).
    auto g = world({{kCx - 25.0, kCy}});
    const auto field = one_site(kCx + 25.0, kCy);
    SwarmStimulus sw = stimulus(field);
    for (const double w : {1.0, 3.0}) {
        sw.weight = w;
        const int n = 3000;
        const Tally t = many(g, &sw, n);
        const double p = w / (w + sw.person_weight);
        const double sd = std::sqrt(p * (1.0 - p) / n);
        EXPECT_NEAR(static_cast<double>(t.swarm) / n, p, 4.0 * sd + 0.01) << "w = " << w;
        EXPECT_NEAR(static_cast<double>(t.person) / n, 1.0 - p, 4.0 * sd + 0.02) << "w = " << w;
    }
}

TEST(SwarmStimulus, SizeExponentWeighsTheSwarmByItsMales) {
    auto g = world({{kCx - 25.0, kCy}});
    const auto field = one_site(kCx + 25.0, kCy);
    SwarmStimulus sw = stimulus(field);
    sw.size_exponent = 1.0;
    const std::vector<int64_t> sizes = {400};      // M/ref = 4 with ref = 100
    sw.sizes = &sizes;
    EXPECT_DOUBLE_EQ(sw.site_weight(0), 4.0 * sw.weight);
    const int n = 2000;
    const Tally t = many(g, &sw, n);
    const double p = 4.0 / (4.0 + sw.person_weight);
    EXPECT_NEAR(static_cast<double>(t.swarm) / n, p, 4.0 * std::sqrt(p * (1 - p) / n) + 0.01);
    // beta = 0 ignores the sizes.
    sw.size_exponent = 0.0;
    EXPECT_DOUBLE_EQ(sw.site_weight(0), sw.weight);
}

TEST(SwarmStimulus, OutsideTheWindowThePersonIsTheOnlyCandidate) {
    // Tie geometry, but in the NIGHT phase (2): w_swarm = 0, everyone goes to the person.
    auto g = world({{kCx - 25.0, kCy}});
    const auto field = one_site(kCx + 25.0, kCy);
    const SwarmStimulus sw = stimulus(field);
    const Tally t = many(g, &sw, 200, 2);
    EXPECT_EQ(t.swarm, 0);
    EXPECT_EQ(t.person, t.n);
}

TEST(SwarmStimulus, WithoutAStimulusTheFlightIsThatOfPaso5) {
    // The same seed and the same world: no stimulus and a stimulus with weight 0 draw the same walk.
    auto g = world({{kCx - 25.0, kCy}});
    const auto field = one_site(kCx + 25.0, kCy);
    SwarmStimulus off = stimulus(field);
    off.weight = 0.0;                                 // not usable
    for (uint64_t seed = 1; seed < 30; ++seed) {
        FlightState a, b;
        a.x = b.x = kCx; a.y = b.y = kCy;
        Prng ra(seed), rb(seed);
        const auto oa = fly_phase(params(), g, a, 1, WindSample{}, 10000, 10000, ra, nullptr);
        const auto ob = fly_phase(params(), g, b, 1, WindSample{}, 10000, 10000, rb, &off);
        EXPECT_EQ(oa.landed, ob.landed);
        EXPECT_DOUBLE_EQ(a.x, b.x);
        EXPECT_DOUBLE_EQ(a.y, b.y);
        EXPECT_DOUBLE_EQ(a.path_used_m, b.path_used_m);
    }
}

TEST(SwarmStimulus, SwarmOnlyFlightIgnoresThePeople) {
    auto g = world({{kCx - 0.3, kCy}});               // a person she would land on
    const auto field = one_site(kCx + 20.0, kCy);
    SwarmStimulus sw = stimulus(field);
    sw.swarm_only = true;
    const Tally t = many(g, &sw, 100);
    EXPECT_EQ(t.person, 0);
    EXPECT_EQ(t.swarm, t.n);
}

TEST(SwarmStimulus, FlightIsDeterministicGivenTheStream) {
    auto g = world({{kCx - 25.0, kCy}});
    const auto field = one_site(kCx + 25.0, kCy);
    const SwarmStimulus sw = stimulus(field);
    for (uint64_t seed = 1; seed < 20; ++seed) {
        const Result a = evening(g, &sw, seed), b = evening(g, &sw, seed);
        EXPECT_EQ(a.swarm, b.swarm);
        EXPECT_EQ(a.person, b.person);
    }
}

// ---------------------------------------------------------------------------
// Day pass: presence is emergent and the inseminated female does not go
// ---------------------------------------------------------------------------

AOI make_aoi() {
    AOI aoi;
    aoi.west = 0.0; aoi.east = 0.09;      // 10 cells of 1 km
    aoi.south = 0.0; aoi.north = 0.09;
    aoi.crs = "EPSG:4326";
    aoi.slug = "swarm-stimulus";
    aoi.resolution_m = 1000;
    aoi.scale = "regional";
    return aoi;
}

struct DayRig {
    AOI aoi = make_aoi();
    std::unique_ptr<MosquitoSubmodel> sub;
    std::unique_ptr<HumanCompartmentGrid> grid;

    DayRig(int n_uninseminated, int n_inseminated, int n_males, uint64_t seed = 99) {
        ScenarioSpec spec;
        spec.id = "swarm-stimulus"; spec.seed = seed; spec.days = 1;
        auto female = [&](double dx, bool insem) {
            ScenarioAgent a;
            a.x = kCx + dx; a.y = kCy; a.sex = AdultSex::FEMALE;
            a.state = GonotrophicState::HOST_SEEKING; a.inseminated = insem;
            return a;
        };
        for (int i = 0; i < n_uninseminated; ++i) spec.agents.push_back(female(-20.0, false));
        for (int i = 0; i < n_inseminated; ++i) spec.agents.push_back(female(-20.0, true));
        for (int i = 0; i < n_males; ++i) {
            ScenarioAgent m;
            m.x = kCx; m.y = kCy; m.sex = AdultSex::MALE; m.swarm_site_id = 0;
            spec.agents.push_back(m);
        }
        const AOI a = aoi;
        auto locate = [a](double x, double y) {
            ScenarioCell c;
            xy_to_cell(a, x, y, c.row, c.col);
            const LonLat ll = xy_to_lonlat(a, x, y);
            c.lon = ll.lon; c.lat = ll.lat;
            return c;
        };
        sub = std::make_unique<MosquitoSubmodel>(std::vector<SeedInstruction>{}, seed);
        sub->seed_scenario(spec, locate);
        sub->init_positions(aoi);
        grid = std::make_unique<HumanCompartmentGrid>();
        const int32_t H = cells_per_side_h(aoi), W = aoi.cells_per_side();
        grid->init(H, W, std::vector<float>(static_cast<size_t>(H) * static_cast<size_t>(W), 0.0f),
                   12, 20, 180, false, 0.0, 1000.0, 5);
        HumanSeed far; far.x = 500.0; far.y = 500.0;   // one person 6 km away: no stimulus
        grid->set_individuals({far});
        const CascadeParams cp = params();
        grid->build_spatial_index(cp.co2_activation_radius_m / 4.0);
        sub->set_human_compartment_grid(grid.get());
        sub->set_cascade(cp, 424242);
        sub->set_swarm_field(std::make_shared<SwarmSiteField>(
            std::vector<SwarmSite>{{0, kCx, kCy, "firewood_pile"}}), 7);
    }
    void run_day() {
        int64_t att = 0, feeds = 0;
        sub->bite_ledger_mutable().reset_day();
        sub->cascade_feeding_pass(aoi, 0, att, feeds);
        sub->swarm_night_pass(0);
    }
};

TEST(SwarmStimulus, FemalesArriveByAttractionAndTheNightPassInseminatesThem) {
    DayRig r(60, 0, 100);
    r.run_day();
    const auto& st = r.sub->last_day_stats();
    EXPECT_EQ(st.n_swarm_arrivals, 60);                 // all of them reach the disc: emergent presence
    EXPECT_GT(st.n_matings, 0);                         // the quota (100 x 0.072 = 7.2) is used
    EXPECT_LE(st.n_matings, 60);
    EXPECT_EQ(static_cast<int64_t>(r.sub->mating_events_today().size()), st.n_matings);
}

TEST(SwarmStimulus, InseminatedFemaleHasNoSwarmAmongHerCandidates) {
    DayRig r(0, 40, 100);
    r.run_day();
    const auto& st = r.sub->last_day_stats();
    EXPECT_EQ(st.n_swarm_arrivals, 0);
    EXPECT_EQ(st.n_matings, 0);
    // Her flight is the one of Paso 5: she is not at the disc (the nearest person is 6 km away).
    int near = 0;
    for (int64_t i = 0; i < r.sub->soa().n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (r.sub->soa().sex[si] != 1) continue;
        if (std::hypot(r.sub->soa().pos_x[si] - kCx, r.sub->soa().pos_y[si] - kCy) <= 5.0) ++near;
    }
    EXPECT_EQ(near, 0);
}

TEST(SwarmStimulus, DayPassIsIndependentOfTheNumberOfThreads) {
    auto run = [](int threads) {
        DayRig r(80, 20, 50);
        r.sub->set_flight_threads(threads);
        r.run_day();
        std::vector<int64_t> v;
        for (const auto& e : r.sub->mating_events_today()) { v.push_back(e.female_uid); v.push_back(e.male_uid); }
        v.push_back(r.sub->last_day_stats().n_swarm_arrivals);
        return v;
    };
    EXPECT_EQ(run(1), run(4));
}


// ---------------------------------------------------------------------------
// Male search: a loose male flies the window like a female and enters an OPEN swarm only
// ---------------------------------------------------------------------------

// The males move through set_position_, which needs the pool runtime of the same AOI.
struct SearchRig {
    AOI aoi = mal_abm_fast::testing::make_pool_fixture_aoi();
    std::unique_ptr<PoolRuntime> pools = mal_abm_fast::testing::make_pool_fixture_runtime(aoi, 30);
    static constexpr double kSx = 500000.0, kSy = 500000.0;   // the site of the search tests
    std::unique_ptr<MosquitoSubmodel> sub;
    std::unique_ptr<HumanCompartmentGrid> grid;
    int n_resident = 0;

    SearchRig(int n_loose, int n_resident_males, int64_t capacity, double dx = -20.0,
              uint64_t seed = 77) : n_resident(n_resident_males) {
        ScenarioSpec spec;
        spec.id = "male-search"; spec.seed = seed; spec.days = 1;
        for (int i = 0; i < n_loose; ++i) {
            ScenarioAgent m;
            m.x = kSx + dx; m.y = kSy; m.sex = AdultSex::MALE;
            m.swarm_site_id = kNoSwarmSite;            // loose: searching
            spec.agents.push_back(m);
        }
        for (int i = 0; i < n_resident_males; ++i) {
            ScenarioAgent m;
            m.x = kSx; m.y = kSy; m.sex = AdultSex::MALE;
            m.swarm_site_id = 0;                       // already in the swarm
            spec.agents.push_back(m);
        }
        const AOI a = aoi;
        auto locate = [a](double x, double y) {
            ScenarioCell c;
            xy_to_cell(a, x, y, c.row, c.col);
            const LonLat ll = xy_to_lonlat(a, x, y);
            c.lon = ll.lon; c.lat = ll.lat;
            return c;
        };
        sub = std::make_unique<MosquitoSubmodel>(std::vector<SeedInstruction>{}, seed);
        sub->seed_scenario(spec, locate);
        sub->set_pool_runtime(pools.get());
        sub->init_positions(aoi);
        grid = std::make_unique<HumanCompartmentGrid>();
        const int32_t H = cells_per_side_h(aoi), W = aoi.cells_per_side();
        grid->init(H, W, std::vector<float>(static_cast<size_t>(H) * static_cast<size_t>(W), 0.0f),
                   12, 20, 180, false, 0.0, 1000.0, 5);
        HumanSeed far; far.x = 100.0; far.y = 100.0;   // one person far away: no stimulus here
        grid->set_individuals({far});
        const CascadeParams cp = params();
        grid->build_spatial_index(cp.co2_activation_radius_m / 4.0);
        sub->set_human_compartment_grid(grid.get());
        sub->set_cascade(cp, 424242);
        sub->set_swarm_field(std::make_shared<SwarmSiteField>(
            std::vector<SwarmSite>{{0, kSx, kSy, "firewood_pile"}}), 7);
        sub->set_swarm_capacities({capacity});
    }
    void run_window() {
        sub->male_swarm_flight_pass(aoi, 0);
        sub->swarm_night_pass(0);
    }
    // Males that entered the swarm tonight (the residents excluded).
    int64_t joined() const {
        int64_t n = 0;
        for (int64_t i = 0; i < sub->soa().n_alive; ++i) {
            const size_t si = static_cast<size_t>(i);
            if (sub->soa().sex[si] == 0 && sub->soa().swarm_site_id[si] == 0) ++n;
        }
        return n - n_resident;
    }
};

TEST(MaleSearch, LooseMalesFlyTheWindowAndEnterAnOpenSwarm) {
    SearchRig r(40, 0, 1000);
    r.run_window();
    EXPECT_GT(r.joined(), 0);
}

TEST(MaleSearch, AFullSwarmAdmitsNoLooseMale) {
    // 5 residents fill a swarm of capacity 5: the swarm is no stimulus to the 40 loose males.
    SearchRig r(40, 5, 5);
    r.run_window();
    EXPECT_EQ(r.joined(), 0);
}

TEST(MaleSearch, ASwarmAdmitsNoMoreThanItsCapacity) {
    SearchRig r(40, 0, 3);
    r.run_window();
    EXPECT_LE(r.joined(), 3);
}

TEST(MaleSearch, TheSearchIsReproducibleForAGivenSeed) {
    SearchRig a(40, 0, 1000, -20.0, 91), b(40, 0, 1000, -20.0, 91);
    a.run_window();
    b.run_window();
    ASSERT_EQ(a.sub->soa().n_alive, b.sub->soa().n_alive);
    for (int64_t i = 0; i < a.sub->soa().n_alive; ++i) {
        EXPECT_EQ(a.sub->soa().swarm_site_id[static_cast<size_t>(i)],
                  b.sub->soa().swarm_site_id[static_cast<size_t>(i)]);
    }
}

}  // namespace
}  // namespace mal_abm_fast
