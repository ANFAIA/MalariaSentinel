// SPDX-License-Identifier: MIT
// mosquito_submodel.cpp — F1.b: Polars-style vectorised mosquito half
// of the ABM, ported to a C++20 SoA.
//
// Per-day order (mirrors `mal_ghana_sim.abm.mosquito_submodel.
// MosquitoSubmodel.advance_day` exactly):
//   1. larva_mortality_inactive(patch_states)
//   2.5. larva_mortality_density(patch_states)
//   2. larva_growth(patch_states)
//   3. larva_to_adult()
//   4. adult_dispersal()
//   6. adult_mortality(patch_states)
//   5. birth(aoi, patch_states)
//
// Determinism: every stochastic draw goes through `rng_` (the
// per-submodel `Prng`). The draw order — one `uniform_double()` per
// adult in `adult_dispersal`, then two `normal()` draws per
// dispersing adult via `dispersal::offset_m`, and one `binomial()`
// per active patch in `birth` — matches the Python reference's
// `np.random.default_rng` sequence so F1.e can byte-compare the
// per-day outputs.
#include "mal_abm_fast/mosquito_submodel.hpp"

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <limits>
#include <unordered_map>
#include <utility>
#include <vector>

#include "mal_abm_fast/aoi.hpp"
#include "mal_abm_fast/seeding.hpp"
#include "mal_abm_fast/prng.hpp"
#include "mal_abm_fast/birth_rate.hpp"
#include "mal_abm_fast/gonotrophic_cycle.hpp"
#include "mal_abm_fast/bite_ledger.hpp"
#include "mal_abm_fast/multirate_scheduler.hpp"
#include "mal_abm_fast/wind_field.hpp"
#include "mal_abm_fast/human_state.hpp"
#include "mal_abm_fast/transmission.hpp"
#include "mal_abm_fast/host_cascade.hpp"
#include "mal_abm_fast/animal_feeding.hpp"
#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/pool_runtime.hpp"

namespace mal_abm_fast {

namespace {

// Transmission-step counters (environment-gated: MAL_ABM_TRANSMISSION_DEBUG=1).
// They exist to prove where the human→vector link is lost: how many feeds
// happen, how many land on humans, how many of those see I_H > 0 in the
// host cell, and how many infection draws succeed.
struct TransmissionDebugStats {
    int64_t feeds            = 0;
    int64_t human_feeds      = 0;
    int64_t human_evaluated  = 0;  // susceptible vector + enabled params
    int64_t human_prev_pos   = 0;  // host cell had I_H > 0
    int64_t human_infected   = 0;  // p_inf draw succeeded
    double  p_sum            = 0.0;
    double  p_max            = 0.0;
    int64_t grid_null        = 0;
    int64_t params_null      = 0;
    int64_t params_disabled  = 0;
};

// Per thread: rollouts run in parallel and each one feeds on its own thread.
thread_local TransmissionDebugStats g_tdbg;

inline bool transmission_debug_enabled() {
    static const bool on = (std::getenv("MAL_ABM_TRANSMISSION_DEBUG") != nullptr);
    return on;
}

inline void record_female_feed(
    size_t si, MosquitoSoA& soa, HostType host,
    int32_t host_row, int32_t host_col,
    BiteLedger& bite_ledger,
    const HumanCompartmentGrid* human_grid,
    const TransmissionParams* transmission_params,
    Prng& rng,
    int64_t person = -1)
{
    const bool is_infectious =
        (soa.vector_state[si] == static_cast<uint8_t>(VectorTransmissionState::INFECTIOUS));
    // Epidemiological credit goes to the HOST's cell: the bite landed on
    // a host found by the cascade, so both
    // the infectious-meal record (vector→human pressure) and the
    // human→vector prevalence draw must use the host cell, not the
    // mosquito's resting cell.
    if (is_infectious) {
        bite_ledger.record_infectious_success(host_row, host_col, host);
    } else {
        bite_ledger.record_success(host_row, host_col, host);
    }

    const bool dbg = transmission_debug_enabled();
    if (dbg) {
        ++g_tdbg.feeds;
        if (host == HostType::HUMAN) ++g_tdbg.human_feeds;
    }
    if (host == HostType::HUMAN &&
        soa.vector_state[si] == static_cast<uint8_t>(VectorTransmissionState::SUSCEPTIBLE) &&
        human_grid && transmission_params && transmission_params->enabled)
    {
        // Paso 5: when the person bitten is identified, the pickup depends on
        // THAT person (prev_h), not on the prevalence of the cell.
        const double prev = (person >= 0)
            ? (human_grid->people().state[static_cast<size_t>(person)] ==
                       static_cast<uint8_t>(HumanState::INFECTIOUS) ? 1.0 : 0.0)
            : human_grid->prev_at(host_row, host_col);
        if (dbg) {
            ++g_tdbg.human_evaluated;
            if (prev > 0.0) ++g_tdbg.human_prev_pos;
        }
        if (prev > 0.0) {
            const double p_inf = static_cast<double>(transmission_params->beta_hv) * prev;
            if (dbg) {
                g_tdbg.p_sum += p_inf;
                if (p_inf > g_tdbg.p_max) g_tdbg.p_max = p_inf;
            }
            if (rng.uniform_double() < p_inf) {
                soa.vector_state[si] = static_cast<uint8_t>(VectorTransmissionState::EXPOSED);
                soa.parasite_eip_progress[si] = 0.0f;
                transmission_params->record_vector_new_exposure();
                if (dbg) ++g_tdbg.human_infected;
            }
        }
    } else if (dbg && host == HostType::HUMAN) {
        if (!human_grid) ++g_tdbg.grid_null;
        else if (!transmission_params) ++g_tdbg.params_null;
        else if (!transmission_params->enabled) ++g_tdbg.params_disabled;
    }
}

// Swap agent `i` with agent `n-1` in every SoA vector. Caller must
// ensure 0 <= i < n. No-op when i == n-1 (degenerate case: the agent
// at the end of the live range just needs `n_alive` decremented).
inline void swap_with_last(MosquitoSoA& soa, int64_t i, int64_t n) {
    if (i == n - 1) return;
    std::swap(soa.uid[i],          soa.uid[n - 1]);
    std::swap(soa.row[i],          soa.row[n - 1]);
    std::swap(soa.col[i],          soa.col[n - 1]);
    std::swap(soa.stage[i],        soa.stage[n - 1]);
    std::swap(soa.sex[i],          soa.sex[n - 1]);
    std::swap(soa.lon[i],          soa.lon[n - 1]);
    std::swap(soa.lat[i],          soa.lat[n - 1]);
    std::swap(soa.parasite_eip_progress[i], soa.parasite_eip_progress[n - 1]);
    std::swap(soa.stage_age[i],    soa.stage_age[n - 1]);
    std::swap(soa.born_day[i],     soa.born_day[n - 1]);
    std::swap(soa.gonotrophic_state[i], soa.gonotrophic_state[n - 1]);
    std::swap(soa.gonotrophic_timer[i], soa.gonotrophic_timer[n - 1]);
    std::swap(soa.gonotrophic_cycles[i], soa.gonotrophic_cycles[n - 1]);
    std::swap(soa.feeding_success[i],   soa.feeding_success[n - 1]);
    std::swap(soa.vector_state[i],      soa.vector_state[n - 1]);
    std::swap(soa.pos_x[i],             soa.pos_x[n - 1]);
    std::swap(soa.pos_y[i],             soa.pos_y[n - 1]);
    std::swap(soa.cascade_stage[i],     soa.cascade_stage[n - 1]);
    std::swap(soa.target_pool_id[i],    soa.target_pool_id[n - 1]);
    std::swap(soa.days_searched[i],     soa.days_searched[n - 1]);
    std::swap(soa.walk_heading[i],      soa.walk_heading[n - 1]);
    std::swap(soa.has_heading[i],       soa.has_heading[n - 1]);
    std::swap(soa.swarm_site_id[i],     soa.swarm_site_id[n - 1]);
    std::swap(soa.inseminated[i],       soa.inseminated[n - 1]);
    std::swap(soa.nights_uninseminated[i], soa.nights_uninseminated[n - 1]);
}

// Trim every SoA vector to `new_size` (the new live range after a
// compaction op). No-op when new_size == current size.
inline void trim_soa(MosquitoSoA& soa, size_t new_size) {
    if (new_size >= soa.uid.size()) return;
    soa.uid.resize(new_size);
    soa.row.resize(new_size);
    soa.col.resize(new_size);
    soa.stage.resize(new_size);
    soa.sex.resize(new_size);
    soa.lon.resize(new_size);
    soa.lat.resize(new_size);
    soa.parasite_eip_progress.resize(new_size);
    soa.stage_age.resize(new_size);
    soa.born_day.resize(new_size);
    soa.gonotrophic_state.resize(new_size);
    soa.gonotrophic_timer.resize(new_size);
    soa.gonotrophic_cycles.resize(new_size);
    soa.feeding_success.resize(new_size);
    soa.vector_state.resize(new_size);
    soa.pos_x.resize(new_size);
    soa.pos_y.resize(new_size);
    soa.cascade_stage.resize(new_size);
    soa.target_pool_id.resize(new_size);
    soa.days_searched.resize(new_size);
    soa.walk_heading.resize(new_size);
    soa.has_heading.resize(new_size);
    soa.swarm_site_id.resize(new_size);
    soa.inseminated.resize(new_size);
    soa.nights_uninseminated.resize(new_size);
}

// The pool-route fields of a newly appended agent.
inline void push_pool_fields(MosquitoSoA& soa, uint32_t pool_id) {
    soa.target_pool_id.push_back(pool_id);
    soa.days_searched.push_back(0);
    soa.walk_heading.push_back(0.0f);
    soa.has_heading.push_back(0);
}

// The male-layer fields of a newly appended agent (plan §8): a male is born
// without an assigned site (the assignment pass of the day resolves it); a
// female never has one.
inline void push_mating_fields(MosquitoSoA& soa, int32_t site_id, bool inseminated) {
    soa.swarm_site_id.push_back(site_id);
    soa.inseminated.push_back(inseminated ? 1 : 0);
    soa.nights_uninseminated.push_back(0);
}

// Avalanche of the day index: the pairing stream of a night depends on the day.
inline uint64_t mix_day(uint64_t day) {
    uint64_t st = day + 1;
    return splitmix64(st);
}

// Deterministic stream of one agent and one purpose (plan §8.2: seeded RNG,
// assignment in id order). Independent of the SoA order and of the main stream.
inline Prng agent_stream(uint64_t seed, int64_t uid, uint64_t salt) {
    uint64_t st = seed ^ (static_cast<uint64_t>(uid) * 0x9E3779B97F4A7C15ULL) ^ (salt << 40);
    return Prng(splitmix64(st));
}

}  // namespace

// ---------------------------------------------------------------------------
// Cell-centre helpers
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// Seeding constructor (pool route). Each SeedInstruction places `n_adults`
// adults at its cell centre, ready to disperse on day 1. Its immatures are
// placed in the pools by the engine (take_immatures_) and are not seeded here.
// ---------------------------------------------------------------------------

MosquitoSubmodel::MosquitoSubmodel(const std::vector<SeedInstruction>& adults,
                                   uint64_t seed)
    : rng_(seed) {
    int64_t total = 0;
    for (const auto& inst : adults) {
        if (inst.n_adults > 0) total += static_cast<int64_t>(inst.n_adults);
    }
    if (total <= 0) {
        soa_.n_alive  = 0;
        soa_.next_uid = 0;
        return;
    }
    const size_t cap = static_cast<size_t>(total);
    soa_.uid.reserve(cap);
    soa_.row.reserve(cap);
    soa_.col.reserve(cap);
    soa_.stage.reserve(cap);
    soa_.sex.reserve(cap);
    soa_.lon.reserve(cap);
    soa_.lat.reserve(cap);
    soa_.pos_x.reserve(cap);
    soa_.pos_y.reserve(cap);

    for (const auto& inst : adults) {
        for (int32_t j = 0; j < inst.n_adults; ++j) {
            const uint8_t sex = (rng_.uniform_double() < species_params_.male_ratio) ? 0 : 1;
            push_adult_(soa_.next_uid++, inst.row, inst.col, sex,
                        static_cast<float>(inst.lon), static_cast<float>(inst.lat),
                        std::numeric_limits<float>::quiet_NaN(),
                        std::numeric_limits<float>::quiet_NaN(), kNoPool);
        }
    }
    soa_.n_alive = static_cast<int64_t>(soa_.uid.size());
}

void MosquitoSubmodel::seed_scenario(
    const ScenarioSpec& spec,
    const std::function<ScenarioCell(double, double)>& locate) {
    for (const auto& a : spec.agents) {
        const ScenarioCell c = locate(a.x, a.y);
        soa_.uid.push_back(static_cast<int64_t>(soa_.uid.size()));
        soa_.row.push_back(c.row);
        soa_.col.push_back(c.col);
        soa_.stage.push_back(1);  // adult
        soa_.sex.push_back(static_cast<uint8_t>(a.sex));
        soa_.lon.push_back(static_cast<float>(c.lon));
        soa_.lat.push_back(static_cast<float>(c.lat));
        soa_.parasite_eip_progress.push_back(0.0f);
        soa_.stage_age.push_back(a.age_days);
        soa_.born_day.push_back(-a.age_days);
        soa_.gonotrophic_state.push_back(static_cast<uint8_t>(a.state));
        soa_.gonotrophic_timer.push_back(0);
        soa_.gonotrophic_cycles.push_back(0);
        soa_.feeding_success.push_back(0);
        soa_.vector_state.push_back(static_cast<uint8_t>(
            a.infective ? VectorTransmissionState::INFECTIOUS
                        : VectorTransmissionState::SUSCEPTIBLE));
        soa_.pos_x.push_back(static_cast<float>(a.x));
        soa_.pos_y.push_back(static_cast<float>(a.y));
        soa_.cascade_stage.push_back(0);
        push_pool_fields(soa_, kNoPool);
        // A seeded male with no declared site is "born today": the assignment
        // rule draws his site on day 1. A female has no site.
        push_mating_fields(soa_, a.sex == AdultSex::MALE ? a.swarm_site_id : kNoSwarmSite,
                           a.inseminated);
    }
    // Aquatic cohorts of a scenario are pools (the engine seeds them into the
    // pool bank); the spec validator rejects an aquatic entry without a pool.
    soa_.n_alive  = static_cast<int64_t>(soa_.uid.size());
    soa_.next_uid = static_cast<int64_t>(soa_.uid.size());
}

// ---------------------------------------------------------------------------
// Per-day orchestrator
// ---------------------------------------------------------------------------

namespace {

// Count the number of agents in stage `stage` (0=larva, 1=adult).
// Used by the debug instrumentation to log per-day breakdowns
// without re-walking the SoA twice in the hot path.
inline int64_t count_stage(const MosquitoSoA& soa, uint8_t stage) {
    int64_t n = 0;
    for (int64_t i = 0; i < soa.n_alive; ++i) {
        if (soa.stage[static_cast<size_t>(i)] == stage) ++n;
    }
    return n;
}

}  // namespace

void MosquitoSubmodel::advance_day(const AOI& aoi) {
    const int64_t day_idx = day_counter_++;
    bool want_log = false;
    if (debug_population_) {
        want_log = (day_idx < 10) || (day_idx % 5 == 0);
    }

    if (transmission_debug_enabled()) {
        int64_t n_hs = 0;
        for (int64_t i = 0; i < soa_.n_alive; ++i) {
            const size_t si = static_cast<size_t>(i);
            if (soa_.stage[si] == 1 && soa_.sex[si] == 1 &&
                soa_.gonotrophic_state[si] ==
                    static_cast<uint8_t>(GonotrophicState::HOST_SEEKING)) {
                ++n_hs;
            }
        }
        std::fprintf(stderr,
            "abm_tx_wiring: day=%lld host_landscape=%d cascade=%d "
            "n_host_seeking_start=%lld\n",
            static_cast<long long>(day_idx),
            host_landscape_ ? 1 : 0, cascade_enabled() ? 1 : 0,
            static_cast<long long>(n_hs));
    }

    // Pool events of the previous day are over.
    std::fill(soa_.target_pool_id.begin(), soa_.target_pool_id.end(), kNoPool);
    // TP section 8, steps 3-6: rain loss, desiccation, development, emergence.
    pools_->bank().advance_day(pools_->world(), pools_->forcing(), pools_->params());
    // Dead agents may still sit past n_alive: drop them before appending.
    trim_soa(soa_, static_cast<size_t>(soa_.n_alive));
    const int64_t n_emerged = emerge_from_pools_(aoi);
    soa_.n_alive = static_cast<int64_t>(soa_.uid.size());

    // Adults alive after emergence: deaths of the day (starvation, windborne
    // loss and adult mortality) are counted against this number.
    const int64_t n_alive_after_emergence = soa_.n_alive;

    // -- G4: gonotrophic cycle (females only) --
    init_positions(aoi);
    // Paso 8: the males born (or seeded) today choose their swarm site.
    const int64_t n_assigned_today = [&]() {
        int64_t n = 0;
        for (int64_t i = 0; i < soa_.n_alive; ++i) {
            const size_t si = static_cast<size_t>(i);
            if (soa_.stage[si] == 1 && soa_.sex[si] == 0 &&
                soa_.swarm_site_id[si] == kSwarmSitePending) ++n;
        }
        return n;
    }();
    assign_pending_males(aoi);
    bite_ledger_.reset_day();
    int64_t n_feeding_attempts = 0;
    int64_t n_successful_feeds = 0;
    int64_t n_ovipositions = 0;

    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] != 1) continue;
        if (soa_.sex[si] != 1) continue;  // females only

        auto g_state = static_cast<GonotrophicState>(soa_.gonotrophic_state[si]);
        int32_t g_timer = soa_.gonotrophic_timer[si];
        int32_t g_cycles = soa_.gonotrophic_cycles[si];
        soa_.feeding_success[si] = 0;

        // Daily state transition
        advance_gonotrophic_one_day(
            g_state, g_timer, g_cycles, gonotrophic_params_);
        soa_.gonotrophic_timer[si] = static_cast<int16_t>(g_timer);
        soa_.gonotrophic_cycles[si] = static_cast<int16_t>(g_cycles);
        soa_.gonotrophic_state[si] = static_cast<uint8_t>(g_state);

        // Starvation timer for HOST_SEEKING (Plan D).
        if (g_state == GonotrophicState::HOST_SEEKING) {
            soa_.gonotrophic_timer[si] += 1;
            if (soa_.gonotrophic_timer[si] >= HOST_SEEKING_STARVATION_DAYS()) {
                swap_with_last(soa_, i, soa_.n_alive);
                --soa_.n_alive;
                --i;  // reprocess the element swapped into position i
                continue;
            }
        }

        // One pool search per day: the walk, the choice of a wet pool and the
        // deposit of the lot (TP section 4).
        if (g_state == GonotrophicState::OVIPOSITION_SEEKING) {
            n_ovipositions += pool_search_(si, aoi);
            continue;
        }
    }

    // 3c. Paso 5: perception cascade (replaces the per-cell host search).
    if (cascade_enabled()) {
        cascade_feeding_pass(aoi, day_idx, n_feeding_attempts, n_successful_feeds);
    }

    // 4. Adult dispersal (windborne migration only when the cascade moves the
    //    adults: the Gaussian kernel is retired, plan §4)
    adult_dispersal(aoi);

    // 4b. Paso 8: the swarm window of the night (before mortality: tonight's
    //     males and females are the ones alive after the day's flight).
    male_swarm_flight_pass(aoi, day_idx);
    swarm_night_pass(day_idx);
    last_day_stats_.n_males_assigned = n_assigned_today;

    // 5. Adult mortality
    adult_mortality();
    const int64_t post_mort_n_alive = soa_.n_alive;

    // Compute stats
    const int64_t post_n_adults = count_stage(soa_, 1);
    const int64_t n_deaths      = n_alive_after_emergence - post_mort_n_alive;

    // Step 8 (TP section 8): the lots of today get their competition survival.
    pools_->bank().resolve_arrivals(pools_->world(), pools_->params());
    const auto stage_total = [&](AquaticStage stage) -> int64_t {
        return static_cast<int64_t>(pools_->bank().total_by_stage(stage));
    };

    last_day_stats_.day          = day_idx;
    last_day_stats_.n_alive      = post_mort_n_alive;
    last_day_stats_.n_adults     = post_n_adults;
    last_day_stats_.n_larvae     = stage_total(AquaticStage::LARVA);
    last_day_stats_.n_births     = n_emerged;  // emergence is the only "birth"
    last_day_stats_.n_deaths     = n_deaths;
    last_day_stats_.n_maturation = 0;
    last_day_stats_.n_eggs       = stage_total(AquaticStage::EGG);
    last_day_stats_.n_pupae      = stage_total(AquaticStage::PUPA);
    last_day_stats_.n_emerged    = n_emerged;
    last_day_stats_.eip_frac = (post_mort_n_alive > 0)
        ? static_cast<float>(post_n_adults) / static_cast<float>(post_mort_n_alive)
        : 0.0f;
    // G4: gonotrophic stats
    last_day_stats_.n_feeding_attempts = n_feeding_attempts;
    last_day_stats_.n_successful_feeds = n_successful_feeds;
    last_day_stats_.n_ovipositions     = n_ovipositions;

    if (debug_population_ && want_log) {
        std::fprintf(stderr,
            "abm_debug: day=%lld n_alive=%lld n_adults=%lld "
            "n_eggs=%lld n_pupae=%lld n_emerged=%lld "
            "n_feed_att=%lld n_feed_ok=%lld n_ovi=%lld n_deaths=%lld\n",
            static_cast<long long>(day_idx),
            static_cast<long long>(post_mort_n_alive),
            static_cast<long long>(post_n_adults),
            static_cast<long long>(last_day_stats_.n_eggs),
            static_cast<long long>(last_day_stats_.n_pupae),
            static_cast<long long>(n_emerged),
            static_cast<long long>(n_feeding_attempts),
            static_cast<long long>(n_successful_feeds),
            static_cast<long long>(n_ovipositions),
            static_cast<long long>(n_deaths));
    }

    if (transmission_debug_enabled()) {
        std::fprintf(stderr,
            "abm_tx_debug: day=%lld feeds=%lld human_feeds=%lld "
            "human_eval=%lld human_prev_pos=%lld human_infected=%lld "
            "p_sum=%.6f p_max=%.6f grid_null=%lld params_null=%lld "
            "params_disabled=%lld n_alive=%lld\n",
            static_cast<long long>(day_idx),
            static_cast<long long>(g_tdbg.feeds),
            static_cast<long long>(g_tdbg.human_feeds),
            static_cast<long long>(g_tdbg.human_evaluated),
            static_cast<long long>(g_tdbg.human_prev_pos),
            static_cast<long long>(g_tdbg.human_infected),
            g_tdbg.p_sum, g_tdbg.p_max,
            static_cast<long long>(g_tdbg.grid_null),
            static_cast<long long>(g_tdbg.params_null),
            static_cast<long long>(g_tdbg.params_disabled),
            static_cast<long long>(last_day_stats_.n_alive));
        g_tdbg = TransmissionDebugStats{};
    }
}

// ---------------------------------------------------------------------------
// Shared helpers and the pool route (plan charcas-individuales, TP sections 4, 8)
// ---------------------------------------------------------------------------

int32_t draw_egg_batch(Prng& rng, const GonotrophicParams& p, float temp_c) {
    // Egg batch size is a stochastic binomial draw (per female, per
    // oviposition), clamped to the species' feasible range. The per-trial
    // probability is scaled by the EFD thermal modifier (birth_rate.hpp, in
    // [0,1]) of the water temperature; temperature extremes zero the batch.
    // NaN temp -> no modifier.
    double p_batch = static_cast<double>(p.egg_batch_mean) /
                     static_cast<double>(p.egg_batch_n);
    if (!std::isnan(static_cast<double>(temp_c))) {
        p_batch *= birth_rate_modifier(static_cast<double>(temp_c));
    }
    int32_t eggs = rng.binomial(p.egg_batch_n, p_batch);
    // The floor applies to a positive draw only: a zero draw is a laid-nothing
    // batch and must stay zero (poblacion-y-charcas §7).
    if (eggs > 0) {
        if (eggs < p.egg_batch_min) eggs = p.egg_batch_min;
        if (eggs > p.egg_batch_max) eggs = p.egg_batch_max;
    }
    return eggs;
}

int32_t MosquitoSubmodel::draw_egg_batch_(float temp_c) {
    return draw_egg_batch(rng_, gonotrophic_params_, temp_c);
}

void MosquitoSubmodel::push_adult_(int64_t uid, int32_t row, int32_t col, uint8_t sex,
                                   float lon, float lat, float pos_x, float pos_y,
                                   uint32_t pool_id) {
    soa_.uid.push_back(uid);
    soa_.row.push_back(row);
    soa_.col.push_back(col);
    soa_.stage.push_back(1);  // adult
    soa_.sex.push_back(sex);
    soa_.lon.push_back(lon);
    soa_.lat.push_back(lat);
    soa_.parasite_eip_progress.push_back(0.0f);
    soa_.stage_age.push_back(0);
    soa_.born_day.push_back(emerge_day_stamp_);
    soa_.gonotrophic_state.push_back(static_cast<uint8_t>(GonotrophicState::TENERAL));
    soa_.gonotrophic_timer.push_back(0);
    soa_.gonotrophic_cycles.push_back(0);
    soa_.feeding_success.push_back(0);
    soa_.vector_state.push_back(static_cast<uint8_t>(VectorTransmissionState::SUSCEPTIBLE));
    soa_.pos_x.push_back(pos_x);
    soa_.pos_y.push_back(pos_y);
    soa_.cascade_stage.push_back(0);
    push_pool_fields(soa_, pool_id);
    push_mating_fields(soa_, sex == 0 ? kSwarmSitePending : kNoSwarmSite, false);
}

int64_t MosquitoSubmodel::api_add_adult(const AOI& aoi, uint8_t sex, double x, double y) {
    const int64_t uid = soa_.next_uid++;
    push_adult_(uid, 0, 0, sex, 0.0f, 0.0f, 0.0f, 0.0f, kNoPool);
    const size_t si = soa_.uid.size() - 1;
    set_position_(si, aoi, x, y);
    soa_.n_alive = static_cast<int64_t>(soa_.uid.size());
    return uid;
}

void MosquitoSubmodel::api_remove_at(int64_t index) {
    const int64_t n = static_cast<int64_t>(soa_.uid.size());
    swap_with_last(soa_, index, n);
    trim_soa(soa_, static_cast<size_t>(n - 1));
    soa_.n_alive = static_cast<int64_t>(soa_.uid.size());
}

void MosquitoSubmodel::api_set_position(int64_t index, const AOI& aoi, double x, double y) {
    set_position_(static_cast<size_t>(index), aoi, x, y);
}

void MosquitoSubmodel::api_set_swarm_sites(std::vector<SwarmSite> sites, std::vector<int64_t> capacities,
                                           std::vector<int64_t> draws) {
    swarm_field_ = std::make_shared<const SwarmSiteField>(std::move(sites));
    swarm_capacity_ = std::move(capacities);
    swarm_capacity_draw_ = std::move(draws);
}

void MosquitoSubmodel::set_swarm_capacities(std::vector<int64_t> k) {
    swarm_capacity_draw_.assign(k.size(), -1);   // explicit: the size law does not reach them
    swarm_capacity_ = std::move(k);
}

void MosquitoSubmodel::redraw_swarm_capacities(const SwarmSizeLaw& law) {
    const bool same = law.mean == swarm_law_.mean && law.sd == swarm_law_.sd &&
                      law.max_observed == swarm_law_.max_observed;
    if (same) return;                              // nothing changed: K(s) stays as it is, bit for bit
    swarm_law_ = law;
    if (swarm_draw_n_ <= 0 || swarm_capacity_.size() != swarm_capacity_draw_.size()) return;
    const std::vector<int64_t> fresh = draw_swarm_capacities(static_cast<size_t>(swarm_draw_n_),
                                                             swarm_seed_ ^ 0x6B6D6178ULL, law);   // 'kmax'
    for (size_t k = 0; k < swarm_capacity_.size(); ++k) {
        const int64_t d = swarm_capacity_draw_[k];
        if (d >= 0 && static_cast<size_t>(d) < fresh.size()) swarm_capacity_[k] = fresh[static_cast<size_t>(d)];
    }
}

void MosquitoSubmodel::api_regenerate_swarm_field(std::shared_ptr<const SwarmSiteField> field, const SwarmSizeLaw& law) {
    swarm_field_ = std::move(field);
    swarm_law_ = law;
    const size_t n = swarm_field_->size();
    swarm_draw_n_ = static_cast<int64_t>(n);
    swarm_capacity_ = n == 0 ? std::vector<int64_t>{}
                             : draw_swarm_capacities(n, swarm_seed_ ^ 0x6B6D6178ULL, law);   // 'kmax'
    swarm_capacity_draw_.resize(n);
    for (size_t k = 0; k < n; ++k) swarm_capacity_draw_[k] = static_cast<int64_t>(k);
    // A male in a site of the old field is loose; a male pending his assignment stays pending.
    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] == 1 && soa_.sex[si] == 0 && soa_.swarm_site_id[si] >= 0) soa_.swarm_site_id[si] = kNoSwarmSite;
    }
}

int64_t MosquitoSubmodel::api_index_of(int64_t uid) const {
    for (size_t i = 0; i < soa_.uid.size(); ++i)
        if (soa_.uid[i] == uid && soa_.stage[i] == 1) return static_cast<int64_t>(i);
    return -1;
}

void MosquitoSubmodel::set_position_(size_t si, const AOI& aoi, double x, double y) {
    const double wm = pools_->width_m();
    const double hm = pools_->height_m();
    // Float positions strictly inside [0, size).
    const float fx = std::min(static_cast<float>(std::clamp(x, 0.0, wm)),
                              std::nextafter(static_cast<float>(wm), 0.0f));
    const float fy = std::min(static_cast<float>(std::clamp(y, 0.0, hm)),
                              std::nextafter(static_cast<float>(hm), 0.0f));
    soa_.pos_x[si] = fx;
    soa_.pos_y[si] = fy;
    xy_to_cell(aoi, fx, fy, soa_.row[si], soa_.col[si]);
    const LonLat ll = xy_to_lonlat(aoi, fx, fy);
    soa_.lon[si] = static_cast<float>(ll.lon);
    soa_.lat[si] = static_cast<float>(ll.lat);
}

int64_t MosquitoSubmodel::emerge_from_pools_(const AOI& aoi) {
    int64_t n_emerged = 0;
    for (const Emergence& ev : pools_->bank().collect_emergence()) {
        const Pool& pool = pools_->world().pool(ev.pool_id);
        for (uint32_t k = 0; k < ev.n; ++k) {
            const uint8_t sex = (rng_.uniform_double() < species_params_.male_ratio) ? 0 : 1;
            push_adult_(soa_.next_uid++, 0, 0, sex, 0.0f, 0.0f, 0.0f, 0.0f, ev.pool_id);
            const size_t si = soa_.uid.size() - 1;
            set_position_(si, aoi, pool.x, pool.y);
        }
        n_emerged += ev.n;
    }
    return n_emerged;
}

int64_t MosquitoSubmodel::pool_search_(size_t si, const AOI& aoi) {
    FemaleWalk walk;
    walk.x = soa_.pos_x[si];
    walk.y = soa_.pos_y[si];
    walk.heading = soa_.walk_heading[si];
    walk.has_heading = soa_.has_heading[si] != 0;
    GravidSearchState search;
    search.days_searched = soa_.days_searched[si];
    const int day = pools_->day();
    GravidSearchOutcome out = gravid_search_day(
        pools_->search_params(), pools_->world(), search, walk, day, 0.0f, rng_,
        pools_->width_m(), pools_->height_m());
    soa_.days_searched[si] = search.days_searched;
    soa_.walk_heading[si] = static_cast<float>(walk.heading);
    soa_.has_heading[si] = walk.has_heading ? 1 : 0;
    set_position_(si, aoi, walk.x, walk.y);

    int64_t laid = 0;
    if (out.kind == GravidSearchOutcome::Kind::Oviposited) {
        const Pool& pool = pools_->world().pool(out.target_pool_id);
        const int32_t eggs = draw_egg_batch_(pools_->forcing().temp_c[pool.cell]);
        soa_.target_pool_id[si] = out.target_pool_id;
        // A zero batch (temperature outside the EFD range) adds no lot: an empty
        // lot would still reach resolve_arrivals(), which resets that pool's p and n.
        if (eggs > 0) {
            out.lot.count = static_cast<float>(eggs);
            pools_->context().bank->add_lot(out.lot);
            pools_->record_oviposition(soa_.uid[si], day);
        }
        laid = eggs;
    }
    if (out.kind != GravidSearchOutcome::Kind::Explored) {
        // Batch laid or abandoned: back to host seeking.
        soa_.gonotrophic_state[si] = static_cast<uint8_t>(GonotrophicState::HOST_SEEKING);
        soa_.gonotrophic_timer[si] = 0;
    }
    return laid;
}

// ---------------------------------------------------------------------------
// Adult dispersal (Op 4) + M7.6 windborne migration
// ---------------------------------------------------------------------------

void MosquitoSubmodel::adult_dispersal(const AOI& aoi) {
    const bool wind_active = wind_field_ &&
        WindField::is_migration_season(current_month_) &&
        is_nighttime_hour(current_hour_);  // night-only flight

    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] != 1) continue;

        // --- M7.6: Windborne migration for GRAVID females ---
        if (wind_active && soa_.sex[si] == 1) {
            const auto gs = static_cast<GonotrophicState>(
                soa_.gonotrophic_state[si]);
            if (gs == GonotrophicState::GRAVID ||
                gs == GonotrophicState::OVIPOSITION_SEEKING) {
                if (rng_.uniform_double() <
                    static_cast<double>(WIND_MIGRATION_PROB())) {
                    const WindVector w = wind_field_->wind_at(
                        static_cast<double>(soa_.lon[si]),
                        static_cast<double>(soa_.lat[si]),
                        current_day_index_,
                        current_hour_);

                    const double ws =
                        std::sqrt(static_cast<double>(w.u * w.u + w.v * w.v));
                    const double flight_s =
                        static_cast<double>(WIND_FLIGHT_HOURS()) * 3600.0;
                    double dx_m = 0.0, dy_m = 0.0;
                    if (ws > 0.1) {
                        const double total_speed =
                            ws + static_cast<double>(WIND_FLIGHT_SPEED_MS());
                        const double dist_m = total_speed * flight_s;
                        dx_m = (static_cast<double>(w.u) / ws) * dist_m;
                        dy_m = (static_cast<double>(w.v) / ws) * dist_m;
                    }

                    if (rng_.uniform_double() <
                        static_cast<double>(WIND_SURVIVAL())) {
                        const double lat_rad =
                            static_cast<double>(soa_.lat[si]) *
                            (kPi / 180.0);
                        const double safe_cos = std::cos(lat_rad);
                        const double ccos =
                            (safe_cos > 1e-6) ? safe_cos : 1e-6;
                        const double dlon =
                            dx_m / (kMetresPerDegLat() * ccos);
                        const double dlat = dy_m / kMetresPerDegLat();

                        soa_.lon[si] = static_cast<float>(
                            static_cast<double>(soa_.lon[si]) + dlon);
                        soa_.lat[si] = static_cast<float>(
                            static_cast<double>(soa_.lat[si]) + dlat);

                        // Reset to OVIPOSITION_SEEKING at destination
                        soa_.gonotrophic_state[si] = static_cast<uint8_t>(
                            GonotrophicState::OVIPOSITION_SEEKING);
                        soa_.gonotrophic_timer[si] = 0;
                        soa_.days_searched[si] = 0;
                    } else {
                        // Died during migration — remove
                        swap_with_last(soa_, i, soa_.n_alive);
                        --soa_.n_alive;
                        --i;  // reprocess the element swapped into position i
                        continue;
                    }
                }
            }
        }

        // The Gaussian local-dispersal kernel is retired (plan §4): the only
        // displacement of an adult is her flight (cascade) or this windborne
        // jump. Keep the metric position in step with lon/lat.
        if (wind_active && soa_.sex[si] == 1) {
            const XY xy = lonlat_to_xy(aoi, soa_.lon[si], soa_.lat[si]);
            soa_.pos_x[si] = static_cast<float>(xy.x);
            soa_.pos_y[si] = static_cast<float>(xy.y);
            int32_t r, c;
            xy_to_cell(aoi, xy.x, xy.y, r, c);
            soa_.row[si] = r;
            soa_.col[si] = c;
        }
    }
}

// ---------------------------------------------------------------------------
// Paso 5: perception cascade
// ---------------------------------------------------------------------------

bool MosquitoSubmodel::cascade_enabled() const {
    return cascade_set_ && human_grid_ != nullptr &&
           human_grid_->has_spatial_index();
}

void MosquitoSubmodel::init_positions(const AOI& aoi) {
    const size_t n = static_cast<size_t>(soa_.n_alive);
    if (soa_.pos_x.size() < soa_.uid.size()) {
        soa_.pos_x.resize(soa_.uid.size(), std::numeric_limits<float>::quiet_NaN());
        soa_.pos_y.resize(soa_.uid.size(), std::numeric_limits<float>::quiet_NaN());
    }
    if (soa_.cascade_stage.size() < soa_.uid.size()) {
        soa_.cascade_stage.resize(soa_.uid.size(), 0);
    }
    const double wm = static_cast<double>(aoi.cells_per_side()) * aoi.resolution_m;
    const double hm = static_cast<double>(cells_per_side_h(aoi)) * aoi.resolution_m;
    for (size_t i = 0; i < n; ++i) {
        if (std::isnan(soa_.pos_x[i]) || std::isnan(soa_.pos_y[i])) {
            const XY xy = lonlat_to_xy(aoi, soa_.lon[i], soa_.lat[i]);
            soa_.pos_x[i] = static_cast<float>(std::clamp(xy.x, 0.0, std::nextafter(wm, 0.0)));
            soa_.pos_y[i] = static_cast<float>(std::clamp(xy.y, 0.0, std::nextafter(hm, 0.0)));
            // row/col are derived from the metric position
            xy_to_cell(aoi, soa_.pos_x[i], soa_.pos_y[i], soa_.row[i], soa_.col[i]);
        }
    }
}

void MosquitoSubmodel::validate_heuristic() const {
    if (heuristic_mode_ == HeuristicMode::APPROX && round_model_ == nullptr) {
        throw std::runtime_error(
            "host_seeking.heuristic_mode = 'approx' needs the trained model q of the "
            "calibration package (plan individualization-calibracion-picaduras, stage C2), "
            "and none is registered: pass --round-model <file> or --round-model-dir <dir> "
            "(a <dir>/<species>.json written by mal_core.abm.calibration.q_package), or use "
            "heuristic_mode = 'oracle' (the full cascade decides the human round).");
    }
}

// PLAN-DEVIATION: the plan's pseudo-code (section 3) writes one "U" for the phase 1
// test (U < q) and for the phase 2 test (U < P_animal * m). Reusing one number would
// make the two decisions dependent, so each decision has its own stream.
//
// Random streams of one female-day, next to the flight phases 0..3 of the cascade
// (stream_of(si, phase)). Every one is a function of (uid, day, stream) only, so
// the result does not depend on the number of threads, and `approx` and `oracle`
// draw the SAME numbers for the same female-day (common random numbers, decision
// 20): any difference between the modes comes from the heuristic, not from noise.
namespace {
constexpr int kStreamRound = 8;    // phase 1 draw, U < q (approx)
constexpr int kStreamSplit = 9;    // phase 2 draw, U < P_animal * m
constexpr int kStreamForage = 10;  // D-F draw, U < 1 - exp(-lambda)
constexpr int kStreamJump = 11;    // jump to the animal: U1, U2
}  // namespace

void MosquitoSubmodel::cascade_feeding_pass(
    const AOI& aoi, int64_t day_idx,
    int64_t& n_attempts, int64_t& n_feeds)
{
    // Two-phase mechanism of the non-human bites (plan individualization-calibracion-
    // picaduras, section 3). The day no longer starts with a human / non-human
    // draw: the old "animal day" (pref_human draw, no flight, livestock of the
    // cell) is gone. Phase 1 decides whether there is a human round; phase 2 splits
    // a human round between a person and an animal; a female without a human round
    // looks for an animal in her cell (D-F).
    validate_heuristic();
    const HumanCompartmentGrid& hg = *human_grid_;
    const double width_m  = static_cast<double>(aoi.cells_per_side()) * aoi.resolution_m;
    const double height_m = static_cast<double>(cells_per_side_h(aoi)) * aoi.resolution_m;
    const int32_t W = hg.w();
    const int32_t hour0 = 6;   // the day starts at 06:00 (plan §12.2)

    const auto& hsc = load_config().host_seeking;
    const double search_radius_m = hsc.animal_search_radius_m;   // R_a (D-F, S2)
    const double jump_radius_m   = hsc.animal_jump_radius_m;     // decision 4
    const double ratio_ref       = hsc.animal_ratio_reference;   // r-bar (D-E)
    const double cell_area_m2    = static_cast<double>(aoi.resolution_m) *
                                   static_cast<double>(aoi.resolution_m);
    const double p_animal        = static_cast<double>(species_params_.p_animal);
    const bool   oracle          = heuristic_mode_ == HeuristicMode::ORACLE;
    // Seam for individualization-paso-2d (phase 2): the index the heuristic
    // queries is the one of the phase in course, never the home one.
    const HumanCompartmentGrid* round_index = round_people_index();
    // Paso 2d (F2): with the daily mobility on, the day flies PHASE-MAJOR (all the
    // females in phase DAY, then all in EVENING, ...) so the people index can be
    // rebuilt once per phase. Off, the code below is the one-female-at-a-time loop.
    const bool mobile = hg.mobility().enabled();
    HumanCompartmentGrid* mgrid = human_grid_mut_;
    if (mobile && mgrid == nullptr) {
        throw std::runtime_error(
            "mobility is on but the submodel only has a read-only people grid "
            "(set_human_compartment_grid(HumanCompartmentGrid*) is needed to move the people)");
    }
    const RoundModel* qmodel = round_model_.get();
    const std::shared_ptr<const RoundModel> keep_alive = round_model_;

    // Paso 8c (plan §4.1): the male swarm is a second source of stimulus of the cascade for
    // the females that are not inseminated. The keys are the [EP] ones of `mating:`.
    swarm_presence_today_.clear();
    const MatingCfg& mating_cfg = load_config().mating;
    std::vector<int64_t> swarm_sizes;                   // M(s) by site index (only when beta != 0)
    SwarmStimulus swarm;
    swarm.field = swarm_field_.get();
    swarm.olfactory_radius_m = mating_cfg.swarm_olfactory_radius_m;
    swarm.visual_radius_m = mating_cfg.swarm_visual_radius_m;
    swarm.capture_radius_m = mating_cfg.swarm_capture_radius_m;
    swarm.weight = mating_cfg.swarm_attraction_weight;
    swarm.size_exponent = mating_cfg.swarm_attraction_size_exponent;
    swarm.reference_size = mating_cfg.male_swarm_reference_size;
    swarm.person_weight = static_cast<double>(species_params_.pref_human);
    swarm.window_phase = kEveningPhase;
    const bool swarm_on = swarm.usable();
    if (swarm_on && swarm.size_exponent != 0.0) {
        swarm_sizes.assign(swarm_field_->size(), 0);
        for (int64_t i = 0; i < soa_.n_alive; ++i) {
            const size_t si = static_cast<size_t>(i);
            if (soa_.stage[si] != 1 || soa_.sex[si] != 0 || soa_.swarm_site_id[si] < 0) continue;
            const int64_t k = swarm_field_->index_of(soa_.swarm_site_id[si]);
            if (k >= 0) ++swarm_sizes[static_cast<size_t>(k)];
        }
        swarm.sizes = &swarm_sizes;
    }
    SwarmStimulus swarm_only = swarm;                   // a female without a human round (approx)
    swarm_only.swarm_only = true;

    // Two passes over batches of host-seeking females (plan rendimiento-abm 1a).
    // A flight only reads the people and the wind and draws from streams of her
    // own (uid, day, phase), so pass 1 decides and flies them in parallel. Pass 2
    // applies the meals serially in SoA order: the ledger, the transmission draws
    // (shared rng_) and the events keep the order of a serial loop, and the result
    // does not depend on the number of threads.
    enum class Kind : uint8_t { NONE, PERSON, ANIMAL_JUMP, FORAGE_BITE };
    struct Flown {
        int64_t i = 0;                   // SoA index
        FlightState fs;
        PhaseOutcome out;
        int phase = -1;                  // phase in which she landed, -1 = did not
        int32_t swarm_site = -1;         // Paso 8c: site whose capture disc she reached, -1 = none
        Kind kind = Kind::NONE;
        bool human_round = false;        // phase 1 answer
        bool oracle_truth = false;       // the full cascade landed (oracle mode)
        float x0 = 0.0f, y0 = 0.0f;      // position at the start of the round
        float q = -1.0f;                 // q of the model, -1 = no model
        double jump_x = 0.0, jump_y = 0.0;
        int32_t bite_row = -1, bite_col = -1;   // cell of the animal bitten
        // Phase-major day (mobility on): the cascade was flown by the phase loop,
        // and q was evaluated at the start of the day, over the DAY index.
        bool pre_flown = false;
        bool q_ready = false;
        double q_pre = -1.0;
        RoundInputs inputs;              // reference log: raw inputs of q at the start of the round
        bool has_inputs = false;
        bool split = false;              // approx: the split to an animal was drawn (phase-major pre-pass and fly agree)
    };
    constexpr size_t kBatch = 100'000;
    std::vector<Flown> batch;
    batch.reserve(std::min(kBatch, static_cast<size_t>(soa_.n_alive)));

    auto stream_of = [&](size_t si, int phase) {
        uint64_t st = micro_seed_ ^ (static_cast<uint64_t>(soa_.uid[si]) * 0x9E3779B97F4A7C15ULL) ^
                      (static_cast<uint64_t>(day_idx) << 20) ^
                      (static_cast<uint64_t>(phase) + 1ULL);
        return Prng(splitmix64(st));
    };

    // Mid-point hour of each phase (the day starts at `hour0`), for the wind.
    std::array<double, PHASE_WEIGHT_COUNT> phase_mid_h{};
    {
        double clock_h = static_cast<double>(hour0);
        for (int p = 0; p < PHASE_WEIGHT_COUNT; ++p) {
            const double dur = cascade_.phase_duration_hours[static_cast<size_t>(p)];
            phase_mid_h[static_cast<size_t>(p)] = clock_h + dur / 2.0;
            clock_h += dur;
        }
    }

    // Wind at a metric position, at the mid-hour of phase `p` (0 = none without a field).
    auto wind_at_xy = [&](double x, double y, int p) -> WindSample {
        WindSample w;
        if (wind_field_) {
            const LonLat ll = xy_to_lonlat(aoi, x, y);
            const WindVector wv = wind_field_->wind_at(
                ll.lon, ll.lat, current_day_index_,
                static_cast<int>(std::fmod(phase_mid_h[static_cast<size_t>(p)], 24.0)));
            w.u = wv.u;
            w.v = wv.v;
        }
        return w;
    };

    // One phase of flight of the cascade from `f.fs`; true when she landed.
    // Paso 8c: the swarm is among her candidates only if she is not inseminated (§4.1);
    // `only_swarm` flies the swarm window alone (approx, no human round).
    auto cascade_step = [&](Flown& f, int p, bool only_swarm = false) -> bool {
        const size_t si = static_cast<size_t>(f.i);
        FlightState& fs = f.fs;
        if (cascade_.phase_flight_seconds(p) <= 0.0) return false;
        if (only_swarm && p != swarm.window_phase) return false;
        const SwarmStimulus* stimulus = (swarm_on && soa_.inseminated[si] == 0)
            ? (only_swarm ? &swarm_only : &swarm) : nullptr;
        const WindSample w = wind_at_xy(fs.x, fs.y, p);
        Prng rng = stream_of(si, p);
        const PhaseOutcome out = fly_phase(
            cascade_, hg, fs, p, w, width_m, height_m, rng, stimulus);
        if (out.swarm_site >= 0) f.swarm_site = out.swarm_site;   // present at the swarm
        if (out.landed) {
            f.out = out;
            f.phase = p;
            return true;                             // fed: no more flight today
        }
        return false;
    };

    // The cascade of the day: the four phases of flight from `f.fs` (already
    // done by the phase-major loop when `f.pre_flown`).
    auto fly_cascade = [&](Flown& f, bool only_swarm = false) {
        if (f.pre_flown) return;
        for (int p = 0; p < PHASE_WEIGHT_COUNT; ++p) {
            if (cascade_step(f, p, only_swarm)) break;
        }
    };

    // Animals of the cell and its people, from the host landscape. Without a
    // landscape there are no animals (L2, L8: wildlife_host_proxy is not counted).
    auto cell_hosts = [&](int32_t row, int32_t col, double& heads, double& people) {
        heads = 0.0;
        people = 0.0;
        if (host_landscape_ == nullptr) return;
        const HostCell hc = host_landscape_->at(row, col);
        heads = animal_heads(hc);
        people = static_cast<double>(hc.humans_present);
    };

    // The inputs of q at the start of the round: the people of the index in force (the
    // phase in course), the wind at the female in phase DAY and the animals of her cell.
    // `scan_radius_m` / `want_crowd` bound the scan (the model's own; the reference log
    // reads the whole vocabulary).
    auto inputs_at = [&](size_t si, double x, double y, double scan_radius_m, bool want_crowd,
                         RoundInputs& in) {
        double heads = 0.0, people = 0.0;
        cell_hosts(soa_.row[si], soa_.col[si], heads, people);
        compute_round_inputs(round_index, x, y, wind_at_xy(x, y, 0),
                             animal_density_per_m2(heads, cell_area_m2) * 1.0e6,
                             scan_radius_m, want_crowd, in);
    };

    // q of the model at the start of the round (-1 = no model).
    auto q_at = [&](size_t si, double x, double y) -> double {
        if (qmodel == nullptr) return -1.0;
        RoundContext ctx;
        ctx.x = x;
        ctx.y = y;
        ctx.species = species_params_.id;
        ctx.people = round_index;
        ctx.wind = wind_at_xy(x, y, 0);
        double heads = 0.0, people = 0.0;
        cell_hosts(soa_.row[si], soa_.col[si], heads, people);
        ctx.animals_per_km2 = animal_density_per_m2(heads, cell_area_m2) * 1.0e6;
        return std::clamp(qmodel->q(ctx), 0.0, 1.0);
    };

    // THE decision of phase 1 and phase 2 of one female-day, in one place: `fly` and the
    // phase-major pre-pass of the mobile day both call these two, so the pre-pass flies
    // exactly the females `fly` sends to a person (approx, plan section 6).
    //   round_draw  phase 1: is there a human round? (U < q)
    //   split_draw  phase 2: a human round goes to an animal? (U < P_c = min(1, P_animal m))
    auto round_draw = [&](size_t si, double q) -> bool {
        Prng rq = stream_of(si, kStreamRound);
        return rq.uniform_double() < q;
    };
    auto split_draw = [&](size_t si) -> bool {
        double heads = 0.0, people = 0.0;
        cell_hosts(soa_.row[si], soa_.col[si], heads, people);
        const double p_c = animal_split_probability(
            p_animal, animal_multiplier(heads, people, ratio_ref));
        Prng rs = stream_of(si, kStreamSplit);
        return rs.uniform_double() < p_c;
    };

    auto fly = [&](Flown& f) {
        const size_t si = static_cast<size_t>(f.i);
        FlightState& fs = f.fs;
        if (!f.pre_flown) {
            fs.x = soa_.pos_x[si];
            fs.y = soa_.pos_y[si];
        }
        FlightState start = fs;
        if (f.pre_flown) {                   // `fs` is where the day ended, not where it began
            start = FlightState{};
            start.x = soa_.pos_x[si];
            start.y = soa_.pos_y[si];
        }
        f.x0 = static_cast<float>(start.x);
        f.y0 = static_cast<float>(start.y);
        if (record_reference_ && !f.has_inputs) {   // the static day reads the home index, now
            inputs_at(si, start.x, start.y, kRoundMaxRadiusM, true, f.inputs);
            f.has_inputs = true;
        }

        // (with the mobility on, q was evaluated at the start of the day over the
        // DAY index: the index is not that of any phase by now)
        auto model_q = [&]() -> double {
            return f.q_ready ? f.q_pre : q_at(si, start.x, start.y);
        };
        // The meal on an animal: jump from where the day started (a flown cascade is discarded,
        // so both modes jump from the same point), eat, and the day ends. No position for the
        // animal itself (L2).
        auto do_jump = [&]() {
            Prng rj = stream_of(si, kStreamJump);
            const double u1 = rj.uniform_double();
            const double u2 = rj.uniform_double();
            const JumpOffset off = animal_jump_offset(u1, u2, jump_radius_m);
            fs = start;
            f.out = PhaseOutcome{};
            f.phase = -1;
            f.jump_x = std::clamp(start.x + off.dx, 0.0, std::nextafter(width_m, 0.0));
            f.jump_y = std::clamp(start.y + off.dy, 0.0, std::nextafter(height_m, 0.0));
            f.kind = Kind::ANIMAL_JUMP;
        };
        // D-F: no human meal. The female looks for an animal in her cell (where she is: the end of
        // her flight, or the start when she did not fly).
        auto do_forage = [&]() {
            int32_t r = 0, c = 0;
            xy_to_cell(aoi, fs.x, fs.y, r, c);
            double heads = 0.0, people = 0.0;
            cell_hosts(r, c, heads, people);
            const double rho = animal_density_per_m2(heads, cell_area_m2);
            // ASSUMPTION S1 (L1): finding an animal means biting it, with probability 1.
            const double p_find = animal_encounter_probability(rho, search_radius_m);
            Prng rf = stream_of(si, kStreamForage);
            if (rf.uniform_double() < p_find) {
                f.kind = Kind::FORAGE_BITE;
                f.bite_row = r;
                f.bite_col = c;
            }
        };

        if (oracle) {
            // The full cascade is the truth: the human round is "she landed"; the split of phase 2
            // is drawn only for the females that landed.
            fly_cascade(f);
            const bool human_round = f.phase >= 0;
            f.oracle_truth = human_round;
            f.q = static_cast<float>(model_q());     // reference pair (q, truth), if a model exists
            f.human_round = human_round;
            if (human_round) {
                if (split_draw(si)) { do_jump(); return; }
                f.kind = Kind::PERSON;
                return;
            }
            do_forage();
            return;
        }

        // approx (option 4 of the author, stage C2): the SPLIT is drawn FIRST, for everyone.
        //   split to an animal: q only decides whether that round exists (U < q). If it does, the
        //     meal is the animal jump and NO cascade is flown; if not, there is no human round: D-F.
        //   not split: the full cascade flies (phase-major with the mobility on, swarm included) and
        //     the landing decides, q is not used. Landing on a person = a meal; not landing = D-F.
        // Expected: humans (1 - P_c) P(land), animals P_c q ~ P_c P(land), as in the oracle. Common
        // random numbers: the split stream is the oracle's (so the same females split) and the
        // cascade streams are the oracle's (so a non-split female lands exactly where the oracle's
        // does); the draw U < q of a split female has its own stream (kStreamRound), which the oracle
        // does not read, so for her the two modes agree in distribution, not draw by draw.
        f.split = split_draw(si);
        if (f.split) {
            const double q = model_q();
            f.q = static_cast<float>(q);
            if (round_draw(si, q)) {
                f.human_round = true;
                do_jump();
                return;
            }
            // No round: she does not fly the cascade, but a candidate of the swarm still flies the
            // swarm window towards it alone (the people are not among her stimuli there).
            if (swarm_on && soa_.inseminated[si] == 0) fly_cascade(f, true);
            do_forage();
            return;
        }
        fly_cascade(f);                       // no-op when the phase-major pre-pass already flew her
        f.human_round = f.phase >= 0;
        if (f.human_round) { f.kind = Kind::PERSON; return; }
        do_forage();
    };

    // A meal on an animal (HostType::OTHER): the same meal as on a person (same
    // state change; the volume rule comes with the blood accumulation, decision 7).
    auto feed_animal = [&](size_t si, int32_t row, int32_t col, double x, double y) {
        bite_ledger_.record_attempt(row, col, HostType::OTHER);
        soa_.gonotrophic_state[si] = static_cast<uint8_t>(
            state_after_blood_meal(soa_.inseminated[si] != 0, gonotrophic_params_));
        soa_.gonotrophic_timer[si] = 0;
        soa_.feeding_success[si] = 1;
        ++n_feeds;
        record_female_feed(si, soa_, HostType::OTHER, row, col,
                           bite_ledger_, human_grid_, transmission_params_, rng_);
        BiteEvent ev;
        ev.day = static_cast<int32_t>(day_idx);
        ev.phase = 0;
        ev.mosquito_uid = soa_.uid[si];
        ev.host = HostType::OTHER;
        ev.row = row;
        ev.col = col;
        ev.x = static_cast<float>(x);
        ev.y = static_cast<float>(y);
        bite_ledger_.record_event(ev);
    };

    auto apply = [&](const Flown& f) {
        const int64_t i = f.i;
        const size_t si = static_cast<size_t>(i);
        ++n_attempts;
        ++round_stats_.female_days;
        if (f.human_round) ++round_stats_.human_rounds; else ++round_stats_.no_human_rounds;
        if (f.oracle_truth) ++round_stats_.oracle_human_rounds;
        if (record_reference_) {
            RoundRecord rec;
            rec.uid = soa_.uid[si];
            rec.day = static_cast<int32_t>(day_idx);
            rec.x = f.x0;
            rec.y = f.y0;
            rec.truth = f.oracle_truth ? 1 : 0;
            rec.q = f.q;
            rec.inputs = f.inputs;
            reference_.push_back(rec);
        }

        if (f.swarm_site >= 0) swarm_presence_today_.emplace_back(soa_.uid[si], f.swarm_site);

        FlightState fs = f.fs;
        if (f.kind == Kind::ANIMAL_JUMP) {
            ++round_stats_.split_animal;
            round_stats_.jump_distance_sum_m += std::hypot(f.jump_x - f.x0, f.jump_y - f.y0);
            fs.x = f.jump_x;
            fs.y = f.jump_y;
            int32_t r = 0, c = 0;
            xy_to_cell(aoi, fs.x, fs.y, r, c);
            feed_animal(si, r, c, fs.x, fs.y);
        } else if (f.kind == Kind::FORAGE_BITE) {
            ++round_stats_.df_encounters;
            feed_animal(si, f.bite_row, f.bite_col, fs.x, fs.y);
        } else if (f.kind == Kind::NONE) {
            ++round_stats_.df_misses;
        } else {                                      // Kind::PERSON
            ++round_stats_.split_person;
        }

        if (f.kind == Kind::PERSON && f.phase >= 0) {
            // Landed on a person: the meal is on THAT person.
            ++round_stats_.human_meals;
            const size_t pi = static_cast<size_t>(f.out.person);
            const int32_t cell = hg.people().cell_id[pi];
            const int32_t prow = cell / W, pcol = cell % W;
            const bool was_inf = soa_.vector_state[si] ==
                static_cast<uint8_t>(VectorTransmissionState::INFECTIOUS);
            const bool was_sus = soa_.vector_state[si] ==
                static_cast<uint8_t>(VectorTransmissionState::SUSCEPTIBLE);
            bite_ledger_.record_attempt(prow, pcol, HostType::HUMAN);
            soa_.gonotrophic_state[si] = static_cast<uint8_t>(
                state_after_blood_meal(soa_.inseminated[si] != 0, gonotrophic_params_));
            soa_.gonotrophic_timer[si] = 0;
            soa_.feeding_success[si] = 1;
            ++n_feeds;
            record_female_feed(si, soa_, HostType::HUMAN, prow, pcol,
                               bite_ledger_, human_grid_, transmission_params_, rng_,
                               f.out.person);
            BiteEvent ev;
            ev.day = static_cast<int32_t>(day_idx);
            ev.phase = static_cast<uint8_t>(f.phase);
            ev.mosquito_uid = soa_.uid[si];
            ev.person_index = f.out.person;
            ev.human_id = hg.people().human_id[pi];
            ev.host = HostType::HUMAN;
            ev.row = prow;
            ev.col = pcol;
            if (mobile) {
                // `cur_x/cur_y` is home by now (set_phase(HOME)): the person was where
                // the phase of the landing put her (§4.1).
                const auto pos = hg.position(pi, f.phase, day_idx);
                ev.x = pos.first;
                ev.y = pos.second;
            } else {
                ev.x = hg.people().cur_x[pi];
                ev.y = hg.people().cur_y[pi];
            }
            ev.infectious_vector = was_inf;
            ev.vector_infected = was_sus && soa_.vector_state[si] ==
                static_cast<uint8_t>(VectorTransmissionState::EXPOSED);
            bite_ledger_.record_event(ev);
        }

        // Write the flight back: metric position -> derived cell and lon/lat.
        soa_.pos_x[si] = static_cast<float>(fs.x);
        soa_.pos_y[si] = static_cast<float>(fs.y);
        soa_.cascade_stage[si] = static_cast<uint8_t>(fs.stage);
        int32_t r, c;
        xy_to_cell(aoi, fs.x, fs.y, r, c);
        soa_.row[si] = r;
        soa_.col[si] = c;
        const LonLat ll = xy_to_lonlat(aoi, fs.x, fs.y);
        soa_.lon[si] = static_cast<float>(ll.lon);
        soa_.lat[si] = static_cast<float>(ll.lat);
    };

    // A female that is not inseminated and is not looking for a host (a teneral, one digesting a
    // meal, one maturing eggs) still goes to the swarm: nothing in the biology ties the mating to
    // the host-seeking state (Charlwood et al. 2003: the females that fed first as virgins mate the
    // next night; Stone et al. 2011: blood-fed females are inseminated MORE than unfed ones).
    // She flies the swarm window alone (the people are not among her stimuli, she does not feed,
    // her state does not change, she is not counted in the round statistics), with the same
    // cascade, radii and streams as a host-seeking female. A female looking for an oviposition
    // site is not a candidate: she has her own walk. PLAN-DEVIATION: the plan (§4.1) gives the swarm
    // to "the females that are not inseminated" without naming a state; the engine's filter on
    // HOST_SEEKING had made it the only state that could mate.
    auto swarm_only_pass = [&]() {
        if (!swarm_on) return;
        std::vector<Flown> sb;
        for (int64_t k = 0; k < soa_.n_alive; ++k) {
            const size_t si = static_cast<size_t>(k);
            if (soa_.stage[si] != 1 || soa_.sex[si] != 1 || soa_.inseminated[si] != 0) continue;
            if (std::isnan(soa_.pos_x[si]) || std::isnan(soa_.pos_y[si])) continue;
            switch (static_cast<GonotrophicState>(soa_.gonotrophic_state[si])) {
                case GonotrophicState::TENERAL:
                case GonotrophicState::MATE_SEEKING:
                case GonotrophicState::BLOOD_FED:
                case GonotrophicState::RESTING:
                case GonotrophicState::EGG_MATURING:
                case GonotrophicState::GRAVID:
                    break;
                default:
                    continue;
            }
            sb.emplace_back();
            sb.back().i = k;
        }
        const int64_t n = static_cast<int64_t>(sb.size());
// MSVC rejects a member in a num_threads clause: the count is copied to a local first.
        // MSVC rejects a member in a num_threads clause: the count is copied to a local first.
        const int flight_omp_threads_1 = flight_threads_;
#pragma omp parallel for schedule(dynamic, 64) num_threads(flight_omp_threads_1) if (flight_omp_threads_1 > 1)
        for (int64_t k = 0; k < n; ++k) {
            Flown& f = sb[static_cast<size_t>(k)];
            const size_t si = static_cast<size_t>(f.i);
            f.fs.x = soa_.pos_x[si];
            f.fs.y = soa_.pos_y[si];
            cascade_step(f, swarm.window_phase, true);
        }
        for (const Flown& f : sb) {
            const size_t si = static_cast<size_t>(f.i);
            if (f.swarm_site >= 0) swarm_presence_today_.emplace_back(soa_.uid[si], f.swarm_site);
            soa_.pos_x[si] = static_cast<float>(f.fs.x);
            soa_.pos_y[si] = static_cast<float>(f.fs.y);
            soa_.cascade_stage[si] = static_cast<uint8_t>(f.fs.stage);
            int32_t r, c;
            xy_to_cell(aoi, f.fs.x, f.fs.y, r, c);
            soa_.row[si] = r;
            soa_.col[si] = c;
            const LonLat ll = xy_to_lonlat(aoi, f.fs.x, f.fs.y);
            soa_.lon[si] = static_cast<float>(ll.lon);
            soa_.lat[si] = static_cast<float>(ll.lat);
        }
    };
    swarm_only_pass();

    if (mobile) {
        // Phase-major day (plan individualization-paso-2d, §4.1, D-8 A, R-11): the
        // state of every flight is kept between phases, so the day is NOT split in
        // batches of kBatch (that would repeat the four index rebuilds per batch).
        mgrid->fill_indoor_mask(day_idx, flight_threads_);
        for (int64_t k = 0; k < soa_.n_alive; ++k) {
            const size_t si = static_cast<size_t>(k);
            if (soa_.stage[si] != 1 || soa_.sex[si] != 1) continue;
            if (static_cast<GonotrophicState>(soa_.gonotrophic_state[si]) !=
                GonotrophicState::HOST_SEEKING) continue;
            batch.emplace_back();
            batch.back().i = k;
        }
        const int64_t n = static_cast<int64_t>(batch.size());
        // The start of the day: the people are where phase DAY puts them; q is
        // read over that index, and who will fly is decided.
        mgrid->set_phase(0, day_idx, flight_threads_);
// MSVC rejects a member in a num_threads clause: the count is copied to a local first.
        const int flight_omp_threads_2 = flight_threads_;
#pragma omp parallel for schedule(dynamic, 64) num_threads(flight_omp_threads_2) if (flight_omp_threads_2 > 1)
        for (int64_t k = 0; k < n; ++k) {
            Flown& f = batch[static_cast<size_t>(k)];
            const size_t si = static_cast<size_t>(f.i);
            f.fs.x = soa_.pos_x[si];
            f.fs.y = soa_.pos_y[si];
            if (record_reference_) {
                inputs_at(si, f.fs.x, f.fs.y, kRoundMaxRadiusM, true, f.inputs);
                f.has_inputs = true;
            }
            if (oracle) {
                f.q_pre = q_at(si, f.fs.x, f.fs.y);
                f.q_ready = true;
                f.pre_flown = true;          // the full cascade is the truth for everyone
                continue;
            }
            // approx: the cascade is flown for the females NOT split to an animal: the SAME decision
            // `fly` takes (split_draw, same stream). q is read only for the females that split.
            f.split = split_draw(si);
            f.pre_flown = !f.split;
            if (f.split) {
                f.q_pre = q_at(si, f.fs.x, f.fs.y);
                f.q_ready = true;
            }
        }
        for (int p = 0; p < PHASE_WEIGHT_COUNT; ++p) {
            if (cascade_.phase_flight_seconds(p) <= 0.0) continue;
            mgrid->set_phase(p, day_idx, flight_threads_);   // the flights below only read
// MSVC rejects a member in a num_threads clause: the count is copied to a local first.
        const int flight_omp_threads_3 = flight_threads_;
#pragma omp parallel for schedule(dynamic, 64) num_threads(flight_omp_threads_3) if (flight_omp_threads_3 > 1)
            for (int64_t k = 0; k < n; ++k) {
                Flown& f = batch[static_cast<size_t>(k)];
                if (f.pre_flown && f.phase < 0) cascade_step(f, p);
            }
        }
        mgrid->set_phase(HumanCompartmentGrid::kPhaseHome, day_idx);
// MSVC rejects a member in a num_threads clause: the count is copied to a local first.
        const int flight_omp_threads_4 = flight_threads_;
#pragma omp parallel for schedule(dynamic, 64) num_threads(flight_omp_threads_4) if (flight_omp_threads_4 > 1)
        for (int64_t k = 0; k < n; ++k) fly(batch[static_cast<size_t>(k)]);
        // approx: the pre-pass flew exactly the females `fly` sends to a person (both take the
        // decision from round_draw / split_draw). A disagreement is a bug, never a result.
        if (!oracle) {
            for (const Flown& f : batch) {
                if (f.pre_flown == f.split) {
                    throw std::logic_error(
                        "phase-major pre-flight disagrees with the round decision (uid " +
                        std::to_string(soa_.uid[static_cast<size_t>(f.i)]) + ")");
                }
            }
        }
        for (const Flown& f : batch) apply(f);
        return;
    }

    int64_t next = 0;
    while (next < soa_.n_alive) {
        batch.clear();
        for (; next < soa_.n_alive && batch.size() < kBatch; ++next) {
            const size_t si = static_cast<size_t>(next);
            if (soa_.stage[si] != 1 || soa_.sex[si] != 1) continue;
            if (static_cast<GonotrophicState>(soa_.gonotrophic_state[si]) !=
                GonotrophicState::HOST_SEEKING) continue;
            batch.emplace_back();
            batch.back().i = next;
        }
        const int64_t n = static_cast<int64_t>(batch.size());
// MSVC rejects a member in a num_threads clause: the count is copied to a local first.
        const int flight_omp_threads_5 = flight_threads_;
#pragma omp parallel for schedule(dynamic, 64) num_threads(flight_omp_threads_5) if (flight_omp_threads_5 > 1)
        for (int64_t k = 0; k < n; ++k) fly(batch[static_cast<size_t>(k)]);
        for (const Flown& f : batch) apply(f);
    }
}

// ---------------------------------------------------------------------------
// Paso 8: male layer (plan §8) — site assignment at birth and the swarm night
// ---------------------------------------------------------------------------

// Male layer (decision of the swarm design). A male is LOOSE until he enters a swarm: he
// does not reproduce while loose, and he searches for a swarm with room by the same flight
// as a female (cascade, swarm-only, window phase; male_swarm_flight_pass). He enters a swarm
// only if its occupancy is below its capacity K(s); from then on he is one count in M(s),
// and he dies with the daily survival of the males like every adult. Males seeded by a
// scenario keep their explicit site.
void MosquitoSubmodel::set_swarm_field(std::shared_ptr<const SwarmSiteField> field, uint64_t seed) {
    swarm_field_ = std::move(field);
    swarm_seed_ = seed;
    const MatingCfg& mc = load_config().mating;
    const SwarmSizeLaw law{mc.swarm_size_peak_mean, mc.swarm_size_peak_sd, mc.swarm_size_peak_max_observed};
    // The capacities come from their own stream of the field's seed (the sites are the same
    // for every seed of the field; only K(s) depends on the substream).
    swarm_law_ = law;
    swarm_draw_n_ = static_cast<int64_t>(swarm_field_->size());
    swarm_capacity_ = swarm_field_->empty()
        ? std::vector<int64_t>{}
        : draw_swarm_capacities(swarm_field_->size(), seed ^ 0x6B6D6178ULL, law);   // 'kmax'
    swarm_capacity_draw_.assign(swarm_capacity_.size(), 0);
    for (size_t k = 0; k < swarm_capacity_draw_.size(); ++k) swarm_capacity_draw_[k] = static_cast<int64_t>(k);
}

void MosquitoSubmodel::assign_pending_males(const AOI& /*aoi*/) {
    // A male born or seeded today (kSwarmSitePending) starts LOOSE: no choice is made
    // here. His search is the flight of male_swarm_flight_pass (tonight's window).
    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] != 1 || soa_.sex[si] != 0) continue;
        if (soa_.swarm_site_id[si] == kSwarmSitePending) {
            soa_.swarm_site_id[si] = kNoSwarmSite;
            soa_.inseminated[si] = 0;
            soa_.nights_uninseminated[si] = 0;
        }
    }
}

void MosquitoSubmodel::male_swarm_flight_pass(const AOI& aoi, int64_t day_idx) {
    if (!swarm_field_ || swarm_field_->empty() || !human_grid_ || !cascade_enabled()) return;
    const MatingCfg& mc = load_config().mating;
    const SwarmSiteField& field = *swarm_field_;
    const size_t nsites = field.size();
    if (swarm_capacity_.size() != nsites) return;   // capacities drawn by set_swarm_field

    // Occupancy tonight: the males already at a site (they count for the capacity).
    std::vector<int64_t> occupancy(nsites, 0);
    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] != 1 || soa_.sex[si] != 0 || soa_.swarm_site_id[si] < 0) continue;
        const int64_t k = field.index_of(soa_.swarm_site_id[si]);
        if (k >= 0) ++occupancy[static_cast<size_t>(k)];
    }

    // The male's stimulus is the female's (same radii, same swarm-only cascade), except that
    // a full swarm is no stimulus (`capacity`) and the stimulus is the swarm alone (no people).
    SwarmStimulus st;
    st.field = &field;
    st.olfactory_radius_m = mc.swarm_olfactory_radius_m;
    st.visual_radius_m = mc.swarm_visual_radius_m;
    st.capture_radius_m = mc.swarm_capture_radius_m;   // Z: the male lands at 0.7 m
    st.weight = mc.swarm_attraction_weight;
    st.window_phase = kEveningPhase;
    st.swarm_only = true;
    st.occupancy = &occupancy;
    st.capacity = &swarm_capacity_;
    if (!st.usable()) return;

    const HumanCompartmentGrid& hg = *human_grid_;
    const double width_m  = static_cast<double>(aoi.cells_per_side()) * aoi.resolution_m;
    const double height_m = static_cast<double>(cells_per_side_h(aoi)) * aoi.resolution_m;
    // Mid-hour of the window phase, for the wind (the day starts at 06:00).
    double mid_h = 6.0;
    for (int p = 0; p < kEveningPhase; ++p) mid_h += cascade_.phase_duration_hours[static_cast<size_t>(p)];
    mid_h += cascade_.phase_duration_hours[static_cast<size_t>(kEveningPhase)] / 2.0;

    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] != 1 || soa_.sex[si] != 0 || soa_.swarm_site_id[si] != kNoSwarmSite) continue;
        if (std::isnan(soa_.pos_x[si])) continue;

        FlightState fs;
        fs.x = soa_.pos_x[si];
        fs.y = soa_.pos_y[si];
        uint64_t seed = micro_seed_ ^ (static_cast<uint64_t>(soa_.uid[si]) * 0x9E3779B97F4A7C15ULL) ^
                        (static_cast<uint64_t>(day_idx) << 20) ^ 0x6D616C65ULL;   // 'male' tag
        Prng rng(splitmix64(seed));

        WindSample w;
        if (wind_field_) {
            const LonLat ll = xy_to_lonlat(aoi, fs.x, fs.y);
            const WindVector wv = wind_field_->wind_at(
                ll.lon, ll.lat, current_day_index_,
                static_cast<int>(std::fmod(mid_h, 24.0)));
            w.u = wv.u;
            w.v = wv.v;
        }
        const PhaseOutcome out = fly_phase(cascade_, hg, fs, kEveningPhase, w,
                                           width_m, height_m, rng, &st);
        if (out.swarm_site >= 0) {
            const size_t k = static_cast<size_t>(out.swarm_site);
            if (occupancy[k] < swarm_capacity_[k]) {    // the swarm has room: he enters
                ++occupancy[k];
                const SwarmSite& site = field.at(k);
                soa_.swarm_site_id[si] = site.id;
                set_position_(si, aoi, site.x_m, site.y_m);
                continue;
            }
        }
        set_position_(si, aoi, fs.x, fs.y);   // loose: he keeps the position where he landed or stopped
    }
}

// K-8: insemination is recorded and gates the gonotrophic cycle, not biting. An unmated
// female that takes a blood meal stays HOST_SEEKING (gonotrophic.require_insemination,
// state_after_blood_meal): no digestion, no egg lot, and she keeps biting. The first meal after
// insemination starts the normal cycle. Biting itself is not capped (Paso 3 is deferred).
//
// Pairing rules (plan §8.1), with their sources:
//  - Female monandry: a female is inseminated once. Tripet et al. 2003 (field, Mali): 6 of
//    237 sampled females carried sperm from two males (2.5 %); Charlwood et al. 2003: females
//    do not return to the swarm after mating. Bascuñán et al. 2020 (lab): 6–7 % of control
//    females remate. So `inseminated` is kept for females, and only for them.
//  - Male limit per night: up to `male_females_per_night_max` females (3) per male and night.
//    Ekechukwu & Tripet 2019 (p. 2, p. 7) cite 3 females per night from Ekechukwu et al. 2015
//    (G3, lab hybrids); Ekechukwu 2015 PhD gives 3 (Kil stock), 5 (Giglioli & Mason 1966) and
//    10 (Okanda et al. 2002) in the lab. No field value exists, so the cap is [M].
//  - No lifetime limit for males: they swarm on several consecutive nights (Ekechukwu & Tripet
//    2019, p. 2; Diabaté & Tripet 2015, p. 2). Tripet et al. 2003 (p. 3) report that males can
//    mate more than five times in a short period but produce only two mating plugs in it: the
//    limit is per short period, and the cap above is its per-night form.
//  - Detection: each male that is still free (has a slot left tonight) detects a female that
//    arrives with probability q, the per-male, per-female probability calibrated in Diabaté
//    2009. So p = 1 − (1 − q)^M, with M = all males of the site alive tonight.
double swarm_pairing_probability(const MatingCfg& mc, int64_t M) {
    return 1.0 - std::pow(1.0 - mc.male_detection_q, static_cast<double>(M));
}

void MosquitoSubmodel::swarm_night_pass(int64_t day_idx) {
    mating_events_today_.clear();
    DailyStats& st = last_day_stats_;
    st.n_males_no_site = st.n_females_uninseminated = st.n_matings = 0;
    st.n_sites_occupied = st.n_sites_above_reference = st.swarm_size_max = 0;
    st.swarm_gini = 0.0;
    st.n_sites_turnover = 0;
    st.n_swarm_arrivals = 0;

    const MatingCfg& mc = load_config().mating;
    const SwarmSiteField& field = *swarm_field_;
    const size_t nsites = field.size();
    std::vector<int64_t> M(nsites, 0);
    std::vector<std::vector<size_t>> present(nsites);   // females in the disc of each site
    std::unordered_map<int64_t, int32_t> arrivals;      // uid -> site index, from today's flights
    arrivals.reserve(swarm_presence_today_.size());
    for (const auto& a : swarm_presence_today_) arrivals.emplace(a.first, a.second);
    swarm_presence_today_.clear();

    // Attendance: every male attends his site; the swarm is the aggregate per site.
    // Presence of the females: inside the capture disc (decision F revised: no
    // attendance rate, no site of her own).
    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] != 1) continue;
        if (soa_.sex[si] == 0) {
            const int32_t sid = soa_.swarm_site_id[si];
            if (sid < 0) { ++st.n_males_no_site; continue; }
            const int64_t k = field.index_of(sid);
            if (k < 0) { ++st.n_males_no_site; continue; }
            ++M[static_cast<size_t>(k)];
        } else if (soa_.inseminated[si] == 0) {
            ++st.n_females_uninseminated;
            if (nsites > 0) {
                // Presence is EMERGENT (§8.1, Paso 8c): with the cascade, a female is present
                // when her flight of the swarm window reached the capture disc; without the
                // cascade nothing flies, and presence is her position inside the disc (8b).
                int32_t k = -1;
                if (cascade_enabled()) {
                    const auto it = arrivals.find(soa_.uid[si]);
                    if (it != arrivals.end()) k = it->second;
                } else if (!std::isnan(soa_.pos_x[si])) {
                    k = field.nearest_within(soa_.pos_x[si], soa_.pos_y[si],
                                             mc.swarm_capture_radius_m);
                }
                if (k >= 0) {
                    present[static_cast<size_t>(k)].push_back(si);
                    ++st.n_swarm_arrivals;
                }
            }
        }
    }

    // Per-site diagnostics (E43, §8.7): occupancy, size, concentration, turnover.
    if (nsites > 0) {
        std::vector<double> sizes(nsites);
        for (size_t k = 0; k < nsites; ++k) {
            sizes[k] = static_cast<double>(M[k]);
            if (M[k] > 0) ++st.n_sites_occupied;
            if (static_cast<double>(M[k]) >= mc.male_swarm_reference_size) ++st.n_sites_above_reference;
            st.swarm_size_max = std::max(st.swarm_size_max, M[k]);
        }
        std::sort(sizes.begin(), sizes.end());
        double cum = 0.0, weighted = 0.0;
        for (size_t k = 0; k < nsites; ++k) {
            cum += sizes[k];
            weighted += static_cast<double>(k + 1) * sizes[k];
        }
        if (cum > 0.0) {
            const double n = static_cast<double>(nsites);
            st.swarm_gini = (2.0 * weighted) / (n * cum) - (n + 1.0) / n;
        }
        if (prev_site_occupied_.size() != nsites) prev_site_occupied_.assign(nsites, 0);
        for (size_t k = 0; k < nsites; ++k) {
            const uint8_t occ = M[k] > 0 ? 1 : 0;
            if (occ != prev_site_occupied_[k]) ++st.n_sites_turnover;
            prev_site_occupied_[k] = occ;
        }
    }

    // Pairs: only the sites with an offer and with at least one female present.
    std::vector<int32_t> slot(nsites, -1);
    std::vector<size_t> active;
    for (size_t k = 0; k < nsites; ++k) {
        if (M[k] > 0 && !present[k].empty()) {
            slot[k] = static_cast<int32_t>(active.size());
            active.push_back(k);
        }
    }
    std::vector<std::vector<size_t>> males_of(active.size());
    if (!active.empty()) {
        for (int64_t i = 0; i < soa_.n_alive; ++i) {
            const size_t si = static_cast<size_t>(i);
            if (soa_.stage[si] != 1 || soa_.sex[si] != 0) continue;
            if (soa_.swarm_site_id[si] < 0) continue;
            const int64_t k = field.index_of(soa_.swarm_site_id[si]);
            if (k >= 0 && slot[static_cast<size_t>(k)] >= 0) {
                males_of[static_cast<size_t>(slot[static_cast<size_t>(k)])].push_back(si);
            }
        }
    }
    auto by_uid = [&](size_t a, size_t b) { return soa_.uid[a] < soa_.uid[b]; };
    for (size_t a = 0; a < active.size(); ++a) {
        const size_t k = active[a];
        std::vector<size_t>& females = present[k];
        std::vector<size_t>& males = males_of[a];
        std::sort(females.begin(), females.end(), by_uid);
        std::sort(males.begin(), males.end(), by_uid);
        // p(female inseminated | present) = 1 − (1 − q)^M (§8.1); every male of the site counts.
        const double p_f = swarm_pairing_probability(mc, M[k]);
        Prng rng = agent_stream(swarm_seed_ ^ mix_day(static_cast<uint64_t>(day_idx)),
                                static_cast<int64_t>(field.at(k).id), 2);
        std::vector<size_t> winners;
        for (const size_t f : females) {
            if (rng.uniform_double() < p_f) winners.push_back(f);
        }
        // Slots: each male has `male_females_per_night_max` slots tonight. A female takes one
        // slot of a male drawn without replacement among the slots, so no male exceeds the cap.
        const size_t cap = static_cast<size_t>(std::max(0, mc.male_females_per_night_max));
        std::vector<size_t> slots;
        slots.reserve(males.size() * cap);
        for (const size_t m : males) for (size_t c = 0; c < cap; ++c) slots.push_back(m);
        if (winners.size() > slots.size()) winners.resize(slots.size());
        for (size_t j = 0; j < winners.size(); ++j) {
            const size_t pick = j + static_cast<size_t>(
                rng.uniform_double() * static_cast<double>(slots.size() - j));
            std::swap(slots[j], slots[std::min(pick, slots.size() - 1)]);
            const size_t m = slots[j];
            const size_t f = winners[j];
            soa_.inseminated[f] = 1;   // females only: monandry. Males keep their slots tomorrow.
            MatingEvent ev;
            ev.day = static_cast<int32_t>(day_idx + 1);
            ev.male_uid = soa_.uid[m];
            ev.female_uid = soa_.uid[f];
            ev.swarm_site_id = field.at(k).id;
            mating_events_today_.push_back(ev);
        }
        st.n_matings += static_cast<int64_t>(winners.size());
    }

    // Retry without expiry (§8.6): every female not yet inseminated counts another night
    // (the sperm lasts for life). Males have no insemination state, so they do not count.
    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] != 1 || soa_.sex[si] != 1 || soa_.inseminated[si] != 0) continue;
        if (soa_.nights_uninseminated[si] < std::numeric_limits<int16_t>::max()) {
            ++soa_.nights_uninseminated[si];
        }
    }
    st.n_females_uninseminated -= st.n_matings;
}

// ---------------------------------------------------------------------------
// Op 6: adult mortality (thermo-dependent daily survival)

// ---------------------------------------------------------------------------

void MosquitoSubmodel::adult_mortality() {
    if (soa_.n_alive <= 0) return;

    // Temperature of every cell today (the pool forcing); no forcing = basal survival.
    const float* temp = pools_ ? pools_->forcing().temp_c : nullptr;
    const int32_t grid_w = pools_ ? pools_->grid_w() : 0;
    const size_t grid_size = pools_ ? pools_->forcing().n_cells : 0;

    const double opt_c       = static_cast<double>(ADULT_OPT_C());
    const double sigma       = static_cast<double>(ADULT_SIGMA());
    const double two_sigma_sq = 2.0 * sigma * sigma;
    const double basal       = static_cast<double>(ADULT_DAILY_MORT_BASAL());

    int64_t i = soa_.n_alive - 1;
    while (i >= 0) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] == 1) {
            const size_t idx = static_cast<size_t>(soa_.row[si]) * static_cast<size_t>(grid_w)
                             + static_cast<size_t>(soa_.col[si]);
            // Paso 8 (plan §8.6): the male has his own survival (0,773 ± 0,094,
            // Epopa 2017 [M]), separate from the female's; the thermal curve is shared.
            const double sex_basal =
                (soa_.sex[si] == 0) ? species_params_.male_daily_survival : basal;
            double p_d = sex_basal;
            if (temp != nullptr && idx < grid_size) {
                // A cell without a finite temperature reads 25 C, as ClimateEngine::temp_at
                // does (the committed pool route): the thermal curve applies to every cell.
                double T = static_cast<double>(temp[idx]);
                if (!std::isfinite(T)) T = 25.0;
                p_d = sex_basal * std::exp(-((T - opt_c) * (T - opt_c)) / two_sigma_sq);
            }
            if (p_d < ADULT_MORT_FLOOR()) p_d = ADULT_MORT_FLOOR();
            if (p_d > ADULT_MORT_CAP())   p_d = ADULT_MORT_CAP();
            if (rng_.uniform_double() >= p_d) {
                swap_with_last(soa_, i, soa_.n_alive);
                --soa_.n_alive;
            }
        }
        --i;
    }

    trim_soa(soa_, static_cast<size_t>(soa_.n_alive));
}

// ---------------------------------------------------------------------------
// Queries used by the coordinator
// ---------------------------------------------------------------------------

std::vector<std::tuple<int32_t, int32_t, int64_t>>
MosquitoSubmodel::adult_density_by_cell(const AOI& aoi) const {
    const int32_t w = aoi.cells_per_side();
    const int32_t h = cells_per_side_h(aoi);
    if (w <= 0 || h <= 0) return {};

    // F1.c perf: replace std::unordered_map<int64_t, int64_t> (with
    // packed (row, col) composite key) with a flat
    // std::vector<int64_t> indexed by `row * w + col`. The SoA
    // inner loop is now a tight ++counts[idx] (cache-friendly).
    // The result is collected by scanning the vector in (row, col)
    // order — no final sort needed since we iterate in the same
    // order we want to emit.
    const size_t n_cells = static_cast<size_t>(w) * static_cast<size_t>(h);
    std::vector<int64_t> counts(n_cells, 0);

    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] != 1) continue;
        // Metric convention, the same as the agent's own row/col (plan abm-state-api §2, P1b).
        const XY xy = lonlat_to_xy(aoi, soa_.lon[si], soa_.lat[si]);
        int32_t row = 0, col = 0;
        xy_to_cell(aoi, xy.x, xy.y, row, col);
        const size_t idx = static_cast<size_t>(row) *
                               static_cast<size_t>(w) +
                           static_cast<size_t>(col);
        ++counts[idx];
    }

    std::vector<std::tuple<int32_t, int32_t, int64_t>> result;
    result.reserve(n_cells);
    for (int32_t row = 0; row < h; ++row) {
        for (int32_t col = 0; col < w; ++col) {
            const size_t idx = static_cast<size_t>(row) *
                                   static_cast<size_t>(w) +
                               static_cast<size_t>(col);
            const int64_t c = counts[idx];
            if (c > 0) result.emplace_back(row, col, c);
        }
    }
    // result is already in (row, col) ascending order.
    return result;
}

}  // namespace mal_abm_fast
