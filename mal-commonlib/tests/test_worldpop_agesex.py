"""Tests of the WorldPop age-sex loader (fraction of men per cell).

Plan individualization-paso-2d, section 4.6 (D-10, D-13 A). Synthetic
rasters only: the ~1.3 GB of the real product is never downloaded.
"""
from __future__ import annotations

import pathlib

import numpy as np
import pytest
import rasterio
import xarray as xr
from rasterio.transform import from_bounds

from mal_commonlib.aoi import AOI
from mal_commonlib.data.host_utils import build_host_static_nc
from mal_commonlib.data.loaders import worldpop_agesex as wa

NODATA = -9999.0


def _aoi() -> AOI:
    return AOI.from_bbox(-1.0, 6.0, 0.0, 7.0, "EPSG:4326", "test-sex", 1000, iso3="GHA")


def _write_tif(path: pathlib.Path, arr: np.ndarray) -> None:
    h, w = arr.shape
    with rasterio.open(
        str(path), "w", driver="GTiff", dtype="float32", width=w, height=h, count=1,
        crs="EPSG:4326", transform=from_bounds(-1.0, 6.0, 0.0, 7.0, w, h), nodata=NODATA,
    ) as dst:
        dst.write(arr.astype(np.float32), 1)


def _fake_download(rasters: dict[tuple[str, int], np.ndarray]):
    """A `_download_to` that writes the synthetic raster of the file asked for."""
    asked: list[str] = []

    def _download(url, dest, **kwargs):
        asked.append(url)
        # .../{iso3}_{sex}_{age}_{year}_CN_100m_R2024B_v1.tif
        stem = pathlib.Path(url).name.split("_")
        sex, age = stem[1], int(stem[2])
        dest.parent.mkdir(parents=True, exist_ok=True)
        _write_tif(dest, rasters[(sex, age)])
        return dest

    return _download, asked


def _rasters(male_per_pixel: float, female_per_pixel: float, *, size: int = 400):
    # 400 px over 1 deg (~280 m): finer than the 1 km AOI cells, like WorldPop's 100 m.
    """Every age group gets the same per-pixel counts: 20 groups x value."""
    rasters = {}
    for age in wa.AGE_GROUPS:
        rasters[("m", age)] = np.full((size, size), male_per_pixel, dtype=np.float32)
        rasters[("f", age)] = np.full((size, size), female_per_pixel, dtype=np.float32)
    return rasters


def test_age_groups_and_url_follow_the_r2024b_layout():
    assert len(wa.AGE_GROUPS) == 20
    assert wa.AGE_GROUPS[:4] == (0, 1, 5, 10) and wa.AGE_GROUPS[-1] == 90
    assert len(wa.AGE_GROUPS) * len(wa.SEXES) == 40   # the ~40 rasters of Ghana
    assert wa._resolve_url(2020, "GHA", "f", 0) == (
        "https://data.worldpop.org/GIS/AgeSex_structures/Global_2015_2030/R2024B/"
        "2020/GHA/v1/100m/constrained/gha_f_00_2020_CN_100m_R2024B_v1.tif")
    assert wa._resolve_url(2020, "gha", "m", 90).endswith(
        "/gha_m_90_2020_CN_100m_R2024B_v1.tif")


@pytest.mark.parametrize("kwargs", [
    {"year": 2014, "sex": "f", "age": 0},
    {"year": 2031, "sex": "f", "age": 0},
    {"year": 2020, "sex": "t", "age": 0},
    {"year": 2020, "sex": "f", "age": 3},
])
def test_resolve_url_rejects_bad_arguments(kwargs):
    with pytest.raises(ValueError):
        wa._resolve_url(kwargs["year"], "GHA", kwargs["sex"], kwargs["age"])


def test_male_fraction_from_sums():
    male = np.array([[3.0, 0.0, 1.0]])
    female = np.array([[7.0, 0.0, 0.0]])
    out = wa.male_fraction_from_sums(male, female)
    assert out.dtype == np.float32
    assert out[0, 0] == pytest.approx(0.3)
    assert out[0, 1] == np.float32(wa._OUT_NODATA)     # nobody: NoData
    assert out[0, 2] == pytest.approx(1.0)


def test_loader_computes_men_over_people_on_the_aoi_grid(tmp_path, monkeypatch):
    # 3 men for 7 women in every age group => 0.3, whatever the aggregation.
    download, asked = _fake_download(_rasters(3.0, 7.0))
    monkeypatch.setattr(wa, "_download_to", download)
    aoi = _aoi()
    da = wa.load_worldpop_male_fraction(aoi, cache_dir=tmp_path / "cache")
    assert isinstance(da, xr.DataArray) and da.dtype == np.float32
    assert da.dims == ("y", "x")
    assert da.shape == tuple(aoi.cells_per_side())
    valid = da.values != wa._OUT_NODATA
    assert valid.all()
    np.testing.assert_allclose(da.values, 0.3, atol=1e-6)
    assert da.name == "worldpop_male_fraction"
    assert len(asked) == 40 and len(set(asked)) == 40
    assert all("/R2024B/2020/GHA/v1/100m/constrained/" in u for u in asked)


def test_the_fraction_is_per_cell_not_national(tmp_path, monkeypatch):
    # Left half of the raster: 60 % men; right half: 40 % men.
    rasters = {}
    for age in wa.AGE_GROUPS:
        m = np.empty((400, 400), np.float32)
        f = np.empty((400, 400), np.float32)
        m[:, :200], f[:, :200] = 6.0, 4.0
        m[:, 200:], f[:, 200:] = 4.0, 6.0
        rasters[("m", age)], rasters[("f", age)] = m, f
    download, _ = _fake_download(rasters)
    monkeypatch.setattr(wa, "_download_to", download)
    da = wa.load_worldpop_male_fraction(_aoi(), cache_dir=tmp_path / "cache")
    w = da.shape[1]
    np.testing.assert_allclose(da.values[:, : w // 2 - 1], 0.6, atol=1e-5)
    np.testing.assert_allclose(da.values[:, w // 2 + 1:], 0.4, atol=1e-5)


def test_cells_without_people_are_nodata(tmp_path, monkeypatch):
    rasters = _rasters(1.0, 1.0)
    for key in rasters:
        rasters[key][:, :] = 0.0
        rasters[key][10:20, 10:20] = 1.0 if key[0] == "m" else 3.0
    download, _ = _fake_download(rasters)
    monkeypatch.setattr(wa, "_download_to", download)
    da = wa.load_worldpop_male_fraction(_aoi(), cache_dir=tmp_path / "cache")
    inhabited = da.values != wa._OUT_NODATA
    assert inhabited.any() and not inhabited.all()
    np.testing.assert_allclose(da.values[inhabited], 0.25, atol=1e-5)


def test_delete_sources_removes_the_rasters(tmp_path, monkeypatch):
    download, _ = _fake_download(_rasters(1.0, 1.0))
    monkeypatch.setattr(wa, "_download_to", download)
    cache = tmp_path / "cache"
    wa.load_worldpop_male_fraction(_aoi(), cache_dir=cache, delete_sources=True)
    assert list(cache.glob("*.tif")) == []


def test_iso3_is_required():
    aoi = AOI.from_bbox(-1.0, 6.0, 0.0, 7.0, "EPSG:4326", "no-iso", 1000)
    with pytest.raises(ValueError, match="iso3"):
        wa.load_worldpop_male_fraction(aoi)


def test_downloader_contract():
    dl = wa.DOWNLOADER
    assert dl["name"] == "worldpop_agesex"
    assert set(dl["outputs"]) == set(dl["manifest_keys"]) == {"male_fraction"}
    assert dl["required_for_abm"] == {"male_fraction": False}
    assert dl["is_time_series"] is False


def test_the_registry_knows_it_and_the_abm_profile_includes_it():
    from mal_core.download.registry import discover_downloaders

    spec = discover_downloaders()["worldpop_agesex"]
    assert spec.abm_default_outputs == ["male_fraction"]
    assert not (spec.required_for_abm or {}).get("male_fraction", False)
    assert "worldpop" in discover_downloaders()   # the population product stays


def test_host_static_nc_carries_human_male_fraction(tmp_path):
    h, w = 4, 5
    ones = np.ones((h, w), np.float32)
    frac = np.full((h, w), 0.3, np.float32)
    grid = {"crs": "EPSG:32630", "transform": from_bounds(0, 0, 5000, 4000, w, h),
            "height": h, "width": w}
    path = build_host_static_nc(
        human=ones, cattle=ones, goats=ones, sheep=ones,
        urban_class=np.full((h, w), 50, np.int32),
        output_path=tmp_path / "x_host_static.nc", grid_spec=grid,
        human_male_fraction=frac)
    with xr.open_dataset(path) as ds:
        assert ds["human_male_fraction"].dims == ("y", "x")
        assert ds["human_male_fraction"].dtype == np.float32
        np.testing.assert_allclose(ds["human_male_fraction"].values, 0.3)
        assert ds["human_male_fraction"].attrs["grid_mapping"] == "crs"
    # Without it the variable is simply absent (the engine fills the default).
    path2 = build_host_static_nc(
        human=ones, cattle=ones, goats=ones, sheep=ones,
        urban_class=np.full((h, w), 50, np.int32),
        output_path=tmp_path / "y_host_static.nc", grid_spec=grid)
    with xr.open_dataset(path2) as ds:
        assert "human_male_fraction" not in ds.data_vars


def test_the_ingest_writes_the_variable_and_fills_nodata(tmp_path, monkeypatch):
    """`build_host_dataset` with every loader replaced by a synthetic one."""
    from mal_core.ingest import hosts as ingest_hosts

    aoi = _aoi()
    h, w = aoi.cells_per_side()
    transform = from_bounds(*aoi.bbox, w, h)

    def _da(value, name):
        arr = np.full((h, w), value, np.float32)
        da = xr.DataArray(arr, dims=("y", "x"), name=name)
        da.rio.write_crs(aoi.crs_obj, inplace=True)
        da.rio.write_transform(transform, inplace=True)
        return da

    frac = np.full((h, w), 0.4, np.float32)
    frac[0, 0] = wa._OUT_NODATA          # a cell without people
    sex_da = _da(0.0, "worldpop_male_fraction")
    sex_da.values[:] = frac

    # The ingest reads the downloaded rasters through the manifest: replace that reader.
    keys = ingest_hosts.HOST_INPUT_KEYS
    by_key = {keys["human"]: _da(10.0, "pop"), keys["urban_class"]: _da(50.0, "smod"),
              keys["male_fraction"]: sex_da,
              **{keys[f"glw_{sp}"]: _da(1.0, "glw") for sp in ingest_hosts.LIVESTOCK_SPECIES}}
    state = {"sex_fails": False}

    def _reader(aoi_slug, key, data_dir, *, required):
        if key == keys["male_fraction"] and state["sex_fails"]:
            raise RuntimeError("offline")
        return by_key[key]

    monkeypatch.setattr(ingest_hosts, "_downloaded_raster", _reader)
    monkeypatch.setattr(ingest_hosts, "register_dataset", lambda *a, **k: None)

    out = ingest_hosts.build_host_dataset(
        aoi, output_dir=tmp_path, skip_buildings=True, skip_wildlife=True)
    with xr.open_dataset(out["nc_path"]) as ds:
        got = ds["human_male_fraction"].values
    assert got[0, 0] == pytest.approx(0.5)          # mobility.male_fraction_default
    np.testing.assert_allclose(got[1:, 1:], 0.4, atol=1e-6)
    assert out["male_fraction_filled_cells"] == 1

    # A failing loader leaves the variable out instead of breaking the ingest.
    state["sex_fails"] = True
    out2 = ingest_hosts.build_host_dataset(
        aoi, output_dir=tmp_path / "b", skip_buildings=True, skip_wildlife=True)
    with xr.open_dataset(out2["nc_path"]) as ds:
        assert "human_male_fraction" not in ds.data_vars
