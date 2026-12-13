// SPDX-License-Identifier: MIT
// test_state_error.cpp — the refusals of the state API: the text "TOKEN: message" the Python tests compare, and the
// stable numeric code of each token (the table of the C ABI, plan abm-en-directo F0b). Links mal_abm_state_core,
// which has no pybind11: it also proves that the core builds without Python.
#include <gtest/gtest.h>

#include <stdexcept>
#include <string>

#include "mal_abm_fast/state_error.hpp"

using namespace mal_abm_fast::state;

TEST(StateError, WhatIsTokenColonSpaceMessage) {
    try {
        refuse("RUN_IN_PROGRESS", "the run is in progress");
        FAIL() << "refuse must throw";
    } catch (const StateError& e) {
        EXPECT_STREQ(e.what(), "RUN_IN_PROGRESS: the run is in progress");
        EXPECT_EQ(e.token(), "RUN_IN_PROGRESS");
        EXPECT_EQ(e.message(), "the run is in progress");
        EXPECT_EQ(e.code(), StateCode::RunInProgress);
    }
}

TEST(StateError, IsARuntimeErrorSoPythonRaisesRuntimeError) {
    EXPECT_THROW(refuse("NOT_FOUND"), std::runtime_error);
    try { refuse("NOT_FOUND"); } catch (const std::runtime_error& e) { EXPECT_STREQ(e.what(), "NOT_FOUND: "); }
}

TEST(StateError, EveryTokenHasItsStableCode) {
    // The numbers are part of the ABI: this table must never change an existing row.
    const struct { const char* token; int code; } rows[] = {
        {"RUN_IN_PROGRESS", 1}, {"ENGINE_BROKEN", 2}, {"DAY_PASSED", 3}, {"RUN_ENDED", 4}, {"DAY_UNAVAILABLE", 5},
        {"NOT_FOUND", 6}, {"OUT_OF_MAP", 7}, {"WRONG_TYPE", 8}, {"WRONG_VALUE", 9}, {"READ_ONLY", 10},
        {"IMMUTABLE_FIELD", 11}, {"DERIVED_FIELD", 12}, {"REMOVE_NOT_SUPPORTED", 13}, {"CONSTANT_NOT_DELETABLE", 14},
        {"CAPACITY_EXCEEDED", 15}, {"POPULATION_MAX", 16}, {"NOT_IMPLEMENTED", 17}, {"ENGINE_FAILED", 18}};
    for (const auto& r : rows) {
        EXPECT_EQ(static_cast<int>(code_of_token(r.token)), r.code) << r.token;
        EXPECT_EQ(token_of_code(static_cast<StateCode>(r.code)), r.token) << r.code;
    }
}

TEST(StateError, AnUnknownTokenIsUnknown) {
    EXPECT_EQ(code_of_token("NOPE"), StateCode::Unknown);
    EXPECT_TRUE(token_of_code(StateCode::Ok).empty());
    EXPECT_TRUE(token_of_code(StateCode::Unknown).empty());
}
