# SPDX-License-Identifier: MIT
"""Driver helpers of the scenarios DA14-DA16 (plan mal-ui-datos, section 2, addition of 2026-12-18): the application
runs its embedded Python and keeps its data in a folder of the user.

They work on the driver of the application (`w.ui`, real_ui.py) and add nothing to it: the helpers of the earlier
scenarios stay as they are. The embedded Python exists only in an installed application (the bundle staged by
mal-ui/release/stage-python.sh); the Linux container does not have one yet (mal-ui/README.md, section Release).
"""
import json
from pathlib import Path

import data_fixtures


def user_data_root(ui) -> str:
    """The data root of an installed application: a folder of the user (`<app data>/data`), empty at the start."""
    root = Path(ui.scratch_folder("app-data")) / "data"
    root.mkdir(parents=True, exist_ok=True)
    return str(root)


def seed_present_region_in(root: str, region: str) -> None:
    """The region's product already on disk in `root`, registered in its manifest (as an earlier download leaves it).
    `data_fixtures.seed_present_region` takes the workspace folder, whose data folder is `<workspace>/data`."""
    data_fixtures.seed_present_region(Path(root).parent, region)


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
