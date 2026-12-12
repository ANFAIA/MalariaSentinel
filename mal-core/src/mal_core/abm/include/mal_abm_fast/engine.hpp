// SPDX-License-Identifier: MIT
// engine.hpp — Engine facade of the ABM (pool route, contract 5.0).
//
// The Engine owns a `ClimateEngine`, a `CoordinatorModel` (AOI geometry,
// pluvial moisture z, seeding planners, state COG), the `PoolRuntime` (the
// individual breeding pools, plan charcas-individuales) and a
// `MosquitoSubmodel` (the adults). Per day (TP section 8):
//
//   coord.update_habitat_day(rain)   — z advances with today's rain
//   pools.begin_day(...)             — today's water state of every pool
//   sub.advance_day(aoi)             — aquatic bank, emergence, females, arrivals
//   pools.end_day(...)               — metrics; advance the date
//
// The command-line run (`src/run_cli.cpp`) instantiates one Engine per rollout, calls
// `step()` for `--days` iterations, and finally `snapshot()` to write the
// one-band state COG and sidecar JSON.
#pragma once

#include <chrono>
#include <cstdint>
#include <functional>
#include <memory>
#include <string>

#include "climate.hpp"
#include "coordinator.hpp"
#include "host_landscape.hpp"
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

    // Build the engine for (AOI, env path, master Prng, start date). Loads the
    // env via `ClimateEngine::load_from_env_nc` (a daily NetCDF). The Prng is
    // consumed during construction (the coordinator, submodel, transmission
    // and micro-integrator sub-streams are derived from it); it is NOT cached.
    // Throws std::runtime_error if an input fails to load.
    Engine(AOI aoi,
           const std::string& env_path,
           Prng& rng,
           std::chrono::sys_days start_date,
           int32_t max_days = 0,
           SeedingConfig seeding_config = SeedingConfig{},
           const std::string& hosts_path = "",
           const std::string& wind_field_path = "",
           TransmissionParams transmission_params = TransmissionParams{},
           PoolRunOptions pool_options = PoolRunOptions{});

    // Same, with a pre-loaded shared ClimateEngine (multi-rollout runs share
    // the climate across threads). `warmup_bands` integrates the pluvial z
    // causally over that many env-NC bands before the start.
    Engine(AOI aoi,
           std::shared_ptr<ClimateEngine> shared_climate,
           Prng& rng,
           std::chrono::sys_days start_date,
           SeedingConfig seeding_config = SeedingConfig{},
           const std::string& hosts_path = "",
           const std::string& wind_field_path = "",
           TransmissionParams transmission_params = TransmissionParams{},
           int32_t warmup_bands = 0,
           PoolRunOptions pool_options = PoolRunOptions{});

    // Advance the model by one day (see the file header for the order).
    void step();
    /// State API: called each day right after the climate slice is loaded, before anything reads it.
    void set_forcing_hook(std::function<void(int32_t day_index, ClimateEngine&)> hook) { forcing_hook_ = std::move(hook); }

    /// Per-day stats from the most recent step() call.
    const DailyStats& last_day_stats() const { return sub_->last_day_stats(); }

    // Debug instrumentation forwarder (the CLI's --debug-population flag).
    void set_debug_population(bool on) {
        if (sub_) sub_->set_debug_population(on);
    }

    // Write the one-band state COG + sidecar JSON to `path`.
    // `n_rollouts` and `rollout_index` are written into the sidecar so
    // downstream consumers can disambiguate the rollouts of a batch.
    void snapshot(const std::string& path,
                  int32_t year,
                  int32_t month,
                  int32_t seed,
                  int32_t n_rollouts    = 1,
                  int32_t rollout_index = 0);

    // Write the 4-band transmission GeoTIFF + sidecar JSON.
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
    const CoordinatorModel& coordinator() const { return *coord_; }
    CoordinatorModel&       coordinator_mutable()     { return *coord_; }
    const MosquitoSubmodel& submodel()    const { return *sub_; }
    /// Mutable access for the state API (edits; plan abm-state-api P4).
    MosquitoSubmodel&       submodel_mutable()  { return *sub_; }
    PoolRuntime*            pools_mutable()     { return pools_.get(); }
    HumanCompartmentGrid*   human_population_mutable() {
        if (transmission_model_) return &transmission_model_->human_grid_mutable();
        return people_only_.get();
    }

    // Optional host landscape (animal hosts and the human counts of the grid).
    // Nullable: only loaded when --hosts is given. The GIF reads it read-only.
    const HostLandscape*          host_landscape()    const { return host_landscape_.get(); }

    const TransmissionModel* transmission() const { return transmission_model_.get(); }

    /// The individual-pool runtime of the run.
    const PoolRuntime* pools() const { return pools_.get(); }
    /// Writes the pool run metrics (`<stem>_pool_metrics.json`).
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

    // Operational population guard. 0 = disabled; positive value throws in
    // step() when the total adult count exceeds it. Set before calling step().
    void set_max_population(int64_t v) { max_population_ = v; }

    // Threads of the host-seeking flight pass (does not change results).
    void set_flight_threads(int n) { sub_->set_flight_threads(n); }

    // Non-human biting (plan individualization-calibracion-picaduras). The mode
    // starts as `host_seeking.heuristic_mode` of the YAML; the CLI may override
    // it. `approx` needs a registered model q (stage C2): validate_heuristic()
    // throws a clear error without one.
    void set_heuristic_mode(HeuristicMode m) { sub_->set_heuristic_mode(m); }
    void set_round_model(std::shared_ptr<const RoundModel> m) { sub_->set_round_model(std::move(m)); }
    /// Loads the trained model q (a JSON of the calibration package) and registers it. Throws
    /// std::runtime_error unless it was trained for THIS run: the species row, the version of the
    /// cascade (with or without the daily mobility) and the hash of the cascade's parameters must
    /// match (plan section 6, point 10: a trained q is valid for ONE cascade).
    void load_round_model(const std::string& path);
    /// The same, from `<dir>/<species row>.json`.
    void load_round_model_dir(const std::string& dir);
    /// Version of the cascade this run flies (mobility on or off).
    const char* cascade_version() const;
    void set_record_reference(bool on) { sub_->set_record_reference(on); }
    void validate_heuristic() const { sub_->validate_heuristic(); }
    HeuristicMode heuristic_mode() const { return sub_->heuristic_mode(); }
    const SpeciesParams& species_params() const { return species_params_; }
    /// Writes the run manifest of the non-human biting mechanism
    /// (`<stem>_run_manifest.json`): the mode, the model, the cascade version,
    /// the seeds and the counters of the rounds.
    void write_run_manifest(const std::string& path, uint64_t seed) const;
    /// Writes the reference log (one JSON line per female-day) when it was on.
    void write_reference_log(const std::string& path) const;
    int64_t max_population() const { return max_population_; }

private:
    // Shared construction after the climate is loaded (both constructors).
    void init_(uint64_t coord_seed, uint64_t sub_seed, int32_t warmup_bands,
               SeedingConfig seeding_config, const std::string& hosts_path,
               const std::string& wind_field_path, TransmissionParams transmission_params,
               PoolRunOptions pool_options, Prng& rng);
    // SCENARIO seeding (plan 13.3): individuals at metric AOI positions.
    void seed_scenario_population_(const SeedingConfig& cfg, uint64_t sub_seed);
    // Individual people + perception cascade wiring (plan Paso 2a / Paso 5).
    void finish_individuals_(const SeedingConfig& cfg, uint64_t micro_seed);
    // Extract per-cell residential human grid from the loaded HostLandscape
    // (row-major, length h*w). Empty when no landscape is loaded.
    std::vector<float> residential_human_grid() const;
    // Same for the fraction of men per cell (`human_male_fraction`); empty when
    // no landscape is loaded (the people grid then uses the default fraction).
    std::vector<float> residential_male_fraction_grid() const;

    std::unique_ptr<HumanCompartmentGrid>   people_only_;   // people when transmission is off
    AOI                                     aoi_;
    std::shared_ptr<ClimateEngine>          climate_;
    std::unique_ptr<CoordinatorModel>       coord_;
    std::unique_ptr<MosquitoSubmodel>       sub_;
    std::unique_ptr<PoolRuntime>            pools_;
    std::chrono::sys_days                   current_date_;
    std::chrono::sys_days                   start_date_;
    int64_t                                 max_population_ = 0;
    std::function<void(int32_t, ClimateEngine&)> forcing_hook_;
    // Micro-integrator stream (plan 13.4), consumed by the perception cascade.
    Prng                                    micro_rng_;

    // Optional host landscape and wind field.
    std::unique_ptr<HostLandscape>          host_landscape_;
    std::unique_ptr<WindField>              wind_field_;

    // M7.8: active species + params.
    // The species of the run is the `species.default_species` row of the YAML
    // (coluzzii by default); a scenario's config_overrides can change it.
    SpeciesParams species_params_ =
        species_params_for(species_id_from_row_name(load_config().species.default_species));

    // M7.4: SEIR-SEI Transmission Model
    TransmissionParams                      transmission_params_;
    std::unique_ptr<TransmissionModel>      transmission_model_;
    std::string                             foci_log_path_;
};

}  // namespace mal_abm_fast
