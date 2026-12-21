# SPDX-License-Identifier: MIT
"""Red check of the Scenarios tab acceptance tests V1-V23 (plan mal-ui-escenarios), the counterpart of red_check.py for
test_09_scenarios.py. The tests are the acceptance tests OF THE TAB; the file keeps its name (see status_scenarios.py).

A test that is not expected to pass on the host must fail with its "empty SUT" (NotImplementedError), not with any other
error (misconfiguration, a typo in the DSL, a missing import, a bridge that does not answer). The tests that are expected
to pass (status_scenarios.EXPECTED_GREEN) must pass. The static contract requires that: the test file never touches a
driver (only dsl_scenarios.py does, through sv.<driver>.<op>), every operation used there is declared in
drivers_scenarios.py, and every test carries the level its plan section gives it.
Exit 0 only if that holds. Run:  uv run --no-project --with pytest python mal-ui/tests/live/red_check_scenarios.py
"""
import importlib.util
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from drivers_scenarios import APP_OPS, CATALOG_OPS, REPLAY_OPS, RUN_OPS, SCREEN_OPS  # noqa: E402
from status_scenarios import ALL, EXPECTED_GREEN  # noqa: E402

here = Path(__file__).parent
TEST_FILE = here / "test_09_scenarios.py"
DSL_FILE = here / "dsl_scenarios.py"
DRIVER_NAMES = {"catalog": CATALOG_OPS, "replay": REPLAY_OPS, "screen": SCREEN_OPS, "run": RUN_OPS, "app": APP_OPS}
EXPECTED_LEVEL = {
    **{f"V{n}": "catalog" for n in (1, 2, 3, 19)},
    **{f"V{n}": "screen" for n in (4, 5, 6, 7, 8, 14, 15, 16)},
    **{f"V{n}": "replay" for n in (9, 10, 11, 12, 13)},
    **{f"V{n}": "run" for n in (17, 18, 22)},
    **{f"V{n}": "app" for n in (20, 21, 23)},
}

contract = []

# 1. The test file reaches no driver: no sv.<anything>, and it imports from the drivers module only empty_world.
test_src = TEST_FILE.read_text()
for m in re.finditer(r"\bsv\.(\w+)", test_src):
    contract.append(f"test_09_scenarios.py: touches sv.{m.group(1)} directly (tests must go through the DSL)")
for m in re.finditer(r"from drivers_scenarios import ([^\n(]+)", test_src):
    if m.group(1).strip() != "empty_world":
        contract.append(f"test_09_scenarios.py: imports {m.group(1).strip()} from the drivers module")

# 2. The DSL reaches only declared operations of the five drivers, and nothing else on sv.
dsl_src = DSL_FILE.read_text()
used = {name: set() for name in DRIVER_NAMES}
for m in re.finditer(r"\bsv\.(\w+)(?:\.(\w+))?", dsl_src):
    attr, op = m.group(1), m.group(2)
    if attr == "memo" or (attr in DRIVER_NAMES and op is None):
        continue  # memo, and a bare mention of a driver in prose (no operation is called)
    if attr not in DRIVER_NAMES:
        contract.append(f"dsl_scenarios.py: sv.{attr} is not a driver of the world")
        continue
    if op is None or op not in DRIVER_NAMES[attr]:
        contract.append(f"dsl_scenarios.py: sv.{attr}.{op} is not a declared operation")
    else:
        used[attr].add(op)

# 3. Declared operations that the DSL never calls are reported, not failed (as in red_check.py).
unused = [f"{d}.{o}" for d, ops in DRIVER_NAMES.items() for o in sorted(set(ops) - used[d])]

# 4. Each test carries the level of its plan section (the attribute set by level() in the test file).
spec = importlib.util.spec_from_file_location("test_09_scenarios", TEST_FILE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
for name in dir(module):
    if not name.startswith("test_V"):
        continue
    test_id = name.split("_")[1]
    level = getattr(getattr(module, name), "scenario_level", None)
    if level != EXPECTED_LEVEL.get(test_id):
        contract.append(f"{name}: level is {level!r}, the plan says {EXPECTED_LEVEL.get(test_id)!r}")

# 5. Run the file and read the outcome of each test.
with tempfile.TemporaryDirectory() as tmp:
    xml = Path(tmp) / "r.xml"
    subprocess.run([sys.executable, "-m", "pytest", str(TEST_FILE), "-q", "-p", "no:cacheprovider",
                    f"--junitxml={xml}"], capture_output=True, text=True, cwd=here)
    cases = list(ET.parse(xml).getroot().iter("testcase"))
    red, wrong, unexpected, missing = 0, [], [], []
    for c in cases:
        name = c.get("name")
        test_id = name.split("_")[1]
        bad = c.find("failure") if c.find("failure") is not None else c.find("error")
        if bad is None:
            if test_id not in EXPECTED_GREEN:
                unexpected.append(name)
        elif test_id in EXPECTED_GREEN:
            missing.append((name, (bad.get("message") or "")[:150]))
        elif "empty SUT" in (bad.get("message") or ""):
            red += 1
        else:
            wrong.append((name, (bad.get("message") or "")[:150]))
    n = len(cases)
    ids = sorted(c.get("name").split("_")[1] for c in cases)
    if ids != sorted(ALL):
        contract.append(f"the file collects {n} tests, not the 23 acceptance tests V1-V23")

print(f"{n} tests: {len(EXPECTED_GREEN)} expected to pass, {red} red for the right reason (empty SUT), "
      f"{len(wrong)} red for the wrong reason, {len(unexpected)} unexpected passes, {len(missing)} expected passes that fail")
for c in contract:
    print("  CONTRACT:", c)
for u in unused:
    print("  DECLARED BUT UNUSED:", u)
for name, msg in wrong:
    print("  WRONG REASON:", name, "-", msg)
for name, msg in missing:
    print("  EXPECTED TO PASS BUT FAILS:", name, "-", msg)
for name in unexpected:
    print("  UNEXPECTED PASS:", name)
sys.exit(1 if wrong or missing or unexpected or contract or n != len(ALL) else 0)
