// SPDX-License-Identifier: MIT
// The command-line run (`run ...` arguments) as a session, so that the state API builds its engine with
// EXACTLY the code of the command line and writes EXACTLY the same output files.
#pragma once

#include <chrono>
#include <memory>
#include <nlohmann/json_fwd.hpp>

namespace mal_abm_fast {

class Engine;
struct Config;

/// A run that ends with an exit code: a failure, or the help / version of the command line (code 0, no
/// run). Thrown by RunSession::create.
struct RunFailed {
    int code;
};

/// One rollout of a command-line run, built but not yet stepped. `create` reads the command line and
/// builds the rollout's engine. The caller advances the days (`engine().step()`, then `after_day(d)`
/// for each day, 0-based) and calls `finish()`, which writes the outputs of the whole run. One process
/// is one rollout of an ensemble of `n_rollouts`: seed = --seed + rollout_index, its own files, a share
/// of the threads. The session owns the engine: it is destroyed with the session.
class RunSession {
public:
    /// Throws RunFailed on a failure and std::runtime_error ("config: ...") on an invalid configuration.
    static std::unique_ptr<RunSession> create(const nlohmann::json& dict, int rollout_index, int n_rollouts);
    ~RunSession();
    RunSession(const RunSession&) = delete;
    RunSession& operator=(const RunSession&) = delete;

    Engine& engine();
    int days() const;
    const Config& config() const;
    std::chrono::sys_days start() const;
    void after_day(int d);
    void finish();

private:
    RunSession();
    struct Impl;
    std::unique_ptr<Impl> p_;
};

}  // namespace mal_abm_fast
