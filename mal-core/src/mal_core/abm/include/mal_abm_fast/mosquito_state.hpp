// SPDX-License-Identifier: MIT
// mosquito_state.hpp — Structure-of-Arrays mosquito population.
//
// One element per agent across all SoA vectors. The "packed" layout
// is critical for SIMD: only indices [0, n_alive) are valid, and
// operations (mortality, growth, EIP, dispersal, birth) rewrite the
// vectors in place by compacting survivors to the front.
//
// `uid` is the unique_id (stable for the agent's lifetime). `stage`
// is 1 for adults; the immatures live in the pools' cohort bank.
// The counters are 16-bit: billions of adults must fit in memory.
// `sex` is MALE=0 / FEMALE=1; only females take blood meals.
// `parasite_eip_progress` tracks Plasmodium development in adult
// females only (starts at 0; meaningful from M7.2 onwards).
#pragma once

#include <cstdint>
#include <vector>

#include "gonotrophic_cycle.hpp"
#include "pool_oviposition.hpp"
#include "swarm_site_field.hpp"

namespace mal_abm_fast {

enum class VectorTransmissionState : uint8_t {
    SUSCEPTIBLE = 0,
    EXPOSED     = 1,
    INFECTIOUS  = 2,
};

struct MosquitoSoA {
    std::vector<int64_t>  uid;                    // unique_id (stable for the agent's life)
    std::vector<int16_t>  row;                    // current cell (row, col)
    std::vector<int16_t>  col;
    std::vector<uint8_t>  stage;                  // 0 = immature/aquatic, 1 = adult
    std::vector<uint8_t>  sex;                    // 0 = MALE, 1 = FEMALE
    std::vector<float>    lon;                    // EPSG:4326 deg (0 = not yet set)
    std::vector<float>    lat;                    // EPSG:4326 deg (0 = not yet set)
    std::vector<float>    parasite_eip_progress;  // Plasmodium EIP in adult females only
    std::vector<int16_t>  stage_age;              // (never incremented; legacy)
    std::vector<int32_t>  born_day;               // completed days when the adult appeared (D3 of the state API); age = completed - born_day

    // G4: Gonotrophic cycle fields (females only; males keep defaults).
    std::vector<uint8_t>  gonotrophic_state;      // GonotrophicState enum
    std::vector<int16_t>  gonotrophic_timer;      // days in current state
    std::vector<int16_t>  gonotrophic_cycles;     // completed gonotrophic cycles (first = 0)
    std::vector<uint8_t>    feeding_success;  // 1 if fed today
    std::vector<uint8_t>  vector_state;            // VectorTransmissionState (0=SUSCEPTIBLE, 1=EXPOSED, 2=INFECTIOUS)

    // Paso 5: continuous metric position (plan §1/§3), metres from the
    // south-west corner of the AOI. NaN = "not set yet": the submodel derives
    // it from lon/lat on the first day. row/col/lon/lat become DERIVED from it.
    std::vector<float>    pos_x;
    std::vector<float>    pos_y;
    // Last stage the perception cascade reached for this adult (CascadeStage).
    std::vector<uint8_t>  cascade_stage;
    // Pool route (plan charcas-individuales). target_pool_id: the pool the agent is at today because of a pool
    // event (emergence: natal pool; oviposition: chosen pool, the committed
    // flight arrives the same day); cleared at the next day's adult pass.
    std::vector<uint32_t> target_pool_id;
    std::vector<int16_t>  days_searched;   // gravid search days with no pool chosen
    std::vector<float>    walk_heading;    // exploration heading (rad)
    std::vector<uint8_t>  has_heading;     // 0 before the first exploration step

    // Paso 8 (male layer, plan §8). `swarm_site_id`: the id of the swarm site a MALE
    // is in (§8.2); kNoSwarmSite (-1) = loose: he searches by flight (male_swarm_flight_pass)
    // and does not reproduce; kSwarmSitePending (-2) = born/seeded, still loose (set at birth). A female
    // has no site (decision F revised): always -1. `inseminated` and
    // `nights_uninseminated` and `inseminated` are used by females only: a female is
    // inseminated once (monandry, the sperm lasts for life, `inseminated` never returns
    // to 0). Males have no insemination state: they pair up to male_females_per_night_max
    // females each night (plan §8.1).
    std::vector<int32_t>  swarm_site_id;
    std::vector<uint8_t>  inseminated;
    std::vector<int16_t>  nights_uninseminated;

    int64_t n_alive  = 0;   // valid prefix length of all SoA vectors
    int64_t next_uid = 0;   // next unique_id to allocate
};

}  // namespace mal_abm_fast
