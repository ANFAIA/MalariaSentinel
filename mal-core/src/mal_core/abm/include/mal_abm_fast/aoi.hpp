// SPDX-License-Identifier: MIT
// aoi.hpp — AOI helpers (inline).
//
// The AOI struct is declared in wire.hpp; the cells_per_side() method is
// defined inline in wire.hpp (right after the struct). This header is the
// home for *additional* AOI helpers (e.g. cells_per_side_h) that need
// <cmath> but are not methods on the struct.
//
// Formula (EPSG:4326, M1.5 thin slice):
//   centroid_lat_rad  = ((north + south) / 2) * pi / 180
//   width_m           = (east - west) * kMetresPerDegLat() * cos(centroid_lat_rad)
//   cells_per_side    = round(width_m / resolution_m)         (W)
//
// Height is computed the same way without the cos factor:
//   height_m          = (north - south) * kMetresPerDegLat()
//   H                 = round(height_m / resolution_m)
//
// kMetresPerDegLat() is pi * geodesy.earth_radius_m / 180, read live from
// model_constants.yaml (wire.hpp).
//
// Both directions are clamped to a minimum of 1 cell so the resulting
// grid is always at least 1x1.
#pragma once

#include <cmath>

#include "wire.hpp"

namespace mal_abm_fast {

// Number of cells along the north-south axis (H). Symmetric to
// AOI::cells_per_side() (which is the W dimension) but without the
// cos(lat) factor. Not a method on AOI per the wire.hpp spec, but exposed
// here as a free function for the coordinator / output writer to derive H.
// Uses the kMetresPerDegLat() constant from wire.hpp. Uses std::ceil to
// match the Python AOI.cells_per_side (mal_commonlib.aoi).
inline int32_t cells_per_side_h(const AOI& aoi) noexcept {
    const double height_m = (aoi.north - aoi.south) * kMetresPerDegLat();
    const double cells_d  = height_m / static_cast<double>(aoi.resolution_m);
    int32_t cells = static_cast<int32_t>(std::ceil(cells_d));
    if (cells < 1) cells = 1;
    return cells;
}

// ---- Local metric frame (plan §1) ------------------------------------------
// Metres from the SOUTH-WEST corner of the AOI: x grows east, y grows north.
// Row 0 is the northernmost row, so cell (row, col) spans
//   x in [col*res, (col+1)*res), y in [(H-1-row)*res, (H-row)*res).
// Degrees use geodesy.metres_per_deg_lat (kMetresPerDegLat()) with the
// cos(lat) factor on longitude -- the same convention as the AOI width.

struct XY { double x = 0.0; double y = 0.0; };
struct LonLat { double lon = 0.0; double lat = 0.0; };

inline LonLat xy_to_lonlat(const AOI& aoi, double x, double y) noexcept {
    const double mpd = kMetresPerDegLat();
    const double lat = aoi.south + y / mpd;
    const double c = std::cos(lat * 3.14159265358979323846 / 180.0);
    return {aoi.west + x / (mpd * (c > 1e-6 ? c : 1e-6)), lat};
}

inline XY lonlat_to_xy(const AOI& aoi, double lon, double lat) noexcept {
    const double mpd = kMetresPerDegLat();
    const double c = std::cos(lat * 3.14159265358979323846 / 180.0);
    return {(lon - aoi.west) * mpd * (c > 1e-6 ? c : 1e-6),
            (lat - aoi.south) * mpd};
}

/// Grid cell of a metric position, clamped into the grid. The ONE definition of the cell of a
/// position (plan abm-state-api §2): origin at the SW corner, x east, y north; the north and
/// west borders belong to the cell, the south and east ones do not. Every other conversion
/// (pools, the state API, the density grid) calls this one.
// The grid of any caller: `H` rows and `W` columns of `res` metres. The AOI overload below passes the AOI's own
// dimensions; a caller that works on the grid of an environment (the pools of the engine) passes that grid. The
// formula is this one in both cases: a point on the north or west border belongs to the cell, and the result is
// clamped into the grid.
inline void xy_to_cell(double res, int32_t H, int32_t W, double x, double y,
                       int32_t& row, int32_t& col) noexcept {
    int32_t c = static_cast<int32_t>(std::floor(x / res));
    int32_t r = H - 1 - (static_cast<int32_t>(std::ceil(y / res)) - 1);   // north border in the cell
    col = c < 0 ? 0 : (c >= W ? W - 1 : c);
    row = r < 0 ? 0 : (r >= H ? H - 1 : r);
}

inline void xy_to_cell(const AOI& aoi, double x, double y,
                       int32_t& row, int32_t& col) noexcept {
    xy_to_cell(static_cast<double>(aoi.resolution_m), cells_per_side_h(aoi), aoi.cells_per_side(), x, y, row, col);
}

// The same, into the 16-bit cell indices of the mosquito state.
inline void xy_to_cell(const AOI& aoi, double x, double y,
                       int16_t& row, int16_t& col) noexcept {
    int32_t r = 0, c = 0;
    xy_to_cell(aoi, x, y, r, c);
    row = static_cast<int16_t>(r);
    col = static_cast<int16_t>(c);
}

}  // namespace mal_abm_fast
