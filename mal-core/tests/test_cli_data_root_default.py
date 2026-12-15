"""The data root of ``download`` and ``ingest`` defaults to the repository's data/, not to the working directory.

Before this default was ``Path("data")``, a command launched from any other directory wrote to (or read
from) ``<cwd>/data``. The test runs both commands from a temporary directory and captures the path they hand
to the stage.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from mal_core.cli import app
from mal_core.download.manifest import DATA_ROOT
from typer.testing import CliRunner


@pytest.fixture
def elsewhere(tmp_path, monkeypatch):
    """Run from a directory that has no data/ of its own."""
    other = tmp_path / "somewhere-else"
    other.mkdir()
    monkeypatch.chdir(other)
    return other


def test_the_default_data_root_is_the_repository_data_dir():
    assert DATA_ROOT.is_absolute()
    assert DATA_ROOT.name == "data"
    assert (DATA_ROOT.parent / "mal-core").is_dir()  # the repository root, not a directory of the cwd


def test_download_writes_to_the_repository_data_dir_from_another_directory(elsewhere, monkeypatch):
    import mal_core.download as download_pkg

    captured: dict = {}

    def fake_run_download(**kwargs):
        captured.update(kwargs)
        return {}

    monkeypatch.setattr(download_pkg, "run_download", fake_run_download)
    result = CliRunner().invoke(app, ["download", "--aoi", "accra-coastal-test"])

    assert result.exit_code == 0, result.output
    assert captured["output_dir"] == DATA_ROOT / "accra-coastal-test"
    assert captured["output_dir"] != elsewhere / "data" / "accra-coastal-test"


def test_ingest_reads_the_repository_data_dir_from_another_directory(elsewhere, monkeypatch):
    import mal_core.download.lc_class_100m as lc

    seen: dict = {}

    def fake_require(aoi, data_dir):
        seen["data_dir"] = Path(data_dir)
        raise FileNotFoundError("stop after the data root is resolved")

    monkeypatch.setattr(lc, "require_lc_artefact", fake_require)
    CliRunner().invoke(app, ["ingest", "--aoi", "accra-coastal-test"])

    assert seen["data_dir"] == DATA_ROOT / "accra-coastal-test"
    assert seen["data_dir"] != elsewhere / "data" / "accra-coastal-test"
