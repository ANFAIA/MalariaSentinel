// SPDX-License-Identifier: MIT
// state_view.hpp — the engine state as plain rows, read once and shared.
//
// Plan abm-state-api P2 ("one source"): the population animation, the `--debug` Parquet view and
// the Python binding read the adults and the people through these functions instead of walking
// the engine's arrays each in its own way. Reads are const and consume no random numbers.
#pragma once

#include <cstdint>
#include <vector>

namespace mal_abm_fast {

class Engine;
struct AOI;

/// One live adult, in the engine's own units.
struct AdultView {
    int64_t uid = 0;
    uint8_t sex = 0;               // 0 = male, 1 = female
    float x_m = 0.0f, y_m = 0.0f;  // metres from the SW corner (derived from lon/lat when never set)
    double lon = 0.0, lat = 0.0;
    int32_t row = 0, col = 0;      // the engine's own cell of the adult (metric convention)
    int32_t stage_age = 0;         // legacy field, as the debug view has always written it
    int32_t born_day = 0;
    uint8_t gonotrophic_state = 0;
    uint8_t vector_state = 0;
    uint8_t cascade_stage = 0;
    int32_t swarm_site_id = -1;
    uint8_t inseminated = 0;
    int32_t nights_uninseminated = 0;
    uint32_t target_pool = 0xFFFFFFFFu;   // kNoPool when none
};

/// One person.
struct PersonView {
    int64_t human_id = 0;
    int32_t cell_id = 0;
    float x_m = 0.0f, y_m = 0.0f;   // current position
    uint8_t state = 0;
    int32_t timer = 0;
};

/// Every live adult (stage 1), in storage order.
std::vector<AdultView> read_adult_views(const Engine& engine);

/// Every person, in storage order (empty without an individual human population).
std::vector<PersonView> read_person_views(const Engine& engine);

/// What one animation frame counts: the adults by sex, the infectious ones and the adults per cell.
struct FrameCounts {
    int64_t n_females = 0, n_males = 0, n_infected = 0;
    int32_t h = 0, w = 0;
    std::vector<uint32_t> cell_adults;   // h * w, row-major
};

FrameCounts count_frame(const std::vector<AdultView>& adults, int32_t h, int32_t w);

}  // namespace mal_abm_fast
