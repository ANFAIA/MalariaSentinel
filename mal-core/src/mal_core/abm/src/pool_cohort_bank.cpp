// SPDX-License-Identifier: MIT
// pool_cohort_bank.cpp — per-pool aquatic cohort bank (package D).
//
// Daily order inside advance_day (TP §8, steps 3-6):
//   3. rain loss          wet pools, R > 0: Binomial(n, l(R) * r_stage)
//   4. desiccation        dry pools; development paused
//   5. egg / pupa mortality; larval survival exp(dphi * (ln p + ln s_hat));
//      development, promotion (with carry-over of the excess development)
//   6. emergence          pupae that complete their stage
// followed by the merge of compatible sub-cohorts. resolve_arrivals is step 8.
//
// Determinism: one Prng stream seeded with derive_substream_seed(master, ...);
// sub-cohorts are always visited in the sorted order of sort_cohorts(), never
// in the iteration order of an unordered container.
#include <set>
#include "mal_abm_fast/pool_cohort_bank.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <limits>
#include <numeric>
#include <stdexcept>
#include <string>
#include <tuple>

#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/pool_aquatic.hpp"
#include "mal_abm_fast/species_params.hpp"
#include "mal_abm_fast/thermal_responses.hpp"

namespace mal_abm_fast {

namespace {

constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();

int64_t binomial_draw(Prng& rng, int64_t n, double p) {
    if (n <= 0 || !(p > 0.0)) return 0;
    if (p >= 1.0) return n;
    constexpr int64_t kChunk = std::numeric_limits<int>::max();
    int64_t total = 0;
    while (n > 0) {
        const int64_t m = std::min(n, kChunk);
        total += rng.binomial(static_cast<int>(m), p);
        n -= m;
    }
    return total;
}

int64_t remove_deaths(PoolCohortBank::SubCohort& c, int64_t deaths) {
    const int64_t removed = std::min(deaths, c.count);
    c.count -= removed;
    return removed;
}

double larval_phi(const PoolCohortBank::SubCohort& c, int n_instars) {
    switch (c.stage) {
        case AquaticStage::EGG: return 0.0;
        case AquaticStage::PUPA: return 1.0;
        case AquaticStage::LARVA: break;
    }
    return (static_cast<double>(c.instar) - 1.0 + c.development) / static_cast<double>(n_instars);
}

bool lnp_close(double a, double b, double tol) {
    if (a == b) return true;
    if (!std::isfinite(a) || !std::isfinite(b)) return false;
    return std::fabs(a - b) < tol;
}

}  // namespace

PoolCohortBank::PoolCohortBank() : PoolCohortBank(Options{}) {}

PoolCohortBank::PoolCohortBank(const Options& options)
    : options_(options), rng_(derive_substream_seed(options.master_seed, "pool_bank/aquatic")) {}

double PoolCohortBank::development_rate(AquaticStage stage, float temp_c) const {
    if (options_.rate_override) return options_.rate_override(stage, temp_c);
    if (!std::isfinite(temp_c)) return 0.0;
    switch (stage) {
        case AquaticStage::EGG: return egg_development_rate(temp_c);
        case AquaticStage::LARVA: return larva_development_rate(temp_c);
        case AquaticStage::PUPA: return pupa_development_rate(temp_c);
    }
    return 0.0;
}

void PoolCohortBank::add_lot(const Lot& lot) { lots_.push_back(lot); }

void PoolCohortBank::add_subcohort(uint32_t pool_id, int arrival_day, AquaticStage stage,
                                   uint8_t instar, int64_t count, double development, double ln_p,
                                   int n_instars) {
    if (count <= 0) return;
    SubCohort c;
    c.pool_id = pool_id;
    c.arrival_day = arrival_day;
    c.stage = stage;
    c.instar = stage == AquaticStage::LARVA ? instar : 0;
    c.count = count;
    c.development = development;
    c.ln_p = ln_p;
    c.phi = larval_phi(c, n_instars);
    c.seeded = stage == AquaticStage::LARVA;
    cohorts_.push_back(c);
    if (c.seeded) larvae_entered_ += static_cast<uint64_t>(count);
    sort_cohorts();
}

void PoolCohortBank::assign_uids() {
    std::set<uint64_t> seen;
    for (SubCohort& c : cohorts_) {
        if (c.uid == 0 || !seen.insert(c.uid).second) {
            c.uid = next_uid_++;
            seen.insert(c.uid);
        }
    }
}

uint64_t PoolCohortBank::api_add(uint32_t pool_id, int arrival_day, AquaticStage stage, uint8_t instar,
                                 int64_t count, double development, double ln_p, int n_instars) {
    if (count <= 0) return 0;
    assign_uids();
    const uint64_t uid = next_uid_++;
    add_subcohort(pool_id, arrival_day, stage, instar, count, development, ln_p, n_instars);
    // add_subcohort sorts: find the one that has no uid yet and give it the reserved one.
    for (SubCohort& c : cohorts_) {
        if (c.uid == 0) { c.uid = uid; break; }
    }
    return uid;
}

bool PoolCohortBank::api_set_count(uint64_t uid, int64_t count) {
    for (size_t i = 0; i < cohorts_.size(); ++i) {
        if (cohorts_[i].uid != uid) continue;
        if (count <= 0) cohorts_.erase(cohorts_.begin() + static_cast<std::ptrdiff_t>(i));
        else cohorts_[i].count = count;
        return true;
    }
    return false;
}

void PoolCohortBank::api_remove_pool(uint32_t pool_id) {
    cohorts_.erase(std::remove_if(cohorts_.begin(), cohorts_.end(),
                                  [&](const SubCohort& c) { return c.pool_id == pool_id; }),
                   cohorts_.end());
}

void PoolCohortBank::api_remove_pools(const std::vector<uint8_t>& gone) {
    cohorts_.erase(std::remove_if(cohorts_.begin(), cohorts_.end(),
                                  [&](const SubCohort& c) {
                                      return c.pool_id < gone.size() && gone[c.pool_id] != 0;
                                  }),
                   cohorts_.end());
}

void PoolCohortBank::sort_cohorts() {
    std::sort(cohorts_.begin(), cohorts_.end(), [](const SubCohort& a, const SubCohort& b) {
        return std::make_tuple(a.pool_id, a.arrival_day, static_cast<int>(a.stage), a.instar,
                               a.development, a.ln_p, a.count, a.seeded) <
               std::make_tuple(b.pool_id, b.arrival_day, static_cast<int>(b.stage), b.instar,
                               b.development, b.ln_p, b.count, b.seeded);
    });
}

void PoolCohortBank::merge_cohorts(const PoolParams& params) {
    const double tol_dev = params.cohort.merge_tolerance;
    const double tol_lnp = params.cohort.merge_lnp_tolerance;
    std::vector<size_t> order(cohorts_.size());
    std::iota(order.begin(), order.end(), size_t{0});
    std::sort(order.begin(), order.end(), [&](size_t i, size_t j) {
        const SubCohort& a = cohorts_[i];
        const SubCohort& b = cohorts_[j];
        return std::make_tuple(a.pool_id, static_cast<int>(a.stage), a.instar, a.development,
                               a.ln_p, a.arrival_day, a.count, a.seeded) <
               std::make_tuple(b.pool_id, static_cast<int>(b.stage), b.instar, b.development,
                               b.ln_p, b.arrival_day, b.count, b.seeded);
    });
    std::vector<SubCohort> out;
    out.reserve(cohorts_.size());
    size_t group_start = 0;
    for (const size_t idx : order) {
        const SubCohort& c = cohorts_[idx];
        if (c.count <= 0) continue;
        if (!out.empty() && (out.back().pool_id != c.pool_id || out.back().stage != c.stage ||
                             out.back().instar != c.instar)) {
            group_start = out.size();
        } else if (out.empty()) {
            group_start = 0;
        }
        bool merged = false;
        for (size_t k = group_start; k < out.size(); ++k) {
            SubCohort& m = out[k];
            if (m.pool_id != c.pool_id || m.stage != c.stage || m.instar != c.instar) continue;
            if (m.seeded != c.seeded) continue;
            if (std::fabs(m.development - c.development) < tol_dev &&
                lnp_close(m.ln_p, c.ln_p, tol_lnp)) {
                const double wa = static_cast<double>(m.count);
                const double wb = static_cast<double>(c.count);
                const double w = wa + wb;
                m.development = (m.development * wa + c.development * wb) / w;
                m.phi = (m.phi * wa + c.phi * wb) / w;
                if (m.ln_p != c.ln_p) m.ln_p = (m.ln_p * wa + c.ln_p * wb) / w;
                m.arrival_day = std::min(m.arrival_day, c.arrival_day);
                m.count += c.count;
                merged = true;
                break;
            }
        }
        if (!merged) out.push_back(c);
    }
    cohorts_ = std::move(out);
    sort_cohorts();
}

void PoolCohortBank::advance_day(const IPoolWorld& world, const DayForcing& forcing,
                                 const PoolParams& params) {
    if (forcing.temp_c != nullptr) {
        last_temp_c_.assign(forcing.temp_c, forcing.temp_c + forcing.n_cells);
    } else {
        last_temp_c_.clear();
    }
    day_at_risk_ = total_by_stage(AquaticStage::LARVA);
    day_deaths_ = 0;
    day_rain_at_risk_ = 0;
    day_rain_deaths_ = 0;
    if (cohorts_.empty()) return;
    sort_cohorts();

    const int n_inst = std::max(1, params.aquatic_stages.last_larval_instar);
    auto check_pool = [&](const SubCohort& c) {
        if (c.pool_id >= world.size()) {
            throw std::out_of_range("PoolCohortBank: sub-cohort of unknown pool " +
                                    std::to_string(c.pool_id));
        }
    };

    // Step 3: rain loss in pools with water today.
    if (forcing.rain_mm != nullptr) {
        for (SubCohort& c : cohorts_) {
            if (c.count <= 0) continue;
            check_pool(c);
            if (!world.is_wet(c.pool_id)) continue;
            const Pool& pool = world.pool(c.pool_id);
            if (pool.cell >= forcing.n_cells) continue;
            if (c.stage == AquaticStage::LARVA) {
                day_rain_at_risk_ += static_cast<uint64_t>(c.count);
            }
            const double loss = rain_loss(params.rain_loss, forcing.rain_mm[pool.cell], c.stage,
                                          c.instar);
            if (loss > 0.0) {
                const int64_t d = remove_deaths(c, binomial_draw(rng_, c.count, loss));
                if (c.stage == AquaticStage::LARVA) {
                    day_deaths_ += static_cast<uint64_t>(d);
                    day_rain_deaths_ += static_cast<uint64_t>(d);
                }
            }
        }
    }

    // Step 4: desiccation in pools without water today (development paused below).
    for (SubCohort& c : cohorts_) {
        if (c.count <= 0) continue;
        check_pool(c);
        if (world.is_wet(c.pool_id)) continue;
        const double m = desiccation_mortality(params.aquatic_stress, c.stage, c.instar,
                                               world.dry_streak_days(c.pool_id));
        if (m > 0.0) {
            const int64_t d = remove_deaths(c, binomial_draw(rng_, c.count, m));
            if (c.stage == AquaticStage::LARVA) day_deaths_ += static_cast<uint64_t>(d);
        }
    }

    // Step 5-6: mortalities, larval survival, development, promotion, emergence.
    for (SubCohort& c : cohorts_) {
        if (c.count <= 0) continue;
        const Pool& pool = world.pool(c.pool_id);
        const bool wet = world.is_wet(c.pool_id);

        if (c.stage == AquaticStage::EGG) {
            remove_deaths(c, binomial_draw(rng_, c.count, params.aquatic_stages.egg_daily_mort));
        } else if (c.stage == AquaticStage::PUPA) {
            remove_deaths(c, binomial_draw(rng_, c.count, params.aquatic_stages.pupa_daily_mort));
        }
        if (c.count <= 0 || !wet) continue;  // development is paused in a dry pool

        const float temp = pool.cell < last_temp_c_.size()
                               ? last_temp_c_[pool.cell]
                               : std::numeric_limits<float>::quiet_NaN();
        const double rate = std::max(0.0, development_rate(c.stage, temp));
        const double phi_old = c.stage == AquaticStage::LARVA ? c.phi
                               : c.stage == AquaticStage::PUPA ? 1.0
                                                               : 0.0;
        const AquaticStage stage_before = c.stage;
        c.development += rate;
        bool emerged = false;
        for (int guard = 0; c.development >= 1.0 && guard < 8; ++guard) {
            c.development -= 1.0;
            if (c.stage == AquaticStage::EGG) {
                c.stage = AquaticStage::LARVA;
                c.instar = 1;
            } else if (c.stage == AquaticStage::LARVA) {
                if (c.instar < n_inst) {
                    ++c.instar;
                } else {
                    c.stage = AquaticStage::PUPA;
                    c.instar = 0;
                }
            } else {
                emerged = true;
                break;
            }
        }
        const double phi_new = larval_phi(c, n_inst);
        const double dphi = phi_new - phi_old;
        c.phi = phi_new;
        if (dphi > 0.0) {
            const float psu = world.salinity_psu(c.pool_id);
            double ln_s = 0.0;
            if (params.species != nullptr) {
                const float s_hat = salinity_suitability(
                    *params.species,
                    std::isfinite(psu) ? psu
                                       : static_cast<float>(
                                             params.aquatic_stages.salinity_missing_psu));
                ln_s = s_hat > 0.0F ? std::log(static_cast<double>(s_hat))
                                    : -std::numeric_limits<double>::infinity();
            }
            const double surv = std::exp(dphi * (c.ln_p + ln_s));
            const int64_t alive = binomial_draw(rng_, c.count, surv);
            day_deaths_ += static_cast<uint64_t>(c.count - alive);
            c.count = alive;
        }
        if (c.seeded && stage_before != AquaticStage::PUPA &&
            (c.stage == AquaticStage::PUPA || emerged)) {
            pupated_ += static_cast<uint64_t>(c.count);
        }
        if (emerged) {
            emerged_[c.pool_id] += static_cast<uint64_t>(c.count);
            c.count = 0;
        }
    }

    merge_cohorts(params);
    assign_uids();
}

void PoolCohortBank::resolve_arrivals(const IPoolWorld& world, const PoolParams& params) {
    if (lots_.empty()) return;
    std::vector<Lot> lots = std::move(lots_);
    lots_.clear();
    std::sort(lots.begin(), lots.end(), [](const Lot& a, const Lot& b) {
        return std::make_tuple(a.pool_id, a.day, !a.is_eggs, a.count) <
               std::make_tuple(b.pool_id, b.day, !b.is_eggs, b.count);
    });

    std::map<uint32_t, double> alive;
    for (const SubCohort& c : cohorts_) {
        if (c.stage == AquaticStage::LARVA && c.count > 0) {
            alive[c.pool_id] += static_cast<double>(c.count);
        }
    }

    size_t i = 0;
    while (i < lots.size()) {
        const uint32_t pid = lots[i].pool_id;
        size_t j = i;
        while (j < lots.size() && lots[j].pool_id == pid) ++j;
        if (pid >= world.size()) {
            throw std::out_of_range("PoolCohortBank: lot for unknown pool " + std::to_string(pid));
        }
        const Pool& pool = world.pool(pid);

        // Eggs reach L1 after d_egg = 1 / thermal rate at the pool's cell temperature.
        const float fallback_c = static_cast<float>(load_config().thermal.efd_topt_c);
        float temp = pool.cell < last_temp_c_.size() ? last_temp_c_[pool.cell] : fallback_c;
        double egg_rate = std::isfinite(temp) ? development_rate(AquaticStage::EGG, temp) : 0.0;
        if (!(egg_rate > 0.0)) egg_rate = development_rate(AquaticStage::EGG, fallback_c);
        const double d_egg = egg_rate > 0.0 ? 1.0 / egg_rate : 0.0;
        const double egg_surv =
            std::pow(1.0 - params.aquatic_stages.egg_daily_mort, d_egg);

        double n_total = alive.count(pid) != 0 ? alive[pid] : 0.0;
        for (size_t k = i; k < j; ++k) {
            const double n = static_cast<double>(std::llround(std::max(0.0F, lots[k].count)));
            n_total += lots[k].is_eggs ? n * egg_surv : n;
        }
        const double p = bh_survival(params.larva, pool.area_m2, n_total);
        const double ln_p = p > 0.0 ? std::log(p) : -std::numeric_limits<double>::infinity();
        last_p_[pid] = p;
        last_n_[pid] = n_total;

        // One sub-cohort per (arrival day, stage) of this pool; all share p.
        size_t k = i;
        while (k < j) {
            size_t m = k;
            int64_t sum = 0;
            while (m < j && lots[m].day == lots[k].day && lots[m].is_eggs == lots[k].is_eggs) {
                sum += std::llround(std::max(0.0F, lots[m].count));
                ++m;
            }
            if (sum > 0) {
                SubCohort c;
                c.pool_id = pid;
                c.arrival_day = lots[k].day;
                c.stage = lots[k].is_eggs ? AquaticStage::EGG : AquaticStage::LARVA;
                c.instar = lots[k].is_eggs ? 0 : 1;
                c.count = sum;
                c.development = 0.0;
                c.ln_p = ln_p;
                c.phi = 0.0;
                c.seeded = !lots[k].is_eggs;
                cohorts_.push_back(c);
                if (c.seeded) larvae_entered_ += static_cast<uint64_t>(sum);
            }
            k = m;
        }
        i = j;
    }
    sort_cohorts();
}

std::vector<Emergence> PoolCohortBank::collect_emergence() {
    std::vector<Emergence> out;
    out.reserve(emerged_.size());
    for (const auto& [pid, n] : emerged_) {
        if (n > 0) out.push_back({pid, static_cast<uint32_t>(n)});
    }
    emerged_.clear();
    return out;
}

uint64_t PoolCohortBank::larvae_alive(uint32_t pool_id) const {
    uint64_t n = 0;
    for (const SubCohort& c : cohorts_) {
        if (c.pool_id == pool_id && c.stage == AquaticStage::LARVA && c.count > 0) {
            n += static_cast<uint64_t>(c.count);
        }
    }
    return n;
}

uint64_t PoolCohortBank::count_by_stage(uint32_t pool_id, AquaticStage stage, int instar) const {
    uint64_t n = 0;
    for (const SubCohort& c : cohorts_) {
        if (c.pool_id != pool_id || c.stage != stage || c.count <= 0) continue;
        if (instar >= 0 && c.instar != instar) continue;
        n += static_cast<uint64_t>(c.count);
    }
    return n;
}

uint64_t PoolCohortBank::total_by_stage(AquaticStage stage, int instar) const {
    uint64_t n = 0;
    for (const SubCohort& c : cohorts_) {
        if (c.stage != stage || c.count <= 0) continue;
        if (instar >= 0 && c.instar != instar) continue;
        n += static_cast<uint64_t>(c.count);
    }
    return n;
}

uint64_t PoolCohortBank::seeded_larvae_alive() const {
    uint64_t n = 0;
    for (const SubCohort& c : cohorts_) {
        if (c.seeded && c.stage == AquaticStage::LARVA && c.count > 0) {
            n += static_cast<uint64_t>(c.count);
        }
    }
    return n;
}

void PoolCohortBank::write_diagnostics(const std::string& path, int day) const {
    std::ofstream f(path);
    if (!f.is_open()) return;

    std::map<uint32_t, uint64_t> per_pool;
    std::array<double, 3> dev_sum{};
    std::array<uint64_t, 3> dev_n{};
    uint64_t total = 0;
    for (const SubCohort& c : cohorts_) {
        if (c.count <= 0) continue;
        const auto n = static_cast<uint64_t>(c.count);
        total += n;
        per_pool[c.pool_id] += n;
        const auto s = static_cast<size_t>(c.stage);
        dev_sum[s] += c.development * static_cast<double>(n);
        dev_n[s] += n;
    }
    std::vector<std::pair<uint32_t, uint64_t>> top(per_pool.begin(), per_pool.end());
    std::stable_sort(top.begin(), top.end(),
                     [](const auto& a, const auto& b) { return a.second > b.second; });

    f << "{\n  \"day\": " << day << ",\n  \"total_aquatic\": " << total << ",\n";
    f << "  \"by_stage\": {\n    \"egg\": " << total_by_stage(AquaticStage::EGG)
      << ",\n    \"larva\": " << total_by_stage(AquaticStage::LARVA)
      << ",\n    \"pupa\": " << total_by_stage(AquaticStage::PUPA) << "\n  },\n";
    f << "  \"by_instar\": {\n";
    for (int i = 1; i <= 4; ++i) {
        f << "    \"L" << i << "\": " << total_by_stage(AquaticStage::LARVA, i)
          << (i < 4 ? "," : "") << "\n";
    }
    f << "  },\n";
    f << "  \"top_pools\": [\n";
    constexpr size_t kTop = 10;
    const size_t n_top = std::min(top.size(), kTop);
    for (size_t i = 0; i < n_top; ++i) {
        f << "    {\"pool_id\": " << top[i].first << ", \"count\": " << top[i].second << "}"
          << (i + 1 < n_top ? "," : "") << "\n";
    }
    f << "  ],\n  \"mean_development\": {\n";
    const char* const names[3] = {"egg", "larva", "pupa"};
    for (size_t s = 0; s < 3; ++s) {
        const double mean = dev_n[s] > 0 ? dev_sum[s] / static_cast<double>(dev_n[s]) : 0.0;
        f << "    \"" << names[s] << "\": " << std::fixed << std::setprecision(4) << mean
          << (s < 2 ? "," : "") << "\n";
    }
    f << "  }\n}\n";
}

double PoolCohortBank::last_p(uint32_t pool_id) const {
    const auto it = last_p_.find(pool_id);
    return it == last_p_.end() ? kNaN : it->second;
}

double PoolCohortBank::last_n(uint32_t pool_id) const {
    const auto it = last_n_.find(pool_id);
    return it == last_n_.end() ? kNaN : it->second;
}

}  // namespace mal_abm_fast
