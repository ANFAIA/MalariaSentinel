"""Static catalogue of acceptance scenarios, extracted from the live test files.

Reads ``test_*.py`` files with :mod:`ast` only: the test modules are never
imported or executed. Each scenario is a test function named ``test_<ID>_...``
where ``<ID>`` is ``L<n>``, ``DA<n>`` (or ``V<n>``, left out unless ``--include-meta``). Scenarios that are
parametrised become one entry; the number of cases is recorded in ``cases``.

Usage::

    python scenario_catalogue.py --tests mal-ui/tests/live \
        [--junit report.xml] [--green green.txt] [--include-meta] --out catalogue.json
"""

from __future__ import annotations

import argparse
import ast
import inspect
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ID_PATTERN = re.compile(r"^(L|DA|V)\d+$")
FUNC_ID_PATTERN = re.compile(r"^test_((?:L|DA|V)\d+)(?:_|$)")
TITLE_ID_PATTERN = re.compile(r"^\s*((?:L|DA|V)\d+)\s*:\s*(.*)$")
STEP_PATTERN = re.compile(r"^(Given|When|Then|And|But)\b\s*(.*)$")
LEVELS = ("ui", "host", "view")
REASON_MAX = 300


# --------------------------------------------------------------------------
# AST helpers
# --------------------------------------------------------------------------

def _mark_name(node: ast.expr) -> str | None:
    """Return ``X`` for a decorator spelled ``pytest.mark.X`` / ``mark.X`` (with or without a call)."""
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute):
        if node.value.attr == "mark":
            return node.attr
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "mark":
        return node.attr
    return None


def _level(func: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    for dec in func.decorator_list:
        name = _mark_name(dec)
        if name in LEVELS:
            return name
    return ""


def _case_count(func: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Number of parametrised cases, or 1 when not statically countable."""
    total = 1
    for dec in func.decorator_list:
        if not (isinstance(dec, ast.Call) and _mark_name(dec) == "parametrize"):
            continue
        values = dec.args[1] if len(dec.args) >= 2 else next(
            (kw.value for kw in dec.keywords if kw.arg == "argvalues"), None
        )
        if not isinstance(values, (ast.List, ast.Tuple)):
            return 1
        total *= len(values.elts)
    return total


# --------------------------------------------------------------------------
# Docstring parsing
# --------------------------------------------------------------------------

def _parse_docstring(doc: str | None) -> tuple[str, str, list[dict]]:
    """Return ``(title, text, steps)`` for a docstring."""
    if not doc:
        return "", "", []
    text = inspect.cleandoc(doc)
    lines = text.splitlines()
    first = lines[0].strip() if lines else ""
    match = TITLE_ID_PATTERN.match(first)
    if match:
        title = match.group(2).strip()
        if not title:
            title = next((ln.strip() for ln in lines[1:] if ln.strip() and not STEP_PATTERN.match(ln.strip())), "")
    else:
        title = first

    steps: list[dict] = []
    current_indent = -1
    for line in lines[1:]:
        stripped = line.strip()
        if not stripped:
            continue
        indent = len(line) - len(line.lstrip())
        step = STEP_PATTERN.match(stripped)
        if step:
            steps.append({"kind": step.group(1), "text": step.group(2).strip()})
            current_indent = indent
        elif steps and indent > current_indent:
            steps[-1]["text"] = f"{steps[-1]['text']} {stripped}".strip()
    return title, text, steps


def _describe(steps: list[dict]) -> str:
    """One sentence: the first When and the first Then; otherwise the first step."""
    when = next((s["text"] for s in steps if s["kind"] == "When"), None)
    then = next((s["text"] for s in steps if s["kind"] == "Then"), None)
    if when is not None and then is not None:
        return f"When {when}, then {then}"
    if steps:
        return steps[0]["text"]
    return ""


# --------------------------------------------------------------------------
# Scanning the tests
# --------------------------------------------------------------------------

def _entries_from_file(path: Path) -> list[dict]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    entries = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        match = FUNC_ID_PATTERN.match(node.name)
        if not match:
            continue
        scenario_id = match.group(1)
        title, text, steps = _parse_docstring(ast.get_docstring(node, clean=False))
        entries.append({
            "id": scenario_id,
            "title": title,
            "text": text,
            "steps": steps,
            "description": _describe(steps),
            "level": _level(node),
            "file": path.name,
            "status": "not run",
            "reason": None,
            "cases": _case_count(node),
        })
    return entries


def _merge(entries: list[dict]) -> dict[str, dict]:
    """One entry per id. The first definition (sorted files, source order) wins; cases add up."""
    merged: dict[str, dict] = {}
    for entry in entries:
        existing = merged.get(entry["id"])
        if existing is None:
            merged[entry["id"]] = entry
            continue
        existing["cases"] += entry["cases"]
        if not existing["level"]:
            existing["level"] = entry["level"]
        if not existing["steps"] and entry["steps"]:
            existing.update(
                title=entry["title"], text=entry["text"], steps=entry["steps"],
                description=entry["description"], file=entry["file"],
            )
    return merged


# --------------------------------------------------------------------------
# Status
# --------------------------------------------------------------------------

def _junit_matches(name: str, scenario_id: str) -> bool:
    base = name.split("[", 1)[0]
    return (
        f"_{scenario_id}_" in base
        or base.endswith(f"_{scenario_id}")
        or base.startswith(f"test_{scenario_id}_")
    )


def _statuses_from_junit(junit: Path, ids: list[str]) -> dict[str, tuple[str, str | None]]:
    root = ET.parse(junit).getroot()
    cases = list(root.iter("testcase"))
    result: dict[str, tuple[str, str | None]] = {}
    for scenario_id in ids:
        mine = [tc for tc in cases if _junit_matches(tc.get("name", ""), scenario_id)]
        if not mine:
            result[scenario_id] = ("not run", None)
            continue
        failure = None
        for tc in mine:
            bad = tc.find("failure") if tc.find("failure") is not None else tc.find("error")
            if bad is not None:
                message = bad.get("message") or (bad.text or "").strip() or "failed"
                failure = message[:REASON_MAX]
                break
        if failure is not None:
            result[scenario_id] = ("failed", failure)
        elif all(tc.find("skipped") is None for tc in mine):
            result[scenario_id] = ("passed", None)
        else:
            result[scenario_id] = ("not run", None)
    return result


def read_report(report: Path | None) -> dict[str, dict]:
    """The ``results`` of a ``report.json`` written by the recorder plugin; empty when absent."""
    if report is None or not report.is_file():
        return {}
    results = json.loads(report.read_text(encoding="utf-8")).get("results", {})
    return results if isinstance(results, dict) else {}


def _apply_status(entries: dict[str, dict], junit: Path | None, green: Path | None,
                  report: dict[str, dict] | None = None) -> None:
    if junit is not None:
        statuses = _statuses_from_junit(junit, list(entries))
    elif green is not None:
        passed = set(green.read_text(encoding="utf-8").split())
        statuses = {sid: (("passed" if sid in passed else "not run"), None) for sid in entries}
    else:
        statuses = {}
    for sid, entry in entries.items():
        entry["status"], entry["reason"] = statuses.get(sid, ("not run", None))
        if report and sid in report:  # the report wins; ids it does not hold keep the junit/green status
            entry["status"] = report[sid].get("status", "not run")
            entry["reason"] = report[sid].get("reason")


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------

def _sort_key(entry: dict) -> tuple:
    match = re.match(r"^(L|DA|V)(\d+)$", entry["id"])
    prefix, number = match.group(1), int(match.group(2))
    rank = {"L": 0, "DA": 1}.get(prefix, 2)
    return (rank, prefix if rank == 2 else "", number)


def is_meta(scenario_id: str) -> bool:
    """True for the viewer's own scenarios (``V<n>``, test_09_scenarios.py): they are not acceptance scenarios."""
    return scenario_id.startswith("V")


def build_catalogue(test_dirs: list[Path], junit: Path | None = None, green: Path | None = None,
                    report: Path | None = None, recordings: Path | None = None,
                    include_meta: bool = False) -> list[dict]:
    """Build the scenario catalogue from every ``test_*.py`` under ``test_dirs``.

    ``report`` is the ``report.json`` of the recorder plugin: its ids take their status and reason from it; the others
    fall back to ``junit`` or ``green``. ``has_recording`` tells whether ``<recordings>/<ID>.json`` exists.
    The ``V`` ids are left out unless ``include_meta`` is true.
    """
    entries: list[dict] = []
    for directory in test_dirs:
        for path in sorted(Path(directory).glob("test_*.py")):
            entries.extend(_entries_from_file(path))
    merged = _merge(entries)
    if not include_meta:
        merged = {sid: e for sid, e in merged.items() if not is_meta(sid)}
    _apply_status(merged, junit, green, read_report(report))
    for sid, entry in merged.items():
        entry["has_recording"] = bool(recordings and (Path(recordings) / f"{sid}.json").is_file())
    return sorted(merged.values(), key=_sort_key)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract the acceptance-scenario catalogue from the test files.")
    parser.add_argument("--tests", action="append", required=True, type=Path,
                        help="directory with test_*.py files (repeatable)")
    parser.add_argument("--junit", type=Path, help="pytest junit xml report")
    parser.add_argument("--green", type=Path, help="whitespace-separated ids that passed")
    parser.add_argument("--report", type=Path, help="report.json written by the scenario recorder")
    parser.add_argument("--recordings", type=Path, help="directory with <ID>.json recordings")
    parser.add_argument("--include-meta", action="store_true",
                        help="also list the viewer's own V<n> scenarios (left out by default)")
    parser.add_argument("--out", type=Path, help="output json file (stdout when omitted)")
    args = parser.parse_args(argv)

    catalogue = build_catalogue(args.tests, junit=args.junit, green=args.green,
                                report=args.report, recordings=args.recordings,
                                include_meta=args.include_meta)
    payload = json.dumps(catalogue, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        args.out.write_text(payload, encoding="utf-8")
        print(f"wrote {len(catalogue)} entries to {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
