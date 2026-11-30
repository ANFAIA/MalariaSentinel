// SPDX-License-Identifier: MIT
// pool_aquatic.hpp — pure helpers of the per-pool aquatic model (package D,
// plan charcas-individuales, TP §5-§6, DIP §4). Every constant comes from the
// config structs passed in (PoolParams); nothing is read from a singleton, so
// the helpers are trivially testable.
#pragma once

#include <cstdint>
#include <vector>

#include "mal_abm_fast/aquatic_stages.hpp"
#include "mal_abm_fast/config.hpp"

namespace mal_abm_fast {

/// Rain excess loss l(R) = l_max * (1 - exp(-R / Q_ref)) (TP §6). l(R <= 0) = 0;
/// a non-finite R is treated as no rain.
double rain_loss_excess(const RainLossCfg& cfg, double rain_mm);

/// Relative loss r_stage: stage_ratio_l1..l4 for larval instars 1..4, egg_ratio
/// for eggs, pupa_ratio for pupae. `instar` is only read for AquaticStage::LARVA;
/// an instar outside 1..4 gets the ratio of the nearest one.
double rain_stage_ratio(const RainLossCfg& cfg, AquaticStage stage, int instar);

/// Daily loss fraction of a sub-cohort of (stage, instar) on a day with `rain_mm`:
/// l(R) * r_stage.
double rain_loss(const RainLossCfg& cfg, double rain_mm, AquaticStage stage, int instar);

/// Daily desiccation mortality of a sub-cohort in a pool that has been dry for
/// `dry_days` consecutive days (today included). Eggs and larval instars
/// <= vulnerable_instar_max use the existing grace / base / ramp constants
/// (same formula as aquatic_stress.hpp::desiccation_rate); L3-L4 and pupae use
/// desicc_late_grace_days / desicc_late_daily (0 up to the grace, then the daily
/// mortality).
double desiccation_mortality(const AquaticStressCfg& cfg, AquaticStage stage, int instar,
                             int dry_days);

/// Beverton-Holt survival of a whole larval phase: p = s0 * K / (K + N) with
/// K = kappa * area_m2 (TP §5). K <= 0 gives 0.
double bh_survival(const LarvaCfg& cfg, double area_m2, double n_larvae);

/// Cumulative larval survival to pupa for a batch with whole-phase survival `p`
/// and salinity factor `s_hat`, given the daily per-instar development rates
/// (fraction of an instar per day; phi advances rate/n_instars per day and is
/// clipped at 1): prod exp(dphi * (ln p + ln s_hat)). With enough days it equals
/// p * s_hat whatever the rates are (TP §5: the duration does not change it).
double survival_to_pupa(double p, double s_hat, const std::vector<double>& daily_instar_rates,
                        int n_instars);

}  // namespace mal_abm_fast
