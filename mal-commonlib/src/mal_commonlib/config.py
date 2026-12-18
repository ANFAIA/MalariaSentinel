"""Configuration: AOI, grid, paths, v1 parameters, randomization ranges.

This module is the single place where the legacy v1 rollout knobs live.
The shared py⇄C++ model constants have their own source of truth in
``mal-core/config/model_constants.yaml``; the AOI registry lives in
``mal_commonlib.aoi`` (``aois.yaml``).

What the module holds, and where each thing belongs:

* the repository's paths (``DATA_DIR``, ``PAPERS_DIR``, ``TERRAIN_DIR``,
  ``RUNS_DIR``) and the dataset files under ``data/``;
* the **deprecated** AOI and grid constants (``AOI_W``/``AOI_E``/
  ``AOI_S``/``AOI_N``, ``DST_CRS``, ``DST_RES``) — the SRTM DEM crop, not
  the national bbox; use ``AOI.from_slug()`` instead;
* the file names of the environment layers (``LAYER_FILES``), which the
  contract v3.0 names;
* the legacy v1 rollout knobs (``SimParams``, ``PARAM_RANGES``) — see
  the class: nothing reads them yet;
* the training constants (``PATCH``, ``STRIDE``, ``UNET_CHANNELS``,
  ``LOSS_DICE_WEIGHT``, ``LOSS_DICE_TAU``, ``PRESENCE_THRESH``).
"""
from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass, field


def _env_path(name: str, default: pathlib.Path) -> pathlib.Path:
    """The folder named by the environment variable, or the default (an installed bundle has no repository)."""
    value = os.environ.get(name, "").strip()
    return pathlib.Path(value).expanduser() if value else default


def _ensure_dir(path: pathlib.Path) -> None:
    """Creates the folder when it can: the folders of an installed bundle are read-only, so a failure is not an error."""
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass


# --- Paths ---
# MAL_DATA_ROOT: the data root (the folder that holds <aoi>/manifest.json); MAL_RUNS_DIR: the run outputs. The
# embedded Python of the app sets both (mal-ui/README.md, section Release); a checkout uses the repository's folders.
REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
DATA_DIR = _env_path("MAL_DATA_ROOT", REPO_ROOT / "data")
PAPERS_DIR = REPO_ROOT / "papers"
TERRAIN_DIR = REPO_ROOT / "terrain"
RUNS_DIR = _env_path("MAL_RUNS_DIR", REPO_ROOT / "runs")
_ensure_dir(RUNS_DIR)

# --- Datasets (under data/) ---
DATA_REGIONS = {
    "ghana_idit":   "Ghana IDIT (Univ. Ghana Medical School) — larval sampling",
    "colombia":     "Colombia (occasional Anopheles records)",
    "colombia_vl":  "Colombia VectorLink (PMI) — Pacífico colombiano, HLC + indoor/outdoor",
    "react":        "REACT (IRD) — Burkina Faso + Côte d'Ivoire, HLC + PCR + kdr",
    "guf":          "Guayana Francesa + Amapá (Institut Pasteur) — GBIF historical",
}

SRTM_DEM = TERRAIN_DIR / "srtm_maps/ghana_idit/SRTMGL1_-2.97_0.79_4.69_9.79.tif"
OCCURRENCE = DATA_DIR / "ghana_idit/occurrence.txt"
RUNS = RUNS_DIR
LAYER_DIR = RUNS / "layers"
_ensure_dir(LAYER_DIR)
STACK_CACHE = RUNS / "env_stack.npz"

# --- AOI & grid (from the SRTM DEM bounds; metres, not degrees) ---
# DEPRECATED: use AOI.from_slug("ghana") from aois.yaml instead.
# These constants are the SRTM DEM crop, not the full national bbox.
AOI_W, AOI_E = -2.966805555532119, 0.787916666690601
AOI_S, AOI_N = 4.692916666659342, 9.792361111104462
DST_CRS = "EPSG:32630"          # UTM zone 30N (Ghana)
DST_RES = 1000                  # metres (1 km working grid)

# --- Environmental layers (contract v3.0 names) ----------------------------
# Retired with pool_hydrology (plan 01 §7): water_frac / ndvi / temperature
# (annual) are gone; the M6-era parabolic suitability surfaces were never
# wired to the redesign habitat contract and are deleted with it.
LAYER_FILES = {
    "rainfall":          "rainfall_1km.tif",
    "air_temp_c":        "air_temp_c_1km.tif",
    "jrc_persistent":    "jrc_persistent_1km.tif",
    "lc_built":          "lc_built_1km.tif",
    "lc_wetland":        "lc_wetland_1km.tif",
    "lc_open_plus_water": "lc_open_plus_water_1km.tif",
    "lc_crop":           "lc_crop_1km.tif",
}

# --- Simulator v1 parameters (Stage 3) ---
# K_MAX retired (2026-10-20, plan 03-retirada-k-max): the C++ ABM uses
# the absolute per-cell habitat capacity K_ref × area × S, explicit
# seeding counts, and a separate --max-population operational guard.
WATER_THRESH = 0.10
MU = 0.20
R_MAX = 0.30
N_STEPS = 60
T_SNAP = 5
SEED_DENSITY_FRAC = 0.1


@dataclass
class SimParams:
    """The legacy v1 rollout knobs: r_max, mu and water_thresh.

    The class is declared but **nothing in the repository reads it**:
    the values the pipeline actually uses live in
    ``mal-core/config/model_constants.yaml``, and the per-rollout
    randomisation these knobs were meant for is not performed by any
    code. It is kept because it names the three legacy parameters in
    one place, not because it drives a rollout.
    """
    r_max: float = R_MAX
    mu: float = MU
    water_thresh: float = WATER_THRESH
    # The legacy temperature-scaled reproduction rate (r_of) was removed
    # here: it called a module-level helper that the retired annual
    # temperature-suitability channel took with it, so it raised NameError
    # for every caller. No caller in the repository used it.


# Randomization ranges for training rollouts (Stage 4)
PARAM_RANGES = {
    "r_max":       (0.15, 0.45),
    "mu":          (0.10, 0.22),
    "water_thresh": (0.05, 0.20),
}


# --- U-Net / training (Stage 5) ---
PATCH = 64
STRIDE = 48
UNET_CHANNELS = (8, 16, 32, 64)
LOSS_DICE_WEIGHT = 1.0
LOSS_DICE_TAU = 0.05
# Presence threshold for state bands. Contract 4.0: bands carry raw
# per-cell adult counts, so the threshold is expressed in adults
# (0.5 ⇒ any cell with >= 1 adult counts as present).
PRESENCE_THRESH = 0.5
TRAIN_EPOCHS = 8
TRAIN_LR = 1e-3
TRAIN_BATCH = 32
TRAIN_NUM_WORKERS = 0
N_ROLLOUTS = 20
VAL_SPLIT_LON = -1.0

# --- Validation (Stage 2/5) ---
AUC_N_BACKGROUND = 10_000
AUC_BOOTSTRAP = 1000
AUC_CI_TARGET = 0.65
DICE_TARGET = 0.60