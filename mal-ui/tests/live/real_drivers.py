# SPDX-License-Identifier: MIT
"""Layer 3: the real drivers, added one operation at a time by the green loop (plan abm-en-directo).

``composite_sut`` gives each driver the real operation when it exists and the ``EmptyDriver``
(empty SUT) otherwise, so a scenario whose behaviour is still missing keeps failing with
"empty SUT". Wiring only: no scenario behaviour lives here that the SUT does not have.

* ``PartialHostDriver``: operations of the engine level that need no engine. ``region_size`` reads the
  catalogue (``mal_commonlib.aoi``: bbox and resolution) and returns the grid the engine builds
  (``cells_per_side_h`` x ``AOI::cells_per_side``: both ceil, same formula as ``AOI.cells_per_side``).
* ``ViewDriver``: the pure view logic of ``mal-ui/frontend/src/view.ts``, run by ``node`` and driven
  with JSON lines (``frontend/tools/view_rpc.ts``).
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from drivers import HOST_OPS, UI_OPS, VIEW_OPS, EmptyDriver, Sut
from timing import traced

REPO = Path(__file__).resolve().parents[3]
FRONTEND = REPO / "mal-ui" / "frontend"


class PartialHostDriver:
    """Real host operations that exist without an engine; the rest is the empty SUT."""

    @traced("host.region_size(uv run)")
    def region_size(self, region: str) -> tuple[int, int]:
        code = ("from mal_commonlib.aoi import AOI; import json; "
                f"print(json.dumps(AOI.from_slug({region!r}).cells_per_side()))")
        out = subprocess.run(["uv", "run", "--package", "mal-commonlib", "python", "-c", code],
                             cwd=REPO, capture_output=True, text=True, check=True).stdout
        rows, cols = json.loads(out.strip().splitlines()[-1])
        return rows, cols


class ViewDriver:
    """The view logic through a long-lived ``node`` process (one per driver, so one per scenario)."""

    def __init__(self) -> None:
        self._proc = subprocess.Popen(
            ["node", str(FRONTEND / "tools" / "view_rpc.ts")], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, text=True, cwd=FRONTEND)

    def _call(self, op: str, *args):
        assert self._proc.stdin is not None and self._proc.stdout is not None
        self._proc.stdin.write(json.dumps({"op": op, "args": list(args)}) + "\n")
        self._proc.stdin.flush()
        line = self._proc.stdout.readline()
        if not line:
            raise RuntimeError(f"view driver: node exited during {op}")
        reply = json.loads(line)
        if not reply["ok"]:
            raise RuntimeError(f"view logic failed on {op}: {reply['error']}")
        return reply["result"]

    def set_grid(self, rows: int, cols: int) -> None:
        self._call("set_grid", rows, cols)

    def zoom_on(self, rows, cols) -> None:
        self._call("zoom_on", list(rows), list(cols))

    def move_view(self, d_row: int, d_col: int) -> None:
        self._call("move_view", d_row, d_col)

    def zoom_out(self) -> None:
        self._call("zoom_out")

    def mode(self) -> str:
        return self._call("mode")

    def cells_held(self) -> list[tuple[int, int]]:
        return [tuple(c) for c in self._call("cells_held")]

    def close(self) -> None:
        self._proc.stdin.close()
        self._proc.wait(timeout=10)


class _Composite:
    """The real driver's operations first, the empty SUT for the rest."""

    def __init__(self, real, empty: EmptyDriver) -> None:
        self._real, self._empty = real, empty

    def __getattr__(self, op: str):
        if not op.startswith("_") and op in type(self._real).__dict__:
            return getattr(self._real, op)
        return getattr(self._empty, op)


def _ui_driver():
    """The real `[UI]` driver where its environment exists (the Linux container with tauri-driver and the
    application: `MAL_UI_APP_BIN`); the empty SUT everywhere else, so the red check on the Mac is unchanged."""
    import real_ui
    empty = EmptyDriver("ui", UI_OPS)
    return _Composite(real_ui.UiDriver(), empty) if real_ui.available() else empty


def composite_sut() -> Sut:
    return Sut(_Composite(PartialHostDriver(), EmptyDriver("host", HOST_OPS)),
               _ui_driver(),
               _Composite(ViewDriver(), EmptyDriver("view", VIEW_OPS)))


def close_sut(sut: Sut) -> None:
    sut.view._real.close()
    if isinstance(sut.ui, _Composite):
        sut.ui._real.close()
