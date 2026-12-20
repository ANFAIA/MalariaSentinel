"""Record the acceptance scenarios and regenerate their catalogue (the versioned ``mal-ui/scenarios`` folder).

Usage::

    record_scenarios.py [-k EXPR | --ids L56,DA1] [--out DIR] [--no-run] [--include-meta]
    record_scenarios.py --merge DIR [DIR ...] [--out DIR]

Runs pytest with the recorder plugin (``scenario_recorder.py``) on ``mal-ui/tests/live`` for the selected ids, then
regenerates ``<out>/catalogue.json`` from the test files, ``<out>/report.json`` and ``<out>/recordings/``.
``--no-run`` only regenerates the catalogue; when ``report.json`` is missing it is first seeded from ``green.txt``.
``--merge`` folds the report and the recordings of other output folders (the partial runs of parallel containers, each
with its own ``--out``) into ``--out`` and regenerates the catalogue; the later folders win.
The viewer's own ``V<n>`` scenarios are left out of the catalogue unless ``--include-meta`` is given.
Live scenarios ``[UI]`` and ``[host]`` need the container (see ``mal-ui/docker/run-scenarios.sh``).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
MAL_UI = TOOLS.parent
LIVE = MAL_UI / "tests" / "live"  # the plugin lives here
TESTS = LIVE  # the tests that are selected and run
DEFAULT_OUT = MAL_UI / "scenarios"
GREEN = LIVE / "green.txt"

sys.path.insert(0, str(TOOLS))
from scenario_catalogue import build_catalogue  # noqa: E402

ID_RE = re.compile(r"^(?:L|DA)\d+$")


def ids_to_expression(ids: str) -> str:
    """``"L56,DA1"`` -> ``"test_L56_ or test_DA1_"`` (a -k expression that matches the test names exactly)."""
    parts = [p.strip() for p in ids.split(",") if p.strip()]
    if not parts:
        raise ValueError("--ids needs at least one scenario id")
    bad = [p for p in parts if not ID_RE.match(p)]
    if bad:
        raise ValueError(f"not a scenario id: {', '.join(bad)} (expected L<n> or DA<n>)")
    return " or ".join(f"test_{p}_" for p in parts)


def seed_report(green: Path, out: Path) -> None:
    """A report with the L ids of green.txt as passed (no duration). Other ids are absent."""
    ids = sorted((i for i in green.read_text(encoding="utf-8").split() if re.match(r"^L\d+$", i)),
                 key=lambda i: int(i[1:]))
    payload = {
        "generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "results": {i: {"status": "passed", "reason": None} for i in ids},
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                                     encoding="utf-8")


def merge_outputs(sources: list[Path], out: Path) -> int:
    """Folds the ``report.json`` results and the ``recordings/`` of each source folder into ``out``; returns the count of recordings."""
    out.mkdir(parents=True, exist_ok=True)
    report_path = out / "report.json"
    merged: dict = {}
    if report_path.is_file():
        merged = json.loads(report_path.read_text(encoding="utf-8")).get("results", {})
    copied = 0
    for src in sources:
        src_report = src / "report.json"
        if src_report.is_file():
            merged.update(json.loads(src_report.read_text(encoding="utf-8")).get("results", {}))
        for rec in sorted((src / "recordings").glob("*.json")):
            (out / "recordings").mkdir(exist_ok=True)
            shutil.copyfile(rec, out / "recordings" / rec.name)
            copied += 1
    payload = {"generated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
               "results": dict(sorted(merged.items()))}
    report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return copied


def run_pytest(expr: str | None, out: Path) -> int:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(p for p in (str(LIVE), env.get("PYTHONPATH")) if p)
    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", f"--confcutdir={LIVE}",
           "-p", "scenario_recorder", f"--scenarios-out={out}"]
    if expr:
        cmd += ["-k", expr]
    cmd.append(str(TESTS))
    # like run-scenarios.sh: the process runs in its own working directory, the tests are passed by absolute path
    workdir = tempfile.mkdtemp(prefix="scenarios-wd-")
    try:
        return subprocess.run(cmd, cwd=workdir, env=env, check=False).returncode
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def write_catalogue(out: Path, include_meta: bool = False) -> int:
    catalogue = build_catalogue([TESTS], green=GREEN, report=out / "report.json", recordings=out / "recordings",
                                include_meta=include_meta)
    out.mkdir(parents=True, exist_ok=True)
    (out / "catalogue.json").write_text(
        json.dumps(catalogue, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {len(catalogue)} entries to {out / 'catalogue.json'}", file=sys.stderr)
    return len(catalogue)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("-k", dest="expr", metavar="EXPR", help="pytest -k expression selecting the tests")
    group.add_argument("--ids", metavar="L56,DA1", help="comma-separated scenario ids")
    parser.add_argument("--merge", nargs="+", type=Path, metavar="DIR",
                        help="fold the report and recordings of these output folders into --out (no tests run)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output folder (default: mal-ui/scenarios)")
    parser.add_argument("--no-run", action="store_true", help="only regenerate the catalogue")
    parser.add_argument("--include-meta", action="store_true",
                        help="also catalogue the viewer's own V<n> scenarios (left out by default)")
    args = parser.parse_args(argv)

    out = args.out.resolve()
    if args.merge:
        if args.expr or args.ids or args.no_run:
            parser.error("--merge does not run tests: it takes no -k, --ids or --no-run")
        copied = merge_outputs([m.resolve() for m in args.merge], out)
        print(f"merged {copied} recordings into {out}", file=sys.stderr)
        write_catalogue(out, include_meta=args.include_meta)
        return 0
    if args.no_run:
        if args.expr or args.ids:
            parser.error("-k and --ids select tests to run; they do not apply with --no-run")
        if not (out / "report.json").is_file():
            seed_report(GREEN, out)
        write_catalogue(out, include_meta=args.include_meta)
        return 0

    try:
        expr = args.expr or (ids_to_expression(args.ids) if args.ids else None)
    except ValueError as exc:
        parser.error(str(exc))
    rc = run_pytest(expr, out)
    write_catalogue(out, include_meta=args.include_meta)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
