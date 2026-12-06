// SPDX-License-Identifier: MIT
// bench_round_model.cpp — cost of one query of q (plan individualization-calibracion-
// picaduras, section 6, point 7(b): "coste por consulta: el del radio (tabla de D-A) más el
// de cada variable extra"). NOT a test: it prints JSON lines the calibration package reads.
//
//   bench_round_model [wind_field.nc]
//
// For each density of people (per km^2) and each scan radius it times
// compute_round_inputs (the people scan; with and without the bin-density disc) over random
// positions of a 3 km x 3 km arrangement, and times the extra variables: the wind lookup
// (WindField::wind_at) and the animal density (a landscape cell read).
#include <chrono>
#include <cstdint>
#include <iostream>
#include <vector>

#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/host_landscape.hpp"
#include "mal_abm_fast/human_state.hpp"
#include "mal_abm_fast/prng.hpp"
#include "mal_abm_fast/round_model.hpp"
#include "mal_abm_fast/wind_field.hpp"

using namespace mal_abm_fast;
using Clock = std::chrono::steady_clock;

namespace {
volatile double g_sink = 0.0;

template <typename F>
double ns_per_call(int reps, F&& f) {
    const auto t0 = Clock::now();
    for (int i = 0; i < reps; ++i) f(i);
    const auto t1 = Clock::now();
    return std::chrono::duration<double, std::nano>(t1 - t0).count() / static_cast<double>(reps);
}
}  // namespace

int main(int argc, char** argv) {
    const double window_m = 3000.0;
    for (const double density : {537.0, 2339.0, 5504.0, 25000.0}) {
        const int n = static_cast<int>(density * (window_m / 1000.0) * (window_m / 1000.0));
        HumanCompartmentGrid g;
        g.init(10, 10, std::vector<float>(100, 0.0f), 12, 20, 180, false, 0.0, 1000.0, 5);
        Prng rng(11);
        std::vector<HumanSeed> people(static_cast<size_t>(n));
        for (auto& p : people) {
            p.x = 3500.0 + window_m * rng.uniform_double();
            p.y = 3500.0 + window_m * rng.uniform_double();
        }
        g.set_individuals(people);
        g.build_spatial_index(25.0);     // co2_activation_radius_m / 4, as the engine does
        std::vector<std::pair<double, double>> q(2000);
        for (auto& p : q) p = {4000.0 + 2000.0 * rng.uniform_double(), 4000.0 + 2000.0 * rng.uniform_double()};
        for (const double r : kRoundRadiiM) {
            for (const bool crowd : {false, true}) {
                RoundInputs in;
                const int reps = 20000;
                const double ns = ns_per_call(reps, [&](int i) {
                    const auto& pq = q[static_cast<size_t>(i) % q.size()];
                    compute_round_inputs(&g, pq.first, pq.second, WindSample{}, 0.0, r, crowd, in);
                    g_sink = g_sink + in.n[0];
                });
                std::cout << "{\"kind\":\"people\",\"density_per_km2\":" << density << ",\"radius_m\":" << r
                          << ",\"crowd\":" << (crowd ? "true" : "false") << ",\"ns_per_query\":" << ns << "}\n";
            }
        }
    }
    if (argc > 1) {
        WindField w;
        w.load_from_nc(argv[1]);
        Prng rng(3);
        const double ns = ns_per_call(2000000, [&](int i) {
            const WindVector v = w.wind_at(-0.19 + 0.08 * rng.uniform_double(), 5.71 + 0.07 * rng.uniform_double(),
                                           i % 5, 12);
            g_sink = g_sink + v.u;
        });
        std::cout << "{\"kind\":\"wind\",\"ns_per_query\":" << ns << "}\n";
    }
    std::vector<HostCell> cells(100);
    for (size_t i = 0; i < cells.size(); ++i) cells[i].chickens_present = static_cast<float>(i);
    const HostLandscape hl = HostLandscape::from_cells(10, 10, cells);
    const double ns = ns_per_call(20000000, [&](int i) {
        g_sink = g_sink + static_cast<double>(hl.at(i % 10, (i / 10) % 10).chickens_present);
    });
    std::cout << "{\"kind\":\"animals\",\"ns_per_query\":" << ns << "}\n";
    return 0;
}
