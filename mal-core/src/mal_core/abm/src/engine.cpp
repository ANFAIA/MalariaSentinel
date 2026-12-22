// SPDX-License-Identifier: MIT
// engine.cpp — Engine facade implementation (pool route, contract 5.0).
//
// The facade owns a `ClimateEngine`, a `CoordinatorModel`, the `PoolRuntime`
// (individual breeding pools) and a `MosquitoSubmodel` (adults), and runs the
// per-day order of TP section 8 (see engine.hpp).
#include "engine.hpp"
#include "env_reader.hpp"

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

#include <fstream>

#include <nlohmann/json.hpp>

#include "prng.hpp"
#include "seeding.hpp"
#include "wire.hpp"

namespace mal_abm_fast {

namespace {

// Candidate cells of the run: every grid cell that holds at least one pool,
// in ascending row-major order (deterministic for the seeding draws).
std::vector<CellRowCol> pool_cells(const IPoolWorld& world, int32_t h, int32_t w) {
    const size_t n = static_cast<size_t>(h) * static_cast<size_t>(w);
    std::vector<uint8_t> has(n, 0);
    for (size_t i = 0; i < world.size(); ++i) {
        const uint32_t cell = world.pool(static_cast<uint32_t>(i)).cell;
        if (cell < n) has[cell] = 1;
    }
    std::vector<CellRowCol> out;
    for (size_t idx = 0; idx < n; ++idx) {
        if (!has[idx]) continue;
        out.emplace_back(static_cast<int32_t>(idx / static_cast<size_t>(w)),
                         static_cast<int32_t>(idx % static_cast<size_t>(w)));
    }
    return out;
}

}  // namespace

void Engine::seed_scenario_population_(const SeedingConfig& cfg, uint64_t sub_seed) {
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
    const double m_per_deg_lat = kMetresPerDegLat();

    // Metric (x, y) from the SW corner of the bbox (plan 1) -> grid cell and
    // EPSG:4326 coordinates for the SoA.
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
        return c;
    };

    sub_ = std::make_unique<MosquitoSubmodel>(std::vector<SeedInstruction>{}, sub_seed);
    sub_->seed_scenario(spec, locate);

    std::cout << "Engine: SCENARIO '" << spec.id << "' seeded "
              << spec.agents.size() << " agents and " << spec.aquatic.size()
              << " aquatic cohorts (pools)\n";
    if (!spec.livestock.empty()) {
        std::cout << "Engine: SCENARIO '" << spec.id << "' declares "
                  << spec.livestock.size()
                  << " livestock; not seeded yet (livestock: Paso 2c)\n";
    }
}

// Individual people + perception cascade wiring. Without a scenario the default
// is one person per cell (or the residential human grid of the host landscape);
// a scenario declares ALL its people (possibly none).
void Engine::finish_individuals_(const SeedingConfig& cfg, uint64_t micro_seed) {
    const ScenarioSpec* spec = cfg.scenario ? cfg.scenario.get() : nullptr;
    HumanCompartmentGrid* grid = nullptr;
    if (transmission_model_) {
        grid = &transmission_model_->human_grid_mutable();
    } else {
        const int32_t h = cells_per_side_h(aoi_);
        const int32_t w = aoi_.cells_per_side();
        std::vector<float> res_h = residential_human_grid();
        if (res_h.empty() || spec) {
            res_h.assign(static_cast<size_t>(h) * static_cast<size_t>(w),
                         spec ? 0.0f : 1.0f);
        }
        people_only_ = std::make_unique<HumanCompartmentGrid>();
        people_only_->init(h, w, res_h, 12, 20, 180, false, 0.0,
                           static_cast<double>(aoi_.resolution_m),
                           derive_substream_seed(micro_seed, "human_positions"),
                           residential_male_fraction_grid());
        grid = people_only_.get();
        sub_->set_human_compartment_grid(grid);
    }
    if (grid == nullptr) return;

    // Daily mobility (Paso 2d, F1): sets the sex of the people. With the default
    // configuration (mobility off) the run is unchanged. The position per phase is read
    // by the spatial index and by the bite events; `indoor_mask` is filled at each flight,
    // but no rule reads it yet.
    grid->set_mobility(make_mobility_config(load_config().mobility));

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

void Engine::init_(uint64_t coord_seed, uint64_t sub_seed, int32_t warmup_bands,
                   SeedingConfig seeding_config, const std::string& hosts_path,
                   const std::string& wind_field_path, TransmissionParams transmission_params,
                   PoolRunOptions pool_options, Prng& rng) {
    // The coordinator owns the AOI geometry, the climate, the pluvial state z
    // and the seeding planners.
    coord_ = std::make_unique<CoordinatorModel>(
        aoi_, climate_, static_cast<int32_t>(coord_seed), current_date_);
    // Causal warm-up of the pluvial state over the env-NC bands before the start.
    if (warmup_bands > 0) {
        coord_->warm_up_pluvial(warmup_bands);
        std::cout << "Engine: warm-up integrated pluvial z over "
                  << warmup_bands << " nc bands before start\n";
    }

    // The host landscape is needed before seeding (HOST_WEIGHTED scores the
    // candidate cells by nearby hosts) and by the perception cascade.
    if (!hosts_path.empty()) {
        host_landscape_ = std::make_unique<HostLandscape>();
        host_landscape_->load_from_nc(hosts_path, aoi_);
        coord_->set_host_landscape(host_landscape_.get());
        std::cout << "Engine: loaded HostLandscape from " << hosts_path << "\n";
    }

    // Stamp the species' host preferences + host-seeking decay scale into the
    // seeding config so HOST_WEIGHTED mirrors the runtime host-seeking model.
    seeding_config.host_prefs = HostPrefWeights{
        species_params_.pref_human,
        species_params_.pref_cattle,
        species_params_.pref_goat,
        species_params_.pref_sheep,
        species_params_.pref_wildlife,
    };
    seeding_config.host_weighting_scale_m = static_cast<float>(
        CascadeParams::for_species(species_params_.id).daily_move_capacity_m);

    // -- Individual breeding pools (plan charcas-individuales). Built before the
    // seeding: the candidate cells of the seeding are the cells that hold a pool.
    const int32_t H = climate_->h();
    const int32_t W = climate_->w();
    if (H > 32767 || W > 32767) {   // the mosquito state keeps 16-bit cell indices
        throw std::runtime_error("grid of " + std::to_string(W) + "x" + std::to_string(H) +
                                 " cells exceeds 32767 per side");
    }
    pools_ = std::make_unique<PoolRuntime>(aoi_, H, W, seeding_config.scenario, pool_options);
    const std::vector<CellRowCol> candidates = pool_cells(pools_->world(), H, W);

    // -- Seeding: adults in the candidate cells, immatures into their pools.
    std::vector<SeedInstruction> plan;
    if (seeding_config.mode == SeedingMode::SCENARIO) {
        seed_scenario_population_(seeding_config, sub_seed);
    } else {
        if (seeding_config.mode == SeedingMode::UNIFORM) {
            plan = coord_->build_uniform_seed_instructions(
                seeding_config.n_adults_per_patch,
                seeding_config.n_immatures_per_patch, candidates);
            std::cout << "Engine: UNIFORM seeding over " << plan.size()
                      << " candidate cells (cells with a pool), "
                      << seeding_config.n_adults_per_patch << " adults + "
                      << seeding_config.n_immatures_per_patch
                      << " immatures per cell\n";
        } else {
            plan = coord_->build_seed_instructions(seeding_config, candidates);
        }
        // The submodel seeds the adults; the immatures go to the pools of the cell.
        sub_ = std::make_unique<MosquitoSubmodel>(plan, sub_seed);
        pools_->set_initial_immatures(plan);
    }
    sub_->set_pool_runtime(pools_.get());
    std::cout << "Engine: individual breeding pools on (" << pools_->world().size()
              << " pools in " << candidates.size() << " cells)\n";

    // Host landscape wiring for the cascade / host-seeking.
    if (host_landscape_) {
        sub_->set_host_landscape(host_landscape_.get());
    }

    sub_->set_species(species_params_);
    // Phase 1 of the non-human bites: the mode of the YAML (the CLI may override
    // it afterwards). An invalid value is already refused by the config loader.
    sub_->set_heuristic_mode(parse_heuristic_mode(load_config().host_seeking.heuristic_mode));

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
        wind_field_->set_simulation_start(static_cast<int64_t>(start_date_.time_since_epoch().count()));
        if (wind_field_->has_calendar()) {
            const int64_t off = static_cast<int64_t>(start_date_.time_since_epoch().count()) -
                                wind_field_->first_day_epoch();
            if (off < 0 || off >= wind_field_->n_days()) {
                std::cout << "Engine: WARNING wind file starts "
                          << wind_field_->first_day_epoch() << " (days since epoch) and covers "
                          << wind_field_->n_days() << " days; the run starts outside it, wind is zero there\n";
            }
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
            static_cast<double>(aoi_.resolution_m),
            residential_male_fraction_grid());

        if (transmission_params_.initial_vector_infected_frac > 0.0) {
            transmission_model_->seed_vector_infections(
                sub_->soa_mutable(),
                transmission_params_.initial_vector_infected_frac);
        }

        sub_->set_human_compartment_grid(&transmission_model_->human_grid_mutable());
        sub_->set_transmission_params(&transmission_model_->params());
        std::cout << "Engine: initialized TransmissionModel (SEIR-SEI)\n";
    }

    // Micro-integrator sub-stream (plan 13.4): drawn after every other
    // sub-stream so their seeds are unchanged; consumed by the cascade.
    const uint64_t micro_seed = rng.peek_state()[0];
    (void)rng.uniform_double();
    micro_rng_.seed(micro_seed);
    // Paso 8: the static swarm-site field, resolved once and cached by the coordinator.
    coord_->load_swarm_field(
        seeding_config.swarm_sites_path,
        seeding_config.scenario ? seeding_config.scenario->swarm_sites
                                : std::vector<SwarmSite>{});
    coord_->set_swarm_recipe(seeding_config.swarm_recipe);
    sub_->set_swarm_field(coord_->swarm_field(),
                          derive_substream_seed(micro_seed, "swarm_mating"));
    finish_individuals_(seeding_config, micro_seed);
}

Engine::Engine(AOI aoi,
               const std::string& env_path,
               Prng& rng,
               std::chrono::sys_days start_date,
               int32_t max_days,
               SeedingConfig seeding_config,
               const std::string& hosts_path,
               const std::string& wind_field_path,
               TransmissionParams transmission_params,
               PoolRunOptions pool_options)
    : aoi_(std::move(aoi)),
      current_date_(start_date),
      start_date_(start_date) {
    auto climate = std::make_shared<ClimateEngine>();
    try {
        const bool is_nc = env_path.size() >= 3
            && env_path.substr(env_path.size() - 3) == ".nc";
        if (is_nc) {
            // The band of day 1 is the env band dated start_date (see start_band_offset).
            const env_reader::EnvTime env_time = env_reader::read_env_time(env_path);
            const int32_t offset =
                env_reader::start_band_offset(env_time, start_date, max_days, env_path);
            climate->load_from_env_nc(env_path, aoi_, max_days > 0 ? offset + max_days : 0);
            if (max_days > 0 && climate->n_days() < offset + max_days) {
                throw std::runtime_error(
                    "Engine: env NC file has " + std::to_string(climate->n_days())
                    + " days but simulation requests " + std::to_string(offset + max_days)
                    + " days from band " + std::to_string(offset));
            }
            climate->set_base_day(offset);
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

    // Derive two independent sub-stream seeds from the master Prng. We don't
    // store `rng` as a member — only consume a few draws to extract the seeds.
    // The order is: peek_state()[0], uniform_double() (advances), peek_state()[0].
    const uint64_t coord_seed = rng.peek_state()[0];
    (void)rng.uniform_double();
    const uint64_t sub_seed   = rng.peek_state()[0];

    init_(coord_seed, sub_seed, 0, std::move(seeding_config), hosts_path,
          wind_field_path, std::move(transmission_params), std::move(pool_options), rng);
}

Engine::Engine(AOI aoi,
               std::shared_ptr<ClimateEngine> shared_climate,
               Prng& rng,
               std::chrono::sys_days start_date,
               SeedingConfig seeding_config,
               const std::string& hosts_path,
               const std::string& wind_field_path,
               TransmissionParams transmission_params,
               int32_t warmup_bands,
               PoolRunOptions pool_options)
    : aoi_(std::move(aoi)),
      climate_(std::move(shared_climate)),
      current_date_(start_date),
      start_date_(start_date) {
    if (!climate_) {
        throw std::runtime_error("Engine: null shared climate engine");
    }
    // Derive two independent sub-stream seeds from the master Prng.
    const uint64_t coord_seed = rng.peek_state()[0];
    (void)rng.uniform_double();
    const uint64_t sub_seed   = rng.peek_state()[0];

    init_(coord_seed, sub_seed, warmup_bands, std::move(seeding_config), hosts_path,
          wind_field_path, std::move(transmission_params), std::move(pool_options), rng);
}

void Engine::step() {
    const int32_t day_index = static_cast<int32_t>(
        (current_date_ - start_date_).count());
    coord_->set_climate_day(day_index);
    if (forcing_hook_) forcing_hook_(day_index, *climate_);

    // The pluvial state z advances with today's rainfall. The scenario rain
    // (series or sample) replaces the climate rain when declared.
    coord_->update_habitat_day(0.0f, &pools_->day_rain(day_index, climate_->rain_daily()));

    // TP section 8, steps 1-2: today's forcing and water state of every pool.
    pools_->begin_day(day_index, climate_->temp_d(), climate_->salinity(), coord_->z());

    // M7.6: set current month/DayIndex for wind migration.
    if (wind_field_) {
        const auto ymd = std::chrono::year_month_day{current_date_};
        sub_->set_current_month(static_cast<int>(unsigned{ymd.month()}));
        sub_->set_current_hour(load_config().dispersal.flight_hour);
        sub_->set_current_day_index(day_index);
    }
    // TP section 8, steps 3-8: the aquatic bank, emergence, the females, the arrivals.
    sub_->set_emerge_day_stamp(day_index + 1);   // born_day of the adults that emerge today
    sub_->advance_day(aoi_);
    pools_->end_day(day_index);

    // 3b. Transmission step (M7.4/M7.4.1): advance vector EIP, human infections, and record stats
    if (transmission_model_ && transmission_model_->is_enabled()) {
        const DensityGrid current_density = coord_->adult_cell_grid(*sub_);
        transmission_model_->check_and_trigger_outbreak(
            day_index, current_density.data);
        if (transmission_model_->outbreak_triggered() &&
            !foci_log_path_.empty()) {
            transmission_model_->write_foci_log(foci_log_path_);
        }
        transmission_model_->advance_vector_eip(
            sub_->soa_mutable(), *climate_, aoi_);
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

    // Operational guard: explicit, independent of habitat or cell count.
    // 0 = disabled; positive = hard error.
    if (max_population_ > 0 && n > max_population_) {
        throw std::runtime_error(
            "Engine::step: population " + std::to_string(n) +
            " exceeds --max-population " +
            std::to_string(max_population_) +
            " — aborting (operational guard, not a biological capacity)");
    }

    // 4. Advance the simulation date by one day.
    coord_->current_date() += std::chrono::days{1};
    current_date_ = coord_->current_date();
}

void Engine::snapshot(const std::string& path,
                      int32_t year,
                      int32_t month,
                      int32_t seed,
                      int32_t n_rollouts,
                      int32_t rollout_index) {
    // The one band of the state COG: raw per-cell adult counts at their current
    // position (contract 5.0, `adult_cell_count`).
    const DensityGrid grid = coord_->adult_cell_grid(*sub_);
    for (size_t i = 0; i < grid.data.size(); ++i) {
        if (std::isnan(grid.data[i])) {
            throw std::runtime_error(
                "Engine::snapshot: NaN in the adult grid at index " +
                std::to_string(i));
        }
    }

    coord_->write_state_cog(path, grid, year, month, seed, n_rollouts, rollout_index);

    // Pool diagnostics next to the state COG, suffix "_aquatic.json".
    const int32_t day_index = static_cast<int32_t>(
        (current_date_ - start_date_).count());
    std::string diag_path = path;
    const std::string tif_ext = ".tif";
    if (diag_path.size() >= tif_ext.size() &&
        diag_path.substr(diag_path.size() - tif_ext.size()) == tif_ext) {
        diag_path = diag_path.substr(0, diag_path.size() - tif_ext.size());
    }
    diag_path += "_aquatic.json";
    pools_->bank().write_diagnostics(diag_path, day_index);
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

std::vector<float> Engine::residential_male_fraction_grid() const {
    std::vector<float> out;
    if (!host_landscape_) return out;
    const int32_t h = host_landscape_->h();
    const int32_t w = host_landscape_->w();
    out.reserve(static_cast<size_t>(h) * static_cast<size_t>(w));
    for (int32_t r = 0; r < h; ++r) {
        for (int32_t c = 0; c < w; ++c) {
            out.push_back(host_landscape_->at(r, c).male_fraction);
        }
    }
    return out;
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

const char* Engine::cascade_version() const {
    return make_mobility_config(load_config().mobility).enabled() ? kCascadeVersionMobility : kCascadeVersion;
}

void Engine::load_round_model(const std::string& path) {
    const std::shared_ptr<TrainedRoundModel> m = TrainedRoundModel::from_file(path);
    const RoundModelMeta& s = m->meta();
    const std::string row = species_row_name(species_params_.id);
    auto refuse = [&](const std::string& what) {
        throw std::runtime_error(
            "round model '" + path + "' was trained for another run: " + what +
            ". A trained q is valid for ONE cascade: run the calibration package again "
            "(mal_core.abm.calibration.q_package).");
    };
    if (s.species != row) refuse("species '" + s.species + "', this run is '" + row + "'");
    if (s.cascade_version != cascade_version()) {
        refuse("cascade_version '" + s.cascade_version + "', this run is '" + cascade_version() + "'");
    }
    const std::string hash = cascade_params_hash(sub_->cascade_params());
    if (s.cascade_hash != hash) {
        refuse("cascade_params_hash " + s.cascade_hash + ", this run's cascade is " + hash);
    }
    sub_->set_round_model(m);
}

void Engine::load_round_model_dir(const std::string& dir) {
    load_round_model(dir + "/" + species_row_name(species_params_.id) + ".json");
}

void Engine::write_run_manifest(const std::string& path, uint64_t seed) const {
    // The run manifest of the non-human biting mechanism (plan section 9): what a
    // trained q needs to be valid for ONE run (the mode, the model, the cascade
    // version, the seeds) and the counters the E28 gate reads.
    const auto& hs = load_config().host_seeking;
    const MosquitoSubmodel& s = *sub_;
    const RoundStats& r = s.round_stats();
    nlohmann::json j;
    j["schema"] = "malaria-sentinel.abm-run-manifest";
    j["schema_version"] = 1;
    j["heuristic_mode"] = heuristic_mode_name(s.heuristic_mode());
    j["heuristic_model"] = s.round_model() ? nlohmann::json(s.round_model()->version())
                                           : nlohmann::json(nullptr);
    j["cascade_version"] = cascade_version();
    j["cascade_params_hash"] = cascade_params_hash(s.cascade_params());
    j["seed"] = seed;
    j["micro_seed"] = s.micro_seed();
    j["species"] = species_row_name(species_params_.id);
    j["non_human_bites"] = {
        {"p_animal", species_params_.p_animal},
        {"animal_search_radius_m", hs.animal_search_radius_m},
        {"animal_jump_radius_m", hs.animal_jump_radius_m},
        {"animal_ratio_reference", hs.animal_ratio_reference},
    };
    j["rounds"] = {
        {"female_days", r.female_days},
        {"human_rounds", r.human_rounds},
        {"no_human_rounds", r.no_human_rounds},
        {"split_animal", r.split_animal},
        {"split_person", r.split_person},
        {"human_meals", r.human_meals},
        {"df_encounters", r.df_encounters},
        {"df_misses", r.df_misses},
        {"oracle_human_rounds", r.oracle_human_rounds},
        {"jump_distance_sum_m", r.jump_distance_sum_m},
    };
    std::ofstream f(path, std::ios::out | std::ios::trunc);
    if (!f.is_open()) throw std::runtime_error("cannot write run manifest to " + path);
    f << j.dump(2) << "\n";
}

void Engine::write_reference_log(const std::string& path) const {
    std::ofstream f(path, std::ios::out | std::ios::trunc);
    if (!f.is_open()) throw std::runtime_error("cannot write reference log to " + path);
    for (const RoundRecord& rec : sub_->reference_records()) {
        nlohmann::json j = {{"uid", rec.uid}, {"day", rec.day}, {"x", rec.x},
                            {"y", rec.y}, {"truth", rec.truth}, {"q", rec.q},
                            {"n", rec.inputs.n}, {"d", rec.inputs.d_nearest_m},
                            {"crowd", rec.inputs.crowd}, {"wu", rec.inputs.wind_u},
                            {"wv", rec.inputs.wind_v}, {"animals_km2", rec.inputs.animals_per_km2}};
        f << j.dump() << "\n";
    }
}

}  // namespace mal_abm_fast
