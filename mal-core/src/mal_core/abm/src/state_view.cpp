// SPDX-License-Identifier: MIT
#include "mal_abm_fast/state_view.hpp"

#include <algorithm>
#include <cmath>

#include "mal_abm_fast/aoi.hpp"
#include "mal_abm_fast/engine.hpp"

namespace mal_abm_fast {

std::vector<AdultView> read_adult_views(const Engine& engine) {
    const AOI& aoi = engine.aoi();
    const MosquitoSoA& soa = engine.submodel().agents();
    std::vector<AdultView> out;
    out.reserve(static_cast<size_t>(std::max<int64_t>(0, soa.n_alive)));
    for (int64_t i = 0; i < soa.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa.stage[si] != 1) continue;
        AdultView v;
        v.uid = soa.uid[si];
        v.sex = soa.sex[si];
        float x = si < soa.pos_x.size() ? soa.pos_x[si] : std::nanf("");
        float y = si < soa.pos_y.size() ? soa.pos_y[si] : std::nanf("");
        if (std::isnan(x) || std::isnan(y)) {
            const XY xy = lonlat_to_xy(aoi, soa.lon[si], soa.lat[si]);
            x = static_cast<float>(xy.x);
            y = static_cast<float>(xy.y);
        }
        v.x_m = x; v.y_m = y;
        v.lon = soa.lon[si]; v.lat = soa.lat[si];
        v.row = soa.row[si]; v.col = soa.col[si];
        v.stage_age = soa.stage_age[si];
        v.born_day = si < soa.born_day.size() ? soa.born_day[si] : 0;
        v.gonotrophic_state = soa.gonotrophic_state[si];
        v.vector_state = soa.vector_state[si];
        v.cascade_stage = si < soa.cascade_stage.size() ? soa.cascade_stage[si] : 0;
        v.swarm_site_id = soa.swarm_site_id[si];
        v.inseminated = soa.inseminated[si];
        v.nights_uninseminated = soa.nights_uninseminated[si];
        v.target_pool = soa.target_pool_id[si];
        out.push_back(v);
    }
    return out;
}

std::vector<PersonView> read_person_views(const Engine& engine) {
    std::vector<PersonView> out;
    const HumanCompartmentGrid* hg = engine.human_population();
    if (hg == nullptr) return out;
    const HumanSoA& p = hg->people();
    out.reserve(p.size());
    for (size_t i = 0; i < p.size(); ++i) {
        PersonView v;
        v.human_id = p.human_id[i];
        v.cell_id = p.cell_id[i];
        v.x_m = p.cur_x[i]; v.y_m = p.cur_y[i];
        v.state = p.state[i];
        v.timer = p.timer[i];
        out.push_back(v);
    }
    return out;
}

FrameCounts count_frame(const std::vector<AdultView>& adults, int32_t h, int32_t w) {
    FrameCounts f;
    f.h = h; f.w = w;
    f.cell_adults.assign(static_cast<size_t>(std::max(0, h)) * static_cast<size_t>(std::max(0, w)), 0u);
    constexpr uint8_t kInfectious = 2;   // VectorTransmissionState::INFECTIOUS
    for (const AdultView& a : adults) {
        if (a.sex == 1) ++f.n_females; else ++f.n_males;
        if (a.vector_state == kInfectious) ++f.n_infected;
        if (h > 0 && w > 0) {
            const int32_t r = std::clamp<int32_t>(a.row, 0, h - 1);
            const int32_t c = std::clamp<int32_t>(a.col, 0, w - 1);
            ++f.cell_adults[static_cast<size_t>(r) * static_cast<size_t>(w) + static_cast<size_t>(c)];
        }
    }
    return f;
}

}  // namespace mal_abm_fast
