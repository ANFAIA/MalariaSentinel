// SPDX-License-Identifier: MIT
// coordinator.cpp — CoordinatorModel (pool route, contract 5.0).
//
// The per-day spatial state is the pluvial moisture z of every cell, updated
// once per day from the daily rainfall:
//   z_dry = z_prev * exp(-delta_days / DRY_MEMORY_DAYS)
//   z     = z_dry + (1 - z_dry) * (1 - exp(-rain_mm / RAIN_SCALE_MM))
// The breeding pools read z (wet <=> z >= xi); see pool_world.hpp.
//
// Warm-up: the Engine calls warm_up_pluvial() once — the SAME recursion is
// integrated over the NC bands before the simulation start (causal).
#include "coordinator.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <tuple>
#include <utility>
#include <vector>

#include "habitat_availability.hpp"
#include "mosquito_submodel.hpp"
#include "output_contract.hpp"
#include "seeding.hpp"
#include "wire.hpp"

namespace mal_abm_fast {

CoordinatorModel::CoordinatorModel(AOI aoi, std::shared_ptr<ClimateEngine> climate,
                                   int32_t seed, std::chrono::sys_days start_date)
    : aoi_(std::move(aoi)),
      climate_(std::move(climate)),
      rng_(static_cast<uint64_t>(seed)),
      current_date_(start_date) {
    if (!climate_) {
        throw std::runtime_error(
            "CoordinatorModel: null climate engine");
    }
    H_ = climate_->h();
    W_ = climate_->w();
    const size_t hw = static_cast<size_t>(H_) * static_cast<size_t>(W_);
    z_.assign(hw, static_cast<float>(load_config().pluvial.cold_start_z));
}

void CoordinatorModel::load_swarm_field(const std::string& sites_path,
                                        const std::vector<SwarmSite>& explicit_sites) {
    const double width_m  = static_cast<double>(aoi_.cells_per_side()) * aoi_.resolution_m;
    const double height_m = static_cast<double>(cells_per_side_h(aoi_)) * aoi_.resolution_m;
    std::vector<SwarmSite> sites;
    if (!explicit_sites.empty()) {
        sites = explicit_sites;
        for (const SwarmSite& s : sites) {
            if (!(s.x_m >= 0.0 && s.x_m < width_m && s.y_m >= 0.0 && s.y_m < height_m)) {
                throw std::runtime_error(
                    "swarm site " + std::to_string(s.id) + " lies outside the AOI");
            }
        }
    } else if (!sites_path.empty()) {
        sites = load_swarm_sites_json(sites_path, width_m, height_m);
    }
    swarm_field_ = std::make_shared<const SwarmSiteField>(std::move(sites));
    std::cout << "Coordinator: swarm-site field of " << swarm_field_->size() << " sites"
              << (explicit_sites.empty() ? (sites_path.empty() ? " (none)" : " from " + sites_path)
                                         : " (scenario)")
              << "\n";
}

void CoordinatorModel::warm_up_pluvial(int32_t n_warmup_bands) {
    warmup_bands_ = std::max(0, n_warmup_bands);
    if (n_warmup_bands <= 0) return;
    if (!climate_) return;
    const int32_t base = climate_->base_day();
    const int32_t cold_start = std::max(0, base - n_warmup_bands);
    const size_t n = static_cast<size_t>(H_) * static_cast<size_t>(W_);
    for (int32_t band = cold_start; band < base; ++band) {
        const std::vector<float> rain = climate_->rain_band(band);
        if (z_.size() != n || rain.size() != n) return;
        for (size_t i = 0; i < n; ++i) {
            z_[i] = update_z_step(
                z_[i], std::max(0.0f, rain[i]),
                static_cast<float>(load_config().pluvial.delta_days));
        }
    }
}

void CoordinatorModel::reset_cold_start(float z0) {
    z_.assign(z_.size(), z0);
    warm_up_pluvial(warmup_bands_);            // the same bands, from the edited cold start
}

void CoordinatorModel::update_habitat_day(float gamma_t,
                                          const std::vector<float>* rain_override) {
    // gamma_T = 0: drying is purely rain-driven (plan §6.4 — temperature acts
    // through the aquatic development and adult-survival submodels).
    (void)gamma_t;
    const int32_t H = climate_->h();
    const int32_t W = climate_->w();
    const size_t n = static_cast<size_t>(H) * static_cast<size_t>(W);
    if (H_ != H || W_ != W) {
        // Grid may differ if a custom bbox was requested post-load.
        H_ = H;
        W_ = W;
        z_.assign(n, static_cast<float>(load_config().pluvial.cold_start_z));
    }
    for (size_t i = 0; i < n; ++i) {
        const float rain = rain_override ? (*rain_override)[i] : climate_->rain_daily()[i];
        z_[i] = update_z_step(
                z_[i], std::max(0.0f, rain),
                static_cast<float>(load_config().pluvial.delta_days));
    }
}

// Single metric cell convention (plan abm-state-api §2, P1b): the centre of cell (row, col) is the
// metric position (col + 0.5, H - 1 - row + 0.5) * resolution, converted to lon/lat with the cosine
// of the point's own latitude. Seeding writes it, and every reader recovers the same cell.
static std::array<double, 2> metric_cell_centre_lonlat(const AOI& aoi, int32_t row, int32_t col) {
    const int32_t H = cells_per_side_h(aoi);
    const double res = static_cast<double>(aoi.resolution_m);
    const LonLat ll = xy_to_lonlat(aoi, (col + 0.5) * res, (H - 1 - row + 0.5) * res);
    return {ll.lon, ll.lat};
}

std::vector<SeedInstruction> CoordinatorModel::build_seed_instructions(
    const SeedingConfig& config, const std::vector<CellRowCol>& candidates) {
    std::vector<std::array<double, 2>> cand_lonlat;
    std::vector<std::array<int32_t, 2>> cand_rowcol;
    cand_lonlat.reserve(candidates.size());
    cand_rowcol.reserve(candidates.size());
    for (const auto& cell : candidates) {
        cand_rowcol.push_back({cell.first, cell.second});
        cand_lonlat.push_back(metric_cell_centre_lonlat(aoi_, cell.first, cell.second));
    }

    std::vector<SeedInstruction> out;
    if (config.mode == SeedingMode::HOST_WEIGHTED) {
        if (host_landscape_ == nullptr) {
            throw std::runtime_error(
                "build_seed_instructions: HOST_WEIGHTED seeding requires "
                "--hosts (HostLandscape) to be loaded");
        }
        const int32_t gh = host_landscape_->h();
        const int32_t gw = host_landscape_->w();
        std::vector<float> cell_host_score(
            static_cast<size_t>(gh) * static_cast<size_t>(gw), 0.0f);
        const HostPrefWeights& prefs = config.host_prefs;
        for (int32_t r = 0; r < gh; ++r) {
            for (int32_t c = 0; c < gw; ++c) {
                const HostCell cell = host_landscape_->at(r, c);
                const auto& hs = load_config().host_seeking;
                const float indoor_mod = 1.0f + cell.indoor_fraction *
                    static_cast<float>(hs.indoor_attraction_add);
                const float urban_mod =
                    1.0f + static_cast<float>(hs.urbanicity_add) *
                               cell.urbanicity;
                const float mod = indoor_mod * urban_mod;
                float att = 0.0f;
                att += cell.humans_present    * prefs.human;
                att += cell.cattle_present    * prefs.cattle;
                att += cell.goats_present     * prefs.goat;
                att += cell.sheep_present     * prefs.sheep;
                att += cell.pigs_present      * prefs.cattle;   // pigs ≈ cattle
                att += cell.chickens_present  * prefs.wildlife;
                att += cell.wildlife_proxy    * prefs.wildlife;
                att *= mod;
                if (att > 0.0f) {
                    cell_host_score[static_cast<size_t>(r) *
                        static_cast<size_t>(gw) + static_cast<size_t>(c)] = att;
                }
            }
        }
        const float cell_size_m = static_cast<float>(aoi_.resolution_m);
        out = build_seed_instructions_host_weighted(
            config, cand_lonlat, cand_rowcol,
            cell_host_score, gh, gw, cell_size_m, rng_);
    } else {
        out = build_seed_instructions_for_patches(
            config, cand_lonlat, cand_rowcol, rng_);
    }
    return out;
}

std::vector<SeedInstruction> CoordinatorModel::build_uniform_seed_instructions(
    int32_t n_adults, int32_t n_immatures,
    const std::vector<CellRowCol>& candidates) const {
    std::vector<SeedInstruction> out;
    if (n_adults < 0 || n_immatures < 0 ||
        (n_adults == 0 && n_immatures == 0)) return out;


    out.reserve(candidates.size());
    for (const auto& cell : candidates) {
        SeedInstruction inst;
        inst.row      = cell.first;
        inst.col      = cell.second;
        const auto centre = metric_cell_centre_lonlat(aoi_, cell.first, cell.second);
        inst.lon      = centre[0];
        inst.lat      = centre[1];
        inst.n_adults = n_adults;
        inst.n_larvae = n_immatures;
        out.push_back(inst);
    }
    return out;
}

DensityGrid CoordinatorModel::adult_cell_grid(const MosquitoSubmodel& sub) const {
    // Raw per-cell adult counts at the adults' current position (post-dispersal).
    const int32_t H = climate_->h();
    const int32_t W = climate_->w();
    DensityGrid grid;
    grid.h = H;
    grid.w = W;
    grid.data.assign(static_cast<size_t>(H) * static_cast<size_t>(W), 0.0f);
    if (H <= 0 || W <= 0) return grid;

    std::vector<double> flat(static_cast<size_t>(H) *
                                 static_cast<size_t>(W),
                             0.0);
    for (const auto& t : sub.adult_density_by_cell(aoi_)) {
        const int32_t row = std::get<0>(t);
        const int32_t col = std::get<1>(t);
        const int64_t n_adults = std::get<2>(t);
        if (row < 0 || row >= H || col < 0 || col >= W) continue;
        flat[static_cast<size_t>(row) * static_cast<size_t>(W) +
             static_cast<size_t>(col)] += static_cast<double>(n_adults);
    }
    for (size_t i = 0; i < flat.size(); ++i) {
        grid.data[i] = static_cast<float>(flat[i]);
    }
    return grid;
}

std::string CoordinatorModel::write_state_cog(const std::string& path,
                                               const DensityGrid& grid,
                                               int32_t year, int32_t month,
                                               int32_t seed,
                                               int32_t n_rollouts,
                                               int32_t rollout_index) const {
    StateCogMetadata meta;
    meta.crs = aoi_.crs;
    meta.aoi_slug = aoi_.slug;
    meta.scale = aoi_.scale;
    meta.year = year;
    meta.month = month;
    meta.seed = seed;
    meta.n_rollouts    = n_rollouts;
    meta.rollout_index = rollout_index;
    meta.h = grid.h;
    meta.w = grid.w;

    const int32_t W_aoi = aoi_.cells_per_side();
    const int32_t H_aoi = cells_per_side_h(aoi_);
    const double safe_w = (W_aoi > 0) ? static_cast<double>(W_aoi) : 1.0;
    const double safe_h = (H_aoi > 0) ? static_cast<double>(H_aoi) : 1.0;
    const double pixel_w = (aoi_.east - aoi_.west) / safe_w;
    const double pixel_h = (aoi_.north - aoi_.south) / safe_h;
    meta.transform = {pixel_w, 0.0, aoi_.west, 0.0, -pixel_h, aoi_.north};

    ::mal_abm_fast::write_state_cog(path, grid, meta);
    write_state_sidecar(path, meta);
    return path;
}

}  // namespace mal_abm_fast
