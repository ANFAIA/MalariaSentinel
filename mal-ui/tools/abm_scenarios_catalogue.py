#!/usr/bin/env python3
"""Writes mal-ui/scenarios/catalogue.json: the catalogue of the 29 ABM behaviour scenarios that the app bundles.

The scenarios are read, never run: the catalogue text comes from mal-core/.../scenarios/catalog.yaml, the variants,
seeded counts, days and expectations from each <id>.json (through the harness's own loader and variant expansion),
and the test checks from an AST scan of the three scenario test modules (the modules are never imported). Each
scenario gets the paper references its texts name, and the checks that exercise it. The status fields are written
as "not run": this tool does not run the engine.

Usage: python3 mal-ui/tools/abm_scenarios_catalogue.py [--out PATH] [--check]
       --out PATH  where to write (default mal-ui/scenarios/catalogue.json; relative paths resolve from the repo root)
       --check     write nothing; exit 1 when the file on disk differs from what would be generated
Needs: pyyaml (the catalogue text is YAML).
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, Iterable, Sequence

REPO = Path(__file__).resolve().parents[2]
ABM_TESTS = REPO / "mal-core" / "src" / "mal_core" / "abm" / "tests"
SCENARIOS_DIR = ABM_TESTS / "scenarios"
HARNESS = SCENARIOS_DIR / "harness.py"
CATALOG = SCENARIOS_DIR / "catalog.yaml"
OUT = REPO / "mal-ui" / "scenarios" / "catalogue.json"
TEST_FILES = [ABM_TESTS / name for name in ("test_scenarios.py", "test_bite_scenarios.py", "test_pool_scenarios.py")]
SOURCE = "mal-core/src/mal_core/abm/tests/scenarios/catalog.yaml"
VERSION = 3

# E08, E10, E12, E17 and E23 are retired (their ids are not reused); E01 is replaced by E01A and E01B (two gates, two
# pinned seeds); E-DF sorts between E28 and E40.
SCENARIO_IDS: list[str] = (
    ["E00", "E01A", "E01B"]
    + [f"E{i:02d}" for i in range(2, 23) if i not in (8, 10, 12, 17)]
    + [f"E{i:02d}" for i in range(24, 29)]
    + ["E-DF"]
    + [f"E{i:02d}" for i in range(40, 43)]
)

# Harness constants a parametrize decorator may name (``h.ALL_IDS`` and the like).
PARAM_CONSTANTS = ("ALL_IDS", "POOL_IDS", "BITE_IDS", "SWARM_IDS")

TEXT_FIELDS = ("title", "purpose", "setup", "implies", "expected", "closes", "executable_today", "today")
# A scenario whose behaviour the chain does not have yet: listed and greyed in the app, never run (default: implemented).
IMPLEMENTED_DEFAULT = True
REF_TEXT_FIELDS = ("purpose", "setup", "implies", "expected", "today")

# "Muriu et al. 2013", "Stone and Smith et al., 2011", "Bimbile Somda et al. 2018", "Muriu 2013".
REF_PATTERN = re.compile(
    r"\b([A-Z][A-Za-z'\-]+(?: [A-Z][a-z]+)?(?: and [A-Z][A-Za-z'\-]+)?)"
    r"(\s+et\s+al\.?,?\s+|\s+)(\d{4})\b"
)
MONTHS = frozenset({"January", "February", "March", "April", "May", "June", "July", "August",
                    "September", "October", "November", "December"})


def load_mismatch(path: Path = SCENARIOS_DIR / "mismatch.py") -> ModuleType:
    """The engine-free mismatch module, imported by path (it validates the declared targets)."""
    spec = importlib.util.spec_from_file_location("abm_scenarios_mismatch", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot import mismatch from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["abm_scenarios_mismatch"] = module
    spec.loader.exec_module(module)
    return module


def build_targets(scenario_id: str, raw_spec: dict[str, Any], mismatch: ModuleType) -> list[dict[str, Any]]:
    """The declared targets of a scenario, as the app shows them. A target with no unit, no source or no
    stated_as is rejected (ValueError naming the scenario)."""
    out = []
    for target in raw_spec.get("targets", []):
        try:
            mismatch.validate_target(target)
        except ValueError as exc:
            raise ValueError(f"{scenario_id}: {exc}") from exc
        out.append({k: target[k] for k in ("id", "quantity", "unit", "expected", "source", "seeds")})
    return out


def _flat(text: Any) -> str:
    """Whitespace-normalised text on one line ("" for None)."""
    return " ".join(str(text or "").split())


def load_harness(path: Path = HARNESS) -> ModuleType:
    """The harness module, imported by path (it has only stdlib imports at top level)."""
    name = "abm_scenarios_harness"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot import the harness from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module          # dataclasses look the module up by name while it is executed
    spec.loader.exec_module(module)
    return module


def extract_refs(texts: Iterable[str]) -> list[str]:
    """The paper references named in the texts, deduplicated, in first-seen order, as "Surname et al. YYYY"
    (a "Surname YYYY" mention gives the same form; "Surname and Surname" keeps both names)."""
    refs: list[str] = []
    for text in texts:
        for match in REF_PATTERN.finditer(_flat(text)):
            authors, year = match.group(1), match.group(3)
            if authors in MONTHS:            # "March 1999" is a date, not a reference
                continue
            ref = f"{authors} et al. {year}"     # "Surname YYYY" is the same citation: one form, so it dedups
            if ref not in refs:
                refs.append(ref)
    return refs


def _expectation_name(exp: dict[str, Any]) -> str:
    kind = exp.get("kind")
    if not kind:
        return "pending"
    key = exp.get("metric") or exp.get("label") or exp.get("name") or "expectation"
    return f"{kind}:{key}"


def _metric_names(exp: dict[str, Any]) -> str:
    names = [exp["metric"]] if "metric" in exp else []
    names += list(exp.get("metrics", []))
    return ", ".join(str(n) for n in names) or "the scenario's observables"


def _ref_text(value: Any) -> str:
    return json.dumps(value, sort_keys=True) if isinstance(value, dict) else str(value)


def _expectation_body(exp: dict[str, Any]) -> str:
    """The clause that says what one expectation asserts; it starts with a lower-case word."""
    kind = exp.get("kind", "")
    metric = exp.get("metric", "")
    if kind == "report_only":
        return f"the metrics {_metric_names(exp)} are reported without a pass or fail threshold"
    if kind == "metric_target":
        goal = f"the target {_ref_text(exp['target_ref'])}" if "target_ref" in exp else f"the target {exp.get('target')}"
        return f"the {metric} matches {goal} within a tolerance of {exp.get('tol')}"
    if kind == "metric_bound":
        relations = {"gt": "greater than", "ge": "at least", "lt": "less than", "le": "at most", "bound": "bounded by"}
        for key, words in relations.items():
            if key in exp:
                return f"the {metric} is {words} {exp[key]}"
        return f"the {metric} is bounded"
    if kind == "excess_vs_control":
        return (f"the {metric} exceeds its value in control {exp.get('control')} by {exp.get('target')} "
                f"(standard error {exp.get('se')}, {exp.get('n_se')} standard errors)")
    if kind == "spearman_positive":
        return f"the rank correlation of {exp.get('y')} with {exp.get('x')} is positive"
    if kind == "emergence_at_pool":
        return f"adults emerge at the position of pool {exp.get('pool_id')} within {exp.get('tolerance_m')} m"
    if kind == "ratio_to_control":
        goal = _ref_text(exp["target_ref"]) if "target_ref" in exp else str(exp.get("target"))
        return f"the {metric} is {goal} times its value in control {exp.get('control')} within {exp.get('tol')}"
    if kind == "ratio_at_least_control":
        return f"the {metric} is at least {exp.get('target')} times its value in control {exp.get('control')}"
    return f"the {kind.replace('_', ' ')} check applies to {metric or 'the scenario'}"


def expectation_sentence(exp: dict[str, Any]) -> str:
    """One sentence stating what an expectation of the spec asserts."""
    if not exp.get("kind"):
        return "An expectation with no kind is recorded and not evaluated."
    body = _expectation_body(exp)
    variant = exp.get("variant")
    text = f"In variant {variant}, {body}" if variant else body[:1].upper() + body[1:]
    applies = exp.get("applies_when")
    if applies:
        text += f" (applies when {applies})"
    return text + "."


def _first_paragraph(node: ast.AST) -> str:
    doc = ast.get_docstring(node, clean=True)      # type: ignore[arg-type]
    return _flat(doc.split("\n\n")[0]) if doc else ""


def _is_parametrize(func: ast.expr) -> bool:
    return isinstance(func, ast.Attribute) and func.attr == "parametrize"


def _parametrized_ids(node: ast.FunctionDef, constants: dict[str, list[str]]) -> set[str]:
    """The scenario ids a function is parametrised over: a literal list, or a harness constant."""
    found: set[str] = set()
    for dec in node.decorator_list:
        if not (isinstance(dec, ast.Call) and _is_parametrize(dec.func)) or len(dec.args) < 2:
            continue
        values = dec.args[1]
        if isinstance(values, (ast.List, ast.Tuple, ast.Set)):
            found |= {e.value for e in values.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)}
        elif (isinstance(values, ast.Attribute) and isinstance(values.value, ast.Name)
              and values.value.id == "h" and values.attr in constants):
            found |= set(constants[values.attr])
    return found


def _body_strings(node: ast.FunctionDef) -> set[str]:
    return {
        n.value
        for stmt in node.body
        for n in ast.walk(stmt)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    }


def _token_pattern(scenario_id: str) -> re.Pattern[str]:
    """The id as a whole token of a lower-case function name: E-DF is written e_df there."""
    token = re.escape(scenario_id.lower().replace("-", "_"))
    return re.compile(rf"(?<![a-z0-9]){token}(?![a-z0-9])")


def _test_functions(test_files: Sequence[Path], constants: dict[str, list[str]]) -> list[dict[str, Any]]:
    """Every test_ function of the files, read by AST, in file order then definition order."""
    records: list[dict[str, Any]] = []
    for path in test_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                records.append({
                    "file": path.name,
                    "name": node.name,
                    "asserts": _first_paragraph(node),
                    "param_ids": _parametrized_ids(node, constants),
                    "strings": _body_strings(node),
                })
    return records


def _test_checks(scenario_id: str, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pattern = _token_pattern(scenario_id)
    checks: list[dict[str, Any]] = []
    for rec in records:
        by_param = scenario_id in rec["param_ids"]
        by_name = bool(pattern.search(rec["name"].lower()))
        by_string = scenario_id in rec["strings"]
        if not (by_param or by_name or by_string):
            continue
        node_id = f"{rec['file']}::{rec['name']}" + (f"[{scenario_id}]" if by_param else "")
        checks.append({
            "source": "test",
            "name": rec["name"],
            "asserts": rec["asserts"],
            "file": rec["file"],
            "variant": None,
            "node_id": node_id,
        })
    return checks


def _expectation_checks(raw_spec: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "source": "expectation",
            "name": _expectation_name(exp),
            "asserts": expectation_sentence(exp),
            "file": None,
            "variant": exp.get("variant") or None,
        }
        for exp in raw_spec.get("expectations", [])
    ]


def _seeded(expanded: dict[str, Any]) -> dict[str, int]:
    return {
        "mosquitoes": len(expanded.get("agents", [])) + len(expanded.get("females", [])),
        "people": len(expanded.get("humans", [])),
        "aquatic": sum(int(lot.get("count", 0)) for lot in expanded.get("aquatic", [])),
    }


def _required_text(catalog_entry: dict[str, Any], scenario_id: str, field: str) -> str:
    text = _flat(catalog_entry.get(field))
    if not text:
        raise ValueError(f"{scenario_id}: catalog.yaml has no '{field}'")
    return text


def _implemented(catalog_entry: dict[str, Any], scenario_id: str) -> bool:
    value = catalog_entry.get("implemented", IMPLEMENTED_DEFAULT)
    if not isinstance(value, bool):
        raise ValueError(f"{scenario_id}: catalog.yaml 'implemented' must be true or false, not {value!r}")
    return value


def build_entry(
    scenario_id: str,
    catalog_entry: dict[str, Any],
    raw_spec: dict[str, Any],
    harness: ModuleType,
    test_records: list[dict[str, Any]],
) -> dict[str, Any]:
    variants = harness.expand_variants(raw_spec)
    first_label, first_spec = variants[0]
    labels = [label for label, _ in variants if label is not None]
    texts = [_flat(catalog_entry.get(f)) for f in REF_TEXT_FIELDS]
    checks = _expectation_checks(raw_spec) + _test_checks(scenario_id, test_records)
    return {
        "id": scenario_id,
        "title": _required_text(catalog_entry, scenario_id, "title"),
        "description": _required_text(catalog_entry, scenario_id, "purpose"),
        "setup": _required_text(catalog_entry, scenario_id, "setup"),
        "implies": _required_text(catalog_entry, scenario_id, "implies"),
        "expected": _required_text(catalog_entry, scenario_id, "expected"),
        "closes": _flat(catalog_entry.get("closes")),
        "executable_today": _flat(catalog_entry.get("executable_today")),
        "today": _flat(catalog_entry.get("today")),
        "implemented": _implemented(catalog_entry, scenario_id),
        "mode": raw_spec["mode"],
        "seed": raw_spec["seed"],
        "days": raw_spec["days"],
        "variant": first_label,
        "variants": labels,
        "seeded": _seeded(first_spec),
        "paper_refs": extract_refs(texts),
        "checks": checks,
        "targets": build_targets(scenario_id, raw_spec, load_mismatch()),
        "status": "not run",
        "reason": None,
        "has_recording": False,
    }


def build_catalogue(
    *,
    ids: Sequence[str] = SCENARIO_IDS,
    scenarios_dir: Path = SCENARIOS_DIR,
    catalog_path: Path = CATALOG,
    test_files: Sequence[Path] = TEST_FILES,
    harness: ModuleType | None = None,
) -> dict[str, Any]:
    """The catalogue dict, built without running the engine. The parameters let the tests use a synthetic tree."""
    import yaml

    harness = harness or load_harness()
    catalog = yaml.safe_load(catalog_path.read_text(encoding="utf-8")) or {}
    constants = {name: list(getattr(harness, name)) for name in PARAM_CONSTANTS}
    test_records = _test_functions(test_files, constants)
    scenarios = []
    for scenario_id in ids:
        if scenario_id not in catalog:
            raise ValueError(f"{scenario_id}: no entry in {catalog_path.name}")
        raw_spec = harness.load_spec(scenario_id, scenarios_dir)
        scenarios.append(build_entry(scenario_id, catalog[scenario_id], raw_spec, harness, test_records))
    return {"version": VERSION, "source": SOURCE, "scenarios": scenarios}


def render(catalogue: dict[str, Any]) -> str:
    return json.dumps(catalogue, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the ABM scenario catalogue the app bundles (no engine run).")
    parser.add_argument("--out", type=Path, default=OUT, help="output file (default: mal-ui/scenarios/catalogue.json)")
    parser.add_argument("--check", action="store_true", help="exit 1 when the file on disk is out of date")
    args = parser.parse_args(argv)
    out = args.out if args.out.is_absolute() else REPO / args.out
    text = render(build_catalogue())
    if args.check:
        current = out.read_bytes().decode("utf-8") if out.exists() else None
        if current != text:
            print(f"{out} is out of date: run python mal-ui/tools/abm_scenarios_catalogue.py", file=sys.stderr)
            return 1
        print(f"{out} is up to date")
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(text.encode("utf-8"))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
