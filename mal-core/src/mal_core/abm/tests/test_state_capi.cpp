// SPDX-License-Identifier: MIT
// test_state_capi.cpp — the plain C ABI of the state API (include/mal_abm_state.h; plan abm-en-directo, F0b).
//
// What it pins: errors are JSON and never exceptions, the table token -> code, the whole life of an engine (create,
// read, run, read, destroy) through the C functions only, the three operations that may be called from another
// thread, and the rule that calls made through one engine are serialized (a read during a run waits, it does not
// fail). The engine is the 8 x 8 reference field of the fixtures.
#include <gtest/gtest.h>

#include <chrono>
#include <iostream>
#include <cmath>
#include <filesystem>
#include <string>
#include <thread>

#include <nlohmann/json.hpp>

#include "mal_abm_state.h"

using nlohmann::json;

namespace {

// Takes ownership of a string the library returned and parses it.
json take(char* s) {
    EXPECT_NE(s, nullptr);
    if (s == nullptr) return json();
    const std::string text(s);
    mal_abm_state_free_string(s);
    json j = json::parse(text, nullptr, false);
    EXPECT_FALSE(j.is_discarded()) << text;
    return j;
}

json call(mal_abm_state* e, const char* op, const std::string& args = "{}") {
    return take(mal_abm_state_call(e, op, args.c_str()));
}

int error_code(const json& envelope) {
    EXPECT_FALSE(envelope.value("ok", true)) << envelope.dump();
    return envelope.at("error").at("code").get<int>();
}

std::string config_text(int days, int seed = 7) {
    const std::filesystem::path fx = MAL_ABM_TEST_FIXTURES_DIR;
    const std::filesystem::path out = std::filesystem::temp_directory_path() / "mal_abm_state_capi_test";
    std::filesystem::create_directories(out);
    json c = {{"aoi", "state-api"}, {"bbox", {0.0, 0.0, 0.0719, 0.0719}}, {"resolution_m", 1000},
              {"env", (fx / "tiny_env.nc").string()},
              {"lc_class_fractions", (fx / "tiny_lc_class_fractions_100m.nc").string()},
              {"days", days}, {"seed", seed}, {"year", 2024}, {"month", 6}, {"threads", 1},
              {"heuristic_mode", "oracle"}, {"output", (out / "ref.tif").string()}};
    return c.dump();
}

mal_abm_state* make_engine(int days) {
    mal_abm_state* e = nullptr;
    char* out = nullptr;
    const int rc = mal_abm_state_create(config_text(days).c_str(), &e, &out);
    const json env = take(out);
    EXPECT_EQ(rc, 0) << env.dump();
    EXPECT_TRUE(env.value("ok", false)) << env.dump();
    EXPECT_NE(e, nullptr);
    return e;
}

}  // namespace

TEST(StateCapi, AbiVersionIsOne) { EXPECT_EQ(mal_abm_state_abi_version(), 1); }

TEST(StateCapi, CodeTableIsThePublishedOne) {
    const json t = take(mal_abm_state_code_table());
    const struct { const char* token; int code; } rows[] = {
        {"RUN_IN_PROGRESS", 1}, {"ENGINE_BROKEN", 2}, {"DAY_PASSED", 3}, {"RUN_ENDED", 4}, {"DAY_UNAVAILABLE", 5},
        {"NOT_FOUND", 6}, {"OUT_OF_MAP", 7}, {"WRONG_TYPE", 8}, {"WRONG_VALUE", 9}, {"READ_ONLY", 10},
        {"IMMUTABLE_FIELD", 11}, {"DERIVED_FIELD", 12}, {"REMOVE_NOT_SUPPORTED", 13}, {"CONSTANT_NOT_DELETABLE", 14},
        {"CAPACITY_EXCEEDED", 15}, {"POPULATION_MAX", 16}, {"NOT_IMPLEMENTED", 17}, {"ENGINE_FAILED", 18}};
    ASSERT_TRUE(t.is_object());
    EXPECT_EQ(t.size(), 18u);
    for (const auto& r : rows) EXPECT_EQ(t.at(r.token).get<int>(), r.code) << r.token;
}

TEST(StateCapi, NonFiniteNumbersAreWrittenAsNull) {
    // The contract of the header ("NaN is null") rests on the serializer the envelope uses.
    EXPECT_EQ(json(std::nan("")).dump(), "null");
    EXPECT_EQ(json(INFINITY).dump(), "null");
}

TEST(StateCapi, CreateRefusalsAreJsonAndNeverThrow) {
    mal_abm_state* e = reinterpret_cast<mal_abm_state*>(0x1);
    char* out = nullptr;
    EXPECT_EQ(mal_abm_state_create(nullptr, &e, &out), 9);          // WRONG_VALUE
    EXPECT_EQ(e, nullptr);
    EXPECT_EQ(error_code(take(out)), 9);

    EXPECT_EQ(mal_abm_state_create("this is not json", &e, &out), 8);   // WRONG_TYPE
    EXPECT_EQ(error_code(take(out)), 8);
    EXPECT_EQ(mal_abm_state_create("[1,2]", &e, &out), 8);
    EXPECT_EQ(error_code(take(out)), 8);

    // a well-formed configuration the engine refuses: the engine's own failure, as JSON
    const int rc = mal_abm_state_create(R"({"aoi":"nowhere","env":"/no/such/file.nc","days":3,"seed":1})", &e, &out);
    EXPECT_EQ(rc, 18);                                              // ENGINE_FAILED
    EXPECT_EQ(e, nullptr);
    const json env = take(out);
    EXPECT_EQ(error_code(env), 18);
    EXPECT_EQ(env.at("error").at("token"), "ENGINE_FAILED");
    EXPECT_FALSE(env.at("error").at("message").get<std::string>().empty());

    // the output pointers are optional
    EXPECT_EQ(mal_abm_state_create(nullptr, nullptr, nullptr), 9);
}

TEST(StateCapi, CallsOnANullEngineOrBadNamesAreJsonErrors) {
    EXPECT_EQ(error_code(call(nullptr, "read_stats")), 9);
    EXPECT_EQ(mal_abm_state_stop_now(nullptr), -1);
    EXPECT_EQ(mal_abm_state_is_running(nullptr), -1);
    EXPECT_EQ(mal_abm_state_completed_days(nullptr), -1);
    mal_abm_state_destroy(nullptr);                                 // accepted
    mal_abm_state_free_string(nullptr);                             // accepted

    mal_abm_state* e = make_engine(3);
    EXPECT_EQ(error_code(take(mal_abm_state_call(e, nullptr, "{}"))), 9);
    EXPECT_EQ(error_code(call(e, "no_such_operation")), 17);        // NOT_IMPLEMENTED
    EXPECT_EQ(error_code(call(e, "read_stats", "not json")), 8);    // WRONG_TYPE
    EXPECT_EQ(error_code(call(e, "read_stats", "[1]")), 8);
    EXPECT_EQ(error_code(call(e, "run_until", "{}")), 8);           // a required argument is missing
    EXPECT_EQ(error_code(call(e, "run_until", R"({"day":"two"})")), 8);
    EXPECT_EQ(error_code(call(e, "read_in_cells", R"({"kind":"mosquito","cells":[[99,99]]})")), 7);   // OUT_OF_MAP
    EXPECT_EQ(error_code(call(e, "read_one", R"({"kind":"mosquito","id":-5})")), 6);                    // NOT_FOUND
    // a NULL argument string is the empty object
    EXPECT_TRUE(take(mal_abm_state_call(e, "max_days", nullptr)).at("ok").get<bool>());
    mal_abm_state_destroy(e);
}

TEST(StateCapi, CreateReadRunReadDestroy) {
    mal_abm_state* e = make_engine(5);
    ASSERT_NE(e, nullptr);
    EXPECT_EQ(mal_abm_state_completed_days(e), 0);
    EXPECT_EQ(mal_abm_state_is_running(e), 0);

    EXPECT_EQ(call(e, "max_days").at("result"), 5);
    EXPECT_EQ(call(e, "grid_shape").at("result"), json::array({8, 8}));

    // day 0: at rest, readable
    const json s0 = call(e, "read_summary");
    ASSERT_TRUE(s0.at("ok").get<bool>()) << s0.dump();
    const json& r0 = s0.at("result");
    for (const char* k : {"day", "females", "males", "infectious", "eggs", "larvae", "pupae", "wet_pools", "pools",
                          "pools_with_immatures", "rain_mm", "temperature_c", "moisture_z", "transmission", "people"})
        EXPECT_TRUE(r0.contains(k)) << k;
    EXPECT_EQ(r0.at("people").get<size_t>(), call(e, "read_people").at("result").size());
    EXPECT_EQ(r0.at("day"), 0);
    EXPECT_EQ(call(e, "read_stats").at("result"), json::array());

    // the summary agrees with the readers of the state it summarizes
    const auto adults = call(e, "read_mosquitos").at("result").size();
    EXPECT_EQ(static_cast<size_t>(r0.at("females").get<int>() + r0.at("males").get<int>()), adults);
    EXPECT_EQ(call(e, "read_pools").at("result").size() >= r0.at("wet_pools").get<size_t>(), true);

    // run two days
    const json run = call(e, "run_until", R"({"day":2})");
    ASSERT_TRUE(run.at("ok").get<bool>()) << run.dump();
    EXPECT_EQ(run.at("result").at("day"), 2);
    EXPECT_EQ(mal_abm_state_completed_days(e), 2);
    EXPECT_EQ(mal_abm_state_is_running(e), 0);
    const json s2 = call(e, "read_summary").at("result");
    EXPECT_EQ(s2.at("day"), 2);
    const json stats = call(e, "read_stats").at("result");
    ASSERT_EQ(stats.size(), 2u);
    EXPECT_EQ(stats.back().at("adults").get<int>(), s2.at("females").get<int>() + s2.at("males").get<int>());

    // refusals of the engine come through with their stable code
    EXPECT_EQ(error_code(call(e, "run_until", R"({"day":1})")), 3);            // DAY_PASSED
    EXPECT_EQ(error_code(call(e, "read_bites", R"({"day":99})")), 5);           // DAY_UNAVAILABLE

    // and an edit is logged
    const json edited = call(e, "change_constant", R"({"path":"no.such.constant","value":1})");
    EXPECT_EQ(error_code(edited), 6);                                           // NOT_FOUND
    EXPECT_EQ(call(e, "read_edit_log").at("result"), json::array());

    // to the end, then past it
    EXPECT_EQ(call(e, "continue_run").at("result").at("day"), 5);
    EXPECT_EQ(error_code(call(e, "continue_run")), 4);                          // RUN_ENDED
    mal_abm_state_destroy(e);
}

// Plan abm-en-directo, completeness (L47): read_constants says for each constant why it cannot be changed now (the
// same gates as change_constant), so the page does not have to try it. A constant that can be changed has null.
TEST(StateCapi, ReadConstantsCarriesTheReasonAConstantCannotBeChangedNow) {
    mal_abm_state* e = make_engine(3);
    ASSERT_NE(e, nullptr);
    const json list = call(e, "read_constants").at("result");
    auto entry = [&](const std::string& path) -> json {
        for (const json& c : list) if (c.at("path") == path) return c;
        return json::object();
    };
    EXPECT_TRUE(entry("species.active.male_daily_survival").at("edit_refusal").is_null());
    EXPECT_FALSE(entry("geodesy.metres_per_deg_lat").at("edit_refusal").is_null());          // not read by any reader
    EXPECT_FALSE(entry("species.gambiae_ss.male_daily_survival").at("edit_refusal").is_null());  // not the active species
    EXPECT_FALSE(entry("contracts.env_nc").at("edit_refusal").is_null());                    // a string constant
    EXPECT_FALSE(entry("species.coluzzii.weights").at("edit_refusal").is_null());            // a table of values
    // the refusal given by read_constants is the one change_constant gives
    const std::string why = entry("geodesy.metres_per_deg_lat").at("edit_refusal").get<std::string>();
    const json refused = call(e, "change_constant", R"({"path":"geodesy.metres_per_deg_lat","value":1.0})");
    EXPECT_EQ(error_code(refused), 10);                                                       // READ_ONLY
    EXPECT_EQ(refused.at("error").at("message"), why);
    mal_abm_state_destroy(e);
}

// L36, L42: a daily survival is a probability. A value outside [0, 1] is refused (WRONG_VALUE, code 9) and the
// constants stay as they were; a value inside is accepted.
TEST(StateCapi, ADailySurvivalOutsideZeroAndOneIsRefusedAndTheConstantsStay) {
    mal_abm_state* e = make_engine(3);
    ASSERT_NE(e, nullptr);
    const json before = call(e, "read_constants").at("result");
    EXPECT_EQ(error_code(call(e, "change_constant", R"({"path":"species.active.male_daily_survival","value":1.7})")), 9);
    EXPECT_EQ(error_code(call(e, "change_constant", R"({"path":"species.active.male_daily_survival","value":-0.1})")), 9);
    EXPECT_EQ(call(e, "read_constants").at("result"), before);
    EXPECT_TRUE(call(e, "change_constant", R"({"path":"species.active.male_daily_survival","value":0.5})").value("ok", false));
    mal_abm_state_destroy(e);
}

TEST(StateCapi, StopNowAndTheStatusReadsWorkFromAnotherThreadAndCallsAreSerialized) {
    mal_abm_state* e = make_engine(40);
    ASSERT_NE(e, nullptr);
    json run;
    std::thread worker([&] { run = call(e, "run_until", R"({"day":40})"); });

    // wait (bounded) for the run to be seen from here, reading without any lock
    const auto limit = std::chrono::steady_clock::now() + std::chrono::seconds(60);
    while (mal_abm_state_is_running(e) != 1 && mal_abm_state_completed_days(e) == 0 &&
           std::chrono::steady_clock::now() < limit)
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    EXPECT_GE(mal_abm_state_completed_days(e), 0);

    // a reading made through the engine while the run is in progress waits and then succeeds: never RUN_IN_PROGRESS
    EXPECT_EQ(mal_abm_state_stop_now(e), 0);
    const json during = call(e, "read_summary");
    EXPECT_TRUE(during.at("ok").get<bool>()) << during.dump();
    worker.join();

    ASSERT_TRUE(run.at("ok").get<bool>()) << run.dump();
    const int day = run.at("result").at("day").get<int>();
    EXPECT_EQ(day, mal_abm_state_completed_days(e));
    EXPECT_EQ(mal_abm_state_is_running(e), 0);
    std::cout << "[ info ] stop_now seen at day " << day << " of " << call(e, "max_days").at("result") << "\n";
    // the stop is honoured at a day boundary: the run stopped short of day 40 with a warning, or it had already ended
    if (day < 40) EXPECT_EQ(run.at("result").at("warnings"), json::array({"RUN_ENDED_BEFORE_DAY"}));
    EXPECT_EQ(call(e, "read_summary").at("result").at("day"), day);
    mal_abm_state_destroy(e);
}

TEST(StateCapi, DestroyWhileIdleAndTwoEnginesInTheSameProcess) {
    mal_abm_state* a = make_engine(2);
    mal_abm_state* b = make_engine(2);
    ASSERT_NE(a, nullptr);
    ASSERT_NE(b, nullptr);
    EXPECT_NE(a, b);
    EXPECT_EQ(call(a, "run_until", R"({"day":2})").at("result").at("day"), 2);
    EXPECT_EQ(call(b, "read_summary").at("result").at("day"), 0);       // independent
    mal_abm_state_destroy(a);
    mal_abm_state_destroy(b);
}
