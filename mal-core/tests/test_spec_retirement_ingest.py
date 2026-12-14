"""Checks migrated from the retired ingest specification.

The spec is gone; the facts live in the code and in this file. See
docs/plans/completed/spec-retirement-ledger.md for the row that maps
each assertion to this test.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pytest
import xarray as xr

from _habitat_fixtures import (
    write_air_temp_daily_nc,
    write_dw_fractions_nc,
    write_jrc_features_nc,
    write_rainfall_nc,
)
from mal_core.habitat.config import CONFIG
from mal_core.ingest.daily_nc import (
    NODATA_SENTINEL,
    build_daily_env_nc,
)

INGEST_SRC = Path(__file__).resolve().parents[1] / "src" / "mal_core" / "ingest"


def test_nodata_sentinel_is_the_configured_value():
    assert NODATA_SENTINEL == float(CONFIG["ingest"]["nodata_sentinel"])
    assert NODATA_SENTINEL == -9999.0


# ---------------------------------------------------------------------------
# INV-7..INV-10 / INV-21: the env NetCDF
# ---------------------------------------------------------------------------

def _inputs(tmp_path, write_manifest, *, times, jrc=None):
    write_rainfall_nc(tmp_path / "ghana_rainfall_daily_2024_2025_daily.nc", times)
    write_air_temp_daily_nc(tmp_path / "ghana_air_temp_daily_2024_2025_daily.nc", times)
    write_jrc_features_nc(
        tmp_path / "ghana_habitat_features.nc",
        jrc if jrc is not None else [[0.4, 0.0], [0.0, 0.2]],
    )
    write_dw_fractions_nc(tmp_path / "ghana_class_fractions.nc")
    write_manifest(tmp_path, {
        "chirps_rainfall_daily": "ghana_rainfall_daily_2024_2025_daily.nc",
        "era5_air_temp_daily": "ghana_air_temp_daily_2024_2025_daily.nc",
        "jrc_habitat_features": "ghana_habitat_features.nc",
        "dw_class_fractions": "ghana_class_fractions.nc",
    })


def test_env_nc_follows_the_pinned_contract_variables_and_encoding(tmp_path, write_manifest):
    """One build checks: CF-1.8 and the pinned contract/generator attributes, the pinned variable set,
    2-D float32 statics never broadcast over time, float32 forcings, zlib level 4 on rainfall."""
    times = np.arange(np.datetime64("2024-06-01"), np.datetime64("2024-06-04"))
    _inputs(tmp_path, write_manifest, times=times)
    result = build_daily_env_nc("ghana", tmp_path)
    with xr.open_dataset(result["env_path"]) as ds:
        assert ds.attrs.get("Conventions") == "CF-1.8"
        assert ds.attrs.get("contract_version") == "3.0"
        assert ds.attrs.get("generator_version") == "proxy-habitat-v1-0.1.0"
        assert set(ds.data_vars) == {
            "rainfall", "air_temp_c", "jrc_persistent",
            "lc_built", "lc_wetland", "lc_open_plus_water", "lc_crop",
        }
        for var in ("jrc_persistent", "lc_built", "lc_wetland", "lc_open_plus_water", "lc_crop"):
            assert ds[var].dims == ("y", "x"), f"{var} was broadcast over time"
            assert ds[var].dtype == np.float32
        assert ds["rainfall"].dtype == np.float32 and ds["air_temp_c"].dtype == np.float32
        assert ds["rainfall"].encoding.get("zlib") is True
        assert ds["rainfall"].encoding.get("complevel") == 4


def test_env_nc_spans_every_rainfall_day_and_takes_the_regional_name(tmp_path, write_manifest):
    """400 daily steps from 2024-01-01: the time axis covers every day; the name is <aoi>_regional_<y0>_<y1>_env.nc."""
    times = np.arange(np.datetime64("2024-01-01"), np.datetime64("2024-01-01")
                      + np.timedelta64(400, "D"))
    _inputs(tmp_path, write_manifest, times=times)
    result = build_daily_env_nc("ghana", tmp_path)
    with xr.open_dataset(result["env_path"]) as ds:
        assert ds.sizes["time"] == len(times) >= 365
    assert Path(result["env_path"]).name == "ghana_regional_2024_2025_env.nc"
    assert re.fullmatch(r"[a-z0-9-]+_regional_\d{4}_\d{4}_env\.nc", Path(result["env_path"]).name)


def test_env_nc_requires_air_temperature_for_every_rainfall_day(tmp_path, write_manifest):
    """The daily air temperature NC must cover the whole rainfall period."""
    rainfall_times = np.arange(np.datetime64("2024-06-01"), np.datetime64("2024-06-04"))
    temp_times = np.arange(np.datetime64("2024-06-01"), np.datetime64("2024-06-03"))
    write_rainfall_nc(tmp_path / "ghana_rainfall_daily_2024_2025_daily.nc",
                      rainfall_times)
    write_air_temp_daily_nc(tmp_path / "ghana_air_temp_daily_2024_2025_daily.nc",
                            temp_times)
    write_jrc_features_nc(tmp_path / "ghana_habitat_features.nc",
                          [[0.4, 0.0], [0.0, 0.2]])
    write_dw_fractions_nc(tmp_path / "ghana_class_fractions.nc")
    write_manifest(tmp_path, {
        "chirps_rainfall_daily": "ghana_rainfall_daily_2024_2025_daily.nc",
        "era5_air_temp_daily": "ghana_air_temp_daily_2024_2025_daily.nc",
        "jrc_habitat_features": "ghana_habitat_features.nc",
        "dw_class_fractions": "ghana_class_fractions.nc",
    })
    with pytest.raises(Exception):
        build_daily_env_nc("ghana", tmp_path)


# ---------------------------------------------------------------------------
# INV-13, INV-14, INV-17: the host builder's constants and the ingest source contract
# ---------------------------------------------------------------------------

def test_host_builder_pins_its_reclassification_fallbacks_and_variables_and_never_calls_the_runner():
    """Source contract of hosts.py: GHSL reclassification, fallback constants, the nine host variables,
    and no call to the download runner from the ingest package. (The behavioural no-network property is
    the offline guard of the acceptance suite; this is the cheap static check of the same rule.)"""
    source = (INGEST_SRC / "hosts.py").read_text(encoding="utf-8")
    assert "urban_class == 30" in source          # 30 -> 30 (urban)
    assert "(urban_class >= 20) & (urban_class < 30)" in source  # 20-29 -> 50
    assert "(urban_class >= 0) & (urban_class < 20)" in source   # 0-19 -> 20
    assert "np.full((h, w), 50, dtype=np.int32)" in source       # fallback: rural
    assert "np.where(urban_class == 30, 0.6, 0.1)" in source      # building fraction
    assert "np.full((h, w), 0.3, dtype=np.float32)" in source    # wildlife proxy
    for var in ("human", "cattle", "goats", "sheep", "pigs", "chickens",
                "urban_class", "building_fraction", "wildlife_host_proxy"):
        assert f'"{var}"' in source, f"{var} is not declared by the host builder"
    for path in INGEST_SRC.glob("*.py"):
        assert "run_download" not in path.read_text(encoding="utf-8"), f"{path.name} must not download"
