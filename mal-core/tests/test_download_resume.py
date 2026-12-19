"""Resumable and honest downloads: atomic writes, validity of what is on disk, the run's summary and exit codes.

The rule of the exit code (docs/concepts/download): 0 only when everything requested is downloaded or present; a
requested output that is not obtained, a missing credential included, is a failure and the command exits 4.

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
    first = runner_mod.run_download(AOI, datasets=["st"], output_dir=out)
    assert summarise(first)["items"]["st.product"]["status"] == "downloaded"

    second = runner_mod.run_download(AOI, datasets=["st"], output_dir=out)
    assert loader.calls == 1, "the loader is not called for an output that is present and valid"
    assert summarise(second)["items"]["st.product"]["status"] == "present"
    assert summarise(second)["exit_code"] == EXIT_COMPLETE


def test_a_truncated_final_file_is_downloaded_again(tmp_path, monkeypatch, no_credentials):
    loader = _Loader()
    _use(monkeypatch, st=_static_spec("st", loader))
    out = tmp_path / AOI
    runner_mod.run_download(AOI, datasets=["st"], output_dir=out)
    final = out / f"{AOI}_product.tif"
    final.write_bytes(final.read_bytes()[:10])

    result = runner_mod.run_download(AOI, datasets=["st"], output_dir=out)
    assert loader.calls == 2
    assert summarise(result)["items"]["st.product"]["status"] == "downloaded"
    assert is_valid_product(final, "tif")


def test_a_missing_credential_fails_the_download_with_its_cause(tmp_path, monkeypatch, no_credentials):
    loader = _Loader()
    _use(monkeypatch, ee=_static_spec("ee", loader, requires_auth=["earthengine"]))
    result = runner_mod.run_download(AOI, datasets=["ee"], output_dir=tmp_path / AOI)
    summary = summarise(result)
    assert loader.calls == 0, "the loader is not called without its credentials"
    item = summary["items"]["ee.product"]
    assert item["status"] == "failed"
    assert "credenciales de Earth Engine ausentes" in item["reason"]
    assert summary["status"] == "failed"
    assert summary["exit_code"] == EXIT_FAILED


def test_a_missing_credential_does_not_stop_the_other_outputs(tmp_path, monkeypatch, no_credentials):
    ee = _Loader()
    good = _Loader()
    _use(monkeypatch, ee=_static_spec("ee", ee, requires_auth=["earthengine"]), good=_static_spec("good", good))
    summary = summarise(runner_mod.run_download(AOI, datasets=["ee", "good"], output_dir=tmp_path / AOI))
    assert summary["items"]["good.product"]["status"] == "downloaded"
    assert summary["items"]["ee.product"]["status"] == "failed"
    assert summary["exit_code"] == EXIT_FAILED


def test_a_failing_loader_is_a_failure_and_the_others_are_kept(tmp_path, monkeypatch, no_credentials):
    bad = _Loader(error=OSError("provider unreachable"))
    good = _Loader()
    _use(monkeypatch, bad=_static_spec("bad", bad), good=_static_spec("good", good))
    result = runner_mod.run_download(AOI, datasets=["bad", "good"], output_dir=tmp_path / AOI)
    summary = summarise(result)
    assert summary["items"]["bad.product"]["status"] == "failed"
    assert "provider unreachable" in summary["items"]["bad.product"]["reason"]
    assert summary["items"]["good.product"]["status"] == "downloaded"
    assert summary["exit_code"] == EXIT_FAILED


def _ts_spec(name: str, loader: _Loader, output: str = "rain_daily", **kw) -> DownloaderSpec:
    return DownloaderSpec(
        name=name, description="d", requires_auth=kw.get("requires_auth", []), outputs={output: loader},
        manifest_keys={output: f"{name}_key"}, module_name=name, is_time_series=True, formats={output: "daily"},
        abm_default_outputs=kw.get("abm_default_outputs"),
    )


def _daily_result() -> xr.DataArray:
    return xr.DataArray(np.zeros((3, 2, 2), np.float32), dims=("time", "y", "x"),
                        coords={"time": np.arange("2024-01-01", "2024-01-04", dtype="datetime64[D]")})


def test_a_time_series_without_years_is_refused_before_anything_is_downloaded(tmp_path, monkeypatch, no_credentials):
    loader = _Loader(result=_daily_result())
    _use(monkeypatch, ts=_ts_spec("ts", loader))
    out = tmp_path / AOI
    with pytest.raises(runner_mod.YearsRequired, match=r"--years is required.*ts\.rain_daily.*--years 2024"):
        runner_mod.run_download(AOI, datasets=["ts"], output_dir=out)
    assert loader.calls == 0
    assert not out.exists(), "the refusal comes before the output directory is touched"


def test_a_time_series_without_years_is_refused_even_when_its_credential_is_missing(tmp_path, monkeypatch, no_credentials):
    """The refusal is about the request, not the credential: a credentialed series is refused the same way."""
    ee = _Loader()
    _use(monkeypatch, ee=_ts_spec("ee", ee, requires_auth=["earthengine"]))
    with pytest.raises(runner_mod.YearsRequired):
        runner_mod.run_download(AOI, output_dir=tmp_path / AOI)
    assert ee.calls == 0


def test_the_default_profile_without_years_is_refused_and_names_the_series_and_the_artefact(tmp_path, monkeypatch, no_credentials):
    loader = _Loader(result=_daily_result())
    _use(monkeypatch, ts=_ts_spec("ts", loader, abm_default_outputs=["rain_daily"]),
         st=_static_spec("st", _Loader()))
    with pytest.raises(runner_mod.YearsRequired) as err:
        runner_mod.run_download(AOI, output_dir=tmp_path / AOI)
    message = str(err.value)
    assert "ts.rain_daily" in message and "lc_class_fractions_100m" in message
    assert "--years is required" in message and "malariasim download --aoi ghana --years 2024" in message
    assert loader.calls == 0


def test_static_outputs_without_years_need_no_years(tmp_path, monkeypatch, no_credentials):
    static = _Loader()
    ts = _Loader(result=_daily_result())
    _use(monkeypatch, st=_static_spec("st", static), ts=_ts_spec("ts", ts))
    summary = summarise(runner_mod.run_download(AOI, outputs=["product"], output_dir=tmp_path / AOI))
    assert summary["items"]["st.product"]["status"] == "downloaded"
    assert "ts.rain_daily" not in summary["items"], "an output not asked for is not in the run"
    assert summary["exit_code"] == EXIT_COMPLETE
    assert static.calls == 1 and ts.calls == 0


def test_the_time_series_of_a_request_are_named_by_its_selection(monkeypatch):
    registry = {
        "ts": _ts_spec("ts", _Loader(), abm_default_outputs=["rain_daily"]),
        "ts2": _ts_spec("ts2", _Loader(), output="other_daily"),
        "st": _static_spec("st", _Loader()),
    }
    names = runner_mod.time_series_requested
    assert names(registry, None, ["product"]) == []
    assert names(registry, ["st"], None) == []
    assert names(registry, ["ts2"], None) == ["ts2.other_daily"]
    assert names(registry, None, None) == ["ts.rain_daily", "ts2.other_daily", "lc_class_fractions_100m"]
    assert names(registry, None, ["rain_daily"]) == ["ts.rain_daily"]
    assert names(registry, ["ts"], None) == ["ts.rain_daily"]
    assert names(registry, ["lc_class_fractions_100m"], None) == ["lc_class_fractions_100m"]


def test_the_summary_has_no_not_requested_status():
    summary = summarise({"st": {"status": "ok", "outputs": {"a": {"status": "downloaded"}}}})
    assert set(summary["counts"]) == {"downloaded", "present", "failed"}
    assert summarise({"x": {"status": "ok", "outputs": {"a": {"status": "not_requested"}}}})["exit_code"] == EXIT_FAILED


def test_an_unknown_dataset_is_a_failure(tmp_path, monkeypatch, no_credentials):
    _use(monkeypatch, st=_static_spec("st", _Loader()))
    summary = summarise(runner_mod.run_download(AOI, datasets=["nope"], output_dir=tmp_path / AOI))
    assert summary["items"]["nope"]["status"] == "failed"
    assert summary["exit_code"] == EXIT_FAILED


def test_a_dataset_with_its_own_variables_is_a_valid_daily_product(tmp_path, monkeypatch, no_credentials):
    """dynamic_world returns one variable per land-cover class, none named after the output: it is a valid product."""
    fractions = xr.Dataset(
        {name: (("time", "y", "x"), np.full((1, 3, 3), 0.25, np.float32))
         for name in ("lc_built", "lc_wetland", "lc_crop", "lc_open_plus_water")},
        coords={"time": np.array(["2024-01-01"], dtype="datetime64[D]")},
    )
    spec = DownloaderSpec(
        name="dynamic_world", description="d", requires_auth=[],
        outputs={"class_fractions": _Loader(result=fractions)}, manifest_keys={"class_fractions": "dw_class_fractions"},
        module_name="dynamic_world", is_time_series=True, formats={"class_fractions": "daily"},
    )
    _use(monkeypatch, dynamic_world=spec)
    summary = summarise(runner_mod.run_download(AOI, years=[2024], output_dir=tmp_path / AOI))
    # the other item of a run with years, the 100 m artefact, needs the credentials this test does not have
    assert summary["items"]["dynamic_world.class_fractions"]["status"] == "downloaded"


def test_an_empty_product_names_the_missing_credential_not_only_the_validation(tmp_path, monkeypatch, no_credentials):
    """The Earth Engine defect: a loader that yields a product without its variable, with the gate passed.

    The product is invalid after writing; the failure must say the credentials are missing, not only that
    the validation failed.
    """
    empty = _Loader(result=xr.Dataset(coords={"time": np.array(["2024-01-01"], dtype="datetime64[D]")}))   # no data variable
    spec = DownloaderSpec(
        name="dynamic_world", description="d", requires_auth=["earthengine"],
        outputs={"class_fractions": empty}, manifest_keys={"class_fractions": "dw_class_fractions"},
        module_name="dynamic_world", is_time_series=True, formats={"class_fractions": "daily"},
    )
    _use(monkeypatch, dynamic_world=spec)
    monkeypatch.setattr(runner_mod, "_missing_credentials", lambda s: None)  # the gate is passed
    summary = summarise(runner_mod.run_download(AOI, years=[2024], output_dir=tmp_path / AOI))
    item = summary["items"]["dynamic_world.class_fractions"]
    assert item["status"] == "failed"
    assert "credenciales de Earth Engine ausentes" in item["reason"]
    assert "salió vacío" in item["reason"]
    assert summary["exit_code"] == EXIT_FAILED


def test_the_100m_artefact_without_credentials_is_a_failure_naming_it(tmp_path, monkeypatch, no_credentials):
    _use(monkeypatch, x=_static_spec("x", _Loader()))
    result = runner_mod.run_download(AOI, datasets=["lc_class_fractions_100m"], years=[2024], output_dir=tmp_path / AOI)
    summary = summarise(result)
    item = summary["items"]["lc_class_fractions_100m"]
    assert item["status"] == "failed"
    assert "credenciales de Earth Engine ausentes" in item["reason"]
    assert summary["exit_code"] == EXIT_FAILED


def test_the_summary_counts_and_status_follow_the_exit_codes():
    complete = summarise({"st": {"status": "ok", "outputs": {"a": {"status": "downloaded"},
                                                              "b": {"status": "present"}}}})
    assert (complete["status"], complete["exit_code"]) == ("complete", 0)
    assert complete["counts"]["downloaded"] == 1 and complete["counts"]["present"] == 1
    failed = summarise({"ee": {"status": "error", "outputs": {"a": {"status": "failed", "reason": "auth"}}}})
    assert (failed["status"], failed["exit_code"]) == ("failed", 4)
    assert failed["items"]["ee.a"] == {"status": "failed", "reason": "auth"}
    mixed = summarise({"ee": {"status": "error", "outputs": {"a": {"status": "failed"}}},
                       "x": {"status": "error", "reason": "boom"}})
    assert (mixed["status"], mixed["exit_code"]) == ("failed", 4)
    assert mixed["counts"]["failed"] == 2


def test_the_artefacts_skipped_report_is_a_failure_with_its_reason():
    skipped = summarise({"lc_class_fractions_100m": {"status": "skipped", "reason": "auth missing: credenciales de Earth Engine ausentes (earthengine authenticate)"}})
    assert (skipped["status"], skipped["exit_code"]) == ("failed", EXIT_FAILED)
    assert "credenciales de Earth Engine ausentes" in skipped["items"]["lc_class_fractions_100m"]["reason"]


def test_the_retired_omitted_status_is_a_failure():
    """'omitted' and 'skipped' are not outcomes any more: an output that reports them has not been obtained."""
    retired = summarise({"ee": {"status": "skipped", "outputs": {"a": {"status": "omitted", "reason": "auth"}}}})
    assert (retired["status"], retired["exit_code"]) == ("failed", EXIT_FAILED)
    assert retired["items"]["ee.a"]["status"] == "failed"


def test_the_ingest_refuses_a_missing_artefact_and_says_to_run_the_download(tmp_path):
    """Ingest and the ABM do not download: without the artefact they refuse, naming it and the download."""
    from mal_core.download.catalog import INGEST_ARTIFACTS  # noqa: F401 - the table the refusal is about
    from mal_core.download.lc_class_100m import ARTEFACT_KEY, require_lc_artefact

    with pytest.raises(FileNotFoundError) as err:
        require_lc_artefact(AOI, tmp_path)
    message = str(err.value)
    assert ARTEFACT_KEY in message
    assert "download" in message


# --- the command ------------------------------------------------------------------------------

def test_the_command_exits_with_the_summary_code_and_prints_the_summary_last(tmp_path, monkeypatch):
    import mal_core.download as download_pkg
    from mal_core.cli import app

    monkeypatch.setattr(download_pkg, "run_download", lambda **kw: {
        "ee": {"status": "error", "reason": "x", "outputs": {"p": {"status": "failed", "reason": "credenciales de Earth Engine ausentes"}}},
    })
    result = CliRunner().invoke(app, ["download", "--aoi", AOI, "--output-dir", str(tmp_path)])
    assert result.exit_code == EXIT_FAILED, result.output
    last = result.output.strip().splitlines()[-1]
    assert last.startswith(SUMMARY_MARKER + " ")
    payload = json.loads(last[len(SUMMARY_MARKER) + 1:])
    assert payload["status"] == "failed" and payload["exit_code"] == EXIT_FAILED
    assert payload["items"]["ee.p"]["reason"] == "credenciales de Earth Engine ausentes"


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


def test_the_command_refuses_a_time_series_without_years_with_exit_two_before_any_download(tmp_path, monkeypatch, no_credentials):
    from mal_core.cli import app

    loader = _Loader(result=_daily_result())
    _use(monkeypatch, ts=_ts_spec("ts", loader))
    result = CliRunner().invoke(app, ["download", "--aoi", AOI, "--datasets", "ts", "--output-dir", str(tmp_path)])
    assert result.exit_code == 2, result.output
    assert "--years is required" in result.output
    assert f"malariasim download --aoi {AOI} --years 2024" in result.output
    assert loader.calls == 0
    assert not (tmp_path / AOI).exists()
    assert SUMMARY_MARKER not in result.output, "no run, so no summary"


def test_the_command_refuses_the_default_profile_without_years(tmp_path, monkeypatch, no_credentials):
    from mal_core.cli import app

    loader = _Loader(result=_daily_result())
    _use(monkeypatch, ts=_ts_spec("ts", loader, abm_default_outputs=["rain_daily"]))
    result = CliRunner().invoke(app, ["download", "--aoi", AOI, "--output-dir", str(tmp_path)])
    assert result.exit_code == 2, result.output
    assert "--years" in result.output and loader.calls == 0


def test_the_command_downloads_static_outputs_without_years(tmp_path, monkeypatch, no_credentials):
    from mal_core.cli import app

    static = _Loader()
    _use(monkeypatch, st=_static_spec("st", static))
    result = CliRunner().invoke(app, ["download", "--aoi", AOI, "--datasets", "st", "--output-dir", str(tmp_path)])
    assert result.exit_code == EXIT_COMPLETE, result.output
    assert static.calls == 1


def test_the_command_with_years_downloads_the_time_series(tmp_path, monkeypatch, no_credentials):
    from mal_core.cli import app

    loader = _Loader(result=_daily_result())
    _use(monkeypatch, ts=_ts_spec("ts", loader))
    result = CliRunner().invoke(app, ["download", "--aoi", AOI, "--datasets", "ts", "--years", "2024",
                                      "--output-dir", str(tmp_path)])
    assert result.exit_code == EXIT_COMPLETE, result.output
    assert loader.calls == 1
    assert json.loads(result.output.strip().splitlines()[-1].split(" ", 1)[1])["status"] == "complete"
