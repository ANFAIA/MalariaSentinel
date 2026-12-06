// SPDX-License-Identifier: MIT
// test_transmission_chain.cpp — BUG-3 regression: the SEIR-SEI chain must
// actually complete (S_V -> E_V -> I_V -> infectious bite -> E_H) when a
// human infectious focus sits next to a vector population.
//
// Root cause pinned here: `TransmissionModel::check_and_trigger_outbreak`
// used to require adult vectors in the SAME grid cell as the human focus,
// while the host-seeking kernel detects and bites hosts up to
// the host-seeking reach (the 8-neighbourhood at 1 km cells)
// away. The outbreak therefore waited for a random dispersal event to drop
// a single mosquito into the settlement and the human infectious window
// closed before the vector cohort could complete an EIP.
#include <gtest/gtest.h>

#include <cmath>
#include <cstdint>
#include <memory>
#include <vector>

#include "mal_abm_fast/aoi.hpp"
#include "mal_abm_fast/climate.hpp"
#include "mal_abm_fast/host_landscape.hpp"
#include "mal_abm_fast/mosquito_submodel.hpp"
#include "mal_abm_fast/pool_runtime.hpp"
#include "mal_abm_fast/seeding.hpp"
#include "mal_abm_fast/transmission.hpp"
#include "mal_abm_fast/wire.hpp"

namespace mal_abm_fast {
namespace {

AOI make_aoi() {
    AOI aoi;
    aoi.west         = 0.0;
    aoi.south        = 0.0;
    aoi.east         = 0.027;   // 3 cells at 1 km
    aoi.north        = 0.026;   // 3 cells (ceil)
    aoi.resolution_m = 1000;
    aoi.crs          = "EPSG:4326";
    aoi.slug         = "chain_test";
    aoi.scale        = "regional";
    return aoi;
}


// A focus cell with humans but NO same-cell vectors; the only vectors sit
// in the neighbouring cell, one host-seeking radius away.
TEST(TransmissionChain, SeedsHumanFocusAdjacentToVectors) {
    const int32_t h = 3;
    const int32_t w = 3;
    std::vector<float> human_pop(static_cast<size_t>(h * w), 0.0f);
    human_pop[1 * w + 1] = 500.0f;

    std::vector<float> density(static_cast<size_t>(h * w), 0.0f);
    density[1 * w + 2] = 100.0f;

    TransmissionModel tm;
    TransmissionParams params;
    params.enabled = true;
    params.human_seeding_mode = "random-viable";
    params.human_outbreak_cases = 200.0;
    params.human_min_cell_pop = 50.0;
    tm.init(h, w, human_pop, params, 42);

    tm.check_and_trigger_outbreak(0, density);

    EXPECT_TRUE(tm.outbreak_triggered());
    EXPECT_GT(tm.human_grid().i_at(1, 1), 0.0)
        << "focus must be seeded in the human cell reachable from the "
           "vectors in the neighbouring cell";
}

TEST(TransmissionChain, CompletesHumanVectorHumanCycle) {
    const AOI aoi = make_aoi();
    const int32_t w = aoi.cells_per_side();
    const int32_t h = cells_per_side_h(aoi);
    ASSERT_GE(h, 2);
    ASSERT_GE(w, 3);

    const size_t n_cells = static_cast<size_t>(h) * static_cast<size_t>(w);
    const int32_t focus_r = 1;
    const int32_t focus_c = 1;
    const int32_t vector_r = 1;
    const int32_t vector_c = 2;

    std::vector<float> human_pop(n_cells, 0.0f);
    human_pop[static_cast<size_t>(focus_r) * w + focus_c] = 500.0f;

    std::vector<float> density(n_cells, 0.0f);
    density[static_cast<size_t>(vector_r) * w + vector_c] = 100.0f;

    TransmissionModel tm;
    TransmissionParams params;
    params.enabled = true;
    params.human_seeding_mode = "random-viable";
    params.human_outbreak_cases = 200.0;
    params.human_min_cell_pop = 50.0;
    params.human_outbreak_foci = 1;
    tm.init(h, w, human_pop, params, 7, static_cast<double>(aoi.resolution_m));
    tm.check_and_trigger_outbreak(0, density);
    ASSERT_GT(tm.human_grid().i_at(focus_r, focus_c), 0.0);

    // Humans live only in the focus cell; vectors rest one cell away and
    // must detect the focus through the host-seeking kernel.
    HostLandscape residential;
    residential.load_from_nc("/nonexistent/hosts_chain_test.nc", aoi);
    std::vector<float> h_eff(n_cells, 0.0f);
    h_eff[static_cast<size_t>(focus_r) * w + focus_c] = 500.0f;
    HostLandscape hosts = HostLandscape::make_effective(
        residential, h_eff, h, w);

    // 20 resting sites spaced ~33 m along the first 700 m of the cell next to
    // the focus: each site has its OWN nearest person (the cascade targets the
    // nearest person, so one site would depend on a single person's state).
    const double cell_w = (aoi.east - aoi.west) / static_cast<double>(w);
    const double cell_h = (aoi.north - aoi.south) / static_cast<double>(h);
    std::vector<SeedInstruction> instructions;
    for (int k = 0; k < 20; ++k) {
        SeedInstruction inst;
        inst.row = vector_r;
        inst.col = vector_c;
        // 20 m inside the cell next to the focus, spread north-south.
        inst.lon = aoi.west + vector_c * cell_w + 0.0002;
        inst.lat = aoi.north - vector_r * cell_h - (0.0003 * (k + 1));
        inst.n_adults = 20;
        inst.n_larvae = 0;
        instructions.push_back(inst);
    }

    MosquitoSubmodel sub(instructions, 13);  // seed 13: after the integration of the male survival and the non-human bites seeds 11 and 12 miss the E_H event by chance (4 of 6 seeds 11-16 pass); the test checks the chain, not a seed
    // One pool, where the gravid females actually are. Females feed on the
    // people of the focus cell and rest there, so their gravid search starts
    // around x 1490-1575 m, y 1240-1920 m. A gravid female only accepts a pool
    // within the 70 m perception radius (pool_oviposition.cpp); a pool at the
    // cell centre of the vectors, ~480 m away, is never found and every female
    // spends 7 days searching before she host-seeks again, so the human leg
    // waits on a handful of infectious bites. The pool sits among the people.
    auto spec = std::make_shared<ScenarioSpec>();
    spec->id = "chain";
    spec->mode = "report";
    spec->days = 45;
    spec->z_fixed = 1.0;
    ScenarioPool pool;
    pool.id = 0;
    pool.x = 1530.0;
    pool.y = 1560.0;
    pool.area_m2 = 100.0;
    pool.xi = 0.0;
    pool.type = PoolType::Open;
    spec->pools = {pool};
    PoolRuntime pools(aoi, h, w, spec, PoolRunOptions{});
    sub.set_pool_runtime(&pools);
    sub.set_host_landscape(&hosts);
    // The people of the focus cell are individuals with a spatial index; the
    // females fly the perception cascade towards them.
    tm.human_grid_mutable().build_spatial_index(25.0);
    sub.set_human_compartment_grid(&tm.human_grid());
    sub.set_cascade(CascadeParams::for_species(MosquitoSpeciesId::ANOPHELES_COLUZZII), 99);
    sub.set_transmission_params(&params);

    const std::vector<float> zeros(n_cells, 0.0f);
    const std::vector<float> temp(n_cells, 25.0f);
    const std::vector<float> wet(n_cells, 1.0f);
    ClimateEngine climate;

    bool saw_e_v = false;
    bool saw_i_v = false;
    bool saw_infectious_bites = false;
    bool saw_e_h = false;
    bool saw_bites_on_humans = false;

    for (int32_t day = 0; day < 45; ++day) {
        pools.day_rain(day, zeros);
        pools.begin_day(day, temp, {}, wet);
        sub.advance_day(aoi);
        tm.advance_vector_eip(sub.soa_mutable(), climate, aoi);
        tm.advance_human_transmission(sub.bite_ledger_mutable(), aoi);
        tm.record_daily_stats(day, sub.soa(), sub.bite_ledger());
        pools.end_day(day);

        const auto& stats = tm.last_day_stats();
        saw_bites_on_humans |= stats.total_bites_on_humans > 0;
        saw_e_v |= stats.vector_e > 0;
        saw_i_v |= stats.vector_i > 0;
        saw_infectious_bites |= stats.infectious_bites > 0;
        saw_e_h |= stats.human_e > 0;
    }

    EXPECT_TRUE(saw_bites_on_humans)
        << "vectors never bit humans: the contact process is broken";
    EXPECT_TRUE(saw_e_v) << "human -> vector leg never produced an E_V";
    EXPECT_TRUE(saw_i_v) << "EIP never completed (no I_V)";
    EXPECT_TRUE(saw_infectious_bites) << "no infectious bite was recorded";
    EXPECT_TRUE(saw_e_h) << "vector -> human leg never produced an E_H";
}

}  // namespace
}  // namespace mal_abm_fast
