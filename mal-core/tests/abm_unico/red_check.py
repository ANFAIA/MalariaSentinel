"""Red harness check for plan abm-handle-unico: every scenario must fail, for the right reason.

Right reason:
  - NotImplementedError from the empty access (behaviour missing), or
  - AssertionError of S13a/S13b (the second path still exists: they search the repository, no engine).
Anything else (import error, TypeError, fixture error, a test that passes) is the wrong reason.

Run from mal-core:  uv run python tests/abm_unico/red_check.py
Exit code 0 only when all tests fail for the right reason.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
STRUCTURAL = ("test_S13a", "test_S13b")


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "junit.xml"
        subprocess.run([sys.executable, "-m", "pytest", str(HERE), "-q", "-p", "no:cacheprovider",
                        f"--junitxml={report}"], check=False, capture_output=True, text=True)
        cases = ET.parse(report).getroot().iter("testcase")
        right, wrong, passed = [], [], []
        for c in cases:
            name = c.get("name")
            fail = c.find("failure")
            err = c.find("error")
            bad = fail if fail is not None else err
            if bad is None:
                passed.append(name)
                continue
            text = (bad.get("message") or "") + (bad.text or "")
            if "NotImplementedError" in text or (name.startswith(STRUCTURAL) and fail is not None and "still present" in text):
                right.append(name)
            else:
                wrong.append((name, (bad.get("message") or "")[:160]))
    print(f"red for the right reason: {len(right)}")
    if passed:
        print(f"PASSED (must be red): {passed}")
    for n, m in wrong:
        print(f"WRONG REASON: {n}: {m}")
    return 0 if not passed and not wrong and right else 1


if __name__ == "__main__":
    raise SystemExit(main())
