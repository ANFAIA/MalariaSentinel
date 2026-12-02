// SPDX-License-Identifier: MIT
// test_coordinator.cpp — GoogleTest for mal_abm_fast CoordinatorModel
// (contract v3.0).
//
// Exercises the per-day orchestrator (update_habitat_day → to_dataframe →
// sub.advance_day → aggregate_density → write_state_cog) plus the
// candidate floor, the pluvial daily toggle and the salinity gate.
#include <gtest/gtest.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include <gdal.h>
#include <gdal_priv.h>
#include <cpl_string.h>
#include <ogr_api.h>
#include <ogr_srs_api.h>
#include <ogrsf_frmts.h>
#include <netcdf.h>

#include "aoi.hpp"
#include "climate.hpp"
#include "coordinator.hpp"
#include "pool_runtime.hpp"
#include "habitat_availability.hpp"
#include "mosquito_submodel.hpp"
#include "output_contract.hpp"
#include "wire.hpp"

namespace {

mal_abm_fast::AOI make_aoi_4x4() {
    // (0.04 deg x 0.04 deg) at 1000m → cells_per_side() = 5 with the
    // WGS84 constant + ceil rounding (matches the Python AOI).
    mal_abm_fast::AOI aoi;
    aoi.west = 0.0;
    aoi.east = 0.04;
    aoi.south = 0.0;
    aoi.north = 0.04;
    aoi.crs = "EPSG:4326";
    aoi.slug = "test-aoi";
    aoi.resolution_m = 1000;
    aoi.scale = "regional";
    return aoi;
}

std::string temp_dir(const std::string& tag) {
    const std::filesystem::path p =
        std::filesystem::temp_directory_path() /
        ("mal_abm_fast_test_" + tag);
    std::filesystem::create_directories(p);
    return p.string();
}

std::chrono::sys_days make_date(int year, unsigned month, unsigned day) {
    return std::chrono::sys_days{std::chrono::year_month_day{
        std::chrono::year{year},
        std::chrono::month{month},
        std::chrono::day{day}}};
}

std::string sidecar_path_for(const std::string& tif_path) {
    if (tif_path.size() > 4 &&
        tif_path.compare(tif_path.size() - 4, 4, ".tif") == 0) {
        return tif_path.substr(0, tif_path.size() - 4) + ".json";
    }
    return tif_path + ".json";
}

std::string read_file(const std::string& path) {
    std::ifstream f(path);
    std::stringstream buf;
    buf << f.rdbuf();
    return buf.str();
}

std::filesystem::path MakeTmpEnvNC() {
    // Review-a3 item 10 (flaky fix): gtest_discover_tests runs each TEST
    // as its own ctest PROCESS, and WriteSyntheticEnvNC ASSERTs a fixed
    // filename below — two CoordinatorModel tests in parallel both open
    // the same path and one loses (nc_create EEXIST / half-written). The
    // filename is now unique per process (pid) so isolated test runs
    // don't share the file.
    const char* base = std::getenv("TMPDIR");
    std::filesystem::path dir =
        (base && *base) ? std::filesystem::path(base)
                        : std::filesystem::temp_directory_path();
    return dir / ("mal_abm_fast_test_coordinator_" +
                  std::to_string(static_cast<long>(::getpid())) + ".nc");
}

// Contract v3.0 env NC: rainfall + air_temp_c daily, the five static
// habitat planes, optional daily salinity. Rain pattern 60/40 mm.
void WriteSyntheticEnvNC(const std::filesystem::path& path, int n_days,
                         int h = 4, int w = 4,
                         const std::vector<float>& sal_vals = {}) {
    int ncid, dimids[3], vid[2], vidsal;
    int dimid_time, dimid_y, dimid_x;

    ASSERT_EQ(nc_create(path.string().c_str(),
                        NC_CLOBBER | NC_NETCDF4, &ncid), NC_NOERR);
    ASSERT_EQ(nc_def_dim(ncid, "time", NC_UNLIMITED, &dimid_time), NC_NOERR);
    ASSERT_EQ(nc_def_dim(ncid, "y", h, &dimid_y), NC_NOERR);
    ASSERT_EQ(nc_def_dim(ncid, "x", w, &dimid_x), NC_NOERR);
    dimids[0] = dimid_time; dimids[1] = dimid_y; dimids[2] = dimid_x;

    ASSERT_EQ(nc_def_var(ncid, "rainfall", NC_FLOAT, 3, dimids, &vid[0]), NC_NOERR);
    ASSERT_EQ(nc_def_var(ncid, "air_temp_c", NC_FLOAT, 3, dimids, &vid[1]), NC_NOERR);
    const bool with_salinity = !sal_vals.empty();
    if (with_salinity) {
        ASSERT_EQ(nc_def_var(ncid, "salinity_ppt", NC_FLOAT, 3, dimids, &vidsal), NC_NOERR);
    }
    ASSERT_EQ(nc_put_att_text(ncid, NC_GLOBAL, "Conventions", 6, "CF-1.8"), NC_NOERR);

    // Static habitat planes (2-D): a wetland-heavy cell so candidates exist.
    auto def_static = [&](const char* name, float value) {
        int dids[2] = {dimid_y, dimid_x};
        int varid = -1;
        ASSERT_EQ(nc_def_var(ncid, name, NC_FLOAT, 2, dids, &varid), NC_NOERR);
        ASSERT_EQ(nc_enddef(ncid), NC_NOERR);
        std::vector<float> plane(static_cast<size_t>(h) * w, value);
        ASSERT_EQ(nc_put_var_float(ncid, varid, plane.data()), NC_NOERR);
        ASSERT_EQ(nc_redef(ncid), NC_NOERR);
    };
    def_static("jrc_persistent",      0.2f);
    def_static("lc_built",            0.0f);
    def_static("lc_wetland",          0.3f);
    def_static("lc_open_plus_water",  0.3f);
    def_static("lc_crop",             0.0f);

    const float rain_vals[] = {60.0f, 40.0f};
    const float temp_vals[] = {25.0f, 20.0f};
    std::vector<float> buf(h * w);
    size_t start[3] = {0, 0, 0};
    size_t count[3] = {1, static_cast<size_t>(h), static_cast<size_t>(w)};

    for (int d = 0; d < n_days; ++d) {
        start[0] = d;
        std::fill(buf.begin(), buf.end(), rain_vals[d % 2]);
        ASSERT_EQ(nc_put_vara_float(ncid, vid[0], start, count, buf.data()), NC_NOERR);
        std::fill(buf.begin(), buf.end(), temp_vals[d % 2]);
        ASSERT_EQ(nc_put_vara_float(ncid, vid[1], start, count, buf.data()), NC_NOERR);
        if (with_salinity) {
            std::fill(buf.begin(), buf.end(), sal_vals[d % sal_vals.size()]);
            ASSERT_EQ(nc_put_vara_float(ncid, vidsal, start, count, buf.data()), NC_NOERR);
        }
    }
    ASSERT_EQ(nc_close(ncid), NC_NOERR);
}

// Write a single candidate habitat patch (gpkg) at (row, col).
}  // namespace

TEST(MalAbmFastCoordinator, Aoi4x4) {
    using namespace mal_abm_fast;
    AOI aoi = make_aoi_4x4();
    // (0.04 deg x 0.04 deg) at 1000m → 5x5 cells (WGS84 + ceil).
    EXPECT_EQ(aoi.cells_per_side(), 5);
    EXPECT_EQ(cells_per_side_h(aoi), 5);
}

TEST(MalAbmFastCoordinator, FullDayOrchestrator) {
    using namespace mal_abm_fast;
    GDALAllRegister();

    AOI aoi = make_aoi_4x4();
    EXPECT_EQ(aoi.cells_per_side(), 5);
    EXPECT_EQ(cells_per_side_h(aoi), 5);

    const auto nc_path = MakeTmpEnvNC();
    if (std::filesystem::exists(nc_path)) std::filesystem::remove(nc_path);
    WriteSyntheticEnvNC(nc_path, 1);
    auto climate = std::make_shared<ClimateEngine>();
    climate->load_from_env_nc(nc_path.string(), aoi);

    // One pool in cell (0, 0): the adults are seeded there and oviposit into it.
    const int32_t H = climate->h();
    const int32_t W = climate->w();
    auto spec = std::make_shared<ScenarioSpec>();
    spec->id = "coordinator";
    spec->mode = "report";
    spec->days = 1;
    spec->z_fixed = 1.0;
    ScenarioPool pool;
    pool.id = 0;
    pool.x = 0.5 * static_cast<double>(aoi.resolution_m);
    pool.y = (static_cast<double>(H) - 0.5) * static_cast<double>(aoi.resolution_m);
    pool.area_m2 = 100.0;
    pool.xi = 0.0;
    pool.type = PoolType::Open;
    spec->pools = {pool};
    PoolRuntime pools(aoi, H, W, spec, PoolRunOptions{});

    CoordinatorModel coord(aoi, climate, /*seed=*/int32_t{1}, make_date(2024, 1, 1));
    SeedInstruction inst;
    inst.row = 0;
    inst.col = 0;
    inst.lon = aoi.west + 0.5 * (aoi.east - aoi.west) / W;
    inst.lat = aoi.north - 0.5 * (aoi.north - aoi.south) / H;
    inst.n_adults = 30;
    MosquitoSubmodel sub({inst}, /*seed=*/uint64_t{42});
    ASSERT_EQ(sub.total_agents(), 30);
    sub.set_pool_runtime(&pools);

    coord.update_habitat_day();
    EXPECT_EQ(coord.z().size(), static_cast<size_t>(H) * static_cast<size_t>(W));
    const std::vector<float> zeros(static_cast<size_t>(H) * static_cast<size_t>(W), 0.0f);
    const std::vector<float> temp(zeros.size(), 25.0f);
    const std::vector<float> wet(zeros.size(), 1.0f);
    pools.day_rain(0, zeros);
    pools.begin_day(0, temp, {}, wet);
    sub.advance_day(aoi);
    pools.end_day(0);

    const DensityGrid grid = coord.adult_cell_grid(sub);
    EXPECT_EQ(grid.h, H);
    EXPECT_EQ(grid.w, W);
    EXPECT_EQ(grid.data.size(), static_cast<size_t>(H) * static_cast<size_t>(W));

    const std::string out_dir = temp_dir("coordinator_full_day");
    const std::string tif_path = out_dir + "/state.tif";
    const std::string sidecar = sidecar_path_for(tif_path);

    const std::string returned = coord.write_state_cog(
        tif_path, grid, /*year=*/2024, /*month=*/6, /*seed=*/1);
    EXPECT_EQ(returned, tif_path);
    EXPECT_TRUE(std::filesystem::exists(tif_path));
    EXPECT_TRUE(std::filesystem::exists(sidecar));

    const std::string body = read_file(sidecar);
    ASSERT_FALSE(body.empty());
    EXPECT_EQ(body.front(), '{');

    std::filesystem::remove_all(out_dir);
}

TEST(MalAbmFastCoordinator, WriteStateCogReturnsPathAndCreatesSidecar) {
    using namespace mal_abm_fast;
    GDALAllRegister();

    AOI aoi = make_aoi_4x4();
    auto climate = std::make_shared<ClimateEngine>();
    CoordinatorModel coord(aoi, climate, /*seed=*/int32_t{7}, make_date(2024, 1, 1));

    DensityGrid grid;
    grid.h = 5;
    grid.w = 5;
    grid.data.assign(static_cast<size_t>(25), 0.0f);

    const std::string out_dir = temp_dir("write_state");
    const std::string tif_path = out_dir + "/state.tif";
    const std::string sidecar = sidecar_path_for(tif_path);

    const std::string returned = coord.write_state_cog(
        tif_path, grid, /*year=*/2024, /*month=*/6, /*seed=*/7);
    EXPECT_EQ(returned, tif_path);
    EXPECT_TRUE(std::filesystem::exists(tif_path));
    EXPECT_TRUE(std::filesystem::exists(sidecar));

    const std::string body = read_file(sidecar);
    ASSERT_FALSE(body.empty());
    EXPECT_EQ(body.front(), '{');

    std::filesystem::remove_all(out_dir);
}

TEST(CoordinatorModel, RainOverrideDrivesTheMoistureIndex) {
    using namespace mal_abm_fast;
    GDALAllRegister();

    AOI aoi = make_aoi_4x4();
    const auto nc_path = MakeTmpEnvNC();
    if (std::filesystem::exists(nc_path)) std::filesystem::remove(nc_path);
    WriteSyntheticEnvNC(nc_path, 1);
    auto climate = std::make_shared<ClimateEngine>();
    climate->load_from_env_nc(nc_path.string(), aoi);

    CoordinatorModel coord(aoi, climate, /*seed=*/int32_t{3}, make_date(2024, 1, 1));
    const size_t n = static_cast<size_t>(climate->h()) * static_cast<size_t>(climate->w());
    const std::vector<float> rain(n, 20.0f);
    coord.update_habitat_day(0.0f, &rain);
    // From z = 0 one step with 20 mm of rain gives update_z_step(0, 20, delta_days).
    const float expected = update_z_step(0.0f, 20.0f,
                                         static_cast<float>(load_config().pluvial.delta_days));
    ASSERT_GT(n, 0u);
    for (const float z : coord.z()) {
        EXPECT_FLOAT_EQ(z, expected);
    }
    std::filesystem::remove(nc_path);
}
