/**
 * SPDX-License-Identifier: MIT
 * coordinator.hpp — the engine's spatial layer on the pool route.
 *
 * The coordinator owns
 *   * the AOI (cell geometry + transform)
 *   * the ClimateEngine (env NC reader: daily rainfall and air temperature)
 *   * a Prng (the per-rollout sub-stream; derived from `--seed`)
 *   * the pluvial moisture state z of every cell, integrated causally from
 *     the daily rainfall (warm-up over the env-NC bands before the start)
 *   * the seeding planners over the candidate cells (the cells that hold a
 *     breeding pool) and the state-COG output (band `adult_cell_count`).
 *
 * Per-day contract (TP section 8):
 *   1. coordinator.update_habitat_day(rain)  — z advances with today's rain
 *   2. pools.begin_day(day, temp, salinity, z)
 *   3. submodel.advance_day(aoi)
 *   4. adult cell count and the state COG
 */
#pragma once

#include <chrono>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include "aoi.hpp"
#include "climate.hpp"
#include "host_landscape.hpp"
#include "prng.hpp"
#include "seeding.hpp"
#include "swarm_site_field.hpp"
#include "wire.hpp"

namespace mal_abm_fast {

/// Forward declaration — see mosquito_submodel.hpp.
class MosquitoSubmodel;

/// A grid cell (row, col), row 0 = north.
using CellRowCol = std::pair<int32_t, int32_t>;

/// The engine's spatial facade: the AOI geometry, the env-NC climate reader,
/// the pluvial state and the per-rollout PRNG, and serves the per-day
/// moisture update, the seeding plans and the state-COG output.
class CoordinatorModel {
public:
    CoordinatorModel() = default;

    /// Construct a coordinator for (AOI, climate, seed, start date).
    CoordinatorModel(AOI aoi, std::shared_ptr<ClimateEngine> climate,
                     int32_t seed, std::chrono::sys_days start_date);

    /// The AOI geometry the grids are laid on.
    const AOI&            aoi()        const { return aoi_; }
    /// The env-NC climate reader (daily rainfall and air temperature);
    /// valid for the coordinator's lifetime.
    const ClimateEngine&  climate()    const { return *climate_; }
    /// The calendar date (day resolution) of the simulated day. The Engine
    /// advances it by one day at the end of every step.
    std::chrono::sys_days current_date() const { return current_date_; }
    /// Mutable calendar date of the simulated day.
    std::chrono::sys_days& current_date()       { return current_date_; }
    /// The per-rollout PRNG sub-stream (derived from `--seed`). It is
    /// advanced by the seeding planners.
    Prng&                 rng()              { return rng_; }

    /// Point the climate engine at the NC band for simulation day
    /// `day_index` (relative to base_day_). Called by the engine loop.
    void set_climate_day(int32_t day_index) {
        climate_->set_day(day_index);
    }

    /// Integrate the pluvial state z causally over every env-NC band
    /// from `base_day - n_warmup_bands` to `base_day - 1`, starting from
    /// the cold start (`pluvial.cold_start_z`) at the cold end. Called once by
    /// the Engine before the daily loop.
    void warm_up_pluvial(int32_t n_warmup_bands);

    /// Start the pluvial state again from an edited cold start and replay the
    /// warm-up of the same bands (the state of a freshly built engine with that
    /// value). Only while no day has been completed (the state API's rule).
    void reset_cold_start(float z0);

    /// Per-day: advance z with today's rainfall per cell. Call AFTER
    /// climate_->set_day(). `gamma_t` is reserved (the drying memory is
    /// rain-driven). `rain_override` (scenario rain) replaces the climate rain.
    void update_habitat_day(float gamma_t = 0.0f,
                            const std::vector<float>* rain_override = nullptr);
    /// Moisture index z of every cell after the last update_habitat_day.
    const std::vector<float>& z() const { return z_; }
    /// Read-only per-cell pluvial state z in [0,1] (the GIF inset reads the
    /// SAME grid the coordinator integrates). Row-major (H,W).
    const std::vector<float>& z_grid() const { return z_; }

    /// Attach the host landscape (non-owning pointer) used to score candidate
    /// cells in HOST_WEIGHTED seeding; it must outlive the coordinator and may
    /// be left null, in which case HOST_WEIGHTED seeding is rejected.
    void set_host_landscape(const HostLandscape* hosts) { host_landscape_ = hosts; }

    /// Seeding plan of the detection modes (UNIFORM is built by
    /// build_uniform_seed_instructions). `candidates` are the cells that hold
    /// a breeding pool, in a fixed order.
    std::vector<SeedInstruction> build_seed_instructions(
        const SeedingConfig& config, const std::vector<CellRowCol>& candidates);

    /// UNIFORM seeding: every candidate cell receives the explicit `n_adults`
    /// adults and `n_immatures` immatures (the immatures go to its pools).
    std::vector<SeedInstruction> build_uniform_seed_instructions(
        int32_t n_adults, int32_t n_immatures,
        const std::vector<CellRowCol>& candidates) const;

    /// Per-cell count of adults at their current position (the state COG band
    /// `adult_cell_count`, raw counts; every adult, whatever her sex or state).
    DensityGrid adult_cell_grid(const MosquitoSubmodel& sub) const;

    /// Swarm-site field of the run (plan §8.2, Paso 8): resolved ONCE and cached,
    /// never recomputed per night. Precedence: the sites a scenario declares
    /// (`explicit_sites`), else the artefact `sites_path`; with neither the field
    /// is empty (the males have no site). Sites outside the AOI are an error.
    /// Throws std::runtime_error on a bad artefact.
    void load_swarm_field(const std::string& sites_path,
                          const std::vector<SwarmSite>& explicit_sites);
    /// The cached field (an empty field until load_swarm_field is called).
    const std::shared_ptr<const SwarmSiteField>& swarm_field() const { return swarm_field_; }
    /// How the cached field was generated (empty recipe: not generated by this run).
    const SwarmFieldRecipe& swarm_recipe() const { return swarm_recipe_; }
    void set_swarm_recipe(const SwarmFieldRecipe& r) { swarm_recipe_ = r; }
    /// Replaces the cached field with `sites` (the state API regenerates it before the first day).
    void replace_swarm_field(std::vector<SwarmSite> sites) {
        swarm_field_ = std::make_shared<const SwarmSiteField>(std::move(sites));
    }

    /// Writes the one-band state COG and its sidecar.
    std::string write_state_cog(const std::string& path,
                                const DensityGrid& grid,
                                int32_t year, int32_t month,
                                int32_t seed,
                                int32_t n_rollouts    = 1,
                                int32_t rollout_index = 0) const;

private:
    AOI                                       aoi_;
    std::shared_ptr<ClimateEngine>            climate_;
    Prng                                      rng_;
    std::chrono::sys_days                     current_date_;
    const HostLandscape*                      host_landscape_ = nullptr;
    std::shared_ptr<const SwarmSiteField>     swarm_field_ = std::make_shared<SwarmSiteField>();
    SwarmFieldRecipe                          swarm_recipe_;
    int32_t                                   H_ = 0;
    int32_t                                   W_ = 0;
    std::vector<float>                        z_;   ///< pluvial state per cell [0,1]
    int32_t                                   warmup_bands_ = 0;   ///< bands of the warm-up applied (replayed by reset_cold_start)
};

}  // namespace mal_abm_fast
