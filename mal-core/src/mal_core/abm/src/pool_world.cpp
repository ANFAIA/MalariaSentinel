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
        const bool wet = z_per_cell[pools[i].cell] >= pools[i].xi;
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
    index_.query(x, y, r, out);  // ids ascending
    out.erase(std::remove_if(out.begin(), out.end(), [&](uint32_t id) { return wet_[id] == 0; }),
              out.end());
}

}  // namespace mal_abm_fast
