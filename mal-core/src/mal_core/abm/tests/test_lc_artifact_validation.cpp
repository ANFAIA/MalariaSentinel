// SPDX-License-Identifier: MIT
// test_lc_artifact_validation.cpp — validate_lc_artifact (contract `habitat`):
// a minimal valid artefact passes; each invalid variant is rejected with a
// message that names the file and the failed check.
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

/// What to write. Empty `contract` omits the global attribute.
struct Spec {
    std::string contract = "habitat";
    std::string version = "5.0";
    std::string var = "class_count";
    nc_type type = NC_UBYTE;
    size_t classes = 9;
};

fs::path write_lc(const std::string& name, const Spec& s) {
    const fs::path path = fs::temp_directory_path() / ("lc_validation_" + name + ".nc");
    int ncid = -1;
    EXPECT_EQ(nc_create(path.c_str(), NC_NETCDF4 | NC_CLOBBER, &ncid), NC_NOERR);
    int dy = 0, dx = 0, dc = 0, var = 0;
    nc_def_dim(ncid, "block_y", 2, &dy);
    nc_def_dim(ncid, "block_x", 3, &dx);
    nc_def_dim(ncid, "class", s.classes, &dc);
    const int dims[3] = {dy, dx, dc};
    nc_def_var(ncid, s.var.c_str(), s.type, 3, dims, &var);
    if (!s.contract.empty()) {
        nc_put_att_text(ncid, NC_GLOBAL, "contract", s.contract.size(), s.contract.c_str());
    }
    nc_put_att_text(ncid, NC_GLOBAL, "contract_version", s.version.size(), s.version.c_str());
    const double bd = 0.0009;
    nc_put_att_double(ncid, NC_GLOBAL, "block_degrees", NC_DOUBLE, 1, &bd);
    const long long ix = -223, iy = 6333;
    nc_put_att_longlong(ncid, NC_GLOBAL, "origin_ix", NC_INT64, 1, &ix);
    nc_put_att_longlong(ncid, NC_GLOBAL, "origin_iy", NC_INT64, 1, &iy);
    nc_enddef(ncid);
    const size_t n = 2 * 3 * s.classes;
    if (s.type == NC_FLOAT) {
        const std::vector<float> zeros(n, 0.0F);
        nc_put_var_float(ncid, var, zeros.data());
    } else {
        const std::vector<uint8_t> zeros(n, 0);
        nc_put_var_ubyte(ncid, var, zeros.data());
    }
    nc_close(ncid);
    return path;
}

/// Runs validate_lc_artifact and returns the error message ("" when it passes).
std::string error_of(const fs::path& path) {
    try {
        validate_lc_artifact(path.string());
    } catch (const std::runtime_error& e) {
        return e.what();
    }
    return "";
}

/// Expects a rejection that names the file and the check `token`.
void expect_rejected(const fs::path& path, const std::string& token) {
    const std::string msg = error_of(path);
    EXPECT_FALSE(msg.empty()) << "expected a rejection for " << token;
    EXPECT_NE(msg.find(path.filename().string()), std::string::npos) << msg;
    EXPECT_NE(msg.find(token), std::string::npos) << msg;
    fs::remove(path);
}

}  // namespace

TEST(LcArtifactValidation, MinimalValidArtifactPasses) {
    const fs::path p = write_lc("valid", Spec{});
    EXPECT_NO_THROW(validate_lc_artifact(p.string()));
    EXPECT_NO_THROW(read_pool_artifact(p.string()));
    fs::remove(p);
}

TEST(LcArtifactValidation, MissingFileIsRejected) {
    const fs::path p = fs::temp_directory_path() / "lc_validation_does_not_exist_100m.nc";
    fs::remove(p);
    expect_rejected(p, "file not found");
}

TEST(LcArtifactValidation, WrongContractIsRejected) {
    Spec s;
    s.contract = "landcover";
    expect_rejected(write_lc("contract", s), "'contract'");
}

TEST(LcArtifactValidation, MissingContractIsRejected) {
    Spec s;
    s.contract = "";
    expect_rejected(write_lc("nocontract", s), "'contract'");
}

TEST(LcArtifactValidation, WrongContractVersionIsRejected) {
    Spec s;
    s.version = "4.0";
    expect_rejected(write_lc("version", s), "contract_version");
}

TEST(LcArtifactValidation, MissingClassCountIsRejected) {
    Spec s;
    s.var = "counts";
    expect_rejected(write_lc("novar", s), "'class_count'");
}

TEST(LcArtifactValidation, FloatDtypeIsRejected) {
    Spec s;
    s.type = NC_FLOAT;
    expect_rejected(write_lc("float", s), "uint8");
}

TEST(LcArtifactValidation, ClassCountNotNineIsRejected) {
    Spec s;
    s.classes = 8;
    expect_rejected(write_lc("classes", s), "9 classes");
}
