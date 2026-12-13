// SPDX-License-Identifier: MIT
// test_pool_artifact_reader.cpp — package C, W1 (plan charcas-individuales, DIP §7).
// Reads the committed fixture; rejects another contract version, over-full
// blocks and a missing file with a clear message.
#include <gtest/gtest.h>

#include <netcdf.h>

#include <cstdint>
#include <filesystem>
#include <stdexcept>
#include <string>
#include <vector>

#include "mal_abm_fast/pool_artifact_reader.hpp"

using namespace mal_abm_fast;
namespace fs = std::filesystem;

namespace {

fs::path fixture() {
    return fs::path(__FILE__).parent_path() / "fixtures" / "tiny_lc_class_fractions_100m.nc";
}

/// Writes an artefact with the given counts (2 x 3 x 9) and attributes.
fs::path write_nc(const std::string& name, const std::string& version,
                  const std::vector<uint8_t>& counts, bool with_origin = true) {
    const fs::path path = fs::temp_directory_path() / ("pool_reader_test_" + name + ".nc");
    int ncid = -1;
    EXPECT_EQ(nc_create(path.c_str(), NC_NETCDF4 | NC_CLOBBER, &ncid), NC_NOERR);
    int dy = 0, dx = 0, dc = 0, var = 0;
    nc_def_dim(ncid, "block_y", 2, &dy);
    nc_def_dim(ncid, "block_x", 3, &dx);
    nc_def_dim(ncid, "class", 9, &dc);
    const int dims[3] = {dy, dx, dc};
    nc_def_var(ncid, "class_count", NC_UBYTE, 3, dims, &var);
    nc_put_att_text(ncid, NC_GLOBAL, "contract", 7, "habitat");
    nc_put_att_text(ncid, NC_GLOBAL, "contract_version", version.size(), version.c_str());
    const double bd = 0.0009;
    nc_put_att_double(ncid, NC_GLOBAL, "block_degrees", NC_DOUBLE, 1, &bd);
    if (with_origin) {
        const long long ix = -223, iy = 6333;
        nc_put_att_longlong(ncid, NC_GLOBAL, "origin_ix", NC_INT64, 1, &ix);
        nc_put_att_longlong(ncid, NC_GLOBAL, "origin_iy", NC_INT64, 1, &iy);
    }
    nc_enddef(ncid);
    nc_put_var_ubyte(ncid, var, counts.data());
    nc_close(ncid);
    return path;
}

std::string error_of(const std::string& path) {
    try {
        read_pool_artifact(path);
    } catch (const std::runtime_error& e) {
        return e.what();
    }
    return "";
}

}  // namespace

TEST(PoolArtifactReader, ReadsFixtureWithKnownCounts) {
    const PoolArtifact a = read_pool_artifact(fixture().string());
    EXPECT_EQ(a.contract_version, "5.0");
    EXPECT_EQ(a.block_y, 2);
    EXPECT_EQ(a.block_x, 3);
    EXPECT_EQ(a.origin_ix, -223);
    EXPECT_EQ(a.origin_iy, 6333);
    EXPECT_DOUBLE_EQ(a.block_degrees, 0.0009);
    ASSERT_EQ(a.counts.size(), 2U * 3U * 9U);
    EXPECT_EQ(a.count(0, 0, 2), 100);   // pure grass
    EXPECT_EQ(a.count(0, 1, 0), 100);   // pure water
    EXPECT_EQ(a.count(0, 2, 4), 60);    // crops
    EXPECT_EQ(a.count(0, 2, 6), 40);    // built
    EXPECT_EQ(a.count(1, 0, 1), 100);   // trees
    EXPECT_EQ(a.count(1, 1, 3), 1);     // one flooded-vegetation pixel
    EXPECT_EQ(a.count(1, 1, 2), 50);
    EXPECT_EQ(a.count(1, 2, 2), 30);    // coastal block: 70 sea pixels are not counted
    EXPECT_EQ(a.count(0, 0, 0), 0);
}

TEST(PoolArtifactReader, RejectsOtherContractVersion) {
    const std::vector<uint8_t> counts(54, 0);
    const fs::path p = write_nc("v4", "4.0", counts);
    const std::string msg = error_of(p.string());
    EXPECT_NE(msg.find("contract_version"), std::string::npos) << msg;
    EXPECT_NE(msg.find("4.0"), std::string::npos) << msg;
    EXPECT_NE(msg.find("5.0"), std::string::npos) << msg;
    fs::remove(p);
}

TEST(PoolArtifactReader, RejectsCountsAbove100) {
    std::vector<uint8_t> counts(54, 0);
    counts[0] = 60;
    counts[1] = 41;  // block (0,0) sums to 101
    const fs::path p = write_nc("over", "5.0", counts);
    const std::string msg = error_of(p.string());
    EXPECT_NE(msg.find("> 100"), std::string::npos) << msg;
    fs::remove(p);
    std::vector<uint8_t> one_big(54, 0);
    one_big[5] = 200;
    const fs::path q = write_nc("big", "5.0", one_big);
    EXPECT_NE(error_of(q.string()).find("> 100"), std::string::npos);
    fs::remove(q);
}

TEST(PoolArtifactReader, AcceptsExactly100) {
    std::vector<uint8_t> counts(54, 0);
    counts[2] = 100;
    const fs::path p = write_nc("ok", "5.0", counts);
    EXPECT_NO_THROW(read_pool_artifact(p.string()));
    fs::remove(p);
}

TEST(PoolArtifactReader, RejectsMissingAttribute) {
    const std::vector<uint8_t> counts(54, 0);
    const fs::path p = write_nc("noorigin", "5.0", counts, /*with_origin=*/false);
    EXPECT_NE(error_of(p.string()).find("origin_ix"), std::string::npos);
    fs::remove(p);
}

TEST(PoolArtifactReader, MissingFileFailsWithClearMessage) {
    const std::string path = (fs::temp_directory_path() / "does_not_exist_100m.nc").string();
    const std::string msg = error_of(path);
    EXPECT_NE(msg.find("not found"), std::string::npos) << msg;
    EXPECT_NE(msg.find(path), std::string::npos) << msg;
    EXPECT_NE(msg.find("required"), std::string::npos) << msg;
}
