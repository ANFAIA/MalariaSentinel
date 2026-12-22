// SPDX-License-Identifier: MIT
// env_reader.cpp — read the daily env NetCDF into a flat DailyEnvBands
// struct (the legacy 4-band COG reader `read_env_tif` was removed — the
// env input contract is NC-only: the reader accepts a daily env NetCDF
// and nothing else).

#include "env_reader.hpp"

#include <netcdf.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>
#include <chrono>
#include <cstdio>
#include <cmath>

#include "gdal.h"

namespace mal_abm_fast {
namespace env_reader {

// -- internal helpers ---------------------------------------------------------

namespace {

// One-shot GDAL driver registration. GDALAllRegister is reference-counted
// by GDAL itself, so it's safe to call multiple times; we guard with a
// static local to keep the call cheap after the first invocation.
void EnsureGdalRegistered() {
    static const bool kRegistered = []() {
        GDALAllRegister();
        return true;
    }();
    (void)kRegistered;
}

// Read one raster band into a row-major float32 vector. Returns
// {h*w floats, h, w}. Throws std::runtime_error on failure.
struct BandRead {
    std::vector<float> data;
    int32_t            h = 0;
    int32_t            w = 0;
};

BandRead ReadBand(GDALRasterBandH band) {
    if (band == nullptr) {
        throw std::runtime_error(
            "env_reader::ReadBand: null band handle");
    }
    const int h = GDALGetRasterBandYSize(band);
    const int w = GDALGetRasterBandXSize(band);
    if (h <= 0 || w <= 0) {
        throw std::runtime_error(
            "env_reader::ReadBand: band has non-positive size");
    }
    BandRead out;
    out.h = static_cast<int32_t>(h);
    out.w = static_cast<int32_t>(w);
    out.data.assign(static_cast<size_t>(h) * static_cast<size_t>(w), 0.0f);

    const CPLErr err = GDALRasterIO(
        band, GF_Read,
        0, 0, w, h,
        out.data.data(), w, h,
        GDT_Float32, 0, 0);
    if (err != CE_None) {
        throw std::runtime_error(
            std::string("env_reader::ReadBand: GDALRasterIO failed: ")
            + CPLGetLastErrorMsg());
    }
    return out;
}

// GDAL's netCDF driver exposes an index-ordered y dimension from south to
// north as a north-up raster, so RasterIO returns the vertical order reversed
// relative to the row-major arrays written by daily_nc.py. Restore the
// producer's row order before the ABM aligns climate cells with habitat rows.
void FlipVertical(BandRead& band) {
    for (int32_t row = 0; row < band.h / 2; ++row) {
        const int32_t other = band.h - 1 - row;
        auto first = band.data.begin() +
            static_cast<std::ptrdiff_t>(row) * band.w;
        auto second = band.data.begin() +
            static_cast<std::ptrdiff_t>(other) * band.w;
        std::swap_ranges(first, first + band.w, second);
    }
}

// RAII wrapper around GDALDatasetH to guarantee GDALClose runs even
// when the body of read_env_nc throws.
struct DatasetCloser {
    GDALDatasetH ds;
    explicit DatasetCloser(GDALDatasetH d) : ds(d) {}
    ~DatasetCloser() { if (ds) GDALClose(ds); }
    DatasetCloser(const DatasetCloser&) = delete;
    DatasetCloser& operator=(const DatasetCloser&) = delete;
};

}  // namespace

// -- NetCDF reader (daily-env-netcdf feature) --------------------------------

DailyEnvBands read_env_nc(const std::string& path, int32_t max_days) {
    EnsureGdalRegistered();

    // GDAL's netCDF driver exposes multi-variable files as subdatasets
    // (NETCDF:"path":varname). Each subdataset contains bands = time
    // steps for that variable. We open the root to find subdatasets,
    // then open each required variable's subdataset to read bands.
    GDALDatasetH root = GDALOpen(path.c_str(), GA_ReadOnly);
    if (root == nullptr) {
        throw std::runtime_error(
            std::string("env_reader::read_env_nc: GDALOpen failed for ")
            + path + ": " + CPLGetLastErrorMsg());
    }

    // Collect subdataset names from the root's SUBDATASETS metadata domain.
    const char* const* md = GDALGetMetadata(root, "SUBDATASETS");
    std::unordered_map<std::string, std::string> subdatasets;
    for (int i = 0; md && md[i]; ++i) {
        const std::string key(md[i]);
        if (key.find("_NAME=") != std::string::npos) {
            // Format: SUBDATASET_1_NAME=NETCDF:"path":varname
            auto eq = key.find('=');
            auto val = key.substr(eq + 1);
            auto colon = val.rfind(':');
            if (colon != std::string::npos) {
                std::string varname = val.substr(colon + 1);
                // Strip trailing quotes if any
                if (!varname.empty() && varname.back() == '"')
                    varname.pop_back();
                subdatasets[varname] = val;
            }
        }
    }
    GDALClose(root);

    DailyEnvBands out;
    out.transform.fill(0.0);

    // `static_plane=true` reads a single-plane variable (e.g. static
    // TWI) and skips the n_days consistency check that time-series
    // variables must satisfy.
    auto read_variable = [&](const char* varname,
                             bool static_plane = false) -> std::vector<float> {
        auto it = subdatasets.find(varname);
        if (it == subdatasets.end()) {
            throw std::runtime_error(
                std::string("env_reader::read_env_nc: missing required variable '")
                + varname + "' in " + path);
        }
        GDALDatasetH ds = GDALOpen(it->second.c_str(), GA_ReadOnly);
        if (ds == nullptr) {
            throw std::runtime_error(
                std::string("env_reader::read_env_nc: failed to open subdataset for '")
                + varname + "': " + CPLGetLastErrorMsg());
        }
        DatasetCloser closer(ds);

        const int nbands = GDALGetRasterCount(ds);
        if (nbands <= 0) {
            throw std::runtime_error(
                std::string("env_reader::read_env_nc: variable '")
                + varname + "' has no bands");
        }

        // Determine how many bands to read
        const int bands_to_read = static_plane
            ? nbands
            : ((max_days > 0 && max_days < nbands) ? max_days : nbands);

        std::vector<float> result;
        for (int i = 1; i <= bands_to_read; ++i) {
            BandRead br = ReadBand(GDALGetRasterBand(ds, i));
            FlipVertical(br);
            if (out.h == 0) { out.h = br.h; out.w = br.w; }
            else if (out.h != br.h || out.w != br.w) {
                throw std::runtime_error(
                    std::string("env_reader::read_env_nc: variable '")
                    + varname + "' has inconsistent band shape");
            }
            result.insert(result.end(), br.data.begin(), br.data.end());
        }

        if (!static_plane) {
            if (out.n_days == 0) {
                out.n_days = bands_to_read;
            } else if (out.n_days != bands_to_read) {
                throw std::runtime_error(
                    std::string("env_reader::read_env_nc: variable '")
                    + varname + "' has " + std::to_string(bands_to_read)
                    + " time steps, expected " + std::to_string(out.n_days));
            }
        }
        return result;
    };

    out.rainfall     = read_variable("rainfall");
    out.air_temp_c   = read_variable("air_temp_c");

    // Correctness guard (2026-10-20 freeze bug): the NC NoData sentinel
    // is a FINITE float, so it slipped past the isfinite checks
    // downstream and reached the thermal development curves as a valid
    // temperature — every rate curve returns 0 at T <= threshold and the
    // aquatic cohorts never develop (whole-year freeze, n_emerged = 0).
    // Replace the sentinel with NaN here so the load-time neighbor
    // imputation (climate.cpp) fills it as missing data, the intended path.
    for (float& t : out.air_temp_c) {
        if (!std::isfinite(t) || t < -900.0f) t = std::numeric_limits<float>::quiet_NaN();
    }

    // Static habitat features — contract v3.0. Each optional: a missing
    // plane logs and stays empty (the coordinator clamps missing
    // features to 0 and the habitat potential degenerates accordingly).
    const size_t expected_static =
        static_cast<size_t>(out.h) * static_cast<size_t>(out.w);
    // `optional` planes (the additive basemap) stay silent when absent: an
    // env NC predating the plane is a normal, supported input, not a defect.
    auto read_static = [&](const char* name, std::vector<float>& dst,
                           bool optional = false) {
        try {
            std::vector<float> v = read_variable(name, /*static_plane=*/true);
            if (v.size() == expected_static) {
                for (float& x : v) {
                    if (!std::isfinite(x) || x < 0.0f) x = 0.0f;
                    else if (x > 1.0f) x = 1.0f;
                }
                dst = std::move(v);
            }
        } catch (const std::exception&) {
            if (optional) return;
            std::cerr << "env_reader: WARNING static var '" << name
                      << "' unavailable in env NC; treating as 0.\n";
        }
    };
    read_static("jrc_persistent",      out.jrc_persistent);
    read_static("lc_built",            out.lc_built);
    read_static("lc_wetland",          out.lc_wetland);
    read_static("lc_open_plus_water",  out.lc_open_plus_water);
    read_static("lc_crop",             out.lc_crop);
    // Optional land fraction (0..1): the truthful basemap plane. Read with
    // the same static-plane path as the habitat features (a plain
    // read_variable() call rejects 2-D planes). Missing -> empty; the
    // renderer then falls back to the legacy basemap. Never enters
    // HabitatFeatures, so dynamics are untouched.
    read_static("land_frac", out.land_frac, /*optional=*/true);

    // Optional salinity (psu). The env NC predates salinity; a file
    // without `salinity_ppt` must load identically (salinity_ empty,
    // accessor returns 0.0 = freshwater, the legacy behaviour).
    if (subdatasets.count("salinity_ppt") != 0) {
        std::vector<float> v = read_variable("salinity_ppt");
        const size_t expected = static_cast<size_t>(out.n_days)
                             * static_cast<size_t>(out.h) * static_cast<size_t>(out.w);
        if (v.size() != expected) {
            throw std::runtime_error(
                std::string("env_reader::read_env_nc: salinity_ppt size ")
                + std::to_string(v.size()) + " != " + std::to_string(expected));
        }
        // Fill no-data / NaN / negative values with 0.0 (freshwater).
        for (float& x : v) {
            if (!std::isfinite(x)) x = 0.0f;
            else if (x < 0.0f) x = 0.0f;
        }
        out.salinity_ppt = std::move(v);
    }

    // Static-band netCDF-C fallback (preserved): older GDAL netCDF
    // drivers do not expose plain 2-D (y, x) variables as SUBDATASETS;
    // fetch statics straight from the file by variable name.
    auto read_static_netcdf = [&](const char* varname,
                                  std::vector<float>& dst) {
        if (!dst.empty()) return;  // GDAL path already delivered it
        int ncid = -1;
        if (nc_open(path.c_str(), NC_NOWRITE, &ncid) != NC_NOERR) return;
        int varid = -1;
        int ndims = 0;
        int dimids[2] = {-1, -1};
        size_t dims[2] = {0, 0};
        if (nc_inq_varid(ncid, varname, &varid) == NC_NOERR &&
            nc_inq_var(ncid, varid, nullptr, nullptr, &ndims, dimids,
                       nullptr) == NC_NOERR && ndims == 2 &&
            nc_inq_dimlen(ncid, dimids[0], &dims[0]) == NC_NOERR &&
            nc_inq_dimlen(ncid, dimids[1], &dims[1]) == NC_NOERR &&
            dims[0] == static_cast<size_t>(out.h) &&
            dims[1] == static_cast<size_t>(out.w)) {
            std::vector<float>& v = dst;
            v.assign(dims[0] * dims[1], 0.0f);
            if (nc_get_var_float(ncid, varid, v.data()) == NC_NOERR) {
                for (float& x : v) {
                    if (!std::isfinite(x) || x < 0.0f) x = 0.0f;
                    else if (x > 1.0f) x = 1.0f;
                }
            } else {
                v.clear();
            }
        }
        nc_close(ncid);
    };
    read_static_netcdf("jrc_persistent",      out.jrc_persistent);
    read_static_netcdf("lc_built",            out.lc_built);
    read_static_netcdf("lc_wetland",          out.lc_wetland);
    read_static_netcdf("lc_open_plus_water",  out.lc_open_plus_water);
    read_static_netcdf("lc_crop",             out.lc_crop);
    // Optional truthful basemap (additive plane; see header). The GDAL
    // reader above normally fills this; this netCDF pass is the fallback
    // for files GDAL cannot enumerate.
    if (out.land_frac.empty()) {
        std::vector<float> v;
        read_static_netcdf("land_frac", v);
        if (v.size() == static_cast<size_t>(out.h) * static_cast<size_t>(out.w)) {
            out.land_frac = std::move(v);
        }
    }
    if (out.land_frac.empty()) {
        std::cerr << "env_reader: note: env NC has no usable 'land_frac' plane; "
                     "the renderer falls back to the legacy basemap.\n";
    }

    if (out.h <= 0 || out.w <= 0) {
        throw std::runtime_error(
            "env_reader::read_env_nc: dataset has no rasters");
    }
    if (static_cast<int32_t>(out.rainfall.size()) != out.n_days * out.h * out.w) {
        throw std::runtime_error(
            "env_reader::read_env_nc: rainfall size mismatch");
    }
    return out;
}

}  // namespace env_reader
}  // namespace mal_abm_fast

namespace mal_abm_fast {
namespace env_reader {

namespace {

std::string iso_date(std::chrono::sys_days d) {
    const std::chrono::year_month_day ymd{d};
    char buf[16];
    std::snprintf(buf, sizeof buf, "%04d-%02u-%02u", static_cast<int>(ymd.year()),
                  static_cast<unsigned>(ymd.month()), static_cast<unsigned>(ymd.day()));
    return buf;
}

}  // namespace

EnvTime read_env_time(const std::string& path) {
    EnvTime out;
    int ncid = -1;
    if (nc_open(path.c_str(), NC_NOWRITE, &ncid) != NC_NOERR) return out;
    int varid = -1;
    if (nc_inq_varid(ncid, "time", &varid) != NC_NOERR) {
        nc_close(ncid);
        return out;
    }
    int ndims = 0, dimids[1] = {-1};
    size_t len = 0;
    nc_inq_var(ncid, varid, nullptr, nullptr, &ndims, dimids, nullptr);
    if (ndims != 1 || nc_inq_dimlen(ncid, dimids[0], &len) != NC_NOERR) {
        nc_close(ncid);
        return out;
    }
    size_t units_len = 0;
    std::string units;
    if (nc_inq_attlen(ncid, varid, "units", &units_len) == NC_NOERR) {
        units.resize(units_len);
        nc_get_att_text(ncid, varid, "units", units.data());
    }
    nc_close(ncid);
    const std::string prefix = "days since ";
    int y = 0;
    unsigned m = 0, d = 0;
    if (units.rfind(prefix, 0) != 0
        || std::sscanf(units.c_str() + prefix.size(), "%d-%u-%u", &y, &m, &d) != 3) {
        return out;   // not decodable: no band selection by date
    }
    if (len == 0) return out;
    std::vector<double> t(len);
    ncid = -1;
    if (nc_open(path.c_str(), NC_NOWRITE, &ncid) != NC_NOERR) return out;
    nc_get_var_double(ncid, varid, t.data());
    nc_close(ncid);
    for (size_t k = 1; k < len; ++k) {
        if (std::llround(t[k] - t[0]) != static_cast<long long>(k)) {
            throw std::runtime_error("env_reader::read_env_time: the time axis of " + path
                                     + " is not daily (band " + std::to_string(k) + ")");
        }
    }
    const std::chrono::sys_days ref =
        std::chrono::sys_days{std::chrono::year{y} / std::chrono::month{m} / std::chrono::day{d}};
    out.first_date = ref + std::chrono::days{static_cast<long long>(std::llround(t[0]))};
    out.n_days = static_cast<int32_t>(len);
    out.has_time = true;
    return out;
}

int32_t start_band_offset(const EnvTime& t, std::chrono::sys_days start, int32_t horizon_days,
                          const std::string& path) {
    static bool warned = false;
    if (!t.has_time) {
        if (!warned) {
            warned = true;
            std::cerr << "abm: " << path << " has no decodable time axis (days since <date>): "
                      << "the start date selects no climate band, band 0 is used as before\n";
        }
        return 0;
    }
    const int32_t offset = static_cast<int32_t>((start - t.first_date).count());
    const int32_t need = horizon_days > 0 ? horizon_days : 1;
    if (offset < 0 || offset + need > t.n_days) {
        const std::chrono::sys_days last = t.first_date + std::chrono::days{t.n_days - 1};
        throw std::runtime_error(
            "start date " + iso_date(start) + " with " + std::to_string(need)
            + " day(s) of run needs env bands " + std::to_string(offset) + ".."
            + std::to_string(offset + need - 1) + ", but " + path + " covers "
            + iso_date(t.first_date) + " to " + iso_date(last) + " ("
            + std::to_string(t.n_days) + " days); choose a start month inside that span or "
            + "regenerate the env");
    }
    return offset;
}

}  // namespace env_reader
}  // namespace mal_abm_fast
