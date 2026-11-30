// SPDX-License-Identifier: MIT
// engine.hpp — Engine facade for the M1.5 thin-slice ABM (mal-abm-fast).
//
// The Engine is the C++ counterpart of `mal_ghana_sim.abm.AnophelesABM`.
// It owns a `ClimateEngine`, a `HabitatEngine`, a `CoordinatorModel`,
// and a `MosquitoSubmodel`, and orchestrates the per-day contract
// (activate_patches → to_dataframe → advance_day → advance date).
//
// The CLI (`src/main.cpp`) instantiates one Engine per run, calls
// `step()` for `--days` iterations, and finally `snapshot()` to write
// the 2-band state COG and sidecar JSON.
#pragma once

#include <chrono>
#include <cstdint>
#include <memory>
#include <string>

#include "climate.hpp"
#include "coordinator.hpp"
#include "habitat_engine.hpp"
#include "host_landscape.hpp"
#include "oviposition_seeking.hpp"
#include "mosquito_submodel.hpp"
#include "pool_runtime.hpp"
#include "prng.hpp"
#include "seeding.hpp"
#include "wire.hpp"
#include "wind_field.hpp"
#include "species_params.hpp"
#include "transmission.hpp"
#include "transmission_output.hpp"

namespace mal_abm_fast {

class Engine {
public:
    Engine() = default;

    // Build the engine for (AOI, env path, habitat gpkg path,
    // master Prng, start_date). Loads the env via
    // `ClimateEngine::load_from_env_nc` (the env must be a .nc daily
    // NetCDF; the legacy .tif COG path was removed), and the habitat via
    // `HabitatEngine::load_from_gpkg`, then derives independent
    // sub-stream seeds for the `CoordinatorModel` and
    // `MosquitoSubmodel` from `rng` and constructs them.
    //
    // The Prng is consumed during construction: two `peek_state()`
    // draws (with one intermediate `uniform_double()` to advance the
    // state) yield the coord + submodel seeds. The master Prng is
    // NOT cached as a member — the caller owns it. This is what
    // makes per-rollout Prng isolation work: the CLI in `main.cpp`
    // creates a fresh `Prng(seed_rollout)` per rollout, builds a new
    // Engine, runs `days` steps, and snapshots; each rollout's
    // Engine is destroyed at the end of the iteration so no Prng
    // state leaks across rollouts.
    //
    // The `seeding_config` (default = UNIFORM mode) controls how
    // the submodel is initialised. UNIFORM seeds the explicit
    // per-patch counts (SeedingConfig) in every candidate patch.
    // RANDOM_VIABLE and EXPLICIT use detection-based seeding via the
    // `CoordinatorModel::build_seed_instructions` helper.
    //
    // Throws `std::runtime_error` if either IO load fails.
    Engine(AOI aoi,
           const std::string& env_path,
           const std::string& habitat_path,
           Prng& rng,
           std::chrono::sys_days start_date,
           int32_t max_days = 0,
           SeedingConfig seeding_config = SeedingConfig{},
           RuntimeOverrides overrides = {},
           const std::string& hosts_path = "",
           const std::string& wind_field_path = "",
           TransmissionParams transmission_params = TransmissionParams{},
           PoolRunOptions pool_options = PoolRunOptions{});

    // Optimized constructor: accepts a pre-loaded shared ClimateEngine.
    // Used by multi-rollout simulations to share climate data across
    // threads, reducing memory from O(n_rollouts * n_days * grid_size)
    // to O(n_days * grid_size). The shared_climate should be created
    // once and cloned via clone_for_thread() for each rollout.
    Engine(AOI aoi,
           std::shared_ptr<ClimateEngine> shared_climate,
           const std::string& habitat_path,
           Prng& rng,
           std::chrono::sys_days start_date,
           SeedingConfig seeding_config = SeedingConfig{},
           RuntimeOverrides overrides = {},
           const std::string& hosts_path = "",
           const std::string& wind_field_path = "",
           TransmissionParams transmission_params = TransmissionParams{},
           int32_t warmup_bands = 0,
           PoolRunOptions pool_options = PoolRunOptions{});

    // Advance the model by one day. Mirrors `AnophelesABM.step()`:
    //   1. coord_->activate_patches()
    //   2. coord_->to_dataframe()
    //   3. sub_->advance_day(aoi_, coord_->patch_states_today())
    //   4. coord_->current_date() += 1 day
    void step();

    /// Per-day stats from the most recent step() call.
    const DailyStats& last_day_stats() const { return sub_->last_day_stats(); }

    // -- debug instrumentation forwarders (M7.0 population-crash
    // investigation). Default off; the CLI's --debug-population flag
    // toggles it. The forwarders let the CLI talk to the submodel
    // through the Engine facade (the Engine owns the submodel).
    void set_debug_population(bool on) {
        if (sub_) sub_->set_debug_population(on);
    }
    void set_debug_seeding_patch(int64_t patch_id, int32_t row, int32_t col) {
        if (sub_) sub_->set_debug_seeding_patch(patch_id, row, col);
    }

    // Write the 2-band state COG + sidecar JSON to `path`. Mirrors
    // `AnophelesABM.snapshot()`: builds the density and suitability
    // grids from the submodel via the coordinator, then writes the
    // COG (band 1 = density, band 2 = suitability) and the sidecar.
    //
    // F1.c: `n_rollouts` and `rollout_index` are written into the
    // sidecar so downstream consumers can disambiguate which
    // rollout produced which COG in a multi-rollout batch. The
    // single-rollout case (n_rollouts=1, rollout_index=0) is the
    // default — the F1.b callers are unchanged.
    void snapshot(const std::string& path,
                  int32_t year,
                  int32_t month,
                  int32_t seed,
                  int32_t n_rollouts    = 1,
                  int32_t rollout_index = 0);

    // M7.4: Write the 4-band transmission GeoTIFF + sidecar JSON.
    void snapshot_transmission(const std::string& path,
                               int32_t year,
                               int32_t month,
                               int32_t day,
                               int32_t seed,
                               int32_t n_rollouts    = 1,
                               int32_t rollout_index = 0);

    // Accessors for tests and the CLI.
    const AOI&             aoi()          const { return aoi_; }
    int64_t                total_agents() const;
    std::chrono::sys_days  current_date() const { return current_date_; }
    const ClimateEngine&   climate()      const { return *climate_; }
    const HabitatEngine&   habitat()      const { return *habitat_; }
    const CoordinatorModel& coordinator() const { return *coord_; }
    const MosquitoSubmodel& submodel()    const { return *sub_; }

    // Optional host landscape (animal hosts and the human counts of the grid).
    // Nullable: only loaded when --hosts is given. The GIF reads it read-only.
    const HostLandscape*          host_landscape()    const { return host_landscape_.get(); }

    const TransmissionModel* transmission() const { return transmission_model_.get(); }

    /// The individual-pool runtime; nullptr when `pools.enabled = false`.
    const PoolRuntime* pools() const { return pools_.get(); }
    /// Writes the pool run metrics (`<stem>_pool_metrics.json`); no-op on the patch path.
    void write_pool_metrics(const std::string& path) const {
        if (pools_) pools_->write_metrics(path);
    }
    /// The individual people of the run (the transmission model's, or the
    /// stand-alone population when transmission is off); nullptr when the run
    /// has no individual people.
    const HumanCompartmentGrid* human_population() const {
        if (transmission_model_) return &transmission_model_->human_grid();
        return people_only_.get();
    }
    TransmissionModel* transmission_mutable() { return transmission_model_.get(); }

    /// Optional JSON sidecar path: when set, a successful focal outbreak
    /// trigger dumps its foci audit log (row/col/cases/pop/density) there
    /// (plan §5.2). Empty disables.
    void set_foci_log_path(std::string path) { foci_log_path_ = std::move(path); }

    // (patch_id, row, col) of the first detection-based seeding
    // instruction produced by the constructor. Returns {-1, 0, 0}
    // for UNIFORM mode (no detection-based seeding). Used by the
    // --debug-population CLI flag to log the daily survival probability at the
    // seeding patch, which is the most direct signal for whether
    // the calibrated mortality model is being applied.
    struct SeedingPatch {
        int64_t patch_id = -1;
        int32_t row      = 0;
        int32_t col      = 0;
    };
    SeedingPatch seeding_patch() const { return seeding_patch_; }

    // Operational population guard (plan 03-retirada-k-max). 0 =
    // disabled; positive value throws in step() when the total adult
    // count exceeds it. Set before calling step().
    void set_max_population(int64_t v) { max_population_ = v; }
    int64_t max_population() const { return max_population_; }

private:
    // SCENARIO seeding (plan 13.3): individuals at metric AOI positions.
    // Registers each scenario cell with the coordinator and builds the
    // submodel from the spec. Sets `sub_`.
    void seed_scenario_population_(const SeedingConfig& cfg, uint64_t sub_seed,
                                   int32_t n_patches);
    // Pool route (pools.enabled): rejects pool scenario keys on the patch path,
    // else returns whether the pool route is on.
    static bool check_pool_route_(const SeedingConfig& cfg);
    // Detection / uniform seeding on the pool route: removes the immatures from
    // the instructions (they go into pools) and returns the originals.
    static std::vector<SeedInstruction> take_immatures_(std::vector<SeedInstruction>& instructions);
    // Builds the pool runtime and wires it into the submodel.
    void setup_pools_(const SeedingConfig& cfg, const PoolRunOptions& options,
                      std::vector<SeedInstruction> immatures);

    // Individual people + perception cascade wiring (plan Paso 2a / Paso 5).
    void finish_individuals_(const SeedingConfig& cfg, uint64_t micro_seed);

    std::unique_ptr<HumanCompartmentGrid>   people_only_;   // people when transmission is off
    AOI                                     aoi_;
    std::shared_ptr<ClimateEngine>          climate_;
    std::unique_ptr<HabitatEngine>          habitat_;
    std::unique_ptr<CoordinatorModel>       coord_;
    std::unique_ptr<MosquitoSubmodel>       sub_;
    std::unique_ptr<PoolRuntime>            pools_;
    std::chrono::sys_days                   current_date_;
    std::chrono::sys_days                   start_date_;
    SeedingPatch                            seeding_patch_;
    int64_t                                 max_population_ = 0;
    RuntimeOverrides                        overrides_;
    // Micro-integrator stream (plan 13.4). Opened at construction from the
    // master Prng; consumed by the two-band micro-integrator (Paso 5).
    Prng                                    micro_rng_;

    // Optional host-seeking components (loaded when --hosts is provided).
    std::unique_ptr<HostLandscape>          host_landscape_;
    std::unique_ptr<OvipositionSeekingModel> oviposition_seeking_model_;

    // Optional wind field (M7.6 — loaded when --wind-field is provided).
    std::unique_ptr<WindField>              wind_field_;

    // M7.8: active species + phase-aware effective host landscape.
    SpeciesParams species_params_ =
        species_params_for(MosquitoSpeciesId::ANOPHELES_COLUZZII);

    // M7.4: SEIR-SEI Transmission Model
    TransmissionParams                      transmission_params_;
    std::unique_ptr<TransmissionModel>      transmission_model_;
    std::string                             foci_log_path_;

    // Extract per-cell residential human / livestock grids from the
    // loaded HostLandscape (row-major, length h*w). Used to configure
    // the EffectiveHostLandscape. Empty when no landscape is loaded.
    std::vector<float> residential_human_grid() const;
    std::vector<float> residential_livestock_grid() const;
};

}  // namespace mal_abm_fast
