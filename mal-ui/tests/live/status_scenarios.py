# SPDX-License-Identifier: MIT
"""Status of the Scenarios tab scenarios V1-V18 (plan mal-ui-escenarios): runs test_09_scenarios.py and prints
each scenario as green or red.

Expected state on the host: the catalogue (V1-V3), the replay (V9-V13) and the screen (V4-V8, V14-V16) pass, and
V17-V18 are red with "empty SUT" (the runner is wired only in the container, or with MAL_UI_RECORD_SCENARIOS=1; see
real_scenarios.record_available). The exit code is 0 only when exactly that holds. The ids that pass are written to
green_scenarios.txt (space-separated), next to this file.

Run from the repository root:  uv run --no-project --with pytest python mal-ui/tests/live/status_scenarios.py
"""
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEST_FILE = HERE / "test_09_scenarios.py"
GREEN_FILE = HERE / "green_scenarios.txt"
EXPECTED_GREEN = {f"V{n}" for n in range(1, 17)}
ALL = [f"V{n}" for n in range(1, 19)]


def run_tests() -> dict[str, tuple[str, str]]:
    """Maps each scenario id to (outcome, message): outcome is passed, empty or wrong."""
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "scenarios.xml"
        subprocess.run([sys.executable, "-m", "pytest", str(TEST_FILE), "-q", "-p", "no:cacheprovider",
                        f"--junitxml={report}"], capture_output=True, text=True, cwd=HERE.parents[2])
        outcomes: dict[str, tuple[str, str]] = {}
        for case in ET.parse(report).getroot().iter("testcase"):
            scenario = case.get("name", "").split("_")[1]
            bad = case.find("failure") if case.find("failure") is not None else case.find("error")
            if bad is None:
                outcomes[scenario] = ("passed", "")
                continue
            message = (bad.get("message") or "").strip() or (bad.text or "").strip()
            outcomes[scenario] = ("empty" if "empty SUT" in message else "wrong", message[:200])
    return outcomes


def main() -> int:
    outcomes = run_tests()
    problems = []
    for scenario in ALL:
        if scenario not in outcomes:
            print(f"{scenario:4} missing: the test is not collected")
            problems.append(scenario)
            continue
        outcome, message = outcomes[scenario]
        if outcome == "passed":
            print(f"{scenario:4} green")
        elif outcome == "empty":
            print(f"{scenario:4} red   empty SUT: {message}")
        else:
            print(f"{scenario:4} red   WRONG REASON: {message}")
        if (scenario in EXPECTED_GREEN) != (outcome == "passed") or (outcome == "wrong"):
            problems.append(scenario)

    green = [s for s in ALL if outcomes.get(s, ("", ""))[0] == "passed"]
    GREEN_FILE.write_text(" ".join(green) + "\n", encoding="utf-8")
    print(f"green: {len(green)} of {len(ALL)} ({' '.join(green)})")
    if problems:
        print(f"not as expected: {sorted(set(problems))}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
