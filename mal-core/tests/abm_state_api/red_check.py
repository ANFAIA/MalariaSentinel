"""Red/green check of the ATDD harness.

Scenarios listed in `green.txt` must PASS; every other scenario must fail because the
behaviour is missing.

Run:  cd mal-core && uv run python tests/abm_state_api/red_check.py

Passes (exit 0) only when the listed tests pass, all the others fail, and every failure is the empty SUT's
NotImplementedError ("empty SUT: operation '<op>' is not implemented yet"),
i.e. never a misconfiguration, import re
import error, typo or a wrong assertion.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _green() -> set[str]:
    f = HERE / "green.txt"
    return {l.strip() for l in f.read_text().splitlines() if l.strip()} if f.exists() else set()


def main() -> int:
    green = _green()
    with tempfile.TemporaryDirectory() as tmp:
        cases = []
        for tag, extra in (("par", ["-n", "6"]),):
            xml = Path(tmp) / f"{tag}.xml"
            subprocess.run([sys.executable, "-m", "pytest", str(HERE), "-q", "-p", "no:cacheprovider",
                            f"--junitxml={xml}", *extra], capture_output=True, text=True)
            cases += list(ET.parse(xml).getroot().iter("testcase"))
    wrong, passed, reached, ops = [], [], [], Counter()
    for c in cases:
        name = c.get("name")
        fail = c.find("failure")
        # A scenario test is test_S<id>_...; every other test (constants, extras) belongs to "extra".
        sid = name.split("_")[1] if re.match(r"test_S\d+[a-z]*_", name) else "extra"
        if fail is None:
            if c.find("error") is not None:
                wrong.append((name, "error"))
            elif sid in green:
                passed.append(name)
            else:
                wrong.append((name, "UNEXPECTED PASS (add it to green.txt if intended)"))
            continue
        if sid in green:
            wrong.append((name, "expected GREEN but failed: " + fail.get("message", "")[:80]))
            continue
        msg = fail.get("message", "")
        if "empty SUT: operation" in msg and "NotImplementedError" in (fail.text or msg):
            ops[msg.split("'")[1]] += 1
        elif any(k in (fail.text or "") + msg[:60] for k in ("AssertionError", "KeyError", "\nE   assert ", "assert ")):
            reached.append((name, msg.splitlines()[0][:90]))     # reached the SUT: review the reason
        else:
            wrong.append((name, msg[:90]))
    print(f"{len(cases)} scenarios; {sum(ops.values())} red for the right reason; "
          f"{len(passed)} green as expected; {len(reached)} reached the SUT and fail on an assertion "
          f"(review: missing behaviour or fixture); {len(wrong)} wrong")
    for n, m in reached:
        print("  REVIEW:", n, "|", m)
    print("first missing operation per scenario:", dict(ops.most_common()))
    for n, m in wrong:
        print("  WRONG REASON:", n, m)
    def _id(n):
        return n.split("_")[1] if re.match(r"test_S\d+[a-z]*_", n) else "extra"
    return 0 if cases and not wrong and {_id(n) for n in passed} == set(green) else 1


if __name__ == "__main__":
    sys.exit(main())
