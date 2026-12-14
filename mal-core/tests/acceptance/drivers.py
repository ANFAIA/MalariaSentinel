"""Layer 3 (EGM + ATDD): protocol drivers and fakes for the lc_class_fractions_100m scenarios.

Only this layer and layer 4 know the technology: the land-cover service is faked at
the loader's Earth Engine tile seam, the coastline archive at its download seam, the
credentials at the user's home folder, and the inventory is a real manifest on disk.
"""
from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

from mal_commonlib.aoi import AOI as _AOI
from mal_commonlib.data.loaders import coastline as _coast
from mal_commonlib.data.loaders import dynamic_world as _dw

AOI = "accra-coastal-test"
DW_CLASSES = 9
AOI_OBJ = _AOI.from_slug(AOI)


class ProviderFake:
    """Land-cover service: each year is one class everywhere (fraction 1.0), or unreachable."""

    def __init__(self, cache: Path):
        self.mode = "ok"               # "ok" | "unreachable"
        self.dominant: dict[int, int] = {}  # year -> class index (default water = 0)
        self.calls: list[int] = []
        self.cache = cache

    def year_tiles(self, year, window, block_degrees, cache_dir):
        self.calls.append(year)
        if self.mode == "unreachable":
            raise ConnectionError("land-cover provider unreachable (fake)")
        ix0, iy0, ix1, iy1 = window
        nx, ny = ix1 - ix0 + 1, iy1 - iy0 + 1
        frac = np.zeros((DW_CLASSES, ny, nx), dtype=np.float32)
        frac[self.dominant.get(year, 0)] = 1.0
        path = Path(cache_dir) / f"fake_dw_{year}_{ix0}_{iy0}_{nx}x{ny}.tif"
        with rasterio.open(path, "w", driver="GTiff", height=ny, width=nx, count=DW_CLASSES,
                           dtype="float32", crs="EPSG:4326",
                           transform=from_origin(ix0 * block_degrees, (iy0 + ny) * block_degrees,
                                                 block_degrees, block_degrees)) as dst:
            dst.write(frac)
        return [path], [(ix0, iy0, nx, ny)]


class CoastFake:
    """Coastline archive: a land polygon over the western half of the AOI, or unreachable."""

    def __init__(self, aoi_bbox):
        self.mode = "ok"
        self.calls = 0
        self.bbox = aoi_bbox

    def shapefile(self, cache_dir, resolution):
        self.calls += 1
        if self.mode == "unreachable":
            raise OSError("coastline source unreachable (fake)")
        west, south, east, north = self.bbox
        path = Path(cache_dir) / "fake_gshhg_land.gpkg"
        gpd.GeoDataFrame(geometry=[box(west, south, (west + east) / 2, north)], crs="EPSG:4326").to_file(
            path, driver="GPKG")
        return path


class Area:
    """The AOI's data root on disk, with its manifest and the fakes installed."""

    def __init__(self, tmp_path: Path, monkeypatch, guard=None):
        self.root = tmp_path / "data"
        self.dir = self.root / AOI
        self.dir.mkdir(parents=True)
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.cache = tmp_path / "cache"
        self.cache.mkdir()
        self.guard = guard
        monkeypatch.setenv("HOME", str(self.home))
        self.provider = ProviderFake(self.cache)
        bbox = _dw._aoi_bbox_wgs84(AOI_OBJ)
        self.coast = CoastFake(bbox)
        monkeypatch.setattr(_dw, "_year_block_fraction_tifs", self.provider.year_tiles)
        monkeypatch.setattr(_coast, "_ensure_gshhg_shapefile", self.coast.shapefile)

    # -- credentials -------------------------------------------------------
    def credentials(self, present: bool) -> None:
        path = self.home / ".config" / "earthengine" / "credentials"
        if present:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fake-token")
        elif path.exists():
            path.unlink()

    # -- inventory ---------------------------------------------------------
    @property
    def manifest_path(self) -> Path:
        return self.dir / "manifest.json"

    def datasets(self) -> dict:
        if not self.manifest_path.exists():
            return {}
        return json.loads(self.manifest_path.read_text())["datasets"]

    def write_datasets(self, datasets: dict) -> None:
        self.manifest_path.write_text(json.dumps({"aoi": AOI, "datasets": datasets}))

    def entry(self, key: str) -> dict | None:
        return self.datasets().get(key)

    @property
    def artefact(self) -> Path:
        from mal_core.download.lc_class_100m import artefact_path
        return artefact_path(AOI, self.dir)

    @property
    def mask(self) -> Path:
        from mal_core.download.lc_class_100m import mask_path
        return mask_path(AOI, self.dir)

    def seed_artefact(self, *, year: int, contract_version: str | None, counts=None) -> None:
        """A file written by the artefact writer, registered with the given contract version."""
        from mal_core.ingest.daily_nc import write_lc_class_fractions_100m
        shape = (3, 3, DW_CLASSES)
        if counts is None:
            counts = np.zeros(shape, dtype=np.uint8)
            counts[..., 0] = 100  # every block water, fully covered
        write_lc_class_fractions_100m(counts, aoi=AOI, ix0=0, iy0=0, year=year, output_dir=self.dir)
        entry = {"type": "static", "format": "nc", "required_for_abm": True, "files": {},
                 "variables": ["class_count"]}
        if contract_version is not None:
            entry["contract_version"] = contract_version
        datasets = self.datasets()
        datasets["lc_class_fractions_100m"] = entry
        self.write_datasets(datasets)

    def seed_mask(self) -> None:
        """The coastline mask already in the inventory (written by the download stage earlier)."""
        self.coast.shapefile(self.cache, "f")
        gpd.read_file(self.cache / "fake_gshhg_land.gpkg").to_file(self.mask, driver="GPKG")
        datasets = self.datasets()
        datasets["coastline_mask"] = {"type": "static", "format": "gpkg", "required_for_abm": False,
                                      "files": {}}
        self.write_datasets(datasets)

    def seed_other_inputs(self) -> None:
        """The other downloaded inputs that ingest and the ABM read (env and host grid), as local fakes."""
        import numpy as _np
        from _habitat_fixtures import (
            write_air_temp_daily_nc, write_dw_fractions_nc, write_jrc_features_nc, write_rainfall_nc,
            write_tif,
        )

        times = _np.arange(_np.datetime64("2024-06-01"), _np.datetime64("2024-06-04"))
        names = {
            "chirps_rainfall_daily": "rainfall.nc",
            "era5_air_temp_daily": "air_temp.nc",
            "jrc_habitat_features": "habitat.nc",
            "dw_class_fractions": "dw_fractions.nc",
        }
        write_rainfall_nc(self.dir / names["chirps_rainfall_daily"], times)
        write_air_temp_daily_nc(self.dir / names["era5_air_temp_daily"], times)
        write_jrc_features_nc(self.dir / names["jrc_habitat_features"], [[0.4, 0.0], [0.0, 0.2]])
        write_dw_fractions_nc(self.dir / names["dw_class_fractions"])
        datasets = self.datasets()
        for key, fname in names.items():
            datasets[key] = {"type": "time-series", "format": "nc", "files": {key: fname},
                             "required_for_abm": True}
        datasets["era5_air_temp_daily"]["period"] = {"start": "2024-06-01", "end": "2024-06-03"}
        hosts = {"worldpop": "pop.tif", "glw_cattle": "cattle.tif", "glw_goats": "goats.tif",
                 "glw_sheep": "sheep.tif", "glw_pigs": "pigs.tif", "glw_chickens": "chickens.tif",
                 "ghsl_urban": "urban.tif", "buildings": "buildings.tif", "wildlife_proxy": "wildlife.tif"}
        for key, fname in hosts.items():
            write_tif(self.dir / fname, [[1.0, 2.0], [3.0, 4.0]] if key == "worldpop" else [[1.0, 1.0], [1.0, 1.0]])
            datasets[key] = {"type": "static", "format": "tif", "files": {key: fname}}
        # The ABM also needs the outputs of ingest (env NC and host grid) registered as products.
        for key, fname in (("env", "env.nc"), ("host_static", "host_static.nc")):
            (self.dir / fname).write_bytes(b"placeholder: the ABM refusal is checked before the file is read")
            datasets[key] = {"type": "static", "format": "nc", "required_for_abm": True,
                             "files": {key: fname}}
        self.write_datasets(datasets)

    def declare_scenario(self, scenario_id: str) -> None:
        """An ABM scenario declared for the area (its definition file is a placeholder: the refusal comes first)."""
        (self.dir / "scenarios").mkdir(exist_ok=True)
        (self.dir / "scenarios" / f"{scenario_id}.json").write_text("{}")
        datasets = self.datasets()
        datasets[f"scenario:{scenario_id}"] = {"type": "static", "format": "json", "required_for_abm": False,
                                               "files": {scenario_id: f"scenarios/{scenario_id}.json"}}
        self.write_datasets(datasets)

    def recorded_year(self) -> int | None:
        from mal_core.download.lc_class_100m import _recorded_year
        return _recorded_year(self.artefact) if self.artefact.exists() else None

    def artefact_bytes(self) -> bytes | None:
        return self.artefact.read_bytes() if self.artefact.exists() else None

    def blocks_leftover(self) -> list[Path]:
        return [p for p in self.dir.rglob("*") if "partial" in p.name or p.suffix == ".tmp"]
