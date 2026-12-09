// SPDX-License-Identifier: MIT
// test_round_model.cpp — stage C2 of plan individualization-calibracion-picaduras:
// the inputs of q, the logistic model loaded from the package's file, the refusal of
// a model trained for another cascade, and `approx` with the mobility and the swarm
// (Paso 8c) on, end to end.
#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <memory>
#include <string>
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
#include "mal_abm_fast/swarm_site_field.hpp"
#include "mal_abm_fast/wire.hpp"

namespace mal_abm_fast {
namespace {

CascadeParams coluzzii_cascade() { return CascadeParams::for_species(MosquitoSpeciesId::ANOPHELES_COLUZZII); }

// ---- inputs of q --------------------------------------------------------------

HumanCompartmentGrid people_grid(const std::vector<std::pair<double, double>>& people) {
    HumanCompartmentGrid g;
    g.init(10, 10, std::vector<float>(100, 0.0f), 12, 20, 180, false, 0.0, 1000.0, 5);
    std::vector<HumanSeed> seeds;
    for (const auto& [x, y] : people) {
        HumanSeed s;
        s.x = x;
        s.y = y;
        seeds.push_back(s);
    }
    g.set_individuals(seeds);
    g.build_spatial_index(25.0);
    return g;
}

TEST(RoundInputs, CountsDistancesAndBinsMatchABruteForceScan) {
    Prng r(5);
    std::vector<std::pair<double, double>> people;
    for (int i = 0; i < 600; ++i) people.emplace_back(3500.0 + 2000.0 * r.uniform_double(),
                                                      3500.0 + 2000.0 * r.uniform_double());
    const HumanCompartmentGrid g = people_grid(people);
    const double radii[] = {50.0, 70.0, 100.0, 150.0, 200.0, 250.0, 300.0};
    for (int t = 0; t < 40; ++t) {
        const double x = 3600.0 + 1800.0 * r.uniform_double();
        const double y = 3600.0 + 1800.0 * r.uniform_double();
        HumanCompartmentGrid::LocalPeople lp;
        g.local_people(x, y, radii, 7, 100.0, lp);
        double nearest = -1.0;
        int64_t within100 = 0;
        for (const auto& [px, py] : people) {
            const double fx = static_cast<float>(px), fy = static_cast<float>(py);   // the grid stores floats
            const double d = std::hypot(fx - x, fy - y);
            if (d <= 300.0 && (nearest < 0.0 || d < nearest)) nearest = d;
            if (d <= 100.0) ++within100;
        }
        for (size_t k = 0; k < 7; ++k) {
            int64_t n = 0;
            for (const auto& [px, py] : people) {
                if (std::hypot(static_cast<float>(px) - x, static_cast<float>(py) - y) <= radii[k]) ++n;
            }
            EXPECT_EQ(lp.counts[k], n) << "radius " << radii[k];
        }
        EXPECT_NEAR(lp.d_nearest_m, nearest, 1e-6);
        EXPECT_EQ(lp.crowd_people, within100);
        EXPECT_LE(lp.crowd_occupied_bins, within100);
        EXPECT_GE(lp.crowd_occupied_bins, within100 > 0 ? 1 : 0);
    }
}

TEST(RoundInputs, TheScanRadiusBoundsTheCountsAndNobodyIsMinusOne) {
    const HumanCompartmentGrid g = people_grid({{5000.0, 5000.0}, {5120.0, 5000.0}});
    RoundInputs in;
    compute_round_inputs(&g, 5000.0, 5000.0, WindSample{1.5, -0.5}, 800.0, 100.0, false, in);
    EXPECT_EQ(in.n[0], 1);   // 50 m: herself... the person at 0 m
    EXPECT_EQ(in.n[2], 1);   // 100 m
    EXPECT_EQ(in.n[3], 0);   // beyond the scan radius: left at 0
    EXPECT_FLOAT_EQ(in.wind_u, 1.5f);
    EXPECT_FLOAT_EQ(in.animals_per_km2, 800.0f);
    compute_round_inputs(&g, 5000.0, 4000.0, WindSample{}, 0.0, 300.0, true, in);
    EXPECT_LT(in.d_nearest_m, 0.0f);
    EXPECT_EQ(in.crowd, 0.0f);
    compute_round_inputs(nullptr, 1.0, 1.0, WindSample{0.0, 2.0}, 5.0, 300.0, true, in);
    EXPECT_FLOAT_EQ(in.wind_v, 2.0f);
    EXPECT_EQ(in.n[6], 0);
}

TEST(RoundInputs, FeaturesAreNamedAndUnknownOnesAreRefused) {
    RoundInputs in;
    in.n = {0, 1, 3, 7, 7, 9, 12};
    in.d_nearest_m = 40.0f;
    in.crowd = 2.5f;
    in.wind_u = 3.0f;
    in.wind_v = 4.0f;
    in.animals_per_km2 = 99.0f;
    EXPECT_DOUBLE_EQ(round_feature_value("ln_n_100", in, 300.0), std::log1p(3.0));
    EXPECT_DOUBLE_EQ(round_feature_value("ln_n_300", in, 300.0), std::log1p(12.0));
    EXPECT_DOUBLE_EQ(round_feature_value("d_near", in, 200.0), 40.0 / 200.0);
    in.d_nearest_m = -1.0f;
    EXPECT_DOUBLE_EQ(round_feature_value("d_near", in, 200.0), 1.0);       // nobody: the cap
    in.d_nearest_m = 250.0f;
    EXPECT_DOUBLE_EQ(round_feature_value("d_near", in, 200.0), 1.0);       // beyond the model's radius
    EXPECT_DOUBLE_EQ(round_feature_value("wind_speed", in, 300.0), 5.0);
    EXPECT_DOUBLE_EQ(round_feature_value("ln_animals", in, 300.0), std::log1p(99.0));
    EXPECT_TRUE(is_round_feature("crowd"));
    EXPECT_FALSE(is_round_feature("ln_n_60"));
    EXPECT_THROW(round_feature_value("ln_n_60", in, 300.0), std::invalid_argument);
}

TEST(RoundInputs, CascadeHashChangesWithAnyParameterAndIsStable) {
    const CascadeParams a = coluzzii_cascade();
    EXPECT_EQ(cascade_params_hash(a), cascade_params_hash(coluzzii_cascade()));
    EXPECT_EQ(cascade_params_hash(a).size(), 16u);
    CascadeParams b = a;
    b.olfactory_radius_m += 1.0;
    EXPECT_NE(cascade_params_hash(a), cascade_params_hash(b));
    CascadeParams c = a;
    c.activity_weights[2] += 0.01;
    EXPECT_NE(cascade_params_hash(a), cascade_params_hash(c));
    const CascadeParams g = CascadeParams::for_species(MosquitoSpeciesId::ANOPHELES_FUNESTUS_SS);
    EXPECT_NE(cascade_params_hash(a), cascade_params_hash(g));
}

// ---- the logistic model ---------------------------------------------------------

std::string model_json(const std::string& family = "logistic", double scale0 = 2.0,
                       const std::string& features = "[\"ln_n_100\", \"d_near\"]") {
    return std::string("{\"schema\":\"malaria-sentinel.round-model\",\"schema_version\":1,") +
           "\"family\":\"" + family + "\",\"model_id\":\"t1\",\"species\":\"coluzzii\"," +
           "\"cascade_version\":\"cascade-paso8c-v1\",\"cascade_params_hash\":\"0123456789abcdef\"," +
           "\"heuristic_mode\":\"oracle\",\"features\":" + features + "," +
           "\"mean\":[1.0, 0.5],\"scale\":[" + std::to_string(scale0) + ", 0.25]," +
           "\"coef\":[0.8, -1.2],\"intercept\":-0.3,\"query_radius_m\":150.0}";
}

TEST(LogisticRoundModel, ComputesTheSigmoidOfTheStandardisedLinearScore) {
    const auto m = LogisticRoundModel::from_json_text(model_json());
    EXPECT_EQ(m->version(), "logistic:t1");
    RoundInputs in;
    in.n = {0, 0, 4, 0, 0, 0, 0};
    in.d_nearest_m = 30.0f;
    const double f1 = std::log1p(4.0), f2 = 30.0 / 150.0;
    const double z = -0.3 + 0.8 * (f1 - 1.0) / 2.0 + -1.2 * (f2 - 0.5) / 0.25;
    EXPECT_NEAR(m->q_from_inputs(in), 1.0 / (1.0 + std::exp(-z)), 1e-12);
}

TEST(LogisticRoundModel, QFromAGridReadsOnlyWhatItsFeaturesNeed) {
    const auto m = LogisticRoundModel::from_json_text(model_json());
    const HumanCompartmentGrid g = people_grid({{5000.0, 5030.0}, {5000.0, 5400.0}});
    RoundContext ctx;
    ctx.x = 5000.0;
    ctx.y = 5000.0;
    ctx.people = &g;
    RoundInputs in;
    compute_round_inputs(&g, 5000.0, 5000.0, WindSample{}, 0.0, 150.0, false, in);
    EXPECT_DOUBLE_EQ(m->q(ctx), m->q_from_inputs(in));
    ctx.people = nullptr;                       // nobody known: the lowest end of the scale
    EXPECT_LT(m->q(ctx), m->q_from_inputs(in));
}

TEST(LogisticRoundModel, RefusesWhatIsNotAnImplementedWellFormedModel) {
    EXPECT_THROW(LogisticRoundModel::from_json_text(model_json("tree")), std::invalid_argument);
    EXPECT_THROW(LogisticRoundModel::from_json_text(model_json("logistic", 0.0)), std::invalid_argument);
    EXPECT_THROW(LogisticRoundModel::from_json_text(model_json("logistic", 2.0, "[\"ln_n_100\", \"nope\"]")),
                 std::invalid_argument);
    EXPECT_THROW(LogisticRoundModel::from_json_text(model_json("logistic", 2.0, "[\"ln_n_200\", \"d_near\"]")),
                 std::invalid_argument);                          // 200 m > query_radius_m 150
    EXPECT_THROW(LogisticRoundModel::from_json_text("{"), std::invalid_argument);
    EXPECT_THROW(LogisticRoundModel::from_json_text("{\"schema\":\"other\"}"), std::invalid_argument);
    EXPECT_THROW(TrainedRoundModel::from_file("/nonexistent/q.json"), std::runtime_error);
}

// ---- the tree ---------------------------------------------------------------------

std::string tree_json(const std::string& nodes_extra = "") {
    // node 0: d_near <= 0.5 ? node 1 : node 2 ; node 1: ln_n_100 <= 1.0 ? leaf 0.2 : leaf 0.9 ; node 2: leaf 0.05
    return std::string("{\"schema\":\"malaria-sentinel.round-model\",\"schema_version\":1,\"family\":\"tree\",") +
           "\"model_id\":\"t2\",\"species\":\"coluzzii\",\"cascade_version\":\"cascade-paso8c-v1\"," +
           "\"cascade_params_hash\":\"0123456789abcdef\",\"heuristic_mode\":\"oracle\"," +
           "\"features\":[\"d_near\",\"ln_n_100\"],\"query_radius_m\":200.0," +
           "\"node_feature\":[0,1,-1,-1,-1],\"node_threshold\":[0.5,1.0,0,0,0]," +
           "\"node_left\":[1,3,-1,-1,-1],\"node_right\":[2,4,-1,-1,-1]," +
           "\"node_value\":[0,0,0.05,0.2,0.9]" + nodes_extra + "}";
}

TEST(TreeRoundModel, WalksTheNodesWithTheFloatComparisonOfScikitLearn) {
    const auto m = TrainedRoundModel::from_json_text(tree_json());
    EXPECT_EQ(m->version(), "tree:t2");
    RoundInputs in;
    in.d_nearest_m = 40.0f;               // 40 / 200 = 0.2 <= 0.5: left
    in.n = {0, 0, 1, 0, 0, 0, 0};         // ln1p(1) = 0.693 <= 1.0: leaf 3
    EXPECT_DOUBLE_EQ(m->q_from_inputs(in), 0.2);
    in.n = {0, 0, 3, 0, 0, 0, 0};         // ln1p(3) = 1.386 > 1.0: leaf 4
    EXPECT_DOUBLE_EQ(m->q_from_inputs(in), 0.9);
    in.d_nearest_m = -1.0f;               // nobody: 1.0 > 0.5: right
    EXPECT_DOUBLE_EQ(m->q_from_inputs(in), 0.05);
}

TEST(TreeRoundModel, RefusesAMalformedTree) {
    std::string bad = tree_json();
    bad.replace(bad.find("\"node_left\":[1,3"), 16, "\"node_left\":[0,3");     // a child that is not after its parent
    EXPECT_THROW(TrainedRoundModel::from_json_text(bad), std::invalid_argument);
    std::string leaf = tree_json();
    leaf.replace(leaf.find("0.9"), 3, "1.9");                                       // a leaf that is not a probability
    EXPECT_THROW(TrainedRoundModel::from_json_text(leaf), std::invalid_argument);
    EXPECT_THROW(TrainedRoundModel::from_json_text(model_json("forest")), std::invalid_argument);
}

// ---- approx + mobility + swarm, end to end ------------------------------------

AOI rig_aoi() {
    AOI aoi;
    aoi.west = 0.0;
    aoi.east = 0.045;
    aoi.south = 0.0;
    aoi.north = 0.045;
    aoi.crs = "EPSG:4326";
    aoi.slug = "round-model-rig";
    aoi.resolution_m = 1000;
    aoi.scale = "regional";
    return aoi;
}

constexpr double kSiteX = 2400.0, kSiteY = 2500.0;

struct ApproxRig {
    AOI aoi = rig_aoi();
    std::unique_ptr<MosquitoSubmodel> sub;
    std::unique_ptr<HumanCompartmentGrid> grid;
    HostLandscape hosts;

    ApproxRig(HeuristicMode mode, bool mobile, int threads, int n_unins, int n_insem, uint64_t seed = 31) {
        const int32_t H = cells_per_side_h(aoi), W = aoi.cells_per_side();
        std::vector<HostCell> cells(static_cast<size_t>(H) * static_cast<size_t>(W));
        for (auto& c : cells) {
            c.humans_present = 300.0f;
            c.chickens_present = 150.0f;
        }
        hosts = HostLandscape::from_cells(H, W, cells);
        ScenarioSpec spec;
        spec.id = "round-model-rig";
        spec.seed = seed;
        spec.days = 1;
        auto female = [&](bool insem) {
            ScenarioAgent a;
            a.x = 2500.0;
            a.y = 2500.0;
            a.sex = AdultSex::FEMALE;
            a.state = GonotrophicState::HOST_SEEKING;
            a.inseminated = insem;
            return a;
        };
        for (int i = 0; i < n_unins; ++i) spec.agents.push_back(female(false));
        for (int i = 0; i < n_insem; ++i) spec.agents.push_back(female(true));
        for (int i = 0; i < 80; ++i) {
            ScenarioAgent m;
            m.x = kSiteX;
            m.y = kSiteY;
            m.sex = AdultSex::MALE;
            m.swarm_site_id = 0;
            spec.agents.push_back(m);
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
        if (mobile) grid->set_mobility(make_mobility_config(load_config().mobility));
        std::vector<HumanSeed> people;
        Prng pr(99);
        for (int i = 0; i < 120; ++i) {
            HumanSeed p;
            p.x = 2200.0 + 600.0 * pr.uniform_double();
            p.y = 2200.0 + 600.0 * pr.uniform_double();
            people.push_back(p);
        }
        grid->set_individuals(people);
        const CascadeParams cp = coluzzii_cascade();
        grid->build_spatial_index(cp.co2_activation_radius_m / 4.0);
        sub->set_human_compartment_grid(grid.get());
        sub->set_cascade(cp, 424242);
        sub->set_host_landscape(&hosts);
        sub->set_swarm_field(std::make_shared<SwarmSiteField>(
            std::vector<SwarmSite>{{0, kSiteX, kSiteY, "firewood_pile"}}), 7);
        SpeciesParams sp = species_params_for(MosquitoSpeciesId::ANOPHELES_COLUZZII);
        sp.p_animal = 0.3f;
        sub->set_species(sp);
        sub->set_flight_threads(threads);
        sub->set_heuristic_mode(mode);
        if (mode == HeuristicMode::APPROX) {
            sub->set_round_model(LogisticRoundModel::from_json_text(model_json_for_rig()));
        }
    }

    static std::string model_json_for_rig() {
        // A model that says "human round" for a female with people within 100 m.
        return std::string("{\"schema\":\"malaria-sentinel.round-model\",\"schema_version\":1,") +
               "\"family\":\"logistic\",\"model_id\":\"rig\",\"species\":\"coluzzii\"," +
               "\"cascade_version\":\"x\",\"cascade_params_hash\":\"x\",\"heuristic_mode\":\"oracle\"," +
               "\"features\":[\"ln_n_100\",\"ln_n_300\"],\"mean\":[0.0,0.0],\"scale\":[1.0,1.0]," +
               "\"coef\":[0.9,0.4],\"intercept\":-0.5,\"query_radius_m\":300.0}";
    }

    void run_day() {
        int64_t att = 0, feeds = 0;
        sub->bite_ledger_mutable().reset_day();
        sub->cascade_feeding_pass(aoi, 0, att, feeds);
        sub->swarm_night_pass(0);
    }
};

bool same_event(const BiteEvent& a, const BiteEvent& b) {
    return a.day == b.day && a.phase == b.phase && a.mosquito_uid == b.mosquito_uid &&
           a.human_id == b.human_id && a.host == b.host && a.row == b.row && a.col == b.col &&
           a.x == b.x && a.y == b.y;
}

TEST(ApproxEndToEnd, MobilityAndSwarmRunWithAModelAndDoNotDependOnTheThreads) {
    ASSERT_TRUE(make_mobility_config(load_config().mobility).enabled());
    ApproxRig one(HeuristicMode::APPROX, true, 1, 150, 150);
    one.run_day();
    const RoundStats s1 = one.sub->round_stats();
    EXPECT_EQ(s1.female_days, 300);
    EXPECT_GT(s1.human_rounds, 0);
    EXPECT_GT(s1.no_human_rounds, 0);                       // the model is not 1 anywhere in this rig
    EXPECT_GT(s1.human_meals, 0);
    EXPECT_GT(one.sub->last_day_stats().n_swarm_arrivals, 0);   // the swarm window is flown (8c)
    for (const int threads : {4, 8}) {
        ApproxRig many(HeuristicMode::APPROX, true, threads, 150, 150);
        many.run_day();
        const RoundStats s = many.sub->round_stats();
        EXPECT_EQ(s.human_rounds, s1.human_rounds);
        EXPECT_EQ(s.split_animal, s1.split_animal);
        EXPECT_EQ(s.human_meals, s1.human_meals);
        EXPECT_EQ(many.sub->last_day_stats().n_swarm_arrivals, one.sub->last_day_stats().n_swarm_arrivals);
        const auto a = one.sub->bite_ledger().events_today();
        const auto b = many.sub->bite_ledger().events_today();
        ASSERT_EQ(a.size(), b.size());
        for (size_t k = 0; k < a.size(); ++k) EXPECT_TRUE(same_event(a[k], b[k])) << k;
    }
}

TEST(ApproxEndToEnd, ThePhaseMajorPrePassFliesExactlyTheFemalesThatAreNotSplitToAnAnimal) {
    // Option 4: `fly` and the pre-pass share ONE decision (split_draw): the cascade is flown iff the
    // female is not split to an animal. The submodel throws if they ever disagree, so a clean day
    // with several hundred females is the test; the stats close the books.
    ApproxRig r(HeuristicMode::APPROX, true, 4, 300, 200);
    r.run_day();
    const RoundStats s = r.sub->round_stats();
    EXPECT_EQ(s.human_rounds, s.split_animal + s.split_person);
    EXPECT_EQ(s.female_days, s.human_rounds + s.no_human_rounds);
    EXPECT_EQ(s.human_meals, s.split_person);          // a person round is a landing: no meal is lost after the draw
    EXPECT_GT(s.split_animal, 0);
    EXPECT_GT(s.split_person, 0);
}

TEST(ApproxEndToEnd, WithTheSameSeedNonSplitFemalesLandExactlyAsInTheOracle) {
    // Common random numbers (decision 20): the split stream and the cascade streams are the oracle's,
    // so with ANY q the females not split to an animal have the oracle's outcome, meal by meal. A
    // model that always says "round" (q = 1) makes the split females jump too (the oracle sends to an
    // animal only the ones that land), so approx has at least as many animal jumps.
    ApproxRig oracle(HeuristicMode::ORACLE, true, 1, 0, 300);
    oracle.run_day();
    ApproxRig approx(HeuristicMode::APPROX, true, 1, 0, 300);
    approx.sub->set_round_model(LogisticRoundModel::from_json_text(
        "{\"schema\":\"malaria-sentinel.round-model\",\"schema_version\":1,\"family\":\"logistic\","
        "\"model_id\":\"always\",\"species\":\"coluzzii\",\"cascade_version\":\"x\","
        "\"cascade_params_hash\":\"x\",\"heuristic_mode\":\"oracle\",\"features\":[\"ln_n_50\"],"
        "\"mean\":[0.0],\"scale\":[1.0],\"coef\":[0.0],\"intercept\":40.0,\"query_radius_m\":50.0}"));
    approx.run_day();
    EXPECT_EQ(approx.sub->round_stats().human_meals, oracle.sub->round_stats().human_meals);
    EXPECT_GE(approx.sub->round_stats().split_animal, oracle.sub->round_stats().split_animal);
    // q = 0: no split female has a round, so no animal jump; the persons are still the oracle's.
    ApproxRig none(HeuristicMode::APPROX, true, 1, 0, 300);
    none.sub->set_round_model(LogisticRoundModel::from_json_text(
        "{\"schema\":\"malaria-sentinel.round-model\",\"schema_version\":1,\"family\":\"logistic\","
        "\"model_id\":\"never\",\"species\":\"coluzzii\",\"cascade_version\":\"x\","
        "\"cascade_params_hash\":\"x\",\"heuristic_mode\":\"oracle\",\"features\":[\"ln_n_50\"],"
        "\"mean\":[0.0],\"scale\":[1.0],\"coef\":[0.0],\"intercept\":-40.0,\"query_radius_m\":50.0}"));
    none.run_day();
    EXPECT_EQ(none.sub->round_stats().split_animal, 0);
    EXPECT_EQ(none.sub->round_stats().human_meals, oracle.sub->round_stats().human_meals);
}

TEST(ApproxEndToEnd, ApproxWithoutAModelFailsClearly) {
    ApproxRig r(HeuristicMode::APPROX, true, 1, 5, 5);
    r.sub->set_round_model(nullptr);
    try {
        r.run_day();
        FAIL() << "approx without a model must throw";
    } catch (const std::runtime_error& e) {
        const std::string msg = e.what();
        EXPECT_NE(msg.find("--round-model"), std::string::npos) << msg;
        EXPECT_NE(msg.find("approx"), std::string::npos) << msg;
    }
}

TEST(ApproxEndToEnd, TheReferenceLogCarriesTheInputsOfQ) {
    ApproxRig r(HeuristicMode::ORACLE, true, 1, 0, 40);
    r.sub->set_record_reference(true);
    r.run_day();
    const auto& rec = r.sub->reference_records();
    ASSERT_EQ(rec.size(), 40u);
    for (const RoundRecord& x : rec) {
        EXPECT_GT(x.inputs.n[6], 0);                                    // 120 people within 300 m
        EXPECT_GE(x.inputs.n[6], x.inputs.n[0]);
        EXPECT_GT(x.inputs.animals_per_km2, 0.0f);
        EXPECT_EQ(x.q, -1.0f);                                          // no model registered
    }
}

}  // namespace
}  // namespace mal_abm_fast
