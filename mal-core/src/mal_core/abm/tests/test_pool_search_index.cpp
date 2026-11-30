// SPDX-License-Identifier: MIT
// test_pool_search_index.cpp — package C, W1 (plan charcas-individuales, DIP §7).
// Radius query at the 70 m perception radius: a pool at 69 m is found, one at
// 71 m is not, in four positions of the query relative to the bin edges.
#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>
#include <vector>

#include "mal_abm_fast/pool_search_index.hpp"
#include "mal_abm_fast/prng.hpp"

using namespace mal_abm_fast;

namespace {

constexpr float kRp = 70.0F;

std::vector<Pool> make_pools(const std::vector<std::pair<float, float>>& xy) {
    std::vector<Pool> v;
    for (const auto& [x, y] : xy) {
        Pool p;
        p.id = static_cast<uint32_t>(v.size());
        p.x = x;
        p.y = y;
        v.push_back(p);
    }
    return v;
}

}  // namespace

TEST(PoolSearchIndex, Radius69FoundAnd71NotInFourBinPositions) {
    // Anchor pool 0 at the origin fixes the bin lattice (edges at multiples of 70 m).
    struct Pos {
        const char* name;
        float qx, qy;
    };
    const Pos positions[] = {
        {"bin centre", 595.0F, 595.0F},          // 70 * 8.5
        {"bin edge", 560.0F, 595.0F},            // x on the edge between bins 7 and 8
        {"bin corner", 560.0F, 560.0F},          // corner of four bins
        {"crossing bins", 555.0F, 595.0F},       // the 69 m pool lands in the next bin
    };
    const float inv_sqrt2 = static_cast<float>(1.0 / std::sqrt(2.0));
    const float dirs[][2] = {{1, 0}, {-1, 0}, {0, 1}, {0, -1}, {inv_sqrt2, inv_sqrt2}, {-inv_sqrt2, inv_sqrt2}};
    for (const Pos& pos : positions) {
        for (const auto& d : dirs) {
            const std::vector<Pool> pools = make_pools({{0.0F, 0.0F},
                                                        {pos.qx + 69.0F * d[0], pos.qy + 69.0F * d[1]},
                                                        {pos.qx + 71.0F * d[0], pos.qy + 71.0F * d[1]}});
            const PoolSearchIndex idx(pools, kRp);
            std::vector<uint32_t> out;
            idx.query(pos.qx, pos.qy, kRp, out);
            ASSERT_EQ(out.size(), 1U) << pos.name << " dir (" << d[0] << "," << d[1] << ")";
            EXPECT_EQ(out[0], 1U) << pos.name;
        }
    }
}

TEST(PoolSearchIndex, ExactlyAtRadiusIsInsideAndSortedByIdAscending) {
    const std::vector<Pool> pools = make_pools({{0.0F, 0.0F}, {170.0F, 100.0F}, {100.0F, 130.0F},
                                                {100.0F, 100.0F}, {30.0F, 100.0F}, {101.0F, 99.0F}});
    const PoolSearchIndex idx(pools, kRp);
    std::vector<uint32_t> out = {99, 98};  // must be cleared
    idx.query(100.0F, 100.0F, kRp, out);
    EXPECT_EQ(out, (std::vector<uint32_t>{1, 2, 3, 4, 5}));  // 70 m exactly: inclusive
    idx.query(100.0F, 100.0F, 10.0F, out);
    EXPECT_EQ(out, (std::vector<uint32_t>{3, 5}));
}

TEST(PoolSearchIndex, MatchesBruteForceIncludingRadiusLargerThanBinAndOutsideQueries) {
    Prng rng(2024);
    std::vector<std::pair<float, float>> xy;
    for (int i = 0; i < 3000; ++i) {
        xy.emplace_back(static_cast<float>(rng.uniform_double() * 3000.0 - 500.0),
                        static_cast<float>(rng.uniform_double() * 2000.0));
    }
    const std::vector<Pool> pools = make_pools(xy);
    const PoolSearchIndex idx(pools, kRp);
    std::vector<uint32_t> out;
    for (int q = 0; q < 300; ++q) {
        const float x = static_cast<float>(rng.uniform_double() * 4000.0 - 1000.0);  // some outside
        const float y = static_cast<float>(rng.uniform_double() * 3000.0 - 500.0);
        const float r = (q % 3 == 0) ? 150.0F : kRp;  // r > bin size too
        idx.query(x, y, r, out);
        std::vector<uint32_t> want;
        for (const Pool& p : pools) {
            const double dx = static_cast<double>(p.x) - static_cast<double>(x);
            const double dy = static_cast<double>(p.y) - static_cast<double>(y);
            if (dx * dx + dy * dy <= static_cast<double>(r) * static_cast<double>(r)) want.push_back(p.id);
        }
        EXPECT_EQ(out, want) << "query " << q;
    }
}

TEST(PoolSearchIndex, EmptyAndInvalid) {
    const PoolSearchIndex empty(std::vector<Pool>{}, kRp);
    std::vector<uint32_t> out = {1};
    empty.query(0, 0, kRp, out);
    EXPECT_TRUE(out.empty());
    EXPECT_THROW(PoolSearchIndex(std::vector<Pool>{}, 0.0), std::invalid_argument);
}
