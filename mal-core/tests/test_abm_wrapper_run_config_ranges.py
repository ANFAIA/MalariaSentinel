"""The options the wrapper checks before the engine exists must match the engine's table.

``mal_core.abm.wrapper`` repeats two values of ``run_config.cpp`` (the option table of the engine):
the range of ``days`` (``DAYS_RANGE``) and the modes of ``seeding_mode`` (``SEEDING_MODES``). This test
parses the C++ source and fails when the two sides diverge, so a change in one side cannot pass silently.
"""
from __future__ import annotations

import re
from pathlib import Path

from mal_core.abm import wrapper

RUN_CONFIG = Path(__file__).resolve().parents[1] / "src" / "mal_core" / "abm" / "src" / "run_config.cpp"


def _source() -> str:
    return RUN_CONFIG.read_text(encoding="utf-8")


def _days_range_from_engine() -> tuple[int, int]:
    # opt_int("days", &Config::days, Req::No, N, <lo>, <hi>, <default>, ...)
    match = re.search(
        r'opt_int\(\s*"days"\s*,\s*&Config::days\s*,\s*[^,]+,\s*[^,]+,\s*(-?\d+)\s*,\s*(\d+)\s*,',
        _source(),
    )
    assert match, f"the 'days' entry was not found in {RUN_CONFIG}"
    return int(match.group(1)), int(match.group(2))


def _seeding_modes_from_engine() -> tuple[str, ...]:
    # opt_enum("seeding_mode", &Config::seeding_mode, W,\n {"a", "b", ...}, "default", ...)
    match = re.search(
        r'opt_enum\(\s*"seeding_mode"\s*,\s*&Config::seeding_mode\s*,\s*[^,]+,\s*\{([^}]*)\}',
        _source(),
    )
    assert match, f"the 'seeding_mode' entry was not found in {RUN_CONFIG}"
    return tuple(re.findall(r'"([^"]+)"', match.group(1)))


def test_days_range_matches_the_engine_table():
    assert wrapper.DAYS_RANGE == _days_range_from_engine()


def test_seeding_modes_match_the_engine_enum():
    assert wrapper.SEEDING_MODES == _seeding_modes_from_engine()


def test_check_live_options_uses_the_engine_days_bounds():
    lo, hi = _days_range_from_engine()
    wrapper.check_live_options(lo, None, 1, None)
    wrapper.check_live_options(hi, None, 1, None)
