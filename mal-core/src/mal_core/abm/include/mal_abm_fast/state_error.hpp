// SPDX-License-Identifier: MIT
// state_error.hpp — the refusals of the state API (library mal_abm_state_core, no pybind).
//
// Every rejection of the state API is a `StateError`: a token (the contract the tests compare) and a
// free message. `what()` is "TOKEN: message", the text the Python binding has always raised as a
// RuntimeError. The token also has a STABLE NUMERIC CODE (`StateCode`), the value the plain C ABI
// reports (plan abm-en-directo, F0b). The table below is the single list of tokens: a new token is
// appended with a new number; numbers are never reused or changed.
#pragma once

#include <stdexcept>
#include <string>
#include <string_view>

namespace mal_abm_fast::state {

/// Stable code of each token. 0 is "no error". Numbers are part of the ABI: never renumber.
enum class StateCode : int {
    Ok = 0,
    RunInProgress = 1,          // RUN_IN_PROGRESS: reads and edits are refused while the engine runs
    EngineBroken = 2,           // ENGINE_BROKEN: a day failed; the engine is no longer usable
    DayPassed = 3,              // DAY_PASSED: run_until a day already completed
    RunEnded = 4,               // RUN_ENDED: continue after the last day
    DayUnavailable = 5,         // DAY_UNAVAILABLE: that day's data is no longer kept
    NotFound = 6,               // NOT_FOUND: no such entity, constant or variable
    OutOfMap = 7,               // OUT_OF_MAP: a cell or a position outside the map
    WrongType = 8,              // WRONG_TYPE: a value of the wrong type
    WrongValue = 9,             // WRONG_VALUE: a value of the right type that is not valid
    ReadOnly = 10,              // READ_ONLY: a constant the engine cannot take an edit of
    ImmutableField = 11,        // IMMUTABLE_FIELD
    DerivedField = 12,          // DERIVED_FIELD
    RemoveNotSupported = 13,    // REMOVE_NOT_SUPPORTED: no emitter since L40 (2026-12-15); the number is kept, never reused
    ConstantNotDeletable = 14,  // CONSTANT_NOT_DELETABLE
    CapacityExceeded = 15,      // CAPACITY_EXCEEDED: a swarm capacity, or the engine's capacity
    PopulationMax = 16,         // POPULATION_MAX: the operational population limit
    NotImplemented = 17,        // NOT_IMPLEMENTED
    EngineFailed = 18,          // ENGINE_FAILED: any other failure of the engine
    Unknown = 1000              // a token that is not in this table
};

/// The code of a token ("RUN_IN_PROGRESS" -> StateCode::RunInProgress); StateCode::Unknown when absent.
StateCode code_of_token(std::string_view token) noexcept;

/// The token of a code ("RUN_IN_PROGRESS"); empty for Ok and Unknown.
std::string_view token_of_code(StateCode code) noexcept;

/// A refusal of the state API. `what()` is "TOKEN: message".
class StateError : public std::runtime_error {
public:
    StateError(std::string token, std::string message)
        : std::runtime_error(token + ": " + message), token_(std::move(token)), message_(std::move(message)) {}
    const std::string& token() const noexcept { return token_; }
    const std::string& message() const noexcept { return message_; }
    StateCode code() const noexcept { return code_of_token(token_); }

private:
    std::string token_;
    std::string message_;
};

/// Throws StateError(token, msg). The tests compare tokens, never messages.
[[noreturn]] inline void refuse(const std::string& token, const std::string& msg = "") {
    throw StateError(token, msg);
}

}  // namespace mal_abm_fast::state
