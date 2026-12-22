#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Runs ONE ABM scenario (E00..E42) live and writes its recording and its result.

    python mal-ui/tools/run_scenario.py --id E05 --out DIR [--data-root DIR] [--src DIR]
                                        [--no-tests] [--catalogue PATH] [--keep]

DIR is created (an older result in it is removed first) and receives:

* ``<id>.recording.json``  written by RecordingListener, patched with ``"result": {status, reason}``;
* ``result.json``          version 1: status, reason, variants, checks and the failed checks.

The engine run goes through the harness (``run_scenario`` for the default route, ``run_pool_scenario``
for the others); its expectations become checks, and the pytest tests the catalogue ties to the id
become checks too (``--no-tests`` skips them). The synthetic AOI is generated once under the data root.

Exit codes: 0 whenever result.json was written (passed, failed or not run); 2 usage error;
3 unexpected crash (the last stderr line is the cause).
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
HARNESS_SRC = REPO / "mal-core" / "src"
COMMONLIB_SRC = REPO / "mal-commonlib" / "src"
TESTS_DIR = REPO / "mal-core" / "src" / "mal_core" / "abm" / "tests"
AOI_SCRIPT = REPO / "mal-execution" / "scripts" / "make_synthetic_aoi.py"
DEFAULT_CATALOGUE = REPO / "mal-ui" / "scenarios" / "catalogue.json"
AOI_SLUG = "accra-synth-10x10"
AOI_SCENARIO = "E00"
DEFAULT_DATA_ROOT = Path.home() / ".cache" / "malariasentinel-ui" / "synthetic"
RESULT_VERSION = 1
MESSAGE_LIMIT = 2000

# evaluate() statuses -> check statuses. "reported" is an informative metric, not a gate.
EXPECTATION_STATUS = {
    "pass": "passed", "fail": "failed", "reported": "skipped", "pending": "pending", "skipped": "skipped",
}
OBSERVED_KEYS = ("observed", "value", "excess", "ratio", "spearman", "n_emerged")
EXPECTED_KEYS = ("expected", "target")


class UsageError(Exception):
    """A bad command line (exit 2)."""


# -- environment --------------------------------------------------------------------------------------------

def _use_this_worktree() -> None:
    """Puts THIS checkout's mal-commonlib and mal-core first on the path, so the harness and its
    packages are the ones next to this tool (an installed copy of another checkout must not win)."""
    for src in (COMMONLIB_SRC, HARNESS_SRC):
        if str(src) not in sys.path:
            sys.path.insert(0, str(src))


def load_harness() -> Any:
    """The scenario harness of THIS worktree. Importing it does not import the engine."""
    _use_this_worktree()
    return importlib.import_module("mal_core.abm.tests.scenarios.harness")


def known_ids(h: Any) -> list[str]:
    return list(dict.fromkeys([*h.ALL_IDS, *h.POOL_IDS, *h.BITE_IDS, *h.MOBILITY_IDS, *h.SWARM_IDS]))


def engine_import_error() -> str | None:
    """None when ``mal_abm_state`` can be imported; else the ImportError message."""
    _use_this_worktree()
    try:
        state_module = importlib.import_module("mal_core.abm.state_module")
        state_module.import_state_module()
    except ImportError as exc:
        return str(exc) or type(exc).__name__
    return None


def load_listener_class() -> Any:
    return importlib.import_module("mal_core.abm.tests.scenarios.recording").RecordingListener


def resolve_src(arg: str | None) -> Path | None:
    """--src, else ``$MAL_SYNTHETIC_SRC``, else ``$MAL_UI_DATA_SRC/accra-coastal-test``, else None (the generator's own default)."""
    if arg:
        return Path(arg).expanduser().resolve()
    synthetic = os.environ.get("MAL_SYNTHETIC_SRC")
    if synthetic:
        return Path(synthetic).expanduser().resolve()
    env = os.environ.get("MAL_UI_DATA_SRC")
    if env:
        return (Path(env).expanduser() / "accra-coastal-test").resolve()
    return None


def ensure_aoi(data_root: Path, src: Path | None) -> str | None:
    """Generates the synthetic AOI when its manifest is missing. None when it is there afterwards;
    otherwise the reason it could not be generated."""
    aoi = data_root / AOI_SLUG
    if (aoi / "manifest.json").exists():
        return None
    cmd = [sys.executable, str(AOI_SCRIPT), "--out", str(aoi), "--scenario", AOI_SCENARIO]
    if src is not None:
        cmd += ["--src", str(src)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        return f"could not generate the synthetic AOI {AOI_SLUG}: {_tail((proc.stdout or '') + (proc.stderr or ''))}"
    return None


def _tail(text: str, lines: int = 5) -> str:
    kept = [line for line in text.strip().splitlines() if line.strip()][-lines:]
    return (" | ".join(kept) or "no output")[-MESSAGE_LIMIT:]


def _inside(path: Path, base: Path) -> bool:
    return path == base or base in path.parents


def _forbidden(path: Path) -> bool:
    """The repository data/ and runs/ folders are never written by this tool."""
    return any(_inside(path, REPO / name) for name in ("data", "runs"))


# -- checks -------------------------------------------------------------------------------------------------

def make_check(source: str, name: str, status: str, assertion: str, *, observed: Any = None,
               expected: Any = None, message: str | None = None, node_id: str | None = None) -> dict[str, Any]:
    return {
        "source": source, "name": name, "status": status, "assertion": assertion,
        "observed": observed, "expected": expected, "message": message, "node_id": node_id,
    }


def _pick(detail: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key in detail and detail[key] is not None:
            return detail[key]
    return None


def _describe(exp: dict[str, Any]) -> str:
    return ", ".join(f"{k}={v}" for k, v in exp.items() if not k.startswith("_") and k != "applies_when")


def _catalogue_asserts(cat_checks: list[dict[str, Any]], source: str, name: str) -> str | None:
    for check in cat_checks:
        if check.get("source") == source and check.get("name") == name and check.get("asserts"):
            return check["asserts"]
    return None


def expectation_name(exp: dict[str, Any]) -> str:
    base = exp.get("name") or ":".join(str(exp[k]) for k in ("kind", "metric", "pool_id") if k in exp) or "expectation"
    return f"{base} ({exp['variant']})" if "variant" in exp else base


def expectation_checks(evals: list[tuple[str | None, list[dict[str, Any]]]],
                       cat_checks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Checks of the expectations. ``evals`` holds one (variant label, evaluate() results) per variant run.
    An expectation that names no variant is checked once, under the first variant, so it is not listed
    once per variant."""
    checks = []
    for index, (_label, results) in enumerate(evals):
        for res in results:
            exp = res["expectation"]
            if index > 0 and "variant" not in exp:
                continue
            name = expectation_name(exp)
            status = EXPECTATION_STATUS.get(res.get("status"), "pending")
            detail = res.get("detail") if isinstance(res.get("detail"), dict) else {}
            expected = _pick(detail, EXPECTED_KEYS)
            if expected is not None and "tol" in detail:
                expected = {"value": expected, "tol": detail["tol"]}
            message = detail.get("reason")
            if res.get("status") == "reported":
                message = message or "report only (not a gate)"
            checks.append(make_check(
                "expectation", name, status,
                _catalogue_asserts(cat_checks, "expectation", name) or _describe(exp),
                observed=_pick(detail, OBSERVED_KEYS), expected=expected, message=message))
    return checks


def _match_catalogue(cat_tests: list[dict[str, Any]], name: str, classname: str) -> dict[str, Any] | None:
    for check in cat_tests:
        file_part, _, rest = check["node_id"].partition("::")
        leaf = rest.split("::")[-1]
        module = (file_part[:-3] if file_part.endswith(".py") else file_part).replace("/", ".")
        # pytest names the class after the module's path from its rootdir: "test_scenarios" or "mal_core.abm.tests.test_scenarios"
        if leaf == name and (classname == module or classname.startswith(module + ".")
                             or classname.endswith("." + module)):
            return check
    return None


def junit_checks(xml_path: Path, cat_tests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One check per junit testcase. A catalogue test that pytest reported nothing for is a failure."""
    root = ET.parse(xml_path).getroot()
    checks: list[dict[str, Any]] = []
    seen: set[str] = set()
    for case in root.iter("testcase"):
        name = case.get("name", "")
        classname = case.get("classname", "")
        cat = _match_catalogue(cat_tests, name, classname)
        node_id = cat["node_id"] if cat else f"{classname}::{name}"
        seen.add(node_id)
        failure = case.find("failure")
        if failure is None:
            failure = case.find("error")
        skipped = case.find("skipped")
        if failure is not None:
            status = "failed"
            message = (failure.get("message") or failure.text or "").strip()[:MESSAGE_LIMIT] or None
        elif skipped is not None:
            status = "skipped"
            message = (skipped.get("message") or "").strip()[:MESSAGE_LIMIT] or None
        else:
            status, message = "passed", None
        checks.append(make_check(
            "test", cat["name"] if cat else name, status,
            (cat or {}).get("asserts") or name, message=message, node_id=node_id))
    for cat in cat_tests:
        if cat["node_id"] not in seen:
            checks.append(make_check(
                "test", cat.get("name") or cat["node_id"], "failed", cat.get("asserts") or cat["node_id"],
                message="pytest reported no result for this node id", node_id=cat["node_id"]))
    return checks


def run_tests(cat_tests: list[dict[str, Any]], data_root: Path, src: Path | None) -> list[dict[str, Any]]:
    """Runs the catalogue's test node ids in a subprocess and turns the junit report into checks."""
    node_ids = list(dict.fromkeys(c["node_id"] for c in cat_tests))
    if not node_ids:
        return []
    env = dict(os.environ)
    env["MAL_UI_DATA_ROOT"] = str(data_root)
    if src is not None:
        env["MAL_SYNTHETIC_SRC"] = str(src)
    tmp = Path(tempfile.mkdtemp(prefix="run_scenario_junit_"))
    try:
        junit = tmp / "junit.xml"
        cmd = [sys.executable, "-m", "pytest", *node_ids, "-p", "no:cacheprovider", "-q", f"--junitxml={junit}"]
        proc = subprocess.run(cmd, cwd=TESTS_DIR, env=env, capture_output=True, text=True)
        if not junit.exists():
            return [make_check("test", "pytest", "failed", "the tests of the scenario run",
                               message=_tail((proc.stdout or "") + (proc.stderr or "")))]
        return junit_checks(junit, cat_tests)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# -- result -------------------------------------------------------------------------------------------------

def make_result(scenario_id: str, status: str, reason: str | None, labels: list[str | None],
                checks: list[dict[str, Any]], started: float,
                mismatches: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    result = {
        "id": scenario_id,
        "version": RESULT_VERSION,
        "status": status,
        "reason": reason or None,
        "variant": labels[0] if labels else None,
        "variants_run": labels,
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "duration_s": round(time.monotonic() - started, 3),
        "checks": checks,
        "failed": [c for c in checks if c["status"] == "failed"],
    }
    if mismatches is not None:       # additive key: the report of a scenario with targets (version stays 1)
        result["mismatches"] = mismatches
    return result


def write_result(out: Path, result: dict[str, Any]) -> None:
    (out / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str))


def patch_recording(path: Path, status: str, reason: str | None) -> None:
    data = json.loads(path.read_text())
    data["result"] = {"status": status, "reason": reason}
    path.write_text(json.dumps(data, ensure_ascii=False))


def load_catalogue(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text())
    entries = data["scenarios"] if isinstance(data, dict) else data
    return list(entries)


# -- run ----------------------------------------------------------------------------------------------------

def run_engine(h: Any, scenario_id: str, engine_dir: Path, data_root: Path, listener: Any
               ) -> tuple[list[str | None], list[tuple[str | None, list[dict[str, Any]]]], list[dict[str, Any]] | None]:
    """Runs the scenario once (the listener rides on its first engine run). Returns the variant labels run,
    per variant the evaluate() results of its expectations, and the mismatches (None for a scenario with no
    targets). A scenario with targets runs its declared seeds; the first seed's run is the recorded one."""
    if h.load_spec(scenario_id).get("targets"):
        returned, entries = h.run_targets(scenario_id, out_root=engine_dir, data_root=data_root,
                                          listener=listener, report_root=engine_dir)
        if scenario_id in h.ALL_IDS:
            first = returned[0][0]
            return [first.variant], [(first.variant, h.evaluate(first.spec, first.observed, variant=first.variant)["expectations"])], entries
        report = h.write_pool_reports(returned, out_root=engine_dir)
        return ([pv.variant for pv in returned],
                [(pv.variant, report[pv.variant or "base"]["expectations"]) for pv in returned], entries)
    if scenario_id in h.ALL_IDS:
        runs = h.run_scenario(scenario_id, out_root=engine_dir, data_root=data_root, listener=listener)
        labels = [r.variant for r in runs]
        evals = [(r.variant, h.evaluate(r.spec, r.observed, variant=r.variant)["expectations"]) for r in runs]
    else:
        pvs = h.run_pool_scenario(scenario_id, out_root=engine_dir, data_root=data_root, listener=listener)
        labels = [pv.variant for pv in pvs]
        report = h.write_pool_reports(pvs, out_root=engine_dir)
        evals = [(pv.variant, report[pv.variant or "base"]["expectations"]) for pv in pvs]
    return labels, evals, None


def _run(args: argparse.Namespace) -> int:
    started = time.monotonic()
    h = load_harness()
    scenario_id = args.id
    if scenario_id not in known_ids(h):
        raise UsageError(f"unknown scenario id {scenario_id!r} (known: {', '.join(known_ids(h))})")
    entry = next((e for e in load_catalogue(Path(args.catalogue)) if e.get("id") == scenario_id), None)
    if entry is not None and entry.get("implemented", True) is not True:
        # the app greys such a scenario and never offers its run; this refuses a run asked for another way
        raise UsageError(f"scenario {scenario_id} is not implemented, so it cannot run: {entry.get('today') or 'see catalog.yaml'}")

    out = Path(args.out).expanduser().resolve()
    data_root = Path(args.data_root or os.environ.get("MAL_UI_DATA_ROOT") or DEFAULT_DATA_ROOT).expanduser().resolve()
    if _forbidden(out):
        raise UsageError(f"--out must not be inside the repository data/ or runs/ folders: {out}")
    if _forbidden(data_root):
        raise UsageError(f"the data root must not be inside the repository data/ or runs/ folders: {data_root}")
    src = resolve_src(args.src)
    cat_checks = [c for e in load_catalogue(Path(args.catalogue)) if e.get("id") == scenario_id
                  for c in e.get("checks", [])]
    cat_tests = [c for c in cat_checks if c.get("source") == "test" and c.get("node_id")]

    if out.is_dir() and not out.is_symlink():
        shutil.rmtree(out)
    elif out.exists() or out.is_symlink():
        out.unlink()
    out.mkdir(parents=True)

    def finish(status: str, reason: str | None, labels: list[str | None], checks: list[dict[str, Any]],
               mismatches: list[dict[str, Any]] | None = None) -> int:
        result = make_result(scenario_id, status, reason, labels, checks, started, mismatches)
        write_result(out, result)
        print(f"finished {scenario_id}: {status}", flush=True)
        return 0

    print(f"running {scenario_id}", flush=True)
    recording = out / f"{scenario_id}.recording.json"
    engine_dir = out / "_engine"

    error = engine_import_error()
    if error is not None:
        return finish("not run", f"the engine module mal_abm_state is not importable: {error}", [], [])
    error = ensure_aoi(data_root, src)
    if error is not None:
        return finish("not run", error, [], [])

    first_spec = h.expand_variants(h.load_spec(scenario_id))[0][1]
    humans = scenario_id in h.ALL_IDS      # the harness defaults: run_scenario transmits, run_pool_scenario does not
    listener = load_listener_class()(
        scenario_id, recording, cell_m=h.CELL_M, days_total=int(first_spec["days"]), humans=humans)

    engine_dir.mkdir(parents=True)
    labels: list[str | None] = []
    evals: list[tuple[str | None, list[dict[str, Any]]]] = []
    mismatches: list[dict[str, Any]] | None = None
    engine_error: str | None = None
    try:
        labels, evals, mismatches = run_engine(h, scenario_id, engine_dir, data_root, listener)
    except ImportError as exc:
        if recording.exists():
            recording.unlink()
        return finish("not run", f"the engine module mal_abm_state is not importable: {exc}", [], [])
    except Exception as exc:  # the engine raised: the scenario failed, the tool does not
        engine_error = str(exc) or type(exc).__name__

    if not recording.exists():
        try:
            listener.on_end()
        except Exception:  # the recording is best effort; its absence is reported below
            pass

    checks: list[dict[str, Any]] = []
    if engine_error is not None:
        checks.append(make_check("test", "engine", "failed", "the engine runs the scenario to its end",
                                 message=engine_error))
    else:
        checks.extend(expectation_checks(evals, cat_checks))
    if not args.no_tests:
        checks.extend(run_tests(cat_tests, data_root, src))

    failed = [c for c in checks if c["status"] == "failed"]
    if mismatches is not None and engine_error is None:
        status = "reported"          # a scenario with targets reports a mismatch with the paper: never passed or failed
    else:
        status = "failed" if failed or engine_error is not None else "passed"
    parts = []
    if engine_error is not None:
        parts.append(engine_error)
    others = [c for c in failed if engine_error is None or c["name"] != "engine"]
    if others:
        parts.append(f"{len(others)} check(s) failed: " + ", ".join(c["name"] for c in others))
    if engine_error is None and not recording.exists():
        parts.append("no recording was written")
    listener_error = getattr(listener, "error", None)
    if listener_error:
        parts.append(f"recording: {listener_error}")
    reason = "; ".join(parts) or None

    if recording.exists():
        patch_recording(recording, status, reason)
    if not args.keep:
        shutil.rmtree(engine_dir, ignore_errors=True)
    return finish(status, reason, labels, checks, mismatches)


def parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Run one ABM scenario live and write its recording and result.")
    ap.add_argument("--id", required=True, help="scenario id, e.g. E05")
    ap.add_argument("--out", required=True, help="output directory (created; an older result is replaced)")
    ap.add_argument("--data-root", default=None,
                    help="data root (default: $MAL_UI_DATA_ROOT, else ~/.cache/malariasentinel-ui/synthetic)")
    ap.add_argument("--src", default=None,
                    help="accra-coastal-test source window (default: $MAL_UI_DATA_SRC/accra-coastal-test)")
    ap.add_argument("--no-tests", action="store_true", help="do not run the pytest tests of the scenario")
    ap.add_argument("--catalogue", default=str(DEFAULT_CATALOGUE), help="scenarios catalogue (JSON)")
    ap.add_argument("--keep", action="store_true", help="keep the engine output in OUT/_engine")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        args = parse_args(argv)
    except SystemExit as exc:          # argparse: usage error (2) or --help (0)
        return int(exc.code or 0)
    try:
        return _run(args)
    except UsageError as exc:
        print(f"run_scenario: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print("run_scenario: unexpected crash", file=sys.stderr)
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
