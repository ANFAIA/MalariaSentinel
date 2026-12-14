"""Acceptance tests (layer 1 mirror): mal-core/tests/acceptance/lc_class_fractions_100m.feature.

Each test's name carries the scenario ID; its docstring carries the scenario text.
Layer 2 is dsl.py, layer 3 is drivers.py. Do not edit these files in the green phase.
"""
from __future__ import annotations

import numpy as np
import pytest

import dsl
from drivers import AOI

pytestmark = pytest.mark.offline


def test_S1_download_produces_and_registers_the_habitat_artefact(area):
    """S1: download produces and registers the habitat artefact; every block carries 9 integer counts 0-100; a fully land block sums to 100."""
    dsl.given_provider_credentials(area, True)
    dsl.given_coastline_mask_in_inventory(area)
    report = dsl.when_download(area, [2024])
    dsl.then_report_status(report, "downloaded")
    dsl.then_inventory_registers_artefact(area, version="5.0")
    raw = _raw_counts(area)
    assert np.issubdtype(raw.dtype, np.integer), raw.dtype
    counts = raw.astype(np.int64)
    assert counts.shape[-1] == 9
    assert counts.min() >= 0 and counts.max() <= 100
    assert counts.sum(axis=2).max() == 100


def _raw_counts(area):
    import xarray as xr
    with xr.open_dataset(area.artefact) as ds:
        return ds["class_count"].values


def _counts(area):
    return _raw_counts(area).astype(np.int64)


@pytest.mark.parametrize("order", ["env", "hosts", "all"])
def test_S2_ingest_completes_with_no_network_and_no_provider(area, offline_guard, order):
    """S2: ingest <order> completes with no network and no provider; the files of the order are written; no network access is attempted; the artefact entry is unchanged."""
    dsl.given_provider_credentials(area, False)
    dsl.given_coastline_mask_in_inventory(area)
    dsl.given_artefact_in_inventory(area, year=2024, contract_version="5.0")
    dsl.given_other_inputs_present(area)
    before = area.entry("lc_class_fractions_100m")
    result = dsl.when_ingest(area, order)
    assert result.exit_code == 0, result.output
    if order in ("env", "all"):
        assert list(area.dir.glob("*_env.nc")), "the daily environment file was not written"
    if order in ("hosts", "all"):
        assert (area.dir / "accra-coastal-test_host_static.nc").exists(), "the host grid was not written"
    assert area.provider.calls == []
    assert offline_guard.attempts == []
    assert area.entry("lc_class_fractions_100m") == before


@pytest.mark.parametrize("order", ["env", "hosts", "all"])
def test_S3_ingest_stops_and_asks_for_the_download_when_never_downloaded(area, offline_guard, order):
    """S3: ingest <order> stops with an error that names the artefact and says to run the download stage first; no network access; no entry is gained."""
    result = dsl.when_ingest(area, order)
    dsl.then_stopped_with_error(result, "lc_class_fractions_100m", "download")
    assert offline_guard.attempts == []
    assert area.entry("lc_class_fractions_100m") is None


def test_S4_download_without_credentials_skips_the_artefact_and_says_why(area, monkeypatch, caplog):
    """S4: without credentials the artefact is skipped with reason 'auth missing'; the other dataset of the run is downloaded; the summary highlights 'required for ABM: skipped'; the run exits normally; nothing is registered."""
    dsl.given_provider_credentials(area, False)
    dsl.given_only_coastline_downloader(monkeypatch)
    report = dsl.when_download(area, [2024], all_datasets=True)
    dsl.then_report_status(report, "skipped", "auth missing")
    assert report["coastline"]["status"] == "ok"
    assert "required for ABM: skipped" in caplog.text
    assert area.entry("lc_class_fractions_100m") is None
    assert area.provider.calls == []


def test_S5_unreachable_provider_is_an_error_and_keeps_the_existing_file(area):
    """S5: an unreachable provider gives status error with a reason that says so; no temporary file is left; the existing file and entry are unchanged."""
    dsl.given_provider_credentials(area, True)
    dsl.given_coastline_mask_in_inventory(area)
    dsl.given_artefact_in_inventory(area, year=2023, contract_version="5.0")
    dsl.given_provider_reachable(area, False)
    before_bytes = area.artefact_bytes()
    before_entry = area.entry("lc_class_fractions_100m")
    report = dsl.when_download(area, [2024])
    dsl.then_report_status(report, "error", "unreachable")
    assert area.blocks_leftover() == []
    assert area.artefact_bytes() == before_bytes
    assert area.entry("lc_class_fractions_100m") == before_entry


def test_S6_download_obtains_the_coastline_mask_before_the_artefact(area):
    """S6: the coastline mask is absent, the source reachable: the mask is registered, the report lists it before the artefact, and the artefact is downloaded."""
    dsl.given_provider_credentials(area, True)
    report = dsl.when_download(area, [2024], datasets=["lc_class_fractions_100m"])
    assert area.entry("coastline_mask") is not None
    assert list(report) == ["coastline_mask", "lc_class_fractions_100m"]
    dsl.then_report_status(report, "downloaded")


def test_S7_no_artefact_when_the_coastline_mask_cannot_be_obtained(area):
    """S7: the coastline source cannot be reached: the artefact is error with a reason that says the coastline source is unreachable; no provider for land cover is contacted; no file of the artefact exists."""
    dsl.given_provider_credentials(area, True)
    dsl.given_coastline_source(area, False)
    report = dsl.when_download(area, [2024])
    dsl.then_report_status(report, "error", "coastline source unreachable")
    assert area.provider.calls == []
    assert not area.artefact.exists()


def test_S8_a_valid_artefact_of_the_latest_year_is_up_to_date(area):
    """S8: the inventory holds the artefact for 2024, its file is valid: the report says up to date, no provider is contacted, the counts are byte-for-byte unchanged."""
    dsl.given_provider_credentials(area, True)
    dsl.given_coastline_mask_in_inventory(area)
    dsl.given_artefact_in_inventory(area, year=2024, contract_version="5.0")
    before = area.artefact_bytes()
    report = dsl.when_download(area, [2024])
    dsl.then_report_status(report, "up to date")
    assert area.provider.calls == []
    assert area.artefact_bytes() == before


def test_S9_several_years_give_one_static_file_with_counts_between_the_yearly_counts(area):
    """S9: years 2024 and 2025: one static file; for every block and class the count lies between its 2024 and 2025 counts; every block sums to at most 100; the recorded year is 2025."""
    dsl.given_provider_credentials(area, True)
    dsl.given_coastline_mask_in_inventory(area)
    area.provider.dominant = {2024: 0, 2025: 1}  # water in 2024, trees in 2025
    dsl.when_download(area, [2024, 2025])
    counts = _counts(area)
    assert sorted(area.provider.calls) == [2024, 2025]
    land = counts.sum(axis=2) == 100
    assert land.any(), "no land block in the fixture"
    # 2024: 100 water; 2025: 100 trees. The average of the two yearly fractions is 50 water + 50 trees.
    assert (counts[land][:, 0] == 50).all() and (counts[land][:, 1] == 50).all()
    assert counts.sum(axis=2).max() <= 100
    assert area.recorded_year() == 2025
    assert [k for k in area.datasets() if k.startswith("lc_class")] == ["lc_class_fractions_100m"]


def test_S10_open_sea_blocks_are_empty_and_land_blocks_keep_their_classes(area):
    """S10: an open-sea block sums to 0 and a land block covered by water has a water count of 100."""
    dsl.given_provider_credentials(area, True)
    dsl.given_coastline_mask_in_inventory(area)
    dsl.when_download(area, [2024])
    counts = _counts(area)
    totals = counts.sum(axis=2)
    assert (totals == 0).any(), "no open-sea block in the fixture"
    assert ((totals == 100) & (counts[..., 0] == 100)).any(), "no land block covered by water"


def test_S11_the_same_inputs_always_give_the_same_counts(area, tmp_path):
    """S11: two builds of the same inputs in two empty areas give identical class counts in every block."""
    from drivers import Area as _Area
    dsl.given_provider_credentials(area, True)
    dsl.given_coastline_mask_in_inventory(area)
    dsl.when_download(area, [2024])
    first = _counts(area)
    other = _Area(tmp_path / "second", pytest.MonkeyPatch(), guard=None)
    dsl.given_provider_credentials(other, True)
    dsl.given_coastline_mask_in_inventory(other)
    dsl.when_download(other, [2024])
    assert np.array_equal(first, _counts(other))


@pytest.mark.parametrize("stage", ["ingest", "ABM"])
def test_S12_an_artefact_of_another_contract_version_is_refused(area, stage):
    """S12: entry declares contract 4.0: <stage> stops with an error naming 4.0 and 5.0 and saying to run the download stage again."""
    dsl.given_artefact_in_inventory(area, year=2024, contract_version="4.0")
    dsl.given_other_inputs_present(area)
    if stage == "ingest":
        result = dsl.when_ingest(area, "env")
        dsl.then_stopped_with_error(result, "4.0", "5.0", "download")
    else:
        with pytest.raises(Exception) as info:
            dsl.when_abm_is_requested(area)
        assert "4.0" in str(info.value) and "5.0" in str(info.value) and "download" in str(info.value)


@pytest.mark.parametrize("stage", ["ingest", "ABM"])
def test_S13_an_entry_without_contract_version_is_refused(area, offline_guard, stage):
    """S13: entry without contract version and its file exists: <stage> stops with an error saying to run the download stage to register it again; no provider is contacted."""
    dsl.given_artefact_in_inventory(area, year=2024, contract_version=None)
    dsl.given_other_inputs_present(area)
    if stage == "ingest":
        result = dsl.when_ingest(area, "env")
        dsl.then_stopped_with_error(result, "contract version", "download")
    else:
        with pytest.raises(Exception) as info:
            dsl.when_abm_is_requested(area)
        assert "contract version" in str(info.value) and "download" in str(info.value)
    assert area.provider.calls == [] and offline_guard.attempts == []


@pytest.mark.parametrize("declaration", ["no ABM declaration exists for the area",
                                         'a scenario "baseline" is declared for the area'])
def test_S14_the_abm_names_the_download_stage_when_the_artefact_was_never_downloaded(area, declaration):
    """S14: no entry, and the declaration of the parameter (no ABM declaration, or a scenario declared): the ABM stops with an error that names the artefact and says the download stage produces it."""
    dsl.given_other_inputs_present(area)
    dsl.given_declaration(area, declaration)
    with pytest.raises(Exception) as info:
        dsl.when_abm_is_requested(area, scenario="baseline" if declaration.startswith("a scenario") else None)
    assert "'lc_class_fractions_100m' is not in the inventory" in str(info.value)
    assert "download stage" in str(info.value).lower()


def test_S15_download_reregisters_a_valid_artefact_without_contract_version(area):
    """S15: entry without contract version, file valid for 2024: the report says up to date, the entry gets contract 5.0, counts unchanged, no provider contacted."""
    dsl.given_provider_credentials(area, True)
    dsl.given_coastline_mask_in_inventory(area)
    dsl.given_artefact_in_inventory(area, year=2024, contract_version=None)
    before = area.artefact_bytes()
    report = dsl.when_download(area, [2024])
    dsl.then_report_status(report, "up to date")
    dsl.then_inventory_registers_artefact(area, version="5.0")
    assert area.artefact_bytes() == before and area.provider.calls == []


def test_S16_download_rebuilds_an_artefact_without_version_whose_file_is_not_valid(area):
    """S16: entry without contract version, file does not follow the contract: the report says downloaded, the file follows 5.0, the entry gets 5.0."""
    dsl.given_provider_credentials(area, True)
    dsl.given_coastline_mask_in_inventory(area)
    dsl.given_artefact_in_inventory(area, year=2024, contract_version=None)
    area.artefact.write_bytes(b"corrupt payload")
    report = dsl.when_download(area, [2024])
    dsl.then_report_status(report, "downloaded")
    dsl.then_inventory_registers_artefact(area, version="5.0")
    assert _counts(area).sum(axis=2).max() <= 100


def test_S17_ingest_stops_when_the_inventory_names_a_missing_file(area, offline_guard):
    """S17: the entry exists but its file is missing: ingest stops with an error that names the missing file; no network access is attempted."""
    dsl.given_artefact_in_inventory(area, year=2024, contract_version="5.0")
    dsl.given_artefact_file_missing(area)
    result = dsl.when_ingest(area, "env")
    dsl.then_stopped_with_error(result, "missing", area.artefact.name)
    assert offline_guard.attempts == []


def test_S18_an_artefact_of_an_earlier_year_is_not_up_to_date_for_a_later_year(area):
    """S18: recorded year 2024, file valid; download for 2024 and 2025: the artefact is downloaded again and its recorded year becomes 2025."""
    dsl.given_provider_credentials(area, True)
    dsl.given_coastline_mask_in_inventory(area)
    dsl.given_artefact_in_inventory(area, year=2024, contract_version="5.0")
    report = dsl.when_download(area, [2024, 2025])
    dsl.then_report_status(report, "downloaded")
    assert area.recorded_year() == 2025
