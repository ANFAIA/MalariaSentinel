# SPDX-License-Identifier: MIT
"""Driver helpers of the scenarios DA14-DA16 (plan mal-ui-datos, section 2, addition of 2026-12-18): the application
runs its embedded Python and keeps its data in a folder of the user.

They work on the driver of the application (`w.ui`, real_ui.py) and add nothing to it: the helpers of the earlier
scenarios stay as they are. The embedded Python exists only in an installed application (the bundle staged by
mal-ui/release/stage-python.sh); the Linux container does not have one yet (mal-ui/README.md, section Release).
"""
import json
import os
import shutil
from pathlib import Path


def user_data_root(ui) -> str:
    """The data root of an installed application: a folder of the user (`<app data>/data`), empty at the start."""
    root = Path(ui.scratch_folder("app-data")) / "data"
    root.mkdir(parents=True, exist_ok=True)
    return str(root)


def seed_present_region_in(root: str, region: str) -> None:
    """The region's data already present and valid in `root` (DA14-DA16: "present and valid in the data folder of the
    user"): a copy of the region's folder of the real data (MAL_UI_DATA_SRC, the `/data` mount of the container), with its
    manifest and every file the manifest registers. Nothing is downloaded: the download finds every file present."""
    src = Path(os.environ.get("MAL_UI_DATA_SRC", "/data")) / region
    if not (src / "manifest.json").is_file():
        raise FileNotFoundError(f"the region {region} is not in the real data ({src}): no valid data to seed")
    dest = Path(root) / region
    shutil.copytree(src, dest, symlinks=False, dirs_exist_ok=True)



def region_ready_in(root: str, region: str) -> bool:
    """The region's manifest is in `root/<region>` and every file it registers is on disk."""
    folder = Path(root) / region
    manifest = folder / "manifest.json"
    if not manifest.is_file():
        return False
    files = []
    for entry in json.loads(manifest.read_text()).get("datasets", {}).values():
        files.extend((entry.get("files") or {}).values())
    return bool(files) and all((folder / name).is_file() for name in files)


def app_default_data_root(region: str) -> Path:
    """The default data root of the installed application (`<app data>/data`, Linux: $XDG_DATA_HOME/org.anfaia.malui)."""
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "org.anfaia.malui" / "data"


def ensure_region_for_default_root(region: str) -> None:
    """The region's data in the application's default data root, copied once from the persistent cache of the real data
    (MAL_UI_DATA_SRC, the host's ~/.cache/malariasentinel/data mounted read-only at /data). The cache is filled on the host
    (`malariasim download --aoi <region> --years 2024,2025 --output-dir <cache>`), where the credentials are: the container
    does not download. Scenarios whose Given names no data (DA15) get the region this way."""
    src = Path(os.environ.get("MAL_UI_DATA_SRC", "/data")) / region
    if not (src / "manifest.json").is_file():
        raise FileNotFoundError(
            f"the region {region} is not in the persistent cache ({src}): fill it on the host with "
            f"`malariasim download --aoi {region} --years 2024,2025 --output-dir <cache>`")
    dest = app_default_data_root(region) / region
    if not (dest / "manifest.json").is_file():
        shutil.copytree(src, dest, symlinks=False, dirs_exist_ok=True)
