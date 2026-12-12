// The command-line run (`mal_abm_fast run ...`) as a function, so that the state API builds its engine
// with EXACTLY the code of the command line and writes EXACTLY the same output files.
#pragma once

#include <chrono>
#include <functional>
#include <memory>

namespace mal_abm_fast {

class Engine;

/// What the state API plugs into a run. With a hook the run is built and configured as usual (one
/// rollout), but the day loop and the final outputs are handed over: `run_cli` calls `drive` and
/// keeps every local alive until `drive` returns. `after_day(d)` writes what the command line writes
/// after day d (0-based): GIF frames, logs, snapshots. `finish()` writes what it writes at the end.
struct RunHook {
    virtual ~RunHook() = default;
    /// Ensemble member: when `n_rollouts > 0` the run is ONLY rollout `rollout_index` of an ensemble of
    /// `n_rollouts` (seed = --seed + rollout_index, its own files and sidecar, a share of the threads).
    /// `n_rollouts == 0` (default) keeps the single rollout of the command line.
    int rollout_index = 0;
    int n_rollouts = 0;
    virtual void drive(Engine& engine, int days, std::chrono::sys_days start,
                       const std::function<void(int)>& after_day,
                       const std::function<void()>& finish) = 0;
};

/// A run that ends with an exit code: a failure, or the help / version of the command line (code 0, no
/// run). The command line returns `code` from `main`; with a hook it is thrown to the state API.
struct RunFailed {
    int code;
};

/// One rollout of a command-line run, built but not yet stepped. `create` reads the command line and
/// builds the rollout's engine. The caller advances the days (`engine().step()`, then `after_day(d)`
/// for each day, 0-based) and calls `finish()`, which writes the outputs of the whole run. One process
/// is one rollout of an ensemble of `n_rollouts`: seed = --seed + rollout_index, its own files, a share
/// of the threads.
class RunSession {
public:
    /// Throws RunFailed on a failure, and on the help of the command line (code 0, no run).
    static std::unique_ptr<RunSession> create(int argc, char** argv, int rollout_index, int n_rollouts);
    ~RunSession();
    RunSession(const RunSession&) = delete;
    RunSession& operator=(const RunSession&) = delete;

    Engine& engine();
    int days() const;
    std::chrono::sys_days start() const;
    void after_day(int d);
    void finish();
    /// The line the command line prints when its rollout is complete (not printed under a hook).
    void announce() const;

private:
    RunSession();
    struct Impl;
    std::unique_ptr<Impl> p_;
};

/// The `main` of the command line. Returns the exit code. `hook` may be null (the command line).
/// Transitional (stage 5.2): a thin wrapper over RunSession until the hook is removed (stage 5.3).
int run_cli(int argc, char** argv, RunHook* hook = nullptr);

}  // namespace mal_abm_fast
