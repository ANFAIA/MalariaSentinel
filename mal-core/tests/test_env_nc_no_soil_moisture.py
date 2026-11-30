"""Plan charcas-individuales, TP section 12: the env NC written by ingest carries no
soil-moisture (nor water-table) variable. The water state of the pools comes
from rain alone."""
from __future__ import annotations

import numpy as np
import xarray as xr
from _habitat_fixtures import (
    write_air_temp_daily_nc,
    write_dw_fractions_nc,
    write_jrc_features_nc,
    write_rainfall_nc,
)

from mal_core.ingest.daily_nc import build_daily_env_nc


def test_env_nc_has_no_soil_moisture_variable(tmp_path, write_manifest):
    times = np.arange(np.datetime64("2024-06-01"), np.datetime64("2024-06-11")).astype("datetime64[D]")
    write_rainfall_nc(tmp_path / "ghana_rainfall_daily_2024_2025_daily.nc", times)
    write_air_temp_daily_nc(tmp_path / "ghana_air_temp_daily_2024_2025_daily.nc", times)
    write_jrc_features_nc(tmp_path / "ghana_habitat_features.nc", [[0.1, 0.1], [0.1, 0.1]])
    write_dw_fractions_nc(tmp_path / "ghana_class_fractions.nc")
    write_manifest(tmp_path, {
        "chirps_rainfall_daily": "ghana_rainfall_daily_2024_2025_daily.nc",
        "jrc_habitat_features": "ghana_habitat_features.nc",
        "era5_air_temp_daily": "ghana_air_temp_daily_2024_2025_daily.nc",
        "dw_class_fractions": "ghana_class_fractions.nc",
    })

    result = build_daily_env_nc("ghana", tmp_path)

    with xr.open_dataset(result["env_path"]) as ds:
        names = [str(n).lower() for n in ds.variables]
    assert "rainfall" in names
    forbidden = ("soil_moisture", "soil", "swvl", "water_table", "humidity")
    assert not [n for n in names if any(f in n for f in forbidden)], names
