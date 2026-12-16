"""Resumable and honest downloads: atomic writes, validity of what is on disk, the run's summary and exit codes.

Network-free: the loaders are doubles registered through the runner's registry (as in test_spec_retirement_download).
"""
from __future__ import annotations

import json

import numpy as np
import pytest
import xarray as xr
from typer.testing import CliRunner

import mal_core.download.runner as runner_mod
from mal_commonlib.data.download_files import (
    atomic_target,
    ensure_product,
    is_valid_product,
    part_path,
    remove_orphan_partials,
)
from mal_core.download.registry import DownloaderSpec
from mal_core.download.summary import (
    EXIT_COMPLETE,
    EXIT_FAILED,
    EXIT_OMITTED,
    SUMMARY_MARKER,
    summarise,
)
from mal_core.download.writer import save_product

AOI = "ghana"


class _Loader:
    """A static loader double: counts its calls and returns a small raster (or raises when told to)."""

    def __init__(self, result=None, error: Exception | None = None):
        self.calls = 0
        self._result = result
        self._error = error

    def __call__(self, **kwargs):
        self.calls += 1
        if self._error is not None:
            raise self._error
        return self._result if self._result is not None else _raster()


def _raster() -> xr.DataArray:
    return xr.DataArray(np.arange(4, dtype=np.float32).reshape(2, 2), dims=("y", "x"))


def _static_spec(name: str, loader: _Loader, **kw) -> DownloaderSpec:
    return DownloaderSpec(
        name=name, description="d", requires_auth=kw.get("requires_auth", []),
        outputs={"product": loader}, manifest_keys={"product": f"{name}_key"}, module_name=name,
    )


@pytest.fixture
def no_credentials(monkeypatch, tmp_path):
    """A home without Earth Engine credentials (Path.home() reads HOME on posix)."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CDSAPI_RC", raising=False)
    monkeypatch.delenv("EARTHDATA_TOKEN", raising=False)


def _use(monkeypatch, **specs):
    monkeypatch.setattr(runner_mod, "discover_downloaders", lambda: dict(specs))


# --- the files on disk ---------------------------------------------------------------------

def _write_nc(path, value=1.0):
    xr.Dataset({"temp": (("y", "x"), np.full((20, 20), value))}).to_netcdf(path)


def test_a_valid_netcdf_is_valid_and_a_truncated_one_is_not(tmp_path):
    path = tmp_path / "a.nc"
    _write_nc(path)
    assert is_valid_product(path, "nc", var="temp")
    assert not is_valid_product(path, "nc", var="other_variable")
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 2])
    assert not is_valid_product(path, "nc")


def test_an_empty_or_missing_file_is_not_valid(tmp_path):
    empty = tmp_path / "empty.tif"
    empty.write_bytes(b"")
    assert not is_valid_product(empty, "tif")
    assert not is_valid_product(tmp_path / "missing.nc", "nc")


def test_a_truncated_geotiff_is_not_valid(tmp_path):
    good = tmp_path / "g.tif"
    save_product(_raster(), good)
    assert is_valid_product(good, "tif")
    good.write_bytes(good.read_bytes()[:10])
    assert not is_valid_product(good, "tif")


def test_ensure_product_keeps_a_valid_file_and_fetches_an_invalid_one(tmp_path):
    target = tmp_path / "x.nc"
    calls = []

    def fetch(part):
        calls.append(part.name)
        _write_nc(part)

    ensure_product(target, "nc", fetch)
    ensure_product(target, "nc", fetch)
    assert calls == ["x.nc.part"], "a valid file is kept, not fetched again"
    target.write_bytes(target.read_bytes()[:50])
    ensure_product(target, "nc", fetch)
    assert len(calls) == 2, "a truncated file is fetched again"
    assert is_valid_product(target, "nc")
    assert not part_path(target).exists()


def test_a_fetch_that_yields_an_invalid_file_leaves_nothing_under_the_final_name(tmp_path):
    target = tmp_path / "y.nc"

    def fetch(part):
        part.write_bytes(b"<html>error page</html>")

    with pytest.raises(ValueError, match="not a valid nc"):
        ensure_product(target, "nc", fetch)
    assert not target.exists()
    assert not part_path(target).exists()


def test_an_interrupted_atomic_write_keeps_the_old_file_and_no_part(tmp_path):
    target = tmp_path / "keep.txt"
    target.write_text("old")
    with pytest.raises(RuntimeError):
        with atomic_target(target) as part:
            part.write_text("half")
            raise RuntimeError("the connection dropped")
    assert target.read_text() == "old"
    assert not part_path(target).exists()


def test_save_product_writes_through_a_part_and_leaves_none_on_failure(tmp_path, monkeypatch):
    path = tmp_path / "prod.nc"

    def broken_to_netcdf(self, target, *a, **k):
        target.write_bytes(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr(xr.Dataset, "to_netcdf", broken_to_netcdf)
    with pytest.raises(OSError):
        save_product(xr.Dataset({"t": (("y",), np.zeros(3))}), path)
    assert not path.exists()
    assert not part_path(path).exists()


def test_remove_orphan_partials_clears_only_part_files(tmp_path):
    (tmp_path / "sub").mkdir()
    orphan = tmp_path / "sub" / "a.nc.part"
    orphan.write_bytes(b"x")
    keep = tmp_path / "sub" / "a.nc"
    keep.write_bytes(b"y")
    removed = remove_orphan_partials(tmp_path, None)
    assert removed == [orphan]
    assert keep.exists() and not orphan.exists()


# --- the runner: resume, re-download, omissions, failures ----------------------------------

def test_a_second_run_resumes_what_is_present_and_valid(tmp_path, monkeypatch, no_credentials):
    loader = _Loader()
    _use(monkeypatch, st=_static_spec("st", loader))
    out = tmp_path / AOI
    first = runner_mod.run_download(AOI, output_dir=out)
    assert summarise(first)["items"]["st.product"]["status"] == "downloaded"

    second = runner_mod.run_download(AOI, output_dir=out)
    assert loader.calls == 1, "the loader is not called for an output that is present and valid"
    assert summarise(second)["items"]["st.product"]["status"] == "present"
    assert summarise(second)["exit_code"] == EXIT_COMPLETE


def test_a_truncated_final_file_is_downloaded_again(tmp_path, monkeypatch, no_credentials):
    loader = _Loader()
    _use(monkeypatch, st=_static_spec("st", loader))
    out = tmp_path / AOI
    runner_mod.run_download(AOI, output_dir=out)
    final = out / f"{AOI}_product.tif"
    final.write_bytes(final.read_bytes()[:10])

    result = runner_mod.run_download(AOI, output_dir=out)
    assert loader.calls == 2
    assert summarise(result)["items"]["st.product"]["status"] == "downloaded"
    assert is_valid_product(final, "tif")


def test_a_missing_credential_is_an_omission_with_its_cause(tmp_path, monkeypatch, no_credentials):
    loader = _Loader()
    _use(monkeypatch, ee=_static_spec("ee", loader, requires_auth=["earthengine"]))
    result = runner_mod.run_download(AOI, output_dir=tmp_path / AOI)
    summary = summarise(result)
    assert loader.calls == 0
    item = summary["items"]["ee.product"]
    assert item["status"] == "omitted"
    assert "Earth Engine credentials" in item["reason"]
    assert summary["status"] == "omitted"
    assert summary["exit_code"] == EXIT_OMITTED


def test_a_failing_loader_is_a_failure_and_the_others_are_kept(tmp_path, monkeypatch, no_credentials):
    bad = _Loader(error=OSError("provider unreachable"))
    good = _Loader()
    _use(monkeypatch, bad=_static_spec("bad", bad), good=_static_spec("good", good))
    result = runner_mod.run_download(AOI, output_dir=tmp_path / AOI)
    summary = summarise(result)
    assert summary["items"]["bad.product"]["status"] == "failed"
    assert "provider unreachable" in summary["items"]["bad.product"]["reason"]
    assert summary["items"]["good.product"]["status"] == "downloaded"
    assert summary["exit_code"] == EXIT_FAILED


def test_a_failure_wins_over_an_omission(tmp_path, monkeypatch, no_credentials):
    bad = _Loader(error=OSError("boom"))
    ee = _Loader()
    _use(monkeypatch, bad=_static_spec("bad", bad), ee=_static_spec("ee", ee, requires_auth=["earthengine"]))
    summary = summarise(runner_mod.run_download(AOI, output_dir=tmp_path / AOI))
    assert summary["counts"]["failed"] == 1 and summary["counts"]["omitted"] == 1
    assert summary["exit_code"] == EXIT_FAILED


def test_a_time_series_without_years_is_not_requested_not_an_omission(tmp_path, monkeypatch, no_credentials):
    loader = _Loader(result=xr.DataArray(np.zeros((3, 2, 2), np.float32), dims=("time", "y", "x"),
                                         coords={"time": np.arange("2024-01-01", "2024-01-04", dtype="datetime64[D]")}))
    spec = DownloaderSpec(
        name="ts", description="d", requires_auth=[], outputs={"rain_daily": loader},
        manifest_keys={"rain_daily": "rain_key"}, module_name="ts", is_time_series=True,
        formats={"rain_daily": "daily"},
    )
    _use(monkeypatch, ts=spec)
    summary = summarise(runner_mod.run_download(AOI, output_dir=tmp_path / AOI))
    assert summary["items"]["ts.rain_daily"]["status"] == "not_requested"
    assert loader.calls == 0
    assert summary["exit_code"] == EXIT_COMPLETE


def test_an_unknown_dataset_is_a_failure(tmp_path, monkeypatch, no_credentials):
    _use(monkeypatch, st=_static_spec("st", _Loader()))
    summary = summarise(runner_mod.run_download(AOI, datasets=["nope"], output_dir=tmp_path / AOI))
    assert summary["items"]["nope"]["status"] == "failed"
    assert summary["exit_code"] == EXIT_FAILED


def test_the_runner_removes_orphan_part_files_before_it_starts(tmp_path, monkeypatch, no_credentials):
    _use(monkeypatch, st=_static_spec("st", _Loader()))
    out = tmp_path / AOI
    out.mkdir(parents=True)
    orphan = out / f"{AOI}_product.tif.part"
    orphan.write_bytes(b"unfinished")
    runner_mod.run_download(AOI, output_dir=out)
    assert not orphan.exists()


def test_the_summary_counts_and_status_follow_the_exit_codes():
    complete = summarise({"st": {"status": "ok", "outputs": {"a": {"status": "downloaded"},
                                                              "b": {"status": "present"}}}})
    assert (complete["status"], complete["exit_code"]) == ("complete", 0)
    assert complete["counts"]["downloaded"] == 1 and complete["counts"]["present"] == 1
    omitted = summarise({"ee": {"status": "skipped", "outputs": {"a": {"status": "omitted", "reason": "auth"}}}})
    assert (omitted["status"], omitted["exit_code"]) == ("omitted", 3)
    assert omitted["items"]["ee.a"] == {"status": "omitted", "reason": "auth"}
    failed = summarise({"ee": {"status": "skipped", "outputs": {"a": {"status": "omitted"}}},
                        "x": {"status": "error", "reason": "boom"}})
    assert (failed["status"], failed["exit_code"]) == ("failed", 4)


# --- the command ------------------------------------------------------------------------------

def test_the_command_exits_with_the_summary_code_and_prints_the_summary_last(tmp_path, monkeypatch):
    import mal_core.download as download_pkg
    from mal_core.cli import app

    monkeypatch.setattr(download_pkg, "run_download", lambda **kw: {
        "ee": {"status": "skipped", "reason": "x", "outputs": {"p": {"status": "omitted", "reason": "auth missing: Earth Engine credentials"}}},
    })
    result = CliRunner().invoke(app, ["download", "--aoi", AOI, "--output-dir", str(tmp_path)])
    assert result.exit_code == EXIT_OMITTED, result.output
    last = result.output.strip().splitlines()[-1]
    assert last.startswith(SUMMARY_MARKER + " ")
    payload = json.loads(last[len(SUMMARY_MARKER) + 1:])
    assert payload["status"] == "omitted" and payload["exit_code"] == EXIT_OMITTED
    assert payload["items"]["ee.p"]["reason"] == "auth missing: Earth Engine credentials"


def test_the_command_exits_zero_when_everything_is_present(tmp_path, monkeypatch):
    import mal_core.download as download_pkg
    from mal_core.cli import app

    monkeypatch.setattr(download_pkg, "run_download", lambda **kw: {
        "st": {"status": "ok", "outputs": {"p": {"status": "present"}}},
    })
    result = CliRunner().invoke(app, ["download", "--aoi", AOI, "--output-dir", str(tmp_path)])
    assert result.exit_code == EXIT_COMPLETE, result.output
    assert json.loads(result.output.strip().splitlines()[-1].split(" ", 1)[1])["status"] == "complete"


def test_the_command_exits_four_on_a_failure(tmp_path, monkeypatch):
    import mal_core.download as download_pkg
    from mal_core.cli import app

    monkeypatch.setattr(download_pkg, "run_download", lambda **kw: {
        "st": {"status": "error", "reason": "x", "outputs": {"p": {"status": "failed", "reason": "boom"}}},
    })
    result = CliRunner().invoke(app, ["download", "--aoi", AOI, "--output-dir", str(tmp_path)])
    assert result.exit_code == EXIT_FAILED, result.output
