// SPDX-License-Identifier: MIT
// state_capi.cpp — the plain C ABI of the state API (header include/mal_abm_state.h; plan abm-en-directo, F0b).
//
// A thin layer over mal_abm_state_core: JSON text in, JSON text out, one dispatch table by operation name, and a
// catch-all around every entry point so that no C++ exception crosses the C boundary. The contract (envelope,
// codes, threads, NaN, memory) is written once, in the header.
#include "mal_abm_state.h"

#include <atomic>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <string>

#include "mal_abm_fast/state_api.hpp"

using mal_abm_fast::state::Handle;
using mal_abm_fast::state::Json;
using mal_abm_fast::state::StateCode;
using mal_abm_fast::state::StateError;
using mal_abm_fast::state::refuse;

// The engine as the C side sees it: the handle and the lock that serializes the calls made through it.
struct mal_abm_state {
    std::unique_ptr<Handle> h;
    std::mutex call_mutex;
};

namespace {

// ---- envelopes ----------------------------------------------------------------------------------------------
// A string handed to the caller: malloc'd, freed by mal_abm_state_free_string. NULL only when memory is exhausted.
char* to_c_string(const std::string& s) noexcept {
    char* p = static_cast<char*>(std::malloc(s.size() + 1));
    if (p) std::memcpy(p, s.c_str(), s.size() + 1);
    return p;
}

// Never throws; invalid UTF-8 (a path in an engine message) is replaced, a non-finite number becomes null.
std::string dump(const Json& j) noexcept {
    try {
        return j.dump(-1, ' ', false, Json::error_handler_t::replace);
    } catch (...) {
        return R"({"ok":false,"error":{"code":18,"token":"ENGINE_FAILED","message":"the answer could not be serialized"}})";
    }
}

std::string ok_envelope(Json result) noexcept {
    try {
        Json e = Json::object();
        e["ok"] = true;
        e["result"] = std::move(result);
        return dump(e);
    } catch (...) {
        return dump(Json());
    }
}

std::string error_envelope(const std::string& token, const std::string& message) noexcept {
    try {
        Json err = Json::object();
        err["code"] = static_cast<int>(mal_abm_fast::state::code_of_token(token));
        err["token"] = token;
        err["message"] = message;
        Json e = Json::object();
        e["ok"] = false;
        e["error"] = std::move(err);
        return dump(e);
    } catch (...) {
        return R"({"ok":false,"error":{"code":18,"token":"ENGINE_FAILED","message":"out of memory"}})";
    }
}

// ---- arguments ----------------------------------------------------------------------------------------------
const Json& field(const Json& a, const char* key) {
    const auto it = a.find(key);
    if (it == a.end()) refuse("WRONG_TYPE", std::string("missing argument '") + key + "'");
    return *it;
}
int int_arg(const Json& a, const char* key) {
    const Json& v = field(a, key);
    if (!v.is_number_integer()) refuse("WRONG_TYPE", std::string("argument '") + key + "' is an integer");
    return v.get<int>();
}
int64_t int64_arg(const Json& a, const char* key) {
    const Json& v = field(a, key);
    if (!v.is_number_integer()) refuse("WRONG_TYPE", std::string("argument '") + key + "' is an integer");
    return v.get<int64_t>();
}
std::string str_arg(const Json& a, const char* key) {
    const Json& v = field(a, key);
    if (!v.is_string()) refuse("WRONG_TYPE", std::string("argument '") + key + "' is a string");
    return v.get<std::string>();
}
double num_arg(const Json& a, const char* key) {
    const Json& v = field(a, key);
    if (!v.is_number()) refuse("WRONG_TYPE", std::string("argument '") + key + "' is a number");
    return v.get<double>();
}
int int_arg_or(const Json& a, const char* key, int dflt) {
    return a.contains(key) ? int_arg(a, key) : dflt;
}

// ---- the operations -----------------------------------------------------------------------------------------
using Op = std::function<Json(Handle&, const Json&)>;

template <class F>
Op reader(F f) {
    return [f](Handle& h, const Json&) { return f(h); };
}

Json run_result(Handle& h, int day) {
    Json out = Json::object();
    out["day"] = day;
    out["warnings"] = h.warnings;
    return out;
}

const std::map<std::string, Op>& operations() {
    namespace st = mal_abm_fast::state;
    static const std::map<std::string, Op> table = {
        // run control
        {"run_until", [](Handle& h, const Json& a) { return run_result(h, h.run_until(int_arg(a, "day"))); }},
        {"continue_run", [](Handle& h, const Json& a) { return run_result(h, h.continue_run(int_arg_or(a, "until", -1))); }},
        {"max_days", [](Handle& h, const Json&) { return Json(h.max_days); }},
        {"is_broken", [](Handle& h, const Json&) { return Json(h.broken.load()); }},
        {"broken_day", [](Handle& h, const Json&) { return Json(h.broken_day); }},
        {"last_warnings", [](Handle& h, const Json&) { return Json(h.warnings); }},
        // readings
        {"read_mosquitos", reader(st::read_mosquitos)},
        {"read_people", reader(st::read_people)},
        {"read_pools", reader(st::read_pools)},
        {"read_cohorts", reader(st::read_cohorts)},
        {"read_swarms", reader(st::read_swarms)},
        {"read_stats", reader(st::read_stats)},
        {"read_summary", reader(st::read_summary)},
        {"read_density_grid", reader(st::read_density_grid)},
        {"read_view", [](Handle& h, const Json& a) {
             auto pair_of = [](const Json& v, const char* key) {
                 if (!v.is_array() || v.size() != 2 || !v[0].is_number_integer() || !v[1].is_number_integer())
                     refuse("WRONG_TYPE", std::string("argument '") + key + "' is a pair of integers");
                 return std::array<int, 2>{v[0].get<int>(), v[1].get<int>()};
             };
             const bool people = a.contains("people") && a["people"].is_boolean() && a["people"].get<bool>();
             return st::read_view(h, pair_of(field(a, "rows"), "rows"), pair_of(field(a, "cols"), "cols"),
                                  int_arg_or(a, "limit", 2000), people);
         }},
        {"read_cell_layers", [](Handle& h, const Json& a) {
             const bool humans = !a.contains("humans") || (a["humans"].is_boolean() && a["humans"].get<bool>());
             return st::read_cell_layers(h, humans);
         }},
        {"grid_shape", reader(st::grid_shape)},
        {"read_constants", reader(st::read_constants)},
        {"read_edit_log", [](Handle& h, const Json&) { return h.log; }},
        {"read_bites", [](Handle& h, const Json& a) { return st::read_bites(h, int_arg_or(a, "day", -1)); }},
        {"read_kind", [](Handle& h, const Json& a) { return st::read_kind(h, str_arg(a, "kind")); }},
        {"read_one", [](Handle& h, const Json& a) { return st::read_one(h, str_arg(a, "kind"), int64_arg(a, "id")); }},
        {"read_mark", [](Handle& h, const Json& a) { return st::read_mark(h, str_arg(a, "kind")); }},
        {"read_in_cells", [](Handle& h, const Json& a) { return st::read_in_cells(h, str_arg(a, "kind"), field(a, "cells")); }},
        {"read_forcing", [](Handle& h, const Json& a) {
             return st::read_forcing(h, int_arg(a, "day"), field(a, "cell"), str_arg(a, "var"));
         }},
        // edits
        {"change_constant", [](Handle& h, const Json& a) {
             st::change_constant(h, str_arg(a, "path"), field(a, "value"));
             return Json(nullptr);
         }},
        {"override_forcing", [](Handle& h, const Json& a) {
             st::override_forcing(h, int_arg(a, "day"), field(a, "cell"), str_arg(a, "var"), num_arg(a, "value"));
             return Json(nullptr);
         }},
        {"add_entity", [](Handle& h, const Json& a) { return st::add_entity(h, str_arg(a, "kind"), field(a, "data")); }},
        {"remove_entity", [](Handle& h, const Json& a) {
             st::remove_entity(h, str_arg(a, "kind"), int64_arg(a, "id"));
             return Json(nullptr);
         }},
        {"edit_entity", [](Handle& h, const Json& a) {
             return st::edit_entity(h, str_arg(a, "kind"), field(a, "ident"), field(a, "changes"));
         }},
        {"write_outputs", [](Handle& h, const Json&) {
             st::write_outputs(h);
             return Json(nullptr);
         }},
    };
    return table;
}

Json parse_object(const char* text, const char* what) {
    if (text == nullptr || *text == '\0') return Json::object();
    Json j = Json::parse(text, nullptr, /*allow_exceptions=*/false);
    if (j.is_discarded()) refuse("WRONG_TYPE", std::string(what) + " is not valid JSON");
    if (!j.is_object()) refuse("WRONG_TYPE", std::string(what) + " must be a JSON object");
    return j;
}

// Runs `f` and turns whatever it throws into an error envelope.
template <class F>
std::string guarded(F f) noexcept {
    try {
        return f();
    } catch (const StateError& e) {
        return error_envelope(e.token(), e.message());
    } catch (const std::exception& e) {
        return error_envelope("ENGINE_FAILED", e.what());
    } catch (...) {
        return error_envelope("ENGINE_FAILED", "unknown failure");
    }
}

}  // namespace

extern "C" {

int mal_abm_state_abi_version(void) { return MAL_ABM_STATE_ABI_VERSION; }

int mal_abm_state_create(const char* config_json, mal_abm_state** out_engine, char** out_json) {
    if (out_engine) *out_engine = nullptr;
    if (out_json) *out_json = nullptr;
    int code = 0;
    std::unique_ptr<mal_abm_state> made;
    const std::string text = guarded([&]() -> std::string {
        if (config_json == nullptr) refuse("WRONG_VALUE", "config_json is NULL");
        const Json config = parse_object(config_json, "config_json");
        auto engine = std::make_unique<mal_abm_state>();
        engine->h = mal_abm_fast::state::create_engine_cli(config);
        Json r = Json::object();
        r["max_days"] = engine->h->max_days;
        r["completed_days"] = engine->h->completed();
        made = std::move(engine);
        return ok_envelope(std::move(r));
    });
    if (!made) {
        // the error code is the one in the envelope
        const Json parsed = Json::parse(text, nullptr, false);
        code = (!parsed.is_discarded() && parsed.contains("error")) ? parsed["error"].value("code", 18) : 18;
    }
    if (out_json) *out_json = to_c_string(text);
    if (made && out_engine) *out_engine = made.release();
    return code;
}

char* mal_abm_state_call(mal_abm_state* engine, const char* op, const char* args_json) {
    return to_c_string(guarded([&]() -> std::string {
        if (engine == nullptr || engine->h == nullptr) refuse("WRONG_VALUE", "the engine is NULL");
        if (op == nullptr) refuse("WRONG_VALUE", "the operation name is NULL");
        const auto& table = operations();
        const auto it = table.find(op);
        if (it == table.end()) refuse("NOT_IMPLEMENTED", std::string("unknown operation '") + op + "'");
        const Json args = parse_object(args_json, "args_json");
        std::lock_guard<std::mutex> lk(engine->call_mutex);
        return ok_envelope(it->second(*engine->h, args));
    }));
}

int mal_abm_state_stop_now(mal_abm_state* engine) {
    if (engine == nullptr || engine->h == nullptr) return -1;
    engine->h->stop_now();
    return 0;
}

int mal_abm_state_is_running(const mal_abm_state* engine) {
    if (engine == nullptr || engine->h == nullptr) return -1;
    return engine->h->running.load() ? 1 : 0;
}

int mal_abm_state_completed_days(const mal_abm_state* engine) {
    if (engine == nullptr || engine->h == nullptr) return -1;
    try {
        return engine->h->completed();
    } catch (...) {
        return -1;
    }
}

char* mal_abm_state_code_table(void) {
    return to_c_string(guarded([]() -> std::string {
        Json t = Json::object();
        for (int c = 1; c <= static_cast<int>(StateCode::EngineFailed); ++c)
            t[std::string(mal_abm_fast::state::token_of_code(static_cast<StateCode>(c)))] = c;
        return dump(t);
    }));
}

void mal_abm_state_destroy(mal_abm_state* engine) {
    if (engine == nullptr) return;
    try {
        if (engine->h) engine->h->stop_now();
        std::unique_ptr<mal_abm_state> owned(engine);
        std::lock_guard<std::mutex> lk(owned->call_mutex);   // a call in progress ends within one day
        owned->h.reset();                                     // ~Handle: release_all, then the engine and its session
    } catch (...) {
        // nothing may cross the boundary
    }
}

void mal_abm_state_free_string(char* s) { std::free(s); }

}  // extern "C"
