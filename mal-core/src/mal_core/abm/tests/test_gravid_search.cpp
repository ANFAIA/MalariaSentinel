// SPDX-License-Identifier: MIT
// test_gravid_search.cpp — W0 placeholder of package E; replaced in W1 (plan charcas-individuales, DIP §7).
#include <gtest/gtest.h>

#include "mal_abm_fast/pool_oviposition.hpp"
#include "fake_pool_world.hpp"

TEST(GravidSearch, W0StubCompiles) {
    mal_abm_fast::testing::FakePoolWorld w;
    const uint32_t id = w.add(0.0F, 0.0F, 3.8F);
    EXPECT_TRUE(w.is_wet(id));
}
