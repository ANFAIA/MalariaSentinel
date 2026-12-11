// SPDX-License-Identifier: MIT
// transmission.cpp — Ross-Macdonald spatial SEIR-SEI malaria transmission implementation.
#include "mal_abm_fast/transmission.hpp"

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <stdexcept>

namespace mal_abm_fast {

namespace {

std::vector<std::tuple<int32_t, int32_t, double>> parse_explicit_foci(
    const std::string& str, double default_cases)
{
    std::vector<std::tuple<int32_t, int32_t, double>> result;
    if (str.empty()) return result;

    size_t start = 0;
    while (start < str.size()) {
        size_t end = str.find(';', start);
        if (end == std::string::npos) end = str.size();
        std::string token = str.substr(start, end - start);
        start = end + 1;

        if (token.empty()) continue;
        double cases = default_cases;
        size_t colon_pos = token.find(':');
        if (colon_pos != std::string::npos) {
            try {
                cases = std::stod(token.substr(colon_pos + 1));
            } catch (...) {}
            token = token.substr(0, colon_pos);
        }

        size_t comma_pos = token.find(',');
        if (comma_pos != std::string::npos) {
            try {
                int32_t r = std::stoi(token.substr(0, comma_pos));
                int32_t c = std::stoi(token.substr(comma_pos + 1));
                result.push_back({r, c, cases});
            } catch (...) {}
        }
    }
    return result;
}

}  // namespace

void TransmissionModel::init(
    int32_t h, int32_t w,
    const std::vector<float>& human_density,
    const TransmissionParams& params,
    uint64_t seed,
    double cell_m,
    const std::vector<float>& male_fraction)
{
    h_ = h;
    w_ = w;
    params_ = params;
    // The copy would share the caller's counters; each model owns its own, or
    // parallel rollouts would add into (and reset) one another's.
    params_.daily_event_counters = std::make_shared<TransmissionDailyEventCounters>();
    rng_ = Prng(seed);

    history_.clear();
    last_day_stats_ = TransmissionDailyStats{};
    initial_vector_infected_ = 0;
    params_.reset_daily_event_counters();
    outbreak_triggered_ = false;

    double init_prev = (params_.human_seeding_mode == "uniform-legacy")
        ? params_.initial_human_prevalence : 0.0;

    human_grid_.init(
        h_, w_, human_density,
        params_.human_incubation_days,
        params_.human_infectious_days,
        params_.immunity_duration_days,
        params_.immunity_enabled,
        init_prev,
        cell_m,
        derive_substream_seed(seed, "human_positions"),
        male_fraction);

}

void TransmissionModel::seed_vector_infections(MosquitoSoA& soa, double fraction) {
    const auto count_infectious_females = [&soa]() {
        int64_t count = 0;
        for (int64_t i = 0; i < soa.n_alive; ++i) {
            const size_t si = static_cast<size_t>(i);
            if (soa.stage[si] == 1 && soa.sex[si] == 1 &&
                soa.vector_state[si] == static_cast<uint8_t>(VectorTransmissionState::INFECTIOUS)) {
                ++count;
            }
        }
        return count;
    };

    // Preserve the original zero/negative-fraction path: it consumes no RNG.
    if (fraction <= 0.0) {
        initial_vector_infected_ = count_infectious_females();
        return;
    }
    const double frac = std::clamp(fraction, 0.0, 1.0);
    vector_seeded_ = true;
    seed_rng_before_ = rng_;
    seed_undo_.clear();

    for (int64_t i = 0; i < soa.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa.stage[si] != 1 || soa.sex[si] != 1) continue;  // adult females only

        if (rng_.uniform_double() < frac) {
            seed_undo_.push_back({i, soa.vector_state[si], soa.parasite_eip_progress[si]});
            soa.vector_state[si] = static_cast<uint8_t>(VectorTransmissionState::INFECTIOUS);
            soa.parasite_eip_progress[si] = static_cast<float>(EIP_THRESHOLD_GD());
        }
    }

    // Capture the actual I_V count, rather than the requested fraction times
    // the female population. It is a baseline condition, not a new exposure.
    initial_vector_infected_ = count_infectious_females();
}

void TransmissionModel::reseed_vector_infections(MosquitoSoA& soa, double fraction) {
    if (vector_seeded_) {
        for (const SeedUndo& u : seed_undo_) {
            const size_t si = static_cast<size_t>(u.index);
            soa.vector_state[si] = u.vector_state;
            soa.parasite_eip_progress[si] = u.eip;
        }
        rng_ = seed_rng_before_;
    }
    vector_seeded_ = false;
    seed_undo_.clear();
    seed_vector_infections(soa, fraction);
}

void TransmissionModel::seed_human_infections(int32_t row, int32_t col, double count) {
    human_grid_.seed_infections(row, col, count);
}

std::vector<std::pair<int32_t, int32_t>> TransmissionModel::seed_random_viable_foci(
    int32_t n_foci,
    double cases_per_focus,
    double min_pop,
    const std::vector<float>& mosquito_density)
{
    return human_grid_.seed_random_viable_foci(n_foci, cases_per_focus, min_pop, mosquito_density, rng_);
}

void TransmissionModel::seed_explicit_foci(
    const std::vector<std::tuple<int32_t, int32_t, double>>& foci)
{
    human_grid_.seed_explicit_foci(foci);
}

void TransmissionModel::check_and_trigger_outbreak(
    int64_t day_index,
    const std::vector<float>& mosquito_density)
{
    if (outbreak_triggered_) return;
    if (day_index < params_.human_outbreak_day) return;
    if (params_.human_seeding_mode == "none" || params_.human_seeding_mode == "uniform-legacy") {
        outbreak_triggered_ = true;
        return;
    }

    // Adaptive gate (M7.4.1): wait until some viable cell carries a
    // meaningful vector population before seeding the outbreak.
    if (params_.human_outbreak_min_density > 0.0f) {
        float max_density = 0.0f;
        for (const float d : mosquito_density) {
            if (d > max_density) max_density = d;
        }
        if (max_density < params_.human_outbreak_min_density) return;  // retry tomorrow
    }

    // A human cell is a viable focus when adult vectors are present in
    // the cell OR in its 8-neighbourhood. The biting kernel detects and
    // bites hosts up to the cascade finds it, so requiring
    // same-cell presence is inconsistent with the contact process: it
    // rejects the cells where transmission can actually start and waits
    // until random dispersal drops a single mosquito into the settlement.
    // In the Accra run that delay seeded the outbreak late, when the
    // vector cohort had already crashed, and the human→vector hazard was
    // evaluated only a handful of times during the human infectious
    // window.
    std::vector<float> seed_density = mosquito_density;
    if (!mosquito_density.empty() &&
        mosquito_density.size() == static_cast<size_t>(h_) * static_cast<size_t>(w_)) {
        seed_density.assign(mosquito_density.size(), 0.0f);
        for (int32_t r = 0; r < h_; ++r) {
            for (int32_t c = 0; c < w_; ++c) {
                float best = 0.0f;
                const int32_t r0 = std::max(0, r - 1);
                const int32_t r1 = std::min(h_ - 1, r + 1);
                const int32_t c0 = std::max(0, c - 1);
                const int32_t c1 = std::min(w_ - 1, c + 1);
                for (int32_t rr = r0; rr <= r1; ++rr) {
                    for (int32_t cc = c0; cc <= c1; ++cc) {
                        const float d = mosquito_density[
                            static_cast<size_t>(rr) * static_cast<size_t>(w_) +
                            static_cast<size_t>(cc)];
                        if (d > best) best = d;
                    }
                }
                seed_density[static_cast<size_t>(r) * static_cast<size_t>(w_) +
                             static_cast<size_t>(c)] = best;
            }
        }
    }

    const bool tx_debug = (std::getenv("MAL_ABM_TRANSMISSION_DEBUG") != nullptr);
    if (tx_debug) {
        int64_t n_pos = 0;
        int64_t n_cand = 0;
        int64_t n_cand_dilated = 0;
        float max_dens = 0.0f;
        for (size_t i = 0; i < mosquito_density.size(); ++i) {
            const float d = mosquito_density[i];
            if (d > 0.0f) ++n_pos;
            if (d > max_dens) max_dens = d;
            if (i < human_grid_.population().size() &&
                human_grid_.population()[i] >= params_.human_min_cell_pop) {
                if (d > 0.0f) ++n_cand;
                if (i < seed_density.size() && seed_density[i] > 0.0f) {
                    ++n_cand_dilated;
                }
            }
        }
        std::cerr << "abm_tx_seed_debug: day=" << day_index
                  << " mode=" << params_.human_seeding_mode
                  << " min_density=" << params_.human_outbreak_min_density
                  << " cells_with_vectors=" << n_pos
                  << " max_density=" << max_dens
                  << " candidates(pop>=" << params_.human_min_cell_pop
                  << " & vectors>0)=" << n_cand
                  << " candidates_dilated=" << n_cand_dilated;
        // Top-3 density cells with their human population.
        std::vector<float> dens_copy = mosquito_density;
        for (int k = 0; k < 3; ++k) {
            size_t best = dens_copy.size();
            float best_d = 0.0f;
            for (size_t i = 0; i < dens_copy.size(); ++i) {
                if (dens_copy[i] > best_d) { best_d = dens_copy[i]; best = i; }
            }
            if (best == dens_copy.size()) break;
            const int32_t r = static_cast<int32_t>(best / w_);
            const int32_t c = static_cast<int32_t>(best % w_);
            std::cerr << " | top" << (k + 1) << "=(r" << r << ",c" << c
                      << ",dens=" << best_d << ",pop="
                      << human_grid_.population()[best] << ")";
            dens_copy[best] = 0.0f;
        }
        std::cerr << "\n";
    }

    if (params_.human_seeding_mode == "random-viable") {
        if (mosquito_density.empty()) {
            std::cerr << "warning: outbreak not seeded: no current mosquito density\n";
            return;
        }
        const double infectious_before = human_grid_.compute_stats().total_infectious;

        if (params_.human_cluster_radius_cells > 0) {
            // Cluster mode: ONE concentrated outbreak. Core = viable cell
            // with the largest human population among cells whose OWN
            // mosquito density clears the adaptive threshold (min_density
            // > 0) or any presence (min_density == 0) — the outbreak must
            // land where humans AND an established vector population
            // coexist, so the chain can actually start.
            const auto& pop = human_grid_.population();
            int64_t best = -1;
            double best_pop = params_.human_min_cell_pop;
            const float core_min_density = (params_.human_outbreak_min_density > 0.0f)
                ? params_.human_outbreak_min_density : 1e-6f;
            const double max_core_pop = (params_.human_cluster_max_core_pop > 0.0)
                ? params_.human_cluster_max_core_pop : 1e18;
            for (int64_t c = 0; c < h_ * w_; ++c) {
                const size_t idx = static_cast<size_t>(c);
                if (pop[idx] <= best_pop) continue;
                if (pop[idx] > max_core_pop) continue;  // too dense: vectors dilute
                if (idx >= seed_density.size() ||
                    seed_density[idx] < core_min_density) continue;
                best = c;
                best_pop = pop[idx];
            }
            if (best < 0) {
                std::cerr << "warning: outbreak not seeded: no cell with "
                             "min_pop < pop <= max_core_pop and density >= "
                          << core_min_density << " yet\n";
                return;  // retry tomorrow
            }
            const int32_t br = static_cast<int32_t>(best / w_);
            const int32_t bc = static_cast<int32_t>(best % w_);
            const auto seeded = human_grid_.seed_outbreak_cluster(
                br, bc,
                params_.human_outbreak_cases,
                params_.human_cluster_radius_cells,
                /*min_pop=*/1.0,
                seed_density,
                rng_);
            const double infectious_after = human_grid_.compute_stats().total_infectious;
            outbreak_triggered_ = infectious_after > infectious_before;
            if (!outbreak_triggered_) {
                std::cerr << "warning: outbreak not seeded: cluster received no cases\n";
                return;
            }
            last_foci_log_.clear();
            for (const auto& [r, c] : seeded) {
                const size_t idx = static_cast<size_t>(r) * static_cast<size_t>(w_) +
                                   static_cast<size_t>(c);
                FociLogEntry e;
                e.row = r;
                e.col = c;
                e.cell_population = human_grid_.population()[idx];
                e.mosquito_density = (idx < mosquito_density.size())
                    ? mosquito_density[idx] : 0.0f;
                e.cases = human_grid_.infectious()[idx];
                e.truncated = e.cell_population < e.cases;
                last_foci_log_.push_back(e);
            }
            return;
        }

        const auto seeded = human_grid_.seed_random_viable_foci(
            params_.human_outbreak_foci,
            params_.human_outbreak_cases,
            params_.human_min_cell_pop,
            seed_density,
            rng_);
        const double infectious_after = human_grid_.compute_stats().total_infectious;
        outbreak_triggered_ = infectious_after > infectious_before;
        if (!outbreak_triggered_) {
            std::cerr << "warning: outbreak not seeded: no viable focus received cases\n";
            return;
        }
        last_foci_log_.clear();
        for (const auto& [r, c] : seeded) {
            const size_t idx = static_cast<size_t>(r) * static_cast<size_t>(w_) +
                               static_cast<size_t>(c);
            FociLogEntry e;
            e.row = r;
            e.col = c;
            e.cell_population = human_grid_.population()[idx];
            e.mosquito_density = (idx < mosquito_density.size())
                ? mosquito_density[idx] : 0.0f;
            e.cases = std::min(params_.human_outbreak_cases, e.cell_population);
            e.truncated = e.cell_population < params_.human_outbreak_cases;
            last_foci_log_.push_back(e);
        }
    } else if (params_.human_seeding_mode == "explicit") {
        auto foci = parse_explicit_foci(params_.human_foci_coords, params_.human_outbreak_cases);
        const double infectious_before = human_grid_.compute_stats().total_infectious;

        if (params_.human_cluster_radius_cells > 0 && !foci.empty()) {
            // Cluster mode with explicit coords: core = the given cell
            // with the largest population; total cases = sum of the
            // given per-cell cases. One concentrated outbreak.
            int32_t core_i = 0;
            double core_pop = -1.0;
            double total_cases = 0.0;
            for (size_t i = 0; i < foci.size(); ++i) {
                const auto& [r, c, cases] = foci[i];
                total_cases += cases;
                if (r >= 0 && r < h_ && c >= 0 && c < w_) {
                    const size_t idx = static_cast<size_t>(r) * static_cast<size_t>(w_) +
                                       static_cast<size_t>(c);
                    if (human_grid_.population()[idx] > core_pop) {
                        core_pop = human_grid_.population()[idx];
                        core_i = static_cast<int32_t>(i);
                    }
                }
            }
            const auto& [cr, cc, ccase] = foci[static_cast<size_t>(core_i)];
            (void)ccase;
            const auto seeded = human_grid_.seed_outbreak_cluster(
                cr, cc,
                total_cases,
                params_.human_cluster_radius_cells,
                /*min_pop=*/1.0,
                mosquito_density,
                rng_);
            const double infectious_after = human_grid_.compute_stats().total_infectious;
            outbreak_triggered_ = infectious_after > infectious_before;
            if (!outbreak_triggered_) {
                std::cerr << "warning: outbreak not seeded: cluster received no cases\n";
                return;
            }
            last_foci_log_.clear();
            for (const auto& [r, c] : seeded) {
                const size_t idx = static_cast<size_t>(r) * static_cast<size_t>(w_) +
                                   static_cast<size_t>(c);
                FociLogEntry e;
                e.row = r;
                e.col = c;
                e.cell_population = human_grid_.population()[idx];
                e.mosquito_density = (idx < mosquito_density.size())
                    ? mosquito_density[idx] : 0.0f;
                e.cases = human_grid_.infectious()[idx];
                e.truncated = e.cell_population < e.cases;
                last_foci_log_.push_back(e);
            }
            return;
        }

        human_grid_.seed_explicit_foci(foci);
        const double infectious_after = human_grid_.compute_stats().total_infectious;
        outbreak_triggered_ = infectious_after > infectious_before;
        if (!outbreak_triggered_) {
            std::cerr << "warning: outbreak not seeded: explicit foci received no cases\n";
            return;
        }
        last_foci_log_.clear();
        for (const auto& [r, c, cases] : foci) {
            if (r < 0 || r >= h_ || c < 0 || c >= w_) continue;
            const size_t idx = static_cast<size_t>(r) * static_cast<size_t>(w_) +
                               static_cast<size_t>(c);
            FociLogEntry e;
            e.row = r;
            e.col = c;
            e.cell_population = human_grid_.population()[idx];
            e.mosquito_density = (idx < mosquito_density.size())
                ? mosquito_density[idx] : 0.0f;
            e.cases = cases;
            e.truncated = e.cell_population < cases;
            last_foci_log_.push_back(e);
        }
    }
}

void TransmissionModel::advance_vector_eip(
    MosquitoSoA& soa,
    const ClimateEngine& climate,
    const AOI& aoi)
{
    (void)aoi;

    for (int64_t i = 0; i < soa.n_alive; ++i) {
        const size_t si = static_cast<size_t>(i);
        if (soa.stage[si] != 1 || soa.sex[si] != 1) continue;  // adult females only
        if (soa.vector_state[si] != static_cast<uint8_t>(VectorTransmissionState::EXPOSED)) continue;

        const int32_t r = soa.row[si];
        const int32_t c = soa.col[si];
        // temp_at() guarantees a finite value: NaN pixels are imputed
        // at ClimateEngine load time and off-grid lookups clamp to the
        // border cell (see climate.cpp temp_at).
        const float temp = climate.temp_at(r, c);

        const float new_eip = accumulate_eip(soa.parasite_eip_progress[si], temp);
        soa.parasite_eip_progress[si] = new_eip;

        if (is_infective(new_eip)) {
            soa.vector_state[si] = static_cast<uint8_t>(VectorTransmissionState::INFECTIOUS);
            params_.record_vector_eip_completion();
        }
    }
}

void TransmissionModel::advance_human_transmission(
    BiteLedger& bite_ledger,
    const AOI& aoi)
{
    (void)aoi;

    // 1. Timers only (E -> I -> R -> S): no infection probability per cell.
    human_grid_.advance_day();

    // 2. Infection vector -> human happens only at the bite, on one person.
    const double beta_vh = static_cast<double>(params_.beta_vh);
    // 2a. Bites that identify the person (the cascade): exactly that person.
    std::vector<int64_t> covered(static_cast<size_t>(h_) * static_cast<size_t>(w_), 0);
    for (auto& ev : bite_ledger.events_today_mutable()) {
        if (ev.host != HostType::HUMAN || !ev.infectious_vector || ev.person_index < 0) continue;
        if (ev.row < 0 || ev.row >= h_ || ev.col < 0 || ev.col >= w_) continue;
        ++covered[static_cast<size_t>(ev.row) * static_cast<size_t>(w_) + static_cast<size_t>(ev.col)];
        if (rng_.uniform_double() < beta_vh && human_grid_.expose(ev.person_index)) {
            ev.new_infection = true;
        }
    }
    // 2b. Infectious bites with no identified person (legacy per-cell paths):
    //     a uniform person of the bitten cell.
    for (const auto& agg : bite_ledger.today()) {
        if (agg.host != HostType::HUMAN) continue;
        if (agg.row < 0 || agg.row >= h_ || agg.col < 0 || agg.col >= w_) continue;
        const int64_t rest = agg.infectious_meals -
            covered[static_cast<size_t>(agg.row) * static_cast<size_t>(w_) + static_cast<size_t>(agg.col)];
        for (int64_t k = 0; k < rest; ++k) {
            const int64_t person = human_grid_.pick_person(agg.row, agg.col, rng_);
            if (person < 0) break;                       // empty cell: nobody to infect
            if (rng_.uniform_double() < beta_vh) human_grid_.expose(person);
        }
    }
}

std::vector<float> TransmissionModel::infectious_pressure_from_ledger(
    const BiteLedger& bite_ledger, int32_t h, int32_t w)
{
    std::vector<float> out(static_cast<size_t>(h) * static_cast<size_t>(w), 0.0f);
    for (const auto& agg : bite_ledger.today()) {
        if (agg.host != HostType::HUMAN) continue;
        if (agg.row < 0 || agg.row >= h || agg.col < 0 || agg.col >= w) continue;
        out[static_cast<size_t>(agg.row) * static_cast<size_t>(w) +
            static_cast<size_t>(agg.col)] += static_cast<float>(agg.infectious_meals);
    }
    return out;
}

void TransmissionModel::record_daily_stats(
    int64_t day,
    const MosquitoSoA& soa,
    const BiteLedger& bite_ledger)
{
    TransmissionDailyStats stats;
    stats.day = day;

    const auto h_stats = human_grid_.compute_stats();
    stats.total_humans     = h_stats.total_population;
    stats.human_s          = h_stats.total_susceptible;
    stats.human_e          = h_stats.total_exposed;
    stats.human_i          = h_stats.total_infectious;
    stats.human_r          = h_stats.total_recovered;
    stats.human_incidence  = h_stats.total_incidence;
    stats.human_prevalence = h_stats.mean_prevalence;

    int64_t v_s = 0;
    int64_t v_e = 0;
    int64_t v_i = 0;
    int64_t v_tot = 0;

    for (int64_t k = 0; k < soa.n_alive; ++k) {
        const size_t si = static_cast<size_t>(k);
        if (soa.stage[si] != 1 || soa.sex[si] != 1) continue;  // adult females only
        ++v_tot;
        const auto st = static_cast<VectorTransmissionState>(soa.vector_state[si]);
        if (st == VectorTransmissionState::INFECTIOUS) {
            ++v_i;
        } else if (st == VectorTransmissionState::EXPOSED) {
            ++v_e;
        } else {
            ++v_s;
        }
    }

    stats.vector_s     = v_s;
    stats.vector_e     = v_e;
    stats.vector_i     = v_i;
    stats.vector_total = v_tot;
    stats.vector_seeded_initial = initial_vector_infected_;

    int64_t human_meals = 0;
    int64_t inf_meals   = 0;
    for (const auto& agg : bite_ledger.today()) {
        if (agg.host == HostType::HUMAN) {
            human_meals += agg.successful_meals;
            inf_meals   += agg.infectious_meals;
        }
    }
    stats.total_bites_on_humans = human_meals;
    stats.infectious_bites      = inf_meals;

    // Approximate R_eff: daily new human infections per currently infectious human scaled by infectious duration
    if (stats.human_i > 0.0) {
        stats.r_eff_approx = (stats.human_incidence / stats.human_i) *
                             static_cast<double>(params_.human_infectious_days);
    } else {
        stats.r_eff_approx = 0.0;
    }

    // record_daily_stats() runs after the engine's daily feeding and EIP steps.
    // Taking the shared counters here both records today's events and resets
    // them for the next day; if this method is sampled less often, these values
    // consequently cover the interval since its previous call.
    const auto [new_exposures, eip_completions] = params_.take_daily_event_counts();
    stats.vector_new_exposures = new_exposures;
    stats.vector_eip_completions = eip_completions;

    last_day_stats_ = stats;
    history_.push_back(stats);
}

void TransmissionModel::write_foci_log(const std::string& path) const {
    if (path.empty() || last_foci_log_.empty()) return;
    std::ofstream out(path);
    if (!out) {
        std::cerr << "warning: cannot write foci log to '" << path << "'\n";
        return;
    }
    out << "{\n  \"day\": " << last_day_stats_.day << ",\n";
    out << "  \"seeding_mode\": \"" << params_.human_seeding_mode << "\",\n";
    out << "  \"foci\": [\n";
    for (size_t i = 0; i < last_foci_log_.size(); ++i) {
        const auto& e = last_foci_log_[i];
        out << "    {\"row\": " << e.row
            << ", \"col\": " << e.col
            << ", \"cases\": " << e.cases
            << ", \"cell_population\": " << e.cell_population
            << ", \"mosquito_density\": " << e.mosquito_density
            << ", \"truncated\": " << (e.truncated ? "true" : "false")
            << "}" << (i + 1 < last_foci_log_.size() ? "," : "") << "\n";
    }
    out << "  ]\n}\n";
}

}  // namespace mal_abm_fast
