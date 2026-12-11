// SPDX-License-Identifier: MIT
// pybind11_module.cpp — Python binding of the ABM state API (plan abm-state-api, P1a).
//
// Additive: nothing in the engine changes. The module builds an `Engine` from a
// plain Python dict (an AOI, an env NetCDF, and a scenario: pools, adults, people),
// runs it day by day and reads its state. Only the walking skeleton is here
// (S0a, S1): create, run_until, completed_days, read of mosquitos and people.
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <atomic>
#include <chrono>
#include <condition_variable>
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
#include "mal_abm_fast/pool_oviposition.hpp"
#include <cmath>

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
    if (s == "EGG_MATURING") return GonotrophicState::EGG_MATURING;
    if (s == "OVIPOSITION_SEEKING") return GonotrophicState::OVIPOSITION_SEEKING;
    throw std::invalid_argument("unknown gonotrophic state: " + s);
}

// Public vocabulary of the gonotrophic state (the API reading and the editing orders).
const char* public_state(uint8_t s) {
    static const char* n[] = {"teneral", "mate_seeking", "host_seeking", "host_approach", "probing", "fed",
                              "resting", "egg_maturing", "gravid", "oviposition_seeking", "ovipositing"};
    return s < 11 ? n[s] : "?";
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

[[noreturn]] void refuse(const std::string& token, const std::string& msg = "") {
    throw std::runtime_error(token + ": " + msg);
}

struct CliHook;                              // the command-line run the state API drives (create_engine_cli)

// Engine handle: the run is a loop of whole days. The stop flag is honoured only at a
// day boundary; the engine is read or edited only while no day is being computed.
struct Handle {
    std::unique_ptr<Engine> engine;
    std::chrono::sys_days start;
    int32_t max_days = 0;
    int threads = 0;
    MobilityConfig mobility;
    bool mobility_on = false;                // the spec switched the daily mobility on
    std::vector<std::string> warnings;       // of the last run order (e.g. RUN_ENDED_BEFORE_DAY)
    bool cfg_dirty = false;                  // a constant was edited since the last day: re-derive at the boundary
    bool cold_start_dirty = false;           // the pluvial cold start was edited (only before the first day)
    bool entities_edited = false;            // an entity was added, removed or edited before the day: a re-seed would undo it
    ModelConfig cfg;                        // this engine's constants (plan D1, interim)
    py::list log;                            // edit log (accepted edits only)
    struct Override { int from_day; int cell; std::string var; double value; };
    std::vector<Override> overrides;
    std::string yaml_text;                   // the YAML with this engine's edits, empty until the first edit
    int32_t next_swarm_id = 0;

    std::atomic<bool> running{false}, stop_req{false}, broken{false};
    std::string broken_msg, broken_text;
    int broken_day = 0;
    std::mutex m;
    std::condition_variable cv;
    bool hold_released = true;
    int hold_day = -1;
    std::thread worker;
    int stop_target = -1;
    struct DayRecord { int day; int64_t adults, births, deaths, immatures, bitten; std::map<std::string, int64_t> pbs; };
    std::vector<DayRecord> history;

    // The engine of a command-line run (create_engine_cli) is owned by that run; it writes the same outputs.
    std::shared_ptr<CliHook> cli;
    std::function<void(int)> cli_after_day;
    std::function<void()> cli_finish;
    ~Handle();

    int completed() const { return (engine->current_date() - start).count(); }

    // One engine computes at a time: its own constants are installed in the process-wide
    // configuration before each day (interim form of the per-engine copy, plan D1/P4).
    static std::mutex& cfg_mutex() { static std::mutex m; return m; }
    // Day boundary (never mid-day: edits are refused while running): the structures that copied the
    // YAML when the engine was built are re-derived from this engine's constants, so that an edited
    // constant counts from the next day. The caller holds the process lock with `cfg` installed.
    void refresh_constants() {
        MosquitoSubmodel& sub = engine->submodel_mutable();
        sub.gonotrophic_params_mutable() = GonotrophicParams();
        sub.set_cascade(CascadeParams::for_species(sub.species_params().id), sub.micro_seed());
        if (PoolRuntime* pr = engine->pools_mutable()) pr->refresh_config();
        if (cold_start_dirty) {
            // the warm-up of the pluvial state starts again from the edited cold start (no day completed yet)
            engine->coordinator_mutable().reset_cold_start(static_cast<float>(load_config().pluvial.cold_start_z));
            cold_start_dirty = false;
        }
        if (TransmissionModel* tm = engine->transmission_mutable()) {
            TransmissionParams& tp = tm->params_mutable();
            const TransmissionParams fresh;                       // reads the installed constants
            tp.beta_hv = fresh.beta_hv; tp.beta_vh = fresh.beta_vh;
            tp.human_incubation_days = fresh.human_incubation_days;
            tp.human_infectious_days = fresh.human_infectious_days;
            tp.immunity_duration_days = fresh.immunity_duration_days;
        }
        if (HumanCompartmentGrid* g = engine->human_population_mutable()) {
            const TransmissionCfg& tc = load_config().transmission;
            g->set_durations(tc.human_incubation_days, tc.human_infectious_days, tc.human_immunity_days);
            MobilityConfig mc = make_mobility_config(load_config().mobility);
            if (!mobility_on) mc.out_radius_person_m = 0.0f;
            mobility = mc;
            g->set_mobility(mc);
        }
    }
    void step_locked() {
        std::lock_guard<std::mutex> lk(cfg_mutex());
        mutable_config_for_state_api() = cfg;
        // The species row is copied once at construction: refresh the fields read from the YAML.
        MosquitoSubmodel& sub = engine->submodel_mutable();
        SpeciesParams sp = sub.species_params();
        const SpeciesParams fresh = species_params_for(sp.id);
        sp.activity_weights = fresh.activity_weights;
        sp.pref_human = fresh.pref_human; sp.pref_cattle = fresh.pref_cattle; sp.pref_goat = fresh.pref_goat;
        sp.pref_sheep = fresh.pref_sheep; sp.pref_wildlife = fresh.pref_wildlife; sp.p_animal = fresh.p_animal;
        sp.salinity_opt_ppt = fresh.salinity_opt_ppt; sp.salinity_hi_tol_ppt = fresh.salinity_hi_tol_ppt;
        sp.salinity_slope = fresh.salinity_slope; sp.male_ratio = fresh.male_ratio;
        sp.male_daily_survival = fresh.male_daily_survival;
        sub.set_species(sp);
        if (cfg_dirty) { refresh_constants(); cfg_dirty = false; }
        const int day_index = completed();
        engine->step();
        if (cli_after_day) cli_after_day(day_index);     // what the command line writes after each day
    }
    void join() { if (worker.joinable()) worker.join(); }

    void release_all() {
        { std::lock_guard<std::mutex> lk(m); stop_req = true; hold_released = true; hold_day = -1; }
        cv.notify_all();
        join();
    }

    void apply_threads() {
        if (threads > 0) { omp_set_num_threads(threads); engine->set_flight_threads(threads); }
    }

    void run_loop(int target) {
        while (completed() < target && (hold_day != -1 || !stop_req.load())) {
            const int next = completed() + 1;
            if (hold_day == next) {
                std::unique_lock<std::mutex> lk(m);
                hold_day = -1;
                cv.wait(lk, [&] { return hold_released; });
            }
            try {
                step_locked();
                record_day();
            } catch (const std::exception& e) {
                broken = true; broken_day = next;
                broken_msg = std::string(e.what()).find("max-population") != std::string::npos
                                 ? "POPULATION_MAX" : std::string("ENGINE_FAILED");
                broken_text = e.what();
                break;
            }
        }
        running = false;
    }

    void record_day() {
        DayRecord r{completed(), 0, 0, 0, 0, 0, {}};
        const DailyStats& st = engine->last_day_stats();
        r.adults = st.n_adults; r.births = st.n_births; r.deaths = st.n_deaths;
        if (const PoolRuntime* pr = engine->pools()) {
            const auto& b = pr->bank();
            r.immatures = static_cast<int64_t>(b.total_by_stage(AquaticStage::EGG) + b.total_by_stage(AquaticStage::LARVA) +
                                               b.total_by_stage(AquaticStage::PUPA));
        }
        static const char* pn[] = {"susceptible", "expuesto", "infeccioso", "recuperado"};
        if (const HumanCompartmentGrid* g = engine->human_population()) {
            const HumanSoA& hs = g->people();
            for (size_t i = 0; i < hs.size(); ++i) r.pbs[pn[hs.state[i] < 4 ? hs.state[i] : 0]]++;
        }
        for (const auto& e : engine->submodel().bite_ledger().events_today()) if (e.human_id >= 0) r.bitten++;
        history.push_back(std::move(r));
    }

    void guard_idle() {
        if (broken) refuse("ENGINE_BROKEN", broken_msg);
        if (running) refuse("RUN_IN_PROGRESS", "the run is in progress");
    }
    void guard_readable() { if (running) refuse("RUN_IN_PROGRESS", "the run is in progress"); }

    // Returns the day reached. `day` beyond the end stops at the end.
    int run_until(int day) {
        join();
        guard_idle();
        if (day < completed()) refuse("DAY_PASSED", "day already passed");
        const int target = std::min(day, max_days);
        stop_req = false; running = true;
        apply_threads();
        run_loop(target);
        if (broken) refuse(broken_msg, broken_text);
        warnings.clear();
        if (completed() < day) warnings.push_back("RUN_ENDED_BEFORE_DAY");   // the order asked for more days than were run
        return completed();
    }

    void stop_in(int n) { guard_idle(); stop_target = completed() + n; }

    int continue_run(int until) {
        join();
        guard_idle();
        if (completed() >= max_days) refuse("RUN_ENDED", "the simulation ended");
        int target = until >= 0 ? until : max_days;
        if (stop_target >= 0) { target = std::min(target, stop_target); stop_target = -1; }
        return run_until(std::max(target, completed()));
    }

    void launch(int hold, int until) {
        join();
        guard_idle();
        { std::lock_guard<std::mutex> lk(m); hold_day = hold; hold_released = false; stop_req = false; }
        running = true;
        apply_threads();
        const int target = std::min(until >= 0 ? until : max_days, max_days);
        worker = std::thread([this, target] { run_loop(target); });
    }
    void release_hold() { { std::lock_guard<std::mutex> lk(m); hold_released = true; } cv.notify_all(); }
    void wait_idle() { join(); }
    void stop_now() { stop_req = true; }
};

// Cell of a position under the API's definition (plan §2): origin SW, x east, y north;
// north and west borders belong to the cell, south and east do not.
py::tuple api_cell(const AOI& aoi, double x, double y) {
    int32_t r = 0, c = 0;
    xy_to_cell(aoi, x, y, r, c);               // the single definition (aoi.hpp)
    return py::make_tuple(r, c);
}

// Constants read only while the engine is built (the generation of the pools and of the swarm sites,
// the ingest of the host landscape, the weights of the seeding): editing one on a built engine would
// change nothing, so the edit is refused (READ_ONLY) instead of being accepted without effect.
bool is_construction_constant(const std::string& path) {
    static const std::set<std::string> s = [] {
        std::set<std::string> u; std::ifstream f(MAL_CONSTRUCTION_CONSTANTS_FILE);
        for (std::string line; std::getline(f, line);) if (!line.empty()) u.insert(line);
        return u; }();
    return s.count(path) > 0;
}

// The classes of constants the engine cannot take an edit of (src/constants_*.txt, generated by
// tools/gen_unused_constants.py): unused (no reader at all), python_only (only the Python pipeline reads
// it), construction (read while the engine is built). The initial condition is a further case, accepted
// before the first day only (change_constant).
bool is_unused_constant(const std::string& path) {
    static const std::set<std::string> s = [] {
        std::set<std::string> u; std::ifstream f(MAL_UNUSED_CONSTANTS_FILE);
        for (std::string line; std::getline(f, line);) if (!line.empty()) u.insert(line);
        return u; }();
    return s.count(path) > 0;
}

// Constants the engine copies only into the identity of a loaded artefact (the hash that validates a round
// model): no dynamic reads them, so an edit would leave the loaded artefact out of step without a sign.
bool is_identity_constant(const std::string& path) {
    static const std::set<std::string> s = [] {
        std::set<std::string> u; std::ifstream f(MAL_IDENTITY_CONSTANTS_FILE);
        for (std::string line; std::getline(f, line);) if (!line.empty()) u.insert(line);
        return u; }();
    return s.count(path) > 0;
}

bool is_python_only_constant(const std::string& path) {
    static const std::set<std::string> s = [] {
        std::set<std::string> u; std::ifstream f(MAL_PYTHON_ONLY_CONSTANTS_FILE);
        for (std::string line; std::getline(f, line);) if (!line.empty()) u.insert(line);
        return u; }();
    return s.count(path) > 0;
}

// Initial conditions: an edit counts only while no day has been completed. The pluvial warm-up
// (pluvial.cold_start_z) is applied when the engine is built and again at the first day boundary; the initial
// seeding (transmission.initial_human_prevalence, transmission.initial_vector_infected_frac) is applied again at
// once (apply_initial_seeding), since the state is still the one the engine was built with.
bool is_initial_constant(const std::string& path) {
    return path == "pluvial.cold_start_z" || path == "transmission.initial_human_prevalence" ||
           path == "transmission.initial_vector_infected_frac";
}

// The reasons of the constants that an edit cannot change whatever the value, one line per constant
// (path TAB reason), written by tools/gen_unused_constants.py into src/constants_api_fixed.txt.
const std::map<std::string, std::string>& api_fixed_table() {
    static const std::map<std::string, std::string> t = [] {
        std::map<std::string, std::string> m; std::ifstream f(MAL_API_FIXED_CONSTANTS_FILE);
        for (std::string line; std::getline(f, line);) {
            const auto tab = line.find('\t');
            if (tab != std::string::npos) m[line.substr(0, tab)] = line.substr(tab + 1);
        }
        return m; }();
    return t;
}

// The reason why an edit cannot change the state of this engine, whatever the value (empty when the constant is
// editable). Refused as READ_ONLY.
//  - the table above (a string constant, or a constant only the command-line GIF reads).
//  - mobility.male_fraction_default with a hosts landscape: the sex of the people comes from the landscape
//    (the default is only its fallback when there is none).
std::string api_fixed_reason(const Handle& h, const std::string& path) {
    if (const auto it = api_fixed_table().find(path); it != api_fixed_table().end()) return it->second;
    if (path == "mobility.male_fraction_default" && h.engine && h.engine->host_landscape())
        return "with a hosts landscape the sex comes from the landscape";
    return "";
}

// The uniform seeding of the people makes them itself: explicit people (a scenario) carry the timers they were given.
void check_uniform_people(const Handle& h) {
    const HumanCompartmentGrid* g = h.engine->human_population();
    if (g && g->individuals_set()) refuse("READ_ONLY", "the people were given one by one: the uniform seeding does not make them");
}

// The seeding of this engine (the transmission model) reads the two initial seeding constants only when it is on
// (and the human one only in the uniform-legacy mode): a refusal says why, before any edit.
void check_initial_seeding(const Handle& h, const std::string& path) {
    if (h.completed() > 0) refuse("READ_ONLY", "initial condition: only before the first day");
    const TransmissionModel* tm = h.engine->transmission();
    if (!tm) refuse("READ_ONLY", "the transmission model is off: nothing seeds it");
    if (path == "transmission.initial_human_prevalence" && tm->params().human_seeding_mode != "uniform-legacy")
        refuse("READ_ONLY", "only the uniform-legacy seeding mode reads it");
    if (h.entities_edited) refuse("READ_ONLY", "entity edits were made before the first day");
    if (path == "transmission.initial_human_prevalence") check_uniform_people(h);
}

// An edit of the infectious period before the first day re-seeds the people, whose timers the seeding sets
// (init(): timer = 1 + slot % infectious days). Refused where that re-seed would undo an entity edit. Without the
// transmission model nothing is seeded, and explicit people (a scenario) keep the timers they were given: the edit
// counts from the next day for them.
void check_infectious_days(const Handle& h) {
    if (h.completed() > 0 || !h.engine->transmission()) return;
    if (h.entities_edited) refuse("READ_ONLY", "entity edits were made before the first day");
}

// Re-seeds the people with the edited infectious period: the seeding of build is uniform-legacy with the initial
// prevalence, or nothing (0) in the other modes. Explicit people are not re-seeded (the uniform seeding never made them).
void apply_infectious_days(Handle& h, const ModelConfig& fresh) {
    TransmissionModel* tm = h.engine->transmission_mutable();
    if (tm->human_grid_mutable().individuals_set()) return;
    const TransmissionParams& tp = tm->params();
    const double p = tp.human_seeding_mode == "uniform-legacy" ? tp.initial_human_prevalence : 0.0;
    tm->human_grid_mutable().reseed_uniform(p, fresh.transmission.human_infectious_days);
}

// Applies an initial seeding edit at once: before the first day the state is still the one the engine was built
// with, so the people (or the females) are seeded again with the edited value.
void apply_initial_seeding(Handle& h, const std::string& path, const ModelConfig& fresh) {
    TransmissionModel* tm = h.engine->transmission_mutable();
    if (path == "transmission.initial_human_prevalence") {
        const double p = fresh.transmission.initial_human_prevalence;
        tm->params_mutable().initial_human_prevalence = p;
        tm->human_grid_mutable().reseed_uniform(p, tm->human_grid_mutable().infectious_days());
    } else {
        const double f = fresh.transmission.initial_vector_infected_frac;
        tm->params_mutable().initial_vector_infected_frac = f;
        tm->reseed_vector_infections(h.engine->submodel_mutable().soa_mutable(), f);
    }
}

const ModelConfig& pristine_config() {
    static const ModelConfig p = load_config();   // read once, before any engine installs its own
    return p;
}

std::unique_ptr<Handle> create_engine(const py::dict& spec) {
    std::lock_guard<std::mutex> cfg_lock(Handle::cfg_mutex());
    mutable_config_for_state_api() = pristine_config();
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
    if (spec.contains("z_fixed") && spec["z_fixed"].is_none()) sc->z_fixed.reset();   // moisture follows the climate rain
    else sc->z_fixed = get<double>(spec, "z_fixed", 1.0);
    uint32_t pid = 0;
    for (auto item : get<py::list>(spec, "pools", py::list())) {
        auto p = item.cast<py::dict>();
        ScenarioPool pool;
        pool.id = pid++;
        pool.x = p["x"].cast<double>();
        pool.y = p["y"].cast<double>();
        pool.area_m2 = get<double>(p, "area_m2", 100.0);
        pool.xi = get<double>(p, "xi", 0.0);
        pool.type = PoolType::Open;
        sc->pools.push_back(pool);
    }
    for (auto item : get<py::list>(spec, "aquatic", py::list())) {
        auto a = item.cast<py::dict>();
        ScenarioAquatic aq;
        const std::string st = get<std::string>(a, "stage", "egg");
        aq.stage = st == "pupa" ? AquaticStage::PUPA : (st == "larva" ? AquaticStage::LARVA : AquaticStage::EGG);
        aq.instar = static_cast<uint8_t>(get<int>(a, "instar", aq.stage == AquaticStage::LARVA ? 1 : 0));
        aq.development = static_cast<float>(get<double>(a, "development", 0.0));
        aq.count = a["count"].cast<int64_t>();
        aq.pool_id = a["pool"].cast<int64_t>();
        sc->aquatic.push_back(aq);
    }
    int32_t sid = 0;
    std::vector<int64_t> capacities;
    for (auto item : get<py::list>(spec, "swarm_sites", py::list())) {
        auto w = item.cast<py::dict>();
        SwarmSite site;
        site.id = sid++;
        site.x_m = w["x"].cast<double>();
        site.y_m = w["y"].cast<double>();
        site.marker_type = "state-api";
        sc->swarm_sites.push_back(site);
        capacities.push_back(get<int64_t>(w, "capacity", 100));
    }
    for (auto item : get<py::list>(spec, "adults", py::list())) {
        auto a = item.cast<py::dict>();
        ScenarioAgent ag;
        if (a.contains("lat") && a.contains("lon")) {
            // Metric convention (plan §2, P1b): the east-west scale uses the cosine of the point's own latitude.
            const double lat = a["lat"].cast<double>(), lon = a["lon"].cast<double>();
            const double mpd = kMetresPerDegLat();
            ag.x = (lon - aoi.west) * mpd * std::cos(lat * M_PI / 180.0);
            ag.y = (lat - aoi.south) * mpd;
        } else {
            ag.x = a["x"].cast<double>();
            ag.y = a["y"].cast<double>();
        }
        ag.sex = get<std::string>(a, "sex", "female") == "male" ? AdultSex::MALE : AdultSex::FEMALE;
        ag.state = parse_state(get<std::string>(a, "state", "HOST_SEEKING"));
        ag.age_days = get<int>(a, "age_days", 0);
        ag.inseminated = get<bool>(a, "inseminated", false);
        ag.swarm_site_id = get<int>(a, "swarm_site", kSwarmSitePending);
        sc->agents.push_back(ag);
    }
    for (auto item : get<py::list>(spec, "people", py::list())) {
        auto h = item.cast<py::dict>();
        ScenarioHuman hs;
        hs.x = h["x"].cast<double>();
        hs.y = h["y"].cast<double>();
        hs.state = get<std::string>(h, "state", "SUSCEPTIBLE");
        hs.timer_days = get<double>(h, "timer_days", 0.0);
        sc->humans.push_back(hs);
    }
    {   // the seeding must respect the capacity of each swarm (plan D-capacity, S43d)
        std::map<int32_t, int64_t> assigned;
        for (const auto& a : sc->agents) if (a.sex == AdultSex::MALE && a.swarm_site_id >= 0) ++assigned[a.swarm_site_id];
        for (const auto& kv : assigned)
            if (kv.first < static_cast<int32_t>(capacities.size()) && kv.second > capacities[static_cast<size_t>(kv.first)])
                refuse("CAPACITY_EXCEEDED", "");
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
    h->threads = get<int>(spec, "threads", 0);
    TransmissionParams tp;
    if (get<bool>(spec, "transmission", false)) {
        tp.enabled = true;
        tp.immunity_enabled = get<bool>(spec, "immunity", false);
    }
    // Optional wind field (NetCDF with u100/v100, as the command line's --wind-field): without it the
    // migration by wind and the flight hours of the dispersal section have no field to act on.
    h->engine = std::make_unique<Engine>(aoi, spec["env_path"].cast<std::string>(), rng, start, 0, cfg,
                                         get<std::string>(spec, "hosts_path", ""),
                                         get<std::string>(spec, "wind_field_path", ""), tp,
                                         PoolRunOptions{sc->seed, ""});
    if (HumanCompartmentGrid* g = h->engine->human_population_mutable()) {
        MobilityConfig mc = make_mobility_config(load_config().mobility);
        if (!get<bool>(spec, "mobility", false)) mc.out_radius_person_m = 0.0f;   // the reference field has it off
        g->set_mobility(mc);
        h->mobility = mc;
        h->mobility_on = get<bool>(spec, "mobility", false);
    }
    h->cfg = pristine_config();
    Handle* hp = h.get();
    h->engine->set_forcing_hook([hp](int32_t day_index, ClimateEngine& c) {
        for (const auto& o : hp->overrides)
            if (day_index + 1 >= o.from_day && static_cast<size_t>(o.cell) < c.rain_mutable().size()) c.rain_mutable()[static_cast<size_t>(o.cell)] = static_cast<float>(o.value);
    });
    h->log = py::list();
    h->engine->set_heuristic_mode(HeuristicMode::ORACLE);
    if (!capacities.empty()) h->engine->submodel_mutable().set_swarm_capacities(capacities);
    h->next_swarm_id = sid;
    if (PoolRuntime* pr = h->engine->pools_mutable()) pr->api_seed_now();
    const int64_t cap = get<int64_t>(spec, "population_limit", 0);
    if (cap > 0) h->engine->set_max_population(cap);
    return h;
}

// The command-line run, driven from the state API: the same code builds the engine and writes the files.
struct CliHook : RunHook {
    std::mutex m;
    std::condition_variable cv;
    bool ready = false, ended = false, close = false;
    int rc = 0;
    std::string msg;
    Engine* eng = nullptr;
    std::chrono::sys_days start{};
    int days = 0;
    std::function<void(int)> after_day;
    std::function<void()> finish;
    std::thread thread;

    void drive(Engine& engine, int d, std::chrono::sys_days s, const std::function<void(int)>& ad,
               const std::function<void()>& fin) override {
        {
            std::lock_guard<std::mutex> lk(m);
            eng = &engine; start = s; days = d; after_day = ad; finish = fin; ready = true;
        }
        cv.notify_all();
        std::unique_lock<std::mutex> lk(m);
        cv.wait(lk, [&] { return close; });          // the run's locals stay alive until the handle closes
    }
};

Handle::~Handle() {
    release_all();
    if (cli) {
        engine.release();                            // owned by the command-line run
        { std::lock_guard<std::mutex> lk(cli->m); cli->close = true; }
        cli->cv.notify_all();
        if (cli->thread.joinable()) cli->thread.join();
    }
}

std::unique_ptr<Handle> create_engine_cli(const std::vector<std::string>& args) {
    auto h = std::make_unique<Handle>();
    h->cli = std::make_shared<CliHook>();
    std::shared_ptr<CliHook> hook = h->cli;
    {
        py::gil_scoped_release nogil;
        std::lock_guard<std::mutex> cfg_lock(Handle::cfg_mutex());
        mutable_config_for_state_api() = pristine_config();
        std::vector<std::string> argv_s{"mal_abm_fast", "run"};
        argv_s.insert(argv_s.end(), args.begin(), args.end());
        hook->thread = std::thread([hook, argv_s]() mutable {
            std::vector<char*> av;
            for (auto& s : argv_s) av.push_back(s.data());
            try {
                hook->rc = run_cli(static_cast<int>(av.size()), av.data(), hook.get());
            } catch (const RunFailed& f) {
                hook->rc = f.code;
            } catch (const std::exception& e) {
                hook->rc = 1; hook->msg = e.what();
            }
            { std::lock_guard<std::mutex> lk(hook->m); hook->ended = true; }
            hook->cv.notify_all();
        });
        std::unique_lock<std::mutex> lk(hook->m);
        hook->cv.wait(lk, [&] { return hook->ready || hook->ended; });
    }
    if (!hook->ready) {
        if (hook->thread.joinable()) hook->thread.join();
        h->cli.reset();
        refuse("ENGINE_FAILED", "the command-line run did not start (code " + std::to_string(hook->rc) + ") " + hook->msg);
    }
    h->engine.reset(hook->eng);
    h->start = hook->start;
    h->max_days = hook->days;
    h->cli_after_day = hook->after_day;
    h->cli_finish = hook->finish;
    h->cfg = pristine_config();
    if (HumanCompartmentGrid* g = h->engine->human_population_mutable()) {
        h->mobility = make_mobility_config(load_config().mobility);
        h->mobility_on = h->mobility.enabled();
        (void)g;
    }
    Handle* hp = h.get();
    h->engine->set_forcing_hook([hp](int32_t day_index, ClimateEngine& c) {
        for (const auto& o : hp->overrides)
            if (day_index + 1 >= o.from_day && static_cast<size_t>(o.cell) < c.rain_mutable().size()) c.rain_mutable()[static_cast<size_t>(o.cell)] = static_cast<float>(o.value);
    });
    h->log = py::list();
    return h;
}

// The files the command line writes at the end of the run (final snapshot, cohort log, run manifest...).
void write_outputs(Handle& h) {
    h.guard_idle();
    if (!h.cli_finish) refuse("NOT_IMPLEMENTED", "write_outputs(engine not built from the command line)");
    h.cli_finish();
}

py::list read_mosquitos(Handle& h) {
    h.guard_readable();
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
        m["cell"] = api_cell(aoi, s.pos_x[i], s.pos_y[i]);
        m["age_days"] = h.completed() - static_cast<int>(s.born_day[i]);
        m["gonotrophic_state"] = public_state(s.gonotrophic_state[i]);
        m["days_in_state"] = static_cast<int>(s.gonotrophic_timer[i]);
        m["cycles_completed"] = static_cast<int>(s.gonotrophic_cycles[i]);
        m["infection_state"] = s.vector_state[i] == 2 ? "infeccioso" : (s.vector_state[i] == 1 ? "expuesto" : "susceptible");
        m["incubation_progress"] = static_cast<double>(s.parasite_eip_progress[i]);
        if (s.target_pool_id[i] == kNoPool) m["destination_pool"] = py::none();
        else m["destination_pool"] = static_cast<int64_t>(s.target_pool_id[i]);
        if (s.sex[i] == 1) {
            m["swarm_status"] = py::none();
            m["swarm_site_id"] = py::none();
            m["inseminated"] = s.inseminated[i] != 0;
            m["nights_uninseminated"] = static_cast<int>(s.nights_uninseminated[i]);
        } else {
            const int32_t site = s.swarm_site_id[i];
            m["swarm_status"] = site >= 0 ? "en sitio" : (site == kSwarmSitePending ? "pendiente" : "suelto");
            m["swarm_site_id"] = site >= 0 ? py::cast(site) : py::none();
            m["inseminated"] = py::none();
            m["nights_uninseminated"] = py::none();
        }
        out.append(m);
    }
    return out;
}

py::list read_people(Handle& h) {
    h.guard_readable();
    py::list out;
    const HumanCompartmentGrid* g = h.engine->human_population();
    if (!g) return out;
    const HumanSoA& s = g->people();
    for (size_t i = 0; i < s.size(); ++i) {
        py::dict p;
        p["id"] = s.human_id[i];
        p["pos_x_m"] = static_cast<double>(s.cur_x[i]);
        p["pos_y_m"] = static_cast<double>(s.cur_y[i]);
        static const char* pn[] = {"susceptible", "expuesto", "infeccioso", "recuperado"};
        const uint8_t st = s.state[i];
        p["state"] = pn[st < 4 ? st : 0];
        p["days_left"] = st == 0 ? py::object(py::none()) : py::object(py::int_(static_cast<int>(s.timer[i])));
        p["sex"] = s.male[i] ? "male" : "female";
        p["home_x_m"] = static_cast<double>(s.home_x[i]);
        p["home_y_m"] = static_cast<double>(s.home_y[i]);
        {
            const int32_t W = h.engine->aoi().cells_per_side();
            p["home_cell"] = py::make_tuple(s.cell_id[i] / W, s.cell_id[i] % W);
            p["cell"] = api_cell(h.engine->aoi(), s.cur_x[i], s.cur_y[i]);
        }
        out.append(p);
    }
    return out;
}


py::list read_bites(Handle& h, int day = -1) {
    h.guard_readable();
    // The bites are those of the last completed day only (plan S15b).
    if (day >= 0 && day != h.completed()) refuse("DAY_UNAVAILABLE", "that day is no longer available");
    py::list out;
    for (const auto& e : h.engine->submodel().bite_ledger().events_today()) {
        py::dict b;
        b["mosquito"] = e.mosquito_uid;
        if (e.human_id >= 0) b["person"] = py::cast(e.human_id); else b["person"] = "animal";
        b["day_phase"] = static_cast<int>(e.phase);
        b["cell"] = py::make_tuple(e.row, e.col);
        b["pos_x_m"] = static_cast<double>(e.x);
        b["pos_y_m"] = static_cast<double>(e.y);
        b["exposed"] = e.new_infection;
        out.append(b);
    }
    return out;
}

py::list read_pools(Handle& h) {
    h.guard_readable();
    py::list out;
    const PoolRuntime* pr = h.engine->pools();
    if (!pr) return out;
    const IPoolWorld& w = pr->world();
    static const char* tn[] = {"open", "crop", "urban", "surface", "wetland"};
    for (size_t i = 0; i < w.size(); ++i) {
        const Pool& p = w.pool(static_cast<uint32_t>(i));
        if (static_cast<const PoolWorld&>(w).removed(p.id)) continue;
        py::dict d;
        d["id"] = static_cast<int64_t>(p.id);
        d["pos_x_m"] = static_cast<double>(p.x);
        d["pos_y_m"] = static_cast<double>(p.y);
        d["cell"] = api_cell(h.engine->aoi(), p.x, p.y);
        d["area_m2"] = static_cast<double>(p.area_m2);
        d["type"] = p.xi == 0.0f ? "permanent" : "temporary";
        d["habitat"] = tn[static_cast<int>(p.type)];
        d["wet"] = w.is_wet(p.id);
        d["dry_streak_days"] = w.dry_streak_days(p.id);
        d["eggs"] = static_cast<int64_t>(pr->bank().count_by_stage(p.id, AquaticStage::EGG));
        d["larvae"] = static_cast<int64_t>(pr->bank().count_by_stage(p.id, AquaticStage::LARVA));
        d["pupae"] = static_cast<int64_t>(pr->bank().count_by_stage(p.id, AquaticStage::PUPA));
        out.append(d);
    }
    return out;
}

py::list read_cohorts(Handle& h) {
    h.guard_readable();
    py::list out;
    const PoolRuntime* pr = h.engine->pools();
    if (!pr) return out;
    static const char* sn[] = {"huevo", "larva", "pupa"};
    const_cast<PoolRuntime*>(pr)->bank().assign_uids();
    for (const auto& c : pr->bank().subcohorts()) {
        const int64_t id = static_cast<int64_t>(c.uid);
        if (c.count <= 0) continue;
        py::dict d;
        d["id"] = id;
        d["pool"] = static_cast<int64_t>(c.pool_id);
        d["arrival_day"] = c.arrival_day;
        d["stage"] = sn[static_cast<int>(c.stage)];
        d["instar"] = static_cast<int>(c.instar);
        d["n"] = c.count;
        out.append(d);
    }
    return out;
}

py::list read_swarms(Handle& h) {
    h.guard_readable();
    py::list out;
    const SwarmSiteField* f = h.engine->submodel().swarm_field();
    if (!f) return out;
    const MosquitoSoA& s = h.engine->submodel().soa();
    const auto& caps = h.engine->submodel().swarm_capacities();
    const auto& sites = f->sites();
    for (size_t k = 0; k < sites.size(); ++k) {
        int64_t occ = 0;
        for (int64_t i = 0; i < s.n_alive; ++i)
            if (s.stage[i] == 1 && s.sex[i] == 0 && s.swarm_site_id[i] == sites[k].id) ++occ;
        py::dict d;
        d["id"] = sites[k].id;
        d["pos_x_m"] = sites[k].x_m;
        d["pos_y_m"] = sites[k].y_m;
        d["cell"] = api_cell(h.engine->aoi(), sites[k].x_m, sites[k].y_m);
        d["capacity"] = k < caps.size() ? caps[k] : static_cast<int64_t>(0);
        d["occupancy"] = occ;
        out.append(d);
    }
    return out;
}

py::list read_stats(Handle& h) {
    h.guard_readable();
    py::list out;
    for (const auto& r : h.history) {
        py::dict d;
        d["day"] = r.day; d["adults"] = r.adults; d["births"] = r.births; d["deaths"] = r.deaths;
        d["immatures_total"] = r.immatures; d["people_bitten"] = r.bitten;
        py::dict pbs;
        for (const auto& kv : r.pbs) pbs[py::str(kv.first)] = kv.second;
        d["people_by_state"] = pbs;
        out.append(d);
    }
    return out;
}


// The constants of the engine: every parsed key with its value, type and "unused" mark
// (no engine source reads it). `species.<id>` is also offered as a table.

// Constants of one engine as a flat "dotted.key" -> value JSON, plus the `species.active.<key>`
// aliases of the active species.
::nlohmann::json constants_json(const Handle& h) {
    ::nlohmann::json j = config_to_json(h.cfg);
    const std::string act = "species." + h.cfg.species.default_species + ".";
    ::nlohmann::json extra = ::nlohmann::json::object();
    for (auto it = j.begin(); it != j.end(); ++it)
        if (it.key().rfind(act, 0) == 0) extra["species.active." + it.key().substr(act.size())] = it.value();
    for (auto it = extra.begin(); it != extra.end(); ++it) j[it.key()] = it.value();
    return j;
}

std::string resolve_alias(const Handle& h, std::string path) {
    if (path.rfind("species.active.", 0) == 0) path = "species." + h.cfg.species.default_species + "." + path.substr(15);
    return path;
}

std::string literal_of(const py::object& v) {
    std::ostringstream o;
    if (py::isinstance<py::bool_>(v)) return v.cast<bool>() ? "true" : "false";
    if (py::isinstance<py::int_>(v)) { o << v.cast<int64_t>(); return o.str(); }
    if (py::isinstance<py::float_>(v)) { o.precision(17); o << v.cast<double>(); return o.str(); }
    if (py::isinstance<py::list>(v)) {
        o << "[";
        bool first = true;
        for (auto e : v) { if (!first) o << ", "; first = false; o << literal_of(py::reinterpret_borrow<py::object>(e)); }
        o << "]";
        return o.str();
    }
    refuse("NOT_IMPLEMENTED", "change_constant(string)");
}

// Replace the value of the YAML key `path` (nested mappings, indentation = depth) keeping its comment.
std::string yaml_set(const std::string& text, const std::vector<std::string>& path, const std::string& literal, bool& found) {
    std::istringstream in(text);
    std::vector<std::string> lines;
    for (std::string l; std::getline(in, l);) lines.push_back(l);
    std::vector<std::pair<int, std::string>> stack;      // (indent, key) of the enclosing mappings
    static const std::regex key_re(R"(^(\s*)([A-Za-z0-9_\-\.]+):(.*)$)");
    found = false;
    for (auto& line : lines) {
        std::smatch m;
        if (!std::regex_match(line, m, key_re)) continue;
        const int indent = static_cast<int>(m[1].str().size());
        if (!m[1].str().empty() && m[1].str()[0] == '#') continue;
        while (!stack.empty() && stack.back().first >= indent) stack.pop_back();
        const std::string key = m[2].str();
        std::vector<std::string> here;
        for (auto& e : stack) here.push_back(e.second);
        here.push_back(key);
        if (here == path) {
            const std::string rest = m[3].str();
            std::string comment;
            const auto hash = rest.find(" #");
            if (hash != std::string::npos) comment = rest.substr(hash);
            line = m[1].str() + key + ": " + literal + (comment.empty() ? "" : "   " + comment.substr(1));
            found = true;
            break;
        }
        stack.emplace_back(indent, key);
    }
    std::ostringstream out;
    for (auto& l : lines) out << l << "\n";
    return out.str();
}

std::string type_of_json(const ::nlohmann::json& v) {
    if (v.is_boolean()) return "boolean";
    if (v.is_number_integer()) return "integer";
    if (v.is_number()) return "number";
    if (v.is_string()) return "string";
    return "list";
}

void log_edit(Handle& h, const std::string& op, const std::string& kind, const py::object& object, const py::dict& values) {
    py::dict e;
    e["day"] = h.completed(); e["op"] = op; e["kind"] = kind; e["object"] = object; e["values"] = values;
    h.log.append(e);
}

void change_constant(Handle& h, const std::string& raw_path, const py::object& value) {
    h.guard_idle();
    const std::string path = resolve_alias(h, raw_path);
    const auto j = config_to_json(h.cfg);
    if (!j.contains(path)) refuse("NOT_FOUND", "");
    // unused constants are read-only
    if (is_unused_constant(path)) refuse("READ_ONLY", "no reader of it reaches the state or an output");
    if (is_python_only_constant(path)) refuse("READ_ONLY", "read by the Python pipeline, not by the engine");
    if (is_identity_constant(path)) refuse("READ_ONLY", "does not drive the dynamics: the speed gate is not implemented; it only enters the cascade parameter hash that validates the loaded round model");
    // the reason of the table comes before the construction class: a construction constant may have its own reason
    if (const std::string why = api_fixed_reason(h, path); !why.empty()) refuse("READ_ONLY", why);
    if (is_construction_constant(path)) refuse("READ_ONLY", "the constant is read only while the engine is built");
    const std::string want = type_of_json(j[path]);
    // a string constant is chosen when the engine is built: the state API edits numbers, booleans and lists only
    if (want == "string") refuse("READ_ONLY", "a string constant: the state API edits numbers, booleans and lists only");
    if (path == "pluvial.cold_start_z" && h.completed() > 0) refuse("READ_ONLY", "initial condition: only before the first day");
    if (path == "transmission.initial_human_prevalence" || path == "transmission.initial_vector_infected_frac")
        check_initial_seeding(h, path);
    if (path == "transmission.human_infectious_days") check_infectious_days(h);
    const bool is_bool = py::isinstance<py::bool_>(value);
    const bool is_int = py::isinstance<py::int_>(value) && !is_bool;
    const bool is_flt = py::isinstance<py::float_>(value);
    const bool is_list = py::isinstance<py::list>(value);
    const bool ok = (want == "boolean" && is_bool) || (want == "integer" && is_int) ||
                    (want == "number" && (is_int || is_flt)) || (want == "list" && is_list) ||
                    (want == "string" && py::isinstance<py::str>(value));
    if (!ok) refuse("WRONG_TYPE", "");
    // locate the YAML source
    std::ifstream f(resolve_config_path());
    std::stringstream buf; buf << f.rdbuf();
    std::vector<std::string> parts;
    { std::stringstream ss(path); for (std::string p; std::getline(ss, p, '.');) parts.push_back(p); }
    bool found = false;
    const std::string edited = yaml_set(h.yaml_text.empty() ? buf.str() : h.yaml_text, parts, literal_of(value), found);
    if (!found) refuse("NOT_IMPLEMENTED", "change_constant(" + path + ")");
    const auto tmp = std::filesystem::temp_directory_path() / ("abm_state_cfg_" + std::to_string(reinterpret_cast<uintptr_t>(&h)) + ".yaml");
    { std::ofstream o(tmp); o << edited; }
    ModelConfig fresh;
    try { fresh = parse_config_file(tmp.string()); } catch (const std::exception& e) { std::filesystem::remove(tmp); refuse("WRONG_VALUE", e.what()); }
    std::filesystem::remove(tmp);
    // Values that the engine can only refuse at the next day boundary are refused now, with the
    // configuration left as it was.
    if (path.rfind("integration.phase_", 0) == 0) {
        double total = 0.0;
        for (double d : fresh.integration.phase_duration_hours) {
            if (!(d > 0.0)) refuse("WRONG_VALUE", path + ": every phase must last more than 0 h");
            total += d;
        }
        if (std::fabs(total - 24.0) > 1e-9) refuse("WRONG_VALUE", path + ": the phases must add up to 24 h");
    }
    try { (void)GravidSearchParams::from_config(fresh); }
    catch (const std::invalid_argument& e) { refuse("WRONG_VALUE", path + " leaves the search out of range: " + e.what()); }
    h.cfg = fresh;
    h.yaml_text = edited;
    if (path == "pluvial.cold_start_z") h.cold_start_dirty = true;
    if (path == "transmission.initial_human_prevalence" || path == "transmission.initial_vector_infected_frac")
        apply_initial_seeding(h, path, fresh);
    if (path == "transmission.human_infectious_days" && h.completed() == 0 && h.engine->transmission())
        apply_infectious_days(h, fresh);
    h.cfg_dirty = true;                     // applied at the next day boundary
    py::dict vals; vals["value"] = value;
    log_edit(h, "change_constant", "constante", py::str(raw_path), vals);
}

void override_forcing(Handle& h, int day, const py::object& cell, const std::string& var, double value) {
    h.guard_idle();
    if (var != "rain_mm") refuse("NOT_FOUND", "");
    auto t = cell.cast<std::pair<int, int>>();
    const AOI& aoi = h.engine->aoi();
    if (t.first < 0 || t.first >= cells_per_side_h(aoi) || t.second < 0 || t.second >= aoi.cells_per_side()) refuse("OUT_OF_MAP", "fuera del mapa");
    if (day <= h.completed()) refuse("DAY_UNAVAILABLE", "");
    h.overrides.push_back({day, t.first * aoi.cells_per_side() + t.second, var, value});
    py::dict vals; vals["value"] = value; vals["day"] = day; vals["variable"] = var;
    log_edit(h, "override_forcing", "forzamiento", py::make_tuple(t.first, t.second), vals);
}

double read_forcing(Handle& h, int day, const py::object& cell, const std::string& var) {
    auto t = cell.cast<std::pair<int, int>>();
    const AOI& aoi = h.engine->aoi();
    const int idx = t.first * aoi.cells_per_side() + t.second;
    double v = std::nan("");
    bool have = false;
    for (const auto& o : h.overrides) if (o.cell == idx && o.var == var && day >= o.from_day) { v = o.value; have = true; }
    if (have) return v;
    const ClimateEngine& c = h.engine->climate();
    return c.rain_band(c.base_day() + day - 1)[static_cast<size_t>(idx)];
}


// ---- Consumers (plan P2): the debug view and the animation frame, read through the shared state view.
py::dict debug_view(Handle& h) {
    h.guard_idle();
    const auto dir = std::filesystem::temp_directory_path() / ("abm_state_debug_" + std::to_string(reinterpret_cast<uintptr_t>(&h)));
    std::filesystem::create_directories(dir);
    DebugParquetWriter w((dir / "view").string());
    w.record_day(*h.engine, h.completed());
    py::dict out;
    py::list paths;
    for (const auto& p : w.finish()) paths.append(p);
    out["paths"] = paths;
    return out;
}

py::dict animation_frame(Handle& h) {
    h.guard_idle();
    const ClimateEngine& c = h.engine->climate();
    const FrameCounts f = count_frame(read_adult_views(*h.engine), c.h(), c.w());
    py::dict out;
    out["n_females"] = f.n_females; out["n_males"] = f.n_males; out["n_infected"] = f.n_infected;
    py::list cells;
    for (int32_t r = 0; r < f.h; ++r)
        for (int32_t k = 0; k < f.w; ++k) {
            const uint32_t n = f.cell_adults[static_cast<size_t>(r) * f.w + k];
            if (n) cells.append(py::make_tuple(r, k, n));
        }
    out["cells"] = cells;
    return out;
}

// The two consumers as they read before the migration: straight from the engine's arrays.
// Kept only as the reference that S25 compares against; retired with it.
py::dict legacy_consumers(Handle& h) {
    h.guard_idle();
    const MosquitoSoA& soa = h.engine->submodel().agents();
    const AOI& aoi = h.engine->aoi();
    const ClimateEngine& c = h.engine->climate();
    py::list rows;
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
        rows.append(py::make_tuple(soa.uid[si], int(soa.sex[si]), x, y, int(soa.row[si]), int(soa.col[si]),
                                   int(soa.stage_age[si]), public_state(soa.gonotrophic_state[si]),
                                   int(soa.swarm_site_id[si]), int(soa.inseminated[si]), int(soa.nights_uninseminated[si])));
        if (soa.sex[si] == 1) ++nf; else ++nm;
        if (soa.vector_state[si] == static_cast<uint8_t>(VectorTransmissionState::INFECTIOUS)) ++ni;
        const int r = std::clamp<int>(soa.row[si], 0, c.h() - 1), k = std::clamp<int>(soa.col[si], 0, c.w() - 1);
        ++cells[{r, k}];
    }
    py::dict out;
    out["rows"] = rows; out["n_females"] = nf; out["n_males"] = nm; out["n_infected"] = ni;
    py::list cl;
    for (const auto& kv : cells) cl.append(py::make_tuple(kv.first.first, kv.first.second, kv.second));
    out["cells"] = cl;
    return out;
}

py::list read_constants(Handle& h) {
    h.guard_readable();
    const auto j = constants_json(h);
    py::list out;
    std::map<std::string, py::dict> tables;
    for (auto it = j.begin(); it != j.end(); ++it) {
        py::dict d;
        py::object value;
        std::string type;
        const auto& v = it.value();
        if (v.is_boolean()) { value = py::bool_(v.get<bool>()); type = "boolean"; }
        else if (v.is_number_integer()) { value = py::int_(v.get<int64_t>()); type = "integer"; }
        else if (v.is_number()) { value = py::float_(v.get<double>()); type = "number"; }
        else if (v.is_string()) { value = py::str(v.get<std::string>()); type = "string"; }
        else {
            py::list l;
            for (const auto& e : v) l.append(e.is_number_integer() ? py::object(py::int_(e.get<int64_t>())) : py::object(py::float_(e.get<double>())));
            value = l; type = "list";
        }
        const std::string key = it.key();
        std::string base = key;
        if (base.rfind("species.active.", 0) == 0) base = "species." + h.cfg.species.default_species + "." + base.substr(15);
        d["path"] = key; d["value"] = value; d["type"] = type; d["unused"] = is_unused_constant(base);
        d["python_only"] = is_python_only_constant(base);
        // the default sex is read only while the engine is built when a hosts landscape gives the sex
        const bool landscape_sex = key == "mobility.male_fraction_default" && h.engine && h.engine->host_landscape();
        d["construction_only"] = is_construction_constant(key) || landscape_sex;
        d["identity_only"] = is_identity_constant(base);
        d["initial_condition"] = is_initial_constant(key);
        out.append(d);
        if (key.rfind("species.", 0) == 0) {
            const auto dot = key.find('.', 8);
            if (dot != std::string::npos) {
                const std::string t = key.substr(0, dot);
                if (!tables.count(t)) { tables[t] = py::dict(); tables[t]["path"] = t; tables[t]["type"] = "table"; tables[t]["unused"] = false; tables[t]["python_only"] = false; tables[t]["construction_only"] = false; tables[t]["identity_only"] = false; tables[t]["initial_condition"] = false; tables[t]["value"] = py::dict(); }
                tables[t]["value"].cast<py::dict>()[py::str(key.substr(dot + 1))] = value;
            }
        }
    }
    for (auto& kv : tables) out.append(kv.second);
    return out;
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
uint32_t engine_cell_of(const AOI& aoi, double x, double y) {
    int32_t r = 0, c = 0;
    xy_to_cell(aoi, x, y, r, c);               // the single definition (aoi.hpp)
    return static_cast<uint32_t>(r) * static_cast<uint32_t>(aoi.cells_per_side()) + static_cast<uint32_t>(c);
}

PoolRuntime& pool_runtime(Handle& h) {
    PoolRuntime* pr = h.engine->pools_mutable();
    if (!pr) refuse("NOT_FOUND", "");
    return *pr;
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
    p.cell = engine_cell_of(h.engine->aoi(), x, y);
    PoolRuntime& pr = pool_runtime(h);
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
                    engine_cell_of(h.engine->aoi(), x, y));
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
    int32_t id = 0;
    for (const auto& s : sites) id = std::max(id, s.id + 1);
    id = std::max(id, h.next_swarm_id);
    h.next_swarm_id = id + 1;
    SwarmSite st; st.id = id; st.x_m = x; st.y_m = y; st.marker_type = "state-api";
    sites.push_back(st); caps.push_back(cap);
    h.engine->submodel_mutable().api_set_swarm_sites(std::move(sites), std::move(caps));
    return id;
}

py::dict edit_swarm(Handle& h, int64_t id, const py::dict& c) {
    auto sites = sites_of(h);
    auto caps = h.engine->submodel().swarm_capacities();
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
    }
    if (c.contains("pos_x_m") || c.contains("pos_y_m")) {
        const double x = c.contains("pos_x_m") ? need_number(c, "pos_x_m") : sites[k].x_m;
        const double y = c.contains("pos_y_m") ? need_number(c, "pos_y_m") : sites[k].y_m;
        check_inside(h, x, y);
        sites[k].x_m = x; sites[k].y_m = y;
    }
    h.engine->submodel_mutable().api_set_swarm_sites(std::move(sites), std::move(caps));
    return acct;
}

void remove_swarm(Handle& h, int64_t id) {
    auto sites = sites_of(h);
    auto caps = h.engine->submodel().swarm_capacities();
    size_t k = 0;
    for (; k < sites.size(); ++k) if (sites[k].id == id) break;
    if (k == sites.size()) refuse("NOT_FOUND", "");
    sites.erase(sites.begin() + static_cast<std::ptrdiff_t>(k));
    caps.erase(caps.begin() + static_cast<std::ptrdiff_t>(k));
    MosquitoSoA& s = h.engine->submodel_mutable().soa_mutable();
    for (size_t i = 0; i < s.uid.size(); ++i)
        if (s.stage[i] == 1 && s.sex[i] == 0 && s.swarm_site_id[i] == id) s.swarm_site_id[i] = kNoSwarmSite;   // the male is loose
    h.engine->submodel_mutable().api_set_swarm_sites(std::move(sites), std::move(caps));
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

// Reading by kind: one entry point for the single read, the read by cells and the marks.
py::list read_kind(Handle& h, const std::string& kind) {
    if (kind == "mosquito") return read_mosquitos(h);
    if (kind == "persona") return read_people(h);
    if (kind == "picadura") return read_bites(h);
    if (kind == "charca") return read_pools(h);
    if (kind == "cohorte") return read_cohorts(h);
    if (kind == "enjambre") return read_swarms(h);
    if (kind == "estadistica") return read_stats(h);
    refuse("NOT_IMPLEMENTED", "read(" + kind + ")");
}

py::dict read_one(Handle& h, const std::string& kind, int64_t id) {
    for (auto item : read_kind(h, kind)) {
        py::dict d = item.cast<py::dict>();
        if (d["id"].cast<int64_t>() == id) return d;
    }
    refuse("NOT_FOUND", "");
}

// The entities of a kind that sit in any of the cells (each once). A cell outside the map is refused.
py::list read_in_cells(Handle& h, const std::string& kind, const py::list& cells) {
    const AOI& aoi = h.engine->aoi();
    const int32_t rows = cells_per_side_h(aoi), cols = aoi.cells_per_side();
    std::set<std::pair<int, int>> wanted;
    for (auto c : cells) {
        auto rc = c.cast<std::pair<int, int>>();
        if (rc.first < 0 || rc.first >= rows || rc.second < 0 || rc.second >= cols) refuse("OUT_OF_MAP", "fuera del mapa");
        wanted.insert(rc);
    }
    std::set<int64_t> seen;
    py::list out;
    for (auto item : read_kind(h, kind)) {
        py::dict d = item.cast<py::dict>();
        auto rc = d["cell"].cast<std::pair<int, int>>();
        if (wanted.count(rc) && seen.insert(d["id"].cast<int64_t>()).second) out.append(d);
    }
    return out;
}

// What a reader must say about the state it read: a broken engine, or statistics with no day yet.
py::object read_mark(Handle& h, const std::string& kind) {
    if (h.broken) return py::str("fallido durante el día " + std::to_string(h.broken_day));
    if (kind == "estadistica" && h.completed() == 0) return py::str("sin días");
    return py::none();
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
        .def("read_mosquitos", &read_mosquitos)
        .def("read_people", &read_people)
        .def("read_bites", &read_bites, py::arg("day") = -1)
        .def("read_pools", &read_pools)
        .def("read_cohorts", &read_cohorts)
        .def("read_swarms", &read_swarms)
        .def("read_stats", &read_stats)
        .def("write_outputs", &write_outputs)
        .def("read_one", &read_one, py::arg("kind"), py::arg("id"))
        .def("read_in_cells", &read_in_cells, py::arg("kind"), py::arg("cells"))
        .def("read_mark", &read_mark, py::arg("kind"))
        .def("last_warnings", [](const Handle& h) { return h.warnings; })
        .def("read_constants", &read_constants)
        .def("change_constant", &change_constant)
        .def("override_forcing", &override_forcing)
        .def("read_forcing", &read_forcing)
        .def("read_density_grid", [](Handle& h) {
            // The engine's own per-cell adult counts (the grid the state COG and the outbreak gate read).
            h.guard_idle();
            py::list out;
            for (const auto& t : h.engine->submodel().adult_density_by_cell(h.engine->aoi()))
                out.append(py::make_tuple(std::get<0>(t), std::get<1>(t), std::get<2>(t)));
            return out;
        })
        .def("debug_view", &debug_view)
        .def("animation_frame", &animation_frame)
        .def("legacy_consumers", &legacy_consumers)
        .def("grid_shape", [](Handle& h) { const AOI& a = h.engine->aoi(); return py::make_tuple(cells_per_side_h(a), a.cells_per_side()); })
        .def("read_edit_log", [](Handle& h) { return py::list(h.log); })
        .def("add_entity", &add_entity)
        .def("remove_entity", &remove_entity)
        .def("edit_entity", &edit_entity);
    m.def("create_engine_cli", &create_engine_cli, py::arg("args"));
    m.def("create_engine", &create_engine, py::arg("spec"));
}
