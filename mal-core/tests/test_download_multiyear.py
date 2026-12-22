"""A multi-year time series is registered year by year, and a run repeated with years present downloads nothing.

The defect (AP): the manifest kept ONE file per time-series key (the last run's), so the files of the other years
were on disk but not registered, ``_present`` said False and the download fetched them again.

Network-free: the loader is a double registered through the runner's registry (as in test_download_resume).
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest
import xarray as xr

import mal_core.download.runner as runner_mod
from mal_core.download.manifest import registered_years, update_dataset, validate_completeness
from mal_core.download.registry import DownloaderSpec
from mal_core.download.summary import EXIT_COMPLETE, summarise

AOI = "ghana"
KEY = "rain_key"


class _YearLoader:
    """Returns two daily frames (Jan 1-2) for every requested year; counts the years it was asked for."""

    def __init__(self):
        self.asked: list[list[int]] = []

    def __call__(self, *, years, **kwargs):
        self.asked.append(list(years))
        times = pd.DatetimeIndex([f"{y}-01-0{d}" for y in sorted(years) for d in (1, 2)])
        return xr.DataArray(np.ones((len(times), 2, 2), np.float32), dims=("time", "y", "x"),
                            coords={"time": times}, name="rain")


def _spec(loader) -> DownloaderSpec:
    return DownloaderSpec(
        name="rain", description="d", requires_auth=[], outputs={"rain_daily": loader},
        manifest_keys={"rain_daily": KEY}, module_name="rain", is_time_series=True, formats={"rain_daily": "daily"},
    )


@pytest.fixture
def loader(monkeypatch):
    loader = _YearLoader()
    monkeypatch.setattr(runner_mod, "discover_downloaders", lambda: {"rain": _spec(loader)})
    return loader


def _run(out, years):
    return runner_mod.run_download(AOI, datasets=["rain"], years=years, output_dir=out)


def _entry(out):
    return json.loads((out / "manifest.json").read_text())["datasets"][KEY]


def _name(a, b):
    return f"{AOI}_rain_daily_{a}_{b}_daily.nc"


def test_one_year_at_a_time_registers_every_year(tmp_path, loader):
    out = tmp_path / AOI
    _run(out, [2024])
    _run(out, [2025])
    assert set(registered_years(_entry(out))) == {2024, 2025}
    assert (out / _name(2024, 2024)).exists()
    assert (out / _name(2025, 2025)).exists()


def test_repeating_a_download_with_years_present_fetches_nothing_and_exits_0(tmp_path, loader):
    out = tmp_path / AOI
    _run(out, [2024])
    _run(out, [2025])
    loader.asked.clear()
    result = _run(out, [2024, 2025])
    assert loader.asked == [], "both years are on disk, valid and registered: nothing is fetched"
    summary = summarise(result)
    assert summary["items"]["rain.rain_daily"]["status"] == "present"
    assert summary["exit_code"] == EXIT_COMPLETE


def test_only_the_missing_years_are_fetched(tmp_path, loader):
    out = tmp_path / AOI
    _run(out, [2024])
    _run(out, [2024, 2025])
    assert loader.asked == [[2024], [2025]]
    assert set(registered_years(_entry(out))) == {2024, 2025}


def test_a_multi_year_run_registers_all_its_years_and_is_present_on_repeat(tmp_path, loader):
    out = tmp_path / AOI
    _run(out, [2024, 2025])
    assert set(registered_years(_entry(out))) == {2024, 2025}
    loader.asked.clear()
    assert summarise(_run(out, [2024, 2025]))["items"]["rain.rain_daily"]["status"] == "present"
    assert summarise(_run(out, [2025]))["items"]["rain.rain_daily"]["status"] == "present"
    assert loader.asked == []


def test_the_dataset_key_names_the_widest_file_and_period_describes_it(tmp_path, loader):
    out = tmp_path / AOI
    _run(out, [2024, 2025])
    _run(out, [2026])
    entry = _entry(out)
    assert entry["files"][KEY] == _name(2024, 2025)
    assert entry["period"] == {"start": "2024-01-01", "end": "2025-01-02"}
    assert entry["files"]["2026"] == _name(2026, 2026)


def test_a_truncated_year_file_is_fetched_again_and_only_that_year(tmp_path, loader):
    out = tmp_path / AOI
    _run(out, [2024])
    _run(out, [2025])
    broken = out / _name(2024, 2024)
    broken.write_bytes(broken.read_bytes()[:40])
    loader.asked.clear()
    _run(out, [2024, 2025])
    assert loader.asked == [[2024]]


def test_an_old_manifest_with_one_file_per_key_is_read_and_its_orphans_adopted(tmp_path, loader):
    """The defect's own state: both files on disk, the manifest names only the last (old schema, no year keys)."""
    out = tmp_path / AOI
    _run(out, [2024])
    _run(out, [2025])
    manifest = json.loads((out / "manifest.json").read_text())
    entry = manifest["datasets"][KEY]
    entry["files"] = {KEY: _name(2025, 2025)}
    entry["period"] = {"start": "2025-01-01", "end": "2025-01-02"}
    manifest["expected_files"] = [_name(2025, 2025)]
    (out / "manifest.json").write_text(json.dumps(manifest))
    # the tolerant reading of the old entry
    assert registered_years(_entry(out)) == {2025: _name(2025, 2025)}

    loader.asked.clear()
    result = _run(out, [2024, 2025])
    assert loader.asked == [], "the 2024 file is on disk and valid: it is adopted, not downloaded"
    assert summarise(result)["exit_code"] == EXIT_COMPLETE
    assert set(registered_years(_entry(out))) == {2024, 2025}


def test_validate_completeness_counts_every_registered_year(tmp_path, loader):
    out = tmp_path / AOI
    _run(out, [2024])
    _run(out, [2025])
    assert validate_completeness(AOI, years=[2024, 2025], data_root=tmp_path) == []
    assert any("2026" in m for m in validate_completeness(AOI, years=[2026], data_root=tmp_path))


def test_an_old_entry_registered_by_update_dataset_without_covers_keeps_working(tmp_path):
    update_dataset(AOI, KEY, None, "a.nc", period={"start": "2024-01-01", "end": "2025-12-31"}, data_root=tmp_path)
    entry = json.loads((tmp_path / AOI / "manifest.json").read_text())["datasets"][KEY]
    assert entry["files"] == {KEY: "a.nc"}
    assert set(registered_years(entry)) == {2024, 2025}


class _MonthLoader:
    """Returns the 1st of every requested month (January when none is named) for every requested year."""

    def __init__(self):
        self.asked: list[tuple[list[int], list[int] | None]] = []

    def __call__(self, *, years, months=None, **kwargs):
        self.asked.append((list(years), None if months is None else list(months)))
        times = pd.DatetimeIndex([f"{y}-{m:02d}-01" for y in sorted(years) for m in (months or [1])])
        return xr.DataArray(np.ones((len(times), 2, 2), np.float32), dims=("time", "y", "x"),
                            coords={"time": times}, name="rain")


def test_a_year_whose_file_lacks_the_requested_months_is_fetched_again(tmp_path, monkeypatch):
    """The defect: a file with January to March counted as the year 2024 and a request for 1..12 fetched nothing."""
    loader = _MonthLoader()
    monkeypatch.setattr(runner_mod, "discover_downloaders", lambda: {"rain": _spec(loader)})
    out = tmp_path / AOI
    runner_mod.run_download(AOI, datasets=["rain"], years=[2024], months=[1, 2, 3], output_dir=out)
    loader.asked.clear()
    # the same months: present, nothing is fetched
    result = runner_mod.run_download(AOI, datasets=["rain"], years=[2024], months=[1, 2, 3], output_dir=out)
    assert loader.asked == []
    assert summarise(result)["items"]["rain.rain_daily"]["status"] == "present"
    # more months: the year is fetched again with them
    runner_mod.run_download(AOI, datasets=["rain"], years=[2024], months=list(range(1, 13)), output_dir=out)
    assert loader.asked == [([2024], list(range(1, 13)))]
    with xr.open_dataset(out / _name(2024, 2024)) as ds:
        assert len(ds["time"]) == 12
    loader.asked.clear()
    runner_mod.run_download(AOI, datasets=["rain"], years=[2024], months=list(range(1, 13)), output_dir=out)
    assert loader.asked == [], "the whole year is on disk now"
