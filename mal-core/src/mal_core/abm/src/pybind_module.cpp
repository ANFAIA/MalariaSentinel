// SPDX-License-Identifier: MIT
// pybind11_module.cpp — Python binding of the ABM state API (plan abm-state-api, P1a).
//
// Additive: nothing in the engine changes. The module builds an `Engine` from a
// plain Python dict (an AOI, an env NetCDF, and a scenario: pools, adults, people),
// runs it day by day and reads its state. Only the walking skeleton is here
// (S0a, S1): create, run_until, completed_days, read of mosquitos and people.
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <chrono>
#include <memory>
#include <stdexcept>
#include <string>

#include "engine.hpp"
#include "aoi.hpp"
#include "seeding.hpp"

namespace py = pybind11;
using namespace mal_abm_fast;

namespace {

template <class T>
T get(const py::dict& d, const char* k, T dflt) {
    return d.contains(k) ? d[k].cast<T>() : dflt;
}

GonotrophicState parse_state(const std::string& s) {
    if (s == "TENERAL") return GonotrophicState::TENERAL;
    if (s == "HOST_SEEKING") return GonotrophicState::HOST_SEEKING;
    if (s == "GRAVID") return GonotrophicState::GRAVID;
    if (s == "RESTING") return GonotrophicState::RESTING;
    if (s == "BLOOD_FED") return GonotrophicState::BLOOD_FED;
    if (s == "MATE_SEEKING") return GonotrophicState::MATE_SEEKING;
    throw std::invalid_argument("unknown gonotrophic state: " + s);
}

const char* state_name(uint8_t s) {
    switch (static_cast<GonotrophicState>(s)) {
        case GonotrophicState::TENERAL: return "TENERAL";
        case GonotrophicState::MATE_SEEKING: return "MATE_SEEKING";
        case GonotrophicState::HOST_SEEKING: return "HOST_SEEKING";
        case GonotrophicState::HOST_APPROACH: return "HOST_APPROACH";
        case GonotrophicState::PROBING: return "PROBING";
        case GonotrophicState::BLOOD_FED: return "BLOOD_FED";
        case GonotrophicState::RESTING: return "RESTING";
        case GonotrophicState::EGG_MATURING: return "EGG_MATURING";
        case GonotrophicState::GRAVID: return "GRAVID";
        case GonotrophicState::OVIPOSITION_SEEKING: return "OVIPOSITION_SEEKING";
        case GonotrophicState::OVIPOSITING: return "OVIPOSITING";
    }
    return "?";
}

struct Handle {
    std::unique_ptr<Engine> engine;
    std::chrono::sys_days start;
    int32_t max_days = 0;

    int completed() const { return (engine->current_date() - start).count(); }

    void run_until(int day) {
        if (day < completed()) {
            throw std::invalid_argument("day already passed");
        }
        const int target = std::min(day, max_days);
        while (completed() < target) engine->step();
    }
};

std::unique_ptr<Handle> create_engine(const py::dict& spec) {
    AOI aoi;
    const auto bbox = spec["bbox"].cast<std::vector<double>>();   // west, south, east, north
    aoi.west = bbox.at(0); aoi.south = bbox.at(1); aoi.east = bbox.at(2); aoi.north = bbox.at(3);
    aoi.crs = "EPSG:4326";
    aoi.slug = get<std::string>(spec, "slug", "state-api");
    aoi.resolution_m = get<int>(spec, "resolution_m", 1000);
    aoi.scale = "regional";

    auto sc = std::make_shared<ScenarioSpec>();
    sc->id = aoi.slug;
    sc->mode = "report";
    sc->seed = spec["seed"].cast<uint64_t>();
    sc->days = spec["days"].cast<int>();
    sc->z_fixed = get<double>(spec, "z_fixed", 1.0);
    uint32_t pid = 0;
    for (auto item : get<py::list>(spec, "pools", py::list())) {
        auto p = item.cast<py::dict>();
        ScenarioPool pool;
        pool.id = pid++;
        pool.x = p["x"].cast<double>();
        pool.y = p["y"].cast<double>();
        pool.area_m2 = get<double>(p, "area_m2", 100.0);
        pool.xi = 0.0;
        pool.type = PoolType::Open;
        sc->pools.push_back(pool);
    }
    for (auto item : get<py::list>(spec, "adults", py::list())) {
        auto a = item.cast<py::dict>();
        ScenarioAgent ag;
        ag.x = a["x"].cast<double>();
        ag.y = a["y"].cast<double>();
        ag.sex = get<std::string>(a, "sex", "female") == "male" ? AdultSex::MALE : AdultSex::FEMALE;
        ag.state = parse_state(get<std::string>(a, "state", "HOST_SEEKING"));
        ag.age_days = get<int>(a, "age_days", 0);
        sc->agents.push_back(ag);
    }
    for (auto item : get<py::list>(spec, "people", py::list())) {
        auto h = item.cast<py::dict>();
        ScenarioHuman hs;
        hs.x = h["x"].cast<double>();
        hs.y = h["y"].cast<double>();
        sc->humans.push_back(hs);
    }
    SeedingConfig cfg;
    cfg.mode = SeedingMode::SCENARIO;
    cfg.scenario = sc;

    const auto start = std::chrono::sys_days{std::chrono::year{get<int>(spec, "year", 2024)} /
                                             std::chrono::month{static_cast<unsigned>(get<int>(spec, "month", 1))} /
                                             std::chrono::day{1}};
    Prng rng(sc->seed);
    auto h = std::make_unique<Handle>();
    h->start = start;
    h->max_days = sc->days;
    h->engine = std::make_unique<Engine>(aoi, spec["env_path"].cast<std::string>(), rng, start, 0, cfg,
                                         get<std::string>(spec, "hosts_path", ""), "", TransmissionParams{},
                                         PoolRunOptions{sc->seed, ""});
    h->engine->set_heuristic_mode(HeuristicMode::ORACLE);
    return h;
}

py::list read_mosquitos(const Handle& h) {
    const MosquitoSoA& s = h.engine->submodel().soa();
    const AOI& aoi = h.engine->aoi();
    py::list out;
    for (int64_t i = 0; i < s.n_alive; ++i) {
        if (s.stage[i] != 1) continue;                      // adults only
        py::dict m;
        m["id"] = s.uid[i];
        m["sex"] = s.sex[i] == 1 ? "female" : "male";
        m["pos_x_m"] = static_cast<double>(s.pos_x[i]);
        m["pos_y_m"] = static_cast<double>(s.pos_y[i]);
        int32_t r = 0, c = 0;
        xy_to_cell(aoi, s.pos_x[i], s.pos_y[i], r, c);
        m["cell"] = py::make_tuple(r, c);
        m["age_days"] = h.completed() - static_cast<int>(s.born_day[i]);
        m["gonotrophic_state"] = state_name(s.gonotrophic_state[i]);
        m["days_in_state"] = static_cast<int>(s.gonotrophic_timer[i]);
        if (s.sex[i] == 1) {
            m["swarm_status"] = py::none();
            m["swarm_site_id"] = py::none();
            m["inseminated"] = s.inseminated[i] != 0;
        } else {
            const int32_t site = s.swarm_site_id[i];
            m["swarm_status"] = site >= 0 ? "en sitio" : (site == kSwarmSitePending ? "pendiente" : "suelto");
            m["swarm_site_id"] = site >= 0 ? py::cast(site) : py::none();
            m["inseminated"] = py::none();
        }
        out.append(m);
    }
    return out;
}

py::list read_people(const Handle& h) {
    py::list out;
    const HumanCompartmentGrid* g = h.engine->human_population();
    if (!g) return out;
    const HumanSoA& s = g->people();
    for (size_t i = 0; i < s.size(); ++i) {
        py::dict p;
        p["id"] = s.human_id[i];
        p["pos_x_m"] = static_cast<double>(s.cur_x[i]);
        p["pos_y_m"] = static_cast<double>(s.cur_y[i]);
        p["state"] = static_cast<int>(s.state[i]);
        out.append(p);
    }
    return out;
}

// Raw columns of the adult SoA, as the engine stores them (no derived fields): the
// independent oracle the tests compare the state reading against.
py::dict raw_adult_columns(const Handle& h) {
    const MosquitoSoA& s = h.engine->submodel().soa();
    py::list uid, sex, x, y, row, col, age, gstate, timer, site, insem;
    for (int64_t i = 0; i < s.n_alive; ++i) {
        if (s.stage[i] != 1) continue;
        uid.append(s.uid[i]); sex.append(static_cast<int>(s.sex[i]));
        x.append(static_cast<double>(s.pos_x[i])); y.append(static_cast<double>(s.pos_y[i]));
        row.append(static_cast<int>(s.row[i])); col.append(static_cast<int>(s.col[i]));
        age.append(static_cast<int>(s.born_day[i]));
        timer.append(static_cast<int>(s.gonotrophic_timer[i])); site.append(static_cast<int>(s.swarm_site_id[i])); insem.append(static_cast<int>(s.inseminated[i])); gstate.append(state_name(s.gonotrophic_state[i]));
    }
    py::dict d;
    d["uid"] = uid; d["sex"] = sex; d["x"] = x; d["y"] = y; d["row"] = row; d["col"] = col;
    d["age"] = age; d["gstate"] = gstate; d["timer"] = timer; d["site"] = site; d["insem"] = insem;
    return d;
}

}  // namespace

PYBIND11_MODULE(mal_abm_state, m) {
    m.doc() = "State API of the ABM (plan abm-state-api). Walking skeleton: S0a, S1.";
    py::class_<Handle>(m, "Engine")
        .def("run_until", &Handle::run_until, py::arg("day"), py::call_guard<py::gil_scoped_release>())
        .def("completed_days", &Handle::completed)
        .def("read_mosquitos", [](const Handle& h) { return read_mosquitos(h); })
        .def("raw_adult_columns", [](const Handle& h) { return raw_adult_columns(h); })
        .def("read_people", [](const Handle& h) { return read_people(h); })
        // Oracle for tests: the engine's own counters, read by another path than read_mosquitos.
        .def("engine_reference", [](const Handle& h) {
            py::dict d;
            d["completed_days"] = h.completed();
            d["adults_alive"] = h.engine->last_day_stats().n_adults;
            return d;
        });
    m.def("create_engine", &create_engine, py::arg("spec"));
}
