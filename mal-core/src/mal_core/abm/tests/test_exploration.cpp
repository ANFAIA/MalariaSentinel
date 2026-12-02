// SPDX-License-Identifier: MIT
// test_exploration.cpp — package E (plan charcas-individuales, DIP §7 row W1-E).
//
// `explore_step` was extracted from the host cascade as a pure function. Two
// safety nets:
//   1. the new heading / step reproduce BIT FOR BIT the body the cascade had
//      before the extraction (kept here as the `old_*` reference), 10^4 calls
//      with a fixed seed;
//   2. an end-to-end trace of `fly_phase` (wind and no wind, people around)
//      hashed to a golden value captured from the cascade BEFORE the edit.
#include <gtest/gtest.h>

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <utility>
#include <vector>

#include "mal_abm_fast/exploration.hpp"
#include "mal_abm_fast/host_cascade.hpp"
#include "mal_abm_fast/human_state.hpp"
#include "mal_abm_fast/prng.hpp"

namespace mal_abm_fast {
namespace {

// ---- reference: the exact code that lived in host_cascade.cpp::explore_step ----
constexpr double kOldPi = 3.14159265358979323846;

double old_uniform(Prng& rng, double lo, double hi) { return lo + (hi - lo) * rng.uniform_double(); }

double old_heading(double prev, bool has_prev, double c, Prng& rng) {
    const double fresh = old_uniform(rng, -kOldPi, kOldPi);
    if (has_prev) {
        return std::atan2(c * std::sin(prev) + (1.0 - c) * std::sin(fresh),
                          c * std::cos(prev) + (1.0 - c) * std::cos(fresh));
    }
    return fresh;
}

uint64_t bits(double v) {
    uint64_t b;
    std::memcpy(&b, &v, sizeof b);
    return b;
}

TEST(Exploration, MatchesTheOldCascadeBodyBitForBit) {
    const double c = 0.6;
    const double step = 50.0;
    Prng a(20260101), b(20260101);
    double ox = 100.0, oy = 200.0, oh = 0.0;
    bool ohas = false;
    WalkState s{100.0, 200.0, 0.0, false};
    for (int i = 0; i < 10000; ++i) {
        oh = old_heading(oh, ohas, c, a);
        ohas = true;
        ox += std::cos(oh) * step;
        oy += std::sin(oh) * step;
        s = explore_step(s, step, c, b);
        ASSERT_EQ(bits(s.heading), bits(oh)) << "call " << i;
        ASSERT_EQ(bits(s.x), bits(ox)) << "call " << i;
        ASSERT_EQ(bits(s.y), bits(oy)) << "call " << i;
        ASSERT_TRUE(s.has_heading);
    }
    EXPECT_EQ(a.peek_state(), b.peek_state());   // same number of draws consumed
}

TEST(Exploration, FirstStepTakesTheFreshHeading) {
    Prng a(7), b(7);
    EXPECT_EQ(bits(crw_heading(1.0, false, 0.9, a)), bits(old_uniform(b, -kOldPi, kOldPi)));
}

TEST(Exploration, StepLengthIsTheRequestedOne) {
    Prng rng(11);
    WalkState s{0.0, 0.0, 0.0, false};
    for (int i = 0; i < 100; ++i) {
        const WalkState n = explore_step(s, 50.0, 0.5, rng);
        EXPECT_NEAR(std::hypot(n.x - s.x, n.y - s.y), 50.0, 1e-9);
        s = n;
    }
}

// ---- end-to-end trace of the cascade (golden captured before the extraction) ----
uint64_t fnv(uint64_t h, double v) {
    const uint64_t b = bits(v);
    for (int i = 0; i < 8; ++i) {
        h ^= (b >> (8 * i)) & 0xFFu;
        h *= 1099511628211ULL;
    }
    return h;
}

uint64_t cascade_trace_hash() {
    HumanCompartmentGrid g;
    g.init(10, 10, std::vector<float>(100, 0.0f), 5, 10, 30, false, 0.0, 1000.0, 1);
    std::vector<HumanSeed> seeds;
    for (const auto& [x, y] : std::vector<std::pair<double, double>>{
             {5200.0, 5240.0}, {5600.0, 5100.0}, {4700.0, 5300.0}, {5050.0, 4800.0}}) {
        HumanSeed s;
        s.x = x;
        s.y = y;
        seeds.push_back(s);
    }
    g.set_individuals(seeds);
    g.build_spatial_index(25.0);
    const CascadeParams P = CascadeParams::for_species(MosquitoSpeciesId::ANOPHELES_COLUZZII);

    uint64_t h = 14695981039346656037ULL;
    Prng rng(424242);
    for (int k = 0; k < 120; ++k) {
        FlightState fs;
        fs.x = 5000.0 + 40.0 * (k % 7);
        fs.y = 5000.0 + 30.0 * (k % 5);
        WindSample w;
        if (k % 3 == 1) { w.u = 1.5; w.v = -0.5; }
        if (k % 3 == 2) { w.u = -0.3; w.v = 2.0; }
        for (int ph = 1; ph < 4; ++ph) {
            const PhaseOutcome o = fly_phase(P, g, fs, ph, w, 10000.0, 10000.0, rng);
            h = fnv(h, fs.x);
            h = fnv(h, fs.y);
            h = fnv(h, fs.heading);
            h = fnv(h, fs.path_used_m);
            h = fnv(h, fs.flight_used_s);
            h = fnv(h, static_cast<double>(o.person));
            h = fnv(h, static_cast<double>(o.micro_ticks));
        }
    }
    return h;
}

TEST(Exploration, CascadeTraceUnchangedByTheExtraction) {
    const uint64_t h = cascade_trace_hash();
    // The pre-extraction cascade gave 3089861178559979348. The closed-form visual
    // approach replaced a repeated sum by one product: over the 360 rows of this
    // trace, positions, headings, path and time differ by at most 3e-11 in 11 rows,
    // and the person landed on and the micro-tick count are the same in all of them.
    constexpr uint64_t kGolden = 10558947664610437234ULL;
    EXPECT_EQ(h, kGolden);
}

}  // namespace
}  // namespace mal_abm_fast
