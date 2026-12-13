// SPDX-License-Identifier: MIT
// state_read.cpp — the readings of the state API: individuals, pools, cohorts, swarms, statistics, the
// per-cell consumers (density grid, animation frame, debug view). Plain C++ (no pybind11): every reader
// returns JSON (a list of objects, one per entity). A cell is the array [row, col].
#include <cmath>
#include <filesystem>
#include <map>
#include <set>

#include <algorithm>

#include "mal_abm_fast/climate.hpp"
#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/coordinator.hpp"
#include "mal_abm_fast/debug_parquet_writer.hpp"
#include "mal_abm_fast/habitat_availability.hpp"
#include "mal_abm_fast/state_api.hpp"
#include "mal_abm_fast/state_view.hpp"
#include "mal_abm_fast/transmission.hpp"
#include "state_internal.hpp"

namespace mal_abm_fast::state {

// Public vocabulary of the gonotrophic state (the API reading and the editing orders).
const char* public_state(uint8_t s) {
    static const char* n[] = {"teneral", "mate_seeking", "host_seeking", "host_approach", "probing", "fed",
                              "resting", "egg_maturing", "gravid", "oviposition_seeking", "ovipositing"};
    return s < 11 ? n[s] : "?";
}

// Cell of a position under the API's definition (plan §2): origin SW, x east, y north;
// north and west borders belong to the cell, south and east do not.
Json api_cell(const AOI& aoi, double x, double y) {
    int32_t r = 0, c = 0;
    xy_to_cell(aoi, x, y, r, c);               // the single definition (aoi.hpp)
    return Json::array({r, c});
}

Json read_mosquitos(Handle& h) {
    h.guard_readable();
    const MosquitoSoA& s = h.engine->submodel().soa();
    const AOI& aoi = h.engine->aoi();
    Json out = Json::array();
    for (int64_t i = 0; i < s.n_alive; ++i) {
        if (s.stage[i] != 1) continue;                      // adults only
        Json m = Json::object();
        m["id"] = s.uid[i];
        m["sex"] = s.sex[i] == 1 ? "female" : "male";
        m["pos_x_m"] = static_cast<double>(s.pos_x[i]);
        m["pos_y_m"] = static_cast<double>(s.pos_y[i]);
        m["cell"] = api_cell(aoi, s.pos_x[i], s.pos_y[i]);
        m["age_days"] = h.completed() - static_cast<int>(s.born_day[i]);
        m["gonotrophic_state"] = public_state(s.gonotrophic_state[i]);
        m["days_in_state"] = static_cast<int>(s.gonotrophic_timer[i]);
        m["cycles_completed"] = static_cast<int>(s.gonotrophic_cycles[i]);
        m["infection_state"] = s.vector_state[i] == 2 ? "infeccioso" : (s.vector_state[i] == 1 ? "expuesto" : "susceptible");
        m["incubation_progress"] = static_cast<double>(s.parasite_eip_progress[i]);
        if (s.target_pool_id[i] == kNoPool) m["destination_pool"] = nullptr;
        else m["destination_pool"] = static_cast<int64_t>(s.target_pool_id[i]);
        if (s.sex[i] == 1) {
            m["swarm_status"] = nullptr;
            m["swarm_site_id"] = nullptr;
            m["inseminated"] = s.inseminated[i] != 0;
            m["nights_uninseminated"] = static_cast<int>(s.nights_uninseminated[i]);
        } else {
            const int32_t site = s.swarm_site_id[i];
            m["swarm_status"] = site >= 0 ? "en sitio" : (site == kSwarmSitePending ? "pendiente" : "suelto");
            if (site >= 0) m["swarm_site_id"] = site; else m["swarm_site_id"] = nullptr;
            m["inseminated"] = nullptr;
            m["nights_uninseminated"] = nullptr;
        }
        out.push_back(std::move(m));
    }
    return out;
}

Json read_people(Handle& h) {
    h.guard_readable();
    Json out = Json::array();
    const HumanCompartmentGrid* g = h.engine->human_population();
    if (!g) return out;
    const HumanSoA& s = g->people();
    for (size_t i = 0; i < s.size(); ++i) {
        Json p = Json::object();
        p["id"] = s.human_id[i];
        p["pos_x_m"] = static_cast<double>(s.cur_x[i]);
        p["pos_y_m"] = static_cast<double>(s.cur_y[i]);
        static const char* pn[] = {"susceptible", "expuesto", "infeccioso", "recuperado"};
        const uint8_t st = s.state[i];
        p["state"] = pn[st < 4 ? st : 0];
        if (st == 0) p["days_left"] = nullptr; else p["days_left"] = static_cast<int>(s.timer[i]);
        p["sex"] = s.male[i] ? "male" : "female";
        p["home_x_m"] = static_cast<double>(s.home_x[i]);
        p["home_y_m"] = static_cast<double>(s.home_y[i]);
        {
            const int32_t W = h.engine->aoi().cells_per_side();
            p["home_cell"] = Json::array({s.cell_id[i] / W, s.cell_id[i] % W});
            p["cell"] = api_cell(h.engine->aoi(), s.cur_x[i], s.cur_y[i]);
        }
        out.push_back(std::move(p));
    }
    return out;
}

Json read_bites(Handle& h, int day) {
    h.guard_readable();
    // The bites are those of the last completed day only (plan S15b).
    if (day >= 0 && day != h.completed()) refuse("DAY_UNAVAILABLE", "that day is no longer available");
    Json out = Json::array();
    for (const auto& e : h.engine->submodel().bite_ledger().events_today()) {
        Json b = Json::object();
        b["mosquito"] = e.mosquito_uid;
        if (e.human_id >= 0) b["person"] = e.human_id; else b["person"] = "animal";
        b["day_phase"] = static_cast<int>(e.phase);
        b["cell"] = Json::array({e.row, e.col});
        b["pos_x_m"] = static_cast<double>(e.x);
        b["pos_y_m"] = static_cast<double>(e.y);
        b["exposed"] = e.new_infection;
        out.push_back(std::move(b));
    }
    return out;
}

Json read_pools(Handle& h) {
    h.guard_readable();
    Json out = Json::array();
    const PoolRuntime* pr = h.engine->pools();
    if (!pr) return out;
    const IPoolWorld& w = pr->world();
    static const char* tn[] = {"open", "crop", "urban", "surface", "wetland"};
    for (size_t i = 0; i < w.size(); ++i) {
        const Pool& p = w.pool(static_cast<uint32_t>(i));
        if (static_cast<const PoolWorld&>(w).removed(p.id)) continue;
        Json d = Json::object();
        d["id"] = static_cast<int64_t>(p.id);
        d["pos_x_m"] = static_cast<double>(p.x);
        d["pos_y_m"] = static_cast<double>(p.y);
        // The cell the pool is indexed by (the grid of the environment), with the same row and column as the cell of
        // its position: the pool is read where the registry keeps it.
        d["cell"] = Json::array({static_cast<int64_t>(p.cell / static_cast<uint32_t>(pr->grid_w())),
                                 static_cast<int64_t>(p.cell % static_cast<uint32_t>(pr->grid_w()))});
        d["area_m2"] = static_cast<double>(p.area_m2);
        d["type"] = p.xi == 0.0f ? "permanent" : "temporary";
        d["habitat"] = tn[static_cast<int>(p.type)];
        d["wet"] = w.is_wet(p.id);
        d["dry_streak_days"] = w.dry_streak_days(p.id);
        d["eggs"] = static_cast<int64_t>(pr->bank().count_by_stage(p.id, AquaticStage::EGG));
        d["larvae"] = static_cast<int64_t>(pr->bank().count_by_stage(p.id, AquaticStage::LARVA));
        d["pupae"] = static_cast<int64_t>(pr->bank().count_by_stage(p.id, AquaticStage::PUPA));
        out.push_back(std::move(d));
    }
    return out;
}

Json read_cohorts(Handle& h) {
    h.guard_readable();
    Json out = Json::array();
    const PoolRuntime* pr = h.engine->pools();
    if (!pr) return out;
    static const char* sn[] = {"huevo", "larva", "pupa"};
    const_cast<PoolRuntime*>(pr)->bank().assign_uids();
    for (const auto& c : pr->bank().subcohorts()) {
        const int64_t id = static_cast<int64_t>(c.uid);
        if (c.count <= 0) continue;
        Json d = Json::object();
        d["id"] = id;
        d["pool"] = static_cast<int64_t>(c.pool_id);
        d["arrival_day"] = c.arrival_day;
        d["stage"] = sn[static_cast<int>(c.stage)];
        d["instar"] = static_cast<int>(c.instar);
        d["n"] = c.count;
        out.push_back(std::move(d));
    }
    return out;
}

Json read_swarms(Handle& h) {
    h.guard_readable();
    Json out = Json::array();
    const SwarmSiteField* f = h.engine->submodel().swarm_field();
    if (!f) return out;
    const MosquitoSoA& s = h.engine->submodel().soa();
    const auto& caps = h.engine->submodel().swarm_capacities();
    const auto& sites = f->sites();
    for (size_t k = 0; k < sites.size(); ++k) {
        int64_t occ = 0;
        for (int64_t i = 0; i < s.n_alive; ++i)
            if (s.stage[i] == 1 && s.sex[i] == 0 && s.swarm_site_id[i] == sites[k].id) ++occ;
        Json d = Json::object();
        d["id"] = sites[k].id;
        d["pos_x_m"] = sites[k].x_m;
        d["pos_y_m"] = sites[k].y_m;
        d["cell"] = api_cell(h.engine->aoi(), sites[k].x_m, sites[k].y_m);
        d["capacity"] = k < caps.size() ? caps[k] : static_cast<int64_t>(0);
        d["occupancy"] = occ;
        out.push_back(std::move(d));
    }
    return out;
}

Json read_stats(Handle& h) {
    h.guard_readable();
    Json out = Json::array();
    for (const auto& r : h.history) {
        Json d = Json::object();
        d["day"] = r.day; d["adults"] = r.adults; d["births"] = r.births; d["deaths"] = r.deaths;
        d["immatures_total"] = r.immatures; d["people_bitten"] = r.bitten;
        Json pbs = Json::object();
        for (const auto& kv : r.pbs) pbs[kv.first] = kv.second;
        d["people_by_state"] = std::move(pbs);
        out.push_back(std::move(d));
    }
    return out;
}

// ---- Weather of the completed day (the "Weather" panel and the moisture of the GIF, viz.cpp) ----------------
// Land: the static habitat planes with a signal, minus the ocean fill of air_temp_c (a 0.0 block of at least 1 % of
// the grid); when that leaves less than 1 % of the grid, the whole grid (the GIF's rule). Pluvial cells: a cell
// where a non-persistent habitat type has a potential above 0. Moisture z: the mean over the pluvial cells, in [0,1].
// A value is `null` when the grid does not carry it (the GIF prints "n/a").
namespace {

struct WeatherNow {
    Json rain_mm, temperature_c, moisture_z;
};

std::vector<uint8_t> land_mask(const ClimateEngine& c) {
    const size_t n = static_cast<size_t>(c.h()) * static_cast<size_t>(c.w());
    const size_t need = std::max<size_t>(1, n / 100);
    const std::vector<float>* planes[] = {&c.jrc_persistent(), &c.lc_built(), &c.lc_wetland(),
                                          &c.lc_open_plus_water(), &c.lc_crop()};
    std::vector<uint8_t> land(n, 0);
    for (const auto* p : planes) {
        if (p->size() != n) continue;
        for (size_t i = 0; i < n; ++i) if ((*p)[i] > 0.0f) land[i] = 1;   // any plane with a signal
    }
    const auto& temp = c.temp_d();
    if (temp.size() == n) {
        size_t zeros = 0;
        for (size_t i = 0; i < n; ++i) if (temp[i] == 0.0f) ++zeros;
        if (zeros >= need)
            for (size_t i = 0; i < n; ++i) if (temp[i] == 0.0f) land[i] = 0;
    }
    size_t cells = 0;
    for (uint8_t v : land) cells += v;
    if (cells < need) std::fill(land.begin(), land.end(), uint8_t{1});
    return land;
}

std::vector<uint8_t> pluvial_mask(const ClimateEngine& c) {
    const size_t n = static_cast<size_t>(c.h()) * static_cast<size_t>(c.w());
    std::vector<uint8_t> pluvial(n, 0);
    const auto& persistent = load_config().habitat_types.persistent_zone;
    for (int32_t r = 0; r < c.h(); ++r)
        for (int32_t k = 0; k < c.w(); ++k) {
            const auto hh = habitat_potential(c.habitat_features_at(r, k));
            for (size_t g = 0; g < kNumZoneId; ++g)
                if (!persistent[g] && hh[g] > 0.0f) { pluvial[static_cast<size_t>(r) * c.w() + k] = 1; break; }
        }
    return pluvial;
}

// The mean of the finite values of `v` over the cells of `mask` (null when there is none or the grid is short).
Json masked_mean(const std::vector<float>& v, const std::vector<uint8_t>& mask, bool clamp01) {
    if (v.size() != mask.size()) return Json(nullptr);
    double sum = 0.0;
    size_t k = 0;
    for (size_t i = 0; i < v.size(); ++i) {
        if (!mask[i] || !std::isfinite(v[i])) continue;
        sum += clamp01 ? std::clamp(static_cast<double>(v[i]), 0.0, 1.0) : static_cast<double>(v[i]);
        ++k;
    }
    return k == 0 ? Json(nullptr) : Json(sum / static_cast<double>(k));
}

WeatherNow weather_now(const Engine& e) {
    const ClimateEngine& c = e.climate();
    const auto land = land_mask(c);
    WeatherNow w;
    w.rain_mm = masked_mean(c.rain_daily(), land, false);
    w.temperature_c = masked_mean(c.temp_d(), land, false);
    w.moisture_z = masked_mean(e.coordinator().z_grid(), pluvial_mask(c), true);
    return w;
}

}  // namespace

// The human and vector compartments of the completed day (the SEIR panel, the infectious vectors) and the bites of
// that day. `null` when the run has no transmission model. The model numbers its days from 0: day D is recorded as D-1.
Json transmission_now(Handle& h) {
    const TransmissionModel* tx = h.engine->transmission();
    if (tx == nullptr) return Json(nullptr);
    TransmissionDailyStats s{};
    for (const auto& r : tx->history()) if (r.day + 1 == h.completed()) s = r;
    Json t = Json::object();
    t["human_s"] = s.human_s; t["human_e"] = s.human_e; t["human_i"] = s.human_i; t["human_r"] = s.human_r;
    t["vector_i"] = s.vector_i;
    t["bites"] = static_cast<int64_t>(h.engine->submodel().bite_ledger().events_today().size());
    return t;
}

// The summary of the day the interface shows ("Now" panel of the GIF, viz.cpp): the adults by sex and the infectious
// ones (count_frame, as the GIF), the aquatic stages (total_by_stage of the bank) and the pool counts (wet, with
// immatures: a sub-cohort with count > 0, as collect_pool_immatures). `day` is the number of completed days the
// numbers describe. A pool taken away by an edit (removed) is not counted: the GIF has no removal.
Json read_summary(Handle& h) {
    h.guard_readable();
    const ClimateEngine& c = h.engine->climate();
    const FrameCounts f = count_frame(read_adult_views(*h.engine), c.h(), c.w());
    int64_t eggs = 0, larvae = 0, pupae = 0, pools_total = 0, pools_wet = 0, pools_imm = 0;
    if (const PoolRuntime* pr = h.engine->pools()) {
        const auto& bank = pr->bank();
        eggs = static_cast<int64_t>(bank.total_by_stage(AquaticStage::EGG));
        larvae = static_cast<int64_t>(bank.total_by_stage(AquaticStage::LARVA));
        pupae = static_cast<int64_t>(bank.total_by_stage(AquaticStage::PUPA));
        const IPoolWorld& w = pr->world();
        const PoolWorld& pw = static_cast<const PoolWorld&>(w);
        std::vector<uint8_t> imm(w.size(), 0);
        for (const auto& sc : bank.subcohorts())
            if (sc.count > 0 && sc.pool_id < imm.size()) imm[sc.pool_id] = 1;
        for (size_t i = 0; i < w.size(); ++i) {
            const uint32_t id = static_cast<uint32_t>(i);
            if (pw.removed(id)) continue;
            ++pools_total;
            if (w.is_wet(id)) ++pools_wet;
            if (imm[i]) ++pools_imm;
        }
    }
    Json out = Json::object();
    out["day"] = h.completed();
    out["females"] = static_cast<int64_t>(f.n_females);
    out["males"] = static_cast<int64_t>(f.n_males);
    out["infectious"] = static_cast<int64_t>(f.n_infected);
    out["eggs"] = eggs; out["larvae"] = larvae; out["pupae"] = pupae;
    out["wet_pools"] = pools_wet;
    out["pools"] = pools_total;
    out["pools_with_immatures"] = pools_imm;
    // Weather of the completed day and transmission (plan abm-en-directo, F3; the panels of the GIF, viz.cpp).
    const WeatherNow wn = weather_now(*h.engine);
    out["rain_mm"] = wn.rain_mm;
    out["temperature_c"] = wn.temperature_c;
    out["moisture_z"] = wn.moisture_z;
    out["transmission"] = transmission_now(h);
    // Plan abm-en-directo L36/L46 (F5): the people are part of the population the edits leave unchanged.
    const HumanCompartmentGrid* people = h.engine->human_population();
    out["people"] = people ? static_cast<int64_t>(people->people().size()) : int64_t{0};
    return out;
}

// Reading by kind: one entry point for the single read, the read by cells and the marks.
Json read_kind(Handle& h, const std::string& kind) {
    if (kind == "mosquito") return read_mosquitos(h);
    if (kind == "persona") return read_people(h);
    if (kind == "picadura") return read_bites(h, -1);
    if (kind == "charca") return read_pools(h);
    if (kind == "cohorte") return read_cohorts(h);
    if (kind == "enjambre") return read_swarms(h);
    if (kind == "estadistica") return read_stats(h);
    refuse("NOT_IMPLEMENTED", "read(" + kind + ")");
}

Json read_one(Handle& h, const std::string& kind, int64_t id) {
    for (const Json& d : read_kind(h, kind))
        if (d["id"].get<int64_t>() == id) return d;
    refuse("NOT_FOUND", "");
}

// A cell given by a caller: an array of two integers.
std::pair<int, int> cell_of_json(const Json& c) {
    if (!c.is_array() || c.size() != 2 || !c[0].is_number_integer() || !c[1].is_number_integer())
        refuse("WRONG_TYPE", "a cell is [row, column]");
    return {c[0].get<int>(), c[1].get<int>()};
}

// The entities of a kind that sit in any of the cells (each once). A cell outside the map is refused.
Json read_in_cells(Handle& h, const std::string& kind, const Json& cells) {
    const AOI& aoi = h.engine->aoi();
    const int32_t rows = cells_per_side_h(aoi), cols = aoi.cells_per_side();
    std::set<std::pair<int, int>> wanted;
    if (!cells.is_array()) refuse("WRONG_TYPE", "cells is a list of cells");
    for (const Json& c : cells) {
        const auto rc = cell_of_json(c);
        if (rc.first < 0 || rc.first >= rows || rc.second < 0 || rc.second >= cols) refuse("OUT_OF_MAP", "fuera del mapa");
        wanted.insert(rc);
    }
    std::set<int64_t> seen;
    Json out = Json::array();
    for (const Json& d : read_kind(h, kind)) {
        const auto rc = cell_of_json(d["cell"]);
        if (wanted.count(rc) && seen.insert(d["id"].get<int64_t>()).second) out.push_back(d);
    }
    return out;
}

// What a reader must say about the state it read: a broken engine, or statistics with no day yet.
Json read_mark(Handle& h, const std::string& kind) {
    if (h.broken) return Json("fallido durante el día " + std::to_string(h.broken_day));
    if (kind == "estadistica" && h.completed() == 0) return Json("sin días");
    return Json(nullptr);
}

Json read_density_grid(Handle& h) {
    // The engine's own per-cell adult counts (the grid the state COG and the outbreak gate read).
    h.guard_idle();
    Json out = Json::array();
    for (const auto& t : h.engine->submodel().adult_density_by_cell(h.engine->aoi()))
        out.push_back(Json::array({std::get<0>(t), std::get<1>(t), std::get<2>(t)}));
    return out;
}

Json grid_shape(Handle& h) {
    const AOI& a = h.engine->aoi();
    return Json::array({cells_per_side_h(a), a.cells_per_side()});
}

// ---- Consumers (plan P2): the debug view and the animation frame, read through the shared state view.
Json debug_view(Handle& h) {
    h.guard_idle();
    const auto dir = std::filesystem::temp_directory_path() / ("abm_state_debug_" + std::to_string(reinterpret_cast<uintptr_t>(&h)));
    std::filesystem::create_directories(dir);
    DebugParquetWriter w((dir / "view").string());
    w.record_day(*h.engine, h.completed());
    Json out = Json::object();
    Json paths = Json::array();
    for (const auto& p : w.finish()) paths.push_back(p);
    out["paths"] = std::move(paths);
    return out;
}

Json animation_frame(Handle& h) {
    h.guard_idle();
    const ClimateEngine& c = h.engine->climate();
    const FrameCounts f = count_frame(read_adult_views(*h.engine), c.h(), c.w());
    Json out = Json::object();
    out["n_females"] = f.n_females; out["n_males"] = f.n_males; out["n_infected"] = f.n_infected;
    Json cells = Json::array();
    for (int32_t r = 0; r < f.h; ++r)
        for (int32_t k = 0; k < f.w; ++k) {
            const uint32_t n = f.cell_adults[static_cast<size_t>(r) * f.w + k];
            if (n) cells.push_back(Json::array({r, k, n}));
        }
    out["cells"] = std::move(cells);
    return out;
}

// The two consumers as they read before the migration: straight from the engine's arrays.
// Kept only as the reference that S25 compares against; retired with it.
Json legacy_consumers(Handle& h) {
    h.guard_idle();
    const MosquitoSoA& soa = h.engine->submodel().agents();
    const AOI& aoi = h.engine->aoi();
    const ClimateEngine& c = h.engine->climate();
    Json rows = Json::array();
    int64_t nf = 0, nm = 0, ni = 0;
    std::map<std::pair<int, int>, int> cells;
    for (int64_t i = 0; i < soa.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa.stage[si] != 1) continue;
        float x = si < soa.pos_x.size() ? soa.pos_x[si] : std::nanf("");
        float y = si < soa.pos_y.size() ? soa.pos_y[si] : std::nanf("");
        if (std::isnan(x) || std::isnan(y)) {
            const XY xy = lonlat_to_xy(aoi, soa.lon[si], soa.lat[si]);
            x = static_cast<float>(xy.x); y = static_cast<float>(xy.y);
        }
        rows.push_back(Json::array({soa.uid[si], int(soa.sex[si]), x, y, int(soa.row[si]), int(soa.col[si]),
                                    int(soa.stage_age[si]), public_state(soa.gonotrophic_state[si]),
                                    int(soa.swarm_site_id[si]), int(soa.inseminated[si]), int(soa.nights_uninseminated[si])}));
        if (soa.sex[si] == 1) ++nf; else ++nm;
        if (soa.vector_state[si] == static_cast<uint8_t>(VectorTransmissionState::INFECTIOUS)) ++ni;
        const int r = std::clamp<int>(soa.row[si], 0, c.h() - 1), k = std::clamp<int>(soa.col[si], 0, c.w() - 1);
        ++cells[{r, k}];
    }
    Json out = Json::object();
    out["rows"] = std::move(rows); out["n_females"] = nf; out["n_males"] = nm; out["n_infected"] = ni;
    Json cl = Json::array();
    for (const auto& kv : cells) cl.push_back(Json::array({kv.first.first, kv.first.second, kv.second}));
    out["cells"] = std::move(cl);
    return out;
}

}  // namespace mal_abm_fast::state
