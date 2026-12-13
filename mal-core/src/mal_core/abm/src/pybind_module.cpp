// SPDX-License-Identifier: MIT
// pybind11_module.cpp — Python binding of the ABM state API (plan abm-state-api, P1a).
//
// Additive: nothing in the engine changes. The module builds an `Engine` from a
// plain Python dict (an AOI, an env NetCDF, and a scenario: pools, adults, people),
// runs it day by day and reads its state. Only the walking skeleton is here
// (S0a, S1): create, run_until, completed_days, read of mosquitos and people.
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include "pybind_json.hpp"

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <iostream>
#include <memory>
#include <mutex>
#include <thread>
#include <omp.h>
#include <stdexcept>
#include <string>

#include "engine.hpp"
#include "aoi.hpp"
#include "mal_abm_fast/state_view.hpp"
#include "mal_abm_fast/debug_parquet_writer.hpp"
#include "seeding.hpp"
#include "mobility_hash.hpp"
#include "config.hpp"
#include "mal_abm_fast/config_json.hpp"
#include <filesystem>
#include <map>
#include <fstream>
#include <regex>
#include <sstream>
#include <set>
#include <functional>
#include "mal_abm_fast/run_cli.hpp"
#include "mal_abm_fast/state_api.hpp"
#include "mal_abm_fast/run_config.hpp"
#include <nlohmann/json.hpp>
#include <optional>
#include "mal_abm_fast/pool_oviposition.hpp"
#include <cmath>

namespace py = pybind11;
using namespace mal_abm_fast;

namespace {

using state::Handle;
using state::refuse;

// The engine of a command-line run, built from the options dict (the work is the core's; the GIL is released).
std::unique_ptr<Handle> create_engine_cli(const py::dict& config, int rollout_index = 0, int n_rollouts = 1) {
    state::check_rollout_args(rollout_index, n_rollouts);
    nlohmann::json dict;
    try {
        dict = pyjson::py_to_json(config, "");
    } catch (const std::exception& e) {
        refuse("WRONG_VALUE", e.what());
    }
    py::gil_scoped_release nogil;
    return state::create_engine_cli(dict, rollout_index, n_rollouts);
}


void log_edit(Handle& h, const std::string& op, const std::string& kind, const py::object& object, const py::dict& values) {
    h.log_edit(op, kind, pyjson::py_arg_to_json(object), pyjson::py_arg_to_json(values));
}

// ---------------------------------------------------------------- editing (P4) ---
GonotrophicState parse_public_state(const std::string& s) {
    static const char* n[] = {"teneral", "mate_seeking", "host_seeking", "host_approach", "probing", "fed",
                              "resting", "egg_maturing", "gravid", "oviposition_seeking", "ovipositing"};
    for (int i = 0; i < 11; ++i) if (s == n[i]) return static_cast<GonotrophicState>(i);
    refuse("WRONG_VALUE", "estado desconocido: " + s);
}

double need_number(const py::dict& d, const char* k) {
    if (!d.contains(k)) refuse("WRONG_TYPE", std::string("falta ") + k);
    py::object o = d[k];
    if (!(py::isinstance<py::float_>(o) || py::isinstance<py::int_>(o)) || py::isinstance<py::bool_>(o)) refuse("WRONG_TYPE", k);
    return o.cast<double>();
}

void check_inside(const Handle& h, double x, double y) {
    const AOI& aoi = h.engine->aoi();
    const double W = aoi.cells_per_side() * static_cast<double>(aoi.resolution_m);
    const double H = cells_per_side_h(aoi) * static_cast<double>(aoi.resolution_m);
    if (!(x >= 0.0 && x < W && y > 0.0 && y <= H)) refuse("OUT_OF_MAP", "fuera del mapa");   // west/north borders in, east/south out (plan §2)
}

void apply_mosquito_fields(Handle& h, int64_t i, const py::dict& c, bool adding) {
    MosquitoSoA& s = h.engine->submodel_mutable().soa_mutable();
    for (auto kv : c) {
        const std::string k = kv.first.cast<std::string>();
        if (k == "id" || k == "sex") { if (!adding || k == "id") refuse("IMMUTABLE_FIELD", k); }
        else if (k == "cell" || k == "swarm_status" || k == "swarm_site_id") refuse("DERIVED_FIELD", k);
        else if (k == "inseminated") { if (!adding) refuse("IMMUTABLE_FIELD", k); }
    }
    if (c.contains("pos_x_m") || c.contains("pos_y_m")) {
        const double x = c.contains("pos_x_m") ? need_number(c, "pos_x_m") : s.pos_x[i];
        const double y = c.contains("pos_y_m") ? need_number(c, "pos_y_m") : s.pos_y[i];
        check_inside(h, x, y);
        h.engine->submodel_mutable().api_set_position(i, h.engine->aoi(), x, y);
    }
    if (c.contains("gonotrophic_state")) {
        s.gonotrophic_state[i] = static_cast<uint8_t>(parse_public_state(c["gonotrophic_state"].cast<std::string>()));
        s.gonotrophic_timer[i] = 0;
    }
    if (c.contains("infection_state")) {
        const std::string v = c["infection_state"].cast<std::string>();
        s.vector_state[i] = v == "infeccioso" ? 2 : (v == "expuesto" ? 1 : 0);
        s.parasite_eip_progress[i] = 0.0f;
    }
    if (c.contains("age_days")) {
        const int age = static_cast<int>(need_number(c, "age_days"));
        s.born_day[i] = h.completed() - age;
    }
    if (adding && c.contains("inseminated") && s.sex[i] == 1) s.inseminated[i] = c["inseminated"].cast<bool>() ? 1 : 0;
}


// ---- people (rebuilt in place: the existing people keep their slot, hence their id) ----
std::vector<HumanSeed> people_seeds(const HumanCompartmentGrid& g) {
    const HumanSoA& s = g.people();
    std::vector<HumanSeed> v(s.size());
    for (size_t i = 0; i < s.size(); ++i) {
        v[i].x = s.home_x[i]; v[i].y = s.home_y[i];
        v[i].state = static_cast<HumanState>(s.state[i]);
        v[i].timer_days = s.timer[i];
        v[i].male = static_cast<int8_t>(s.male[i]);
    }
    return v;
}

void rebuild_people(Handle& h, const std::vector<HumanSeed>& v) {
    HumanCompartmentGrid* g = h.engine->human_population_mutable();
    g->set_individuals(v);
    g->set_mobility(h.mobility);
    g->build_spatial_index(h.engine->submodel().cascade_params().co2_activation_radius_m / 4.0);
}

int64_t person_index(const HumanCompartmentGrid& g, int64_t id) {
    const HumanSoA& s = g.people();
    for (size_t i = 0; i < s.size(); ++i) if (s.human_id[i] == id) return static_cast<int64_t>(i);
    return -1;
}

HumanState parse_person_state(const std::string& v) {
    if (v == "susceptible") return HumanState::SUSCEPTIBLE;
    if (v == "expuesto") return HumanState::EXPOSED;
    if (v == "infeccioso") return HumanState::INFECTIOUS;
    if (v == "recuperado") return HumanState::RECOVERED;
    refuse("WRONG_VALUE", "estado desconocido: " + v);
}

py::tuple cell_arg(Handle& h, const py::object& o) {
    auto t = o.cast<std::pair<int, int>>();
    const AOI& aoi = h.engine->aoi();
    if (t.first < 0 || t.first >= cells_per_side_h(aoi) || t.second < 0 || t.second >= aoi.cells_per_side())
        refuse("OUT_OF_MAP", "fuera del mapa");
    return py::make_tuple(t.first, t.second);
}

int64_t add_person(Handle& h, const py::dict& d) {
    HumanCompartmentGrid* g = h.engine->human_population_mutable();
    const AOI& aoi = h.engine->aoi();
    HumanSeed p;
    if (d.contains("home_cell")) {
        py::tuple c = cell_arg(h, d["home_cell"]);
        const double res = aoi.resolution_m;
        p.x = (c[1].cast<int>() + 0.5) * res;
        p.y = (cells_per_side_h(aoi) - 1 - c[0].cast<int>() + 0.5) * res;
    } else {
        p.x = need_number(d, "pos_x_m"); p.y = need_number(d, "pos_y_m");
        check_inside(h, p.x, p.y);
    }
    if (d.contains("sex")) p.male = d["sex"].cast<std::string>() == "male" ? 1 : 0;
    if (d.contains("state")) p.state = parse_person_state(d["state"].cast<std::string>());
    std::set<int64_t> before;
    for (int64_t id : g->people().human_id) before.insert(id);
    auto seeds = people_seeds(*g);
    seeds.push_back(p);
    rebuild_people(h, seeds);
    for (int64_t id : g->people().human_id) if (!before.count(id)) return id;
    refuse("ENGINE_FAILED", "the new person was not created");
}


// ---- pools and cohorts ----
PoolRuntime& pool_runtime(Handle& h) {
    PoolRuntime* pr = h.engine->pools_mutable();
    if (!pr) refuse("NOT_FOUND", "");
    return *pr;
}

// The cell of a pool on the grid of the engine (the environment grid the pools are indexed on, PoolWorld::n_cells):
// the same definition as every other conversion (xy_to_cell, aoi.hpp), with the grid of the pools instead of the
// dimensions of the AOI, which can differ from the environment by a row or a column.
uint32_t engine_cell_of(Handle& h, double x, double y) {
    const PoolRuntime& pr = pool_runtime(h);
    int32_t r = 0, c = 0;
    xy_to_cell(static_cast<double>(h.engine->aoi().resolution_m), pr.grid_h(), pr.grid_w(), x, y, r, c);
    return static_cast<uint32_t>(r) * static_cast<uint32_t>(pr.grid_w()) + static_cast<uint32_t>(c);
}

PoolWorld& pool_world(Handle& h) { return pool_runtime(h).world_mutable(); }

void check_pool_exists(Handle& h, int64_t id) {
    PoolWorld& w = pool_world(h);
    if (id < 0 || id >= static_cast<int64_t>(w.size()) || w.removed(static_cast<uint32_t>(id))) refuse("NOT_FOUND", "");
}

AquaticStage parse_stage(const std::string& v) {
    if (v == "huevo") return AquaticStage::EGG;
    if (v == "larva") return AquaticStage::LARVA;
    if (v == "pupa") return AquaticStage::PUPA;
    refuse("WRONG_VALUE", "etapa desconocida: " + v);
}

int64_t add_pool(Handle& h, const py::dict& d) {
    const double x = need_number(d, "pos_x_m"), y = need_number(d, "pos_y_m");
    check_inside(h, x, y);
    const double area = need_number(d, "area_m2");
    Pool p;
    p.x = static_cast<float>(x); p.y = static_cast<float>(y); p.area_m2 = static_cast<float>(area);
    const std::string t = d.contains("type") ? d["type"].cast<std::string>() : "permanent";
    p.xi = t == "permanent" ? 0.0f : 0.5f;
    p.type = PoolType::Open;
    PoolRuntime& pr = pool_runtime(h);
    p.cell = engine_cell_of(h, x, y);
    const uint32_t id = pr.world_mutable().api_add_pool(p);
    pr.api_pool_added();
    return id;
}

int64_t add_cohort(Handle& h, const py::dict& d) {
    const int64_t pool = d["pool"].cast<int64_t>();
    check_pool_exists(h, pool);
    const int64_t n = d["n"].cast<int64_t>();
    const AquaticStage st = parse_stage(d["stage"].cast<std::string>());
    PoolRuntime& pr = pool_runtime(h);
    const int n_inst = std::max(1, pr.params().aquatic_stages.last_larval_instar);
    const uint8_t instar = static_cast<uint8_t>(d.contains("instar") ? d["instar"].cast<int>() : (st == AquaticStage::LARVA ? 1 : 0));
    const uint64_t uid = pr.bank().api_add(static_cast<uint32_t>(pool), h.completed(), st, instar, n, 0.0, 0.0, n_inst);
    if (uid == 0) refuse("WRONG_VALUE", "n debe ser positivo");
    return static_cast<int64_t>(uid);
}

void edit_pool(Handle& h, int64_t id, const py::dict& c) {
    check_pool_exists(h, id);
    PoolWorld& w = pool_world(h);
    const Pool& p = w.pool(static_cast<uint32_t>(id));
    for (auto kv : c) {
        const std::string k = kv.first.cast<std::string>();
        if (k == "id") refuse("IMMUTABLE_FIELD", k);
        if (k == "cell") refuse("DERIVED_FIELD", k);
    }
    double x = c.contains("pos_x_m") ? need_number(c, "pos_x_m") : p.x;
    double y = c.contains("pos_y_m") ? need_number(c, "pos_y_m") : p.y;
    double a = c.contains("area_m2") ? need_number(c, "area_m2") : p.area_m2;
    check_inside(h, x, y);
    w.api_edit_pool(static_cast<uint32_t>(id), static_cast<float>(x), static_cast<float>(y), static_cast<float>(a),
                    engine_cell_of(h, x, y));
    // The fields the edit gave are kept when the registry is derived again (a pool of the artefact).
    pool_runtime(h).api_mark_user_edit(static_cast<uint32_t>(id), c.contains("pos_x_m") || c.contains("pos_y_m"),
                                       c.contains("area_m2"));
}

void remove_pool(Handle& h, int64_t id) {
    check_pool_exists(h, id);
    PoolRuntime& pr = pool_runtime(h);
    pr.world_mutable().api_remove_pool(static_cast<uint32_t>(id));
    pr.bank().api_remove_pool(static_cast<uint32_t>(id));
    MosquitoSoA& s = h.engine->submodel_mutable().soa_mutable();
    for (size_t i = 0; i < s.uid.size(); ++i)
        if (s.target_pool_id[i] == static_cast<uint32_t>(id)) { s.target_pool_id[i] = kNoPool; s.days_searched[i] = 0; }
}


// ---- swarms ----
std::vector<SwarmSite> sites_of(Handle& h) { return h.engine->submodel().swarm_field()->sites(); }

int64_t swarm_occupancy(Handle& h, int32_t id) {
    const MosquitoSoA& s = h.engine->submodel().soa();
    int64_t n = 0;
    for (size_t i = 0; i < s.uid.size(); ++i) if (s.stage[i] == 1 && s.sex[i] == 0 && s.swarm_site_id[i] == id) ++n;
    return n;
}

int64_t need_capacity(const py::dict& d) {
    const double c = need_number(d, "capacity");
    if (c < 1.0 || c != std::floor(c)) refuse("WRONG_TYPE", "capacity");
    return static_cast<int64_t>(c);
}

int64_t add_swarm(Handle& h, const py::dict& d) {
    const double x = need_number(d, "pos_x_m"), y = need_number(d, "pos_y_m");
    check_inside(h, x, y);
    const int64_t cap = need_capacity(d);
    auto sites = sites_of(h);
    auto caps = h.engine->submodel().swarm_capacities();
    auto draws = h.engine->submodel().swarm_capacity_draws();
    int32_t id = 0;
    for (const auto& s : sites) id = std::max(id, s.id + 1);
    id = std::max(id, h.next_swarm_id);
    h.next_swarm_id = id + 1;
    SwarmSite st; st.id = id; st.x_m = x; st.y_m = y; st.marker_type = "state-api";
    sites.push_back(st); caps.push_back(cap); draws.push_back(-1);   // a given capacity is explicit
    h.engine->submodel_mutable().api_set_swarm_sites(std::move(sites), std::move(caps), std::move(draws));
    return id;
}

py::dict edit_swarm(Handle& h, int64_t id, const py::dict& c) {
    auto sites = sites_of(h);
    auto caps = h.engine->submodel().swarm_capacities();
    auto draws = h.engine->submodel().swarm_capacity_draws();
    size_t k = 0;
    for (; k < sites.size(); ++k) if (sites[k].id == id) break;
    if (k == sites.size()) refuse("NOT_FOUND", "");
    for (auto kv : c) {
        const std::string key = kv.first.cast<std::string>();
        if (key == "id") refuse("IMMUTABLE_FIELD", key);
        if (key == "cell" || key == "occupancy") refuse("DERIVED_FIELD", key);
    }
    py::dict acct;
    if (c.contains("assign")) {
        // Assign loose males to this swarm, in list order, until the capacity is reached.
        MosquitoSubmodel& sub = h.engine->submodel_mutable();
        MosquitoSoA& soa = sub.soa_mutable();
        int64_t free_slots = caps[k] - swarm_occupancy(h, static_cast<int32_t>(id));
        int applied = 0, not_applied = 0;
        std::vector<int64_t> chosen;
        for (auto item : c["assign"]) {
            const int64_t uid = item.cast<int64_t>();
            const int64_t i = sub.api_index_of(uid);
            if (i < 0 || soa.sex[i] != 0) refuse("NOT_FOUND", "");
            if (free_slots > 0) { chosen.push_back(i); --free_slots; ++applied; } else ++not_applied;
        }
        if (applied == 0 && not_applied > 0) refuse("CAPACITY_EXCEEDED", "");
        for (int64_t i : chosen) soa.swarm_site_id[i] = static_cast<int32_t>(id);
        acct["applied"] = applied; acct["not_applied"] = not_applied;
        acct["reason"] = not_applied > 0 ? py::object(py::str("CAPACITY_EXCEEDED")) : py::object(py::none());
    }
    if (c.contains("capacity")) {
        const int64_t cap = need_capacity(c);
        if (cap < swarm_occupancy(h, static_cast<int32_t>(id))) refuse("CAPACITY_EXCEEDED", "");
        caps[k] = cap;
        draws[k] = -1;                       // explicit: the size law does not redraw it
    }
    if (c.contains("pos_x_m") || c.contains("pos_y_m")) {
        const double x = c.contains("pos_x_m") ? need_number(c, "pos_x_m") : sites[k].x_m;
        const double y = c.contains("pos_y_m") ? need_number(c, "pos_y_m") : sites[k].y_m;
        check_inside(h, x, y);
        sites[k].x_m = x; sites[k].y_m = y;
    }
    h.engine->submodel_mutable().api_set_swarm_sites(std::move(sites), std::move(caps), std::move(draws));
    return acct;
}

void remove_swarm(Handle& h, int64_t id) {
    auto sites = sites_of(h);
    auto caps = h.engine->submodel().swarm_capacities();
    auto draws = h.engine->submodel().swarm_capacity_draws();
    size_t k = 0;
    for (; k < sites.size(); ++k) if (sites[k].id == id) break;
    if (k == sites.size()) refuse("NOT_FOUND", "");
    sites.erase(sites.begin() + static_cast<std::ptrdiff_t>(k));
    caps.erase(caps.begin() + static_cast<std::ptrdiff_t>(k));
    draws.erase(draws.begin() + static_cast<std::ptrdiff_t>(k));
    MosquitoSoA& s = h.engine->submodel_mutable().soa_mutable();
    for (size_t i = 0; i < s.uid.size(); ++i)
        if (s.stage[i] == 1 && s.sex[i] == 0 && s.swarm_site_id[i] == id) s.swarm_site_id[i] = kNoSwarmSite;   // the male is loose
    h.engine->submodel_mutable().api_set_swarm_sites(std::move(sites), std::move(caps), std::move(draws));
}

py::dict add_entity_impl(Handle& h, const std::string& kind, const py::dict& d) {
    h.guard_idle();
    h.entities_edited = true;
    py::dict out;
    if (kind == "mosquito") {
        const std::string sx = d.contains("sex") ? d["sex"].cast<std::string>() : "";
        if (sx != "female" && sx != "male") refuse("WRONG_TYPE", "sexo");
        const double x = need_number(d, "pos_x_m"), y = need_number(d, "pos_y_m");
        check_inside(h, x, y);
        const int64_t cap = h.engine->max_population();
        if (cap > 0 && h.engine->submodel().total_agents() >= cap) refuse("POPULATION_MAX", "");
        MosquitoSubmodel& sub = h.engine->submodel_mutable();
        const int64_t uid = sub.api_add_adult(h.engine->aoi(), sx == "female" ? 1 : 0, x, y);
        const int64_t i = sub.api_index_of(uid);
        MosquitoSoA& s = sub.soa_mutable();
        s.born_day[i] = h.completed();
        s.gonotrophic_state[i] = static_cast<uint8_t>(sx == "female" ? GonotrophicState::HOST_SEEKING : GonotrophicState::MATE_SEEKING);
        py::dict rest;
        for (auto kv : d) { const std::string k = kv.first.cast<std::string>(); if (k != "sex" && k != "pos_x_m" && k != "pos_y_m") rest[kv.first] = kv.second; }
        try { apply_mosquito_fields(h, i, rest, true); } catch (...) { sub.api_remove_at(i); throw; }
        out["id"] = uid;
        return out;
    }
    if (kind == "persona") { out["id"] = add_person(h, d); return out; }
    if (kind == "charca") { out["id"] = add_pool(h, d); return out; }
    if (kind == "cohorte") { out["id"] = add_cohort(h, d); return out; }
    if (kind == "enjambre") { out["id"] = add_swarm(h, d); return out; }
    refuse("NOT_IMPLEMENTED", "add_entity(" + kind + ")");
}

void remove_entity_impl(Handle& h, const std::string& kind, int64_t id) {
    h.guard_idle();
    h.entities_edited = true;
    if (kind == "mosquito") {
        MosquitoSubmodel& sub = h.engine->submodel_mutable();
        const int64_t i = sub.api_index_of(id);
        if (i < 0) refuse("NOT_FOUND", "");
        sub.api_remove_at(i);
        return;
    }
    if (kind == "persona") refuse("REMOVE_NOT_SUPPORTED", "");
    if (kind == "charca") { remove_pool(h, id); return; }
    if (kind == "enjambre") { remove_swarm(h, id); return; }
    if (kind == "cohorte") {
        if (!pool_runtime(h).bank().api_set_count(static_cast<uint64_t>(id), 0)) refuse("NOT_FOUND", "");
        return;
    }
    refuse("NOT_IMPLEMENTED", "remove_entity(" + kind + ")");
}

py::dict edit_entity_impl(Handle& h, const std::string& kind, const py::object& ident, const py::dict& changes) {
    h.guard_idle();
    h.entities_edited = true;
    if (kind == "constante") {
        if (changes.contains("delete")) refuse("CONSTANT_NOT_DELETABLE", "");
        refuse("NOT_IMPLEMENTED", "edit_entity(constante)");
    }
    const int64_t id = ident.cast<int64_t>();
    if (kind == "mosquito") {
        MosquitoSubmodel& sub = h.engine->submodel_mutable();
        const int64_t i = sub.api_index_of(id);
        if (i < 0) refuse("NOT_FOUND", "");
        apply_mosquito_fields(h, i, changes, false);
        return py::dict();
    }
    if (kind == "charca") { edit_pool(h, id, changes); return py::dict(); }
    if (kind == "enjambre") return edit_swarm(h, id, changes);
    if (kind == "cohorte") {
        pool_runtime(h).bank().assign_uids();
        for (auto kv : changes) if (kv.first.cast<std::string>() != "n") refuse("IMMUTABLE_FIELD", kv.first.cast<std::string>());
        if (!pool_runtime(h).bank().api_set_count(static_cast<uint64_t>(id), changes["n"].cast<int64_t>())) refuse("NOT_FOUND", "");
        return py::dict();
    }
    if (kind == "persona") {
        HumanCompartmentGrid* g = h.engine->human_population_mutable();
        const int64_t i = person_index(*g, id);
        if (i < 0) refuse("NOT_FOUND", "");
        auto seeds = people_seeds(*g);
        for (auto kv : changes) {
            const std::string k = kv.first.cast<std::string>();
            if (k == "id") refuse("IMMUTABLE_FIELD", k);
            if (k == "cell" || k == "home_x_m" || k == "home_y_m") refuse("DERIVED_FIELD", k);
        }
        if (changes.contains("state")) {
            seeds[i].state = parse_person_state(changes["state"].cast<std::string>());
            seeds[i].timer_days = 0.0;     // the full period of the new state
        }
        if (changes.contains("home_cell")) {
            // Moving a person is "remove + add" (plan D15): a new id in the new cell, keeping everything the
            // person is (sex, state and the days left in it).
            py::tuple c = cell_arg(h, changes["home_cell"]);
            const AOI& aoi = h.engine->aoi();
            const double res = aoi.resolution_m;
            HumanSeed moved = seeds[i];
            moved.x = (c[1].cast<int>() + 0.5) * res;
            moved.y = (cells_per_side_h(aoi) - 1 - c[0].cast<int>() + 0.5) * res;
            seeds.erase(seeds.begin() + i);
            seeds.push_back(moved);
            rebuild_people(h, seeds);
            return py::dict();
        }
        rebuild_people(h, seeds);
        return py::dict();
    }
    refuse("NOT_IMPLEMENTED", "edit_entity(" + kind + ")");
}


py::dict add_entity(Handle& h, const std::string& kind, const py::dict& d) {
    py::dict out = add_entity_impl(h, kind, d);
    py::dict vals(d);
    log_edit(h, "add", kind, out["id"], vals);
    return out;
}

void remove_entity(Handle& h, const std::string& kind, int64_t id) {
    remove_entity_impl(h, kind, id);
    log_edit(h, "remove", kind, py::int_(id), py::dict());
}

py::dict edit_entity(Handle& h, const std::string& kind, const py::object& ident, const py::dict& changes) {
    py::dict out = edit_entity_impl(h, kind, ident, changes);
    log_edit(h, "edit", kind, ident, py::dict(changes));
    return out;
}

}  // namespace

// A state API reader as a Python method: the core returns JSON, the binding turns it into Python values.
template <class F>
auto json_reader(F f) {
    return [f](Handle& h) { return pyjson::json_to_py(f(h)); };
}

PYBIND11_MODULE(mal_abm_state, m) {
    m.doc() = "State API of the ABM (plan abm-state-api). Walking skeleton: S0a, S1.";
    py::class_<Handle>(m, "Engine")
        .def("run_until", &Handle::run_until, py::arg("day"), py::call_guard<py::gil_scoped_release>())
        .def("stop_in", &Handle::stop_in)
        .def("continue_run", &Handle::continue_run, py::arg("until") = -1, py::call_guard<py::gil_scoped_release>())
        .def("stop_now", &Handle::stop_now)
        .def("launch", &Handle::launch, py::arg("hold_day"), py::arg("until") = -1)
        .def("release_hold", &Handle::release_hold)
        .def("wait_idle", &Handle::wait_idle, py::call_guard<py::gil_scoped_release>())
        .def("release_all", &Handle::release_all, py::call_guard<py::gil_scoped_release>())
        .def("is_running", [](const Handle& h) { return h.running.load(); })
        .def("is_broken", [](const Handle& h) { return h.broken.load(); })
        .def("broken_day", [](const Handle& h) { return h.broken_day; })
        .def("max_days", [](const Handle& h) { return h.max_days; })
        .def("completed_days", &Handle::completed)
        .def("read_mosquitos", json_reader(&state::read_mosquitos))
        .def("read_people", json_reader(&state::read_people))
        .def("read_bites", [](Handle& h, int day) { return pyjson::json_to_py(state::read_bites(h, day)); }, py::arg("day") = -1)
        .def("read_pools", json_reader(&state::read_pools))
        .def("read_cohorts", json_reader(&state::read_cohorts))
        .def("read_swarms", json_reader(&state::read_swarms))
        .def("read_stats", json_reader(&state::read_stats))
        .def("write_outputs", [](Handle& h) { state::write_outputs(h); })
        .def("read_one", [](Handle& h, const std::string& kind, int64_t id) { return pyjson::json_to_py(state::read_one(h, kind, id)); }, py::arg("kind"), py::arg("id"))
        .def("read_in_cells", [](Handle& h, const std::string& kind, const py::list& cells) { return pyjson::json_to_py(state::read_in_cells(h, kind, pyjson::py_arg_to_json(cells))); }, py::arg("kind"), py::arg("cells"))
        .def("read_mark", [](Handle& h, const std::string& kind) { return pyjson::json_to_py(state::read_mark(h, kind)); }, py::arg("kind"))
        .def("last_warnings", [](const Handle& h) { return h.warnings; })
        .def("read_constants", json_reader(&state::read_constants))
        .def("change_constant", [](Handle& h, const std::string& path, const py::object& value) {
            // a tuple is not a list for the type checks: it is refused as a wrong type, like any other value that is not a number, a boolean or a list
            state::change_constant(h, path, py::isinstance<py::tuple>(value) ? nlohmann::json("<tuple>") : pyjson::py_arg_to_json(value));
        })
        .def("override_forcing", [](Handle& h, int day, const py::object& cell, const std::string& var, double value) {
            state::override_forcing(h, day, pyjson::py_arg_to_json(cell), var, value);
        })
        .def("read_forcing", [](Handle& h, int day, const py::object& cell, const std::string& var) {
            return pyjson::json_to_py(state::read_forcing(h, day, pyjson::py_arg_to_json(cell), var));
        })
        .def("read_density_grid", [](Handle& h) { return pyjson::json_to_py(state::read_density_grid(h), false, true); })
        .def("debug_view", json_reader(&state::debug_view))
        .def("animation_frame", json_reader(&state::animation_frame))
        .def("legacy_consumers", json_reader(&state::legacy_consumers))
        .def("grid_shape", [](Handle& h) { return pyjson::json_to_py(state::grid_shape(h), true); })
        .def("read_edit_log", [](Handle& h) { return pyjson::json_to_py(h.log); })
        .def("add_entity", &add_entity)
        .def("remove_entity", &remove_entity)
        .def("edit_entity", &edit_entity);
    m.def("create_engine_cli", &create_engine_cli, py::arg("config"), py::arg("rollout_index") = 0,
          py::arg("n_rollouts") = 1);
}
