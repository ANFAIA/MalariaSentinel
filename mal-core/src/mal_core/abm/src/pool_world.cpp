// SPDX-License-Identifier: MIT
// pool_world.cpp — see pool_world.hpp.
#include "mal_abm_fast/pool_world.hpp"

#include <algorithm>
#include <limits>
#include <stdexcept>
#include <string>

namespace mal_abm_fast {

PoolWorld::PoolWorld(PoolRegistry registry, size_t n_cells, double index_bin_m)
    : registry_(std::move(registry)),
      index_(registry_.pools(), index_bin_m),
      n_cells_(n_cells),
      wet_(registry_.size(), 0),
      removed_(registry_.size(), 0),
      bin_m_(index_bin_m),
      streak_(registry_.size(), 0),
      salinity_(n_cells, 0.0F) {
    for (const Pool& p : registry_.pools()) {
        if (p.cell >= n_cells_) {
            throw std::invalid_argument("PoolWorld: pool " + std::to_string(p.id) + " has cell " +
                                        std::to_string(p.cell) + " >= n_cells " +
                                        std::to_string(n_cells_));
        }
    }
}

void PoolWorld::begin_day(const float* z_per_cell) {
    constexpr uint16_t kMaxStreak = std::numeric_limits<uint16_t>::max();
    const std::vector<Pool>& pools = registry_.pools();
    for (size_t i = 0; i < pools.size(); ++i) {
        const bool wet = z_per_cell[pools[i].cell] >= pools[i].xi && removed_[i] == 0;
        wet_[i] = wet ? 1 : 0;
        if (wet) {
            streak_[i] = 0;
        } else if (streak_[i] < kMaxStreak) {
            ++streak_[i];
        }
    }
}

void PoolWorld::set_salinity(const float* salinity_per_cell) {
    std::copy(salinity_per_cell, salinity_per_cell + n_cells_, salinity_.begin());
}

void PoolWorld::wet_pools_within(float x, float y, float r, std::vector<uint32_t>& out) const {
    index_.query(x, y, r, out);
    // ids ascending; a removed pool is never wet
    out.erase(std::remove_if(out.begin(), out.end(), [&](uint32_t id) { return wet_[id] == 0 || removed_[id] != 0; }),
              out.end());
}

}  // namespace mal_abm_fast

namespace mal_abm_fast {

uint32_t PoolWorld::api_add_pool(Pool p) {
    if (p.cell >= n_cells_) throw std::invalid_argument("PoolWorld::api_add_pool: cell outside the grid");
    const uint32_t id = registry_.append(p);
    wet_.push_back(0);
    streak_.push_back(0);
    removed_.push_back(0);
    index_ = PoolSearchIndex(registry_.pools(), bin_m_);
    return id;
}

void PoolWorld::api_remove_pool(uint32_t id) {
    removed_.at(id) = 1;
    wet_[id] = 0;
}

uint32_t PoolWorld::api_add_pools(const std::vector<Pool>& pools) {
    for (const Pool& p : pools) {
        if (p.cell >= n_cells_) throw std::invalid_argument("PoolWorld::api_add_pools: cell outside the grid");
    }
    const uint32_t first = static_cast<uint32_t>(registry_.size());
    for (const Pool& p : pools) {
        registry_.append(p);
        wet_.push_back(0);
        streak_.push_back(0);
        removed_.push_back(0);
    }
    if (!pools.empty()) api_reindex();
    return first;
}

void PoolWorld::api_set_derived(uint32_t id, const Pool& values) {
    if (values.cell >= n_cells_) throw std::invalid_argument("PoolWorld::api_set_derived: cell outside the grid");
    Pool& p = registry_.mutable_pool(id);
    p.x = values.x; p.y = values.y; p.area_m2 = values.area_m2; p.xi = values.xi; p.cell = values.cell;
}

void PoolWorld::api_restore_pool(uint32_t id) {
    removed_.at(id) = 0;
    wet_[id] = 0;
}

}  // namespace mal_abm_fast

namespace mal_abm_fast {

void PoolWorld::api_edit_pool(uint32_t id, float x, float y, float area_m2, uint32_t cell) {
    if (cell >= n_cells_) throw std::invalid_argument("PoolWorld::api_edit_pool: cell outside the grid");
    Pool& p = registry_.mutable_pool(id);
    p.x = x; p.y = y; p.area_m2 = area_m2; p.cell = cell;
    index_ = PoolSearchIndex(registry_.pools(), bin_m_);
}

}  // namespace mal_abm_fast
