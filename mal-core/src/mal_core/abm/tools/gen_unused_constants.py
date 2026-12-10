#!/usr/bin/env python3
"""List the constants (dotted keys of config_dump) that no engine source reads.

A constant is "unused" when the last component of its key never appears in the
engine sources outside the files that only parse or dump the configuration.
The test is conservative: a name shared with unrelated code counts as used.

    python tools/gen_unused_constants.py build/src/config_dump > src/constants_unused.txt
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {"config.cc", "config.hpp", "config_json.cpp", "config_json.hpp", "config_dump.cpp", "pybind_module.cpp"}


def main(dump_bin: str) -> None:
    keys = json.loads(subprocess.run([dump_bin], capture_output=True, text=True, check=True).stdout)
    text = ""
    for d in ("src", "include"):
        for p in sorted((ROOT / d).rglob("*")):
            if p.suffix in (".cpp", ".cc", ".hpp", ".h") and p.name not in SKIP:
                text += p.read_text(errors="ignore") + "\n"
    words = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text))
    for k in sorted(keys):
        parts = k.split(".")
        tail = parts[-1]
        if tail.isdigit():
            tail = parts[-2]
        if tail not in words:
            print(k)


if __name__ == "__main__":
    main(sys.argv[1])
