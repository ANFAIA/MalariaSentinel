// SPDX-License-Identifier: MIT
// pool_interfaces.hpp — frozen contracts of the individual breeding-pool model
// (plan docs/plans/in-process/charcas-individuales.md, DIP §2).
//
// Packages C (registry / world), D (cohort bank) and E (female behaviour) build
// against THESE interfaces in W1; the integrator wires them in W2. Changing a
// signature here is a contract change: ask the integrator in the package report.
#pragma once

#include <cstddef>
#include <cstdint>
#include <vector>

#include "mal_abm_fast/config.hpp"

namespace mal_abm_fast {

struct SpeciesParams;  // species_params.hpp

/// Breeding-pool type. The value is part of the pool seed (mix64) and of the
/// id ordering, so it is frozen. Weight key in `species.neutral.weights`:
/// Open->open_pluvial, Crop->crop_pluvial, Urban->urban_persistent,
/// Surface->surface_persistent, Wetland->wetland_persistent.
enum class PoolType : uint8_t { Open = 0, Crop = 1, Urban = 2, Surface = 3, Wetland = 4 };

/// One breeding pool. `id` is the index in the flat array ordered by
/// (iy, ix, type, j); permanent pools of a block follow its random pools.
struct Pool {
    uint32_t id = 0;
    float x = 0.0F;        ///< local metres (east)
    float y = 0.0F;        ///< local metres (north)
    float area_m2 = 0.0F;  ///< water surface (m2)
    float xi = 0.0F;       ///< persistence threshold in [0,1); 0 = permanent
    PoolType type = PoolType::Open;
    uint32_t cell = 0;     ///< flat index (row * width + col) of the 1 km cell
};

/// Read-only view of the pool landscape for a given day.
class IPoolWorld {
public:
    virtual ~IPoolWorld() = default;
    virtual const Pool& pool(uint32_t id) const = 0;
    virtual size_t size() const = 0;
    /// Water state of today: z[cell] >= xi.
    virtual bool is_wet(uint32_t id) const = 0;
    /// Consecutive dry days up to and including today (0 if wet).
    virtual int dry_streak_days(uint32_t id) const = 0;
    /// Salinity (psu) of the pool's cell today.
    virtual float salinity_psu(uint32_t id) const = 0;
    /// Appends to `out` (cleared first) the ids of WET pools at distance <= r
    /// from (x, y), sorted by id ascending (deterministic order for the draw).
    virtual void wet_pools_within(float x, float y, float r, std::vector<uint32_t>& out) const = 0;
};

/// Per-cell forcing of the day (same cell order as the env NC).
struct DayForcing {
    int day = 0;
    size_t n_cells = 0;
    const float* rain_mm = nullptr;
    const float* temp_c = nullptr;
    const float* salinity_psu = nullptr;
};

/// A batch of immature stages entering a pool today.
struct Lot {
    uint32_t pool_id = 0;
    int day = 0;
    float count = 0.0F;
    /// true: eggs (contribute count*(1-egg_daily_mort)^d_egg to N and start as
    /// eggs); false: enter as L1 (E20, initial seeding) and contribute `count`.
    bool is_eggs = true;
};

/// Adults emerging from a pool today.
struct Emergence {
    uint32_t pool_id = 0;
    uint32_t n = 0;
};

/// Parameters shared by C, D and E (all from model_constants.yaml).
struct PoolParams {
    LarvaCfg larva;
    RainLossCfg rain_loss;
    CohortCfg cohort;
    AquaticStressCfg aquatic_stress;
    AquaticStagesCfg aquatic_stages;
    OvipositionCfg oviposition;
    const SpeciesParams* species = nullptr;  ///< `default_species` row (salinity)
};

/// Per-pool aquatic cohort bank (steps 3-6 and 8 of the daily order, TP §8).
class IPoolBank {
public:
    virtual ~IPoolBank() = default;
    /// Queues a lot arriving today (consumed by resolve_arrivals).
    virtual void add_lot(const Lot& lot) = 0;
    /// Steps 3-6: rain loss, desiccation, mortalities, development, merge, emergence.
    virtual void advance_day(const IPoolWorld& world, const DayForcing& forcing,
                             const PoolParams& params) = 0;
    /// Step 8: computes N and p per pool with lots today and creates the sub-cohorts.
    virtual void resolve_arrivals(const IPoolWorld& world, const PoolParams& params) = 0;
    /// Adults emerged by the last advance_day (cleared on read).
    virtual std::vector<Emergence> collect_emergence() = 0;
    /// Alive L1-L4 larvae of a pool.
    virtual uint64_t larvae_alive(uint32_t pool_id) const = 0;
};

/// What the engine hands to the female submodel when pools are enabled (W2);
/// null before the engine has built the pools.
struct PoolContext {
    IPoolWorld* world = nullptr;
    IPoolBank* bank = nullptr;
};

}  // namespace mal_abm_fast
