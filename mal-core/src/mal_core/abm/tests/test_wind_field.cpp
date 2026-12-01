// SPDX-License-Identifier: MIT
// test_wind_field.cpp — the wind file is read by calendar date, not by the
// position of the simulation day in the file.
//
// The fixture is written here: 6-hourly u100/v100 on a 2x2 grid whose
// valid_time starts on 2024-06-01. The wind of calendar day k (0 = June 1) is
// u = 10 + k, v = -k.
#include <gtest/gtest.h>
#include <netcdf.h>

#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <string>
#include <vector>

#include "mal_abm_fast/wind_field.hpp"

namespace fs = std::filesystem;
using mal_abm_fast::WindField;

namespace {

constexpr int kDays = 5;

fs::path write_file(const std::string& name, const std::string& units, double per_6h) {
    const fs::path path = fs::temp_directory_path() / name;
    int ncid, dt, dy, dx, vt, vlat, vlon, vu, vv;
    EXPECT_EQ(nc_create(path.string().c_str(), NC_CLOBBER | NC_NETCDF4, &ncid), NC_NOERR);
    nc_def_dim(ncid, "valid_time", kDays * 4, &dt);
    nc_def_dim(ncid, "latitude", 2, &dy);
    nc_def_dim(ncid, "longitude", 2, &dx);
    nc_def_var(ncid, "valid_time", NC_DOUBLE, 1, &dt, &vt);
    nc_put_att_text(ncid, vt, "units", units.size(), units.c_str());
    nc_def_var(ncid, "latitude", NC_DOUBLE, 1, &dy, &vlat);
    nc_def_var(ncid, "longitude", NC_DOUBLE, 1, &dx, &vlon);
    const int dims[3] = {dt, dy, dx};
    nc_def_var(ncid, "u100", NC_FLOAT, 3, dims, &vu);
    nc_def_var(ncid, "v100", NC_FLOAT, 3, dims, &vv);
    nc_enddef(ncid);
    const double lat[2] = {6.0, 5.75}, lon[2] = {-0.25, 0.0};
    nc_put_var_double(ncid, vlat, lat);
    nc_put_var_double(ncid, vlon, lon);
    std::vector<double> t(kDays * 4);
    std::vector<float> u(kDays * 4 * 4), v(kDays * 4 * 4);
    for (int i = 0; i < kDays * 4; ++i) {
        t[i] = i * per_6h;
        for (int c = 0; c < 4; ++c) {
            u[i * 4 + c] = 10.0f + static_cast<float>(i / 4);
            v[i * 4 + c] = -static_cast<float>(i / 4);
        }
    }
    nc_put_var_double(ncid, vt, t.data());
    nc_put_var_float(ncid, vu, u.data());
    nc_put_var_float(ncid, vv, v.data());
    nc_close(ncid);
    return path;
}

int64_t days_of(int y, unsigned m, unsigned d) {
    return std::chrono::sys_days{std::chrono::year{y} / std::chrono::month{m} / std::chrono::day{d}}
        .time_since_epoch()
        .count();
}

}  // namespace

TEST(WindFieldCalendar, RunStartingLaterReadsTheMatchingDay) {
    const auto path = write_file("wind_field_hours.nc", "hours since 2024-06-01 00:00:00", 6.0);
    WindField w;
    w.load_from_nc(path.string());
    ASSERT_TRUE(w.has_calendar());
    EXPECT_EQ(w.first_day_epoch(), days_of(2024, 6, 1));

    w.set_simulation_start(days_of(2024, 6, 1));
    EXPECT_FLOAT_EQ(w.wind_at(-0.2, 5.9, 0, 0).u, 10.0f);
    w.set_simulation_start(days_of(2024, 6, 3));  // simulation day 0 is June 3
    EXPECT_FLOAT_EQ(w.wind_at(-0.2, 5.9, 0, 0).u, 12.0f);
    EXPECT_FLOAT_EQ(w.wind_at(-0.2, 5.9, 1, 0).v, -3.0f);
}

TEST(WindFieldCalendar, OutsideTheFileIsZero) {
    const auto path = write_file("wind_field_seconds.nc", "seconds since 2024-06-01 00:00:00", 21600.0);
    WindField w;
    w.load_from_nc(path.string());
    w.set_simulation_start(days_of(2024, 1, 1));  // five months before the file
    EXPECT_FLOAT_EQ(w.wind_at(-0.2, 5.9, 10, 0).u, 0.0f);
    w.set_simulation_start(days_of(2024, 6, 4));
    EXPECT_FLOAT_EQ(w.wind_at(-0.2, 5.9, 1, 0).u, 14.0f);
    EXPECT_FLOAT_EQ(w.wind_at(-0.2, 5.9, 2, 0).u, 0.0f);  // June 6: past the end
}
