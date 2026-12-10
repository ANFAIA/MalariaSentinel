"""Red-harness check: every scenario must fail because the behaviour is missing.

Run:  cd mal-core && uv run python tests/abm_state_api/red_check.py

Passes (exit 0) only when ALL tests fail and every failure is the empty SUT's
NotImplementedError ("empty SUT: operation '<op>' is not implemented yet"),
i.e. never a misconfiguration, import error, typo or a wrong assertion.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        xml = Path(tmp) / "r.xml"
        subprocess.run([sys.executable, "-m", "pytest", str(HERE), "-q", "-p", "no:cacheprovider",
                        f"--junitxml={xml}"], capture_output=True, text=True)
        root = ET.parse(xml).getroot()
    cases = list(root.iter("testcase"))
    wrong, passed, ops = [], [], Counter()
    for c in cases:
        name = c.get("name")
        fail = c.find("failure")
        if fail is None:
            if c.find("error") is not None:
                wrong.append((name, "error"))
            else:
                passed.append(name)
            continue
        msg = fail.get("message", "")
        if "empty SUT: operation" in msg and "NotImplementedError" in (fail.text or msg):
            ops[msg.split("'")[1]] += 1
        else:
            wrong.append((name, msg[:90]))
    print(f"{len(cases)} scenarios; {sum(ops.values())} red for the right reason; "
          f"{len(passed)} passed; {len(wrong)} red for another reason")
    print("first missing operation per scenario:", dict(ops.most_common()))
    for n in passed:
        print("  UNEXPECTED PASS:", n)
    for n, m in wrong:
        print("  WRONG REASON:", n, m)
    return 0 if cases and not passed and not wrong else 1


if __name__ == "__main__":
    sys.exit(main())
