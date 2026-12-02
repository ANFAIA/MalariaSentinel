// SPDX-License-Identifier: MIT
// pool_route_fixture.hpp — a small pool-route run for the submodel tests.
//
// A 10x10 AOI of 111 km cells with two permanent pools (cells (1,1) and (2,2)),
// both wet every day (z_fixed = 1). The helpers drive one day of the pool
// runtime (rain, forcing, water state) so a test can call
// MosquitoSubmodel::advance_day without an env NC.
#pragma once

#include <memory>
#include <vector>

#include "aoi.hpp"
#include "pool_runtime.hpp"
#include "seeding.hpp"
#include "wire.hpp"

namespace mal_abm_fast::testing {

inline constexpr int kPoolFixtureH = 10;
inline constexpr int kPoolFixtureW = 10;
// Cell size in metres: 111320 m, so the AOI is exactly 10 x 10 cells.
inline constexpr double kPoolFixtureCellM = 111320.0;

inline AOI make_pool_fixture_aoi() {
    AOI aoi;
    aoi.west = 0.0;
    aoi.south = 0.0;
    aoi.east = 10.0;
    aoi.north = 10.0;
    aoi.crs = "EPSG:4326";
    aoi.slug = "pool-fixture";
    aoi.resolution_m = 111320;
    aoi.scale = "regional";
    return aoi;
}

// Centre (x, y) in metres from the south-west corner of cell (row, col).
inline void pool_fixture_cell_centre(int row, int col, double& x, double& y) {
    x = (static_cast<double>(col) + 0.5) * kPoolFixtureCellM;
    y = (static_cast<double>(kPoolFixtureH - 1 - row) + 0.5) * kPoolFixtureCellM;
}

inline std::shared_ptr<const ScenarioSpec> make_pool_fixture_spec(int days = 30) {
    auto spec = std::make_shared<ScenarioSpec>();
    spec->id = "pool-fixture";
    spec->mode = "report";
    spec->days = days;
    ScenarioPool a;
    a.id = 0;
    pool_fixture_cell_centre(1, 1, a.x, a.y);
    a.area_m2 = 100.0;
    a.xi = 0.0;
    a.type = PoolType::Open;
    ScenarioPool b;
    b.id = 1;
    pool_fixture_cell_centre(2, 2, b.x, b.y);
    b.area_m2 = 100.0;
    b.xi = 0.0;
    b.type = PoolType::Open;
    spec->pools = {a, b};
    spec->z_fixed = 1.0;
    return spec;
}

inline std::unique_ptr<PoolRuntime> make_pool_fixture_runtime(const AOI& aoi, int days = 30) {
    return std::make_unique<PoolRuntime>(aoi, kPoolFixtureH, kPoolFixtureW,
                                         make_pool_fixture_spec(days), PoolRunOptions{});
}

// Drives today's forcing into the runtime: no rain (the scenario z is fixed),
// constant air/water temperature `temp_c`, freshwater.
inline void pool_fixture_begin_day(PoolRuntime& pools, int day, float temp_c = 25.0f) {
    const size_t n = static_cast<size_t>(kPoolFixtureH) * static_cast<size_t>(kPoolFixtureW);
    const std::vector<float> rain(n, 0.0f);
    const std::vector<float> temp(n, temp_c);
    const std::vector<float> z(n, 1.0f);
    pools.day_rain(day, rain);
    pools.begin_day(day, temp, {}, z);
}

}  // namespace mal_abm_fast::testing
