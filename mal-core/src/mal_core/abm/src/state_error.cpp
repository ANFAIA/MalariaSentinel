// SPDX-License-Identifier: MIT
// state_error.cpp — token <-> stable code table of the state API (see state_error.hpp).
#include "mal_abm_fast/state_error.hpp"

#include <array>

namespace mal_abm_fast::state {

namespace {
struct Row { StateCode code; std::string_view token; };

// One row per token. The numbers live in the enum (state_error.hpp); this is the spelling.
constexpr std::array<Row, 18> kTable{{
    {StateCode::RunInProgress, "RUN_IN_PROGRESS"},
    {StateCode::EngineBroken, "ENGINE_BROKEN"},
    {StateCode::DayPassed, "DAY_PASSED"},
    {StateCode::RunEnded, "RUN_ENDED"},
    {StateCode::DayUnavailable, "DAY_UNAVAILABLE"},
    {StateCode::NotFound, "NOT_FOUND"},
    {StateCode::OutOfMap, "OUT_OF_MAP"},
    {StateCode::WrongType, "WRONG_TYPE"},
    {StateCode::WrongValue, "WRONG_VALUE"},
    {StateCode::ReadOnly, "READ_ONLY"},
    {StateCode::ImmutableField, "IMMUTABLE_FIELD"},
    {StateCode::DerivedField, "DERIVED_FIELD"},
    {StateCode::RemoveNotSupported, "REMOVE_NOT_SUPPORTED"},
    {StateCode::ConstantNotDeletable, "CONSTANT_NOT_DELETABLE"},
    {StateCode::CapacityExceeded, "CAPACITY_EXCEEDED"},
    {StateCode::PopulationMax, "POPULATION_MAX"},
    {StateCode::NotImplemented, "NOT_IMPLEMENTED"},
    {StateCode::EngineFailed, "ENGINE_FAILED"},
}};
}  // namespace

StateCode code_of_token(std::string_view token) noexcept {
    for (const Row& r : kTable) if (r.token == token) return r.code;
    return StateCode::Unknown;
}

std::string_view token_of_code(StateCode code) noexcept {
    for (const Row& r : kTable) if (r.code == code) return r.token;
    return {};
}

}  // namespace mal_abm_fast::state
