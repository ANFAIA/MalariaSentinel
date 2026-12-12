"""One rollout of an ensemble, in its own Python process (plan abm-handle-unico, P1d3).

``python -m mal_core.abm.rollout_worker --index I --n-rollouts N`` reads one JSON object on stdin,
``{"flags": {...}, "observe": [...] | null, "timeout_s": number | null}``, and runs rollout I
(0-based) of N through ``wrapper.run_rollout``. The exit code is the run's (0, 1 or 124); its
message goes to stderr. It is launched by ``wrapper._launch_rollout``, not by hand.
"""
from __future__ import annotations

import argparse
import json
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m mal_core.abm.rollout_worker")
    parser.add_argument("--index", type=int, required=True, help="rollout index, 0-based")
    parser.add_argument("--n-rollouts", type=int, required=True, help="size of the ensemble")
    args = parser.parse_args(argv)
    payload = json.loads(sys.stdin.read())

    from mal_core.abm.wrapper import run_rollout

    result = run_rollout(payload["flags"], observe=payload.get("observe"),
                         timeout_s=payload.get("timeout_s"), index=args.index, n_rollouts=args.n_rollouts)
    if result["stderr"]:
        sys.stderr.write(result["stderr"] + "\n")
    return int(result["returncode"])


if __name__ == "__main__":
    raise SystemExit(main())
