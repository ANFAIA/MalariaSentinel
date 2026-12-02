// SPDX-License-Identifier: MIT
// pool_search_index.cpp — see pool_search_index.hpp.
#include "mal_abm_fast/pool_search_index.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace mal_abm_fast {

PoolSearchIndex::PoolSearchIndex(const std::vector<Pool>& pools, double bin_m) : bin_m_(bin_m) {
    if (!(bin_m > 0.0)) {
        throw std::invalid_argument("PoolSearchIndex: bin_m must be > 0");
    }
    const size_t n = pools.size();
    px_.resize(n);
    py_.resize(n);
    if (n == 0) {
        nx_ = ny_ = 0;
        start_.assign(1, 0);
        return;
    }
    double max_x = pools[0].x, max_y = pools[0].y;
    min_x_ = pools[0].x;
    min_y_ = pools[0].y;
    for (size_t i = 0; i < n; ++i) {
        px_[i] = pools[i].x;
        py_[i] = pools[i].y;
        min_x_ = std::min<double>(min_x_, pools[i].x);
        min_y_ = std::min<double>(min_y_, pools[i].y);
        max_x = std::max<double>(max_x, pools[i].x);
        max_y = std::max<double>(max_y, pools[i].y);
    }
    nx_ = static_cast<int32_t>(std::floor((max_x - min_x_) / bin_m_)) + 1;
    ny_ = static_cast<int32_t>(std::floor((max_y - min_y_) / bin_m_)) + 1;

    auto bin_of = [&](size_t i) {
        const int32_t bx = static_cast<int32_t>(std::floor((static_cast<double>(px_[i]) - min_x_) / bin_m_));
        const int32_t by = static_cast<int32_t>(std::floor((static_cast<double>(py_[i]) - min_y_) / bin_m_));
        return static_cast<size_t>(by) * static_cast<size_t>(nx_) + static_cast<size_t>(bx);
    };

    // Counting sort into CSR (ids ascending inside a bin because i ascends).
    start_.assign(n_bins() + 1, 0);
    for (size_t i = 0; i < n; ++i) ++start_[bin_of(i) + 1];
    for (size_t b = 0; b < n_bins(); ++b) start_[b + 1] += start_[b];
    items_.resize(n);
    std::vector<uint32_t> fill(start_.begin(), start_.end() - 1);
    for (size_t i = 0; i < n; ++i) items_[fill[bin_of(i)]++] = static_cast<uint32_t>(i);
}

void PoolSearchIndex::query(float x, float y, float r, std::vector<uint32_t>& out) const {
    out.clear();
    if (n_bins() == 0 || !(r >= 0.0F)) return;
    const double span_d = std::ceil(static_cast<double>(r) / bin_m_);
    const int64_t span = std::max<int64_t>(1, static_cast<int64_t>(span_d));
    const int64_t cx = static_cast<int64_t>(std::floor((static_cast<double>(x) - min_x_) / bin_m_));
    const int64_t cy = static_cast<int64_t>(std::floor((static_cast<double>(y) - min_y_) / bin_m_));
    const int64_t bx0 = std::max<int64_t>(cx - span, 0);
    const int64_t bx1 = std::min<int64_t>(cx + span, nx_ - 1);
    const int64_t by0 = std::max<int64_t>(cy - span, 0);
    const int64_t by1 = std::min<int64_t>(cy + span, ny_ - 1);
    const double r2 = static_cast<double>(r) * static_cast<double>(r);
    for (int64_t by = by0; by <= by1; ++by) {
        for (int64_t bx = bx0; bx <= bx1; ++bx) {
            const size_t b = static_cast<size_t>(by) * static_cast<size_t>(nx_) + static_cast<size_t>(bx);
            for (uint32_t k = start_[b]; k < start_[b + 1]; ++k) {
                const uint32_t id = items_[k];
                const double dx = static_cast<double>(px_[id]) - static_cast<double>(x);
                const double dy = static_cast<double>(py_[id]) - static_cast<double>(y);
                if (dx * dx + dy * dy <= r2) out.push_back(id);
            }
        }
    }
    std::sort(out.begin(), out.end());
}

}  // namespace mal_abm_fast
