"""The ingest stage reads what the download stage wrote (manifest), nothing else."""
from __future__ import annotations

import json

import numpy as np
import pytest
import rasterio
import xarray as xr
from rasterio.transform import from_origin

from mal_core.download.registry import discover_downloaders
from mal_core.ingest._shared import downloaded_years
from mal_core.ingest.hosts import HOST_INPUT_KEYS, _downloaded_raster


def _manifest(tmp_path, datasets):
    (tmp_path / "manifest.json").write_text(json.dumps({"aoi": "t", "datasets": datasets}))


def test_downloaded_years_follow_the_manifest_period_and_need_a_download(tmp_path):
    _manifest(tmp_path, {"era5_air_temp_daily": {
        "files": {"era5_air_temp_daily": "x.nc"}, "period": {"start": "2024-11-01", "end": "2025-02-28"}}})
    assert downloaded_years("t", tmp_path) == [2024, 2025]
    never = tmp_path / "never_downloaded"
    never.mkdir()
    _manifest(never, {})
    with pytest.raises(FileNotFoundError, match="malariasim download"):
        downloaded_years("t", never)


def test_host_raster_is_read_from_the_manifest_and_a_missing_key_is_an_error(tmp_path):
    path = tmp_path / "t_population.tif"
    with rasterio.open(path, "w", driver="GTiff", height=2, width=3, count=1, dtype="float32",
                       crs="EPSG:4326", transform=from_origin(0, 2, 1, 1), nodata=-9999.0) as dst:
        dst.write(np.arange(6, dtype="float32").reshape(2, 3), 1)
    _manifest(tmp_path, {"worldpop": {"files": {"worldpop": path.name}}})
    da = _downloaded_raster("t", HOST_INPUT_KEYS["human"], tmp_path, required=True)
    assert da.shape == (2, 3) and float(da.sum()) == 15.0
    with pytest.raises(FileNotFoundError, match="not in the manifest"):
        _downloaded_raster("t", HOST_INPUT_KEYS["urban_class"], tmp_path, required=True)
    assert _downloaded_raster("t", HOST_INPUT_KEYS["urban_class"], tmp_path, required=False) is None


def test_modis_is_not_in_the_default_profile():
    assert discover_downloaders()["modis"].abm_default_outputs == []


def test_wind_loader_returns_only_the_requested_months(tmp_path, monkeypatch):
    import pandas as pd
    from mal_commonlib.data.loaders import era5

    t = pd.date_range("2024-01-01", "2024-04-30", freq="6h")
    full = xr.Dataset({"u100": ("valid_time", np.zeros(len(t)))}, coords={"valid_time": t})
    full.to_netcdf(tmp_path / "wind_6hourly_2024.nc")
    out = era5.load_era5_wind_6hourly(None, years=[2024], months=[1, 2], cache_dir=tmp_path)
    assert {int(m) for m in out.valid_time.dt.month.values} == {1, 2}
