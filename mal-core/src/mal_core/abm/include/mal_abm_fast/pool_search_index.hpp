// SPDX-License-Identifier: MIT
// pool_search_index.hpp — static spatial index of the pools
// (plan charcas-individuales, TP §4, DIP §4 package C).
//
// CSR uniform grid with bins of side `bin_m` (= r_p, the perception radius),
// built ONCE from the (immutable) pool positions. A query visits the bins
// that can hold a point within distance r (the 3 x 3 bins around the query
// bin when r <= bin_m) and keeps the pools at EXACT euclidean distance
// <= r. There is no water filter here (PoolWorld applies it).
#pragma once

#include <cstddef>
#include <cstdint>
#include <vector>

#include "mal_abm_fast/pool_interfaces.hpp"

namespace mal_abm_fast {

class PoolSearchIndex {
public:
    PoolSearchIndex() = default;
    /// Builds the index. `pools[i].id` must equal i. Throws std::invalid_argument if bin_m <= 0.
    PoolSearchIndex(const std::vector<Pool>& pools, double bin_m);

    /// Clears `out` and fills it with the ids of the pools at distance <= r
    /// from (x, y), sorted by id ascending.
    void query(float x, float y, float r, std::vector<uint32_t>& out) const;

    size_t n_bins() const { return static_cast<size_t>(nx_) * static_cast<size_t>(ny_); }
    double bin_m() const { return bin_m_; }

private:
    std::vector<float> px_, py_;       ///< positions by pool id
    std::vector<uint32_t> start_;      ///< CSR offsets, n_bins + 1
    std::vector<uint32_t> items_;      ///< pool ids grouped by bin (ascending inside a bin)
    double bin_m_ = 0.0;
    double min_x_ = 0.0, min_y_ = 0.0;
    int32_t nx_ = 0, ny_ = 0;
};

}  // namespace mal_abm_fast
