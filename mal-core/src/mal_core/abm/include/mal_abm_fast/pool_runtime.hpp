// SPDX-License-Identifier: MIT
// pool_runtime.hpp — what the engine owns when the pool route
// (plan charcas-individuales, TP section 8, DIP section 5): the pool world,
// the cohort bank, the female search parameters, the per-day forcing, the
// initial seeding of immatures into pools and the run metrics.
//
// Daily protocol (Engine::step, TP section 8):
//   rain = day_rain(day, climate_rain)      step 1 (scenario series / sample override)
//   ... the coordinator advances z with that rain ...
//   begin_day(day, temp, salinity, z)       steps 1-2 (water state of today)
//   MosquitoSubmodel::advance_day           steps 3-8 (bank, emergence, females, arrivals)
//   end_day(day)                            metric bookkeeping
#pragma once

#include <cstdint>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <string>
#include <unordered_set>
#include <vector>

#include "mal_abm_fast/pool_cohort_bank.hpp"
#include "mal_abm_fast/pool_interfaces.hpp"
#include "mal_abm_fast/pool_oviposition.hpp"
#include "mal_abm_fast/pool_registry.hpp"
#include "mal_abm_fast/pool_world.hpp"
#include "mal_abm_fast/prng.hpp"
#include "mal_abm_fast/seeding.hpp"
#include "mal_abm_fast/species_params.hpp"
#include "mal_abm_fast/wire.hpp"

namespace mal_abm_fast {

/// What the caller tells the engine about the pool route (ignored when
/// `the removed patch route`).
struct PoolRunOptions {
    uint64_t run_seed = 0;      ///< seed of the run (`--seed` + rollout): pool landscape
    std::string artifact_path;  ///< 100 m class-count artefact (`--lc-class-fractions`)
};

class PoolRuntime {
public:
    /// Grid of the env NC: `h` x `w` cells (row 0 = north). `spec` is the
    /// scenario (nullptr otherwise). Explicit scenario pools win over the
    /// artefact; with neither it throws std::runtime_error.
    PoolRuntime(const AOI& aoi, int32_t h, int32_t w, std::shared_ptr<const ScenarioSpec> spec,
                const PoolRunOptions& options);

    PoolRuntime(const PoolRuntime&) = delete;
    PoolRuntime& operator=(const PoolRuntime&) = delete;

    /// Immature stages of the detection / uniform seeding, placed in the pools
    /// of the instruction's cell on the first begin_day.
    void set_initial_immatures(std::vector<SeedInstruction> instructions) {
        initial_ = std::move(instructions);
    }

    /// Daily rain of every cell: the scenario series or sample, else `climate_rain`.
    const std::vector<float>& day_rain(int day, const std::vector<float>& climate_rain);

    /// Sets today's temperature, salinity and water state. `z` is the moisture
    /// index of the cells (overridden by `z_fixed`). Empty `salinity` = freshwater.
    /// State API: seed the scenario cohorts now (day 0) instead of at the first begin_day, so the
    /// aquatic stages are readable before the run starts. begin_day does not seed twice.
    void api_seed_now() {
        if (!seeded_) { seed_initial_(0); seeded_ = true; }
    }

    /// State API: the per-pool counters follow the registry after a pool was added.
    void api_pool_added() {
        wet_days_.resize(world_->size(), 0);
        wet_run_.resize(world_->size(), 0);
        long_runs_.resize(world_->size(), 0);
    }

    void begin_day(int day, const std::vector<float>& temp, const std::vector<float>& salinity,
                   const std::vector<float>& z);

    /// Records the water and larval metrics of the day.
    void end_day(int day);

    /// Records that the female `uid` laid a batch on `day`.
    void record_oviposition(int64_t uid, int day);

    /// Grid of the env NC (rows, columns): the cell index of a pool or adult is row * w + col.
    int32_t grid_h() const { return h_; }
    int32_t grid_w() const { return w_; }

    const IPoolWorld& world() const { return *world_; }
    PoolWorld& world_mutable() { return *world_; }
    PoolCohortBank& bank() { return bank_; }
    const PoolCohortBank& bank() const { return bank_; }
    PoolContext context() { return PoolContext{world_.get(), &bank_}; }
    // Re-derive the parameters copied from the YAML at construction (state API: an edited constant
    // takes effect at the next day boundary).
    void refresh_config();
    /// Day-boundary re-derivation of the registry from the pool constants (state API). Only a registry generated
    /// from the artefact derives from them; explicit scenario pools do not (generated_from_artifact()). A pool the
    /// configuration no longer derives is removed (with its cohorts) and its id goes to `removed`; a pool it derives
    /// again is restored, unless the state API removed it. A derived pool takes the derived values, except the fields
    /// the state API edited (api_mark_user_edit): those are kept.
    ///
    /// A pool that goes and comes back keeps its identity and its edited fields, but NOT its cohorts: they are dropped
    /// when the pool is removed, so a pool restored after n0 = 0 (and n0 = 800 again) comes back empty.
    void refresh_registry(std::vector<uint32_t>& removed);
    /// True when the registry was generated from a pool artefact (the pool law derives it); false when the scenario
    /// gives the pools one by one, in which case the pool constants have no effect.
    bool generated_from_artifact() const { return artifact_.has_value(); }
    /// State API: the fields an edit of the pool `id` gave (its position, its area). The re-derivation keeps them.
    void api_mark_user_edit(uint32_t id, bool position, bool area);
    const PoolParams& params() const { return params_; }
    const GravidSearchParams& search_params() const { return search_; }
    const DayForcing& forcing() const { return forcing_; }
    int day() const { return forcing_.day; }
    double width_m() const { return width_m_; }
    double height_m() const { return height_m_; }

    /// Writes `{metric: number}` (only the metrics that apply to this run).
    void write_metrics(const std::string& path) const;

private:
    void seed_initial_(int day);

    int32_t h_ = 0, w_ = 0;
    double width_m_ = 0.0, height_m_ = 0.0;
    std::shared_ptr<const ScenarioSpec> spec_;
    SpeciesParams species_;  ///< default_species row (salinity)
    PoolParams params_;
    GravidSearchParams search_;
    std::unique_ptr<PoolWorld> world_;
    PoolCohortBank bank_;
    Prng seed_rng_;
    uint64_t run_seed_ = 0;

    std::vector<SeedInstruction> initial_;
    // Derivation of the registry (artefact route only): the artefact and the grid it is generated on; the key and the
    // id of every generated pool; the ids that a derivation removed; the fields that the state API edited, per pool.
    std::optional<PoolArtifact> artifact_;
    GridGeometry geo_;
    std::map<PoolKey, uint32_t> id_of_;
    std::set<uint32_t> retired_;
    struct UserEdits { bool position = false; bool area = false; };
    std::map<uint32_t, UserEdits> user_edits_;
    PoolsCfg derived_cfg_;   ///< the pool constants of the last derivation (unchanged constants derive nothing)
    bool seeded_ = false;

    std::vector<float> rain_, temp_, salinity_, z_;
    DayForcing forcing_;

    // Metrics.
    std::vector<uint16_t> wet_days_, wet_run_, long_runs_;  ///< per pool, from observe_from_day
    int observed_days_ = 0;
    size_t wet_today_ = 0;
    double rain_mean_today_ = 0.0;
    std::unordered_set<int64_t> oviposited_early_;
};

}  // namespace mal_abm_fast
