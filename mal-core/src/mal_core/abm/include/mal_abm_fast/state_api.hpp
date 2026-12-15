// SPDX-License-Identifier: MIT
// state_api.hpp — the state API of the ABM engine as plain C++ (library mal_abm_state_core).
//
// Plan abm-en-directo, F0a. Everything the Python module `mal_abm_state` does lives here, with no
// pybind11: arguments and results are `nlohmann::json`, refusals are `StateError` (state_error.hpp).
// The Python binding (pybind_module.cpp) is a thin layer that converts py::dict / py::list to and from
// JSON and calls these functions; the plain C ABI of F0b does the same with JSON text.
//
// Conventions of the JSON values (what the Python binding turns back into tuples):
//  - a cell is a two-element array [row, col]; a position is metres from the SW corner of the AOI;
//  - an entity is an object; ids are integers; "kind" is one of the Spanish names the API has always
//    used ("mosquito", "persona", "picadura", "charca", "cohorte", "enjambre", "estadistica", "constante").
//
// Concurrency: one engine computes at a time (process lock around each day). `run_until`,
// `continue_run`, reads and edits must be called from one thread at a time per Handle; `stop_now`,
// `is_running`, `completed` and `release_hold` may be called at any time.
#pragma once

#include <array>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include <nlohmann/json.hpp>

#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/engine.hpp"
#include "mal_abm_fast/mobility_hash.hpp"
#include "mal_abm_fast/run_cli.hpp"
#include "mal_abm_fast/state_error.hpp"

namespace mal_abm_fast::state {

using Json = nlohmann::json;

/// Engine handle: the run is a loop of whole days. The stop flag is honoured only at a day boundary;
/// the engine is read or edited only while no day is being computed.
struct Handle {
    // The engine. A command-line run (create_engine_cli) owns it through `cli`: this pointer is then not owning.
    std::shared_ptr<Engine> engine;
    std::chrono::sys_days start;
    int32_t max_days = 0;
    int threads = 0;
    MobilityConfig mobility;
    bool mobility_on = false;                // the spec switched the daily mobility on
    std::vector<std::string> warnings;       // of the last run order (e.g. RUN_ENDED_BEFORE_DAY)
    bool cfg_dirty = false;                  // a constant was edited since the last day: re-derive at the boundary
    bool cold_start_dirty = false;           // the pluvial cold start was edited (only before the first day)
    bool entities_edited = false;            // an entity was added, removed or edited before the day: a re-seed would undo it
    ModelConfig cfg;                         // this engine's constants (plan D1, interim)
    Json log = Json::array();                // edit log (accepted edits only), in order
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

    // The command-line run this engine belongs to (create_engine_cli): it writes the same outputs.
    std::unique_ptr<RunSession> cli;
    ~Handle();

    int completed() const { return (engine->current_date() - start).count(); }

    /// One engine computes at a time: its own constants are installed in the process-wide
    /// configuration before each day (interim form of the per-engine copy, plan D1/P4).
    static std::mutex& cfg_mutex() { static std::mutex m; return m; }

    void refresh_constants();
    void step_locked();
    void join() { if (worker.joinable()) worker.join(); }
    void release_all();
    void apply_threads();
    void run_loop(int target);
    void record_day();

    /// RUN_IN_PROGRESS / ENGINE_BROKEN guards.
    void guard_idle();
    void guard_readable();

    /// Returns the day reached. `day` beyond the end stops at the end.
    int run_until(int day);
    void stop_in(int n);
    int continue_run(int until);
    void launch(int hold, int until);
    void release_hold();
    void wait_idle() { join(); }
    void stop_now() { stop_req = true; }

    /// Appends an accepted edit to the log: {day, op, kind, object, values}.
    void log_edit(const std::string& op, const std::string& kind, Json object, Json values);
};

/// Throws WRONG_VALUE when `rollout_index` is outside an ensemble of `n_rollouts`.
void check_rollout_args(int rollout_index, int n_rollouts);

/// Builds the engine of a command-line run from its options (the JSON dict of RunSession::create).
/// Slow (reads the data): a caller with a GIL releases it around this call.
std::unique_ptr<Handle> create_engine_cli(const Json& config, int rollout_index = 0, int n_rollouts = 1);

// ---- readings (state_read.cpp): lists of objects, one per entity; a cell is [row, col] ----
Json read_mosquitos(Handle& h);
Json read_people(Handle& h);
/// A non-negative `day` asks for the bites of that day: only the last completed day is kept (DAY_UNAVAILABLE otherwise).
Json read_bites(Handle& h, int day = -1);
Json read_pools(Handle& h);
Json read_cohorts(Handle& h);
Json read_swarms(Handle& h);
Json read_stats(Handle& h);
/// The summary of the completed day the interface shows (the "Now" panel of the GIF): {day, females, males,
/// infectious, eggs, larvae, pupae, wet_pools, pools, pools_with_immatures, people}. Not a kind of `read_kind`.
Json read_summary(Handle& h);
/// One reader by kind ("mosquito", "persona", "picadura", "charca", "cohorte", "enjambre", "estadistica").
Json read_kind(Handle& h, const std::string& kind);
/// The entity of that kind with that id (NOT_FOUND when none).
Json read_one(Handle& h, const std::string& kind, int64_t id);
/// The entities of a kind in any of the cells (a list of [row, col]); a cell outside the map is OUT_OF_MAP.
Json read_in_cells(Handle& h, const std::string& kind, const Json& cells);
/// What a reader must say about the state it read: null, a string for a broken engine, or for statistics with no day.
Json read_mark(Handle& h, const std::string& kind);
/// The engine's per-cell adult counts: a list of [row, col, n].
Json read_density_grid(Handle& h);
/// The individuals of a rectangular view (inclusive ranges rows [r0,r1], cols [c0,c1]), one pass per kind. Each item
/// carries its cell and its fraction inside the cell ("frac": [fx, fy], fy from the north). A kind with more than
/// `limit` items in view is sampled at a fixed stride (deterministic); the `_total` fields count all of them.
Json read_view(Handle& h, const std::array<int, 2>& rows, const std::array<int, 2>& cols, int limit, bool with_people);
/// Per-cell layers of the whole map: "pools" [[row, col, pools, wet, with_immatures]] and "humans"
/// [[row, col, S, E, I, R]] (by home cell; null without a human population or when `with_humans` is false).
Json read_cell_layers(Handle& h, bool with_humans);
/// [rows, columns] of the AOI grid.
Json grid_shape(Handle& h);
/// {"paths": [...]}: the --debug Parquet view of the current state.
Json debug_view(Handle& h);
/// {"n_females", "n_males", "n_infected", "cells": [[row, col, n], ...]}: the animation frame.
Json animation_frame(Handle& h);
/// The consumers as they read before the migration (the reference S25 compares against).
Json legacy_consumers(Handle& h);

// ---- constants and forcings (state_constants.cpp) ----
/// Every constant of the engine: [{path, value, type, unused, python_only, construction_only, identity_only,
/// initial_condition}, ...] plus one {type: "table"} row per species table.
Json read_constants(Handle& h);
/// Edits one constant (a number, a boolean or a list of them; `species.active.*` is an alias of the active row).
/// Refusals: NOT_FOUND, READ_ONLY, WRONG_TYPE, WRONG_VALUE, NOT_IMPLEMENTED; the edit counts from the next day.
void change_constant(Handle& h, const std::string& raw_path, const Json& value);
/// Overrides the rain of a cell [row, col] from `day` on (a future day only).
void override_forcing(Handle& h, int day, const Json& cell, const std::string& var, double value);
/// The forcing of a cell on a day: the override in force or the climate's value (a number).
Json read_forcing(Handle& h, int day, const Json& cell, const std::string& var);

// ---- entities (state_entities.cpp): kinds "mosquito", "persona", "charca", "cohorte", "enjambre" ----
/// Adds an entity; returns {"id": ...}. The order is logged only when it is accepted.
Json add_entity(Handle& h, const std::string& kind, const Json& d);
/// Removes an entity. A person is removed for good; the others keep their ids (plan abm-en-directo L40).
void remove_entity(Handle& h, const std::string& kind, int64_t id);
/// Edits an entity; returns the account of the edit ({} except for the assignment of males to a swarm).
Json edit_entity(Handle& h, const std::string& kind, const Json& ident, const Json& changes);

/// The files the command line writes at the end of the run (final snapshot, cohort log, manifest...).
void write_outputs(Handle& h);

}  // namespace mal_abm_fast::state
