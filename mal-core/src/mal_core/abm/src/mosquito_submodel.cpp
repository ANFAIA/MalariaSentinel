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
#include "mal_abm_fast/aquatic_cohort_bank.hpp"
#include "mal_abm_fast/birth_rate.hpp"
#include "mal_abm_fast/gonotrophic_cycle.hpp"
#include "mal_abm_fast/bite_ledger.hpp"
#include "mal_abm_fast/multirate_scheduler.hpp"
#include "mal_abm_fast/oviposition_seeking.hpp"
#include "mal_abm_fast/wind_field.hpp"
#include "mal_abm_fast/human_state.hpp"
#include "mal_abm_fast/transmission.hpp"
#include "mal_abm_fast/host_cascade.hpp"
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

TransmissionDebugStats g_tdbg;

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
    std::swap(soa.patch_id[i],     soa.patch_id[n - 1]);
    std::swap(soa.row[i],          soa.row[n - 1]);
    std::swap(soa.col[i],          soa.col[n - 1]);
    std::swap(soa.stage[i],        soa.stage[n - 1]);
    std::swap(soa.sex[i],          soa.sex[n - 1]);
    std::swap(soa.lon[i],          soa.lon[n - 1]);
    std::swap(soa.lat[i],          soa.lat[n - 1]);
    std::swap(soa.development_progress[i], soa.development_progress[n - 1]);
    std::swap(soa.parasite_eip_progress[i], soa.parasite_eip_progress[n - 1]);
    std::swap(soa.aquatic_stage[i], soa.aquatic_stage[n - 1]);
    std::swap(soa.larval_instar[i], soa.larval_instar[n - 1]);
    std::swap(soa.stage_age[i],    soa.stage_age[n - 1]);
    std::swap(soa.days_since_active[i], soa.days_since_active[n - 1]);
    std::swap(soa.gonotrophic_state[i], soa.gonotrophic_state[n - 1]);
    std::swap(soa.gonotrophic_timer[i], soa.gonotrophic_timer[n - 1]);
    std::swap(soa.gonotrophic_cycles[i], soa.gonotrophic_cycles[n - 1]);
    std::swap(soa.feeding_success[i],   soa.feeding_success[n - 1]);
    std::swap(soa.species_id[i],        soa.species_id[n - 1]);
    std::swap(soa.vector_state[i],      soa.vector_state[n - 1]);
    std::swap(soa.last_patch_update_row[i], soa.last_patch_update_row[n - 1]);
    std::swap(soa.last_patch_update_col[i], soa.last_patch_update_col[n - 1]);
    std::swap(soa.pos_x[i],             soa.pos_x[n - 1]);
    std::swap(soa.pos_y[i],             soa.pos_y[n - 1]);
    std::swap(soa.cascade_stage[i],     soa.cascade_stage[n - 1]);
    std::swap(soa.target_pool_id[i],    soa.target_pool_id[n - 1]);
    std::swap(soa.days_searched[i],     soa.days_searched[n - 1]);
    std::swap(soa.walk_heading[i],      soa.walk_heading[n - 1]);
    std::swap(soa.has_heading[i],       soa.has_heading[n - 1]);
}

// Trim every SoA vector to `new_size` (the new live range after a
// compaction op). No-op when new_size == current size.
inline void trim_soa(MosquitoSoA& soa, size_t new_size) {
    if (new_size >= soa.uid.size()) return;
    soa.uid.resize(new_size);
    soa.patch_id.resize(new_size);
    soa.row.resize(new_size);
    soa.col.resize(new_size);
    soa.stage.resize(new_size);
    soa.sex.resize(new_size);
    soa.lon.resize(new_size);
    soa.lat.resize(new_size);
    soa.development_progress.resize(new_size);
    soa.parasite_eip_progress.resize(new_size);
    soa.aquatic_stage.resize(new_size);
    soa.larval_instar.resize(new_size);
    soa.stage_age.resize(new_size);
    soa.days_since_active.resize(new_size);
    soa.gonotrophic_state.resize(new_size);
    soa.gonotrophic_timer.resize(new_size);
    soa.gonotrophic_cycles.resize(new_size);
    soa.feeding_success.resize(new_size);
    soa.species_id.resize(new_size);
    soa.vector_state.resize(new_size);
    soa.last_patch_update_row.resize(new_size);
    soa.last_patch_update_col.resize(new_size);
    soa.pos_x.resize(new_size);
    soa.pos_y.resize(new_size);
    soa.cascade_stage.resize(new_size);
    soa.target_pool_id.resize(new_size);
    soa.days_searched.resize(new_size);
    soa.walk_heading.resize(new_size);
    soa.has_heading.resize(new_size);
}

// The pool-route fields of a newly appended agent.
inline void push_pool_fields(MosquitoSoA& soa, uint32_t pool_id) {
    soa.target_pool_id.push_back(pool_id);
    soa.days_searched.push_back(0);
    soa.walk_heading.push_back(0.0f);
    soa.has_heading.push_back(0);
}

}  // namespace

// ---------------------------------------------------------------------------
// Cell-centre helpers
// ---------------------------------------------------------------------------

static inline std::pair<int32_t, int32_t> LonLatToCell(
    double lon, double lat, const AOI& aoi) {
    const int32_t w = aoi.cells_per_side();
    const int32_t h = cells_per_side_h(aoi);
    const double cellW = (aoi.east - aoi.west) / static_cast<double>(w);
    const double cellH = (aoi.north - aoi.south) / static_cast<double>(h);
    int32_t col = static_cast<int32_t>((lon - aoi.west) / cellW);
    int32_t row = static_cast<int32_t>((aoi.north - lat) / cellH);
    if (col < 0) col = 0; if (col >= w) col = w - 1;
    if (row < 0) row = 0; if (row >= h) row = h - 1;
    return {row, col};
}

// ---------------------------------------------------------------------------
// Round-robin constructor (explicit counts; contract 4.0 replacement
// of the retired k_per_patch × init_frac path)
// ---------------------------------------------------------------------------

MosquitoSubmodel::MosquitoSubmodel(int32_t n_patches,
                                   int32_t n_adults_per_patch,
                                   int32_t n_immatures_per_patch,
                                   uint64_t seed,
                                   RuntimeOverrides overrides)
    : rng_(seed), overrides_(overrides) {
    cohort_bank_.seed_streams(derive_substream_seed(seed, "aquatic"));
    if (n_patches <= 0 || n_adults_per_patch < 0 ||
        n_immatures_per_patch < 0 ||
        (n_adults_per_patch == 0 && n_immatures_per_patch == 0)) {
        soa_.n_alive  = 0;
        soa_.next_uid = 0;
        return;
    }
    const int64_t np = static_cast<int64_t>(n_patches);

    // G3 lifecycle: seed the adults directly in SoA, the immatures as
    // age-staggered egg cohorts in the aquatic cohort bank (1/5 each
    // at dev 0.00/0.20/0.40/0.60/0.80 — seeding every egg at age zero
    // creates an artificial emergence wave).
    int64_t total_adults = 0;
    for (int64_t p = 0; p < np; ++p) {
        const int64_t n_adults = n_adults_per_patch;
        const int64_t n_eggs = n_immatures_per_patch;
        // Adults: stage=1, ready to disperse
        for (int64_t j = 0; j < n_adults; ++j) {
            soa_.uid.push_back(static_cast<int64_t>(soa_.uid.size()));
            soa_.patch_id.push_back(p);
            soa_.row.push_back(0);
            soa_.col.push_back(0);
            soa_.stage.push_back(1);  // adult
            soa_.sex.push_back((rng_.uniform_double() < 0.5) ? 0 : 1);
            soa_.lon.push_back(0.0f);
            soa_.lat.push_back(0.0f);
            soa_.development_progress.push_back(0.0f);
            soa_.parasite_eip_progress.push_back(0.0f);
            soa_.aquatic_stage.push_back(0);
            soa_.larval_instar.push_back(0);
            soa_.stage_age.push_back(0);
            soa_.days_since_active.push_back(0);
            soa_.gonotrophic_state.push_back(
                static_cast<uint8_t>(GonotrophicState::TENERAL));
            soa_.gonotrophic_timer.push_back(0);
            soa_.gonotrophic_cycles.push_back(0);
            soa_.feeding_success.push_back(0.0f);
            soa_.species_id.push_back(
                static_cast<uint8_t>(species_params_.id));
            soa_.vector_state.push_back(
                static_cast<uint8_t>(VectorTransmissionState::SUSCEPTIBLE));
            soa_.last_patch_update_row.push_back(0);
            soa_.last_patch_update_col.push_back(0);
            soa_.pos_x.push_back(std::numeric_limits<float>::quiet_NaN());
            soa_.pos_y.push_back(std::numeric_limits<float>::quiet_NaN());
            soa_.cascade_stage.push_back(0);
            push_pool_fields(soa_, kNoPool);
        }
        if (n_eggs > 0) {
            const int64_t n0 = n_eggs / 5;
            const int64_t n1 = n_eggs / 5;
            const int64_t n2 = n_eggs / 5;
            const int64_t n3 = n_eggs / 5;
            const int64_t n4 = n_eggs - n0 - n1 - n2 - n3;
            // Distinct instar keys keep these egg cohorts independent; egg
            // instar is ignored by promotion and does not change biology.
            cohort_bank_.seed_stage(p, AquaticStage::EGG, 0, n0, 0.00f);
            cohort_bank_.seed_stage(p, AquaticStage::EGG, 1, n1, 0.20f);
            cohort_bank_.seed_stage(p, AquaticStage::EGG, 2, n2, 0.40f);
            cohort_bank_.seed_stage(p, AquaticStage::EGG, 3, n3, 0.60f);
            cohort_bank_.seed_stage(p, AquaticStage::EGG, 4, n4, 0.80f);
        }
        total_adults += n_adults;
    }
    soa_.n_alive  = total_adults;
    soa_.next_uid = total_adults;
}

// ---------------------------------------------------------------------------
// Detection-based constructor (the only seeding path since contract 4.0)
// ---------------------------------------------------------------------------
//
// For each `SeedInstruction`:
//   * `n_adults` agents are added with `stage = 1` (adult) and
//     `development_progress = EIP_THRESHOLD_GD()` so the first
//     `larva_to_adult` pass does NOT re-promote them — they are
//     already adult, ready to disperse on day 1.
//   * `n_larvae` agents are added with `stage = 0` (larva) and
//     `development_progress = 0`. They must accumulate
//     growing-degree-days before promotion (the legacy
//     "seed K*init_frac larvae" path retired with contract 4.0).
// Adults get the instruction's lon/lat (the cell centre) so the
// first `adult_dispersal` pass has a valid origin; larvae are placed
// at the same (lon, lat) so subsequent cell snapping is consistent.
MosquitoSubmodel::MosquitoSubmodel(int32_t n_patches,
                                   const std::vector<SeedInstruction>& instructions,
                                   uint64_t seed,
                                   RuntimeOverrides overrides)
    : rng_(seed), overrides_(overrides) {
    (void)n_patches;  // not needed; instructions are explicit
    cohort_bank_.seed_streams(derive_substream_seed(seed, "aquatic"));
    if (instructions.empty()) {
        soa_.n_alive  = 0;
        soa_.next_uid = 0;
        return;
    }

    int64_t total = 0;
    for (const auto& inst : instructions) {
        if (inst.n_adults < 0 || inst.n_larvae < 0) continue;
        total += static_cast<int64_t>(inst.n_adults);
        total += static_cast<int64_t>(inst.n_larvae);
    }
    if (total <= 0) {
        soa_.n_alive  = 0;
        soa_.next_uid = 0;
        return;
    }

    const size_t cap = static_cast<size_t>(total);
    soa_.uid.reserve(cap);
    soa_.patch_id.reserve(cap);
    soa_.row.reserve(cap);
    soa_.col.reserve(cap);
    soa_.stage.reserve(cap);
    soa_.sex.reserve(cap);
    soa_.lon.reserve(cap);
    soa_.lat.reserve(cap);
    soa_.development_progress.reserve(cap);
    soa_.parasite_eip_progress.reserve(cap);
    soa_.aquatic_stage.reserve(cap);
    soa_.larval_instar.reserve(cap);
    soa_.stage_age.reserve(cap);
    soa_.days_since_active.reserve(cap);
    soa_.gonotrophic_state.reserve(cap);
    soa_.gonotrophic_timer.reserve(cap);
    soa_.gonotrophic_cycles.reserve(cap);
    soa_.feeding_success.reserve(cap);
    soa_.species_id.reserve(cap);
    soa_.vector_state.reserve(cap);
    soa_.last_patch_update_row.reserve(cap);
    soa_.last_patch_update_col.reserve(cap);
    soa_.pos_x.reserve(cap);
    soa_.pos_y.reserve(cap);
    soa_.cascade_stage.reserve(cap);
    soa_.target_pool_id.reserve(cap);
    soa_.days_searched.reserve(cap);
    soa_.walk_heading.reserve(cap);
    soa_.has_heading.reserve(cap);

    for (const auto& inst : instructions) {
        // Contract 4.0: counts seed verbatim. The M17.4 adult cap
        // (K_MAX × urban_capacity_factor) retired with the plan
        // 03-retirada-k-max — initial population is an explicit
        // condition, not a capacity-derived quantity.
        const int32_t n_adults_capped = inst.n_adults;
        for (int32_t j = 0; j < n_adults_capped; ++j) {
            soa_.uid.push_back(static_cast<int64_t>(soa_.uid.size()));
            soa_.patch_id.push_back(inst.patch_id);
            soa_.row.push_back(inst.row);
            soa_.col.push_back(inst.col);
            soa_.stage.push_back(1);  // adult
            soa_.sex.push_back((rng_.uniform_double() < 0.5) ? 0 : 1);
            soa_.lon.push_back(static_cast<float>(inst.lon));
            soa_.lat.push_back(static_cast<float>(inst.lat));
            soa_.development_progress.push_back(0.0f);
            soa_.parasite_eip_progress.push_back(0.0f);
            soa_.aquatic_stage.push_back(0);
            soa_.larval_instar.push_back(0);
            soa_.stage_age.push_back(0);
            soa_.days_since_active.push_back(0);
            soa_.gonotrophic_state.push_back(
                static_cast<uint8_t>(GonotrophicState::TENERAL));
            soa_.gonotrophic_timer.push_back(0);
            soa_.gonotrophic_cycles.push_back(0);
            soa_.feeding_success.push_back(0.0f);
            soa_.species_id.push_back(
                static_cast<uint8_t>(species_params_.id));
            soa_.vector_state.push_back(
                static_cast<uint8_t>(VectorTransmissionState::SUSCEPTIBLE));
            soa_.last_patch_update_row.push_back(inst.row);
            soa_.last_patch_update_col.push_back(inst.col);
            soa_.pos_x.push_back(std::numeric_limits<float>::quiet_NaN());
            soa_.pos_y.push_back(std::numeric_limits<float>::quiet_NaN());
            soa_.cascade_stage.push_back(0);
            push_pool_fields(soa_, kNoPool);
        }
        // Larvae: distribute across aquatic stages with pre-set
        // development progress (age-structured seeding). This creates
        // a staggered emergence wave over ~35 days, representing a
        // population that has been breeding at this site for a while.
        // Without this, a point-source population collapses because
        // adults die (~9 days) before eggs mature (~24 days).
        if (inst.n_larvae > 0) {
            const int64_t n = static_cast<int64_t>(inst.n_larvae);
            // Distribution (% of n_larvae):
            //   Eggs:  10% — fresh, emerge in ~24 days
            //   L1:    20% — emerge in ~21 days
            //   L2:    25% — emerge in ~16 days
            //   L3:    25% — emerge in ~8 days
            //   L4:    15% — emerge in ~5 days
            //   Pupa:   5% — emerge in ~1 day
            const int64_t n_pupa = std::max<int64_t>(1, n * 5 / 100);
            const int64_t n_l4   = std::max<int64_t>(1, n * 15 / 100);
            const int64_t n_l3   = n * 25 / 100;
            const int64_t n_l2   = n * 25 / 100;
            const int64_t n_l1   = n * 20 / 100;
            const int64_t n_egg  = n - n_pupa - n_l4 - n_l3 - n_l2 - n_l1;
            // Development progress: pre-advance within each stage so
            // emergence is staggered (not all at once).
            //   Pupa: dev=0.58 → emerges in ~1 day
            //   L4:   dev=0.47 → pupates in ~3 days (5d total)
            //   L3:   dev=0.38 → L4 in ~3 days, adult ~8d more
            //   L2:   dev=0.29 → L3 in ~4 days, adult ~16d more
            //   L1:   dev=0.20 → L2 in ~4 days, adult ~21d more
            //   Egg:  dev=0.0  → hatch in ~2 days, then full larval cycle
            cohort_bank_.seed_stage(
                inst.patch_id, AquaticStage::PUPA, 0, n_pupa, 0.58f);
            cohort_bank_.seed_stage(
                inst.patch_id, AquaticStage::LARVA, 4, n_l4, 0.47f);
            cohort_bank_.seed_stage(
                inst.patch_id, AquaticStage::LARVA, 3, n_l3, 0.38f);
            cohort_bank_.seed_stage(
                inst.patch_id, AquaticStage::LARVA, 2, n_l2, 0.29f);
            cohort_bank_.seed_stage(
                inst.patch_id, AquaticStage::LARVA, 1, n_l1, 0.20f);
            cohort_bank_.seed_stage(
                inst.patch_id, AquaticStage::EGG, 0, n_egg, 0.0f);
        }
    }
    soa_.n_alive  = static_cast<int64_t>(soa_.uid.size());
    soa_.next_uid = static_cast<int64_t>(soa_.uid.size());
}

void MosquitoSubmodel::seed_scenario(
    const ScenarioSpec& spec,
    const std::function<ScenarioCell(double, double)>& locate) {
    for (const auto& a : spec.agents) {
        const ScenarioCell c = locate(a.x, a.y);
        soa_.uid.push_back(static_cast<int64_t>(soa_.uid.size()));
        soa_.patch_id.push_back(c.pid);
        soa_.row.push_back(c.row);
        soa_.col.push_back(c.col);
        soa_.stage.push_back(1);  // adult
        soa_.sex.push_back(static_cast<uint8_t>(a.sex));
        soa_.lon.push_back(static_cast<float>(c.lon));
        soa_.lat.push_back(static_cast<float>(c.lat));
        soa_.development_progress.push_back(0.0f);
        soa_.parasite_eip_progress.push_back(0.0f);
        soa_.aquatic_stage.push_back(0);
        soa_.larval_instar.push_back(0);
        soa_.stage_age.push_back(a.age_days);
        soa_.days_since_active.push_back(0);
        soa_.gonotrophic_state.push_back(static_cast<uint8_t>(a.state));
        soa_.gonotrophic_timer.push_back(0);
        soa_.gonotrophic_cycles.push_back(0);
        soa_.feeding_success.push_back(0.0f);
        soa_.species_id.push_back(static_cast<uint8_t>(species_params_.id));
        soa_.vector_state.push_back(static_cast<uint8_t>(
            a.infective ? VectorTransmissionState::INFECTIOUS
                        : VectorTransmissionState::SUSCEPTIBLE));
        soa_.last_patch_update_row.push_back(c.row);
        soa_.last_patch_update_col.push_back(c.col);
        soa_.pos_x.push_back(static_cast<float>(a.x));
        soa_.pos_y.push_back(static_cast<float>(a.y));
        soa_.cascade_stage.push_back(0);
        push_pool_fields(soa_, kNoPool);
    }
    for (const auto& aq : spec.aquatic) {
        if (aq.pool_id >= 0) continue;   // pool form: the engine seeds the pool bank
        const ScenarioCell c = locate(aq.x, aq.y);
        cohort_bank_.seed_stage(c.pid, aq.stage, aq.instar, aq.count,
                                aq.development);
    }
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

// Look up today's temperature at the seeding patch via
// PatchState.temp_d (the canonical per-day temperature after the
// NaN fallback in climate.cpp::temp_at). Returns NaN if the
// seeding patch is not in today's patch_states (e.g. it was never
// activated — should not happen post-fix, but we handle it
// gracefully).
inline float seeding_temp_d(const std::vector<PatchState>& ps,
                            int32_t row, int32_t col) {
    for (const auto& s : ps) {
        if (s.row == row && s.col == col) return s.temp_d;
    }
    return std::numeric_limits<float>::quiet_NaN();
}

// Daily survival probability at temperature T. Mirrors the
// formula in adult_mortality() so the debug log shows the same
// value the mortality step uses.
inline float lardeux_p_d(float T) {
    if (!std::isfinite(static_cast<double>(T))) {
        return static_cast<float>(ADULT_DAILY_MORT_BASAL());
    }
    const double opt_c   = static_cast<double>(ADULT_OPT_C());
    const double sigma   = static_cast<double>(ADULT_SIGMA());
    const double basal   = static_cast<double>(ADULT_DAILY_MORT_BASAL());
    const double two_ss  = 2.0 * sigma * sigma;
    const double Td      = static_cast<double>(T);
    double p = basal * std::exp(-((Td - opt_c) * (Td - opt_c)) / two_ss);
    if (p < static_cast<double>(ADULT_MORT_FLOOR())) p = static_cast<double>(ADULT_MORT_FLOOR());
    if (p > static_cast<double>(ADULT_MORT_CAP()))   p = static_cast<double>(ADULT_MORT_CAP());
    return static_cast<float>(p);
}

}  // namespace

void MosquitoSubmodel::advance_day(const AOI& aoi,
                                   const std::vector<PatchState>& patch_states) {
    // -- debug snapshot: pre-day counts
    const int64_t day_idx = day_counter_++;
    // Plan 04 §3: today's flux counters start empty. This runs BEFORE
    // cohort_bank_.advance_day()/collect_emergence() so the ovipositions and
    // emergences of this same day land in the cleared map.
    patch_daily_flux_.clear();
    int64_t pre_n_alive  = 0;
    int64_t pre_n_adults = 0;
    bool    want_log    = false;
    if (debug_population_) {
        pre_n_alive  = soa_.n_alive;
        pre_n_adults = count_stage(soa_, 1);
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

    int64_t n_emerged = 0;
    if (pools_ != nullptr) {
        // Pool events of the previous day are over.
        std::fill(soa_.target_pool_id.begin(), soa_.target_pool_id.end(), kNoPool);
        // Steps 3-6 (TP section 8): rain loss, desiccation, development, emergence.
        pools_->bank().advance_day(pools_->world(), pools_->forcing(), pools_->params());
        // Dead agents may still sit past n_alive: drop them before appending.
        trim_soa(soa_, static_cast<size_t>(soa_.n_alive));
        n_emerged = emerge_from_pools_(aoi);
        soa_.n_alive = static_cast<int64_t>(soa_.uid.size());
    } else {
        // -- G3 lifecycle: aquatic cohort bank handles egg/larva/pupa --
        // 1. Advance aquatic development, mortality, promotions
        cohort_bank_.advance_day(patch_states, overrides_);
        // 2. Collect emerged adults from completed pupae
        const auto emergence = cohort_bank_.collect_emergence(patch_states);
        // 3. Add emerged adults to MosquitoSoA
        for (const auto& ev : emergence) {
            for (int64_t k = 0; k < ev.n_adults; ++k) {
                soa_.uid.push_back(soa_.next_uid++);
                soa_.patch_id.push_back(ev.patch_id);
                soa_.row.push_back(ev.row);
                soa_.col.push_back(ev.col);
                soa_.stage.push_back(1);  // adult
                soa_.sex.push_back((rng_.uniform_double() < 0.5) ? 0 : 1);
                // Snap lon/lat to cell centre
                const int32_t w = aoi.cells_per_side();
                const int32_t h = cells_per_side_h(aoi);
                const double cellW = (aoi.east - aoi.west) / static_cast<double>(w);
                const double cellH = (aoi.north - aoi.south) / static_cast<double>(h);
                soa_.lon.push_back(static_cast<float>(
                    aoi.west + (static_cast<double>(ev.col) + 0.5) * cellW));
                soa_.lat.push_back(static_cast<float>(
                    aoi.north - (static_cast<double>(ev.row) + 0.5) * cellH));
                soa_.development_progress.push_back(0.0f);
                soa_.parasite_eip_progress.push_back(0.0f);
                soa_.aquatic_stage.push_back(0);
                soa_.larval_instar.push_back(0);
                soa_.stage_age.push_back(0);
                soa_.days_since_active.push_back(0);
                soa_.gonotrophic_state.push_back(
                    static_cast<uint8_t>(GonotrophicState::TENERAL));
                soa_.gonotrophic_timer.push_back(0);
                soa_.gonotrophic_cycles.push_back(0);
                soa_.feeding_success.push_back(0.0f);
                soa_.species_id.push_back(
                    static_cast<uint8_t>(species_params_.id));
                soa_.vector_state.push_back(
                    static_cast<uint8_t>(VectorTransmissionState::SUSCEPTIBLE));
                soa_.last_patch_update_row.push_back(ev.row);
                soa_.last_patch_update_col.push_back(ev.col);
                soa_.pos_x.push_back(std::numeric_limits<float>::quiet_NaN());
                soa_.pos_y.push_back(std::numeric_limits<float>::quiet_NaN());
                soa_.cascade_stage.push_back(0);
                push_pool_fields(soa_, kNoPool);
            }
            n_emerged += ev.n_adults;
            patch_daily_flux_[ev.patch_id].emerged += ev.n_adults;
        }
        soa_.n_alive = static_cast<int64_t>(soa_.uid.size());
    }

    // Adults alive after emergence: deaths of the day (starvation, windborne
    // loss and adult mortality) are counted against this number.
    const int64_t n_alive_after_emergence = soa_.n_alive;

    // -- G4: gonotrophic cycle (females only) --
    init_positions(aoi);
    bite_ledger_.reset_day();
    int64_t n_feeding_attempts = 0;
    int64_t n_successful_feeds = 0;
    int64_t n_ovipositions = 0;

    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] != 1) continue;
        if (soa_.sex[si] != 1) continue;  // females only

        auto g_state = static_cast<GonotrophicState>(soa_.gonotrophic_state[si]);
        auto& g_timer = soa_.gonotrophic_timer[si];
        auto& g_cycles = soa_.gonotrophic_cycles[si];
        soa_.feeding_success[si] = 0.0f;

        // Daily state transition
        advance_gonotrophic_one_day(
            g_state, g_timer, g_cycles, gonotrophic_params_);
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

        // Pool route: one pool search per day replaces the patch walk and deposit.
        if (pools_ != nullptr && g_state == GonotrophicState::OVIPOSITION_SEEKING) {
            n_ovipositions += pool_search_(si, aoi);
            continue;
        }

        // Handle OVIPOSITION_SEEKING: directed walk toward breeding site (Plan D).
        if (g_state == GonotrophicState::OVIPOSITION_SEEKING) {
            if (oviposition_seeking_) {
                auto target = oviposition_seeking_->detect_breeding_cell(
                    soa_.row[si], soa_.col[si],
                    *habitat_engine_for_ovip_, patch_states, aoi,
                    load_config().oviposition.detect_range_m);
                if (!target) {
                    // No breeding site within the detection range; increment timer.
                    g_timer += 1;
                    soa_.gonotrophic_timer[si] = g_timer;
                } else {
                    // Walk toward target.
                    auto [new_row, new_col] = oviposition_seeking_->step_toward(
                        soa_.row[si], soa_.col[si],
                        target->first, target->second, aoi,
                        static_cast<float>(load_config().oviposition.step_m));
                    soa_.row[si] = new_row;
                    soa_.col[si] = new_col;
                    // Snap lon/lat to new cell centre.
                    const int32_t w = aoi.cells_per_side();
                    const int32_t h = cells_per_side_h(aoi);
                    const double cellW = (aoi.east - aoi.west) / static_cast<double>(w);
                    const double cellH = (aoi.north - aoi.south) / static_cast<double>(h);
                    soa_.lon[si] = static_cast<float>(aoi.west + (static_cast<double>(new_col) + 0.5) * cellW);
                    soa_.lat[si] = static_cast<float>(aoi.north - (static_cast<double>(new_row) + 0.5) * cellH);
                    {   // the oviposition walk moved her: keep the metric position in step
                        const XY xy = lonlat_to_xy(aoi, soa_.lon[si], soa_.lat[si]);
                        soa_.pos_x[si] = static_cast<float>(xy.x);
                        soa_.pos_y[si] = static_cast<float>(xy.y);
                    }
                    g_timer += 1;
                    soa_.gonotrophic_timer[si] = g_timer;
                    // Check if arrived at a viable site.
                    bool arrived = false;
                    for (const auto& ps : patch_states) {
                        if (ps.row == new_row && ps.col == new_col && ps.activated) {
                            arrived = true;
                            break;
                        }
                    }
                    if (arrived) {
                        g_state = GonotrophicState::OVIPOSITING;
                        g_timer = 0;
                        soa_.gonotrophic_state[si] = static_cast<uint8_t>(g_state);
                        soa_.gonotrophic_timer[si] = g_timer;
                    }
                }
                // OVIPOSITION_SEEKING timeout: skip-oviposit, return to HOST_SEEKING.
                if (g_timer >= OVIPOSITION_SEEKING_TIMEOUT_DAYS() &&
                    g_state == GonotrophicState::OVIPOSITION_SEEKING) {
                    g_state = GonotrophicState::HOST_SEEKING;
                    g_timer = 0;
                    soa_.gonotrophic_state[si] = static_cast<uint8_t>(g_state);
                    soa_.gonotrophic_timer[si] = g_timer;
                }
            } else {
                // Fallback: original binary check at current cell.
                bool found_site = false;
                for (const auto& ps : patch_states) {
                    if (ps.row == soa_.row[si] &&
                        ps.col == soa_.col[si] &&
                        ps.activated) {
                        found_site = true;
                        break;
                    }
                }
                if (found_site) {
                    g_state = GonotrophicState::OVIPOSITING;
                    g_timer = 0;
                    soa_.gonotrophic_state[si] = static_cast<uint8_t>(g_state);
                    soa_.gonotrophic_timer[si] = g_timer;
                }
            }
        }

        // Handle OVIPOSITING: deposit eggs into aquatic cohort bank.
        if (g_state == GonotrophicState::OVIPOSITING) {
            // Update patch_id before depositing eggs (Plan D Phase 4).
            update_patch_id(i, soa_.row[si], soa_.col[si], patch_states, aoi);
            const int32_t eggs = draw_egg_batch_(seeding_temp_d(
                patch_states, soa_.row[si], soa_.col[si]));
            cohort_bank_.add_eggs(soa_.patch_id[si],
                                  static_cast<int64_t>(eggs));
            patch_daily_flux_[soa_.patch_id[si]].eggs_laid += eggs;
            g_state = GonotrophicState::HOST_SEEKING;
            g_timer = 0;
            soa_.gonotrophic_state[si] = static_cast<uint8_t>(g_state);
            soa_.gonotrophic_timer[si] = g_timer;
            n_ovipositions += eggs;
        }

    }

    // 3c. Paso 5: perception cascade (replaces the per-cell host search).
    if (cascade_enabled()) {
        cascade_feeding_pass(aoi, day_idx, n_feeding_attempts, n_successful_feeds);
    }

    // 4. Adult dispersal (windborne migration only when the cascade moves the
    //    adults: the Gaussian kernel is retired, plan §4)
    adult_dispersal(aoi);

    // 4b. Update patch_id after dispersal (Plan D Phase 4).
    // Every adult that moved may have changed patch; snap to the nearest
    // activated patch within dispersal.snap_radius_m.
    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] != 1) continue;
        update_patch_id(i, soa_.row[si], soa_.col[si], patch_states, aoi);
    }

    const int64_t pre_mort_n_alive = soa_.n_alive;
    // 5. Adult mortality
    adult_mortality(patch_states);
    const int64_t post_mort_n_alive = soa_.n_alive;

    // Compute stats
    const int64_t post_n_adults = count_stage(soa_, 1);
    (void)pre_mort_n_alive;
    const int64_t n_deaths      = n_alive_after_emergence - post_mort_n_alive;

    // Step 8 (TP section 8): the lots of today get their competition survival.
    if (pools_ != nullptr) {
        pools_->bank().resolve_arrivals(pools_->world(), pools_->params());
    }
    const auto stage_total = [&](AquaticStage stage) -> int64_t {
        return pools_ != nullptr
                   ? static_cast<int64_t>(pools_->bank().total_by_stage(stage))
                   : static_cast<int64_t>(cohort_bank_.count_by_stage(stage));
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
        const float   temp_d        = seeding_temp_d(
            patch_states, debug_seeding_row_, debug_seeding_col_);
        const float   p_d           = lardeux_p_d(temp_d);
        const bool    in_states     = !std::isnan(static_cast<double>(temp_d));
        std::fprintf(stderr,
            "abm_debug: day=%lld n_alive=%lld n_adults=%lld "
            "n_eggs=%lld n_pupae=%lld n_emerged=%lld "
            "n_feed_att=%lld n_feed_ok=%lld n_ovi=%lld "
            "seeding_in_states=%s seeding_temp_d=%.2f "
            "p_d=%.4f n_deaths=%lld\n",
            static_cast<long long>(day_idx),
            static_cast<long long>(post_mort_n_alive),
            static_cast<long long>(post_n_adults),
            static_cast<long long>(last_day_stats_.n_eggs),
            static_cast<long long>(last_day_stats_.n_pupae),
            static_cast<long long>(n_emerged),
            static_cast<long long>(n_feeding_attempts),
            static_cast<long long>(n_successful_feeds),
            static_cast<long long>(n_ovipositions),
            in_states ? "yes" : "no",
            static_cast<double>(temp_d),
            static_cast<double>(p_d),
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

int32_t MosquitoSubmodel::draw_egg_batch_(float temp_c) {
    // Egg batch size is a stochastic binomial draw (per female, per
    // oviposition), clamped to the species' feasible range. The per-trial
    // probability is scaled by the EFD thermal modifier (birth_rate.hpp, in
    // [0,1]) of the water temperature; temperature extremes zero the batch.
    // NaN temp -> no modifier.
    double p_batch = static_cast<double>(gonotrophic_params_.egg_batch_mean) /
                     static_cast<double>(gonotrophic_params_.egg_batch_n);
    if (!std::isnan(static_cast<double>(temp_c))) {
        p_batch *= birth_rate_modifier(static_cast<double>(temp_c));
    }
    int32_t eggs = rng_.binomial(gonotrophic_params_.egg_batch_n, p_batch);
    if (eggs < gonotrophic_params_.egg_batch_min) eggs = gonotrophic_params_.egg_batch_min;
    if (eggs > gonotrophic_params_.egg_batch_max) eggs = gonotrophic_params_.egg_batch_max;
    return eggs;
}

void MosquitoSubmodel::push_adult_(int64_t uid, int64_t patch_id, int32_t row, int32_t col,
                                   uint8_t sex, float lon, float lat, float pos_x, float pos_y,
                                   uint32_t pool_id) {
    soa_.uid.push_back(uid);
    soa_.patch_id.push_back(patch_id);
    soa_.row.push_back(row);
    soa_.col.push_back(col);
    soa_.stage.push_back(1);  // adult
    soa_.sex.push_back(sex);
    soa_.lon.push_back(lon);
    soa_.lat.push_back(lat);
    soa_.development_progress.push_back(0.0f);
    soa_.parasite_eip_progress.push_back(0.0f);
    soa_.aquatic_stage.push_back(0);
    soa_.larval_instar.push_back(0);
    soa_.stage_age.push_back(0);
    soa_.days_since_active.push_back(0);
    soa_.gonotrophic_state.push_back(static_cast<uint8_t>(GonotrophicState::TENERAL));
    soa_.gonotrophic_timer.push_back(0);
    soa_.gonotrophic_cycles.push_back(0);
    soa_.feeding_success.push_back(0.0f);
    soa_.species_id.push_back(static_cast<uint8_t>(species_params_.id));
    soa_.vector_state.push_back(static_cast<uint8_t>(VectorTransmissionState::SUSCEPTIBLE));
    soa_.last_patch_update_row.push_back(row);
    soa_.last_patch_update_col.push_back(col);
    soa_.pos_x.push_back(pos_x);
    soa_.pos_y.push_back(pos_y);
    soa_.cascade_stage.push_back(0);
    push_pool_fields(soa_, pool_id);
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
        const int64_t pid = cell_pid_.at(pool.cell);
        for (uint32_t k = 0; k < ev.n; ++k) {
            const uint8_t sex = (rng_.uniform_double() < 0.5) ? 0 : 1;
            push_adult_(soa_.next_uid++, pid, 0, 0, sex, 0.0f, 0.0f, 0.0f, 0.0f, ev.pool_id);
            const size_t si = soa_.uid.size() - 1;
            set_position_(si, aoi, pool.x, pool.y);
            soa_.last_patch_update_row[si] = soa_.row[si];
            soa_.last_patch_update_col[si] = soa_.col[si];
        }
        n_emerged += ev.n;
        patch_daily_flux_[pid].emerged += ev.n;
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
        out.lot.count = static_cast<float>(eggs);
        pools_->context().bank->add_lot(out.lot);
        soa_.target_pool_id[si] = out.target_pool_id;
        patch_daily_flux_[cell_pid_.at(pool.cell)].eggs_laid += eggs;
        pools_->record_oviposition(soa_.uid[si], day);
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
// Patch tracking (Plan D Phase 4)
// ---------------------------------------------------------------------------

void MosquitoSubmodel::update_patch_id(
    int64_t idx, int32_t new_row, int32_t new_col,
    const std::vector<PatchState>& patch_states,
    const AOI& aoi)
{
    const size_t si = static_cast<size_t>(idx);

    // Fast path: if position hasn't changed since last update, skip
    // the O(N_patches) scan. This is the common case — most adults
    // don't move between calls.
    if (soa_.last_patch_update_row[si] == new_row &&
        soa_.last_patch_update_col[si] == new_col) {
        return;
    }

    // Update cache before the scan so future calls benefit.
    soa_.last_patch_update_row[si] = new_row;
    soa_.last_patch_update_col[si] = new_col;

    // Full scan: snap to nearest activated patch within the YAML radius.
    const float cell_size_m = static_cast<float>(aoi.resolution_m);
    int64_t best_patch = -1;
    float best_dist_m = std::numeric_limits<float>::infinity();
    for (const auto& ps : patch_states) {
        if (!ps.activated) continue;
        const float dy = static_cast<float>(ps.row - new_row) * cell_size_m;
        const float dx = static_cast<float>(ps.col - new_col) * cell_size_m;
        const float d = std::sqrt(dy * dy + dx * dx);
        if (d > static_cast<float>(load_config().dispersal.snap_radius_m)) continue;
        if (d < best_dist_m) {
            best_dist_m = d;
            best_patch = ps.patch_id;
        }
    }
    if (best_patch >= 0) {
        soa_.patch_id[si] = best_patch;
    }
    // else: leave patch_id unchanged — female continues searching.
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

void MosquitoSubmodel::cascade_feeding_pass(
    const AOI& aoi, int64_t day_idx,
    int64_t& n_attempts, int64_t& n_feeds)
{
    const HumanCompartmentGrid& hg = *human_grid_;
    const double width_m  = static_cast<double>(aoi.cells_per_side()) * aoi.resolution_m;
    const double height_m = static_cast<double>(cells_per_side_h(aoi)) * aoi.resolution_m;
    const int32_t W = hg.w();
    const int32_t hour0 = 6;   // the day starts at 06:00 (plan §12.2)

    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] != 1 || soa_.sex[si] != 1) continue;
        if (static_cast<GonotrophicState>(soa_.gonotrophic_state[si]) !=
            GonotrophicState::HOST_SEEKING) continue;
        ++n_attempts;

        const uint64_t uid = static_cast<uint64_t>(soa_.uid[si]);
        auto stream = [&](int phase) {
            uint64_t st = micro_seed_ ^ (uid * 0x9E3779B97F4A7C15ULL) ^
                          (static_cast<uint64_t>(day_idx) << 20) ^
                          (static_cast<uint64_t>(phase) + 1ULL);
            return Prng(splitmix64(st));
        };

        // Host class of the day: the preference enters the DRAW, not the
        // gradient. Animals have no individuals yet (Paso 2c): an animal day
        // feeds on the livestock of the current cell, with no flight.
        Prng pick = stream(7);
        if (pick.uniform_double() >= static_cast<double>(species_params_.pref_human) &&
            host_landscape_ != nullptr) {
            const HostCell hc = host_landscape_->at(soa_.row[si], soa_.col[si]);
            const double nc = hc.cattle_present, ng = hc.goats_present, ns = hc.sheep_present;
            const double tot = nc + ng + ns;
            if (tot > 0.0) {
                const double u = pick.uniform_double() * tot;
                const HostType host = (u < nc) ? HostType::CATTLE
                                    : (u < nc + ng) ? HostType::GOAT : HostType::SHEEP;
                bite_ledger_.record_attempt(soa_.row[si], soa_.col[si], host);
                soa_.gonotrophic_state[si] = static_cast<uint8_t>(GonotrophicState::BLOOD_FED);
                soa_.gonotrophic_timer[si] = 0;
                soa_.feeding_success[si] = 1.0f;
                ++n_feeds;
                record_female_feed(si, soa_, host, soa_.row[si], soa_.col[si],
                                   bite_ledger_, human_grid_, transmission_params_, rng_);
                BiteEvent ev;
                ev.day = static_cast<int32_t>(day_idx);
                ev.phase = 0;
                ev.mosquito_uid = soa_.uid[si];
                ev.host = host;
                ev.row = soa_.row[si];
                ev.col = soa_.col[si];
                ev.x = soa_.pos_x[si];
                ev.y = soa_.pos_y[si];
                bite_ledger_.record_event(ev);
            }
            continue;
        }

        FlightState fs;
        fs.x = soa_.pos_x[si];
        fs.y = soa_.pos_y[si];
        double clock_h = static_cast<double>(hour0);
        for (int p = 0; p < PHASE_WEIGHT_COUNT; ++p) {
            const double dur = cascade_.phase_duration_hours[static_cast<size_t>(p)];
            const double mid_h = clock_h + dur / 2.0;
            clock_h += dur;
            if (cascade_.phase_flight_seconds(p) <= 0.0) continue;
            WindSample w;
            if (wind_field_) {
                const double lat = aoi.south + fs.y / kMetresPerDegLat();
                const LonLat ll = xy_to_lonlat(aoi, fs.x, fs.y);
                (void)lat;
                const WindVector wv = wind_field_->wind_at(
                    ll.lon, ll.lat, current_day_index_,
                    static_cast<int>(std::fmod(mid_h, 24.0)));
                w.u = wv.u;
                w.v = wv.v;
            }
            Prng rng = stream(p);
            const PhaseOutcome out = fly_phase(
                cascade_, hg, fs, p, w, width_m, height_m, rng);
            if (!out.landed) continue;

            // Landed on a person: the meal is on THAT person.
            const size_t pi = static_cast<size_t>(out.person);
            const int32_t cell = hg.people().cell_id[pi];
            const int32_t prow = cell / W, pcol = cell % W;
            const bool was_inf = soa_.vector_state[si] ==
                static_cast<uint8_t>(VectorTransmissionState::INFECTIOUS);
            const bool was_sus = soa_.vector_state[si] ==
                static_cast<uint8_t>(VectorTransmissionState::SUSCEPTIBLE);
            bite_ledger_.record_attempt(prow, pcol, HostType::HUMAN);
            soa_.gonotrophic_state[si] = static_cast<uint8_t>(GonotrophicState::BLOOD_FED);
            soa_.gonotrophic_timer[si] = 0;
            soa_.feeding_success[si] = 1.0f;
            ++n_feeds;
            record_female_feed(si, soa_, HostType::HUMAN, prow, pcol,
                               bite_ledger_, human_grid_, transmission_params_, rng_,
                               out.person);
            BiteEvent ev;
            ev.day = static_cast<int32_t>(day_idx);
            ev.phase = static_cast<uint8_t>(p);
            ev.mosquito_uid = soa_.uid[si];
            ev.person_index = out.person;
            ev.human_id = hg.people().human_id[pi];
            ev.host = HostType::HUMAN;
            ev.row = prow;
            ev.col = pcol;
            ev.x = hg.people().cur_x[pi];
            ev.y = hg.people().cur_y[pi];
            ev.infectious_vector = was_inf;
            ev.vector_infected = was_sus && soa_.vector_state[si] ==
                static_cast<uint8_t>(VectorTransmissionState::EXPOSED);
            bite_ledger_.record_event(ev);
            break;                                   // fed: no more flight today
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
    }
}

// ---------------------------------------------------------------------------
// Op 6: adult mortality (thermo-dependent daily survival)

// ---------------------------------------------------------------------------

void MosquitoSubmodel::adult_mortality(
    const std::vector<PatchState>& patch_states) {
    if (soa_.n_alive <= 0) return;

    int32_t max_row = 0;
    int32_t max_col = 0;
    for (const auto& ps : patch_states) {
        if (ps.row > max_row) max_row = ps.row;
        if (ps.col > max_col) max_col = ps.col;
    }
    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] != 1) continue;
        if (soa_.row[si] > max_row) max_row = soa_.row[si];
        if (soa_.col[si] > max_col) max_col = soa_.col[si];
    }

    const int32_t grid_w = max_col + 1;
    const int32_t grid_h = max_row + 1;
    const size_t grid_size = static_cast<size_t>(grid_h) * static_cast<size_t>(grid_w);

    std::vector<uint8_t> has_temp(grid_size, 0);
    std::vector<float>   temp_grid(grid_size, 0.0f);
    for (const auto& ps : patch_states) {
        const size_t idx = static_cast<size_t>(ps.row) * static_cast<size_t>(grid_w)
                         + static_cast<size_t>(ps.col);
        has_temp[idx] = 1;
        temp_grid[idx] = ps.temp_d;
    }

    const double opt_c       = static_cast<double>(ADULT_OPT_C());
    const double sigma       = static_cast<double>(ADULT_SIGMA());
    const double two_sigma_sq = 2.0 * sigma * sigma;
    const double basal       = static_cast<double>(ADULT_DAILY_MORT_BASAL());

    int64_t i = soa_.n_alive - 1;
    while (i >= 0) {
        const size_t si = static_cast<size_t>(i);
        if (soa_.stage[si] == 1) {
            const int32_t r = soa_.row[si];
            const int32_t c = soa_.col[si];
            const size_t idx = static_cast<size_t>(r) * static_cast<size_t>(grid_w)
                             + static_cast<size_t>(c);
            double p_d;
            if (idx < grid_size && has_temp[idx]) {
                const double T = static_cast<double>(temp_grid[idx]);
                p_d = basal * std::exp(-((T - opt_c) * (T - opt_c)) / two_sigma_sq);
            } else {
                p_d = static_cast<double>(ADULT_DAILY_MORT_BASAL());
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

std::vector<std::pair<int64_t, int64_t>>
MosquitoSubmodel::density_by_patch() const {
    // F1.c perf: replace std::unordered_map<int64_t, int64_t> with a
    // flat std::vector<int64_t> indexed by patch_id. The single
    // pass over the SoA is now a tight ++counts[pid] (cache-
    // friendly). The result is collected by scanning the vector
    // for non-zero entries; for sparse pids (which is the common
    // case) this is cheaper than iterating a hash table. Sized
    // by the max pid in the SoA (an agent's birth-patch may be a
    // now-inactive dynamic patch).
    if (soa_.n_alive <= 0) return {};
    int64_t max_pid = -1;
    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const int64_t pid = soa_.patch_id[static_cast<size_t>(i)];
        if (pid > max_pid) max_pid = pid;
    }
    if (max_pid < 0) return {};

    std::vector<int64_t> counts(static_cast<size_t>(max_pid) + 1, 0);
    for (int64_t i = 0; i < soa_.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        ++counts[soa_.patch_id[si]];
    }
    std::vector<std::pair<int64_t, int64_t>> result;
    result.reserve(static_cast<size_t>(max_pid) + 1);
    for (int64_t pid = 0; pid <= max_pid; ++pid) {
        const int64_t c = counts[static_cast<size_t>(pid)];
        if (c > 0) result.emplace_back(pid, c);
    }
    // result is already in ascending pid order (we iterated pid 0..max_pid).
    return result;
}

std::vector<std::tuple<int32_t, int32_t, int64_t>>
MosquitoSubmodel::adult_density_by_cell(const AOI& aoi) const {
    const int32_t w = aoi.cells_per_side();
    const int32_t h = cells_per_side_h(aoi);
    if (w <= 0 || h <= 0) return {};

    const double cellW = (aoi.east - aoi.west) / static_cast<double>(w);
    const double cellH = (aoi.north - aoi.south) / static_cast<double>(h);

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
        int32_t col = static_cast<int32_t>(
            (static_cast<double>(soa_.lon[si]) - aoi.west) / cellW);
        int32_t row = static_cast<int32_t>(
            (aoi.north - static_cast<double>(soa_.lat[si])) / cellH);
        if (col < 0)      col = 0;
        if (col >= w)     col = w - 1;
        if (row < 0)      row = 0;
        if (row >= h)     row = h - 1;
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
