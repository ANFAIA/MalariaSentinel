// The command-line run (`mal_abm_fast run ...`) as a function, so that the state API builds its engine
// with EXACTLY the code of the command line and writes EXACTLY the same output files.
#pragma once

#include <chrono>
#include <functional>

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

/// A failure that the command line reports with an exit code; with a hook it is thrown instead.
struct RunFailed {
    int code;
};

/// The `main` of the command line. Returns the exit code. `hook` may be null (the command line).
int run_cli(int argc, char** argv, RunHook* hook = nullptr);

}  // namespace mal_abm_fast
