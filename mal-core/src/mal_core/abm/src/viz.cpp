// SPDX-License-Identifier: MIT
// viz.cpp — software rasterizer + GIF writer for the native ABM animation
// (plan 04-viz-gif-nativo-cpp §2). No external plotting library: every pixel
// is composed into an RGBA canvas and encoded with the vendored gif-h.
//
// Layout (one frame per simulated day):
//   * the whole study area, as large as the canvas allows, north up;
//   * pools: individual markers when there are few (<= kPoolFewCount), else
//     one block per kBlockPx x kBlockPx screen block (wet share, immatures);
//   * adults: a density layer per block (adults per km2, fixed log scale),
//     plus individual markers only while there are few adults;
//   * a right column with the day's numbers, the population curves, the
//     weather and the legend. Nothing is drawn over the map except the scale
//     bar and the north arrow.
// Every drawing pass is linear in the adults, the pools and the map blocks.
// The renderer reads the engine state and never draws from a model RNG.
#include "mal_abm_fast/viz.hpp"
#include "mal_abm_fast/viz_common.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstddef>
#include <cstring>
#include <filesystem>
#include <limits>
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include "mal_abm_fast/aoi.hpp"
#include "mal_abm_fast/climate.hpp"
#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/coordinator.hpp"
#include "mal_abm_fast/engine.hpp"
#include "mal_abm_fast/habitat_availability.hpp"
#include "mal_abm_fast/mosquito_state.hpp"
#include "mal_abm_fast/mosquito_submodel.hpp"
#include "mal_abm_fast/pool_runtime.hpp"
#include "mal_abm_fast/transmission.hpp"

namespace mal_abm_fast {
namespace {

// ---------------------------------------------------------------------------
// Palette
// ---------------------------------------------------------------------------

// Shared chrome and mosquito-state colours live in viz_common.hpp. Map-only
// colours are below. The basemap tones are kept apart from the pool and the
// adult colours so that a dot, a block and the sea never look alike.
constexpr Color kNeutralCell{54, 58, 66, 255};
constexpr Color kOpenSea{14, 30, 52, 255};        // navy: open sea
constexpr Color kCoastalWater{78, 128, 168, 255};  // steel blue: lagoons, estuaries
constexpr Color kLandBase{140, 132, 102, 255};     // tan: land
// Land-fraction threshold under which a cell is water; mirrors
// ingest.sea_water_floor (0.05) from model_constants.yaml.
constexpr float kSeaWaterFloor = 0.05f;
constexpr Color kWater{38, 92, 190, 255};          // persistent water tint

// Breeding pools. Dry is dark slate, wet is bright blue, and a pool with any
// immatures (eggs, larvae or pupae) is green. Green is not used by any adult.
constexpr Color kPoolDry{44, 48, 58, 255};
constexpr Color kPoolWet{40, 210, 235, 255};       // cyan: clear of the steel-blue coast
constexpr Color kPoolImm{110, 230, 90, 255};
constexpr Color kEdge{12, 12, 14, 255};            // dark outline for markers
constexpr Color kWhite{255, 255, 255, 255};
constexpr Color kMaleWhite{226, 220, 205, 255};
constexpr Color kGridLine{46, 49, 58, 255};
constexpr Color kRainBar{70, 130, 220, 190};
constexpr Color kTempLine{255, 120, 90, 255};
constexpr Color kRainText{120, 170, 240, 255};
constexpr Color kTempText{255, 140, 110, 255};

// Population series (eggs, larvae and pupae are the pool-bank stages).
constexpr Color kSerAdult{255, 214, 128, 255};
constexpr Color kSerEgg{255, 170, 40, 255};   // amber, distinct from the adult tone
constexpr Color kLarva{60, 200, 120, 255};
constexpr Color kPupa{230, 80, 180, 255};

// Adult density ramp: purple (sparse) -> pink -> near white (dense).
Color density_color(double t) {
    t = std::clamp(t, 0.0, 1.0);
    if (t < 0.5) return lerp(Color{110, 40, 160, 255}, Color{255, 90, 120, 255}, 2.0 * t);
    return lerp(Color{255, 90, 120, 255}, Color{255, 250, 200, 255}, 2.0 * t - 1.0);
}

// ---------------------------------------------------------------------------
// Sizing (visual only, not model constants)
// ---------------------------------------------------------------------------

constexpr int kHeaderH = 50;
constexpr int kMargin = 10;
constexpr int kBlockPx = 6;              // side of one aggregated screen block
constexpr size_t kPoolFewCount = 200;    // at or below: one marker per pool
constexpr int kPoolFewRMin = 4;          // few-pool markers, min radius px
constexpr int kPoolDotRMin = 1;          // many-pool markers (not used by blocks)
constexpr int kPoolDotRMax = 6;
constexpr double kPoolSqrtAreaPerPx = 8.0;
constexpr int64_t kAdultDotMax = 3000;   // at or below: one marker per adult
// Adult density scale: decades of adults per km2, fixed for every frame.
constexpr int kDensLoDec = 0;            // 1 adult per km2
constexpr int kDensHiDec = 4;            // 10 000 adults per km2
constexpr uint8_t kPoolFlagImm = 1;      // pool has immatures alive

// Map-view radius of a pool: grows with sqrt(area), clamped to [min, max] px.
int pool_map_radius(double area_m2) {
    const int r = static_cast<int>(std::lround(
        std::sqrt(std::max(0.0, area_m2)) / kPoolSqrtAreaPerPx));
    return std::clamp(r, kPoolDotRMin, kPoolDotRMax);
}

// Decade label for the population axis and the density scale: 1, 10, 100,
// 1k, 10k, 100k, 1M.
std::string fmt_decade(int d) {
    char b[24];
    const double v = dec_pow10(d);
    if (d < 3) {
        std::snprintf(b, sizeof(b), "%.0f", v);
    } else if (d < 6) {
        std::snprintf(b, sizeof(b), "%.0fk", v / 1.0e3);
    } else {
        std::snprintf(b, sizeof(b), "%.0fM", v / 1.0e6);
    }
    return std::string(b);
}

// Draws text at scale `k` (2 normally, 1 on the compact layout) when it fits
// in `avail` px, else at scale 1.
void put_fit(Canvas& cv, int x, int y, int avail, const std::string& s, Color c,
             int k = 2) {
    const int sc = (k >= 2 && text_w(s, 2) <= avail) ? 2 : 1;
    cv.text(x, y, s, c, sc);
}

// A filled square key with a dark rim (used by the legend and the bars).
void key_square(Canvas& cv, int x, int y, Color c) {
    cv.fill_rect(x, y, 12, 12, c);
    cv.stroke_rect(x, y, 12, 12, kEdge);
}

// A disc key with a dark rim.
void key_disc(Canvas& cv, int cx, int cy, Color c) {
    cv.disc(cx, cy, 6, c);
    cv.ring(cx, cy, 6, kEdge);
}

// ---------------------------------------------------------------------------
// Right-column panels
// ---------------------------------------------------------------------------

// Population curves, one point per day, log10 axis with a fixed run-long
// decade window. The series are named in a key row so that no letter codes
// are needed.
void draw_population(Canvas& cv, int x, int y, int w, int h,
                     const std::vector<DailyStats>& history,
                     int lo_dec, int hi_dec, int k) {
    draw_panel_frame(cv, x, y, w, h, "Mosquitoes per day (log scale)");
    // Key row: the series names in their colours.
    struct Key { const char* label; Color c; };
    const Key keys[4] = {{"adults", kSerAdult},
                         {"eggs", kSerEgg},
                         {"larvae", kLarva},
                         {"pupae", kPupa}};
    const int ks = (k >= 2) ? 2 : 1;
    const int gap = (ks == 2) ? 14 : 8;
    int kx = x + 8;
    const int ky = y + ((ks == 2) ? 26 : 18);
    for (const Key& key : keys) {
        cv.text(kx, ky, key.label, key.c, ks);
        kx += text_w(key.label, ks) + gap;
    }
    const int lab_h = 8 * ks;
    const int axis_w = text_w("100k", ks) + 10;
    const int px = x + 8;
    const int py = ky + lab_h + 8;
    const int pw = std::max(20, w - 16 - axis_w);
    const int ph = h - (py - y) - 8;
    if (pw <= 20 || ph <= 20 || history.empty()) return;

    const int n = static_cast<int>(history.size());
    // x mapping shared by every series and by the cursor. A single sample
    // sits on the right edge, drawn as a marker instead of a zero-length line.
    auto sx_at = [&](int i) {
        if (n <= 1) return px + pw - 1;
        return px + (pw - 1) * i / (n - 1);
    };
    const double vmin = dec_pow10(lo_dec);
    const double vmax = dec_pow10(hi_dec);

    // Decade gridlines. Every decade is labelled when the labels have room
    // (16 px glyphs); otherwise every second decade.
    const int decades = std::max(1, hi_dec - lo_dec);
    const int step = (ph / decades >= 22) ? 1 : 2;
    for (int d = lo_dec; d <= hi_dec; ++d) {
        const int yy = plot_y(dec_pow10(d), vmin, vmax, py, ph, true);
        cv.line(px, yy, px + pw - 1, yy, kGridLine);
        if ((d - lo_dec) % step != 0 && d != hi_dec) continue;
        const std::string lab = fmt_decade(d);
        const int lab_y = std::clamp(yy - 4 * ks, py, py + ph - 8 * ks);
        cv.text(x + w - 8 - text_w(lab, ks), lab_y, lab, kTextDim, ks);
    }

    auto draw_series = [&](auto field, Color c) {
        std::vector<double> vals(static_cast<size_t>(n));
        for (int i = 0; i < n; ++i)
            vals[static_cast<size_t>(i)] =
                static_cast<double>(history[static_cast<size_t>(i)].*field);
        // Faint raw daily values, then the 7-day trailing mean (solid).
        Color faint = c;
        faint.a = 70;
        for (int i = 1; i < n; ++i) {
            const int ya = plot_y(vals[static_cast<size_t>(i - 1)], vmin, vmax, py, ph, true);
            const int yb = plot_y(vals[static_cast<size_t>(i)], vmin, vmax, py, ph, true);
            cv.line(sx_at(i - 1), ya, sx_at(i), yb, faint);
        }
        int prev_y = 0;
        for (int i = 0; i < n; ++i) {
            double sum = 0.0;
            int cnt = 0;
            for (int k = std::max(0, i - 6); k <= i; ++k) {
                sum += vals[static_cast<size_t>(k)];
                ++cnt;
            }
            const double m = sum / static_cast<double>(std::max(1, cnt));
            const int xa = sx_at(i);
            const int ya = plot_y(m, vmin, vmax, py, ph, true);
            if (i > 0) {
                cv.line(sx_at(i - 1), prev_y, xa, ya, c);
            } else if (n == 1) {
                cv.disc(xa, ya, 3, c);
            } else {
                cv.blend(xa, ya, c);
            }
            prev_y = ya;
        }
    };

    draw_series(&DailyStats::n_adults, kSerAdult);
    draw_series(&DailyStats::n_eggs, kSerEgg);
    draw_series(&DailyStats::n_larvae, kLarva);
    draw_series(&DailyStats::n_pupae, kPupa);

    // Current-day cursor: always on the newest sample.
    const int xc = sx_at(n - 1);
    cv.line(xc, py, xc, py + ph, Color{235, 235, 240, 140});
}

// Rain (bars, mm per day) and temperature (line, C) over the last 90 days,
// on the land mean. `now_line` and `z_line` are printed under the plot.
void draw_weather(Canvas& cv, int x, int y, int w, int h,
                  const std::vector<float>& rain, const std::vector<float>& temp,
                  bool land, bool temp_ok,
                  const std::string& now_line, const std::string& z_line, int k) {
    const char* qual = land ? "land" : "whole area";
    const std::string title = std::string("Weather, last 90 days (") + qual + ")";
    draw_panel_frame(cv, x, y, w, h, title);

    const int ks = (k >= 2) ? 2 : 1;
    const int row_h = (ks == 2) ? 18 : 10;
    const int bottom_rows = 2;
    const int px = x + 8;
    const int py = y + ((ks == 2) ? 26 : 18);
    const int pw = w - 16;
    const int ph = h - (py - y) - bottom_rows * row_h - 10;

    const int kWindow = 90;
    const int total = static_cast<int>(rain.size());
    const int first = std::max(0, total - kWindow);
    const int n = total - first;
    if (pw <= 20 || ph <= 20 || n <= 0) {
        cv.text(px, py, "no weather yet", kTextDim, 2);
    } else {
        double rmax = 1.0;
        for (int i = first; i < total; ++i) {
            const float v = rain[static_cast<size_t>(i)];
            if (std::isfinite(v)) rmax = std::max(rmax, static_cast<double>(v));
        }
        rmax *= 1.15;

        const int bar_w = std::max(1, pw / std::max(1, n));
        for (int i = 0; i < n; ++i) {
            const float v = rain[static_cast<size_t>(first + i)];
            if (!std::isfinite(v)) continue;
            const double t = std::clamp(static_cast<double>(v) / rmax, 0.0, 1.0);
            const int bh = static_cast<int>(std::lround(t * (ph - 2)));
            if (bh <= 0) continue;
            cv.fill_rect(px + i * pw / std::max(1, n), py + ph - bh, bar_w, bh, kRainBar);
        }

        // Temperature on its own scale, same window. Nothing is drawn when
        // the temperature buffer is unusable (never a fake axis).
        const int tn = (temp_ok && !temp.empty())
            ? std::min(n, static_cast<int>(temp.size()) - first)
            : 0;
        double tmin = std::numeric_limits<double>::max();
        double tmax = std::numeric_limits<double>::lowest();
        int t_valid = 0;
        for (int i = 0; i < tn; ++i) {
            const float v = temp[static_cast<size_t>(first + i)];
            if (!std::isfinite(v)) continue;
            tmin = std::min(tmin, static_cast<double>(v));
            tmax = std::max(tmax, static_cast<double>(v));
            ++t_valid;
        }
        if (tmax <= tmin) {
            tmin -= 1.0;
            tmax += 1.0;
        }
        if (t_valid > 0) {
            for (int i = 1; i < tn; ++i) {
                const float a = temp[static_cast<size_t>(first + i - 1)];
                const float b = temp[static_cast<size_t>(first + i)];
                if (!std::isfinite(a) || !std::isfinite(b)) continue;
                const int xa = px + (pw - 1) * (i - 1) / std::max(1, tn - 1);
                const int xb = px + (pw - 1) * i / std::max(1, tn - 1);
                const int ya = plot_y(static_cast<double>(a), tmin, tmax, py, ph, false);
                const int yb = plot_y(static_cast<double>(b), tmin, tmax, py, ph, false);
                cv.line(xa, ya, xb, yb, kTempLine);
            }
        }

        char buf[48];
        std::snprintf(buf, sizeof(buf), "rain max %.0f mm", rmax / 1.15);
        cv.text(px + 2, py + 2, buf, kRainText, 1);
        if (t_valid > 0) {
            std::snprintf(buf, sizeof(buf), "temp max %.0f C", tmax);
        } else {
            std::snprintf(buf, sizeof(buf), "temp n/a");
        }
        cv.text(x + w - 8 - text_w(buf, 1), py + 2, buf, kTempText, 1);
    }

    const int ly = y + h - 8 - bottom_rows * row_h;
    put_fit(cv, x + 8, ly, w - 16, now_line, kText, ks);
    put_fit(cv, x + 8, ly + row_h, w - 16, z_line, kText, ks);
}

// Compact legend (short canvases): three text lines under the map, scale 1.
void draw_footer_legend(Canvas& cv, int x, int y, int w, bool have_land_frac) {
    cv.fill_rect(x, y, w, 36, kPanel);
    cv.line(x, y, x + w - 1, y, kPanelBorder);
    cv.text(x + 6, y + 3,
            "orange host-seeking female, purple blood-fed, pink egg-laying, ring = male",
            kText, 1);
    cv.text(x + 6, y + 14,
            "red ring = infectious, shading = adults per km2 (log, purple 1 to white 10k)",
            kText, 1);
    cv.text(x + 6, y + 25,
            have_land_frac
                ? "cyan = wet pool, dark = dry, green = immatures; navy sea, steel coast, tan land"
                : "cyan = wet pool, dark = dry, green = immatures",
            kText, 1);
}

// Legend for the right column: every colour, shape and shading the frame uses.
// Height of the legend panel for the given mode (the layout reserves it).
int legend_height(bool pool_mode) {
    // title 26 | 5 adult rows | density caption 17 + strip 14 + labels 12 |
    // pool rows 2 x 17 (pool mode only) | basemap row 17 | padding 8
    return 26 + 5 * 17 + 17 + 14 + 12 + (pool_mode ? 2 * 17 : 0) + 17 + 8;
}

// Legend for the right column: every colour, shape and shading the frame uses.
void draw_legend(Canvas& cv, int x, int y, int w, int h, bool have_land_frac,
                 bool pool_mode, const std::vector<std::string>& dens_labels) {
    draw_panel_frame(cv, x, y, w, h, "Legend");
    cv.text(x + 116, y + 12, "immatures = eggs, larvae, pupae", kTextDim, 1);
    int cy = y + 26;
    const int tx = x + 30;
    const int avail = w - (tx - x) - 8;

    // Adults. Dots appear only while there are few adults; the density
    // shading below always applies.
    key_disc(cv, x + 14, cy + 8, kHostSeek);
    put_fit(cv, tx, cy, avail, "host-seeking female", kText);
    cy += 17;
    key_disc(cv, x + 14, cy + 8, kBloodFed);
    put_fit(cv, tx, cy, avail, "blood-fed female", kText);
    cy += 17;
    key_disc(cv, x + 14, cy + 8, kGravid);
    put_fit(cv, tx, cy, avail, "egg-laying female (gravid)", kText);
    cy += 17;
    cv.ring(x + 14, cy + 8, 6, kMaleWhite);
    cv.ring(x + 14, cy + 8, 5, kMaleWhite);
    put_fit(cv, tx, cy, avail, "male", kText);
    cy += 17;
    cv.ring(x + 14, cy + 8, 7, kInfectious);
    put_fit(cv, tx, cy, avail, "red ring = infectious", kText);
    cy += 17;

    // Density shading: caption, gradient strip, decade labels under it.
    put_fit(cv, x + 8, cy, w - 16, "adults per km2 (log scale)", kText);
    cy += 17;
    const int strip_x = x + 8;
    const int strip_w = std::min(300, w - 16);
    for (int i = 0; i < strip_w; ++i) {
        const double t = static_cast<double>(i) / static_cast<double>(std::max(1, strip_w - 1));
        cv.fill_rect(strip_x + i, cy + 1, 1, 12, density_color(t));
    }
    cv.stroke_rect(strip_x, cy + 1, strip_w, 12, kText);
    cy += 14;
    for (size_t i = 0; i < dens_labels.size(); ++i) {
        const double t = static_cast<double>(i) /
                         static_cast<double>(std::max<size_t>(1, dens_labels.size() - 1));
        const int lx = strip_x + static_cast<int>(std::lround(t * (strip_w - 1)));
        const int tw = text_w(dens_labels[i], 1);
        const int bx = std::clamp(lx - tw / 2, strip_x, strip_x + strip_w - tw);
        cv.text(bx, cy, dens_labels[i], kTextDim, 1);
    }
    cy += 12;

    if (pool_mode) {
        key_square(cv, x + 8, cy + 2, kPoolWet);
        cv.text(x + 26, cy, "wet pool", kText, 2);
        key_square(cv, x + 8 + 170, cy + 2, kPoolDry);
        cv.text(x + 26 + 170, cy, "dry pool", kText, 2);
        cy += 17;
        key_square(cv, x + 8, cy + 2, kPoolImm);
        put_fit(cv, x + 26, cy, w - 34, "pool with immatures", kText);
        cy += 17;
    }

    if (!have_land_frac) {
        put_fit(cv, x + 8, cy, w - 16, "base map: legacy (no land_frac)", kTextDim);
    } else {
        key_square(cv, x + 8, cy + 2, kOpenSea);
        cv.text(x + 26, cy, "sea", kText, 2);
        key_square(cv, x + 8 + 100, cy + 2, kCoastalWater);
        cv.text(x + 26 + 100, cy, "coast", kText, 2);
        key_square(cv, x + 8 + 230, cy + 2, kLandBase);
        cv.text(x + 26 + 230, cy, "land", kText, 2);
    }
}

// ---------------------------------------------------------------------------
// Impl
// ---------------------------------------------------------------------------

}  // namespace

struct GifViz::Impl {
    explicit Impl(const GifVizConfig& c) : cfg(c) {
        width = std::clamp(cfg.width, 640, 2048);
        height = static_cast<int>(std::lround(0.60 * static_cast<double>(width)));
        if (cfg.path.empty()) {
            fail("empty --gif path");
            return;
        }
        try {
            const std::filesystem::path p(cfg.path);
            if (p.has_parent_path()) {
                std::error_code ec;
                std::filesystem::create_directories(p.parent_path(), ec);
                if (ec) {
                    fail("cannot create output directory: " + ec.message());
                    return;
                }
            }
            canvas = std::make_unique<Canvas>(width, height);
        } catch (const std::exception& e) {
            fail(std::string("allocation failed: ") + e.what());
            return;
        }
        if (!canvas || !canvas->valid()) {
            fail("invalid canvas size");
            return;
        }
        if (!sink.open(cfg.path, width, height, frame_delay())) {
            fail("cannot open GIF for writing: " + cfg.path);
            return;
        }
        ok = true;
    }

    ~Impl() { finish(); }

    uint32_t frame_delay() const {
        const int fps = std::max(1, cfg.fps);
        const int cs = static_cast<int>(std::lround(100.0 / static_cast<double>(fps)));
        return static_cast<uint32_t>(std::max(1, cs));
    }

    void fail(const std::string& msg) {
        ok = false;
        if (!logged) {
            logged = true;
            std::fprintf(stderr, "abm_gif: %s\n", msg.c_str());
        }
        sink.close();
    }

    void finish() {
        sink.close();
    }

    // --- helpers ---------------------------------------------------------

    // Pluvial presence per cell, from the SAME config mapping the
    // coordinator uses: `habitat_types.dynamics` is pre-transformed into
    // `persistent_zone[ZoneId]`; every type there that is NOT persistent is
    // pluvial. A cell is pluvial when any pluvial type has H[i,g] > 0.
    // (Plan 04 §2.3 explicitly allows this config-level choice.)
    void ensure_pluvial_mask(const ClimateEngine& climate) {
        const int h = climate.h();
        const int w = climate.w();
        if (h <= 0 || w <= 0) return;
        if (mask_h == h && mask_w == w &&
            pluvial_mask.size() == static_cast<size_t>(h) * static_cast<size_t>(w))
            return;
        mask_h = h;
        mask_w = w;
        pluvial_mask.assign(static_cast<size_t>(h) * static_cast<size_t>(w), 0);
        const auto& persistent = load_config().habitat_types.persistent_zone;
        for (int r = 0; r < h; ++r) {
            for (int c = 0; c < w; ++c) {
                const HabitatFeatures f = climate.habitat_features_at(r, c);
                const std::array<float, kNumZoneId> hh = habitat_potential(f);
                bool pluvial = false;
                for (size_t g = 0; g < kNumZoneId; ++g) {
                    if (persistent[g]) continue;
                    if (hh[g] > 0.0f) {
                        pluvial = true;
                        break;
                    }
                }
                pluvial_mask[static_cast<size_t>(r) * static_cast<size_t>(w) +
                             static_cast<size_t>(c)] = pluvial ? 1u : 0u;
            }
        }
    }

    void draw(const Engine& engine, const std::vector<DailyStats>& history,
              int day_index, int total_days);

    // --- breeding-pool layer (the pool route) -----------------------------
    struct PoolCounts {
        int64_t pools = 0;
        int64_t wet = 0;
        int64_t with_imm = 0;
    };
    void ensure_pool_index(const IPoolWorld& world, double wm, double hm,
                           int mw, int mh);
    void collect_pool_immatures(const PoolRuntime& pools);
    void draw_pool_layer(Canvas& cv, const PoolRuntime& pools, int mx, int my,
                         int mw, int mh);

    // Screen-block grid over the map (kBlockPx per side), fixed per run.
    int blk_w = 0;
    int blk_h = 0;
    int blk_map_w = 0;   // map size the grid was built for
    int blk_map_h = 0;

    std::vector<uint8_t> pool_flags;     // kPoolFlagImm (touched ids only)
    std::vector<uint32_t> pool_touched;  // pools with immatures in this frame
    std::vector<int32_t> pool_pix;       // map pixel index of each pool (once)
    std::vector<uint32_t> pool_blk;      // screen block of each pool (once)
    std::vector<uint32_t> blk_pools;     // per frame: pools per block
    std::vector<uint32_t> blk_wet;       // per frame: wet pools per block
    std::vector<uint32_t> blk_imm;       // per frame: pools with immatures per block
    std::vector<uint32_t> blk_adults;    // per frame: adults per block
    int pool_map_w = 0;
    int pool_map_h = 0;
    PoolCounts pool_counts;

    // --- state -----------------------------------------------------------
    GifVizConfig cfg;
    bool ok = false;
    bool logged = false;
    int width = 0;
    int height = 0;
    int frames = 0;
    GifSink sink;
    std::unique_ptr<Canvas> canvas;

    // Daily land means over the run (the weather panel shows the last 90).
    std::vector<float> rain_hist;
    std::vector<float> temp_hist;

    // Population-panel decade window, tracked over the whole run so the axis
    // never shrinks between frames and no sample is clipped.
    //   hi = max(1, ceil(log10(max of the four series AND their 7-day means)))
    //   lo = min(0, floor(log10(min positive sample)))
    //   span >= 2 decades
    int pop_lo_dec = 0;
    int pop_hi_dec = 2;

    std::vector<uint8_t> pluvial_mask;
    int mask_h = 0;
    int mask_w = 0;

    // Land/habitat mask for the forcer means (D13). The env NC writes 0.0
    // into `air_temp_c` over the ocean (`ingest/daily_nc.py:251`), so a
    // full-grid mean is meaningless in a coastal AOI: accra reads 5.48 C on
    // a grid that is 80.3 % ocean while its habitats sit at 27.74 C.
    // Rule, in order:
    //   1. static habitat signal present (jrc + built + wetland +
    //      open_plus_water + crop > 0), minus the ingest's ocean fill;
    //   2. the full grid, labelled "grid".
    // The ocean filter in step 1 is necessary because every static plane also
    // covers the sea (lc_open_plus_water == 1.0 over all 2203 ocean cells in
    // accra), so the plane sum alone selects 2745/2745 cells and reproduces
    // the very artefact this mask exists to remove. The filter only engages
    // when the exact-0.0 block is >= 1 % of the grid, so a small AOI that
    // genuinely sits at 0 C keeps its cells.
    std::vector<uint8_t> plane_mask;  // static planes (computed once)
    std::vector<uint8_t> land_mask;   // plane mask minus ocean fill (per day)
    std::vector<uint8_t> full_mask;
    int stat_mask_h = 0;
    int stat_mask_w = 0;
    bool stat_mask_done = false;
    // 1 = static habitat planes (land), 3 = full grid.
    int mask_kind = 0;
    bool temp_unusable = false;

    // Cells counted by the mask rule; below this the mask is degenerate.
    int mask_min_cells(int h, int w) const {
        const int cells = h * w;
        return std::max(1, cells / 100);  // 1 % of the grid
    }

    // Layer 1: static habitat signal from the env NC static planes.
    int build_static_mask(const ClimateEngine& climate, int h, int w) {
        const size_t n = static_cast<size_t>(h) * static_cast<size_t>(w);
        plane_mask.assign(n, 0);
        const auto& jrc = climate.jrc_persistent();
        const auto& built = climate.lc_built();
        const auto& wet = climate.lc_wetland();
        const auto& open = climate.lc_open_plus_water();
        const auto& crop = climate.lc_crop();
        const auto usable = [n](const std::vector<float>& v) {
            return v.size() == n;
        };
        const bool any_plane = usable(jrc) || usable(built) || usable(wet) ||
                               usable(open) || usable(crop);
        if (!any_plane) return 0;
        int count = 0;
        for (size_t i = 0; i < n; ++i) {
            float sum = 0.0f;
            if (usable(jrc)) sum += jrc[i];
            if (usable(built)) sum += built[i];
            if (usable(wet)) sum += wet[i];
            if (usable(open)) sum += open[i];
            if (usable(crop)) sum += crop[i];
            if (sum > 0.0f) {
                plane_mask[i] = 1u;
                ++count;
            }
        }
        return count;
    }

    // Resolve the mask for this frame; sets `mask_kind` and returns a
    // pointer to the chosen bitmask (never null).
    const std::vector<uint8_t>* resolve_mask(const ClimateEngine& climate,
                                             int h, int w) {
        const size_t n = static_cast<size_t>(h) * static_cast<size_t>(w);
        if (n == 0) return nullptr;
        const int need = mask_min_cells(h, w);
        if (stat_mask_h != h || stat_mask_w != w || !stat_mask_done) {
            build_static_mask(climate, h, w);
            stat_mask_h = h;
            stat_mask_w = w;
            stat_mask_done = true;
        }
        // Apply the ocean-fill filter to the static mask. `temp_d()` holds
        // the ingest's 0.0 over the sea; use it only when the zero block is
        // large enough to be that fill and not a genuine 0 C AOI.
        land_mask = plane_mask;
        const auto& temp_arr = climate.temp_d();
        if (temp_arr.size() == n) {
            size_t zeros = 0;
            for (size_t i = 0; i < n; ++i) {
                if (temp_arr[i] == 0.0f) ++zeros;
            }
            if (zeros >= static_cast<size_t>(need)) {
                for (size_t i = 0; i < n; ++i) {
                    if (temp_arr[i] == 0.0f) land_mask[i] = 0u;
                }
            }
        }
        size_t land_cells = 0;
        for (size_t i = 0; i < n; ++i) land_cells += land_mask[i] ? 1u : 0u;
        if (land_cells >= static_cast<size_t>(need)) {
            mask_kind = 1;
            return &land_mask;
        }
        if (full_mask.size() != n) full_mask.assign(n, 1u);
        mask_kind = 3;
        return &full_mask;
    }

    bool land_mask_used() const { return mask_kind == 1; }
};

void GifViz::Impl::draw(const Engine& engine,
                        const std::vector<DailyStats>& history,
                        int day_index, int total_days) {
    if (!canvas) return;
    Canvas& cv = *canvas;
    cv.fill(kBackground);

    const auto& climate = engine.climate();
    const auto& coord = engine.coordinator();
    const int H = climate.h();
    const int W = climate.w();
    if (H <= 0 || W <= 0) return;

    // -- layout ----------------------------------------------------------
    // Header (title, subtitle), map on the left (as large as the canvas
    // allows, aspect kept), right column for the numbers, charts and legend.
    // Compact layout for short canvases (the 640 px minimum): one text scale,
    // a thin header, and the legend as three lines under the map instead of a
    // panel in the right column.
    const bool compact = height < 600;
    const int ks = compact ? 1 : 2;
    const int header_h = compact ? 30 : kHeaderH;
    const int footer_h = compact ? 36 : 0;
    const int body_top = header_h + 8;
    const int body_bottom = height - 8 - footer_h;
    const int body_h = std::max(100, body_bottom - body_top);
    const int col_w = compact
        ? std::clamp(static_cast<int>(std::lround(0.40 * width)), 230, 300)
        : std::clamp(static_cast<int>(std::lround(0.36 * width)), 230, 460);
    const int col_x = width - kMargin - col_w;
    const int map_rect_x = kMargin;
    const int map_rect_y = body_top;
    const int map_rect_w = std::max(200, col_x - 2 * kMargin);
    const int map_rect_h = body_h;

    const double cell = std::min(static_cast<double>(map_rect_w) / static_cast<double>(W),
                                 static_cast<double>(map_rect_h) / static_cast<double>(H));
    const int mw = std::max(1, static_cast<int>(std::floor(cell * W)));
    const int mh = std::max(1, static_cast<int>(std::floor(cell * H)));
    const int mx = map_rect_x + (map_rect_w - mw) / 2;
    const int my = map_rect_y + (map_rect_h - mh) / 2;

    auto cell_x = [&](int c) {
        return mx + static_cast<int>(std::lround(cell * c));
    };
    auto cell_y = [&](int r) {
        return my + static_cast<int>(std::lround(cell * r));
    };
    auto lon_to_x = [&](double lon) {
        const double t = (lon - engine.aoi().west) /
                         std::max(1.0e-12, engine.aoi().east - engine.aoi().west);
        return mx + static_cast<int>(std::lround(t * mw));
    };
    auto lat_to_y = [&](double lat) {
        const double t = (engine.aoi().north - lat) /
                         std::max(1.0e-12, engine.aoi().north - engine.aoi().south);
        return my + static_cast<int>(std::lround(t * mh));
    };

    const auto& jrc = climate.jrc_persistent();
    const bool have_jrc =
        jrc.size() == static_cast<size_t>(H) * static_cast<size_t>(W);

    const TransmissionModel* tr = cfg.transmission ? engine.transmission() : nullptr;
    const bool have_prev = tr != nullptr &&
        tr->human_grid().h() == H && tr->human_grid().w() == W;

    // -- truthful basemap -------------------------------------------------
    // Three-way base from the env NC `land_frac` plane. The classes mirror
    // the ingest rule exactly:
    //   water   : land_frac < sea_water_floor
    //   open sea: water AND the day slice carries the ingest 0.0 temperature
    //             sentinel (the ingest only zeroes temperature on open sea)
    //   coastal : water AND NOT open sea (lagoons, estuaries, the shallow
    //             plume that keeps its JRC water)
    //   land    : NOT water
    // The old NC has no `land_frac`: fall back to the neutral grey and say
    // so in the legend.
    const auto& lf = climate.land_frac();
    const size_t n_cells_map = static_cast<size_t>(H) * static_cast<size_t>(W);
    const bool have_lf = lf.size() == n_cells_map;
    const auto& temp_now = climate.temp_d();
    const bool temp_map_ok = temp_now.size() == n_cells_map;
    bool temp_zero_block = false;
    if (temp_map_ok) {
        size_t zeros = 0;
        for (const float v : temp_now) {
            if (v == 0.0f) ++zeros;
        }
        temp_zero_block =
            zeros >= static_cast<size_t>(std::max<size_t>(1, n_cells_map / 100));
    }

    for (int r = 0; r < H; ++r) {
        const int y0 = cell_y(r);
        const int y1 = cell_y(r + 1);
        for (int c = 0; c < W; ++c) {
            const int x0 = cell_x(c);
            const int x1 = cell_x(c + 1);
            const int cw = std::max(1, x1 - x0);
            const int ch = std::max(1, y1 - y0);
            const size_t idx = static_cast<size_t>(r) * static_cast<size_t>(W) +
                               static_cast<size_t>(c);
            Color base = kNeutralCell;
            if (have_lf) {
                const bool water = lf[idx] < kSeaWaterFloor;
                bool sea = water;
                if (water && temp_map_ok && temp_zero_block) {
                    // Only trust the sentinel when the zero block is a real
                    // sea block (>= 1 % of the grid), so a genuinely 0 C AOI
                    // is not painted as ocean.
                    sea = (temp_now[idx] == 0.0f);
                }
                base = sea ? kOpenSea : (water ? kCoastalWater : kLandBase);
            }
            cv.fill_rect(x0, y0, cw, ch, base);

            // Persistent-water tint, drawn before the pools so the pools stay
            // on top of it.
            if (have_jrc && jrc[idx] > 0.05f) {
                Color w = kWater;
                w.a = 90;
                cv.fill_rect(x0, y0, cw, ch, w);
            }

            // Human prevalence tint (transmission runs only).
            if (have_prev && tr->human_grid().prev_at(r, c) > 0.0) {
                Color p = kPrev;
                p.a = 77;
                cv.fill_rect(x0, y0, cw, ch, p);
            }
        }
    }

    // -- breeding pools ----------------------------------------------------
    // The screen-block grid is the same for pools and adults (kBlockPx).
    blk_w = (mw + kBlockPx - 1) / kBlockPx;
    blk_h = (mh + kBlockPx - 1) / kBlockPx;
    const PoolRuntime* pools = engine.pools();
    if (pools != nullptr) {
        draw_pool_layer(cv, *pools, mx, my, mw, mh);
    }

    // -- adults: one linear pass for the counts and the block density ------
    const MosquitoSoA& agents = engine.submodel().agents();
    const int nbw = blk_w;
    const int nbh = blk_h;
    const size_t n_blk = static_cast<size_t>(nbw) * static_cast<size_t>(nbh);
    blk_adults.assign(n_blk, 0u);
    int64_t n_females = 0;
    int64_t n_males = 0;
    int64_t n_infected = 0;
    for (int64_t i = 0; i < agents.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (agents.stage[si] != 1) continue;
        const bool female = agents.sex[si] == 1;
        if (female) ++n_females; else ++n_males;
        if (agents.vector_state[si] ==
            static_cast<uint8_t>(VectorTransmissionState::INFECTIOUS))
            ++n_infected;
        const int ax = lon_to_x(static_cast<double>(agents.lon[si]));
        const int ay = lat_to_y(static_cast<double>(agents.lat[si]));
        if (ax < mx || ax >= mx + mw || ay < my || ay >= my + mh) continue;
        const int bx = std::min(nbw - 1, (ax - mx) / kBlockPx);
        const int by = std::min(nbh - 1, (ay - my) / kBlockPx);
        ++blk_adults[static_cast<size_t>(by) * static_cast<size_t>(nbw) +
                     static_cast<size_t>(bx)];
    }

    // Density per block: adults per km2 on a fixed log scale. One screen
    // pixel is (resolution x W / mw) metres on the map.
    const double m_per_px = static_cast<double>(std::max(1, engine.aoi().resolution_m)) *
                            static_cast<double>(W) / static_cast<double>(std::max(1, mw));
    const double block_km2 = std::pow(static_cast<double>(kBlockPx) * m_per_px / 1000.0, 2);
    for (int by = 0; by < nbh; ++by) {
        for (int bx = 0; bx < nbw; ++bx) {
            const uint32_t cnt = blk_adults[static_cast<size_t>(by) * static_cast<size_t>(nbw) +
                                            static_cast<size_t>(bx)];
            if (cnt == 0) continue;
            const double dens = static_cast<double>(cnt) / std::max(1.0e-12, block_km2);
            const double t = (std::log10(std::max(dens, 1.0e-9)) - kDensLoDec) /
                             static_cast<double>(kDensHiDec - kDensLoDec);
            Color c = density_color(t);
            c.a = static_cast<uint8_t>(std::lround(255.0 * (0.35 + 0.65 * std::clamp(t, 0.0, 1.0))));
            const int x0 = mx + bx * kBlockPx;
            const int y0 = my + by * kBlockPx;
            cv.fill_rect(x0, y0, std::min(kBlockPx, mx + mw - x0),
                         std::min(kBlockPx, my + mh - y0), c);
        }
    }

    // Individual adults, only while they are few (a marker per adult would
    // pile up into one blob at millions).
    const int64_t n_adults_total = n_females + n_males;
    if (n_adults_total <= kAdultDotMax) {
        for (int64_t i = 0; i < agents.n_alive; ++i) {
            const size_t si = static_cast<size_t>(i);
            if (agents.stage[si] != 1) continue;
            const bool female = agents.sex[si] == 1;
            const int ax = lon_to_x(static_cast<double>(agents.lon[si]));
            const int ay = lat_to_y(static_cast<double>(agents.lat[si]));
            if (ax < mx || ax >= mx + mw || ay < my || ay >= my + mh) continue;

            Color sc = kHostSeek;
            if (female) {
                const auto gs =
                    static_cast<GonotrophicState>(agents.gonotrophic_state[si]);
                switch (gs) {
                    case GonotrophicState::TENERAL:
                    case GonotrophicState::MATE_SEEKING:
                    case GonotrophicState::HOST_SEEKING:
                    case GonotrophicState::HOST_APPROACH:
                    case GonotrophicState::PROBING:
                        sc = kHostSeek;
                        break;
                    case GonotrophicState::BLOOD_FED:
                    case GonotrophicState::RESTING:
                    case GonotrophicState::EGG_MATURING:
                        sc = kBloodFed;
                        break;
                    case GonotrophicState::GRAVID:
                    case GonotrophicState::OVIPOSITION_SEEKING:
                    case GonotrophicState::OVIPOSITING:
                        sc = kGravid;
                        break;
                }
                cv.disc(ax, ay, 4, kEdge);
                cv.disc(ax, ay, 3, sc);
            } else {
                cv.ring(ax, ay, 4, kEdge);
                cv.ring(ax, ay, 3, kMaleWhite);
                cv.ring(ax, ay, 2, kMaleWhite);
            }
            if (agents.vector_state[si] ==
                static_cast<uint8_t>(VectorTransmissionState::INFECTIOUS))
                cv.ring(ax, ay, 6, kInfectious);
        }
    }

    // -- scale bar + north -------------------------------------------------
    {
        const double res_m = static_cast<double>(
            std::max(1, engine.aoi().resolution_m));
        const int px_per_km = std::max(
            3, static_cast<int>(std::lround((1000.0 / res_m) * cell)));
        const int len = std::min(px_per_km, mw / 3);
        // Bottom-right corner, right-aligned: the label is wider than a short
        // bar, so the block is as wide as the label or the bar, whichever is
        // larger. The pools and the adults cluster in many AOIs at the
        // bottom-left, and the scale bar must not hide them.
        const int label_w = text_w("1 km", 2);
        const int by = my + mh - 12;
        const int block_w = std::max(len, label_w);
        const int bx = mx + mw - 10 - block_w;
        cv.fill_rect(bx - 6, by - 28, block_w + 12, 34, Color{0, 0, 0, 150});
        cv.line(bx, by, bx + len, by, kWhite);
        cv.line(bx, by - 3, bx, by + 3, kWhite);
        cv.line(bx + len, by - 3, bx + len, by + 3, kWhite);
        cv.text(bx, by - 22, "1 km", kText, 2);

        const int nx = mx + mw - 14;
        const int ny = my + 12;
        cv.text(nx - 6, ny - 6, "N", kText, 2);
        cv.line(nx, ny + 14, nx, ny + 2, kWhite);
        cv.line(nx, ny + 2, nx - 4, ny + 7, kWhite);
        cv.line(nx, ny + 2, nx + 4, ny + 7, kWhite);
    }

    // -- z (pluvial moisture), summarised over the pluvial cells -----------
    ensure_pluvial_mask(climate);
    const auto& z = coord.z_grid();
    const bool have_z = z.size() == n_cells_map;
    double z_lo = std::numeric_limits<double>::max();
    double z_hi = std::numeric_limits<double>::lowest();
    int z_cells = 0;
    if (have_z) {
        for (size_t idx = 0; idx < n_cells_map; ++idx) {
            if (idx >= pluvial_mask.size() || pluvial_mask[idx] == 0) continue;
            const double zv = std::clamp(static_cast<double>(z[idx]), 0.0, 1.0);
            z_lo = std::min(z_lo, zv);
            z_hi = std::max(z_hi, zv);
            ++z_cells;
        }
    }
    char zbuf[96];
    if (z_cells == 0) {
        std::snprintf(zbuf, sizeof(zbuf), "z: no pluvial cells");
    } else if (z_hi - z_lo < 0.005) {
        std::snprintf(zbuf, sizeof(zbuf), "z %.2f everywhere (0 dry, 1 wet)", z_hi);
    } else {
        std::snprintf(zbuf, sizeof(zbuf), "z %.2f-%.2f (0 dry, 1 wet)", z_lo, z_hi);
    }

    // -- right column -----------------------------------------------------
    // Numbers first (what the day holds), then the charts, then the legend.
    int64_t eggs = 0, larvae = 0, pupae = 0;
    if (pools != nullptr) {
        eggs = static_cast<int64_t>(pools->bank().total_by_stage(AquaticStage::EGG));
        larvae = static_cast<int64_t>(pools->bank().total_by_stage(AquaticStage::LARVA));
        pupae = static_cast<int64_t>(pools->bank().total_by_stage(AquaticStage::PUPA));
    }
    // observe() runs AFTER engine.step() advanced current_date_ to the NEXT
    // day, so the day that was just simulated is current_date - 1.
    const std::string date =
        date_iso(engine.current_date() - std::chrono::days{1});

    char line[160];
    std::vector<std::pair<std::string, Color>> info;
    std::snprintf(line, sizeof(line), "%s  day %d of %d", date.c_str(), day_index,
                  std::max(day_index, total_days));
    info.emplace_back(line, kText);
    std::snprintf(line, sizeof(line), "females %s  males %s",
                  fmt_count(n_females).c_str(), fmt_count(n_males).c_str());
    info.emplace_back(line, kText);
    std::snprintf(line, sizeof(line), "infectious females %s",
                  fmt_count(n_infected).c_str());
    info.emplace_back(line, n_infected > 0 ? kInfectious : kText);
    std::snprintf(line, sizeof(line), "eggs %s  larvae %s",
                  fmt_count(eggs).c_str(), fmt_count(larvae).c_str());
    info.emplace_back(line, kText);
    std::snprintf(line, sizeof(line), "pupae %s", fmt_count(pupae).c_str());
    info.emplace_back(line, kText);
    if (pools != nullptr) {
        std::snprintf(line, sizeof(line), "wet pools %s of %s",
                      fmt_count(pool_counts.wet).c_str(),
                      fmt_count(pool_counts.pools).c_str());
        info.emplace_back(line, kText);
        std::snprintf(line, sizeof(line), "pools with immatures %s",
                      fmt_count(pool_counts.with_imm).c_str());
        info.emplace_back(line, kText);
    }
    if (cfg.transmission && tr != nullptr) {
        double i_h = 0.0;
        for (const double v : tr->human_grid().infectious()) i_h += v;
        const auto& ts = tr->last_day_stats();
        std::snprintf(line, sizeof(line), "infectious people %s  prev %.4f",
                      fmt_count(static_cast<int64_t>(std::llround(i_h))).c_str(),
                      ts.human_prevalence);
        info.emplace_back(line, kText);
    }

    const int n_info = static_cast<int>(info.size());
    const int info_pitch = 8 * ks + 3;
    const int info_title = 26;  // the panel title is scale 2 when it fits
    const int info_h = info_title + n_info * info_pitch + 6;
    draw_panel_frame(cv, col_x, body_top, col_w, info_h, "Now");
    {
        int ty = body_top + info_title;
        for (const auto& [text, color] : info) {
            put_fit(cv, col_x + 8, ty, col_w - 16, text, color, ks);
            ty += info_pitch;
        }
    }

    // Population and weather split the space that the legend leaves free
    // (the legend is a panel only on the full layout).
    const int legend_h = compact ? 0 : legend_height(pools != nullptr);
    const int charts_top = body_top + info_h + 8;
    const int charts_bottom = body_bottom - legend_h - (compact ? 0 : 8);
    const int charts_h = std::max(compact ? 60 : 120, charts_bottom - charts_top);
    const int pop_h = std::max(compact ? 60 : 90,
                               static_cast<int>(std::lround(charts_h * 0.50)));
    const int forc_h = std::max(compact ? 60 : 90, charts_h - pop_h - 8);

    draw_population(cv, col_x, charts_top, col_w, pop_h, history, pop_lo_dec, pop_hi_dec, ks);

    double rain_mean = 0.0;
    double temp_mean = 0.0;
    if (!rain_hist.empty()) rain_mean = static_cast<double>(rain_hist.back());
    if (!temp_hist.empty()) temp_mean = static_cast<double>(temp_hist.back());
    char now_buf[96];
    if (temp_unusable || !std::isfinite(temp_mean)) {
        std::snprintf(now_buf, sizeof(now_buf), "today: rain %.1f mm", rain_mean);
    } else {
        std::snprintf(now_buf, sizeof(now_buf), "today: rain %.1f mm, %.1f C",
                      rain_mean, temp_mean);
    }
    draw_weather(cv, col_x, charts_top + pop_h + 8, col_w, forc_h, rain_hist, temp_hist,
                 land_mask_used(), !temp_unusable, now_buf, zbuf, ks);

    // Density labels: one per decade of the fixed scale.
    if (compact) {
        draw_footer_legend(cv, 0, height - footer_h, width, have_lf);
    } else {
        std::vector<std::string> dens_labels;
        for (int d = kDensLoDec; d <= kDensHiDec; ++d) dens_labels.push_back(fmt_decade(d));
        draw_legend(cv, col_x, body_bottom - legend_h, col_w, legend_h, have_lf,
                    pools != nullptr, dens_labels);
    }

    // -- header -----------------------------------------------------------
    cv.fill_rect(0, 0, width, header_h, kPanel);
    cv.line(0, header_h - 1, width, header_h - 1, kPanelBorder);
    const std::string title = "MalariaSentinel: mosquito simulation";
    const int title_scale = text_scale_fit(title, width / 2 + width / 4);
    cv.text(kMargin, 6, title, kText, title_scale);
    std::snprintf(line, sizeof(line), "Day %d of %d", day_index,
                  std::max(day_index, total_days));
    const std::string right = line;
    const int right_scale = text_scale_fit(right, width / 4);
    cv.text(width - kMargin - text_w(right, right_scale), 6, right, kText, right_scale);
    if (!compact) {
        const std::string sub = "Area: " + engine.aoi().slug +
                                "   one frame per day   north is up   scale bar 1 km";
        put_fit(cv, kMargin, 30, width - 2 * kMargin, sub, kTextDim);
    }
}

// ---------------------------------------------------------------------------
// Breeding-pool layer
// ---------------------------------------------------------------------------

// Computed once (pool count and map size are fixed for the run): the map
// pixel and the screen block of every pool, and the block grid itself.
void GifViz::Impl::ensure_pool_index(const IPoolWorld& world, double wm,
                                     double hm, int mw, int mh) {
    const size_t n = world.size();
    const bool same_map = pool_map_w == mw && pool_map_h == mh;
    if (pool_pix.size() == n && same_map) return;
    pool_map_w = mw;
    pool_map_h = mh;
    blk_map_w = mw;
    blk_map_h = mh;
    blk_w = (mw + kBlockPx - 1) / kBlockPx;
    blk_h = (mh + kBlockPx - 1) / kBlockPx;
    pool_pix.assign(n, 0);
    pool_blk.assign(n, 0u);
    pool_flags.assign(n, 0u);
    pool_touched.clear();
    const size_t n_blk = static_cast<size_t>(blk_w) * static_cast<size_t>(blk_h);
    blk_pools.assign(n_blk, 0u);
    blk_wet.assign(n_blk, 0u);
    blk_imm.assign(n_blk, 0u);
    for (size_t id = 0; id < n; ++id) {
        const Pool& p = world.pool(static_cast<uint32_t>(id));
        const int lx = std::clamp(
            static_cast<int>(std::floor(static_cast<double>(p.x) / wm * mw)), 0, mw - 1);
        const int ly = std::clamp(
            static_cast<int>(std::floor((1.0 - static_cast<double>(p.y) / hm) * mh)),
            0, mh - 1);
        pool_pix[id] = ly * mw + lx;
        pool_blk[id] = static_cast<uint32_t>((ly / kBlockPx) * blk_w + lx / kBlockPx);
    }
}

// Per-frame immature census from the cohort bank. Only the pools that were
// touched last frame are reset, so the work follows the immatures, not the
// pool count.
void GifViz::Impl::collect_pool_immatures(const PoolRuntime& pools) {
    for (const uint32_t id : pool_touched) pool_flags[id] = 0;
    pool_touched.clear();
    for (const auto& sc : pools.bank().subcohorts()) {
        if (sc.count <= 0 || sc.pool_id >= pool_flags.size()) continue;
        const uint32_t id = sc.pool_id;
        if (pool_flags[id] == 0) pool_touched.push_back(id);
        pool_flags[id] |= kPoolFlagImm;
    }
}

// One pass over the pools. Few pools (<= kPoolFewCount): one marker each,
// drawn last so the alive states are never hidden. Many pools: the wet share
// and the immature share per screen block, drawn as one fill per block.
// Linear in the pool count; no per-pixel or per-pair work.
void GifViz::Impl::draw_pool_layer(Canvas& cv, const PoolRuntime& pools, int mx,
                                   int my, int mw, int mh) {
    const IPoolWorld& world = pools.world();
    const double wm = std::max(1.0, pools.width_m());
    const double hm = std::max(1.0, pools.height_m());
    ensure_pool_index(world, wm, hm, mw, mh);
    collect_pool_immatures(pools);

    const size_t n = world.size();
    const bool few = n <= kPoolFewCount;
    int64_t n_wet = 0;
    int64_t n_imm = 0;

    if (few) {
        struct Mark { int x, y, r; bool dry; bool imm; Color c; };
        std::vector<Mark> marks;
        marks.reserve(n);
        for (size_t id = 0; id < n; ++id) {
            const Pool& p = world.pool(static_cast<uint32_t>(id));
            const bool wet = world.is_wet(static_cast<uint32_t>(id));
            const bool has_imm = (pool_flags[id] & kPoolFlagImm) != 0;
            if (wet) ++n_wet;
            if (has_imm) ++n_imm;
            const Color c = has_imm ? kPoolImm : (wet ? kPoolWet : kPoolDry);
            const int idx = pool_pix[id];
            marks.push_back(Mark{mx + idx % mw, my + idx / mw,
                                 std::max(kPoolFewRMin, pool_map_radius(static_cast<double>(p.area_m2))),
                                 !wet, has_imm, c});
        }
        // Dry first, alive states last. Every marker gets a dark rim.
        std::stable_sort(marks.begin(), marks.end(), [](const Mark& a, const Mark& b) {
            return (a.dry ? 0 : 1) < (b.dry ? 0 : 1);
        });
        for (const Mark& m : marks) cv.disc(m.x, m.y, m.r + 1, kEdge);
        for (const Mark& m : marks) cv.disc(m.x, m.y, m.r, m.c);
        pool_counts = PoolCounts{static_cast<int64_t>(n), n_wet, n_imm};
        return;
    }

    const size_t n_blk = static_cast<size_t>(blk_w) * static_cast<size_t>(blk_h);
    blk_pools.assign(n_blk, 0u);
    blk_wet.assign(n_blk, 0u);
    blk_imm.assign(n_blk, 0u);
    for (size_t id = 0; id < n; ++id) {
        const uint32_t b = pool_blk[id];
        const bool wet = world.is_wet(static_cast<uint32_t>(id));
        const bool has_imm = (pool_flags[id] & kPoolFlagImm) != 0;
        ++blk_pools[b];
        if (wet) { ++blk_wet[b]; ++n_wet; }
        if (has_imm) { ++blk_imm[b]; ++n_imm; }
    }
    pool_counts = PoolCounts{static_cast<int64_t>(n), n_wet, n_imm};

    for (int by = 0; by < blk_h; ++by) {
        for (int bx = 0; bx < blk_w; ++bx) {
            const size_t b = static_cast<size_t>(by) * static_cast<size_t>(blk_w) +
                             static_cast<size_t>(bx);
            const uint32_t np = blk_pools[b];
            if (np == 0) continue;
            // Wet share: dark slate (all dry) -> bright blue (all wet).
            const double wf = static_cast<double>(blk_wet[b]) / static_cast<double>(np);
            Color c = lerp(kPoolDry, kPoolWet, wf);
            // Immature share: green over the block, linear in the share of
            // pools with immatures (a block at 1 % shows a faint tint, one at
            // 17 % or more is fully green).
            if (blk_imm[b] > 0) {
                const double f = static_cast<double>(blk_imm[b]) / static_cast<double>(np);
                const double a = std::min(1.0, 6.0 * f);
                c = lerp(c, kPoolImm, a);
            }
            // Translucent, so the basemap (land, sea, coast) still shows.
            c.a = 225;
            const int x0 = mx + bx * kBlockPx;
            const int y0 = my + by * kBlockPx;
            cv.fill_rect(x0, y0, std::min(kBlockPx, mx + mw - x0),
                         std::min(kBlockPx, my + mh - y0), c);
        }
    }
}

// ---------------------------------------------------------------------------
// GifViz facade
// ---------------------------------------------------------------------------

GifViz::GifViz(const GifVizConfig& cfg) {
    try {
        impl_ = std::make_unique<Impl>(cfg);
    } catch (const std::exception& e) {
        std::fprintf(stderr, "abm_gif: initialization failed: %s\n", e.what());
        impl_.reset();
    } catch (...) {
        std::fprintf(stderr, "abm_gif: initialization failed (unknown error)\n");
        impl_.reset();
    }
}

GifViz::~GifViz() = default;
GifViz::GifViz(GifViz&&) noexcept = default;
GifViz& GifViz::operator=(GifViz&&) noexcept = default;

bool GifViz::ok() const { return impl_ != nullptr && impl_->ok; }

int GifViz::frame_count() const { return impl_ != nullptr ? impl_->frames : 0; }

void GifViz::observe(const Engine& engine,
                     const std::vector<DailyStats>& history,
                     int day_index, int total_days) {
    if (impl_ == nullptr || !impl_->ok) return;
    try {
        Impl& im = *impl_;

        // Forcers: exactly one sample per observe() call (one per day),
        // even on days that do not emit a frame. Means are taken over the
        // land/habitat mask (D13): the env NC zeroes air_temp_c over the
        // ocean, so a full-grid mean would report a fabricated 5.5 C for a
        // run whose habitats sit at ~27.7 C.
        const int ch = engine.climate().h();
        const int cw = engine.climate().w();
        const auto* mask = im.resolve_mask(engine.climate(), ch, cw);
        const size_t n_cells = mask != nullptr ? mask->size() : 0u;
        const auto& rain_arr = engine.climate().rain_daily();
        const auto& temp_arr = engine.climate().temp_d();
        // A buffer shorter than the grid cannot be indexed by the mask; the
        // engine leaves temp_d empty for some env files (D14). Plot nothing
        // and print "n/a" rather than reading out of bounds.
        const bool rain_ok = n_cells > 0 && rain_arr.size() >= n_cells;
        const bool temp_ok = n_cells > 0 && temp_arr.size() >= n_cells;
        im.temp_unusable = !temp_ok;
        double rain_sum = 0.0;
        double temp_sum = 0.0;
        int rain_n = 0;
        int temp_n = 0;
        for (size_t i = 0; i < n_cells; ++i) {
            if ((*mask)[i] == 0) continue;
            if (rain_ok) {
                const float v = rain_arr[i];
                if (std::isfinite(v)) {
                    rain_sum += static_cast<double>(v);
                    ++rain_n;
                }
            }
            if (temp_ok) {
                const float v = temp_arr[i];
                if (std::isfinite(v)) {
                    temp_sum += static_cast<double>(v);
                    ++temp_n;
                }
            }
        }
        im.rain_hist.push_back(static_cast<float>(
            rain_n > 0 ? rain_sum / static_cast<double>(rain_n) : 0.0));
        im.temp_hist.push_back(static_cast<float>(
            temp_n > 0 ? temp_sum / static_cast<double>(temp_n)
                       : std::numeric_limits<float>::quiet_NaN()));

        // Extend the population decade window from this frame's data (raw
        // samples and their 7-day trailing means). Monotone: the window only
        // ever grows, so a series can never leave the box later.
        {
            const int n_hist = static_cast<int>(history.size());
            double vmax = 1.0;
            double vmin_pos = std::numeric_limits<double>::infinity();
            for (int i = 0; i < n_hist; ++i) {
                const DailyStats& st = history[static_cast<size_t>(i)];
                const double raw[4] = {static_cast<double>(st.n_adults),
                                       static_cast<double>(st.n_eggs),
                                       static_cast<double>(st.n_larvae),
                                       static_cast<double>(st.n_pupae)};
                for (double v : raw) {
                    vmax = std::max(vmax, v);
                    if (v > 0.0) vmin_pos = std::min(vmin_pos, v);
                }
                for (int s_i = 0; s_i < 4; ++s_i) {
                    double sum = 0.0;
                    int cnt = 0;
                    for (int k = std::max(0, i - 6); k <= i; ++k) {
                        const DailyStats& sk = history[static_cast<size_t>(k)];
                        switch (s_i) {
                            case 0: sum += static_cast<double>(sk.n_adults); break;
                            case 1: sum += static_cast<double>(sk.n_eggs); break;
                            case 2: sum += static_cast<double>(sk.n_larvae); break;
                            default: sum += static_cast<double>(sk.n_pupae); break;
                        }
                        ++cnt;
                    }
                    const double m = sum / static_cast<double>(std::max(1, cnt));
                    vmax = std::max(vmax, m);
                    if (m > 0.0) vmin_pos = std::min(vmin_pos, m);
                }
            }
            const int hi_needed = std::max(
                1, static_cast<int>(std::ceil(std::log10(std::max(1.0, vmax)))));
            int lo_needed = 0;
            if (std::isfinite(vmin_pos)) {
                lo_needed = std::min(
                    0, static_cast<int>(std::floor(std::log10(vmin_pos))));
            }
            im.pop_hi_dec = std::max(im.pop_hi_dec, hi_needed);
            im.pop_lo_dec = std::min(im.pop_lo_dec, lo_needed);
            while (im.pop_hi_dec - im.pop_lo_dec < 2) ++im.pop_hi_dec;
        }

        // Contract: a frame is emitted iff `day % every == 0` — no forced
        // first frame, so frame_count() == floor(total_days / every).
        const int every = std::max(1, im.cfg.every);
        if (day_index <= 0 || day_index % every != 0) return;

        im.draw(engine, history, day_index, total_days);
        if (!im.ok || !im.canvas) return;
        if (!im.sink.write_frame(im.canvas->data(), im.width, im.height,
                                 im.frame_delay())) {
            im.fail("GifWriteFrame failed");
            return;
        }
        ++im.frames;
    } catch (const std::exception& e) {
        impl_->fail(std::string("frame render failed: ") + e.what());
    } catch (...) {
        impl_->fail("frame render failed (unknown error)");
    }
}

void GifViz::finish() {
    if (impl_ != nullptr) impl_->finish();
}

}  // namespace mal_abm_fast
