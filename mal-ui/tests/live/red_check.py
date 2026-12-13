# SPDX-License-Identifier: MIT
"""Red check of the live-simulation harness (plan abm-en-directo, "Red harness").

Runs every scenario against the empty SUT and requires that ALL of them fail, each with the
empty SUT's NotImplementedError (behaviour missing), not with any other error (misconfiguration,
a typo in the DSL, a missing import). Scenarios that pass must be listed in green.txt.
Exit 0 only if that holds. Run:  uv run --no-project --with pytest python mal-ui/tests/live/red_check.py
"""
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import re

sys.path.insert(0, str(Path(__file__).parent))
from drivers import HOST_OPS, UI_OPS, VIEW_OPS  # noqa: E402

here = Path(__file__).parent

# Static contract: layer 2 and the tests use only declared driver operations, and the tests
# never touch a driver (they go through the DSL).
declared = {"host": set(HOST_OPS), "ui": set(UI_OPS), "view": set(VIEW_OPS)}
contract = []
for f in here.glob("*.py"):
    if f.name in ("drivers.py", "red_check.py", "conftest.py"):
        continue
    for drv, op in re.findall(r"\bw\.(host|ui|view)\.(\w+)", f.read_text()):
        if f.name != "dsl.py":
            contract.append(f"{f.name}: reaches w.{drv}.{op} directly")
        elif op not in declared[drv]:
            contract.append(f"dsl.py: w.{drv}.{op} is not declared in drivers.py")
unused = [f"{d}.{o}" for d, ops in declared.items() for o in sorted(ops)
          if not re.search(rf"\bw\.{d}\.{o}\b", (here / "dsl.py").read_text())]
green_file = here / "green.txt"
green = set(green_file.read_text().split()) if green_file.exists() else set()
with tempfile.TemporaryDirectory() as tmp:
    xml = Path(tmp) / "r.xml"
    subprocess.run([sys.executable, "-m", "pytest", str(here), "-q", "-p", "no:cacheprovider",
                    f"--junitxml={xml}"], capture_output=True, text=True, cwd=here)
    cases = ET.parse(xml).getroot().iter("testcase")
    red, wrong, unexpected, n = 0, [], [], 0
    for c in cases:
        n += 1
        name = c.get("name")
        bad = c.find("failure") if c.find("failure") is not None else c.find("error")
        if bad is None:
            if name.split("_")[1] not in green:
                unexpected.append(name)
        elif "empty SUT" in (bad.get("message") or ""):
            red += 1
        else:
            wrong.append((name, (bad.get("message") or "")[:150]))
print(f"{n} tests: {red} red for the right reason, {len(wrong)} red for the wrong reason, "
      f"{len(unexpected)} unexpected passes")
for c in contract:
    print("  CONTRACT:", c)
for u in unused:
    print("  DECLARED BUT UNUSED:", u)
for name, msg in wrong:
    print("  WRONG REASON:", name, "-", msg)
for name in unexpected:
    print("  UNEXPECTED PASS:", name)
sys.exit(1 if wrong or unexpected or contract or n == 0 else 0)
