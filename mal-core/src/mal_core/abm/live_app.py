"""``malariasim abm --live``: open the live app (mal-ui) with its launch form pre-filled.

The flags of ``abm`` that the user typed become the launch options of the app: the keys of its form (contract section 5
of ``mal-ui/docs/ui-contract.md``). The app receives them as ``--options <json>`` and only fills the form; nothing runs
until the user presses launch. Nothing here runs a batch simulation.
"""
from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

APP_ENV_VAR = "MAL_UI_APP_BIN"
# the parameters of `abm` that are not launch options (the live switches themselves)
NOT_LAUNCH_OPTIONS = frozenset({"live", "live_app", "print_engine_config", "print_option_rules"})
# the parameters whose launch option has another name (every other flag has the same name, in snake_case)
LAUNCH_OPTION_OF = {"aoi": "region"}
# the repository's runner of the app: mal-core/src/mal_core/abm/live_app.py -> repository root
REPO_RUN_APP = Path(__file__).resolve().parents[4] / "mal-ui" / "run-app.sh"


class LiveAppNotFound(Exception):
    """No live app can be opened; the message says how to provide one."""


def live_options(given: Mapping[str, Any]) -> dict[str, Any]:
    """The launch options of the parameters the user typed (``given``: parameter name -> value).

    A parameter that is not given is not sent: the form keeps its own default for it. ``--gif`` with or without a path
    means "gif on" (the app refuses it live, naming the option). Paths become strings, ``None`` is not given.
    """
    options: dict[str, Any] = {}
    for param, value in given.items():
        if param in NOT_LAUNCH_OPTIONS or value is None:
            continue
        key = LAUNCH_OPTION_OF.get(param, param)
        if param == "gif":
            options[key] = True
        elif isinstance(value, Path):
            options[key] = str(value)
        else:
            options[key] = value
    return options


def _command_for(path: Path) -> list[str]:
    return ["/bin/bash", str(path)] if path.suffix == ".sh" else [str(path)]


def resolve_live_app(live_app: Path | None, env: Mapping[str, str], repo_run_app: Path | None = None) -> list[str]:
    """The command that opens the app, by this order: ``--live-app``, ``MAL_UI_APP_BIN``, the repository's run-app.sh.

    A ``.sh`` path is run with bash; the app itself is a binary. Raises ``LiveAppNotFound`` with the instruction to
    build the app when none of the three exists.
    """
    if live_app is not None:
        if not live_app.is_file():
            raise LiveAppNotFound(f"--live-app {live_app} does not exist")
        return _command_for(live_app)
    from_env = env.get(APP_ENV_VAR, "")
    if from_env:
        if not Path(from_env).is_file():
            raise LiveAppNotFound(f"{APP_ENV_VAR}={from_env} does not exist")
        return _command_for(Path(from_env))
    repo_run_app = REPO_RUN_APP if repo_run_app is None else repo_run_app
    if repo_run_app.is_file():
        return _command_for(repo_run_app)
    raise LiveAppNotFound(
        "no live app to open. Build it with `mal-ui/run-app.sh --build-only` (macOS, from the repository root), "
        f"then pass --live-app <path to the mal-ui binary>, or set {APP_ENV_VAR}."
    )


def open_live_app(command: list[str], options: dict[str, Any]) -> int:
    """Run the app in the foreground with the options as ``--options <json>``; returns its exit code.

    The call returns when the app's window is closed.
    """
    payload = json.dumps(options, sort_keys=True)
    return subprocess.run([*command, "--options", payload], check=False).returncode
