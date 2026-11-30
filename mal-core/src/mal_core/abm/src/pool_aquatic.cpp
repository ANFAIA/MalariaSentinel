// SPDX-License-Identifier: MIT
// pool_aquatic.cpp — pure helpers of the per-pool aquatic model (package D).
#include "mal_abm_fast/pool_aquatic.hpp"

#include <algorithm>
#include <cmath>

namespace mal_abm_fast {

double rain_loss_excess(const RainLossCfg& cfg, double rain_mm) {
    if (!std::isfinite(rain_mm) || rain_mm <= 0.0 || cfg.q_ref <= 0.0) return 0.0;
    return cfg.l_max * (1.0 - std::exp(-rain_mm / cfg.q_ref));
}

double rain_stage_ratio(const RainLossCfg& cfg, AquaticStage stage, int instar) {
    switch (stage) {
        case AquaticStage::EGG: return cfg.egg_ratio;
        case AquaticStage::PUPA: return cfg.pupa_ratio;
        case AquaticStage::LARVA: break;
    }
    if (instar <= 1) return cfg.stage_ratio_l1;
    if (instar == 2) return cfg.stage_ratio_l2;
    if (instar == 3) return cfg.stage_ratio_l3;
    return cfg.stage_ratio_l4;
}

double rain_loss(const RainLossCfg& cfg, double rain_mm, AquaticStage stage, int instar) {
    return rain_loss_excess(cfg, rain_mm) * rain_stage_ratio(cfg, stage, instar);
}

double desiccation_mortality(const AquaticStressCfg& cfg, AquaticStage stage, int instar,
                             int dry_days) {
    const bool early = stage == AquaticStage::EGG ||
                       (stage == AquaticStage::LARVA && instar <= cfg.vulnerable_instar_max);
    const double d = static_cast<double>(dry_days);
    if (early) {
        if (d <= cfg.desicc_grace_days) return 0.0;
        const double ramp = 1.0 - std::exp(-cfg.desicc_ramp_decay * (d - cfg.desicc_grace_days));
        return cfg.desicc_base_daily * ramp;
    }
    if (d <= cfg.desicc_late_grace_days) return 0.0;
    return cfg.desicc_late_daily;
}

double bh_survival(const LarvaCfg& cfg, double area_m2, double n_larvae) {
    const double k = cfg.capacity_per_m2 * area_m2;
    if (!(k > 0.0)) return 0.0;
    return cfg.survival_s0 * k / (k + std::max(0.0, n_larvae));
}

double survival_to_pupa(double p, double s_hat, const std::vector<double>& daily_instar_rates,
                        int n_instars) {
    if (!(p > 0.0) || !(s_hat > 0.0) || n_instars <= 0) return 0.0;
    const double ln_q = std::log(p) + std::log(s_hat);
    double phi = 0.0;
    double surv = 1.0;
    for (const double r : daily_instar_rates) {
        const double next = std::min(1.0, phi + r / static_cast<double>(n_instars));
        surv *= std::exp((next - phi) * ln_q);
        phi = next;
        if (phi >= 1.0) break;
    }
    return surv;
}

}  // namespace mal_abm_fast
