// SPDX-License-Identifier: MIT
// pool_runtime.cpp — see pool_runtime.hpp.
#include "mal_abm_fast/pool_runtime.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <iostream>
#include <limits>
#include <numeric>
#include <stdexcept>

#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/pool_aquatic.hpp"
#include "mal_abm_fast/pool_artifact_reader.hpp"
#include "mal_abm_fast/pool_registry.hpp"

namespace mal_abm_fast {

namespace {

// Reporting definitions of the run metrics (not model constants).
constexpr int kOvipositionWindowDays = 7;  ///< `oviposited_fraction_7d`
constexpr int kLongWetRunDays = 6;         ///< `six_day_runs` (Minakawa 2005 occasions)

GridGeometry engine_geometry(const AOI& aoi, int32_t h, int32_t w) {
    // The engine frame (aoi.hpp): same metres for pools and mosquitoes.
    GridGeometry g;
    g.lon0 = aoi.west;
    g.lat0 = aoi.south;
    g.m_per_deg_lat = kMetresPerDegLat();
    g.m_per_deg_lon_eq = kMetresPerDegLat();
    g.cos_at_point = true;
    g.cell_size_m = static_cast<double>(aoi.resolution_m);
    g.width = w;
    g.height = h;
    return g;
}

PoolCohortBank::Options bank_options(uint64_t run_seed) {
    PoolCohortBank::Options o;
    o.master_seed = derive_substream_seed(run_seed, "pool_bank");
    return o;
}

}  // namespace

void PoolRuntime::refresh_config() {
    const ModelConfig& cfg = load_config();
    params_.larva = cfg.larva;
    params_.rain_loss = cfg.rain_loss;
    params_.cohort = cfg.cohort;
    params_.aquatic_stress = cfg.aquatic_stress;
    params_.aquatic_stages = cfg.aquatic_stages;
    params_.oviposition = cfg.oviposition;
    species_ = species_params_for(species_id_from_row_name(cfg.species.default_species));   // salinity row
    params_.species = &species_;
    search_ = GravidSearchParams::from_config(cfg);
}

PoolRuntime::PoolRuntime(const AOI& aoi, int32_t h, int32_t w,
                         std::shared_ptr<const ScenarioSpec> spec, const PoolRunOptions& options)
    : h_(h),
      w_(w),
      width_m_(static_cast<double>(w) * aoi.resolution_m),
      height_m_(static_cast<double>(h) * aoi.resolution_m),
      spec_(std::move(spec)),
      bank_(bank_options(options.run_seed)),
      seed_rng_(derive_substream_seed(options.run_seed, "pool_runtime/seeding")),
      run_seed_(options.run_seed) {
    refresh_config();
    const ModelConfig& cfg = load_config();

    const GridGeometry geo = engine_geometry(aoi, h_, w_);
    geo_ = geo;
    PoolRegistry registry;
    std::vector<PoolKey> keys;
    if (spec_ && !spec_->pools.empty()) {
        std::vector<Pool> pools;
        pools.reserve(spec_->pools.size());
        for (const ScenarioPool& sp : spec_->pools) {
            Pool p;
            p.id = sp.id;
            p.x = static_cast<float>(sp.x);
            p.y = static_cast<float>(sp.y);
            p.area_m2 = static_cast<float>(sp.area_m2);
            p.xi = static_cast<float>(sp.xi);
            p.type = sp.type;
            p.cell = geo.cell_of(sp.x, sp.y);
            pools.push_back(p);
        }
        registry = PoolRegistry::from_explicit(std::move(pools));
    } else if (!options.artifact_path.empty()) {
        PoolArtifact art = read_pool_artifact(options.artifact_path, cfg.contracts.habitat);
        registry = PoolRegistry::generate(art, cfg.pools, options.run_seed, geo, keys);
        artifact_ = std::move(art);
    } else {
        throw std::runtime_error(
            "the pool route needs --lc-class-fractions <lc_class_fractions_100m.nc> "
            "(or a scenario with explicit 'pools')");
    }
    if (spec_) {
        for (const auto& aq : spec_->aquatic) {
            if (aq.pool_id < 0) {
                throw std::runtime_error(
                    "scenario '" + spec_->id +
                    "': on the pool route the aquatic cohorts must be declared by pool_id");
            }
            if (aq.pool_id >= static_cast<int64_t>(registry.size())) {
                throw std::runtime_error("scenario '" + spec_->id + "': pool_id " +
                                         std::to_string(aq.pool_id) + " does not exist");
            }
        }
    }
    for (size_t i = 0; i < keys.size(); ++i) id_of_[keys[i]] = static_cast<uint32_t>(i);
    derived_cfg_ = cfg.pools;
    const size_t n_cells = static_cast<size_t>(h_) * static_cast<size_t>(w_);
    world_ = std::make_unique<PoolWorld>(std::move(registry), n_cells,
                                         cfg.oviposition.perception_radius_m);
    wet_days_.assign(world_->size(), 0);
    wet_run_.assign(world_->size(), 0);
    long_runs_.assign(world_->size(), 0);
}

namespace {

bool same_values(const Pool& a, const Pool& b) {
    return a.x == b.x && a.y == b.y && a.area_m2 == b.area_m2 && a.xi == b.xi && a.cell == b.cell;
}

// The pool constants that the generation reads (config.hpp PoolsCfg): equal values derive the same registry.
bool same_pools_cfg(const PoolsCfg& a, const PoolsCfg& b) {
    return a.n0_per_km2 == b.n0_per_km2 && a.area_ln_mu == b.area_ln_mu && a.area_ln_sigma == b.area_ln_sigma &&
           a.area_min_m2 == b.area_min_m2 && a.area_max_m2 == b.area_max_m2 &&
           a.area_xi_correlation == b.area_xi_correlation && a.block_degrees == b.block_degrees &&
           a.water_block_min_fraction == b.water_block_min_fraction && a.shoreline_width_m == b.shoreline_width_m;
}

}  // namespace

void PoolRuntime::api_mark_user_edit(uint32_t id, bool position, bool area) {
    UserEdits& e = user_edits_[id];
    e.position = e.position || position;
    e.area = e.area || area;
}

void PoolRuntime::refresh_registry(std::vector<uint32_t>& removed) {
    if (!artifact_) return;
    if (same_pools_cfg(derived_cfg_, load_config().pools)) return;   // an edit of another constant derives nothing
    derived_cfg_ = load_config().pools;
    std::vector<PoolKey> keys;
    const PoolRegistry fresh = PoolRegistry::generate(*artifact_, load_config().pools, run_seed_, geo_, keys);
    const std::vector<Pool>& fp = fresh.pools();
    std::map<PoolKey, uint32_t> at;   // key -> index in the fresh registry
    for (uint32_t i = 0; i < keys.size(); ++i) at.emplace(keys[i], i);
    PoolWorld& w = *world_;

    // 1. The pools the configuration no longer derives are removed, with their cohorts (one pass over the bank).
    std::vector<uint8_t> gone(w.size(), 0);
    for (const auto& [key, id] : id_of_) {
        if (at.count(key) != 0 || w.removed(id)) continue;
        gone[id] = 1;
        retired_.insert(id);
        removed.push_back(id);
    }
    for (const uint32_t id : removed) w.api_remove_pool(id);
    if (!removed.empty()) bank_.api_remove_pools(gone);

    // 2. The pools it derives: a new key is added, a retired one is restored, and an active one takes the derived
    // values. A field the state API edited is kept (the position: x, y and cell; the area). A pool that the state API
    // removed stays removed.
    std::vector<std::pair<uint32_t, Pool>> to_set;
    std::vector<std::pair<PoolKey, Pool>> to_add;
    for (const auto& [key, i] : at) {
        const Pool& d = fp[i];
        const auto known = id_of_.find(key);
        if (known == id_of_.end()) {
            to_add.emplace_back(key, d);
            continue;
        }
        const uint32_t id = known->second;
        if (w.removed(id)) {
            if (retired_.count(id) == 0) continue;
            w.api_restore_pool(id);
            retired_.erase(id);
        }
        const Pool& cur = w.pool(id);
        Pool next = cur;   // identity and type are the registry's
        const auto edits = user_edits_.find(id);
        const bool position = edits != user_edits_.end() && edits->second.position;
        const bool area = edits != user_edits_.end() && edits->second.area;
        if (!position) { next.x = d.x; next.y = d.y; next.cell = d.cell; }
        if (!area) next.area_m2 = d.area_m2;
        next.xi = d.xi;
        if (!same_values(cur, next)) to_set.emplace_back(id, next);
    }
    for (const auto& [id, values] : to_set) w.api_set_derived(id, values);
    if (!to_add.empty()) {
        std::vector<Pool> batch;
        batch.reserve(to_add.size());
        for (const auto& [key, d] : to_add) batch.push_back(d);
        const uint32_t first = w.api_add_pools(batch);
        for (size_t t = 0; t < to_add.size(); ++t) id_of_[to_add[t].first] = first + static_cast<uint32_t>(t);
        api_pool_added();
    }
    if (!to_set.empty() || !to_add.empty()) w.api_reindex();
}

const std::vector<float>& PoolRuntime::day_rain(int day, const std::vector<float>& climate_rain) {
    const size_t n = static_cast<size_t>(h_) * static_cast<size_t>(w_);
    float value = std::numeric_limits<float>::quiet_NaN();
    if (spec_ && !spec_->rain_series_mm.empty()) {
        const auto& s = spec_->rain_series_mm;
        value = static_cast<float>(s[std::min(static_cast<size_t>(day), s.size() - 1)]);
    } else if (spec_ && !spec_->rain_sample_nights.empty()) {
        // One night per day, cycling through the sample from the run seed, so
        // consecutive replica seeds cover the nights evenly.
        const auto& s = spec_->rain_sample_nights;
        value = static_cast<float>(s[(run_seed_ + static_cast<uint64_t>(day)) % s.size()]);
    }
    if (std::isnan(value)) {
        rain_.assign(climate_rain.begin(), climate_rain.end());
        rain_.resize(n, 0.0f);
        for (float& r : rain_) {
            if (!std::isfinite(r) || r < 0.0f) r = 0.0f;
        }
    } else {
        rain_.assign(n, value);
    }
    return rain_;
}

void PoolRuntime::begin_day(int day, const std::vector<float>& temp,
                            const std::vector<float>& salinity, const std::vector<float>& z) {
    const size_t n = static_cast<size_t>(h_) * static_cast<size_t>(w_);
    if (temp.size() != n || z.size() != n || rain_.size() != n) {
        throw std::runtime_error("PoolRuntime::begin_day: forcing size differs from the grid");
    }
    temp_ = temp;
    const float missing = static_cast<float>(params_.aquatic_stages.salinity_missing_psu);
    if (spec_ && spec_->salinity_psu) {
        salinity_.assign(n, static_cast<float>(*spec_->salinity_psu));
    } else if (salinity.size() == n) {
        salinity_ = salinity;
        for (float& s : salinity_) {
            if (!std::isfinite(s)) s = missing;
        }
    } else {
        salinity_.assign(n, missing);
    }
    if (spec_ && spec_->z_fixed) {
        z_.assign(n, static_cast<float>(*spec_->z_fixed));
    } else {
        z_ = z;
    }
    forcing_.day = day;
    forcing_.n_cells = n;
    forcing_.rain_mm = rain_.data();
    forcing_.temp_c = temp_.data();
    forcing_.salinity_psu = salinity_.data();
    world_->set_salinity(salinity_.data());
    world_->begin_day(z_.data());
    if (!seeded_) {
        seed_initial_(day);
        seeded_ = true;
    }
}

void PoolRuntime::seed_initial_(int day) {
    const int n_inst = std::max(1, params_.aquatic_stages.last_larval_instar);
    if (spec_) {
        // Scenario cohorts: fresh L1 enter as lots (competition resolved with
        // the day's arrivals); every other stage as a sub-cohort with ln p = 0.
        for (const auto& aq : spec_->aquatic) {
            const auto id = static_cast<uint32_t>(aq.pool_id);
            if (aq.stage == AquaticStage::LARVA && aq.instar == 1 && aq.development == 0.0f) {
                bank_.add_lot(Lot{id, day, static_cast<float>(aq.count), false});
            } else {
                bank_.add_subcohort(id, day, aq.stage, aq.instar, aq.count,
                                    static_cast<double>(aq.development), 0.0, n_inst);
            }
        }
    }
    if (initial_.empty()) return;

    // Detection / uniform seeding: each stage of an instruction is split in
    // batches of one egg batch, each placed in a random pool of its cell (wet
    // today if there is one). The age structure and development fractions are
    // those of the patch path (MosquitoSubmodel detection constructor).
    std::vector<std::vector<uint32_t>> by_cell(static_cast<size_t>(h_) * static_cast<size_t>(w_));
    for (uint32_t id = 0; id < world_->size(); ++id) by_cell[world_->pool(id).cell].push_back(id);
    const int64_t batch = std::max(1, load_config().gonotrophic.egg_batch_mean);
    int64_t dropped = 0;
    for (const SeedInstruction& inst : initial_) {
        if (inst.n_larvae <= 0) continue;
        if (inst.row < 0 || inst.row >= h_ || inst.col < 0 || inst.col >= w_) {
            dropped += inst.n_larvae;
            continue;
        }
        const auto& all = by_cell[static_cast<size_t>(inst.row) * static_cast<size_t>(w_) +
                                  static_cast<size_t>(inst.col)];
        std::vector<uint32_t> wet;
        for (const uint32_t id : all) {
            if (world_->is_wet(id)) wet.push_back(id);
        }
        const std::vector<uint32_t>& cand = wet.empty() ? all : wet;
        if (cand.empty()) {
            dropped += inst.n_larvae;
            continue;
        }
        const int64_t n = inst.n_larvae;
        const int64_t n_pupa = std::max<int64_t>(1, n * 5 / 100);
        const int64_t n_l4 = std::max<int64_t>(1, n * 15 / 100);
        const int64_t n_l3 = n * 25 / 100;
        const int64_t n_l2 = n * 25 / 100;
        const int64_t n_l1 = n * 20 / 100;
        const int64_t n_egg = n - n_pupa - n_l4 - n_l3 - n_l2 - n_l1;
        struct Part {
            AquaticStage stage;
            uint8_t instar;
            int64_t count;
            double development;
        };
        const std::array<Part, 6> parts = {{{AquaticStage::PUPA, 0, n_pupa, 0.58},
                                            {AquaticStage::LARVA, 4, n_l4, 0.47},
                                            {AquaticStage::LARVA, 3, n_l3, 0.38},
                                            {AquaticStage::LARVA, 2, n_l2, 0.29},
                                            {AquaticStage::LARVA, 1, n_l1, 0.20},
                                            {AquaticStage::EGG, 0, n_egg, 0.0}}};
        for (const Part& part : parts) {
            for (int64_t left = part.count; left > 0; left -= batch) {
                const int64_t k = std::min(left, batch);
                const uint32_t id = cand[std::min(
                    cand.size() - 1,
                    static_cast<size_t>(seed_rng_.uniform_double() *
                                        static_cast<double>(cand.size())))];
                if (part.stage == AquaticStage::EGG) {
                    bank_.add_lot(Lot{id, day, static_cast<float>(k), true});
                } else {
                    const double p = bh_survival(params_.larva, world_->pool(id).area_m2,
                                                 static_cast<double>(k));
                    bank_.add_subcohort(id, day, part.stage, part.instar, k, part.development,
                                        std::log(p), n_inst);
                }
            }
        }
    }
    if (dropped > 0) {
        std::cout << "PoolRuntime: " << dropped
                  << " initial immatures dropped (cells without pools)\n";
    }
    initial_.clear();
}

void PoolRuntime::end_day(int day) {
    double rain_sum = 0.0;
    for (const float r : rain_) rain_sum += r;
    rain_mean_today_ = rain_.empty() ? 0.0 : rain_sum / static_cast<double>(rain_.size());

    const int from = spec_ ? spec_->observe_from_day : 0;
    const bool observing = day >= from;
    if (observing) ++observed_days_;
    wet_today_ = 0;
    constexpr uint16_t kMax = std::numeric_limits<uint16_t>::max();
    for (uint32_t id = 0; id < world_->size(); ++id) {
        const bool wet = world_->is_wet(id);
        if (wet) ++wet_today_;
        if (!observing) continue;
        if (!wet) {
            wet_run_[id] = 0;
            continue;
        }
        if (wet_days_[id] < kMax) ++wet_days_[id];
        if (wet_run_[id] < kMax) ++wet_run_[id];
        if (wet_run_[id] == kLongWetRunDays) ++long_runs_[id];
    }
}

void PoolRuntime::record_oviposition(int64_t uid, int day) {
    if (!spec_ || spec_->n_females <= 0 || day >= kOvipositionWindowDays) return;
    // The scenario females are the last n_females of the seeded agents.
    const int64_t n_agents = static_cast<int64_t>(spec_->agents.size());
    if (uid >= n_agents - spec_->n_females && uid < n_agents) oviposited_early_.insert(uid);
}

void PoolRuntime::write_metrics(const std::string& path) const {
    std::vector<std::pair<std::string, double>> out;
    const auto entered = static_cast<double>(bank_.larvae_entered());
    if (entered > 0.0) {
        out.emplace_back("survival_to_pupa", static_cast<double>(bank_.pupated()) / entered);
        out.emplace_back(
            "larvae_alive_fraction",
            static_cast<double>(bank_.seeded_larvae_alive()) / entered);
    }
    if (bank_.last_day_larvae_at_risk() > 0) {
        out.emplace_back("loss_fraction",
                         static_cast<double>(bank_.last_day_larval_deaths()) /
                             static_cast<double>(bank_.last_day_larvae_at_risk()));
    }
    if (bank_.last_day_rain_at_risk() > 0) {
        out.emplace_back("rain_loss_fraction",
                         static_cast<double>(bank_.last_day_rain_deaths()) /
                             static_cast<double>(bank_.last_day_rain_at_risk()));
    }
    out.emplace_back("rain_mm", rain_mean_today_);
    if (world_->size() > 0) {
        out.emplace_back("wet_fraction", static_cast<double>(wet_today_) /
                                             static_cast<double>(world_->size()));
    }
    if (spec_ && spec_->n_females > 0) {
        out.emplace_back("oviposited_fraction_7d",
                         static_cast<double>(oviposited_early_.size()) /
                             static_cast<double>(spec_->n_females));
    }
    if (observed_days_ > 0) {
        size_t formed = 0;
        double wet_sum = 0.0, runs = 0.0;
        for (size_t i = 0; i < wet_days_.size(); ++i) {
            if (wet_days_[i] == 0) continue;
            ++formed;
            wet_sum += wet_days_[i];
            runs += long_runs_[i];
        }
        out.emplace_back("n_formed_pools", static_cast<double>(formed));
        if (formed > 0) {
            out.emplace_back("water_fraction_formed_pools",
                             wet_sum / (static_cast<double>(formed) * observed_days_));
            out.emplace_back("six_day_runs", runs / static_cast<double>(formed));
        }
    }

    std::FILE* f = std::fopen(path.c_str(), "w");
    if (f == nullptr) throw std::runtime_error("cannot write pool metrics to " + path);
    std::fputs("{\n", f);
    for (size_t i = 0; i < out.size(); ++i) {
        std::fprintf(f, "  \"%s\": %.10g%s\n", out[i].first.c_str(), out[i].second,
                     i + 1 < out.size() ? "," : "");
    }
    std::fputs("}\n", f);
    std::fclose(f);
}

}  // namespace mal_abm_fast
