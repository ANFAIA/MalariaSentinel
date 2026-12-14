"""Layer 2 (EGM + ATDD): the domain vocabulary the scenarios use.

The when_* functions are the operator's actions; the technology is only in drivers.py and the
thin entry-point calls below.
"""
from __future__ import annotations

from typer.testing import CliRunner

from drivers import AOI, Area

ARTEFACT = "lc_class_fractions_100m"


# -- Given ------------------------------------------------------------------
def given_provider_credentials(area: Area, present: bool) -> None:
    area.credentials(present)


def given_provider_reachable(area: Area, reachable: bool) -> None:
    area.provider.mode = "ok" if reachable else "unreachable"


def given_coastline_source(area: Area, reachable: bool) -> None:
    area.coast.mode = "ok" if reachable else "unreachable"


def given_coastline_mask_in_inventory(area: Area) -> None:
    area.seed_mask()


def given_artefact_in_inventory(area: Area, *, year: int, contract_version: str | None) -> None:
    area.seed_artefact(year=year, contract_version=contract_version)


def given_other_inputs_present(area: Area) -> None:
    """The ABM's other inputs (environment and host grid) were downloaded earlier."""
    area.seed_other_inputs()


def given_declaration(area: Area, declaration: str) -> None:
    """Either no ABM declaration, or the named scenario declared for the area."""
    if declaration.startswith("a scenario"):
        area.declare_scenario("baseline")


def given_artefact_file_missing(area: Area) -> None:
    area.artefact.unlink(missing_ok=True)


# -- When -------------------------------------------------------------------
def given_only_coastline_downloader(monkeypatch) -> None:
    """Only the coastline dataset is offered by the download stage (the other datasets are not part of the scenario)."""
    from mal_core.download import runner
    from mal_core.download.registry import discover_downloaders

    only = {k: v for k, v in discover_downloaders().items() if k == "coastline"}
    monkeypatch.setattr(runner, "discover_downloaders", lambda: only)


def when_download(area: Area, years: list[int], datasets: list[str] | None = None,
                  all_datasets: bool = False) -> dict:
    """The download stage for the artefact, or for every dataset of the run when all_datasets is set."""
    from mal_core.download.runner import run_download

    names = None if all_datasets else (datasets or [ARTEFACT])
    return run_download(AOI, datasets=names, years=years, output_dir=area.dir, cache_dir=area.cache)


def when_ingest(area: Area, order: str = "all"):
    """The ingest stage, started by the operator for the given order."""
    from mal_core.cli import app

    return CliRunner().invoke(app, ["ingest", "--aoi", AOI, "--data-root", str(area.root),
                                    "--what", order])


def when_abm_is_requested(area: Area, scenario: str | None = None):
    """The ABM is requested for the area (for the scenario, when one is named): returns its result or raises."""
    from mal_core.abm.wrapper import build_engine_flags

    return build_engine_flags(AOI, data_root=area.root, scenario=scenario, create_output_dir=False)


# -- Then -------------------------------------------------------------------
def then_report_status(report: dict, status: str, reason_contains: str | None = None) -> None:
    entry = report[ARTEFACT]
    assert entry["status"] == status, entry
    if reason_contains is not None:
        assert reason_contains in entry.get("reason", ""), entry


def then_inventory_registers_artefact(area: Area, *, version: str | None) -> None:
    entry = area.entry(ARTEFACT)
    assert entry is not None, "the artefact is not in the inventory"
    assert entry["type"] == "static"
    assert entry["required_for_abm"] is True
    assert entry.get("contract_version") == version, entry


def then_stopped_with_error(result, *names: str) -> None:
    assert result.exit_code != 0, result.output
    text = str(result.exception) + result.output
    for name in names:
        assert name in text, f"{name!r} not in error: {text[:300]}"
