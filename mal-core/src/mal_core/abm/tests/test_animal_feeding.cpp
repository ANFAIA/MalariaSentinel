// SPDX-License-Identifier: MIT
// test_animal_feeding.cpp — the rules of the non-human bites (plan
// individualization-calibracion-picaduras, stage C1).
//
// Two layers:
//   1. The pure rules (animal_feeding.hpp): the head count and its weight (L4,
//      L8), the density multiplier (D-E), the D-F encounter probability, the
//      jump of the phase 2 and its 30 m / 50 m sensitivity.
//   2. The mechanism of the day pass on a small rig (a handful of cells, females
//      placed by hand, a host landscape from explicit cells): D-F with no people,
//      the conversion rule of the phase 2 (the fraction of human rounds that go to
//      an animal is P_animal), the `approx` mode with a stub model, the refusal of
//      `approx` without one, the common random numbers of the two modes and the
//      independence of the result from the number of threads.
#include <gtest/gtest.h>

#include <cmath>
#include <cstdint>
#include <map>
#include <memory>
#include <vector>

#include "mal_abm_fast/animal_feeding.hpp"
#include "mal_abm_fast/aoi.hpp"
#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/host_landscape.hpp"
#include "mal_abm_fast/human_state.hpp"
#include "mal_abm_fast/mosquito_submodel.hpp"
#include "mal_abm_fast/round_model.hpp"
#include "mal_abm_fast/species_params.hpp"

namespace {

using namespace mal_abm_fast;

constexpr double kPi = 3.14159265358979323846;

// ---------------------------------------------------------------------------
// 1. The pure rules
// ---------------------------------------------------------------------------

TEST(AnimalFeedingRules, EveryHeadWeighsOneAndWildlifeIsNotCounted) {
    // Decision 14, assumption S3, limitation L4: w_k = 1 for every class. This
    // test fixes the constant: changing it is a decision of the plan, not a tweak.
    EXPECT_DOUBLE_EQ(kAnimalHeadWeight, 1.0);

    HostCell c;
    c.cattle_present = 10.0f;
    c.goats_present = 20.0f;
    c.sheep_present = 30.0f;
    c.pigs_present = 40.0f;
    c.chickens_present = 500.0f;
    c.wildlife_proxy = 0.9f;       // L8: an index in [0, 1], never a count
    EXPECT_DOUBLE_EQ(animal_heads(c), 600.0);

    // The chicken dominates because every head weighs the same (S4).
    EXPECT_GT(500.0 / animal_heads(c), 0.8);
}

TEST(AnimalFeedingRules, MultiplierIsTheRatioOverTheReference) {
    const double r_ref = load_config().host_seeking.animal_ratio_reference;
    EXPECT_DOUBLE_EQ(r_ref, 0.406);
    // A cell at the reference ratio has m = 1; twice the ratio, m = 2.
    EXPECT_NEAR(animal_multiplier(406.0, 1000.0, r_ref), 1.0, 1e-12);
    EXPECT_NEAR(animal_multiplier(812.0, 1000.0, r_ref), 2.0, 1e-12);
    // No animals: nothing to jump to, whatever the people.
    EXPECT_DOUBLE_EQ(animal_multiplier(0.0, 1000.0, r_ref), 0.0);
    EXPECT_DOUBLE_EQ(animal_multiplier(0.0, 0.0, r_ref), 0.0);
    // PLAN-DEVIATION: animals but no people in the landscape: the neutral 1.
    EXPECT_DOUBLE_EQ(animal_multiplier(100.0, 0.0, r_ref), 1.0);
}

TEST(AnimalFeedingRules, SplitProbabilityIsLinearWithACapAtOne) {
    EXPECT_DOUBLE_EQ(animal_split_probability(0.6, 1.0), 0.6);
    EXPECT_DOUBLE_EQ(animal_split_probability(0.6, 0.5), 0.3);
    EXPECT_DOUBLE_EQ(animal_split_probability(0.6, 5.0), 1.0);   // the cap
    EXPECT_DOUBLE_EQ(animal_split_probability(0.6, 0.0), 0.0);
    EXPECT_DOUBLE_EQ(animal_split_probability(0.0, 9.0), 0.0);
}

TEST(AnimalFeedingRules, EncounterProbabilityIsOneMinusExpMinusLambda) {
    const double ra = load_config().host_seeking.animal_search_radius_m;
    EXPECT_DOUBLE_EQ(ra, 50.0);
    // lambda = rho * pi * R_a^2, rho in animals/m^2.
    const double rho = 1000.0 / 1.0e6;                       // 1000 animals per km^2
    const double lambda = rho * kPi * ra * ra;               // about 7.85
    EXPECT_NEAR(animal_encounter_probability(rho, ra), 1.0 - std::exp(-lambda), 1e-12);
    // The plan's example (S1): lambda about 2.7 gives about 0.93 (that is 344 heads
    // per km^2). The median cell of the calibration AOI has 816 heads per km^2:
    // lambda about 6.4 and 0.998 (the plan states both numbers for "the median cell").
    const double rho_example = 2.7 / (kPi * ra * ra);
    EXPECT_NEAR(animal_encounter_probability(rho_example, ra), 0.9328, 1e-3);
    EXPECT_NEAR(animal_encounter_probability(816.0 / 1.0e6, ra), 0.99835, 1e-4);
    EXPECT_DOUBLE_EQ(animal_encounter_probability(0.0, ra), 0.0);
    EXPECT_LT(animal_encounter_probability(1e-6, ra), animal_encounter_probability(2e-6, ra));
}

TEST(AnimalFeedingRules, JumpIsAUniformDiscAndScalesWithItsRadius) {
    // r = R sqrt(U1), theta = 2 pi U2.
    const JumpOffset a = animal_jump_offset(1.0, 0.0, 50.0);
    EXPECT_NEAR(a.dx, 50.0, 1e-9);
    EXPECT_NEAR(a.dy, 0.0, 1e-9);
    const JumpOffset z = animal_jump_offset(0.0, 0.3, 50.0);
    EXPECT_DOUBLE_EQ(z.dx, 0.0);
    EXPECT_DOUBLE_EQ(z.dy, 0.0);

    // Sensitivity 30 m versus 50 m (plan section 8): the same draws give an
    // offset scaled by 30/50, every point stays inside its disc, and the mean
    // distance of a uniform disc is 2R/3.
    Prng rng(2026);
    double sum30 = 0.0, sum50 = 0.0;
    const int n = 20000;
    for (int i = 0; i < n; ++i) {
        const double u1 = rng.uniform_double();
        const double u2 = rng.uniform_double();
        const JumpOffset o30 = animal_jump_offset(u1, u2, 30.0);
        const JumpOffset o50 = animal_jump_offset(u1, u2, 50.0);
        const double d30 = std::hypot(o30.dx, o30.dy);
        const double d50 = std::hypot(o50.dx, o50.dy);
        ASSERT_LE(d30, 30.0 + 1e-9);
        ASSERT_LE(d50, 50.0 + 1e-9);
        EXPECT_NEAR(d30, d50 * 0.6, 1e-9);
        sum30 += d30;
        sum50 += d50;
    }
    EXPECT_NEAR(sum50 / n, 2.0 * 50.0 / 3.0, 0.5);
    EXPECT_NEAR(sum30 / n, 2.0 * 30.0 / 3.0, 0.3);
}

TEST(AnimalFeedingConfig, ValuesOfThePlanAreInTheYaml) {
    const auto& cfg = load_config();
    // Decision 19: approx by default (the trained q of the calibration package, stage C2).
    EXPECT_EQ(cfg.host_seeking.heuristic_mode, "approx");
    EXPECT_DOUBLE_EQ(cfg.host_seeking.animal_jump_radius_m, 50.0);
    for (const auto& [name, row] : cfg.species.rows) {
        EXPECT_GE(row.p_animal, 0.0) << name;
        EXPECT_LE(row.p_animal, 1.0) << name;
    }
    // h = 1 - P_animal: the field values the plan proposes (E28 adjusts them).
    EXPECT_NEAR(1.0 - cfg.species.rows.at("coluzzii").p_animal, 0.40, 1e-12);
    EXPECT_NEAR(1.0 - cfg.species.rows.at("gambiae_ss").p_animal, 0.42, 1e-12);
    EXPECT_NEAR(1.0 - cfg.species.rows.at("funestus").p_animal, 0.89, 1e-12);
    EXPECT_NEAR(1.0 - cfg.species.rows.at("arabiensis").p_animal, 0.32, 1e-12);
    EXPECT_EQ(parse_heuristic_mode("oracle"), HeuristicMode::ORACLE);
    EXPECT_EQ(parse_heuristic_mode("approx"), HeuristicMode::APPROX);
    EXPECT_THROW(parse_heuristic_mode("fast"), std::invalid_argument);
    // The species of the run is the YAML's default_species.
    EXPECT_EQ(species_id_from_row_name("funestus"), MosquitoSpeciesId::ANOPHELES_FUNESTUS_SS);
    EXPECT_THROW(species_id_from_row_name("nope"), std::invalid_argument);
}

// ---------------------------------------------------------------------------
// 2. The mechanism of the day pass
// ---------------------------------------------------------------------------

AOI make_aoi() {
    AOI aoi;
    aoi.west = 0.0;
    aoi.east = 0.045;     // 5 cells of 1 km
    aoi.south = 0.0;
    aoi.north = 0.045;
    aoi.crs = "EPSG:4326";
    aoi.slug = "animal-mechanism";
    aoi.resolution_m = 1000;
    aoi.scale = "regional";
    return aoi;
}

constexpr double kFemaleX = 2500.0;   // centre of the cell (row 2, col 2) of a 5x5 grid
constexpr double kFemaleY = 2500.0;

// Fixed-probability stub of q: the seam of the stage C2.
class ConstQ : public RoundModel {
public:
    explicit ConstQ(double q) : q_(q) {}
    double q(const RoundContext&) const override { return q_; }
    std::string version() const override { return "stub-const-q"; }
private:
    double q_;
};

struct Rig {
    AOI aoi = make_aoi();
    std::unique_ptr<MosquitoSubmodel> sub;
    std::unique_ptr<HumanCompartmentGrid> grid;
    HostLandscape hosts;

    // `n` females at the centre of the middle cell. `person_dx` < 0: no people;
    // otherwise one person at that many metres east of the females.
    // `animals_per_cell` heads of chicken in every cell, `people_per_cell` people
    // in the landscape of every cell.
    Rig(int n, double person_dx, double animals_per_cell, double people_per_cell,
        double p_animal, int threads = 1, uint64_t seed = 77) {
        const int32_t H = cells_per_side_h(aoi), W = aoi.cells_per_side();
        std::vector<HostCell> cells(static_cast<size_t>(H) * static_cast<size_t>(W));
        for (auto& c : cells) {
            c.humans_present = static_cast<float>(people_per_cell);
            c.chickens_present = static_cast<float>(animals_per_cell);
        }
        hosts = HostLandscape::from_cells(H, W, cells);

        ScenarioSpec spec;
        spec.id = "animal-mechanism";
        spec.seed = seed;
        spec.days = 1;
        for (int i = 0; i < n; ++i) {
            ScenarioAgent a;
            a.x = kFemaleX;
            a.y = kFemaleY;
            a.sex = AdultSex::FEMALE;
            a.state = GonotrophicState::HOST_SEEKING;
            spec.agents.push_back(a);
        }
        const AOI aoi_copy = aoi;
        auto locate = [aoi_copy, H, W](double x, double y) {
            ScenarioCell c;
            xy_to_cell(aoi_copy, x, y, c.row, c.col);
            const LonLat ll = xy_to_lonlat(aoi_copy, x, y);
            c.lon = ll.lon;
            c.lat = ll.lat;
            (void)H; (void)W;
            return c;
        };
        sub = std::make_unique<MosquitoSubmodel>(std::vector<SeedInstruction>{}, seed);
        sub->seed_scenario(spec, locate);
        sub->init_positions(aoi);

        grid = std::make_unique<HumanCompartmentGrid>();
        grid->init(H, W, std::vector<float>(static_cast<size_t>(H) * static_cast<size_t>(W), 0.0f),
                   12, 20, 180, false, 0.0, 1000.0, 5);
        std::vector<HumanSeed> people;
        if (person_dx >= 0.0) {
            HumanSeed p;
            p.x = kFemaleX + person_dx;
            p.y = kFemaleY;
            people.push_back(p);
        }
        grid->set_individuals(people);
        const CascadeParams cp = CascadeParams::for_species(MosquitoSpeciesId::ANOPHELES_COLUZZII);
        grid->build_spatial_index(cp.co2_activation_radius_m / 4.0);
        sub->set_human_compartment_grid(grid.get());
        sub->set_cascade(cp, 424242);
        sub->set_host_landscape(&hosts);
        SpeciesParams sp = species_params_for(MosquitoSpeciesId::ANOPHELES_COLUZZII);
        sp.p_animal = static_cast<float>(p_animal);
        sub->set_species(sp);
        sub->set_flight_threads(threads);
    }

    void run_day(int day = 0) {
        int64_t att = 0, feeds = 0;
        sub->bite_ledger_mutable().reset_day();
        sub->cascade_feeding_pass(aoi, day, att, feeds);
        attempts = att;
        feeds_ = feeds;
    }
    int64_t attempts = 0, feeds_ = 0;

    // uid -> host of the meal of the day.
    std::map<int64_t, HostType> meals() const {
        std::map<int64_t, HostType> m;
        for (const BiteEvent& e : sub->bite_ledger().events_today()) m[e.mosquito_uid] = e.host;
        return m;
    }
};

TEST(AnimalMechanism, FemaleWithNoPeopleBitesAnAnimalWithProbabilityOneMinusExpMinusLambda) {
    // D-F. 4 000 chickens in a 1 km^2 cell: rho = 0.004 per m^2, lambda = 31.4,
    // so every female finds an animal. No people: no human round, no human meal.
    Rig dense(200, -1.0, 4000.0, 1000.0, 0.6);
    // Inseminated: the meal starts the cycle (BLOOD_FED). The unmated case is the test below.
    for (auto& v : dense.sub->soa_mutable().inseminated) v = 1;
    dense.run_day();
    const RoundStats& s = dense.sub->round_stats();
    EXPECT_EQ(s.female_days, 200);
    EXPECT_EQ(s.human_rounds, 0);
    EXPECT_EQ(s.no_human_rounds, 200);
    EXPECT_EQ(s.df_encounters, 200);
    EXPECT_EQ(s.human_meals, 0);
    EXPECT_EQ(dense.feeds_, 200);
    for (const auto& [uid, host] : dense.meals()) EXPECT_EQ(host, HostType::OTHER) << uid;
    // The meal puts an inseminated female in BLOOD_FED, like a human meal.
    for (int64_t i = 0; i < dense.sub->soa().n_alive; ++i) {
        EXPECT_EQ(dense.sub->soa().gonotrophic_state[static_cast<size_t>(i)],
                  static_cast<uint8_t>(GonotrophicState::BLOOD_FED));
    }

    // 8.5 chickens in the cell: lambda = 0.0067, almost never.
    Rig sparse(2000, -1.0, 8.5, 1000.0, 0.6);
    sparse.run_day();
    const double lambda = (8.5 / 1.0e6) * kPi * 50.0 * 50.0;
    const double p = 1.0 - std::exp(-lambda);
    const double n = 2000.0;
    const double sd = std::sqrt(n * p * (1.0 - p));
    EXPECT_NEAR(static_cast<double>(sparse.sub->round_stats().df_encounters), n * p, 5.0 * sd + 1.0);
    EXPECT_EQ(sparse.sub->round_stats().df_encounters + sparse.sub->round_stats().df_misses, 2000);
}

TEST(AnimalMechanism, UnmatedFemaleMealOnAnAnimalReturnsToHostSeeking) {
    // gonotrophic.require_insemination (default true): the same meal on an unmated female
    // leaves her HOST_SEEKING with the timer at 0; no BLOOD_FED, no egg maturation.
    Rig dense(200, -1.0, 4000.0, 1000.0, 0.6);
    dense.run_day();
    EXPECT_EQ(dense.feeds_, 200);
    for (int64_t i = 0; i < dense.sub->soa().n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        EXPECT_EQ(dense.sub->soa().inseminated[si], 0);
        EXPECT_EQ(dense.sub->soa().gonotrophic_state[si],
                  static_cast<uint8_t>(GonotrophicState::HOST_SEEKING));
        EXPECT_EQ(dense.sub->soa().gonotrophic_timer[si], 0);
    }
}

TEST(AnimalMechanism, NoAnimalsNoDfBite) {
    Rig r(100, -1.0, 0.0, 1000.0, 0.6);
    r.run_day();
    EXPECT_EQ(r.sub->round_stats().df_encounters, 0);
    EXPECT_EQ(r.sub->round_stats().df_misses, 100);
    EXPECT_EQ(r.feeds_, 0);
}

TEST(AnimalMechanism, ConversionRuleSplitsHumanRoundsWithPAnimal) {
    // Test of the conversion rule (plan section 5): among the rounds the oracle
    // calls human, the fraction that goes to an animal is P_animal (a check that
    // the code applies the rule, not that the rule is realistic). The cell is at
    // the reference ratio animals/people = 0.406, so m = 1 and P_c = P_animal.
    const double p_animal = 0.3;
    Rig r(3000, 5.0, 406.0, 1000.0, p_animal);
    r.run_day();
    const RoundStats& s = r.sub->round_stats();
    ASSERT_GT(s.human_rounds, 2500);                 // a person 5 m away: the cascade lands
    EXPECT_EQ(s.human_rounds, s.oracle_human_rounds);
    EXPECT_EQ(s.split_animal + s.split_person, s.human_rounds);
    const double n = static_cast<double>(s.human_rounds);
    const double sd = std::sqrt(n * p_animal * (1.0 - p_animal));
    EXPECT_NEAR(static_cast<double>(s.split_animal), n * p_animal, 5.0 * sd);
    // Every person-split round of the oracle landed (the cascade is the truth).
    EXPECT_EQ(s.human_meals, s.split_person);
}

TEST(AnimalMechanism, MultiplierScalesTheSplit) {
    // Twice the reference ratio: m = 2, P_c = min(1, 2 * 0.3) = 0.6.
    Rig r(3000, 5.0, 812.0, 1000.0, 0.3);
    r.run_day();
    const RoundStats& s = r.sub->round_stats();
    const double n = static_cast<double>(s.human_rounds);
    const double sd = std::sqrt(n * 0.6 * 0.4);
    EXPECT_NEAR(static_cast<double>(s.split_animal), n * 0.6, 5.0 * sd);
    // The cap: P_animal 0.6 and m = 2 would be 1.2: every human round goes to an animal.
    Rig cap(500, 5.0, 812.0, 1000.0, 0.6);
    cap.run_day();
    EXPECT_EQ(cap.sub->round_stats().split_person, 0);
    EXPECT_EQ(cap.sub->round_stats().split_animal, cap.sub->round_stats().human_rounds);
}

TEST(AnimalMechanism, AnimalMealEndsTheDayWithinTheJumpRadioOfTheStart) {
    Rig r(500, 5.0, 4000.0, 1000.0, 1.0);          // P_c = 1: every human round jumps
    r.run_day();
    const double jump = load_config().host_seeking.animal_jump_radius_m;
    const RoundStats& s = r.sub->round_stats();
    ASSERT_GT(s.split_animal, 400);
    EXPECT_EQ(s.split_person, 0);
    EXPECT_EQ(s.human_meals, 0);
    int moved = 0;
    for (int64_t i = 0; i < r.sub->soa().n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        const double d = std::hypot(r.sub->soa().pos_x[si] - kFemaleX, r.sub->soa().pos_y[si] - kFemaleY);
        if (r.sub->soa().feeding_success[si] == 1) {
            EXPECT_LE(d, jump + 1e-3);
            ++moved;
        }
    }
    EXPECT_GT(moved, 400);
    for (const BiteEvent& e : r.sub->bite_ledger().events_today()) {
        EXPECT_EQ(e.host, HostType::OTHER);
        EXPECT_EQ(e.human_id, -1);
    }
}

TEST(AnimalMechanism, ApproxIsRefusedWithoutAModelAndOracleNeedsNone) {
    Rig r(10, -1.0, 100.0, 1000.0, 0.5);
    r.sub->set_heuristic_mode(HeuristicMode::APPROX);
    EXPECT_THROW(r.sub->validate_heuristic(), std::runtime_error);
    EXPECT_THROW(r.run_day(), std::runtime_error);
    r.sub->set_heuristic_mode(HeuristicMode::ORACLE);
    EXPECT_NO_THROW(r.sub->validate_heuristic());
}

TEST(AnimalMechanism, ApproxWithAStubModelDrawsTheHumanRoundFromQ) {
    // q = 0: no human round, every female is in D-F; q = 1: every female has one.
    Rig none(300, 5.0, 4000.0, 1000.0, 0.5);
    none.sub->set_heuristic_mode(HeuristicMode::APPROX);
    none.sub->set_round_model(std::make_shared<ConstQ>(0.0));
    none.run_day();
    EXPECT_EQ(none.sub->round_stats().human_rounds, 0);
    EXPECT_EQ(none.sub->round_stats().df_encounters, 300);

    Rig all(300, 5.0, 4000.0, 1000.0, 0.5);
    all.sub->set_heuristic_mode(HeuristicMode::APPROX);
    all.sub->set_round_model(std::make_shared<ConstQ>(1.0));
    all.run_day();
    EXPECT_EQ(all.sub->round_stats().human_rounds, 300);
    EXPECT_EQ(all.sub->round_stats().no_human_rounds, 0);

    Rig half(2000, 5.0, 4000.0, 1000.0, 0.5);
    half.sub->set_heuristic_mode(HeuristicMode::APPROX);
    half.sub->set_round_model(std::make_shared<ConstQ>(0.5));
    half.run_day();
    const double sd = std::sqrt(2000.0 * 0.25);
    EXPECT_NEAR(static_cast<double>(half.sub->round_stats().human_rounds), 1000.0, 5.0 * sd);
}

TEST(AnimalMechanism, TwoModesDrawTheSameNumbersForTheSameFemaleDay) {
    // Common random numbers (decision 20): with q = 1 every approx female has a
    // human round; where the oracle's cascade also landed, the split of the phase
    // 2 is the same draw, so the same females go to an animal in both modes.
    Rig oracle(1500, 5.0, 406.0, 1000.0, 0.4);
    oracle.sub->set_record_reference(true);
    oracle.run_day();
    Rig approx(1500, 5.0, 406.0, 1000.0, 0.4);
    approx.sub->set_heuristic_mode(HeuristicMode::APPROX);
    approx.sub->set_round_model(std::make_shared<ConstQ>(1.0));
    approx.run_day();

    const auto mo = oracle.meals();
    const auto ma = approx.meals();
    int compared = 0;
    for (const RoundRecord& rec : oracle.sub->reference_records()) {
        if (rec.truth != 1) continue;                    // the oracle's human rounds only
        const auto io = mo.find(rec.uid);
        const auto ia = ma.find(rec.uid);
        ASSERT_TRUE(io != mo.end());
        if (ia == ma.end()) continue;                    // approx female that did not land
        EXPECT_EQ(io->second, ia->second) << "uid " << rec.uid;
        ++compared;
    }
    EXPECT_GT(compared, 1000);
}

TEST(AnimalMechanism, ReferenceLogHoldsTheTruthAndTheModelQ) {
    Rig r(100, 5.0, 100.0, 1000.0, 0.5);
    r.sub->set_record_reference(true);
    r.sub->set_round_model(std::make_shared<ConstQ>(0.25));    // oracle + a model: pairs (q, truth)
    r.run_day();
    const auto& rec = r.sub->reference_records();
    ASSERT_EQ(rec.size(), 100u);
    int64_t truths = 0;
    for (const RoundRecord& x : rec) {
        EXPECT_NEAR(x.q, 0.25f, 1e-6);
        EXPECT_NEAR(x.x, kFemaleX, 1e-3);
        truths += x.truth;
    }
    EXPECT_EQ(truths, r.sub->round_stats().oracle_human_rounds);
    EXPECT_EQ(r.sub->round_stats().female_days,
              r.sub->round_stats().human_rounds + r.sub->round_stats().no_human_rounds);
}

TEST(AnimalMechanism, ResultDoesNotDependOnTheNumberOfThreads) {
    Rig one(800, 5.0, 406.0, 1000.0, 0.4, /*threads=*/1);
    one.run_day();
    Rig four(800, 5.0, 406.0, 1000.0, 0.4, /*threads=*/4);
    four.run_day();
    EXPECT_EQ(one.meals(), four.meals());
    const RoundStats& a = one.sub->round_stats();
    const RoundStats& b = four.sub->round_stats();
    EXPECT_EQ(a.split_animal, b.split_animal);
    EXPECT_EQ(a.human_meals, b.human_meals);
    EXPECT_EQ(a.df_encounters, b.df_encounters);
}

}  // namespace
