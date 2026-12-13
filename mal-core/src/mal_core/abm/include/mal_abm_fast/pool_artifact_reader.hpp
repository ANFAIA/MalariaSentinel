// SPDX-License-Identifier: MIT
// pool_artifact_reader.hpp — reader of the 100 m land-cover class-count artefact
// (contract `habitat` 5.0; plan charcas-individuales, TP §7, DIP §2/§4).
//
// The artefact is a NetCDF4 file with
//   class_count (block_y, block_x, class=9)  uint8   Dynamic World pixel counts
//                                                      (0..100 per class, sum <= 100 per block)
// and global attributes `contract_version`, `block_degrees`, `origin_ix`,
// `origin_iy` (geographic block index of block (0, 0): ix = floor(lon / block_degrees),
// iy = floor(lat / block_degrees)). block_y grows NORTH (row 0 = southernmost).
// `env_reader.*` does not change; this reader is independent of it.
#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace mal_abm_fast {

/// Number of Dynamic World classes in the artefact (index order of TP §3):
/// 0 water, 1 trees, 2 grass, 3 flooded vegetation, 4 crops, 5 shrub,
/// 6 built, 7 bare, 8 snow/ice.
inline constexpr int kPoolClasses = 9;
inline constexpr int kDwWater = 0;
inline constexpr int kDwGrass = 2;
inline constexpr int kDwFlooded = 3;
inline constexpr int kDwCrops = 4;
inline constexpr int kDwShrub = 5;
inline constexpr int kDwBuilt = 6;
inline constexpr int kDwBare = 7;

/// Contract version this reader accepts by default (`contracts.habitat`).
inline constexpr const char* kPoolArtifactVersion = "5.0";

struct PoolArtifact {
    std::string contract_version;
    double block_degrees = 0.0;
    int64_t origin_ix = 0;  ///< geographic block index (x) of block column 0
    int64_t origin_iy = 0;  ///< geographic block index (y) of block row 0
    int32_t block_x = 0;
    int32_t block_y = 0;
    /// Row-major (block_y, block_x, 9) counts.
    std::vector<uint8_t> counts;

    uint8_t count(int32_t by, int32_t bx, int cls) const {
        return counts[(static_cast<size_t>(by) * static_cast<size_t>(block_x) +
                       static_cast<size_t>(bx)) *
                          static_cast<size_t>(kPoolClasses) +
                      static_cast<size_t>(cls)];
    }
};

/// Reads and validates the artefact. Throws std::runtime_error with a message
/// that names the file and the failed check when: the file is missing or
/// unreadable, global `contract` is not 'habitat', a required variable or
/// attribute is absent, `contract_version != expected_version`, the dimensions
/// are not (block_y, block_x, class=9), `class_count` is not uint8, or any
/// block's counts sum to more than 100.
PoolArtifact read_pool_artifact(const std::string& path,
                                const std::string& expected_version = kPoolArtifactVersion);

/// Validates the 100 m class-count artefact at `path` against the contract
/// `habitat` (version kPoolArtifactVersion) with every check of
/// read_pool_artifact, without building the pool world. Throws
/// std::runtime_error with the same messages as the reader.
void validate_lc_artifact(const std::string& path);

}  // namespace mal_abm_fast
