"""The command-line arguments of a run, built from its flags (no engine, no process).

``create_engine_cli`` of the ``mal_abm_state`` Handle takes the same argv the command line takes; this
module only turns a flag dict into that list. It imports nothing of the module and runs nothing, so the
scenario harness can use it without going through the wrapper.
"""
from __future__ import annotations

from typing import Any


def argv_from_flags(flags: dict[str, Any]) -> list[str]:
    """The command-line arguments (``--name value``) of a flag dict, as ``run_cli`` reads them.

    Keyword names become dashed flags; ``None`` values are dropped and booleans are passed only
    when true (a switch, no value).
    """
    argv: list[str] = []
    for name, value in flags.items():
        if value is None:
            continue
        cli = f"--{name.replace('_', '-')}"
        if isinstance(value, bool):
            if value:
                argv.append(cli)
        else:
            argv.extend([cli, str(value)])
    return argv
