// SPDX-License-Identifier: MIT
// output_contract.cpp — one-band state COG writer + sidecar JSON writer.
//
// `write_state_cog` produces a tiled, deflate-compressed, 128x128
// block GeoTIFF with one float32 band: band 1 = adult_cell_count (all
// adults counted at their current position). Contract 5.0: raw per-cell
// counts, no capacity normalization. The nodata sentinel is `NODATA_SENTINEL()`.
// The COG profile is fixed by the writer below (tiled, deflate,
// 128x128 blocks, band descriptions = the state band names).
//
// `write_state_sidecar` writes a JSON sidecar next to the .tif, with
// fifteen keys. The keys are emitted in the
// fixed order of the writer below so the byte-equal test is stable
// across engines.
#include "output_contract.hpp"

#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include <gdal.h>
#include <gdal_priv.h>
#include <ogr_spatialref.h>
#include <ogr_srs_api.h>
#include <cpl_conv.h>
#include <cpl_string.h>

#include "wire.hpp"

namespace mal_abm_fast {

namespace {

// Replace ".tif" with ".json" in `tif_path` (case-insensitive on the
// last 4 characters). If the path does not end in ".tif", append
// ".json". The F1.e parity test reads this sidecar after the COG.
std::string sidecar_path_for(const std::string& tif_path) {
    constexpr const char* kTifExt = ".tif";
    constexpr std::size_t kExtLen = 4;
    if (tif_path.size() >= kExtLen) {
        const std::string tail = tif_path.substr(tif_path.size() - kExtLen);
        // Case-insensitive compare against ".tif".
        bool match = true;
        for (std::size_t i = 0; i < kExtLen; ++i) {
            char a = tail[i];
            char b = kTifExt[i];
            if (a >= 'A' && a <= 'Z') a = static_cast<char>(a - 'A' + 'a');
            if (b >= 'A' && b <= 'Z') b = static_cast<char>(b - 'A' + 'a');
            if (a != b) { match = false; break; }
        }
        if (match) {
            return tif_path.substr(0, tif_path.size() - kExtLen) + ".json";
        }
    }
    return tif_path + ".json";
}

}  // namespace

std::string state_sidecar_path(const std::string& tif_path) {
    return sidecar_path_for(tif_path);
}

namespace {

// Mirrors engine.cpp / run_cli.cpp: a lowercase `.tif` is replaced, otherwise
// the suffix is appended to the full path.
std::string append_diagnostic_suffix(const std::string& path,
                                     const std::string& suffix) {
    const std::string tif_ext = ".tif";
    if (path.size() > tif_ext.size() &&
        path.compare(path.size() - tif_ext.size(), tif_ext.size(),
                     tif_ext) == 0) {
        return path.substr(0, path.size() - tif_ext.size()) + suffix;
    }
    return path + suffix;
}

}  // namespace

std::vector<std::string> state_reserved_sidecars(const std::string& tif_path) {
    return {
        state_sidecar_path(tif_path),
        append_diagnostic_suffix(tif_path, "_aquatic.json"),
        append_diagnostic_suffix(tif_path, "_foci.json"),
    };
}

void write_state_cog(const std::string& path,
                     const DensityGrid& grid,
                     const StateCogMetadata& meta) {
    if (grid.h <= 0 || grid.w <= 0) {
        throw std::runtime_error(
            "write_state_cog: zero-sized grid");
    }
    if (static_cast<int64_t>(grid.data.size()) !=
        static_cast<int64_t>(grid.h) * static_cast<int64_t>(grid.w)) {
        throw std::runtime_error(
            "write_state_cog: grid.data size does not match h*w");
    }
    for (size_t i = 0; i < grid.data.size(); ++i) {
        if (std::isnan(grid.data[i])) {
            throw std::runtime_error(
                "write_state_cog: NaN detected in the adult grid at index " +
                std::to_string(i));
        }
    }

    const int h = static_cast<int>(grid.h);
    const int w = static_cast<int>(grid.w);

    GDALDriver* drv = GetGDALDriverManager()->GetDriverByName("GTiff");
    if (drv == nullptr) {
        throw std::runtime_error(
            "write_state_cog: GTiff driver not registered");
    }

    char** opts = nullptr;
    opts = CSLSetNameValue(opts, "TILED", "YES");
    opts = CSLSetNameValue(opts, "BLOCKXSIZE", "128");
    opts = CSLSetNameValue(opts, "BLOCKYSIZE", "128");
    opts = CSLSetNameValue(opts, "COMPRESS", "DEFLATE");
    opts = CSLSetNameValue(opts, "COPY_SRC_OVERVIEWS", "YES");

    GDALDataset* ds = drv->Create(path.c_str(), w, h, 1, GDT_Float32, opts);
    CSLDestroy(opts);
    if (ds == nullptr) {
        throw std::runtime_error(
            "write_state_cog: cannot create COG at " + path);
    }

    // Affine transform (6 doubles).
    std::array<double, 6> transform = meta.transform;
    if (ds->SetGeoTransform(transform.data()) != CE_None) {
        GDALClose(ds);
        throw std::runtime_error(
            "write_state_cog: SetGeoTransform failed");
    }

    // CRS (e.g. "EPSG:4326"). The OGRSpatialReference ctor parses
    // the user input string; SetFromUserInput handles EPSG codes,
    // WKT, and proj4.
    if (!meta.crs.empty()) {
        OGRSpatialReference srs;
        if (srs.SetFromUserInput(meta.crs.c_str()) != OGRERR_NONE) {
            GDALClose(ds);
            throw std::runtime_error(
                "write_state_cog: cannot parse CRS '" + meta.crs + "'");
        }
        // The dataset copies the SRS internally.
        OGRErr err = ds->SetSpatialRef(&srs);
        if (err != OGRERR_NONE) {
            GDALClose(ds);
            throw std::runtime_error(
                "write_state_cog: SetSpatialRef failed");
        }
    }

    GDALRasterBand* band = ds->GetRasterBand(1);
    if (band == nullptr) {
        GDALClose(ds);
        throw std::runtime_error(
            "write_state_cog: cannot get band 1");
    }
    band->SetDescription(STATE_BAND_NAMES[STATE_BAND_ADULT_CELL_COUNT - 1]);
    band->SetNoDataValue(static_cast<double>(NODATA_SENTINEL()));
    CPLErr err = band->RasterIO(
        GF_Write, 0, 0, w, h,
        const_cast<float*>(grid.data.data()), w, h,
        GDT_Float32, 0, 0);
    if (err != CE_None) {
        GDALClose(ds);
        throw std::runtime_error(
            "write_state_cog: band 1 RasterIO failed");
    }

    GDALClose(ds);
}

void write_state_sidecar(const std::string& tif_path,
                         const StateCogMetadata& meta) {
    nlohmann::json j;
    // The key order here is the output contract (the parity test relies
    // on a stable ordering for the JSON object).
    //
    // F1.c: `n_rollouts` and `rollout_index` are inserted between
    // `seed` and `generator_version` (after the F1.b keys, before
    // the F1.d keys). The v1.1 contract adds these two fields.
    j["crs"]               = meta.crs;
    j["transform"]         = nlohmann::json::array();
    for (int i = 0; i < 6; ++i) {
        j["transform"].push_back(static_cast<double>(meta.transform[i]));
    }
    j["aoi_slug"]          = meta.aoi_slug;
    j["scale"]             = meta.scale;
    j["year"]              = meta.year;
    j["month"]             = meta.month;
    j["seed"]              = meta.seed;
    j["n_rollouts"]        = meta.n_rollouts;
    j["rollout_index"]     = meta.rollout_index;
    j["generator_version"] = meta.generator_version;
    j["abm_params_hash"]   = meta.abm_params_hash;
    j["contract_version"]  = meta.contract_version;
    j["band_names"]        = nlohmann::json::array();
    for (size_t i = 0; i < meta.band_names.size(); ++i) {
        j["band_names"].push_back(meta.band_names[i]);
    }
    j["nodata"]            = static_cast<double>(meta.nodata);
    j["shape"]             = nlohmann::json::array();
    j["shape"].push_back(static_cast<int>(meta.band_names.size()));
    j["shape"].push_back(meta.h);
    j["shape"].push_back(meta.w);
    // Contract 4.0: the `k_max` key removed — bands carry raw counts.

    const std::string sidecar_path = sidecar_path_for(tif_path);
    std::ofstream f(sidecar_path, std::ios::out | std::ios::trunc);
    if (!f.is_open()) {
        throw std::runtime_error(
            "write_state_sidecar: cannot open " + sidecar_path);
    }
    f << j.dump(2) << "\n";
    if (!f.good()) {
        throw std::runtime_error(
            "write_state_sidecar: write failed for " + sidecar_path);
    }
}

}  // namespace mal_abm_fast
