// SPDX-License-Identifier: MIT
// viz.cpp — software rasterizer + GIF writer for the native ABM animation
// (plan 04-viz-gif-nativo-cpp §2). No external plotting library: every pixel
// is composed into an RGBA canvas and encoded with the vendored gif-h.
//
// One frame per simulated day. Two maps of the SAME study area (no zoom):
//   * main map: adult mosquitoes per km2, one value per simulation cell,
//     sequential viridis ramp on a fixed log scale; cells without adults show
//     the muted basemap;
//   * side map: breeding water, share of pools that are wet per simulation
//     cell, with cells that hold immatures (eggs, larvae, pupae) marked.
// Every drawing pass is linear in the adults, the pools and the cells. The
// renderer reads the engine state; it never draws from a model RNG and never
// writes engine state.
#include "mal_abm_fast/viz.hpp"
#include "mal_abm_fast/viz_common.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstddef>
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
#include "mal_abm_fast/mosquito_state.hpp"
#include "mal_abm_fast/mosquito_submodel.hpp"
#include "mal_abm_fast/pool_runtime.hpp"

namespace mal_abm_fast {
namespace {

// ---------------------------------------------------------------------------
// Palette
// ---------------------------------------------------------------------------

// Muted, low-contrast basemap: the maps must not compete with the data.
constexpr Color kLandMuted{58, 62, 70, 255};
constexpr Color kCoastMuted{42, 52, 66, 255};
constexpr Color kSeaMuted{26, 32, 42, 255};
// Breeding water: dry pools are pale sand, wet pools are a strong blue.
constexpr Color kSandDry{222, 196, 140, 255};
constexpr Color kWetBlue{30, 120, 210, 255};
constexpr Color kImmDot{255, 150, 40, 255};   // cell holds immatures
constexpr Color kWhite{255, 255, 255, 255};

// Population series (eggs, larvae and pupae are the pool-bank stages).
constexpr Color kSerAdult{255, 214, 128, 255};
constexpr Color kSerEgg{255, 170, 40, 255};
constexpr Color kLarva{60, 200, 120, 255};
constexpr Color kPupa{230, 80, 180, 255};
constexpr Color kGridLine{46, 49, 58, 255};
constexpr Color kRainBar{70, 130, 220, 190};
constexpr Color kTempLine{255, 120, 90, 255};
constexpr Color kRainText{120, 170, 240, 255};
constexpr Color kTempText{255, 140, 110, 255};

// Land/sea classes (the ingest rule, mirrored from land_frac).
constexpr float kSeaWaterFloor = 0.05f;
constexpr uint8_t kClsLand = 0;
constexpr uint8_t kClsCoast = 1;
constexpr uint8_t kClsSea = 2;
constexpr uint8_t kPoolFlagImm = 1;  // pool has immatures alive

// Adult density scale: decades of adults per km2, fixed for every frame and
// every run. Values above the top decade are drawn in the top colour.
constexpr int kDensLoDec = 0;   // 1 adult per km2
constexpr int kDensHiDec = 6;   // 1 000 000 adults per km2 (a year of Accra reaches the 100 000s)

constexpr int kHeaderH = 50;
constexpr int kMargin = 10;

// Viridis (colour-blind safe, perceptually ordered), five stops.
Color viridis(double t) {
    static constexpr Color stops[5] = {
        {68, 1, 84, 255}, {59, 82, 139, 255}, {33, 145, 140, 255},
        {94, 201, 98, 255}, {253, 231, 37, 255}};
    t = std::clamp(t, 0.0, 1.0);
    const double x = t * 4.0;
    const int i = std::min(3, static_cast<int>(std::floor(x)));
    return lerp(stops[i], stops[i + 1], x - static_cast<double>(i));
}

// Decade label: 1, 10, 100, 1k, 10k, 100k, 1M.
std::string fmt_decade(int d) {
    char b[24];
    const double v = dec_pow10(d);
    if (d < 3) {
        std::snprintf(b, sizeof(b), "%.0f", v);
    } else if (d < 6) {
        std::snprintf(b, sizeof(b), "%.0fk", v / 1.0e3);
    } else if (d < 9) {
        std::snprintf(b, sizeof(b), "%.0fM", v / 1.0e6);
    } else {
        std::snprintf(b, sizeof(b), "%.0fB", v / 1.0e9);
    }
    return std::string(b);
}

// Counts for the "Now" panel, short enough to stay at the large text size
// (up to billions): 9682, 12.6k, 29.7M, 2.5B.
std::string fmt_big(int64_t v) {
    char b[24];
    const double d = static_cast<double>(v);
    if (v >= 1000000000) std::snprintf(b, sizeof(b), "%.1fB", d / 1.0e9);
    else if (v >= 1000000) std::snprintf(b, sizeof(b), "%.1fM", d / 1.0e6);
    else if (v >= 10000) std::snprintf(b, sizeof(b), "%.1fk", d / 1.0e3);
    else std::snprintf(b, sizeof(b), "%lld", static_cast<long long>(v));
    return std::string(b);
}

// Text at scale k (2 normally, 1 on the compact layout) when it fits in
// `avail` px, else at scale 1.
void put_fit(Canvas& cv, int x, int y, int avail, const std::string& s, Color c,
             int k = 2) {
    const int sc = (k >= 2 && text_w(s, 2) <= avail) ? 2 : 1;
    cv.text(x, y, s, c, sc);
}

// ---------------------------------------------------------------------------
// Right-column panels
// ---------------------------------------------------------------------------

// Population curves, one point per day, log10 axis with a run-long decade
// window. The series are named in a key row.
void draw_population(Canvas& cv, int x, int y, int w, int h,
                     const std::vector<DailyStats>& history,
                     int lo_dec, int hi_dec, int k) {
    draw_panel_frame(cv, x, y, w, h, "Mosquitoes per day (log scale)");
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
    const int axis_w = text_w("100k", ks) + 10;
    const int px = x + 8;
    const int py = ky + 8 * ks + 8;
    const int pw = std::max(20, w - 16 - axis_w);
    const int ph = h - (py - y) - 8;
    if (pw <= 20 || ph <= 20 || history.empty()) return;

    const int n = static_cast<int>(history.size());
    auto sx_at = [&](int i) {
        if (n <= 1) return px + pw - 1;
        return px + (pw - 1) * i / (n - 1);
    };
    const double vmin = dec_pow10(lo_dec);
    const double vmax = dec_pow10(hi_dec);

    // Decade gridlines; every decade is labelled when the labels fit.
    const int decades = std::max(1, hi_dec - lo_dec);
    const int step = (ph / decades >= 8 * ks + 6) ? 1 : 2;
    for (int d = lo_dec; d <= hi_dec; ++d) {
        const int yy = plot_y(dec_pow10(d), vmin, vmax, py, ph, true);
        cv.line(px, yy, px + pw - 1, yy, kGridLine);
        if ((d - lo_dec) % step != 0) continue;
        const std::string lab = fmt_decade(d);
        const int lab_y = std::clamp(yy - 4 * ks, py, py + ph - 8 * ks);
        cv.text(x + w - 8 - text_w(lab, ks), lab_y, lab, kTextDim, ks);
    }

    auto draw_series = [&](auto field, Color c) {
        std::vector<double> vals(static_cast<size_t>(n));
        for (int i = 0; i < n; ++i)
            vals[static_cast<size_t>(i)] =
                static_cast<double>(history[static_cast<size_t>(i)].*field);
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
            for (int q = std::max(0, i - 6); q <= i; ++q) {
                sum += vals[static_cast<size_t>(q)];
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

    const int xc = sx_at(n - 1);
    cv.line(xc, py, xc, py + ph, Color{235, 235, 240, 140});
}

// Rain (bars, mm per day) and temperature (line, C) over the last 90 days,
// land mean. Units and maxima sit in a key row ABOVE the plot, so no label is
// ever drawn over a line.
void draw_weather(Canvas& cv, int x, int y, int w, int h,
                  const std::vector<float>& rain, const std::vector<float>& temp,
                  bool land, bool temp_ok,
                  const std::string& now_line, const std::string& z_line, int k) {
    const char* qual = land ? "land" : "whole area";
    draw_panel_frame(cv, x, y, w, h, std::string("Weather, last 90 days (") + qual + ")");
    const int ks = (k >= 2) ? 2 : 1;
    const int row_h = (ks == 2) ? 18 : 10;
    const int key_y = y + ((ks == 2) ? 26 : 18);
    const int px = x + 8;
    const int pw = w - 16;
    const int py = key_y + 8 * ks + 8;
    const int bottom_rows = 2;
    const int ph = h - (py - y) - bottom_rows * row_h - 10;

    const int kWindow = 90;
    const int total = static_cast<int>(rain.size());
    const int first = std::max(0, total - kWindow);
    const int n = total - first;
    if (pw <= 20 || ph <= 20 || n <= 0) {
        cv.text(px, py, "no weather yet", kTextDim, ks);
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

        char rbuf[48];
        std::snprintf(rbuf, sizeof(rbuf), "rain max %.0f mm", rmax / 1.15);
        char tbuf[48];
        if (t_valid > 0) {
            std::snprintf(tbuf, sizeof(tbuf), "temp max %.0f C", tmax);
        } else {
            std::snprintf(tbuf, sizeof(tbuf), "temp n/a");
        }
        int ksk = ks;
        if (text_w(rbuf, ksk) + text_w(tbuf, ksk) + 16 > pw) ksk = 1;
        cv.text(px, key_y, rbuf, kRainText, ksk);
        cv.text(x + w - 8 - text_w(tbuf, ksk), key_y, tbuf, kTempText, ksk);
    }

    const int ly = y + h - 8 - bottom_rows * row_h;
    put_fit(cv, x + 8, ly, w - 16, now_line, kText, ks);
    put_fit(cv, x + 8, ly + row_h, w - 16, z_line, kText, ks);
}

// Scale-bar length: the largest of a set of round distances that fits the
// pixel window, so the bar reads in whole kilometres (typically 10 km).
int scale_bar_km(double px_per_km) {
    static constexpr int kms[] = {1, 2, 5, 10, 20, 50, 100};
    int best = 1;
    for (const int km : kms) {
        const double len = km * px_per_km;
        if (len <= 200.0 && len >= 40.0) best = km;
    }
    return best;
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

    // --- breeding pools ----------------------------------------------------
    struct PoolCounts {
        int64_t pools = 0;
        int64_t wet = 0;
        int64_t with_imm = 0;
    };
    // Cell of every pool on the simulation grid (computed once per run).
    void ensure_pool_cells(const IPoolWorld& world, double wm, double hm, int W, int H);
    void collect_pool_immatures(const PoolRuntime& pools);
    void count_pools(const IPoolWorld& world);

    std::vector<uint32_t> pool_cell;     // simulation cell of each pool
    std::vector<uint8_t> pool_flags;     // kPoolFlagImm (touched ids only)
    std::vector<uint32_t> pool_touched;  // pools with immatures in this frame
    std::vector<uint32_t> cell_pools;    // per frame: pools per cell
    std::vector<uint32_t> cell_wet;      // per frame: wet pools per cell
    std::vector<uint32_t> cell_imm;      // per frame: pools with immatures per cell
    std::vector<uint32_t> cell_adults;   // per frame: adults per cell
    std::vector<uint8_t> base_cls;       // per cell: land / coast / sea
    int pool_cell_w = 0;
    int pool_cell_h = 0;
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

void GifViz::Impl::ensure_pool_cells(const IPoolWorld& world, double wm, double hm,
                                     int W, int H) {
    const size_t n = world.size();
    if (pool_cell.size() == n && pool_cell_w == W && pool_cell_h == H) return;
    pool_cell_w = W;
    pool_cell_h = H;
    pool_cell.assign(n, 0u);
    pool_flags.assign(n, 0u);
    pool_touched.clear();
    for (size_t id = 0; id < n; ++id) {
        const Pool& p = world.pool(static_cast<uint32_t>(id));
        const int cx = std::clamp(
            static_cast<int>(std::floor(static_cast<double>(p.x) / wm * W)), 0, W - 1);
        // Row 0 is the north edge: y grows northwards in pool metres.
        const int cy = std::clamp(
            static_cast<int>(std::floor((1.0 - static_cast<double>(p.y) / hm) * H)), 0, H - 1);
        pool_cell[id] = static_cast<uint32_t>(cy * W + cx);
    }
}

// Per-frame immature census from the cohort bank. Only the pools touched last
// frame are reset, so the work follows the immatures, not the pool count.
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

// One linear pass over the pools: per cell, the pool count, the wet count and
// the count of pools with immatures.
void GifViz::Impl::count_pools(const IPoolWorld& world) {
    const size_t n = world.size();
    int64_t n_wet = 0;
    int64_t n_imm = 0;
    for (size_t id = 0; id < n; ++id) {
        const uint32_t c = pool_cell[id];
        ++cell_pools[c];
        if (world.is_wet(static_cast<uint32_t>(id))) {
            ++cell_wet[c];
            ++n_wet;
        }
        if (pool_flags[id] & kPoolFlagImm) {
            ++cell_imm[c];
            ++n_imm;
        }
    }
    pool_counts = PoolCounts{static_cast<int64_t>(n), n_wet, n_imm};
}

void GifViz::Impl::draw(const Engine& engine,
                        const std::vector<DailyStats>& history,
                        int day_index, int total_days) {
    if (!canvas) return;
    Canvas& cv = *canvas;
    cv.fill(kBackground);

    const auto& climate = engine.climate();
    const auto& coord = engine.coordinator();
    const auto& aoi = engine.aoi();
    const int H = climate.h();
    const int W = climate.w();
    if (H <= 0 || W <= 0) return;
    const size_t n_cells = static_cast<size_t>(H) * static_cast<size_t>(W);
    const PoolRuntime* pools = engine.pools();
    const MosquitoSoA& agents = engine.submodel().agents();

    // -- layout ----------------------------------------------------------
    // Left: the main map (title above, legend and scale bar below). Right:
    // the side map (breeding water), the day's numbers, the two charts.
    // Compact layout below 600 px high (the 640 px minimum): no side map,
    // one text scale, a thin header.
    const bool compact = height < 600;
    const int ks = compact ? 1 : 2;
    const int header_h = compact ? 30 : kHeaderH;
    const int footer_h = compact ? 30 : 44;
    const int col_w = compact
        ? std::clamp(static_cast<int>(std::lround(0.36 * width)), 230, 300)
        : std::clamp(static_cast<int>(std::lround(0.36 * width)), 230, 460);
    const int col_x = width - kMargin - col_w;
    const int body_top = header_h + 6;
    const int title_h = compact ? 16 : 22;
    const int map_x0 = kMargin;
    const int map_y0 = body_top + title_h + 4;
    const int map_avail_w = col_x - kMargin - 10 - map_x0;
    const int map_avail_h = height - 8 - footer_h - 6 - map_y0;
    const double cell = std::min(static_cast<double>(map_avail_w) / static_cast<double>(W),
                                 static_cast<double>(map_avail_h) / static_cast<double>(H));
    const int mw = std::max(1, static_cast<int>(std::floor(cell * W)));
    const int mh = std::max(1, static_cast<int>(std::floor(cell * H)));
    const int mx = map_x0 + (map_avail_w - mw) / 2;
    const int my = map_y0;
    auto cell_x = [&](int c) { return mx + static_cast<int>(std::lround(cell * c)); };
    auto cell_y = [&](int r) { return my + static_cast<int>(std::lround(cell * r)); };

    // -- basemap class per cell (land / coast / sea), once per frame ------
    const auto& lf = climate.land_frac();
    const bool have_lf = lf.size() == n_cells;
    const auto& temp_now = climate.temp_d();
    const bool temp_map_ok = temp_now.size() == n_cells;
    bool temp_zero_block = false;
    if (temp_map_ok) {
        size_t zeros = 0;
        for (const float v : temp_now) {
            if (v == 0.0f) ++zeros;
        }
        temp_zero_block = zeros >= static_cast<size_t>(std::max<size_t>(1, n_cells / 100));
    }
    base_cls.assign(n_cells, kClsLand);
    if (have_lf) {
        for (size_t idx = 0; idx < n_cells; ++idx) {
            const bool water = lf[idx] < kSeaWaterFloor;
            if (!water) continue;
            bool sea = true;
            if (temp_map_ok && temp_zero_block) sea = (temp_now[idx] == 0.0f);
            base_cls[idx] = sea ? kClsSea : kClsCoast;
        }
    }
    auto paint_base = [&](auto x_of, auto y_of) {
        for (int r = 0; r < H; ++r) {
            for (int c = 0; c < W; ++c) {
                const uint8_t cls = base_cls[static_cast<size_t>(r) * static_cast<size_t>(W) +
                                             static_cast<size_t>(c)];
                const Color col = cls == kClsSea ? kSeaMuted
                                : cls == kClsCoast ? kCoastMuted : kLandMuted;
                const int x0 = x_of(c), x1 = x_of(c + 1);
                const int y0 = y_of(r), y1 = y_of(r + 1);
                cv.fill_rect(x0, y0, std::max(1, x1 - x0), std::max(1, y1 - y0), col);
            }
        }
    };
    paint_base(cell_x, cell_y);

    // -- adults: one linear pass for the counts and the cell counts -------
    cell_adults.assign(n_cells, 0u);
    int64_t n_females = 0;
    int64_t n_males = 0;
    int64_t n_infected = 0;
    const double west = aoi.west;
    const double east = aoi.east;
    const double north = aoi.north;
    const double south = aoi.south;
    const double dlon = std::max(1.0e-12, east - west);
    const double dlat = std::max(1.0e-12, north - south);
    for (int64_t i = 0; i < agents.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (agents.stage[si] != 1) continue;
        const bool female = agents.sex[si] == 1;
        if (female) ++n_females; else ++n_males;
        if (agents.vector_state[si] ==
            static_cast<uint8_t>(VectorTransmissionState::INFECTIOUS))
            ++n_infected;
        const int c = std::clamp(static_cast<int>(std::floor(
            (static_cast<double>(agents.lon[si]) - west) / dlon * W)), 0, W - 1);
        const int r = std::clamp(static_cast<int>(std::floor(
            (north - static_cast<double>(agents.lat[si])) / dlat * H)), 0, H - 1);
        ++cell_adults[static_cast<size_t>(r) * static_cast<size_t>(W) + static_cast<size_t>(c)];
    }

    // -- main map: adults per km2 on a fixed log scale ----------------------
    const double res_m = static_cast<double>(std::max(1, aoi.resolution_m));
    const double cell_km2 = (res_m / 1000.0) * (res_m / 1000.0);
    for (int r = 0; r < H; ++r) {
        for (int c = 0; c < W; ++c) {
            const uint32_t cnt = cell_adults[static_cast<size_t>(r) * static_cast<size_t>(W) +
                                             static_cast<size_t>(c)];
            if (cnt == 0) continue;
            const double dens = static_cast<double>(cnt) / cell_km2;
            const double t = (std::log10(std::max(dens, 1.0e-9)) - kDensLoDec) /
                             static_cast<double>(kDensHiDec - kDensLoDec);
            const int x0 = cell_x(c), x1 = cell_x(c + 1);
            const int y0 = cell_y(r), y1 = cell_y(r + 1);
            cv.fill_rect(x0, y0, std::max(1, x1 - x0), std::max(1, y1 - y0), viridis(t));
        }
    }

    // -- few individuals: mark each one (small scenarios) ------------------
    // A cell colour cannot say where one female or one pool is, so with at most
    // kFewMarks of them each gets its own mark at its position on the map.
    constexpr int64_t kFewMarks = 200;
    const bool mark_adults = n_females + n_males > 0 && n_females + n_males <= kFewMarks;
    const bool mark_pools = pools != nullptr && pools->world().size() > 0 &&
                            pools->world().size() <= static_cast<size_t>(kFewMarks);
    if (mark_pools) {
        const IPoolWorld& world = pools->world();
        const double wm = std::max(1.0, pools->width_m());
        const double hm = std::max(1.0, pools->height_m());
        for (uint32_t id = 0; id < world.size(); ++id) {
            const Pool& pool = world.pool(id);
            const int px = mx + static_cast<int>(std::lround(pool.x / wm * mw));
            const int py = my + mh - static_cast<int>(std::lround(pool.y / hm * mh));
            cv.fill_rect(px - 5, py - 5, 11, 11, world.is_wet(id) ? kWetBlue : kSandDry);
            cv.stroke_rect(px - 5, py - 5, 11, 11, kWhite);
        }
    }
    if (mark_adults) {
        for (int64_t i = 0; i < agents.n_alive; ++i) {
            const size_t si = static_cast<size_t>(i);
            if (agents.stage[si] != 1) continue;
            const int px = mx + static_cast<int>(std::lround(
                (static_cast<double>(agents.lon[si]) - west) / dlon * mw));
            const int py = my + static_cast<int>(std::lround(
                (north - static_cast<double>(agents.lat[si])) / dlat * mh));
            if (agents.sex[si] == 1) cv.disc(px, py, 3, kWhite);
            else cv.ring(px, py, 3, kWhite);
            if (agents.vector_state[si] == static_cast<uint8_t>(VectorTransmissionState::INFECTIOUS))
                cv.ring(px, py, 6, kInfectious);
        }
    }

    // -- main map title and footer (legend + scale bar, below the map) -----
    {
        const std::string t1 = "Adult mosquitoes per km2 (brighter = more)";
        put_fit(cv, map_x0, body_top, map_avail_w, t1, kText, compact ? 1 : 2);
        const int fy = my + mh + 6;
        const int x = map_x0;
        const int ly = fy + (compact ? 14 : 22);
        const int rw = std::min(compact ? 150 : 260, map_avail_w / 2);
        for (int i = 0; i < rw; ++i) {
            const double t = static_cast<double>(i) / static_cast<double>(std::max(1, rw - 1));
            cv.fill_rect(x + i, ly, 1, 10, viridis(t));
        }
        cv.stroke_rect(x, ly, rw, 10, kText);
        for (int d = kDensLoDec; d <= kDensHiDec; ++d) {
            const double t = static_cast<double>(d - kDensLoDec) /
                             static_cast<double>(kDensHiDec - kDensLoDec);
            const std::string lab = fmt_decade(d);
            const int lx = x + static_cast<int>(std::lround(t * (rw - 1)));
            const int tw = text_w(lab, 1);
            const int bx = std::clamp(lx - tw / 2, x, x + rw - tw);
            cv.text(bx, ly + 13, lab, kTextDim, 1);
        }
        put_fit(cv, x, fy + 2, map_avail_w, "adults per km2 (log scale)", kTextDim, ks);
        // Empty cells: the basemap, shown as a swatch.
        const int sx = x + rw + 16;
        cv.fill_rect(sx, ly, 10, 10, kLandMuted);
        cv.stroke_rect(sx, ly, 10, 10, kText);
        cv.text(sx + 15, ly + 1, "no adults", kTextDim, 1);
        // Marks are explained only in the frames that draw them.
        std::string marks;
        if (mark_adults) marks = "dot = female, ring = male";
        if (mark_pools) marks += std::string(marks.empty() ? "" : "; ") + "square = pool (blue wet, sand dry)";
        const int mkx = x + text_w("adults per km2 (log scale)", ks) + 16;   // beside the legend title
        if (!marks.empty()) put_fit(cv, mkx, fy + 6, map_x0 + map_avail_w - mkx, marks, kText, 1);

        // Scale bar: whole kilometres (10 km when it fits), right-aligned.
        const double px_per_km = static_cast<double>(cell) * 1000.0 / res_m;
        const int km = scale_bar_km(px_per_km);
        const int len = static_cast<int>(std::lround(km * px_per_km));
        const int bar_x = map_x0 + map_avail_w - len - 4;
        const int bar_y = ly + 5;
        if (bar_x > sx + 90) {
            cv.line(bar_x, bar_y, bar_x + len, bar_y, kWhite);
            cv.line(bar_x, bar_y - 4, bar_x, bar_y + 4, kWhite);
            cv.line(bar_x + len, bar_y - 4, bar_x + len, bar_y + 4, kWhite);
            char sb[16];
            std::snprintf(sb, sizeof(sb), "%d km", km);
            cv.text(bar_x + len / 2 - text_w(sb, 1) / 2, ly + 13, sb, kText, 1);
        }
    }

    // -- breeding pools: per-cell counts, one linear pass ------------------
    const bool have_pools = pools != nullptr;
    if (have_pools) {
        ensure_pool_cells(pools->world(), std::max(1.0, pools->width_m()),
                          std::max(1.0, pools->height_m()), W, H);
        collect_pool_immatures(*pools);
        cell_pools.assign(n_cells, 0u);
        cell_wet.assign(n_cells, 0u);
        cell_imm.assign(n_cells, 0u);
        count_pools(pools->world());
    }

    // -- side map: share of pools that are wet, same extent (no zoom) ------
    int y_right = body_top;
    if (have_pools && !compact) {
        put_fit(cv, col_x, y_right, col_w, "Breeding pools: share wet", kText, 2);
        const int s = 220;               // box side (px)
        const int box_x = col_x;
        const int box_y = y_right + 24;
        const double c2 = std::min(static_cast<double>(s) / W, static_cast<double>(s) / H);
        const int mw2 = std::max(1, static_cast<int>(std::floor(c2 * W)));
        const int mh2 = std::max(1, static_cast<int>(std::floor(c2 * H)));
        const int m2x = box_x + (s - mw2) / 2;
        const int m2y = box_y + (s - mh2) / 2;
        auto x2 = [&](int c) { return m2x + static_cast<int>(std::lround(c2 * c)); };
        auto y2 = [&](int r) { return m2y + static_cast<int>(std::lround(c2 * r)); };
        paint_base(x2, y2);
        bool any_imm = false;
        for (int r = 0; r < H; ++r) {
            for (int c = 0; c < W; ++c) {
                const size_t idx = static_cast<size_t>(r) * static_cast<size_t>(W) +
                                   static_cast<size_t>(c);
                const uint32_t np = cell_pools[idx];
                if (np == 0) continue;
                const double wf = static_cast<double>(cell_wet[idx]) / static_cast<double>(np);
                const Color col = lerp(kSandDry, kWetBlue, wf);
                const int x0 = x2(c), x1 = x2(c + 1);
                const int y0 = y2(r), y1 = y2(r + 1);
                cv.fill_rect(x0, y0, std::max(1, x1 - x0), std::max(1, y1 - y0), col);
                if (cell_imm[idx] > 0) {
                    any_imm = true;
                    // Large cells get a 5 px dot; small cells one pixel, so a
                    // regular field of immatures does not turn into a grid.
                    if (c2 >= 6.0) {
                        cv.disc((x0 + x1) / 2, (y0 + y1) / 2, 2, kImmDot);
                    } else {
                        cv.blend((x0 + x1) / 2, (y0 + y1) / 2, kImmDot);
                    }
                }
            }
        }
        cv.stroke_rect(box_x, box_y, s, s, kPanelBorder);

        // Legend for this side map: only what is drawn in this frame.
        const int lx = box_x + s + 14;
        const int lw = col_w - s - 14;
        cv.text(lx, box_y, "share of pools", kTextDim, 1);
        cv.text(lx, box_y + 10, "that are wet", kTextDim, 1);
        const int ry = box_y + 30;
        for (int i = 0; i < lw - 10; ++i) {
            const double t = static_cast<double>(i) / static_cast<double>(std::max(1, lw - 11));
            cv.fill_rect(lx + i, ry, 1, 10, lerp(kSandDry, kWetBlue, t));
        }
        cv.stroke_rect(lx, ry, lw - 10, 10, kText);
        cv.text(lx, ry + 13, "dry", kText, 1);
        cv.text(lx + lw - 10 - text_w("wet", 1), ry + 13, "wet", kText, 1);
        if (any_imm) {
            const int iy = ry + 40;
            cv.disc(lx + 4, iy + 5, 3, kImmDot);
            cv.text(lx + 14, iy, "cell has pools with", kText, 1);
            cv.text(lx + 14, iy + 10, "immatures (eggs,", kText, 1);
            cv.text(lx + 14, iy + 20, "larvae or pupae)", kText, 1);
        }
        y_right = box_y + s + 8;
    }

    // -- right column: the day's numbers, population, weather ---------------
    int64_t eggs = 0, larvae = 0, pupae = 0;
    if (pools != nullptr) {
        eggs = static_cast<int64_t>(pools->bank().total_by_stage(AquaticStage::EGG));
        larvae = static_cast<int64_t>(pools->bank().total_by_stage(AquaticStage::LARVA));
        pupae = static_cast<int64_t>(pools->bank().total_by_stage(AquaticStage::PUPA));
    }
    // observe() runs AFTER engine.step() advanced current_date_ to the NEXT
    // day, so the day that was just simulated is current_date - 1.
    const std::string date = date_iso(engine.current_date() - std::chrono::days{1});
    char line[160];
    std::vector<std::pair<std::string, Color>> info;
    std::snprintf(line, sizeof(line), "%s  day %d of %d", date.c_str(), day_index,
                  std::max(day_index, total_days));
    info.emplace_back(line, kText);
    std::snprintf(line, sizeof(line), "females %s  males %s",
                  fmt_big(n_females).c_str(), fmt_big(n_males).c_str());
    info.emplace_back(line, kText);
    std::snprintf(line, sizeof(line), "infectious females %s",
                  fmt_big(n_infected).c_str());
    info.emplace_back(line, n_infected > 0 ? kInfectious : kText);
    std::snprintf(line, sizeof(line), "eggs %s  larvae %s",
                  fmt_big(eggs).c_str(), fmt_big(larvae).c_str());
    info.emplace_back(line, kText);
    std::snprintf(line, sizeof(line), "pupae %s", fmt_big(pupae).c_str());
    info.emplace_back(line, kText);
    if (have_pools) {
        std::snprintf(line, sizeof(line), "wet pools %s of %s",
                      fmt_big(pool_counts.wet).c_str(),
                      fmt_big(pool_counts.pools).c_str());
        info.emplace_back(line, kText);
        std::snprintf(line, sizeof(line), "pools with immatures %s",
                      fmt_big(pool_counts.with_imm).c_str());
        info.emplace_back(line, kText);
    }
    const int n_info = static_cast<int>(info.size());
    const int info_pitch = (ks == 2) ? 17 : 11;
    const int info_title = 26;
    const int info_h = info_title + n_info * info_pitch + 6;
    draw_panel_frame(cv, col_x, y_right, col_w, info_h, "Now");
    {
        int ty = y_right + info_title;
        for (const auto& [text, color] : info) {
            put_fit(cv, col_x + 8, ty, col_w - 16, text, color, ks);
            ty += info_pitch;
        }
    }

    const int charts_top = y_right + info_h + 8;
    const int charts_h = std::max(compact ? 120 : 200, height - 8 - charts_top);
    const int pop_h = std::max(compact ? 60 : 90, (charts_h - 8) / 2);
    const int forc_h = std::max(compact ? 60 : 90, charts_h - pop_h - 8);
    draw_population(cv, col_x, charts_top, col_w, pop_h, history, pop_lo_dec, pop_hi_dec, ks);

    // z (pluvial moisture), summarised over the pluvial cells.
    ensure_pluvial_mask(climate);
    const auto& z = coord.z_grid();
    const bool have_z = z.size() == n_cells;
    double z_lo = std::numeric_limits<double>::max();
    double z_hi = std::numeric_limits<double>::lowest();
    int z_cells = 0;
    if (have_z) {
        for (size_t idx = 0; idx < n_cells; ++idx) {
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
        const std::string sub = "Study area: " + aoi.slug +
                                "   one frame per simulated day   north is up   same area on both maps";
        put_fit(cv, kMargin, 30, width - 2 * kMargin, sub, kTextDim);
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
