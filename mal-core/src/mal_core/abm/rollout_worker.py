"""One rollout of an ensemble, in its own Python process (plan abm-handle-unico, P1d3).

``python -m mal_core.abm.rollout_worker --index I --n-rollouts N`` reads one JSON object on stdin,
``{"flags": {...}, "timeout_s": number | null}``, and runs rollout I (0-based) of N through
``wrapper.run_rollout``. The flags are the run's config dict in JSON: the values keep their types (bool,
int, float, str; a path arrives as its string), and ``null`` values are dropped by ``wrapper.clean_flags``. The exit code is the run's (0, 1 or 124); its message goes to stderr.

``launch`` is the one place an ensemble member is started as a process; ``wrapper`` calls it.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from typing import Any

# Margin (s) over the run's time limit before a rollout's process is killed as hung.
ROLLOUT_GUARD_S = 60.0


def launch(index: int, n_rollouts: int, flags: dict[str, Any], timeout_s: float | None) -> dict[str, Any]:
    """Run rollout ``index`` (0-based) of ``n_rollouts`` in its own Python process.

    The flags and the time limit go to the process as JSON on stdin. Returns
    ``{"returncode", "stdout", "stderr"}``; a process that outlives its guard is killed and gives 124.
    """
    payload = json.dumps({"flags": flags, "timeout_s": timeout_s}, default=str)
    guard = None if timeout_s is None else float(timeout_s) + ROLLOUT_GUARD_S
    cmd = [sys.executable, "-m", "mal_core.abm.rollout_worker",
           "--index", str(index), "--n-rollouts", str(n_rollouts)]
    try:
        proc = subprocess.run(cmd, input=payload, capture_output=True, text=True, timeout=guard, check=False)
    except subprocess.TimeoutExpired:
        return {"returncode": 124, "stdout": "",
                "stderr": f"rollout {index + 1}: timeout: el proceso no terminó en {guard:g} s"}
    return {"returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mal_core.abm.rollout_worker")
    parser.add_argument("--index", type=int, required=True, help="rollout index, 0-based")
    parser.add_argument("--n-rollouts", type=int, required=True, help="size of the ensemble")
    args = parser.parse_args(argv)
    payload = json.loads(sys.stdin.read())

    from mal_core.abm.wrapper import run_rollout

    result = run_rollout(payload["flags"], timeout_s=payload.get("timeout_s"),
                         index=args.index, n_rollouts=args.n_rollouts)
    if result["stderr"]:
        sys.stderr.write(result["stderr"] + "\n")
    return int(result["returncode"])


if __name__ == "__main__":
    raise SystemExit(main())
