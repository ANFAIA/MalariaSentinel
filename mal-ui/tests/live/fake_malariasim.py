#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""A test double of `malariasim` for the data scenarios DA2-DA11 (plan mal-ui-datos, section 4).

The application runs it as `<workspace>/.venv/bin/malariasim download|ingest ...` with the workspace as its current
directory. It imitates the two commands the app runs; nothing else of the CLI.

* every call appends its argument list (a JSON array) to `calls.jsonl` in the workspace;
* the behaviour comes from the file `fake.mode` in the workspace (default `ok`):
  - `ok`: prints a line per step, with the epoch time of the printing (`[t=...]`), and succeeds;
  - `lines`: prints one line a second for ten seconds (DA5);
  - `hang`: prints one line, starts a child and a grandchild that sleep, and waits (DA6, DA8); the pids of the process
    and of the grandchild go to `job.pids`;
  - `credentials`: the download refuses for missing Earth Engine credentials and exits 1 (DA7). The real CLI skips such
    a dataset with a warning and exits 0: DA7 as written cannot tell the two apart (see the report of the change);
  - `ingest-fails`: the download succeeds, the ingest exits 3 with a message on stderr (DA9);
* `download` writes the minimal manifest `<output-dir>/<aoi>/manifest.json` and one product file of the region, so the
  data are "there" after the step (DA9 checks they stay after a failed ingest);
* `ingest` writes `<data-root>/<aoi>/ingest.json`.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path


def option(argv: list[str], flag: str, default: str | None = None) -> str | None:
    if flag in argv:
        i = argv.index(flag)
        if i + 1 < len(argv):
            return argv[i + 1]
    return default


def say(text: str) -> None:
    print(f"[t={time.time():.3f}] {text}", flush=True)


def mode_of(cwd: Path) -> str:
    f = cwd / "fake.mode"
    return f.read_text().strip() if f.exists() else "ok"


def download(argv: list[str], cwd: Path, mode: str) -> int:
    aoi = option(argv, "--aoi", "ghana")
    out_root = Path(option(argv, "--output-dir", str(cwd / "data")))
    say(f"download {aoi}: start")
    if mode == "credentials":
        print("Downloader 'lc_class_fractions_100m' requires Earth Engine credentials: they are missing", file=sys.stderr, flush=True)
        return 1
    if mode == "hang":
        say("download: running (hang)")
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
        (cwd / "job.pids").write_text(f"{os.getpid()}\n{child.pid}\n")
        time.sleep(600)
        return 0
    if mode == "lines":
        for i in range(1, 11):
            say(f"download: line {i}")
            time.sleep(1)
    aoi_dir = out_root / aoi
    aoi_dir.mkdir(parents=True, exist_ok=True)
    (aoi_dir / f"{aoi}_population.tif").write_text("fake product\n")
    (aoi_dir / "manifest.json").write_text(json.dumps({"aoi": aoi, "datasets": {"population": f"{aoi}_population.tif"}}, indent=2) + "\n")
    say(f"download {aoi}: done")
    return 0


def ingest(argv: list[str], cwd: Path, mode: str) -> int:
    aoi = option(argv, "--aoi", "ghana")
    root = Path(option(argv, "--data-root", str(cwd / "data")))
    say(f"ingest {aoi}: start")
    if mode == "ingest-fails":
        print("ingest: the environment file is missing", file=sys.stderr, flush=True)
        return 3
    aoi_dir = root / aoi
    aoi_dir.mkdir(parents=True, exist_ok=True)
    (aoi_dir / "ingest.json").write_text(json.dumps({"aoi": aoi, "what": option(argv, "--what", "all")}) + "\n")
    say(f"ingest {aoi}: done")
    return 0


def main(argv: list[str]) -> int:
    cwd = Path.cwd()
    with (cwd / "calls.jsonl").open("a") as f:
        f.write(json.dumps(argv) + "\n")
    mode = mode_of(cwd)
    if not argv:
        print("usage: malariasim download|ingest [options]", file=sys.stderr)
        return 2
    if argv[0] == "download":
        return download(argv, cwd, mode)
    if argv[0] == "ingest":
        return ingest(argv, cwd, mode)
    print(f"fake malariasim: unknown command {argv[0]!r}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
