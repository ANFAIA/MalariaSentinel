// SPDX-License-Identifier: MIT
// test_swarm_site_field.cpp — the static swarm-site field (plan §8.2, Paso 8a):
// the Poisson-disk generator (explicit seed, 11 m separation, density), the
// spatial queries and the swarm_sites.json artefact (a JSON list of
// {id, x_m, y_m, marker_type}).
#include <gtest/gtest.h>

#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

#include "mal_abm_fast/swarm_site_field.hpp"

namespace {

using mal_abm_fast::SwarmSite;
using mal_abm_fast::SwarmSiteField;
using mal_abm_fast::generate_swarm_sites;
using mal_abm_fast::load_swarm_sites_json;
using mal_abm_fast::write_swarm_sites_json;

constexpr double kSep = 11.0;   // plan K-6a: Ouédraogo 2025, 11,32 m [M]

std::string tmp_path(const std::string& name) {
    const auto dir = std::filesystem::temp_directory_path() / "mal_swarm_field_test";
    std::filesystem::create_directories(dir);
    return (dir / name).string();
}

TEST(SwarmSiteField, GeneratesTheDensityAskedFor) {
    // 2 km x 3 km = 6 km2 at 40 per km2 -> 240 markers.
    const auto g = generate_swarm_sites(2000.0, 3000.0, 40.0, kSep, 7);
    EXPECT_EQ(g.target, 240);
    EXPECT_EQ(g.sites.size(), 240u);
    EXPECT_FALSE(g.saturated);
    for (const SwarmSite& s : g.sites) {
        EXPECT_GE(s.x_m, 0.0); EXPECT_LT(s.x_m, 2000.0);
        EXPECT_GE(s.y_m, 0.0); EXPECT_LT(s.y_m, 3000.0);
        EXPECT_FALSE(s.marker_type.empty());
    }
}

TEST(SwarmSiteField, NoTwoMarkersCloserThanTheMinimumSeparation) {
    // A dense field (3000 per km2: ~55 % of the jamming limit) still honours 11 m.
    const auto g = generate_swarm_sites(500.0, 500.0, 3000.0, kSep, 11);
    ASSERT_GT(g.sites.size(), 500u);
    const SwarmSiteField f(g.sites);
    EXPECT_GE(f.min_pair_distance(), kSep);
}

TEST(SwarmSiteField, IsDeterministicInTheExplicitSeed) {
    const auto a = generate_swarm_sites(1000.0, 1000.0, 200.0, kSep, 5);
    const auto b = generate_swarm_sites(1000.0, 1000.0, 200.0, kSep, 5);
    const auto c = generate_swarm_sites(1000.0, 1000.0, 200.0, kSep, 6);
    ASSERT_EQ(a.sites.size(), b.sites.size());
    for (size_t i = 0; i < a.sites.size(); ++i) {
        EXPECT_EQ(a.sites[i].x_m, b.sites[i].x_m);
        EXPECT_EQ(a.sites[i].y_m, b.sites[i].y_m);
        EXPECT_EQ(a.sites[i].marker_type, b.sites[i].marker_type);
    }
    EXPECT_NE(a.sites[0].x_m, c.sites[0].x_m);
}

TEST(SwarmSiteField, ZeroDensityIsAnEmptyFieldAndBadArgumentsThrow) {
    EXPECT_TRUE(generate_swarm_sites(1000.0, 1000.0, 0.0, kSep, 1).sites.empty());
    EXPECT_THROW(generate_swarm_sites(1000.0, 1000.0, -1.0, kSep, 1), std::invalid_argument);
    EXPECT_THROW(generate_swarm_sites(0.0, 1000.0, 1.0, kSep, 1), std::invalid_argument);
    EXPECT_THROW(generate_swarm_sites(1000.0, 1000.0, 1.0, -1.0, 1), std::invalid_argument);
}

TEST(SwarmSiteField, ZeroSeparationIsPurePoissonWithMeanDensityTimesArea) {
    // 775 per km2 over 4 km2 -> mean 3100 sites; the realised count is a Poisson draw.
    double sum = 0.0;
    const int kTrials = 40;
    for (int t = 0; t < kTrials; ++t) {
        const auto g = generate_swarm_sites(2000.0, 2000.0, 775.0, 0.0, 100 + static_cast<uint64_t>(t));
        sum += static_cast<double>(g.sites.size());
        EXPECT_FALSE(g.saturated);
    }
    EXPECT_NEAR(sum / kTrials, 3100.0, 3100.0 * 0.02);
    // Same seed, same field.
    EXPECT_EQ(generate_swarm_sites(2000.0, 2000.0, 775.0, 0.0, 7).sites.size(),
              generate_swarm_sites(2000.0, 2000.0, 775.0, 0.0, 7).sites.size());
}

TEST(SwarmSiteField, ReportsSaturationWhenTheSeparationLeavesNoRoom) {
    // 50 m x 50 m cannot hold 400 markers 11 m apart.
    const auto g = generate_swarm_sites(50.0, 50.0, 160000.0, kSep, 3);
    EXPECT_TRUE(g.saturated);
    EXPECT_LT(g.sites.size(), static_cast<size_t>(g.target));
    EXPECT_GE(SwarmSiteField(g.sites).min_pair_distance(), kSep);
}

TEST(SwarmSiteField, QueryReturnsTheSitesWithinTheRadiusAscending) {
    std::vector<SwarmSite> v = {{10, 0.0, 0.0, "well"}, {11, 30.0, 0.0, "well"},
                                {12, 49.9, 0.0, "refuse_heap"}, {13, 50.1, 0.0, "firewood_pile"},
                                {14, 500.0, 500.0, "well"}};
    const SwarmSiteField f(v);
    std::vector<int32_t> hits;
    f.query(0.0, 0.0, 50.0, hits);
    ASSERT_EQ(hits.size(), 3u);
    EXPECT_EQ(hits[0], 0); EXPECT_EQ(hits[1], 1); EXPECT_EQ(hits[2], 2);
    EXPECT_EQ(f.index_of(13), 3);
    EXPECT_EQ(f.index_of(99), -1);
    EXPECT_EQ(f.nearest_within(29.0, 1.0, 5.0), 1);
    EXPECT_EQ(f.nearest_within(200.0, 200.0, 5.0), -1);
}

TEST(SwarmSiteField, RejectsRepeatedAndNegativeIds) {
    EXPECT_THROW(SwarmSiteField({{1, 0, 0, "a"}, {1, 5, 5, "b"}}), std::invalid_argument);
    EXPECT_THROW(SwarmSiteField({{-1, 0, 0, "a"}}), std::invalid_argument);
}

TEST(SwarmSiteField, JsonArtefactRoundTripsAsAList) {
    const auto g = generate_swarm_sites(800.0, 600.0, 300.0, kSep, 9);
    const std::string path = tmp_path("roundtrip.json");
    write_swarm_sites_json(path, g.sites);
    std::ifstream in(path);
    const std::string head((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    EXPECT_EQ(head.front(), '[');   // plan §Paso 8: a JSON LIST, not an object
    const auto back = load_swarm_sites_json(path, 800.0, 600.0);
    ASSERT_EQ(back.size(), g.sites.size());
    for (size_t i = 0; i < back.size(); ++i) {
        EXPECT_EQ(back[i].id, g.sites[i].id);
        EXPECT_DOUBLE_EQ(back[i].x_m, g.sites[i].x_m);
        EXPECT_DOUBLE_EQ(back[i].y_m, g.sites[i].y_m);
        EXPECT_EQ(back[i].marker_type, g.sites[i].marker_type);
    }
}

TEST(SwarmSiteField, LoaderIsStrictAndNamesThePath) {
    const std::string path = tmp_path("bad.json");
    auto write = [&](const std::string& text) { std::ofstream(path) << text; };
    auto message = [&](double w = 0.0, double h = 0.0) {
        try { load_swarm_sites_json(path, w, h); } catch (const std::runtime_error& e) { return std::string(e.what()); }
        return std::string();
    };
    write(R"({"sites": []})");
    EXPECT_NE(message().find("expected a JSON list"), std::string::npos);
    write(R"([{"id": 0, "x_m": 1, "y_m": 1}])");
    EXPECT_NE(message().find("$[0].marker_type"), std::string::npos);
    write(R"([{"id": 0, "x_m": 1, "y_m": 1, "marker_type": "well", "extra": 1}])");
    EXPECT_NE(message().find("unknown key"), std::string::npos);
    write(R"([{"id": 0, "x_m": 1, "y_m": 1, "marker_type": "well"}, {"id": 0, "x_m": 9, "y_m": 9, "marker_type": "well"}])");
    EXPECT_NE(message().find("repeated id"), std::string::npos);
    write(R"([{"id": 0, "x_m": 5000, "y_m": 1, "marker_type": "well"}])");
    EXPECT_NE(message(1000.0, 1000.0).find("outside the AOI"), std::string::npos);
    EXPECT_THROW(load_swarm_sites_json(tmp_path("missing.json")), std::runtime_error);
}

}  // namespace
