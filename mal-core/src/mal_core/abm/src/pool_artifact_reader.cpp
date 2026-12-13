// SPDX-License-Identifier: MIT
// pool_artifact_reader.cpp — see pool_artifact_reader.hpp.
#include "mal_abm_fast/pool_artifact_reader.hpp"

#include <netcdf.h>

#include <filesystem>
#include <mutex>
#include <stdexcept>
#include <string>

namespace mal_abm_fast {

namespace {

struct NcFile {
    int id = -1;
    ~NcFile() {
        if (id >= 0) nc_close(id);
    }
};

[[noreturn]] void fail(const std::string& path, const std::string& what) {
    throw std::runtime_error("pool artefact '" + path + "': " + what);
}

void check(int status, const std::string& path, const std::string& what) {
    if (status != NC_NOERR) fail(path, what + " (" + nc_strerror(status) + ")");
}

std::string read_text_attr(int ncid, const std::string& path, const char* name) {
    size_t len = 0;
    if (nc_inq_attlen(ncid, NC_GLOBAL, name, &len) != NC_NOERR) {
        fail(path, std::string("missing global attribute '") + name + "'");
    }
    std::string s(len, '\0');
    check(nc_get_att_text(ncid, NC_GLOBAL, name, s.data()), path,
          std::string("cannot read attribute '") + name + "'");
    return s;
}

double read_double_attr(int ncid, const std::string& path, const char* name) {
    double v = 0.0;
    if (nc_get_att_double(ncid, NC_GLOBAL, name, &v) != NC_NOERR) {
        fail(path, std::string("missing or non-numeric global attribute '") + name + "'");
    }
    return v;
}

int64_t read_int_attr(int ncid, const std::string& path, const char* name) {
    long long v = 0;
    if (nc_get_att_longlong(ncid, NC_GLOBAL, name, &v) != NC_NOERR) {
        fail(path, std::string("missing or non-integer global attribute '") + name + "'");
    }
    return static_cast<int64_t>(v);
}

}  // namespace

PoolArtifact read_pool_artifact(const std::string& path, const std::string& expected_version) {
    // netCDF-C is not thread-safe: the rollouts of a run build their pools in
    // parallel, so every read of the artefact is serialised here.
    static std::mutex netcdf_mutex;
    std::lock_guard<std::mutex> lock(netcdf_mutex);
    if (!std::filesystem::exists(path)) {
        fail(path, "file not found. The 100 m class-count artefact is required to generate "
                   "breeding pools (run the ingest step that writes contract 'habitat' " +
                       expected_version + ")");
    }
    NcFile f;
    check(nc_open(path.c_str(), NC_NOWRITE, &f.id), path, "cannot open as NetCDF");

    const std::string contract = read_text_attr(f.id, path, "contract");
    if (contract != "habitat") {
        fail(path, "global attribute 'contract' is '" + contract + "', expected 'habitat'");
    }

    PoolArtifact out;
    out.contract_version = read_text_attr(f.id, path, "contract_version");
    if (out.contract_version != expected_version) {
        fail(path, "contract_version is '" + out.contract_version + "', expected '" +
                       expected_version + "'");
    }
    out.block_degrees = read_double_attr(f.id, path, "block_degrees");
    if (!(out.block_degrees > 0.0)) fail(path, "block_degrees must be > 0");
    out.origin_ix = read_int_attr(f.id, path, "origin_ix");
    out.origin_iy = read_int_attr(f.id, path, "origin_iy");

    int varid = -1;
    check(nc_inq_varid(f.id, "class_count", &varid), path, "missing variable 'class_count'");
    int ndims = 0;
    nc_type xtype = NC_NAT;
    int dimids[NC_MAX_VAR_DIMS] = {};
    check(nc_inq_var(f.id, varid, nullptr, &xtype, &ndims, dimids, nullptr), path,
          "cannot inspect 'class_count'");
    if (ndims != 3) fail(path, "'class_count' must have 3 dimensions (block_y, block_x, class)");
    std::string dim_names[3];
    for (int d = 0; d < 3; ++d) {
        char name[NC_MAX_NAME + 1] = {};
        check(nc_inq_dimname(f.id, dimids[d], name), path, "cannot read dimension name");
        dim_names[d] = name;
    }
    if (dim_names[0] != "block_y" || dim_names[1] != "block_x" || dim_names[2] != "class") {
        fail(path, "'class_count' dimensions are (" + dim_names[0] + ", " + dim_names[1] + ", " +
                       dim_names[2] + "), expected (block_y, block_x, class)");
    }
    if (xtype != NC_UBYTE) fail(path, "'class_count' must be uint8");
    size_t dims[3] = {0, 0, 0};
    for (int d = 0; d < 3; ++d) {
        check(nc_inq_dimlen(f.id, dimids[d], &dims[d]), path, "cannot read dimension length");
    }
    if (dims[2] != static_cast<size_t>(kPoolClasses)) {
        fail(path, "'class_count' must have 9 classes, found " + std::to_string(dims[2]));
    }
    out.block_y = static_cast<int32_t>(dims[0]);
    out.block_x = static_cast<int32_t>(dims[1]);
    out.counts.assign(dims[0] * dims[1] * dims[2], 0);
    check(nc_get_var_ubyte(f.id, varid, out.counts.data()), path, "cannot read 'class_count'");

    for (int32_t by = 0; by < out.block_y; ++by) {
        for (int32_t bx = 0; bx < out.block_x; ++bx) {
            int sum = 0;
            for (int c = 0; c < kPoolClasses; ++c) sum += out.count(by, bx, c);
            if (sum > 100) {
                fail(path, "block (row " + std::to_string(by) + ", col " + std::to_string(bx) +
                               ") has class counts summing to " + std::to_string(sum) +
                               " > 100");
            }
        }
    }
    return out;
}

void validate_lc_artifact(const std::string& path) {
    // Same checks as the reader, without any use of the counts beyond the
    // block-sum check: the pools are not built.
    (void)read_pool_artifact(path, kPoolArtifactVersion);
}

}  // namespace mal_abm_fast
