# SPDX-License-Identifier: MIT
"""Status of the acceptance tests V1-V23 of the Scenarios tab (plan mal-ui-escenarios). The tests are the acceptance tests
OF THE TAB, not the ABM scenarios E00-E42 the tab lists. This file runs test_09_scenarios.py and prints each test as
green or red. (The file keeps its name: it was cheaper than renaming it.)

Expected state on the host: the catalogue (V1-V3), the replay (V9-V13) and the screen searches and list that the bridge
answers (V4-V6, V16) pass. Everything else is red: the runner (V17, V18, V22) and the application (V20, V21, V23) are the
empty SUT on the host, and V7, V8, V14, V15 and V19 fail on the bridge (frontend/tools/screen_rpc.ts still speaks the old
sidebar selectors). The exit code is 0 only when exactly EXPECTED_GREEN is the set that passes and no red test fails for
a reason other than "empty SUT" in the expected state. The ids that pass are written to green_scenarios.txt next to
this file.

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
ALL = [f"V{n}" for n in range(1, 24)]
# the tests that pass on the host with the drivers that run here (catalogue, replay, bridged screen)
EXPECTED_GREEN = {"V1", "V2", "V3", "V4", "V5", "V6", "V9", "V10", "V11", "V12", "V13", "V16"}


def run_tests() -> dict[str, tuple[str, str]]:
    """Maps each acceptance test id to (outcome, message): outcome is passed, empty (empty SUT) or wrong."""
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "scenarios.xml"
        subprocess.run([sys.executable, "-m", "pytest", str(TEST_FILE), "-q", "-p", "no:cacheprovider",
                        f"--junitxml={report}"], capture_output=True, text=True, cwd=HERE.parents[2])
        outcomes: dict[str, tuple[str, str]] = {}
        for case in ET.parse(report).getroot().iter("testcase"):
            test_id = case.get("name", "").split("_")[1]
            bad = case.find("failure") if case.find("failure") is not None else case.find("error")
            if bad is None:
                outcomes[test_id] = ("passed", "")
                continue
            message = (bad.get("message") or "").strip() or (bad.text or "").strip()
            outcomes[test_id] = ("empty" if "empty SUT" in message else "wrong", message[:200])
    return outcomes


def main() -> int:
    outcomes = run_tests()
    problems = []
    for test_id in ALL:
        if test_id not in outcomes:
            print(f"{test_id:4} missing: the test is not collected")
            problems.append(test_id)
            continue
        outcome, message = outcomes[test_id]
        if outcome == "passed":
            print(f"{test_id:4} green")
        elif outcome == "empty":
            print(f"{test_id:4} red   empty SUT: {message}")
        else:
            print(f"{test_id:4} red   WRONG REASON: {message}")
        if (test_id in EXPECTED_GREEN) != (outcome == "passed") or (outcome == "wrong"):
            problems.append(test_id)

    green = [t for t in ALL if outcomes.get(t, ("", ""))[0] == "passed"]
    GREEN_FILE.write_text(" ".join(green) + "\n", encoding="utf-8")
    print(f"green: {len(green)} of {len(ALL)} ({' '.join(green)})")
    if problems:
        print(f"not as expected: {sorted(set(problems))}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
