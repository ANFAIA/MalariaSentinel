"""The value rules of the options of ``malariasim abm``: the one place where an option value is refused.

Every refusal of a value (the batch run, ``--print-engine-config`` and therefore the live app) comes from
``check_option_values``. It raises ``OptionError`` naming the option with the label the user sees (the aria-label of
the launch form), so the three routes give the same error. The launch form (``mal-ui/frontend/src/options.ts``) mirrors
these rules; ``malariasim abm --print-option-rules`` prints them as JSON, and the tests of both sides compare the
JSON with what they declare, so the form and the command cannot diverge without a failing test.

The ranges are the engine's (``mal-core/src/mal_abm_fast/run_config.cpp``, the option table) where the engine checks
them, and the form's where the form is stricter (``year``). A value the engine would take silently and that makes no
sense (a probability above 1, a negative count of cases) is refused here: see ``mal-core/src/mal_core/abm/README.md``.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Mapping

SEEDING_MODES = ("random-viable", "uniform", "explicit", "host-weighted")
HUMAN_SEEDING_MODES = ("random-viable", "explicit", "uniform-legacy", "none")
DAYS_RANGE = (1, 731)

_INT32_MAX = 2147483647
_COUNT_MAX = 1e9
_POPULATION_MAX = 9e18
_TINY = 1e-12  # the engine's lower bound of a radius: "greater than zero"


class OptionError(ValueError):
    """An invalid or unavailable option of the run; ``option`` is its human name (``days``, ``region``, ...)."""

    def __init__(self, option: str, message: str) -> None:
        super().__init__(message)
        self.option = option


@dataclass(frozen=True)
class Rule:
    """One option of the form. ``key`` is the keyword of ``run_abm_from_manifest``, ``label`` the name the user sees."""

    key: str
    label: str
    kind: str  # "int" | "float" | "enum" | "bbox" | "points" | "foci"
    lo: float | None = None
    hi: float | None = None
    choices: tuple[str, ...] = ()


RULES: tuple[Rule, ...] = (
    Rule("year", "year", "int", 1900, 2100),
    Rule("month", "month", "int", 1, 12),
    Rule("seed", "seed", "int", 0, _INT32_MAX),
    Rule("days", "days", "int", DAYS_RANGE[0], DAYS_RANGE[1]),
    Rule("n_rollouts", "rollouts", "int", 1),
    Rule("threads", "threads", "int", 0, 4096),
    Rule("population_limit", "population limit", "int", 0, _POPULATION_MAX),
    Rule("snapshot_every", "snapshot every", "int", 0, _COUNT_MAX),
    Rule("gif_every", "gif every", "int", 1, 100000),
    Rule("gif_fps", "gif fps", "int", 1, 120),
    Rule("gif_max_width", "gif max width", "int", 1, 8192),
    Rule("bbox", "bbox", "bbox"),
    Rule("seeding_mode", "seeding mode", "enum", choices=SEEDING_MODES),
    Rule("seed_adults_per_patch", "seed adults per patch", "int", 0, _COUNT_MAX),
    Rule("seed_immatures_per_patch", "seed immatures per patch", "int", 0, _COUNT_MAX),
    Rule("host_seeding_radius_km", "host seeding radius km", "float", _TINY),
    Rule("n_detections", "n detections", "int", 0, _COUNT_MAX),
    Rule("n_adults_per_detection", "n adults per detection", "int", 0, _COUNT_MAX),
    Rule("n_larvae_per_detection", "n larvae per detection", "int", 0, _COUNT_MAX),
    Rule("detection_points", "detection points", "points"),
    Rule("detection_radius_km", "detection radius km", "float", _TINY),
    Rule("transmission_snapshot_every", "transmission snapshot every", "int", 0),
    Rule("human_seeding_mode", "human seeding mode", "enum", choices=HUMAN_SEEDING_MODES),
    Rule("human_outbreak_day", "human outbreak day", "int", 0),
    Rule("human_outbreak_foci", "human outbreak foci", "int", 0),
    Rule("human_outbreak_cases", "human outbreak cases", "float", 0),
    Rule("human_min_cell_pop", "human min cell pop", "float", 0),
    Rule("human_foci_coords", "human foci coords", "foci"),
    Rule("human_cluster_radius_km", "human cluster radius km", "float", 0),
    Rule("human_outbreak_min_density", "human outbreak min density", "float", 0),
    Rule("human_cluster_max_core_pop", "human cluster max core pop", "float", 0),
    Rule("initial_human_prevalence", "initial human prevalence", "float", 0, 1),
    Rule("initial_vector_infected_frac", "initial vector infected frac", "float", 0, 1),
    Rule("beta_hv", "beta hv", "float", 0, 1),
    Rule("beta_vh", "beta vh", "float", 0, 1),
    Rule("human_incubation_days", "human incubation days", "int", 1, 1e6),
    Rule("human_infectious_days", "human infectious days", "int", 1, 1e6),
    Rule("immunity_duration_days", "immunity duration days", "int", 1, 1e6),
)
_BY_KEY = {rule.key: rule for rule in RULES}

_FOCUS_RE = re.compile(r"\s*(\d+)\s*,\s*(\d+)\s*(?::\s*(\d+(?:\.\d*)?|\.\d+)\s*)?")
# a number written in a text option: the same expression in the form (options.ts), so both accept the same texts
_NUMBER_RE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def _bound(x: float) -> str:
    """A bound as the form writes it: ``1000000000``, ``0.5``, ``1e-12``."""
    return str(int(x)) if float(x).is_integer() else repr(float(x))


def phrase(rule: Rule) -> str:
    """What the value must be, in words (the same text in the form and in the command)."""
    if rule.kind in ("int", "float"):
        base = "a whole number" if rule.kind == "int" else "a number"
        if rule.lo is not None and rule.hi is not None:
            return f"{base} from {_bound(rule.lo)} to {_bound(rule.hi)}"
        if rule.lo is not None:
            return f"{base} at least {_bound(rule.lo)}"
        return f"{base} at most {_bound(rule.hi)}"
    if rule.kind == "enum":
        return "one of " + ", ".join(rule.choices)
    if rule.kind == "bbox":
        return "four numbers W,S,E,N with W < E and S < N"
    if rule.kind == "points":
        return "pairs lat,lon separated by ';' (latitude -90 to 90, longitude -180 to 180)"
    return "cells row,col or row,col:cases separated by ';' (e.g. 10,12:50;20,30)"


def _refuse(rule: Rule) -> OptionError:
    return OptionError(rule.label, f"{rule.label} must be {phrase(rule)}")


def _finite(x: Any) -> float | None:
    """``x`` as a float when it is a finite number (a whole number counts), else None."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    value = float(x)
    return value if math.isfinite(value) else None


def _number_text(text: str) -> float | None:
    """A number written as text (``-0.45``, ``1e-7``), or None; ``inf``, ``nan`` and blanks are not numbers here."""
    stripped = text.strip()
    if _NUMBER_RE.fullmatch(stripped) is None:
        return None
    value = float(stripped)
    return value if math.isfinite(value) else None


def parse_bbox(value: Any) -> list[float] | None:
    """``W,S,E,N`` (a string or four numbers) as four floats with W < E and S < N, else None."""
    if isinstance(value, str):
        parts: list[Any] = value.split(",")
    elif isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        return None
    if len(parts) != 4:
        return None
    nums = [_number_text(p) if isinstance(p, str) else _finite(p) for p in parts]
    values = [n for n in nums if n is not None]
    if len(values) != 4:
        return None
    west, south, east, north = values
    return values if (west < east and south < north) else None


def parse_detection_points(value: str) -> list[list[float]] | None:
    """``lat,lon;lat,lon`` as the engine takes it (a list of [lat, lon]), or None when it is malformed."""
    points = []
    for token in value.split(";"):
        parts = token.split(",")
        if len(parts) != 2:
            return None
        lat, lon = _number_text(parts[0]), _number_text(parts[1])
        if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return None
        points.append([lat, lon])
    return points


def _valid_foci(value: str) -> bool:
    """``row,col`` or ``row,col:cases`` separated by ';' (the engine's grammar; a cell outside the grid is its own error)."""
    tokens = value.split(";")
    return all(_FOCUS_RE.fullmatch(token) is not None for token in tokens)


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def _check(rule: Rule, value: Any) -> None:
    if rule.kind in ("int", "float"):
        number = _finite(value)
        if number is None or (rule.kind == "int" and not number.is_integer()):
            raise _refuse(rule)
        if (rule.lo is not None and number < rule.lo) or (rule.hi is not None and number > rule.hi):
            raise _refuse(rule)
    elif rule.kind == "enum":
        if value not in rule.choices:
            raise _refuse(rule)
    elif rule.kind == "bbox":
        if parse_bbox(value) is None:
            raise _refuse(rule)
    elif rule.kind == "points":
        if not isinstance(value, str) or parse_detection_points(value) is None:
            raise _refuse(rule)
    elif rule.kind == "foci":
        if not isinstance(value, str) or not _valid_foci(value):
            raise _refuse(rule)


def check_option_values(values: Mapping[str, Any]) -> None:
    """Refuse the first value of ``values`` that the rules do not allow, naming its option (``OptionError``).

    ``values`` holds the keywords of ``run_abm_from_manifest`` (a missing, None or blank value is "not given": the
    engine's default applies). Then the two options that need each other: the explicit seeding modes need their points.
    """
    for rule in RULES:
        value = values.get(rule.key)
        if not _is_blank(value):
            _check(rule, value)
    if values.get("seeding_mode") == "explicit" and _is_blank(values.get("detection_points")):
        raise OptionError("detection points", "detection points must have at least one point for the explicit seeding mode")
    if values.get("human_seeding_mode") == "explicit" and _is_blank(values.get("human_foci_coords")):
        raise OptionError("human foci coords", "human foci coords must have at least one focus for the explicit human seeding mode")


def option_rules() -> dict[str, dict[str, Any]]:
    """The rules as JSON-ready data: ``malariasim abm --print-option-rules`` prints this, keyed by option key."""
    out: dict[str, dict[str, Any]] = {}
    for rule in RULES:
        out[rule.key] = {
            "option": rule.label,
            "kind": rule.kind,
            "min": rule.lo,
            "max": rule.hi,
            "choices": list(rule.choices) if rule.choices else None,
            "text": phrase(rule),
        }
    return out


def rule_of(key: str) -> Rule | None:
    """The rule of an option key, or None when the option has no value rule."""
    return _BY_KEY.get(key)
