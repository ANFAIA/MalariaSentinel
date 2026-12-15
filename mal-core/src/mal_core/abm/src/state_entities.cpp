// SPDX-License-Identifier: MIT
// state_entities.cpp — adding, editing and removing entities through the state API: mosquitos, people, breeding
// pools, aquatic cohorts and swarm sites. Plain C++ (no pybind11): an entity is a JSON object. Every accepted order
// is appended to the edit log of the handle (state_handle.cpp, Handle::log_edit); a refused one is not.
//
// `entities_edited` is set only when an order is accepted (the public functions at the end of this file), so a refused
// order does not block the later edits of the initial condition (plan abm-en-directo, L43).
#include <algorithm>
#include <cmath>

#include "mal_abm_fast/mosquito_submodel.hpp"
#include "mal_abm_fast/pool_oviposition.hpp"
#include "mal_abm_fast/state_api.hpp"
#include "state_internal.hpp"

namespace mal_abm_fast::state {

namespace {

// ---------------------------------------------------------------- argument readers ---
// A field of an order that is not of the type the order needs is refused as WRONG_TYPE.
double need_number(const Json& d, const char* k) {
    if (!d.contains(k)) refuse("WRONG_TYPE", std::string("falta ") + k);
    const Json& o = d[k];
    if (!o.is_number()) refuse("WRONG_TYPE", k);
    return o.get<double>();
}

std::string string_of(const Json& v, const char* what) {
    if (!v.is_string()) refuse("WRONG_TYPE", what);
    return v.get<std::string>();
}

int64_t int_of(const Json& v, const char* what) {
    if (!v.is_number_integer()) refuse("WRONG_TYPE", what);
    return v.get<int64_t>();
}

bool bool_of(const Json& v, const char* what) {
    if (v.is_boolean()) return v.get<bool>();
    if (v.is_number()) return v.get<double>() != 0.0;
    refuse("WRONG_TYPE", what);
}

const Json& need_field(const Json& d, const char* k) {
    if (!d.contains(k)) refuse("WRONG_TYPE", std::string("falta ") + k);
    return d[k];
}

void require_object(const Json& d, const char* what) {
    if (!d.is_object()) refuse("WRONG_TYPE", what);
}

// ---------------------------------------------------------------- editing (P4) ---
GonotrophicState parse_public_state(const std::string& s) {
    static const char* n[] = {"teneral", "mate_seeking", "host_seeking", "host_approach", "probing", "fed",
                              "resting", "egg_maturing", "gravid", "oviposition_seeking", "ovipositing"};
    for (int i = 0; i < 11; ++i) if (s == n[i]) return static_cast<GonotrophicState>(i);
    refuse("WRONG_VALUE", "estado desconocido: " + s);
}

void check_inside(const Handle& h, double x, double y) {
    const AOI& aoi = h.engine->aoi();
    const double W = aoi.cells_per_side() * static_cast<double>(aoi.resolution_m);
    const double H = cells_per_side_h(aoi) * static_cast<double>(aoi.resolution_m);
    if (!(x >= 0.0 && x < W && y > 0.0 && y <= H)) refuse("OUT_OF_MAP", "fuera del mapa");   // west/north borders in, east/south out (plan §2)
}

void apply_mosquito_fields(Handle& h, int64_t i, const Json& c, bool adding) {
    MosquitoSoA& s = h.engine->submodel_mutable().soa_mutable();
    for (auto it = c.begin(); it != c.end(); ++it) {
        const std::string& k = it.key();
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
        s.gonotrophic_state[i] = static_cast<uint8_t>(parse_public_state(string_of(c["gonotrophic_state"], "gonotrophic_state")));
        s.gonotrophic_timer[i] = 0;
    }
    if (c.contains("infection_state")) {
        const std::string v = string_of(c["infection_state"], "infection_state");
        s.vector_state[i] = v == "infeccioso" ? 2 : (v == "expuesto" ? 1 : 0);
        s.parasite_eip_progress[i] = 0.0f;
    }
    if (c.contains("age_days")) {
        const int age = static_cast<int>(need_number(c, "age_days"));
        s.born_day[i] = h.completed() - age;
    }
    if (adding && c.contains("inseminated") && s.sex[i] == 1) s.inseminated[i] = bool_of(c["inseminated"], "inseminated") ? 1 : 0;
}

// ---- people (rebuilt in place: every person keeps its id; a new or a moved person takes the next slot of its cell,
// and nobody is renumbered: plan abm-en-directo L40, L54) ----
// `extra`: room for the people the caller adds, so that the push_back does not reallocate (a second copy of N seeds).
std::vector<HumanSeed> people_seeds(const HumanCompartmentGrid& g, size_t extra = 0) {
    const HumanSoA& s = g.people();
    std::vector<HumanSeed> v;
    v.reserve(s.size() + extra);
    v.resize(s.size());
    for (size_t i = 0; i < s.size(); ++i) {
        v[i].id = s.human_id[i];
        v[i].x = s.home_x[i]; v[i].y = s.home_y[i];
        v[i].state = static_cast<HumanState>(s.state[i]);
        v[i].timer_days = s.timer[i];
        v[i].male = static_cast<int8_t>(s.male[i]);
    }
    return v;
}

void rebuild_people(Handle& h, const std::vector<HumanSeed>& v) {
    HumanCompartmentGrid* g = h.engine->human_population_mutable();
    g->replace_individuals(v);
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

// A cell given by an order, checked to be on the map.
std::pair<int, int> cell_arg(Handle& h, const Json& o) {
    const auto t = cell_of_json(o);
    const AOI& aoi = h.engine->aoi();
    if (t.first < 0 || t.first >= cells_per_side_h(aoi) || t.second < 0 || t.second >= aoi.cells_per_side())
        refuse("OUT_OF_MAP", "fuera del mapa");
    return t;
}

int64_t add_person(Handle& h, const Json& d) {
    HumanCompartmentGrid* g = h.engine->human_population_mutable();
    const AOI& aoi = h.engine->aoi();
    HumanSeed p;
    if (d.contains("home_cell")) {
        const auto c = cell_arg(h, d["home_cell"]);
        const double res = aoi.resolution_m;
        p.x = (c.second + 0.5) * res;
        p.y = (cells_per_side_h(aoi) - 1 - c.first + 0.5) * res;
    } else {
        p.x = need_number(d, "pos_x_m"); p.y = need_number(d, "pos_y_m");
        check_inside(h, p.x, p.y);
    }
    if (d.contains("sex")) p.male = string_of(d["sex"], "sex") == "male" ? 1 : 0;
    if (d.contains("state")) p.state = parse_person_state(string_of(d["state"], "state"));
    // The ids before the rebuild, sorted (8 B a person; a std::set of them cost ~40 B a node). The new person is the
    // only id of the rebuilt grid that is not among them.
    std::vector<int64_t> before(g->people().human_id.begin(), g->people().human_id.end());
    std::sort(before.begin(), before.end());
    auto seeds = people_seeds(*g, 1);
    seeds.push_back(p);
    rebuild_people(h, seeds);
    seeds = std::vector<HumanSeed>();   // the seeds go before the scan: their N entries are not needed any more
    for (int64_t id : g->people().human_id) if (!std::binary_search(before.begin(), before.end(), id)) return id;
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

int64_t add_pool(Handle& h, const Json& d) {
    const double x = need_number(d, "pos_x_m"), y = need_number(d, "pos_y_m");
    check_inside(h, x, y);
    const double area = need_number(d, "area_m2");
    Pool p;
    p.x = static_cast<float>(x); p.y = static_cast<float>(y); p.area_m2 = static_cast<float>(area);
    const std::string t = d.contains("type") ? string_of(d["type"], "type") : "permanent";
    p.xi = t == "permanent" ? 0.0f : 0.5f;
    p.type = PoolType::Open;
    PoolRuntime& pr = pool_runtime(h);
    p.cell = engine_cell_of(h, x, y);
    const uint32_t id = pr.world_mutable().api_add_pool(p);
    pr.api_pool_added();
    return id;
}

int64_t add_cohort(Handle& h, const Json& d) {
    const int64_t pool = int_of(need_field(d, "pool"), "pool");
    check_pool_exists(h, pool);
    const int64_t n = int_of(need_field(d, "n"), "n");
    const AquaticStage st = parse_stage(string_of(need_field(d, "stage"), "stage"));
    PoolRuntime& pr = pool_runtime(h);
    const int n_inst = std::max(1, pr.params().aquatic_stages.last_larval_instar);
    const uint8_t instar = static_cast<uint8_t>(d.contains("instar") ? static_cast<int>(int_of(d["instar"], "instar")) : (st == AquaticStage::LARVA ? 1 : 0));
    const uint64_t uid = pr.bank().api_add(static_cast<uint32_t>(pool), h.completed(), st, instar, n, 0.0, 0.0, n_inst);
    if (uid == 0) refuse("WRONG_VALUE", "n debe ser positivo");
    return static_cast<int64_t>(uid);
}

void edit_pool(Handle& h, int64_t id, const Json& c) {
    check_pool_exists(h, id);
    PoolWorld& w = pool_world(h);
    const Pool& p = w.pool(static_cast<uint32_t>(id));
    for (auto it = c.begin(); it != c.end(); ++it) {
        const std::string& k = it.key();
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

int64_t need_capacity(const Json& d) {
    const double c = need_number(d, "capacity");
    if (c < 1.0 || c != std::floor(c)) refuse("WRONG_TYPE", "capacity");
    return static_cast<int64_t>(c);
}

int64_t add_swarm(Handle& h, const Json& d) {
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

Json edit_swarm(Handle& h, int64_t id, const Json& c) {
    auto sites = sites_of(h);
    auto caps = h.engine->submodel().swarm_capacities();
    auto draws = h.engine->submodel().swarm_capacity_draws();
    size_t k = 0;
    for (; k < sites.size(); ++k) if (sites[k].id == id) break;
    if (k == sites.size()) refuse("NOT_FOUND", "");
    for (auto it = c.begin(); it != c.end(); ++it) {
        const std::string& key = it.key();
        if (key == "id") refuse("IMMUTABLE_FIELD", key);
        if (key == "cell" || key == "occupancy") refuse("DERIVED_FIELD", key);
    }
    Json acct = Json::object();
    if (c.contains("assign")) {
        // Assign loose males to this swarm, in list order, until the capacity is reached.
        MosquitoSubmodel& sub = h.engine->submodel_mutable();
        MosquitoSoA& soa = sub.soa_mutable();
        int64_t free_slots = caps[k] - swarm_occupancy(h, static_cast<int32_t>(id));
        int applied = 0, not_applied = 0;
        std::vector<int64_t> chosen;
        if (!c["assign"].is_array()) refuse("WRONG_TYPE", "assign");
        for (const Json& item : c["assign"]) {
            const int64_t uid = int_of(item, "assign");
            const int64_t i = sub.api_index_of(uid);
            if (i < 0 || soa.sex[i] != 0) refuse("NOT_FOUND", "");
            if (free_slots > 0) { chosen.push_back(i); --free_slots; ++applied; } else ++not_applied;
        }
        if (applied == 0 && not_applied > 0) refuse("CAPACITY_EXCEEDED", "");
        for (int64_t i : chosen) soa.swarm_site_id[i] = static_cast<int32_t>(id);
        acct["applied"] = applied; acct["not_applied"] = not_applied;
        acct["reason"] = not_applied > 0 ? Json("CAPACITY_EXCEEDED") : Json(nullptr);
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

Json add_entity_impl(Handle& h, const std::string& kind, const Json& d) {
    h.guard_idle();
    require_object(d, "an entity is an object");
    Json out = Json::object();
    if (kind == "mosquito") {
        const std::string sx = d.contains("sex") && d["sex"].is_string() ? d["sex"].get<std::string>() : "";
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
        Json rest = Json::object();
        for (auto it = d.begin(); it != d.end(); ++it)
            if (it.key() != "sex" && it.key() != "pos_x_m" && it.key() != "pos_y_m") rest[it.key()] = it.value();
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
    if (kind == "mosquito") {
        MosquitoSubmodel& sub = h.engine->submodel_mutable();
        const int64_t i = sub.api_index_of(id);
        if (i < 0) refuse("NOT_FOUND", "");
        sub.api_remove_at(i);
        return;
    }
    if (kind == "persona") {
        // The others keep their ids; the id of the removed person is not given again (the slots only grow).
        HumanCompartmentGrid* g = h.engine->human_population_mutable();
        if (!g) refuse("NOT_FOUND", "");
        const int64_t i = person_index(*g, id);
        if (i < 0) refuse("NOT_FOUND", "");
        auto seeds = people_seeds(*g);
        seeds.erase(seeds.begin() + i);
        rebuild_people(h, seeds);
        return;
    }
    if (kind == "charca") { remove_pool(h, id); return; }
    if (kind == "enjambre") { remove_swarm(h, id); return; }
    if (kind == "cohorte") {
        if (!pool_runtime(h).bank().api_set_count(static_cast<uint64_t>(id), 0)) refuse("NOT_FOUND", "");
        return;
    }
    refuse("NOT_IMPLEMENTED", "remove_entity(" + kind + ")");
}

Json edit_entity_impl(Handle& h, const std::string& kind, const Json& ident, const Json& changes) {
    h.guard_idle();
    require_object(changes, "the changes are an object");
    if (kind == "constante") {
        if (changes.contains("delete")) refuse("CONSTANT_NOT_DELETABLE", "");
        refuse("NOT_IMPLEMENTED", "edit_entity(constante)");
    }
    const int64_t id = int_of(ident, "id");
    if (kind == "mosquito") {
        MosquitoSubmodel& sub = h.engine->submodel_mutable();
        const int64_t i = sub.api_index_of(id);
        if (i < 0) refuse("NOT_FOUND", "");
        apply_mosquito_fields(h, i, changes, false);
        return Json::object();
    }
    if (kind == "charca") { edit_pool(h, id, changes); return Json::object(); }
    if (kind == "enjambre") return edit_swarm(h, id, changes);
    if (kind == "cohorte") {
        pool_runtime(h).bank().assign_uids();
        for (auto it = changes.begin(); it != changes.end(); ++it) if (it.key() != "n") refuse("IMMUTABLE_FIELD", it.key());
        if (!pool_runtime(h).bank().api_set_count(static_cast<uint64_t>(id), int_of(need_field(changes, "n"), "n"))) refuse("NOT_FOUND", "");
        return Json::object();
    }
    if (kind == "persona") {
        HumanCompartmentGrid* g = h.engine->human_population_mutable();
        const int64_t i = person_index(*g, id);
        if (i < 0) refuse("NOT_FOUND", "");
        auto seeds = people_seeds(*g);
        for (auto it = changes.begin(); it != changes.end(); ++it) {
            const std::string& k = it.key();
            if (k == "id") refuse("IMMUTABLE_FIELD", k);
            if (k == "cell" || k == "home_x_m" || k == "home_y_m") refuse("DERIVED_FIELD", k);
        }
        if (changes.contains("state")) {
            seeds[i].state = parse_person_state(string_of(changes["state"], "state"));
            seeds[i].timer_days = 0.0;     // the full period of the new state
        }
        if (changes.contains("home_cell")) {
            // Moving a person is "remove + add" (plan D15): a new id in the new cell, keeping everything the
            // person is (sex, state and the days left in it).
            const auto c = cell_arg(h, changes["home_cell"]);
            const AOI& aoi = h.engine->aoi();
            const double res = aoi.resolution_m;
            HumanSeed moved = seeds[i];
            moved.id = -1;                 // the new cell gives it its next slot: the old id is not used again (D15)
            moved.x = (c.second + 0.5) * res;
            moved.y = (cells_per_side_h(aoi) - 1 - c.first + 0.5) * res;
            seeds.erase(seeds.begin() + i);
            seeds.push_back(moved);
            rebuild_people(h, seeds);
            return Json::object();
        }
        rebuild_people(h, seeds);
        return Json::object();
    }
    refuse("NOT_IMPLEMENTED", "edit_entity(" + kind + ")");
}

}  // namespace

Json add_entity(Handle& h, const std::string& kind, const Json& d) {
    Json out = add_entity_impl(h, kind, d);
    h.entities_edited = true;
    h.log_edit("add", kind, out["id"], d);
    return out;
}

void remove_entity(Handle& h, const std::string& kind, int64_t id) {
    remove_entity_impl(h, kind, id);
    h.entities_edited = true;
    h.log_edit("remove", kind, Json(id), Json::object());
}

Json edit_entity(Handle& h, const std::string& kind, const Json& ident, const Json& changes) {
    Json out = edit_entity_impl(h, kind, ident, changes);
    h.entities_edited = true;
    h.log_edit("edit", kind, ident, changes);
    return out;
}

}  // namespace mal_abm_fast::state
