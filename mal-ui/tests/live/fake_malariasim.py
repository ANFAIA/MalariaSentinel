#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""A test double of `malariasim` for the data acceptance tests DA2-DA11 (plan mal-ui-datos, section 4).

The application runs it as `<workspace>/.venv/bin/malariasim download|ingest ...` with the workspace as its current
directory. It imitates the two commands the app runs, and the contract of `download` that the app reads (plan AC,
docs/concepts/download): the exit codes 0 and 4 (3 is not used) and the last line `MALARIASIM_DOWNLOAD_SUMMARY <json>`. Nothing else
of the CLI. It is stdlib-only (the workspace's python is not the project's).

* every call appends its argument list (a JSON array) to `calls.jsonl` in the workspace;
* the behaviour comes from the file `fake.mode` in the workspace (default `ok`):
  - `ok`: prints a line per step, with the epoch time of the printing (`[t=...]`), and succeeds; the product of the
    region is written unless it is already there and registered in the manifest, which the summary reports as
    `present` (a resumed run, DA1);
  - `lines`: prints one line a second for ten seconds (DA5);
  - `hang`: prints one line, starts a child and a grandchild that sleep, and waits (DA6, DA8); the pids of the process
    and of the grandchild go to `job.pids`;
  - `credentials`: the download does not obtain the 100 m artefact for missing Earth Engine credentials: it fails, the
    summary names the artefact and the cause, and it exits 4 (DA7, DA17);
  - `ingest-fails`: the download succeeds, the ingest exits 1 with a message on stderr (DA9);
* `download` writes the minimal manifest `<output-dir>/<aoi>/manifest.json` (the entries the runner writes: a dataset
  with its files) and one product file of the region;
* `ingest` writes `<data-root>/<aoi>/ingest.json`.

The fake emulates presence by name and registration; the content checks of a file are covered by the unit tests of
mal-core (test_download_resume.py), not here.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

SUMMARY_MARKER = "MALARIASIM_DOWNLOAD_SUMMARY"
PRODUCT_KEY = "worldpop_population"  # the manifest key of the product the fake writes
PRODUCT_ITEM = "worldpop.population"  # its name in the summary (`dataset.output`)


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


def _manifest(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {"datasets": {}}


def _summary(items: dict, status: str, code: int) -> None:
    counts = {k: 0 for k in ("downloaded", "present", "failed", "not_requested")}
    for info in items.values():
        counts[info["status"]] += 1
    payload = {"status": status, "exit_code": code, "counts": counts, "items": items}
    print(f"{SUMMARY_MARKER} {json.dumps(payload, sort_keys=True)}", flush=True)


def download(argv: list[str], cwd: Path, mode: str) -> int:
    aoi = option(argv, "--aoi", "ghana")
    out_root = Path(option(argv, "--output-dir", str(cwd / "data")))
    aoi_dir = out_root / aoi
    say(f"download {aoi}: start")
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
    if mode == "credentials":
        # the real command fails the download for the artefact and names the missing credentials: exit 4
        message = "auth missing: credenciales de Earth Engine ausentes (earthengine authenticate)"
        print(f"download: lc_class_fractions_100m for {aoi}: {message}", file=sys.stderr, flush=True)
        _summary({"lc_class_fractions_100m": {"status": "failed", "reason": message}}, "failed", 4)
        return 4

    aoi_dir.mkdir(parents=True, exist_ok=True)
    product = aoi_dir / f"{aoi}_population.tif"
    manifest_path = aoi_dir / "manifest.json"
    manifest = _manifest(manifest_path)
    registered = manifest.get("datasets", {}).get(PRODUCT_KEY, {}).get("files", {}).get(PRODUCT_KEY) == product.name
    if registered and product.exists():
        say(f"download {aoi}: {PRODUCT_ITEM} is already here and valid: nothing to download")
        status = "present"
    else:
        product.write_text("fake product\n")
        manifest.setdefault("datasets", {})[PRODUCT_KEY] = {
            "type": "static", "format": "tif", "files": {PRODUCT_KEY: product.name},
        }
        manifest["expected_files"] = sorted({f for d in manifest["datasets"].values() for f in d["files"].values()})
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        say(f"download {aoi}: done")
        status = "downloaded"
    _summary({PRODUCT_ITEM: {"status": status}}, "complete", 0)
    return 0


def ingest(argv: list[str], cwd: Path, mode: str) -> int:
    aoi = option(argv, "--aoi", "ghana")
    root = Path(option(argv, "--data-root", str(cwd / "data")))
    say(f"ingest {aoi}: start")
    if mode == "ingest-fails":
        print("ingest: the environment file is missing", file=sys.stderr, flush=True)
        return 1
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
