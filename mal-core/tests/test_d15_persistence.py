"""D15 long-horizon persistence reads the contract-5.0 artifacts.

The state COG has one band (``adult_cell_count``, band 1) and the aquatic
JSON carries ``total_aquatic`` and ``top_pools``. The expansion sub-score
counts occupied cells in the COG only.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_bounds

from mal_core.scoring.scorers.base import NODATA
from mal_core.scoring.scorers.d15_persistence import LongHorizonPersistenceScorer


def _write_cog(path: Path, grid: np.ndarray) -> None:
    """One-band state COG, as written by the ABM under contract 5.0."""
    h, w = grid.shape
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=h,
        width=w,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=from_bounds(-1.5, 4.5, 1.5, 11.5, w, h),
        nodata=NODATA,
    ) as dst:
        dst.write(grid.astype(np.float32), 1)


def _write_aquatic(run_dir: Path, day: int, total: int, top_pools: list[dict]) -> None:
    payload = {
        "day": day,
        "total_aquatic": total,
        "by_stage": {"egg": 0, "larva": total, "pupa": 0},
        "top_pools": top_pools,
    }
    (run_dir / f"scen_day{day:03d}_aquatic.json").write_text(json.dumps(payload))


def _occupied_grid(n_occupied: int, shape: tuple[int, int] = (4, 4)) -> np.ndarray:
    grid = np.zeros(shape, dtype=np.float32)
    grid.flat[:n_occupied] = 1.0
    return grid


def test_healthy_run_scores_one_from_cog_band_one(tmp_path: Path) -> None:
    _write_aquatic(tmp_path, 30, 100, [{"pool_id": 1, "count": 100}])
    _write_aquatic(tmp_path, 60, 120, [{"pool_id": 1, "count": 120}])
    _write_aquatic(tmp_path, 90, 100, [{"pool_id": 1, "count": 100}])
    _write_cog(tmp_path / "scen_day030.tif", _occupied_grid(4))
    _write_cog(tmp_path / "scen_day090.tif", _occupied_grid(4))

    result = LongHorizonPersistenceScorer().score(tmp_path, {})

    assert result.status == "ok"
    assert result.score == 1.0
    assert result.diagnostics["sub_scores"]["expansion"] == 1.0


def test_shrinking_occupied_area_lowers_expansion(tmp_path: Path) -> None:
    _write_aquatic(tmp_path, 30, 100, [])
    _write_aquatic(tmp_path, 90, 100, [])
    _write_cog(tmp_path / "scen_day030.tif", _occupied_grid(10))
    _write_cog(tmp_path / "scen_day090.tif", _occupied_grid(1))

    result = LongHorizonPersistenceScorer().score(tmp_path, {})

    # 1/10 of the base area is half of the 20% target: expansion = 0.5.
    assert result.diagnostics["sub_scores"]["expansion"] == 0.5
    assert result.score == round(0.5 ** (1 / 3), 4)


def test_top_pools_are_not_occupancy_without_a_cog(tmp_path: Path) -> None:
    """Without a readable COG there is no occupancy measure: expansion is 0.

    The aquatic JSON's pool list (capped at 10 entries) must not stand in
    for the occupied-cell count.
    """
    many_pools = [{"pool_id": i, "count": 5} for i in range(10)]
    for day, total in ((30, 100), (90, 100)):
        _write_aquatic(tmp_path, day, total, many_pools)

    result = LongHorizonPersistenceScorer().score(tmp_path, {})

    assert result.diagnostics["sub_scores"]["expansion"] == 0.0
    assert result.score == 0.0


def test_run_without_aquatic_days_is_skipped(tmp_path: Path) -> None:
    result = LongHorizonPersistenceScorer().score(tmp_path, {})
    assert result.status == "skipped"
