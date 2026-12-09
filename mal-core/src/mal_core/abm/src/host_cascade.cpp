// SPDX-License-Identifier: MIT
// host_cascade.cpp — Perception cascade and emergent movement (Paso 5).
// See host_cascade.hpp for the design.
#include "mal_abm_fast/host_cascade.hpp"

#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <utility>

#include "mal_abm_fast/config.hpp"
#include "mal_abm_fast/exploration.hpp"
#include "mal_abm_fast/species_params.hpp"

namespace mal_abm_fast {

namespace {

constexpr double kPi = 3.14159265358979323846;
constexpr double kWindMin = 0.1;   // m/s: below it there is no usable wind (plan §4)

inline double deg2rad(double d) { return d * kPi / 180.0; }

inline void raise_stage(FlightState& fs, CascadeStage s) {
    if (static_cast<uint8_t>(s) > static_cast<uint8_t>(fs.stage)) fs.stage = s;
}

// Everything one phase needs, bundled so the helpers stay short.
struct Flight {
    const CascadeParams& P;
    const HumanCompartmentGrid& humans;
    FlightState& fs;
    const WindSample& wind;
    double width_m, height_m;
    Prng& rng;
    double t_left;
    PhaseOutcome out;
    // Paso 8c: the swarm as a source of stimulus (nullptr = not a candidate in this
    // phase) and whether the people are visible (false: a swarm-only flight).
    const SwarmStimulus* sw = nullptr;
    bool people = true;
    std::vector<int32_t> scratch;   // sites near a point or a segment
    // Constant during a phase: computed once instead of at every micro-step.
    const double max_x = std::nextafter(width_m, 0.0);
    const double max_y = std::nextafter(height_m, 0.0);
    const double speed_of_wind = std::hypot(wind.u, wind.v);
    // Direction of the last advance not yet written to fs.heading: tracking
    // overwrites it at every micro-step and only exploration reads it.
    double last_dx = 0.0, last_dy = 0.0;
    bool heading_pending = false;

    void settle_heading() {
        if (!heading_pending) return;
        fs.heading = std::atan2(last_dy, last_dx);
        heading_pending = false;
    }

    double wind_speed() const { return speed_of_wind; }
    bool has_wind() const { return wind_speed() >= kWindMin; }
    // Direction the wind blows FROM (the way "upwind" points), rad.
    double upwind_angle() const { return std::atan2(-wind.v, -wind.u); }

    // The advance is blocked when the headwind component along the direction
    // of travel reaches the blocking threshold (plan §4: the female does not
    // advance faster than the wind pushes her back).
    bool blocked(double dx, double dy) const {
        if (!has_wind()) return false;
        const double headwind = -(wind.u * dx + wind.v * dy);
        return headwind >= P.wind_block_threshold_ms;
    }

    double uniform(double lo, double hi) { return lo + (hi - lo) * rng.uniform_double(); }

    void spend(double len_m) {
        const double dt = len_m / P.flight_speed_ms;
        t_left -= dt;
        fs.flight_used_s += dt;
    }

    // Move along (dx, dy) (unit vector) by len; the AOI border stops the walk.
    void move(double dx, double dy, double len_m) {
        fs.x = std::clamp(fs.x + dx * len_m, 0.0, max_x);
        fs.y = std::clamp(fs.y + dy * len_m, 0.0, max_y);
        fs.path_used_m += len_m;   // path length counts the intended flight, even at the border
        spend(len_m);
        last_dx = dx;
        last_dy = dy;
        heading_pending = true;
        fs.has_heading = true;
    }

    double path_left() const { return P.daily_move_capacity_m - fs.path_used_m; }
};

// ---------------------------------------------------------------------------
// Paso 8c: the swarm as a source of stimulus (plan §4.1)
// ---------------------------------------------------------------------------

// Band depth of a person at distance d: contact 4 > visual 3 > olfactory 2 > CO2 1 > nothing 0.
inline int person_tier(const CascadeParams& P, double d) {
    if (d <= P.terminal_radius_m) return 4;
    if (d <= P.visual_radius_m) return 3;
    if (d <= P.olfactory_radius_m) return 2;
    if (d <= P.co2_activation_radius_m) return 1;
    return 0;
}

// Band depth of a swarm at distance d: capture (its "contact") 4 > visual 3 > olfactory 2.
// The swarm has no CO2 band: the male is not a relevant CO2 source (§4.1).
inline int swarm_tier(const SwarmStimulus& S, double d) {
    if (d <= S.capture_radius_m) return 4;
    if (d <= S.visual_radius_m) return 3;
    if (d <= S.olfactory_radius_m) return 2;
    return 0;
}

// The deepest candidate site at (x, y): the nearest one with positive weight within its
// olfactory radius (ties go to the lowest index). Returns its tier (0 = none); `k` its index.
int best_site(Flight& f, double x, double y, int32_t& k) {
    const SwarmStimulus& S = *f.sw;
    k = -1;
    S.field->query(x, y, S.olfactory_radius_m, f.scratch);
    double best = 0.0;
    for (const int32_t c : f.scratch) {
        if (S.site_weight(static_cast<size_t>(c)) <= 0.0) continue;
        const SwarmSite& st = S.field->at(static_cast<size_t>(c));
        const double d = std::hypot(st.x_m - x, st.y_m - y);
        if (k < 0 || d < best) { k = c; best = d; }
    }
    return k < 0 ? 0 : swarm_tier(S, best);
}

// Earliest entry t in [0, 1] of the segment (x0, y0)-(x1, y1) into the olfactory disc of a
// candidate site (the swept segment, never the end point: same rule as for the people).
bool swarm_entry(Flight& f, double x0, double y0, double x1, double y1, double& t_entry) {
    const SwarmStimulus& S = *f.sw;
    const double dx = x1 - x0, dy = y1 - y0;
    const double a = dx * dx + dy * dy;
    if (a <= 0.0) return false;
    const double R = S.olfactory_radius_m;
    S.field->query(0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * std::sqrt(a) + R, f.scratch);
    bool found = false;
    t_entry = 2.0;
    for (const int32_t c : f.scratch) {
        if (S.site_weight(static_cast<size_t>(c)) <= 0.0) continue;
        const SwarmSite& st = S.field->at(static_cast<size_t>(c));
        const double ex = x0 - st.x_m, ey = y0 - st.y_m;
        const double cc = ex * ex + ey * ey - R * R;
        double t;
        if (cc <= 0.0) {
            t = 0.0;
        } else {
            const double b = 2.0 * (dx * ex + dy * ey);
            const double disc = b * b - 4.0 * a * cc;
            if (disc < 0.0) continue;
            t = (-b - std::sqrt(disc)) / (2.0 * a);
            if (t < 0.0 || t > 1.0) continue;
        }
        if (t < t_entry) { t_entry = t; found = true; }
    }
    return found;
}

// One exploration / activation step. `band_radius` is the radius of the NEXT
// band the female can enter (CO2 radius when nothing is sensed, olfactory
// radius when activated); the step never exceeds it and is cut where the
// swept segment enters it.
void explore_step(Flight& f, bool sensed) {
    const CascadeParams& P = f.P;
    FlightState& fs = f.fs;
    f.settle_heading();
    const double band = sensed ? P.olfactory_radius_m : P.co2_activation_radius_m;
    double L = std::min({P.exploration_step_m, band, P.flight_speed_ms * f.t_left, f.path_left()});
    if (L <= 0.0) { f.t_left = 0.0; return; }

    double heading;
    if (sensed && f.has_wind()) {
        // ACTIVATION: orient upwind (optomotor), +-deviation.
        const double dev = deg2rad(P.anemotaxis_deviation_deg);
        heading = f.upwind_angle() + f.uniform(-dev, dev);
    } else if (f.has_wind() && f.rng.uniform_double() < P.casting_probability) {
        // Casting across the wind.
        const double dev = deg2rad(P.anemotaxis_deviation_deg);
        const double side = (f.rng.uniform_double() < 0.5) ? -1.0 : 1.0;
        heading = f.upwind_angle() + side * (deg2rad(P.casting_angle_deg) + f.uniform(-dev, dev));
    } else {
        // Correlated random walk (pure heading rule shared with the pool search).
        heading = crw_heading(fs.heading, fs.has_heading, P.exploration_step_correlation, f.rng);
    }
    const double dx = std::cos(heading), dy = std::sin(heading);
    if (f.blocked(dx, dy)) {          // the wind stops the advance: time passes, no progress
        f.spend(L);
        fs.heading = heading;
        fs.has_heading = true;
        return;
    }

    // Swept-segment detection: where the segment first comes within `band`
    // of a person, the female ENTERS that band and the step ends there.
    HumanCompartmentGrid::SegmentHit hit;
    double len = L;
    const double x1 = fs.x + dx * L, y1 = fs.y + dy * L;
    const bool entered = f.people && f.humans.nearest_to_segment(fs.x, fs.y, x1, y1, band, hit);
    // Paso 8c: the segment may enter the olfactory band of a swarm first. The step ends
    // there (1 mm past the entry) and nothing is locked: the competition between the
    // sources is decided at the top of the loop, at the new point (§4.1).
    double t_swarm = 2.0;
    const bool swarm_entered = f.sw != nullptr && swarm_entry(f, fs.x, fs.y, x1, y1, t_swarm);
    const double len_swarm = swarm_entered ? std::min(L, std::max(1e-3, t_swarm * L + 1e-3)) : L;
    if (swarm_entered && (!entered || len_swarm <= std::min(L, std::max(1e-3, hit.t_entry * L + 1e-3)))) {
        raise_stage(fs, sensed ? CascadeStage::ACTIVATION : CascadeStage::EXPLORATION);
        f.move(dx, dy, len_swarm);
        return;
    }
    if (entered) {
        // Step just PAST the entry point (1 mm) so rounding cannot leave her
        // on the wrong side of the band edge and re-trigger the same entry.
        len = std::min(L, std::max(1e-3, hit.t_entry * L + 1e-3));
        if (sensed) {
            fs.locked_person = hit.person;      // inside the olfactory band: track it
            raise_stage(fs, CascadeStage::PLUME);
        } else {
            raise_stage(fs, CascadeStage::ACTIVATION);
        }
    } else {
        raise_stage(fs, sensed ? CascadeStage::ACTIVATION : CascadeStage::EXPLORATION);
    }
    f.move(dx, dy, len);
}

// Visual band: no random draw and the same heading at every micro-step (the
// straight line to the person), so the whole approach is applied at once: the
// full steps that fit in the distance, the time and the path left, then the
// same partial step the step-by-step walk would take. Same result as that walk
// up to rounding. Needs a step shorter than the terminal radius.
void visual_approach(Flight& f, double d, double bearing) {
    const CascadeParams& P = f.P;
    const double v = P.flight_speed_ms, tau = P.dt_terminal_s, s = v * tau;
    const double ux = std::cos(bearing), uy = std::sin(bearing);
    raise_stage(f.fs, CascadeStage::VISUAL);
    if (f.blocked(ux, uy)) {              // the wind holds her until the time runs out
        const double lb = std::min(s, f.path_left());
        f.out.micro_ticks += static_cast<int64_t>(std::ceil(f.t_left / (lb / v) - 1e-9));
        f.fs.flight_used_s += f.t_left;
        f.t_left = 0.0;
        return;
    }
    const int64_t to_contact = static_cast<int64_t>(std::ceil((d - P.terminal_radius_m) / s));
    const int64_t fit = std::min(static_cast<int64_t>(std::floor(f.t_left / tau + 1e-9)),
                                 static_cast<int64_t>(std::floor(f.path_left() / s + 1e-9)));
    const int64_t n = std::min(to_contact, fit);
    if (n > 0) {
        f.move(ux, uy, static_cast<double>(n) * s);
        f.out.micro_ticks += n;
    }
    if (to_contact > fit && f.t_left > 1e-9 && f.path_left() > 1e-9) {
        f.move(ux, uy, std::min({s, v * f.t_left, f.path_left()}));
        f.out.micro_ticks += 1;
    }
}

// One micro-step towards the locked person. Returns true when she lands.
bool track_step(Flight& f) {
    const CascadeParams& P = f.P;
    FlightState& fs = f.fs;
    const HumanSoA& pp = f.humans.people();
    const size_t k = static_cast<size_t>(fs.locked_person);
    const double tx = static_cast<double>(pp.cur_x[k]), ty = static_cast<double>(pp.cur_y[k]);
    const double ddx = tx - fs.x, ddy = ty - fs.y;
    const double d = std::hypot(ddx, ddy);

    if (d <= P.terminal_radius_m) {
        // CONTACT (by distance); LANDING needs the speed gate held for
        // landing_speed_hold_s, sampled at dt_terminal_s (75 samples at 25 Hz).
        raise_stage(fs, CascadeStage::CONTACT);
        const double hold = P.landing_speed_hold_s;
        if (f.t_left + 1e-12 < hold) { f.t_left = 0.0; return false; }   // not enough time left today
        f.t_left -= hold;
        fs.flight_used_s += hold;
        f.out.micro_ticks += static_cast<int64_t>(std::llround(hold / P.dt_terminal_s));
        raise_stage(fs, CascadeStage::LANDED);
        f.out.landed = true;
        f.out.person = fs.locked_person;
        return true;
    }
    if (d > P.olfactory_radius_m) {       // lost the plume entirely: back to activation
        fs.locked_person = -1;
        return false;
    }

    const double bearing = std::atan2(ddy, ddx);
    if (d <= P.visual_radius_m && P.flight_speed_ms * P.dt_terminal_s < P.terminal_radius_m) {
        visual_approach(f, d, bearing);
        return false;
    }
    double dt, len, heading;
    if (d <= P.visual_radius_m) {
        raise_stage(fs, CascadeStage::VISUAL);
        dt = P.dt_terminal_s;
        heading = bearing;                       // vector towards the silhouette
        len = std::min(P.flight_speed_ms * dt, d);
    } else {
        raise_stage(fs, CascadeStage::PLUME);
        dt = P.dt_olfactory_s;
        if (f.rng.uniform_double() < P.casting_probability) {
            // Plume lost: cast across the line to the source for the plume memory.
            const double dev = deg2rad(P.anemotaxis_deviation_deg);
            const double side = (f.rng.uniform_double() < 0.5) ? -1.0 : 1.0;
            heading = bearing + side * (deg2rad(P.casting_angle_deg) + f.uniform(-dev, dev));
            dt = P.plume_memory_s;
        } else {
            const double dev = deg2rad(P.anemotaxis_deviation_deg);
            heading = bearing + f.uniform(-dev, dev);
        }
        len = P.flight_speed_ms * dt;
    }
    len = std::min({len, P.flight_speed_ms * f.t_left, f.path_left()});
    if (len <= 0.0) { f.t_left = 0.0; return false; }
    f.out.micro_ticks += std::max<int64_t>(1, static_cast<int64_t>(std::llround(
        (len / P.flight_speed_ms) / ((d <= P.visual_radius_m) ? P.dt_terminal_s : P.dt_olfactory_s))));
    const double dx = std::cos(heading), dy = std::sin(heading);
    if (f.blocked(dx, dy)) {
        f.spend(len);
        return false;
    }
    f.move(dx, dy, len);
    return false;
}

// She reached the capture disc: she is PRESENT at the swarm (§8.1). The commitment ends
// with the event and the phase with it (she stays in the swarm for the rest of the window).
bool arrive_at_swarm(Flight& f) {
    f.out.swarm_site = f.fs.locked_site;
    f.fs.locked_site = -1;
    raise_stage(f.fs, CascadeStage::CONTACT);
    f.t_left = 0.0;
    return true;
}

// One micro-step towards the locked swarm site. Returns true when she arrives. The bands
// of the swarm change the mechanism like those of a person (§4): in the olfactory band the
// plume tracking (with casting), in the visual band the straight vector to the marker,
// at the capture radius the arrival. A step never crosses the next band.
bool track_swarm_step(Flight& f) {
    const CascadeParams& P = f.P;
    const SwarmStimulus& S = *f.sw;
    FlightState& fs = f.fs;
    const SwarmSite& site = S.field->at(static_cast<size_t>(fs.locked_site));
    const double ddx = site.x_m - fs.x, ddy = site.y_m - fs.y;
    const double d = std::hypot(ddx, ddy);
    if (d <= S.capture_radius_m) return arrive_at_swarm(f);
    if (d > S.olfactory_radius_m) {       // lost the plume of the swarm
        fs.locked_site = -1;
        return false;
    }
    const double bearing = std::atan2(ddy, ddx);
    const double v = P.flight_speed_ms;
    if (d <= S.visual_radius_m) {
        raise_stage(fs, CascadeStage::VISUAL);
        const double ux = std::cos(bearing), uy = std::sin(bearing);
        if (f.blocked(ux, uy)) {          // the wind holds her until the time runs out
            fs.flight_used_s += f.t_left;
            f.t_left = 0.0;
            return false;
        }
        const double len = std::min({d - S.capture_radius_m + 1e-3, v * f.t_left, f.path_left()});
        if (len <= 0.0) { f.t_left = 0.0; return false; }
        f.out.micro_ticks += std::max<int64_t>(1, static_cast<int64_t>(
            std::llround(len / (v * P.dt_terminal_s))));
        f.move(ux, uy, len);
        if (std::hypot(site.x_m - fs.x, site.y_m - fs.y) <= S.capture_radius_m) {
            return arrive_at_swarm(f);
        }
        return false;
    }
    raise_stage(fs, CascadeStage::PLUME);
    double dt = P.dt_olfactory_s, heading;
    const double dev = deg2rad(P.anemotaxis_deviation_deg);
    if (f.rng.uniform_double() < P.casting_probability) {
        const double side = (f.rng.uniform_double() < 0.5) ? -1.0 : 1.0;
        heading = bearing + side * (deg2rad(P.casting_angle_deg) + f.uniform(-dev, dev));
        dt = P.plume_memory_s;
    } else {
        heading = bearing + f.uniform(-dev, dev);
    }
    const double len = std::min({v * dt, d - S.visual_radius_m + 1e-3, v * f.t_left, f.path_left()});
    if (len <= 0.0) { f.t_left = 0.0; return false; }
    f.out.micro_ticks += std::max<int64_t>(1, static_cast<int64_t>(
        std::llround((len / v) / P.dt_olfactory_s)));
    const double dx = std::cos(heading), dy = std::sin(heading);
    if (f.blocked(dx, dy)) {
        f.spend(len);
        return false;
    }
    f.move(dx, dy, len);
    return false;
}

// Commitment (§4.1 step 4): she keeps her target until she loses its band, the memory
// expires, an event happens or the budget ends; she only draws again when a DEEPER band
// appears. Returns true when the target changed.
bool redraw_if_deeper(Flight& f) {
    FlightState& fs = f.fs;
    if (fs.locked_person >= 0) {
        const HumanSoA& pp = f.humans.people();
        const size_t k = static_cast<size_t>(fs.locked_person);
        const int tp = person_tier(f.P, std::hypot(pp.cur_x[k] - fs.x, pp.cur_y[k] - fs.y));
        int32_t site = -1;
        if (best_site(f, fs.x, fs.y, site) > tp) {
            fs.locked_person = -1;
            fs.locked_site = site;
            return true;
        }
    } else if (fs.locked_site >= 0 && f.people) {
        const SwarmSite& st = f.sw->field->at(static_cast<size_t>(fs.locked_site));
        const int ts = swarm_tier(*f.sw, std::hypot(st.x_m - fs.x, st.y_m - fs.y));
        HumanCompartmentGrid::SegmentHit here;
        if (f.humans.nearest_to_segment(fs.x, fs.y, fs.x, fs.y, f.P.co2_activation_radius_m, here) &&
            person_tier(f.P, here.d_min) > ts && here.d_min <= f.P.olfactory_radius_m) {
            fs.locked_site = -1;
            fs.locked_person = here.person;
            return true;
        }
    }
    return false;
}

}  // namespace

double SwarmStimulus::site_weight(size_t k) const {
    if (capacity != nullptr && occupancy != nullptr && k < capacity->size() && k < occupancy->size() &&
        (*occupancy)[k] >= (*capacity)[k]) {
        return 0.0;   // a full swarm does not attract a male
    }
    if (size_exponent == 0.0 || sizes == nullptr || k >= sizes->size() || reference_size <= 0.0) return weight;
    return weight * std::pow(static_cast<double>((*sizes)[k]) / reference_size, size_exponent);
}

const char* cascade_stage_name(CascadeStage s) {
    switch (s) {
        case CascadeStage::NONE:        return "NONE";
        case CascadeStage::EXPLORATION: return "EXPLORATION";
        case CascadeStage::ACTIVATION:  return "ACTIVATION";
        case CascadeStage::PLUME:       return "PLUME";
        case CascadeStage::VISUAL:      return "VISUAL";
        case CascadeStage::CONTACT:     return "CONTACT";
        case CascadeStage::LANDED:      return "LANDED";
    }
    return "NONE";
}

CascadeParams CascadeParams::for_species(MosquitoSpeciesId id) {
    const ModelConfig& cfg = load_config();
    const SpeciesRow& r = cfg.species.rows.at(species_row_name(id));
    CascadeParams p;
    p.co2_activation_radius_m = r.co2_activation_radius_m;
    p.olfactory_radius_m = r.olfactory_radius_m;
    p.visual_radius_m = r.visual_radius_m;
    p.terminal_radius_m = r.terminal_radius_m;
    p.flight_speed_ms = r.flight_speed_ms;
    p.exploration_range_m = r.exploration_range_m;
    p.exploration_step_m = r.exploration_step_m;
    p.exploration_step_correlation = r.exploration_step_correlation;
    p.casting_probability = r.casting_probability;
    p.casting_angle_deg = r.casting_angle_deg;
    p.plume_memory_s = r.plume_memory_s;                 // the species row wins
    p.anemotaxis_deviation_deg = r.anemotaxis_deviation_deg;
    p.wind_block_threshold_ms = r.wind_block_threshold_ms;
    p.daily_move_capacity_m = r.daily_move_capacity_m;
    p.directed_flight_budget_h = r.directed_flight_budget_h;   // the species row wins
    p.dt_terminal_s = cfg.integration.dt_terminal_s;
    p.dt_olfactory_s = cfg.integration.dt_olfactory_s;
    p.landing_speed_mm_s = cfg.integration.landing_speed_mm_s;
    p.landing_speed_hold_s = cfg.integration.landing_speed_hold_s;
    p.phase_duration_hours = cfg.integration.phase_duration_hours;
    p.activity_weights = r.activity_weights;
    return p;
}

namespace {
// Name -> member of the cascade keys a scenario may override.
using Member = double CascadeParams::*;
const std::pair<const char*, Member> kOverridable[] = {
    {"co2_activation_radius_m", &CascadeParams::co2_activation_radius_m},
    {"olfactory_radius_m", &CascadeParams::olfactory_radius_m},
    {"visual_radius_m", &CascadeParams::visual_radius_m},
    {"terminal_radius_m", &CascadeParams::terminal_radius_m},
    {"flight_speed_ms", &CascadeParams::flight_speed_ms},
    {"exploration_range_m", &CascadeParams::exploration_range_m},
    {"exploration_step_m", &CascadeParams::exploration_step_m},
    {"exploration_step_correlation", &CascadeParams::exploration_step_correlation},
    {"casting_probability", &CascadeParams::casting_probability},
    {"casting_angle_deg", &CascadeParams::casting_angle_deg},
    {"plume_memory_s", &CascadeParams::plume_memory_s},
    {"anemotaxis_deviation_deg", &CascadeParams::anemotaxis_deviation_deg},
    {"wind_block_threshold_ms", &CascadeParams::wind_block_threshold_ms},
    {"daily_move_capacity_m", &CascadeParams::daily_move_capacity_m},
    {"directed_flight_budget_h", &CascadeParams::directed_flight_budget_h},
};
}  // namespace

bool CascadeParams::is_overridable(const std::string& name) {
    for (const auto& [k, m] : kOverridable) { (void)m; if (name == k) return true; }
    return false;
}

bool CascadeParams::apply_override(const std::string& name, double value) {
    for (const auto& [k, m] : kOverridable) {
        if (name != k) continue;
        CascadeParams trial = *this;
        trial.*m = value;
        if (!(trial.terminal_radius_m < trial.visual_radius_m &&
              trial.visual_radius_m < trial.olfactory_radius_m &&
              trial.olfactory_radius_m <= trial.co2_activation_radius_m)) {
            throw std::invalid_argument("override " + name + " = " + std::to_string(value) +
                                        " breaks terminal < visual < olfactory < co2_activation");
        }
        *this = trial;
        return true;
    }
    return false;
}

double CascadeParams::phase_flight_seconds(int phase) const {
    const size_t p = static_cast<size_t>(phase);
    if (p >= 4 || activity_weights[p] <= 0.0) return 0.0;
    const double budget_s = directed_flight_budget_h * 3600.0;
    return std::min(phase_duration_hours[p] * 3600.0, activity_weights[p] * budget_s);
}

PhaseOutcome fly_phase(const CascadeParams& params,
                       const HumanCompartmentGrid& humans,
                       FlightState& fs, int phase,
                       const WindSample& wind,
                       double width_m, double height_m, Prng& rng,
                       const SwarmStimulus* swarm)
{
    const double budget_s = params.directed_flight_budget_h * 3600.0;
    Flight f{params, humans, fs, wind, width_m, height_m, rng,
             std::min(params.phase_flight_seconds(phase), budget_s - fs.flight_used_s), {}, nullptr, true, {}};
    // The swarm is a candidate only in the phase that holds its window (§4.1); outside it,
    // w_swarm = 0 and a swarm she was tracking is lost.
    if (swarm != nullptr && swarm->usable() && phase == swarm->window_phase) {
        f.sw = swarm;
        f.people = !swarm->swarm_only;
    } else {
        fs.locked_site = -1;
    }

    for (int64_t guard = 0; guard < 2'000'000 && f.t_left > 1e-9 && f.path_left() > 1e-9; ++guard) {
        if (f.sw != nullptr && redraw_if_deeper(f)) continue;
        if (fs.locked_site >= 0) {
            if (track_swarm_step(f)) break;
            continue;
        }
        if (fs.locked_person >= 0) {
            if (track_step(f)) break;
            continue;
        }
        HumanCompartmentGrid::SegmentHit here;
        const bool sensed = f.people && humans.nearest_to_segment(
            fs.x, fs.y, fs.x, fs.y, params.co2_activation_radius_m, here);
        const int tp = sensed ? person_tier(params, here.d_min) : 0;
        if (f.sw != nullptr) {
            int32_t site = -1;
            const int ts = best_site(f, fs.x, fs.y, site);
            if (ts >= 2) {
                // Competition between the types of source (§4.1): the deeper band wins; on a
                // tie of band a roulette w_i / sum(w) (a person: pref.human).
                bool swarm_wins = tp < 2 || ts > tp;
                if (tp >= 2 && ts == tp) {
                    const double wp = f.sw->person_weight;
                    const double ws = f.sw->site_weight(static_cast<size_t>(site));
                    swarm_wins = rng.uniform_double() * (wp + ws) >= wp;
                }
                if (swarm_wins) {
                    fs.locked_site = site;
                    raise_stage(fs, ts >= 3 ? CascadeStage::VISUAL : CascadeStage::PLUME);
                    continue;
                }
            }
        }
        if (sensed && here.d_min <= params.olfactory_radius_m) {
            fs.locked_person = here.person;          // already inside the olfactory band
            raise_stage(fs, CascadeStage::PLUME);
            continue;
        }
        explore_step(f, sensed);
    }
    f.settle_heading();
    return f.out;
}

}  // namespace mal_abm_fast
