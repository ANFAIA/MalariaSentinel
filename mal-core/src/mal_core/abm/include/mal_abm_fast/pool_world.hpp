// SPDX-License-Identifier: MIT
// pool_world.hpp — the pool landscape of the day (IPoolWorld implementation;
// plan charcas-individuales, TP §3/§4, DIP §4 package C).
//
// Owns the registry and the search index. Daily protocol (engine, TP §8 step 1):
//   world.set_salinity(salinity_per_cell);   // optional, whenever the salinity plane changes
//   world.begin_day(z_per_cell);             // z of the 1 km cells, env-NC order
// begin_day updates the water state (wet <=> z[cell] >= xi) and the dry streak
// of ALL pools (uint16, saturating). Before the first begin_day every pool is
// dry with streak 0.
#pragma once

#include <cstddef>
#include <cstdint>
#include <vector>

#include "mal_abm_fast/pool_interfaces.hpp"
#include "mal_abm_fast/pool_registry.hpp"
#include "mal_abm_fast/pool_search_index.hpp"

namespace mal_abm_fast {

class PoolWorld final : public IPoolWorld {
public:
    /// `n_cells`: size of the per-cell arrays (width * height of the env grid);
    /// every pool's `cell` must be < n_cells (else std::invalid_argument).
    /// `index_bin_m`: bin size of the search index = oviposition.perception_radius_m.
    PoolWorld(PoolRegistry registry, size_t n_cells, double index_bin_m);

    // -- State API (plan abm-state-api P4/P3b). Ids are never reused: a removed pool keeps its
    // id and is never wet, never found by a search and never read.
    uint32_t api_add_pool(Pool p);
    void api_remove_pool(uint32_t id);
    void api_edit_pool(uint32_t id, float x, float y, float area_m2, uint32_t cell);
    // Batch forms of the day-boundary re-derivation of the registry (PoolRuntime::refresh_registry): one index
    // rebuild per batch instead of one per pool.
    /// Appends the pools (ids are the next ones, in order); returns the id of the first. Throws as api_add_pool.
    uint32_t api_add_pools(const std::vector<Pool>& pools);
    /// Sets the derived attributes (position, area, xi, cell) of a pool; the type and the id are kept. The
    /// index is not rebuilt: call api_reindex after the batch.
    void api_set_derived(uint32_t id, const Pool& values);
    /// A removed pool is live again under its id; it is dry until the next begin_day.
    void api_restore_pool(uint32_t id);
    void api_reindex() { index_ = PoolSearchIndex(registry_.pools(), bin_m_); }
    bool removed(uint32_t id) const { return id < removed_.size() && removed_[id] != 0; }

    /// z_per_cell: n_cells values in [0,1] (the rain-moisture index of the day).
    void begin_day(const float* z_per_cell);
    /// Copies n_cells salinity values (psu). Default: 0 everywhere.
    void set_salinity(const float* salinity_per_cell);

    const PoolRegistry& registry() const { return registry_; }
    size_t n_cells() const { return n_cells_; }

    // IPoolWorld
    const Pool& pool(uint32_t id) const override { return registry_[id]; }
    size_t size() const override { return registry_.size(); }
    bool is_wet(uint32_t id) const override { return wet_[id] != 0 && !removed(id); }
    int dry_streak_days(uint32_t id) const override { return static_cast<int>(streak_[id]); }
    float salinity_psu(uint32_t id) const override { return salinity_[registry_[id].cell]; }
    void wet_pools_within(float x, float y, float r, std::vector<uint32_t>& out) const override;

private:
    PoolRegistry registry_;
    PoolSearchIndex index_;
    size_t n_cells_ = 0;
    std::vector<uint8_t> wet_;
    std::vector<uint8_t> removed_;
    double bin_m_ = 0.0;
    std::vector<uint16_t> streak_;
    std::vector<float> salinity_;
};

}  // namespace mal_abm_fast
