// SPDX-License-Identifier: MIT
// bite_ledger.hpp — Aggregate feeding events per cell per day.
//
// The BiteLedger records host-seeking attempts, successful blood
// meals, and mosquito deaths per cell per host type per day. It is
// reset at the start of each day and queried by the coordinator
// for output.
#pragma once

#include <cstdint>
#include <unordered_map>
#include <vector>

#include "gonotrophic_cycle.hpp"

namespace mal_abm_fast {

/// Per-cell per-host-type aggregate for one day.
struct BiteEventAggregate {
    int32_t row            = 0;
    int32_t col            = 0;
    HostType host          = HostType::HUMAN;
    int64_t attempts       = 0;
    int64_t successful_meals = 0;
    int64_t infectious_meals = 0;  // successful meals delivered by infectious vectors (I_V)
    int64_t mosquito_deaths = 0;  // from ITN/IRS (future) or feeding failure
};

/// One blood meal as an individual event (plan §11, Paso 5/2b): WHO bit WHOM,
/// WHEN and WHERE. `human_id` is the persistent identifier of the person bitten
/// (-1 for an animal host); `new_infection` is set by the transmission step when
/// the bite exposed that person.
struct BiteEvent {
    int32_t   day            = 0;
    uint8_t   phase          = 0;       // TimePhase of the contact
    int64_t   mosquito_uid   = -1;
    int64_t   human_id       = -1;      // -1 = animal host
    int64_t   person_index   = -1;      // index into HumanSoA (-1 = none)
    HostType  host           = HostType::HUMAN;
    int32_t   row            = 0;       // cell of the host
    int32_t   col            = 0;
    float     x              = 0.0f;    // host position (m from the SW corner)
    float     y              = 0.0f;
    bool      infectious_vector = false;  // the mosquito was I_V
    bool      vector_infected   = false;  // the bite infected a susceptible mosquito (E_V)
    bool      new_infection     = false;  // the bite exposed the person
};

/// Aggregate feeding events per cell per host type per day.
///
/// The submodel calls record_attempt / record_success / record_death
/// during the nightly host-seeking loop. The coordinator reads
/// today() after advance_day() for output and ITN/IRS logic.
class BiteLedger {
public:
    BiteLedger() = default;

    /// Record a feeding attempt at (row, col) for the given host type.
    void record_attempt(int32_t row, int32_t col, HostType host) {
        auto& agg = find_or_create(row, col, host);
        agg.attempts++;
    }

    /// Record a successful blood meal at (row, col).
    void record_success(int32_t row, int32_t col, HostType host) {
        auto& agg = find_or_create(row, col, host);
        agg.successful_meals++;
    }

    /// Record a successful infectious blood meal at (row, col) (vector is I_V).
    void record_infectious_success(int32_t row, int32_t col, HostType host) {
        auto& agg = find_or_create(row, col, host);
        agg.successful_meals++;
        agg.infectious_meals++;
    }

    /// Record a mosquito death during feeding (future: ITN/IRS).
    void record_death(int32_t row, int32_t col, HostType host) {
        auto& agg = find_or_create(row, col, host);
        agg.mosquito_deaths++;
    }

    /// Reset all aggregates (and events) for the next day.
    void reset_day() {
        today_.clear();
        index_.clear();
        events_.clear();
    }

    /// Individual blood-meal events of today (one per successful meal on a
    /// person; the aggregate above stays the contract of the COG and ITN/IRS).
    void record_event(const BiteEvent& e) { events_.push_back(e); }
    const std::vector<BiteEvent>& events_today() const { return events_; }
    std::vector<BiteEvent>& events_today_mutable() { return events_; }

    /// Read-only access to today's aggregates.
    const std::vector<BiteEventAggregate>& today() const { return today_; }

    /// Total successful meals across all cells and host types today.
    int64_t total_successful_meals() const {
        int64_t sum = 0;
        for (const auto& agg : today_) {
            sum += agg.successful_meals;
        }
        return sum;
    }

    /// Total infectious meals across all cells and host types today.
    int64_t total_infectious_meals() const {
        int64_t sum = 0;
        for (const auto& agg : today_) {
            sum += agg.infectious_meals;
        }
        return sum;
    }

    /// Total attempts across all cells and host types today.
    int64_t total_attempts() const {
        int64_t sum = 0;
        for (const auto& agg : today_) {
            sum += agg.attempts;
        }
        return sum;
    }

private:
    std::vector<BiteEventAggregate> today_;
    std::vector<BiteEvent> events_;

    /// (row, col, host) -> position in today_. Only a lookup: today_ keeps the
    /// order of first appearance, which the outputs follow.
    std::unordered_map<uint64_t, size_t> index_;

    /// Find existing aggregate for (row, col, host) or create a new one.
    BiteEventAggregate& find_or_create(int32_t row, int32_t col, HostType host) {
        const uint64_t key = (static_cast<uint64_t>(static_cast<uint32_t>(row)) << 36) ^
                             (static_cast<uint64_t>(static_cast<uint32_t>(col)) << 8) ^
                             static_cast<uint64_t>(static_cast<uint8_t>(host));
        const auto [it, inserted] = index_.try_emplace(key, today_.size());
        if (inserted) today_.push_back({row, col, host, 0, 0, 0});
        return today_[it->second];
    }
};

}  // namespace mal_abm_fast
