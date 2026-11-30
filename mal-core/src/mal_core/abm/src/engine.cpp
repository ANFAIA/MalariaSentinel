// SPDX-License-Identifier: MIT
// engine.cpp — Engine facade implementation.
//
// Mirrors `mal_ghana_sim.abm.AnophelesABM` from the Python engine.
// The facade owns a `ClimateEngine`, a `HabitatEngine`, a
// `CoordinatorModel`, and a `MosquitoSubmodel`, and orchestrates the
// per-day contract:
//
//   step()      — coord.activate_patches + to_dataframe +
//                 sub.advance_day + advance date
//   snapshot()  — build density/suitability grids from the submodel
//                 via the coordinator, then write the 2-band state
//                 COG + sidecar JSON
//
// The CLI in `main.cpp` is the only public caller; tests in
// `tests/test_engine.cpp` exercise the same contract against
// synthetic env COG + habitat gpkg inputs.
#include "engine.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include "prng.hpp"
#include "seeding.hpp"
#include "wire.hpp"

namespace mal_abm_fast {

void Engine::seed_scenario_population_(const SeedingConfig& cfg,
                                       uint64_t sub_seed, int32_t n_patches) {
    if (!cfg.scenario) {
        throw std::runtime_error(
            "Engine: SCENARIO seeding requires a loaded scenario (--scenario)");
    }
    const ScenarioSpec& spec = *cfg.scenario;
    const int32_t H = cells_per_side_h(aoi_);
    const int32_t W = aoi_.cells_per_side();
    const double cell_m = static_cast<double>(aoi_.resolution_m);
    const double width_m = static_cast<double>(W) * cell_m;
    const double height_m = static_cast<double>(H) * cell_m;
    const double m_per_deg_lat = load_config().geodesy.metres_per_deg_lat;

    // Metric (x, y) from the SW corner of the bbox (plan 1) -> grid cell,
    // EPSG:4326 coordinates for the SoA (interim: Paso 5 moves the SoA to
    // metric positions and routes through aoi.hpp), and the registered pid.
    auto locate = [&](double x, double y) -> ScenarioCell {
        if (!(x >= 0.0 && x < width_m && y >= 0.0 && y < height_m)) {
            throw std::runtime_error(
                "scenario position (" + std::to_string(x) + " m, " +
                std::to_string(y) + " m) lies outside the " +
                std::to_string(W) + "x" + std::to_string(H) + " AOI grid");
        }
        ScenarioCell c;
        c.col = static_cast<int32_t>(x / cell_m);
        c.row = H - 1 - static_cast<int32_t>(y / cell_m);
        c.lat = aoi_.south + y / m_per_deg_lat;
        c.lon = aoi_.west + x /
                (m_per_deg_lat * std::cos(c.lat * 3.14159265358979323846 / 180.0));
        c.pid = coord_->register_scenario_cell(c.row, c.col);
        return c;
    };

    // cell_id is the row-major grid index and must agree with (x, y).
    for (const auto& aq : spec.aquatic) {
        if (aq.pool_id >= 0) continue;
        const ScenarioCell c = locate(aq.x, aq.y);
        const int64_t expected = static_cast<int64_t>(c.row) * W + c.col;
        if (aq.cell_id != expected) {
            throw std::runtime_error(
                "scenario '" + spec.id + "': aquatic cohort at (" +
                std::to_string(aq.x) + ", " + std::to_string(aq.y) +
                ") declares cell_id " + std::to_string(aq.cell_id) +
                " but lies in cell " + std::to_string(expected));
        }
    }

    sub_ = std::make_unique<MosquitoSubmodel>(
        n_patches, std::vector<SeedInstruction>{}, sub_seed, overrides_);
    sub_->seed_scenario(spec, locate);

    if (!spec.agents.empty()) {
        const ScenarioCell first = locate(spec.agents.front().x, spec.agents.front().y);
        seeding_patch_.patch_id = first.pid;
        seeding_patch_.row      = first.row;
        seeding_patch_.col      = first.col;
    }
    std::cout << "Engine: SCENARIO '" << spec.id << "' seeded "
              << spec.agents.size() << " agents and " << spec.aquatic.size()
              << " aquatic cohorts\n";
    if (!spec.livestock.empty()) {
        std::cout << "Engine: SCENARIO '" << spec.id << "' declares "
                  << spec.livestock.size()
                  << " livestock; not seeded yet (livestock: Paso 2c)\n";
    }
}

bool Engine::check_pool_route_(const SeedingConfig& cfg) {
    const bool enabled = load_config().pools.enabled;
    if (!enabled && cfg.scenario && cfg.scenario->has_pool_keys()) {
        throw std::runtime_error("scenario '" + cfg.scenario->id +
                                 "' declares pool keys; it needs pools.enabled = true");
    }
    return enabled;
}

std::vector<SeedInstruction> Engine::take_immatures_(std::vector<SeedInstruction>& instructions) {
    std::vector<SeedInstruction> immatures = instructions;
    for (auto& inst : instructions) inst.n_larvae = 0;
    return immatures;
}

void Engine::setup_pools_(const SeedingConfig& cfg, const PoolRunOptions& options,
                          std::vector<SeedInstruction> immatures) {
    pools_ = std::make_unique<PoolRuntime>(aoi_, climate_->h(), climate_->w(), cfg.scenario,
                                           options);
    pools_->set_initial_immatures(std::move(immatures));
    sub_->set_pool_runtime(pools_.get(), coord_->register_all_cells());
    std::cout << "Engine: individual breeding pools on (" << pools_->world().size()
              << " pools)\n";
}

// Individual people and the perception cascade (plan Paso 2a + Paso 5).
// The people live in the transmission model when it exists; otherwise a
// stand-alone population is built (the host-grid counts, or one person per
// cell when there is no host landscape). Declared scenario humans REPLACE the
// host-grid population. The females fly the cascade towards these people:
// there is no other host-search path.
void Engine::finish_individuals_(const SeedingConfig& cfg, uint64_t micro_seed) {
    const ScenarioSpec* spec = cfg.scenario ? cfg.scenario.get() : nullptr;
    HumanCompartmentGrid* grid = nullptr;
    if (transmission_model_) {
        grid = &transmission_model_->human_grid_mutable();
    } else {
        // People always exist: one per cell when there is no host landscape.
        const int32_t h = cells_per_side_h(aoi_);
        const int32_t w = aoi_.cells_per_side();
        std::vector<float> res_h = residential_human_grid();
        if (res_h.empty() || spec) {
            // A scenario declares ALL its people (possibly none); without a
            // host landscape the default is one person per cell.
            res_h.assign(static_cast<size_t>(h) * static_cast<size_t>(w),
                         spec ? 0.0f : 1.0f);
        }
        people_only_ = std::make_unique<HumanCompartmentGrid>();
        people_only_->init(h, w, res_h, 12, 20, 180, false, 0.0,
                           static_cast<double>(aoi_.resolution_m),
                           derive_substream_seed(micro_seed, "human_positions"));
        grid = people_only_.get();
        sub_->set_human_compartment_grid(grid);
    }
    if (grid == nullptr) return;

    if (spec) {
        std::vector<HumanSeed> people;
        people.reserve(spec->humans.size());
        for (const auto& hs : spec->humans) {
            HumanSeed p;
            p.x = hs.x;
            p.y = hs.y;
            p.state = parse_human_state(hs.state);
            p.timer_days = hs.timer_days;
            people.push_back(p);
        }
        grid->set_individuals(people);
        std::cout << "Engine: SCENARIO '" << spec->id << "' seeded "
                  << people.size() << " individual humans\n";
    }
    CascadeParams cp = CascadeParams::for_species(species_params_.id);
    if (spec) {
        for (const auto& [key, value] : spec->overrides) {
            cp.apply_override(key, value);
            std::cout << "Engine: SCENARIO '" << spec->id << "' override " << key << " = " << value << "\n";
        }
    }
    grid->build_spatial_index(cp.co2_activation_radius_m / 4.0);
    sub_->set_cascade(cp, micro_seed);
    std::cout << "Engine: perception cascade on " << grid->n_people()
              << " individual people (spatial index built)\n";
}

Engine::Engine(AOI aoi,
               const std::string& env_path,
               const std::string& habitat_path,
               Prng& rng,
               std::chrono::sys_days start_date,
               int32_t max_days,
               SeedingConfig seeding_config,
               RuntimeOverrides overrides,
               const std::string& hosts_path,
               const std::string& wind_field_path,
               TransmissionParams transmission_params,
               PoolRunOptions pool_options)
    : aoi_(std::move(aoi)),
      current_date_(start_date),
      start_date_(start_date),
      overrides_(overrides) {
    auto climate = std::make_shared<ClimateEngine>();
    try {
        const bool is_nc = env_path.size() >= 3
            && env_path.substr(env_path.size() - 3) == ".nc";
        if (is_nc) {
            climate->load_from_env_nc(env_path, aoi_, max_days);
            if (max_days > 0 && climate->n_days() < max_days) {
                throw std::runtime_error(
                    "Engine: env NC file has " + std::to_string(climate->n_days())
                    + " days but simulation requests " + std::to_string(max_days) + " days");
            }
        } else {
            throw std::runtime_error(
                "Engine: env must be a daily NetCDF (.nc); got '" + env_path
                + "'. The legacy COG/TIF env path was removed — rebuild with "
                "'malariasim ingest' (daily NC).");
        }
    } catch (const std::exception& e) {
        throw std::runtime_error(
            "Engine: ClimateEngine load failed for '" +
            env_path + "': " + e.what());
    }
    climate_ = std::move(climate);

    auto habitat = std::make_unique<HabitatEngine>();
    try {
        habitat->load_from_gpkg(habitat_path, aoi_);
    } catch (const std::exception& e) {
        throw std::runtime_error(
            "Engine: HabitatEngine::load_from_gpkg failed for '" +
            habitat_path + "': " + e.what());
    }
    habitat_ = std::move(habitat);

    // Derive two independent sub-stream seeds from the master Prng.
    // We don't store `rng` as a member — only consume a few draws to
    // extract the seeds. This is what enables per-rollout Prng
    // isolation: the CLI in main.cpp creates a fresh `Prng` per
    // rollout, and the Engine's derived sub-streams are unique to
    // that rollout.
    //
    // The derivation is deterministic: two Engines built from two
    // FRESH Prngs with the same master seed get the same coord + sub
    // seeds (so the parity test stays reproducible). It is NOT
    // idempotent over a shared Prng: a second Engine built from a
    // Prng that has already been used will get different sub-seeds
    // (the Prng state has advanced). The CLI's fresh-Prng-per-rollout
    // pattern avoids this. The order is: peek_state()[0],
    // uniform_double() (advances), peek_state()[0] — so the two
    // seeds are independent draws of the master stream.
    const uint64_t coord_seed = rng.peek_state()[0];
    (void)rng.uniform_double();
    const uint64_t sub_seed   = rng.peek_state()[0];

    // The coordinator owns the AOI copy, the climate / habitat refs,
    // a Prng seeded with the derived coord seed, and the per-day
    // date. The coord Prng is not consumed in daily ops in F1.b but
    // is held as a per-module sub-stream (see prng.hpp).
    const int32_t coord_seed32 = static_cast<int32_t>(coord_seed);
    coord_ = std::make_unique<CoordinatorModel>(
        aoi_, climate_, *habitat_, coord_seed32, current_date_);
    // M7.8 salinity: the coordinator gates patch activation on the
    // species' salinity high-tolerance. Deterministic (no RNG draw).
    coord_->set_salinity_hi_tol_ppt(species_params_.salinity_hi_tol_ppt);

    // The submodel is seeded with the derived sub_seed and the
    // count of pre-existing patches. An empty gpkg is allowed (M2
    // combined, C2: dynamic patches emerge from the pluvial
    // availability response); the submodel's population is then driven by births in
    // those dynamic cells. We log a soft warning here when
    // n_patches == 0 so the CLI output surfaces the case for the
    // test harness.
    const int32_t n_patches = static_cast<int32_t>(habitat_->patches().size());

    // HOST_WEIGHTED seeding needs the host landscape before the
    // submodel is constructed (patch weights come from nearby host
    // abundance). Load it early in that mode; the generic load below
    // then skips because host_landscape_ is already set.
    if (seeding_config.mode == SeedingMode::HOST_WEIGHTED &&
        !hosts_path.empty() && !host_landscape_) {
        host_landscape_ = std::make_unique<HostLandscape>();
        host_landscape_->load_from_nc(hosts_path, aoi_);
        coord_->set_host_landscape(host_landscape_.get());
        std::cout << "Engine: loaded HostLandscape (early, HOST_WEIGHTED "
                  << "seeding) from " << hosts_path << "\n";
    }

    // Stamp the species' host preferences + host-seeking decay scale
    // into the seeding config so HOST_WEIGHTED patch weighting mirrors
    // the runtime host-seeking attraction model.
    seeding_config.host_prefs = HostPrefWeights{
        species_params_.pref_human,
        species_params_.pref_cattle,
        species_params_.pref_goat,
        species_params_.pref_sheep,
        species_params_.pref_wildlife,
    };
    seeding_config.host_weighting_scale_m = static_cast<float>(
        CascadeParams::for_species(species_params_.id).daily_move_capacity_m);

    const bool pool_route = check_pool_route_(seeding_config);
    std::vector<SeedInstruction> pool_immatures;

    if (seeding_config.mode == SeedingMode::UNIFORM) {
        // UNIFORM path: explicit per-patch adult/immature counts over
        // the day-0 union (contract 4.0 — retired init_frac × K_MAX).
        //
        // M7.4.1 fix (kept): seeding covers the day-0 union
        // (pre-existing + urban-persistent), so dynamic patches are
        // colonisable from day 0.
        if (!hosts_path.empty() && !host_landscape_) {
            host_landscape_ = std::make_unique<HostLandscape>();
            host_landscape_->load_from_nc(hosts_path, aoi_);
            coord_->set_host_landscape(host_landscape_.get());
            std::cout << "Engine: loaded HostLandscape (early, UNIFORM "
                      << "seeding) from " << hosts_path << "\n";
        }
        std::vector<SeedInstruction> uniform_instructions;
        if (coord_ != nullptr) {
            uniform_instructions = coord_->build_uniform_seed_instructions(
                seeding_config.n_adults_per_patch,
                seeding_config.n_immatures_per_patch);
        }
        if (pool_route) pool_immatures = take_immatures_(uniform_instructions);
        if (!uniform_instructions.empty()) {
            seeding_patch_.patch_id = uniform_instructions.front().patch_id;
            seeding_patch_.row      = uniform_instructions.front().row;
            seeding_patch_.col      = uniform_instructions.front().col;
            sub_ = std::make_unique<MosquitoSubmodel>(
                n_patches, uniform_instructions,
                sub_seed, overrides_);
            std::cout << "Engine: UNIFORM seeding over "
                      << uniform_instructions.size()
                      << " day-0 union patches (pre-existing + urban "
                      << "persistent baseline), "
                      << seeding_config.n_adults_per_patch << " adults + "
                      << seeding_config.n_immatures_per_patch
                      << " immatures per patch\n";
        } else {
            // Nothing to seed (no candidate patches): empty population,
            // driven by births once dynamic patches appear.
            std::cout << "Engine: UNIFORM seeding: no candidate patches "
                         "— population starts empty\n";
            sub_ = std::make_unique<MosquitoSubmodel>(
                n_patches, std::vector<SeedInstruction>{},
                sub_seed, overrides_);
        }
    } else if (seeding_config.mode == SeedingMode::SCENARIO) {
        seed_scenario_population_(seeding_config, sub_seed, n_patches);
    } else {
        // Detection-based path: ask the coordinator to filter
        // candidate patches by the potential floor and build the
        // per-patch seed instructions, then construct the submodel
        // from the explicit list.
        std::vector<SeedInstruction> instructions =
            coord_->build_seed_instructions(seeding_config);
        if (pool_route) pool_immatures = take_immatures_(instructions);
        if (!instructions.empty()) {
            seeding_patch_.patch_id = instructions.front().patch_id;
            seeding_patch_.row      = instructions.front().row;
            seeding_patch_.col      = instructions.front().col;
        }
        sub_ = std::make_unique<MosquitoSubmodel>(
            n_patches, instructions, sub_seed, overrides_);
    }

    // -- Optional host-seeking components -----------------------------------
    if (!hosts_path.empty() && !host_landscape_) {
        host_landscape_ = std::make_unique<HostLandscape>();
        host_landscape_->load_from_nc(hosts_path, aoi_);
        std::cout << "Engine: loaded HostLandscape from " << hosts_path << "\n";
    }
    if (host_landscape_) coord_->set_host_landscape(host_landscape_.get());
    // Contract v3.0: the per-cell capacity view is filled per-day by
    // update_habitat_day (absolute K); the retired build_K_eff_grid
    // static multiplier is gone.
    // Wire the host landscape (animal hosts) to the submodel.
    if (sub_ && host_landscape_) {
        sub_->set_host_landscape(host_landscape_.get());
    }

    // -- Directed oviposition-site seeking (Plan D) --------------------------
    // Wire the water-vapour/VOC plume kernel so gravid females actively walk
    // toward activated breeding patches instead of relying on the standing-cell
    // fallback (which strands them above dry land with no timer). Kernel
    // values come from oviposition.* in model_constants.yaml.
    if (sub_ && habitat_) {
        sub_->set_habitat_engine(habitat_.get());
        oviposition_seeking_model_ =
            std::make_unique<OvipositionSeekingModel>();
        sub_->set_oviposition_seeking_model(
            oviposition_seeking_model_.get());
        std::cout << "Engine: wired OvipositionSeekingModel "
                     "(directed oviposition walk)\n";
    }

    // -- M7.8 species --------------------------------------------------------
    sub_->set_species(species_params_);
    sub_->cohort_bank_mutable().set_species(species_params_);
    if (pool_route) setup_pools_(seeding_config, pool_options, std::move(pool_immatures));

    // -- Optional wind field (M7.6) -----------------------------------------
    if (!wind_field_path.empty()) {
        wind_field_ = std::make_unique<WindField>();
        try {
            wind_field_->load_from_nc(wind_field_path);
            std::cout << "Engine: loaded WindField from " << wind_field_path
                      << " (" << wind_field_->nlat() << "x"
                      << wind_field_->nlon() << " grid, "
                      << wind_field_->n_times() << " time steps)\n";
        } catch (const std::exception& e) {
            throw std::runtime_error(
                "Engine: WindField load failed for '" +
                wind_field_path + "': " + e.what());
        }
        sub_->set_wind_field(wind_field_.get());
    }

    // -- M7.4 SEIR-SEI Transmission Model -----------------------------------
    transmission_params_ = transmission_params;
    if (transmission_params_.enabled) {
        const int32_t h = cells_per_side_h(aoi_);
        const int32_t w = aoi_.cells_per_side();
        std::vector<float> res_h = residential_human_grid();
        if (res_h.empty()) {
            res_h.assign(static_cast<size_t>(h) * static_cast<size_t>(w), 1.0f);
        }

        const uint64_t trans_seed = rng.peek_state()[0];
        (void)rng.uniform_double();

        transmission_model_ = std::make_unique<TransmissionModel>();
        transmission_model_->init(
            h, w, res_h, transmission_params_, trans_seed,
            static_cast<double>(aoi_.resolution_m));

        if (transmission_params_.initial_vector_infected_frac > 0.0) {
            transmission_model_->seed_vector_infections(
                sub_->soa_mutable(),
                transmission_params_.initial_vector_infected_frac);
        }

        sub_->set_human_compartment_grid(&transmission_model_->human_grid());
        sub_->set_transmission_params(&transmission_model_->params());
        std::cout << "Engine: initialized TransmissionModel (SEIR-SEI)\n";
    }

    // Micro-integrator sub-stream (plan 13.4): drawn after every other
    // sub-stream so their seeds are unchanged; consumed from Paso 5.
    const uint64_t micro_seed = rng.peek_state()[0];
    (void)rng.uniform_double();
    micro_rng_.seed(micro_seed);
    finish_individuals_(seeding_config, micro_seed);
}

Engine::Engine(AOI aoi,
               std::shared_ptr<ClimateEngine> shared_climate,
               const std::string& habitat_path,
               Prng& rng,
               std::chrono::sys_days start_date,
               SeedingConfig seeding_config,
               RuntimeOverrides overrides,
               const std::string& hosts_path,
               const std::string& wind_field_path,
               TransmissionParams transmission_params,
               int32_t warmup_bands,
               PoolRunOptions pool_options)
    : aoi_(std::move(aoi)),
      climate_(std::move(shared_climate)),
      current_date_(start_date),
      start_date_(start_date),
      overrides_(overrides) {
    // Skip climate loading - use the shared one

    auto habitat = std::make_unique<HabitatEngine>();
    try {
        habitat->load_from_gpkg(habitat_path, aoi_);
    } catch (const std::exception& e) {
        throw std::runtime_error(
            "Engine: HabitatEngine::load_from_gpkg failed for '" +
            habitat_path + "': " + e.what());
    }
    habitat_ = std::move(habitat);

    // Derive two independent sub-stream seeds from the master Prng.
    const uint64_t coord_seed = rng.peek_state()[0];
    (void)rng.uniform_double();
    const uint64_t sub_seed   = rng.peek_state()[0];

    const int32_t coord_seed32 = static_cast<int32_t>(coord_seed);
    coord_ = std::make_unique<CoordinatorModel>(
        aoi_, climate_, *habitat_, coord_seed32, current_date_);
    // M7.8 salinity: gate patch activation on the species' salinity
    // high-tolerance. Deterministic (no RNG draw).
    coord_->set_salinity_hi_tol_ppt(species_params_.salinity_hi_tol_ppt);
    // Contract v3.0 warm-up: integrate pluvial z causally over the
    // env-NC bands before the simulation start (opt-in via
    // --warmup-bands; 0 = cold start z=0, legacy band-0 semantics).
    if (warmup_bands > 0) {
        coord_->warm_up_pluvial(warmup_bands);
        std::cout << "Engine: warm-up integrated pluvial z over "
                  << warmup_bands << " nc bands before start\n";
    }

    const int32_t n_patches = static_cast<int32_t>(habitat_->patches().size());

    // HOST_WEIGHTED seeding needs the host landscape before the
    // submodel is constructed (patch weights come from nearby host
    // abundance). Load it early in that mode; the generic load below
    // then skips because host_landscape_ is already set.
    if (seeding_config.mode == SeedingMode::HOST_WEIGHTED &&
        !hosts_path.empty() && !host_landscape_) {
        host_landscape_ = std::make_unique<HostLandscape>();
        host_landscape_->load_from_nc(hosts_path, aoi_);
        coord_->set_host_landscape(host_landscape_.get());
        std::cout << "Engine: loaded HostLandscape (early, HOST_WEIGHTED "
                  << "seeding) from " << hosts_path << "\n";
    }

    // Stamp the species' host preferences + host-seeking decay scale
    // into the seeding config so HOST_WEIGHTED patch weighting mirrors
    // the runtime host-seeking attraction model.
    seeding_config.host_prefs = HostPrefWeights{
        species_params_.pref_human,
        species_params_.pref_cattle,
        species_params_.pref_goat,
        species_params_.pref_sheep,
        species_params_.pref_wildlife,
    };
    seeding_config.host_weighting_scale_m = static_cast<float>(
        CascadeParams::for_species(species_params_.id).daily_move_capacity_m);

    const bool pool_route = check_pool_route_(seeding_config);
    std::vector<SeedInstruction> pool_immatures;

    if (seeding_config.mode == SeedingMode::UNIFORM) {
        // UNIFORM path: explicit per-patch adult/immature counts over
        // the day-0 union (contract 4.0 — retired init_frac × K_MAX).
        if (!hosts_path.empty() && !host_landscape_) {
            host_landscape_ = std::make_unique<HostLandscape>();
            host_landscape_->load_from_nc(hosts_path, aoi_);
            coord_->set_host_landscape(host_landscape_.get());
            std::cout << "Engine: loaded HostLandscape (early, UNIFORM "
                      << "seeding) from " << hosts_path << "\n";
        }
        std::vector<SeedInstruction> uniform_instructions;
        if (coord_ != nullptr) {
            uniform_instructions = coord_->build_uniform_seed_instructions(
                seeding_config.n_adults_per_patch,
                seeding_config.n_immatures_per_patch);
        }
        if (pool_route) pool_immatures = take_immatures_(uniform_instructions);
        if (!uniform_instructions.empty()) {
            seeding_patch_.patch_id = uniform_instructions.front().patch_id;
            seeding_patch_.row      = uniform_instructions.front().row;
            seeding_patch_.col      = uniform_instructions.front().col;
            sub_ = std::make_unique<MosquitoSubmodel>(
                n_patches, uniform_instructions,
                sub_seed, overrides_);
            std::cout << "Engine: UNIFORM seeding over "
                      << uniform_instructions.size()
                      << " day-0 union patches (pre-existing + urban "
                      << "persistent baseline), "
                      << seeding_config.n_adults_per_patch << " adults + "
                      << seeding_config.n_immatures_per_patch
                      << " immatures per patch\n";
        } else {
            std::cout << "Engine: UNIFORM seeding: no candidate patches "
                         "— population starts empty\n";
            sub_ = std::make_unique<MosquitoSubmodel>(
                n_patches, std::vector<SeedInstruction>{},
                sub_seed, overrides_);
        }
    } else if (seeding_config.mode == SeedingMode::SCENARIO) {
        seed_scenario_population_(seeding_config, sub_seed, n_patches);
    } else {
        std::vector<SeedInstruction> instructions =
            coord_->build_seed_instructions(seeding_config);
        if (pool_route) pool_immatures = take_immatures_(instructions);
        if (!instructions.empty()) {
            seeding_patch_.patch_id = instructions.front().patch_id;
            seeding_patch_.row      = instructions.front().row;
            seeding_patch_.col      = instructions.front().col;
        }
        sub_ = std::make_unique<MosquitoSubmodel>(
            n_patches, instructions, sub_seed, overrides_);
    }

    // -- Optional host-seeking components -----------------------------------
    if (!hosts_path.empty() && !host_landscape_) {
        host_landscape_ = std::make_unique<HostLandscape>();
        host_landscape_->load_from_nc(hosts_path, aoi_);
        std::cout << "Engine: loaded HostLandscape from " << hosts_path << "\n";
    }
    if (host_landscape_) coord_->set_host_landscape(host_landscape_.get());
    // Contract v3.0: the per-cell capacity view is filled per-day by
    // update_habitat_day (absolute K); the retired build_K_eff_grid
    // static multiplier is gone.
    // Wire the host landscape (animal hosts) to the submodel.
    if (sub_ && host_landscape_) {
        sub_->set_host_landscape(host_landscape_.get());
    }

    // -- Directed oviposition-site seeking (Plan D) --------------------------
    // Wire the water-vapour/VOC plume kernel so gravid females actively walk
    // toward activated breeding patches instead of relying on the standing-cell
    // fallback (which strands them above dry land with no timer). Kernel
    // values come from oviposition.* in model_constants.yaml.
    if (sub_ && habitat_) {
        sub_->set_habitat_engine(habitat_.get());
        oviposition_seeking_model_ =
            std::make_unique<OvipositionSeekingModel>();
        sub_->set_oviposition_seeking_model(
            oviposition_seeking_model_.get());
        std::cout << "Engine: wired OvipositionSeekingModel "
                     "(directed oviposition walk)\n";
    }

    // -- M7.8 species --------------------------------------------------------
    sub_->set_species(species_params_);
    sub_->cohort_bank_mutable().set_species(species_params_);
    if (pool_route) setup_pools_(seeding_config, pool_options, std::move(pool_immatures));

    // -- Optional wind field (M7.6) -----------------------------------------
    if (!wind_field_path.empty()) {
        wind_field_ = std::make_unique<WindField>();
        try {
            wind_field_->load_from_nc(wind_field_path);
            std::cout << "Engine: loaded WindField from " << wind_field_path
                      << " (" << wind_field_->nlat() << "x"
                      << wind_field_->nlon() << " grid, "
                      << wind_field_->n_times() << " time steps)\n";
        } catch (const std::exception& e) {
            throw std::runtime_error(
                "Engine: WindField load failed for '" +
                wind_field_path + "': " + e.what());
        }
        sub_->set_wind_field(wind_field_.get());
    }

    // -- M7.4 SEIR-SEI Transmission Model -----------------------------------
    transmission_params_ = transmission_params;
    if (transmission_params_.enabled) {
        const int32_t h = cells_per_side_h(aoi_);
        const int32_t w = aoi_.cells_per_side();
        std::vector<float> res_h = residential_human_grid();
        if (res_h.empty()) {
            res_h.assign(static_cast<size_t>(h) * static_cast<size_t>(w), 1.0f);
        }

        const uint64_t trans_seed = rng.peek_state()[0];
        (void)rng.uniform_double();

        transmission_model_ = std::make_unique<TransmissionModel>();
        transmission_model_->init(
            h, w, res_h, transmission_params_, trans_seed,
            static_cast<double>(aoi_.resolution_m));

        if (transmission_params_.initial_vector_infected_frac > 0.0) {
            transmission_model_->seed_vector_infections(
                sub_->soa_mutable(),
                transmission_params_.initial_vector_infected_frac);
        }

        sub_->set_human_compartment_grid(&transmission_model_->human_grid());
        sub_->set_transmission_params(&transmission_model_->params());
        std::cout << "Engine: initialized TransmissionModel (SEIR-SEI)\n";
    }

    // Micro-integrator sub-stream (plan 13.4): drawn after every other
    // sub-stream so their seeds are unchanged; consumed from Paso 5.
    const uint64_t micro_seed = rng.peek_state()[0];
    (void)rng.uniform_double();
    micro_rng_.seed(micro_seed);
    finish_individuals_(seeding_config, micro_seed);
}

void Engine::step() {
    const int32_t day_index = static_cast<int32_t>(
        (current_date_ - start_date_).count());
    coord_->set_climate_day(day_index);

    // Contract v3.0: advance the pluvial state z + per-cell accuracy S
    // and absolute capacity K with today's rainfall (replaces
    // activate_patches + build_K_eff_grid from the retired pool model).
    // Pool route: the scenario rain (series or sample) forces z and the rain loss.
    if (pools_) {
        coord_->update_habitat_day(0.0f, &pools_->day_rain(day_index, climate_->rain_daily()));
    } else {
        coord_->update_habitat_day();
    }

    coord_->to_dataframe();
    // TP section 8, steps 1-2: today's forcing and water state of every pool.
    if (pools_) {
        pools_->begin_day(day_index, climate_->temp_d(), climate_->salinity(), coord_->z());
    }

    // 3. Submodel advances one day using the cached per-patch
    //    state. This calls the 5 per-day ops in order (larva
    //    mortality, growth, EIP, dispersal, birth).
    // M7.6: set current month/DayIndex for wind migration.
    if (wind_field_) {
        const auto ymd = std::chrono::year_month_day{current_date_};
        sub_->set_current_month(static_cast<int>(unsigned{ymd.month()}));
        sub_->set_current_hour(load_config().dispersal.flight_hour);
        sub_->set_current_day_index(day_index);
    }
    sub_->advance_day(aoi_, coord_->patch_states_today());
    if (pools_) pools_->end_day(day_index);

    // 3b. Transmission step (M7.4/M7.4.1): advance vector EIP, human infections, and record stats
    if (transmission_model_ && transmission_model_->is_enabled()) {
        const DensityGrid current_density = coord_->aggregate_density(*sub_);
        transmission_model_->check_and_trigger_outbreak(
            day_index, current_density.data);
        if (transmission_model_->outbreak_triggered() &&
            !foci_log_path_.empty()) {
            transmission_model_->write_foci_log(foci_log_path_);
        }
        transmission_model_->advance_vector_eip(
            sub_->soa_mutable(), *climate_, coord_->patch_states_today(), aoi_);
        transmission_model_->advance_human_transmission(
            sub_->bite_ledger_mutable(), aoi_);
        transmission_model_->record_daily_stats(
            day_index, sub_->soa(), sub_->bite_ledger());
    }

    // Divergence checks
    const int64_t n = sub_->total_agents();
    if (n < 0) {
        throw std::runtime_error(
            "Engine::step: population is negative (" +
            std::to_string(n) + ")");
    }

    // Operational guard (plan 03-retirada-k-max): explicit, independent
    // of habitat or cell count. 0 = disabled; positive = hard error.
    if (max_population_ > 0 && n > max_population_) {
        throw std::runtime_error(
            "Engine::step: population " + std::to_string(n) +
            " exceeds --max-population " +
            std::to_string(max_population_) +
            " — aborting (operational guard, not a biological capacity)");
    }

    // 4. Advance the simulation date by one day. Mirrors
    //    `AnophelesABM.step()` step 5 in the Python engine.
    coord_->current_date() += std::chrono::days{1};
    current_date_ = coord_->current_date();
}

void Engine::snapshot(const std::string& path,
                      int32_t year,
                      int32_t month,
                      int32_t seed,
                      int32_t n_rollouts,
                      int32_t rollout_index) {
    // Build the (H, W) adult count grids (raw per-cell adult counts,
    // contract 4.0 — no capacity normalization) from the submodel, then
    // delegate to the coordinator's writer. The coordinator handles
    // the StateCogMetadata construction and calls
    // write_state_cog + write_state_sidecar.
    //
    // F1.c: n_rollouts / rollout_index are propagated to the sidecar
    // so each rollout's COG is self-describing.
    const DensityGrid density =
        coord_->aggregate_density(*sub_);
    const SuitabilityGrid suit =
        coord_->suitability_grid(*sub_);

    // NaN guards
    for (size_t i = 0; i < density.data.size(); ++i) {
        if (std::isnan(density.data[i])) {
            throw std::runtime_error(
                "Engine::snapshot: NaN in density grid at index " +
                std::to_string(i));
        }
    }
    for (size_t i = 0; i < suit.data.size(); ++i) {
        if (std::isnan(suit.data[i])) {
            throw std::runtime_error(
                "Engine::snapshot: NaN in suitability grid at index " +
                std::to_string(i));
        }
    }

    coord_->write_state_cog(path, density, suit, year, month, seed,
                            n_rollouts, rollout_index);

    // Write aquatic cohort diagnostics to a separate JSON file.
    // The diagnostic file is placed next to the state COG with
    // suffix "_aquatic.json".
    if (sub_) {
        const int32_t day_index = static_cast<int32_t>(
            (current_date_ - start_date_).count());
        std::string diag_path = path;
        // Replace .tif with _aquatic.json
        const std::string tif_ext = ".tif";
        if (diag_path.size() >= tif_ext.size() &&
            diag_path.substr(diag_path.size() - tif_ext.size()) == tif_ext) {
            diag_path = diag_path.substr(0, diag_path.size() - tif_ext.size());
        }
        diag_path += "_aquatic.json";
        if (pools_) {
            pools_->bank().write_diagnostics(diag_path, day_index);
        } else {
            sub_->cohort_bank().write_diagnostics(diag_path, day_index);
        }
    }
}

void Engine::snapshot_transmission(const std::string& path,
                                   int32_t year,
                                   int32_t month,
                                   int32_t day,
                                   int32_t seed,
                                   int32_t n_rollouts,
                                   int32_t rollout_index) {
    if (!transmission_model_ || !transmission_model_->is_enabled()) return;

    TransmissionCogMetadata meta;
    meta.crs = aoi_.crs;
    const int32_t W_aoi = aoi_.cells_per_side();
    const int32_t H_aoi = cells_per_side_h(aoi_);
    const double safe_w = (W_aoi > 0) ? static_cast<double>(W_aoi) : 1.0;
    const double safe_h = (H_aoi > 0) ? static_cast<double>(H_aoi) : 1.0;
    const double pixel_w = (aoi_.east - aoi_.west) / safe_w;
    const double pixel_h = (aoi_.north - aoi_.south) / safe_h;
    meta.transform = {pixel_w, 0.0, aoi_.west, 0.0, -pixel_h, aoi_.north};
    meta.aoi_slug = aoi_.slug;
    meta.scale = aoi_.scale;
    meta.year = year;
    meta.month = month;
    meta.day = day;
    meta.seed = seed;
    meta.n_rollouts = n_rollouts;
    meta.rollout_index = rollout_index;
    meta.h = H_aoi;
    meta.w = W_aoi;
    meta.stats = transmission_model_->last_day_stats();

    write_transmission_cog(
        path,
        transmission_model_->human_grid(),
        TransmissionModel::infectious_pressure_from_ledger(
            sub_->bite_ledger(), transmission_model_->human_grid().h(),
            transmission_model_->human_grid().w()),
        transmission_params_.focus_threshold,
        meta);
    write_transmission_sidecar(path, meta);
}

int64_t Engine::total_agents() const {
    return sub_ ? sub_->total_agents() : 0;
}

std::vector<float> Engine::residential_human_grid() const {
    std::vector<float> out;
    if (!host_landscape_) return out;
    const int32_t h = host_landscape_->h();
    const int32_t w = host_landscape_->w();
    out.reserve(static_cast<size_t>(h) * static_cast<size_t>(w));
    for (int32_t r = 0; r < h; ++r) {
        for (int32_t c = 0; c < w; ++c) {
            out.push_back(host_landscape_->at(r, c).humans_present);
        }
    }
    return out;
}

std::vector<float> Engine::residential_livestock_grid() const {
    std::vector<float> out;
    if (!host_landscape_) return out;
    const int32_t h = host_landscape_->h();
    const int32_t w = host_landscape_->w();
    out.reserve(static_cast<size_t>(h) * static_cast<size_t>(w));
    for (int32_t r = 0; r < h; ++r) {
        for (int32_t c = 0; c < w; ++c) {
            const auto cell = host_landscape_->at(r, c);
            // Livestock = cattle + goats + sheep + pigs + chickens.
            out.push_back(cell.cattle_present + cell.goats_present +
                          cell.sheep_present + cell.pigs_present +
                          cell.chickens_present);
        }
    }
    return out;
}

}  // namespace mal_abm_fast
