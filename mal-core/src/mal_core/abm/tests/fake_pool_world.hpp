// SPDX-License-Identifier: MIT
// fake_pool_world.hpp — in-memory IPoolWorld for the W1 tests of packages D and E
// (plan charcas-individuales, DIP §2). Pools, water state, dry streaks and
// salinity are set by hand.
#pragma once

#include <algorithm>
#include <cmath>
#include <vector>

#include "mal_abm_fast/pool_interfaces.hpp"

namespace mal_abm_fast::testing {

class FakePoolWorld final : public IPoolWorld {
public:
    /// Adds a pool and returns its id. Ids are consecutive from 0.
    uint32_t add(float x, float y, float area_m2, PoolType type = PoolType::Open,
                 bool wet = true, float salinity = 0.0F, uint32_t cell = 0, float xi = 0.5F) {
        Pool p;
        p.id = static_cast<uint32_t>(pools_.size());
        p.x = x;
        p.y = y;
        p.area_m2 = area_m2;
        p.xi = xi;
        p.type = type;
        p.cell = cell;
        pools_.push_back(p);
        wet_.push_back(wet);
        dry_.push_back(wet ? 0 : 1);
        sal_.push_back(salinity);
        return p.id;
    }
    void set_wet(uint32_t id, bool wet, int dry_streak = 0) {
        wet_[id] = wet;
        dry_[id] = wet ? 0 : std::max(dry_streak, 1);
    }
    void set_salinity(uint32_t id, float psu) { sal_[id] = psu; }

    const Pool& pool(uint32_t id) const override { return pools_[id]; }
    size_t size() const override { return pools_.size(); }
    bool is_wet(uint32_t id) const override { return wet_[id]; }
    int dry_streak_days(uint32_t id) const override { return dry_[id]; }
    float salinity_psu(uint32_t id) const override { return sal_[id]; }
    void wet_pools_within(float x, float y, float r, std::vector<uint32_t>& out) const override {
        out.clear();
        for (const Pool& p : pools_) {
            if (!wet_[p.id]) continue;
            const float dx = p.x - x;
            const float dy = p.y - y;
            if (std::sqrt(dx * dx + dy * dy) <= r) out.push_back(p.id);
        }
    }

private:
    std::vector<Pool> pools_;
    std::vector<bool> wet_;
    std::vector<int> dry_;
    std::vector<float> sal_;
};

}  // namespace mal_abm_fast::testing
