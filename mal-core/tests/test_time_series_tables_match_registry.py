# SPDX-License-Identifier: MIT
"""The copies of the registry's time series stay in step with the registry.

The Data screen decides whether a download needs ``--years`` without loading the Python registry, so
``mal-ui/src-tauri/src/data_jobs.rs`` (``TIME_SERIES``) and ``mal-ui/frontend/src/data-backend.ts`` (``TIME_SERIES``)
hold a copy of it: ``(dataset, output, in the ABM profile)`` for every time-series loader. This test reads both copies
and the registry and fails when they differ, so a new or changed loader cannot leave the screen asking for the wrong
thing.
"""
from __future__ import annotations

import re
from pathlib import Path

from mal_core.download.registry import discover_downloaders

REPO = Path(__file__).resolve().parents[2]
RUST = REPO / "mal-ui" / "src-tauri" / "src" / "data_jobs.rs"
TS = REPO / "mal-ui" / "frontend" / "src" / "data-backend.ts"


def _registry() -> set[tuple[str, str, bool]]:
    rows: set[tuple[str, str, bool]] = set()
    for name, spec in discover_downloaders().items():
        if not spec.is_time_series:
            continue
        for output in spec.outputs:
            in_profile = spec.abm_default_outputs is None or output in spec.abm_default_outputs
            rows.add((name, output, in_profile))
    return rows


def _copy(path: Path, pattern: str, true: str) -> set[tuple[str, str, bool]]:
    """The rows of the ``TIME_SERIES`` constant of ``path``; ``pattern`` matches one row, ``true`` is its truthy word."""
    text = path.read_text()
    start = text.index("TIME_SERIES")
    block = text[start : text.index("];", start)]
    return {(m.group(1), m.group(2), m.group(3) == true) for m in re.finditer(pattern, block)}


def test_the_rust_copy_matches_the_registry():
    rows = _copy(RUST, r'\("(\w+)",\s*"(\w+)",\s*(true|false)\)', "true")
    assert rows == _registry()


def test_the_typescript_copy_matches_the_registry():
    rows = _copy(TS, r'\["(\w+)",\s*"(\w+)",\s*(true|false)\]', "true")
    assert rows == _registry()
