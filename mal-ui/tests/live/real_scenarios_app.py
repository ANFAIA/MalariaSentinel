# SPDX-License-Identifier: MIT
"""Layer 3 of the Scenarios tab acceptance tests V20, V21 and V23 (plan mal-ui-escenarios, section 4): the ``app`` driver.

It drives the real application window through ``tauri-driver`` (WebDriver, Selenium), as ``real_ui.py`` does, and reads the
Scenarios tab ONLY through the published contract (``mal-ui/docs/ui-contract.md``, sections "Pestaña Scenarios"): ARIA
labels and ``data-*`` attributes, always scoped to ``#scenarios-app``. The session (tauri-driver, the saved workspace
setting, the application's data folder) is the one of ``real_ui.UiDriver``; this driver only adds the Scenarios tab.

What the test needs and the application does not give by itself is arranged here, outside the application:

* The workspace of the application is a folder of the test: ``.venv`` (the container's environment) and
  ``mal-ui/tools/run_scenario.py``, a wrapper (``RUNNER_WRAPPER``) that runs the repository's real runner with
  ``--no-tests`` (the runs of V20-V21 are the engine runs, not the pytest checks of the scenario) and, when the test asked
  for a failing run (``fail_next_run``), with the listener hook ``MAL_RECORDING_FAIL_ON_DAY`` set for that one run. The
  application launches the wrapper exactly as it launches the runner of a real workspace.
* ``start_app(False)`` saves no workspace; the "recordings already stored" of V23 are a stored run written into the
  application's overlay (``write_stored_run``), as an earlier run of the application leaves it.

What the application "keeps" (``stored_*``, ``results_snapshot``) is its overlay folder ``<app data>/scenarios/<id>/``
(``result.json`` and ``<id>.recording.json``, ``ui-contract.md``, "ejecutar"). ``wait_run_end`` also checks the page: the tab
shows the result and the recording the run wrote. Every wait takes a bounded timeout.

Runs only in the Linux container (``mal-ui/docker/run.sh``); ``available()`` tells the wiring whether to use it.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path

import real_ui

REPO = Path(__file__).resolve().parents[3]
REAL_RUNNER = REPO / "mal-ui" / "tools" / "run_scenario.py"
POLL_S = 0.05
PAGE_WAIT_S = 60       # the tab appears, the list is read
AVAILABILITY_WAIT_S = 20   # the application answers whether a run can start
RUN_WAIT_S = 1800      # one run in the engine (the same bound as RunDriver)
PLAY_WAIT_S = 120      # the playback of a stored recording to its last step
FAIL_DAY = 3           # the day a "next run fails" run stops on (E05 runs more days than that)
STORED_FRAMES = 6      # the frames of the recording V23 finds stored

FAIL_FLAG = "fail-next"   # <workspace>/fail-next: "<id> <day>", read and removed by the wrapper for the next run of the id

# The runner the application launches in the test's workspace: the repository's real runner, without the pytest checks, and
# with the failure hook when the test asked for one. Written by make_scenario_workspace with the real runner's path.
RUNNER_WRAPPER = '''\
# SPDX-License-Identifier: MIT
"""The scenario runner of the test workspace: the real runner (--no-tests), failing on a day when the test said so."""
import os
import sys
from pathlib import Path

REAL_RUNNER = {real_runner!r}
flag = Path(__file__).resolve().parents[2] / {flag!r}
args = sys.argv[1:]
env = dict(os.environ)
env.pop("MAL_RECORDING_FAIL_ON_DAY", None)
if flag.is_file() and "--id" in args:
    wanted = flag.read_text().split()
    if len(wanted) == 2 and wanted[0] == args[args.index("--id") + 1]:
        env["MAL_RECORDING_FAIL_ON_DAY"] = wanted[1]
        flag.unlink()
os.execve(sys.executable, [sys.executable, REAL_RUNNER, *args, "--no-tests"], env)
'''


def available() -> bool:
    """True where the application can be driven: the same environment as the ``[UI]`` driver."""
    return real_ui.available()


def make_scenario_workspace(root: Path, venv: Path, real_runner: Path = REAL_RUNNER) -> Path:
    """A workspace the application accepts and can run a scenario in: ``.venv`` is the environment, and the scenario runner
    of the workspace is the wrapper over ``real_runner``. An existing folder is replaced."""
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    (root / ".venv").symlink_to(venv)
    tools = root / "mal-ui" / "tools"
    tools.mkdir(parents=True)
    (tools / "run_scenario.py").write_text(RUNNER_WRAPPER.format(real_runner=str(real_runner), flag=FAIL_FLAG))
    return root


def ask_next_run_to_fail(workspace: Path, id_: str, day: int = FAIL_DAY) -> None:
    """The next run of ``id_`` in the workspace stops with an error on ``day`` (one run: the wrapper removes the request)."""
    (workspace / FAIL_FLAG).write_text(f"{id_} {day}\n")


def _frame(n: int, total: int) -> dict:
    """Step ``n`` of a synthetic stored run (full form: its own history)."""
    def summary(day: int) -> dict:
        return {"day": day, "females": 10 + day, "males": 5, "infectious": 0, "eggs": 100, "larvae": 20, "pupae": 4,
                "wet_pools": 2, "pools": 3, "pools_with_immatures": 1, "people": 50, "rain_mm": None,
                "temperature_c": 25, "moisture_z": 0.5, "transmission": None}

    cells = [{"row": r, "col": c, "adults": n * (r + c + 1)} for r in range(3) for c in range(3)]
    return {"state": "finished" if n == total else "paused", "day": n, "days_total": total, "summary": summary(n),
            "history": [summary(k) for k in range(1, n)], "map": {"rows": 3, "cols": 3, "cells": cells, "cell_m": 1000},
            "individuals": None, "detail": None, "layers": None}


def write_stored_run(overlay: Path, id_: str, frames: int = STORED_FRAMES, status: str = "passed") -> None:
    """A run of ``id_`` already stored in the application's overlay, as an earlier run of the application leaves it."""
    folder = overlay / id_
    folder.mkdir(parents=True, exist_ok=True)
    result = {"id": id_, "version": 1, "status": status, "reason": None, "variant": None, "variants_run": [None],
              "generated": "2026-01-01T00:00:00Z", "duration_s": 1.0, "checks": [], "failed": []}
    (folder / "result.json").write_text(json.dumps(result))
    (folder / f"{id_}.recording.json").write_text(json.dumps(
        {"id": id_, "version": 1, "frames": [_frame(n, frames) for n in range(1, frames + 1)]}))


def read_result(overlay: Path, id_: str) -> dict | None:
    f = overlay / id_ / "result.json"
    return json.loads(f.read_text()) if f.is_file() else None


def recording_frame_count(overlay: Path, id_: str) -> int:
    f = overlay / id_ / f"{id_}.recording.json"
    return len(json.loads(f.read_text())["frames"]) if f.is_file() else 0


def kept_runs(overlay: Path, id_: str) -> list[dict]:
    """Every result the overlay keeps for the scenario: one per ``result.json`` under its folder; a recording file beyond
    the one of its run is listed too (as ``{"recording": name}``), so an older recording that stayed is seen."""
    folder = overlay / id_
    if not folder.is_dir():
        return []
    kept = [json.loads(f.read_text()) for f in sorted(folder.rglob("result.json"))]
    recordings = sorted(f.name for f in folder.rglob("*.recording.json"))
    return kept + [{"recording": name} for name in recordings[1:]]


def all_results(overlay: Path) -> dict[str, dict]:
    """id -> stored result, for every scenario the overlay holds a result of."""
    if not overlay.is_dir():
        return {}
    found = {d.name: read_result(overlay, d.name) for d in sorted(overlay.iterdir()) if d.is_dir()}
    return {k: v for k, v in found.items() if v is not None}


def parse_step(text: str) -> tuple[int, int] | None:
    """``step 3 of 6`` -> (3, 6); None when the text is not a step indicator."""
    m = re.fullmatch(r"step (\d+) of (\d+)", (text or "").strip())
    return (int(m.group(1)), int(m.group(2))) if m else None


def app_data_folder() -> Path:
    """The application's own data folder (Tauri's ``app_data_dir`` on Linux)."""
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "org.anfaia.malui"


# --- the page: one script per read, all scoped to the Scenarios tab -----------------------------------------------------
_TAB = "#scenarios-app"
_VIEWER = _TAB + ' [aria-label="scenario viewer"]'
_READ_JS = r"""
const tab = document.querySelector('#scenarios-app');
const shown = (e) => !!e && !e.hasAttribute('hidden');
const viewer = tab && tab.querySelector('[aria-label="scenario viewer"]');
const button = viewer && viewer.querySelector('button[aria-label="run scenario"]');
const note = viewer && viewer.querySelector('[aria-label="run unavailable"]');
const status = viewer && viewer.querySelector('[aria-label="run status"]');
const info = tab && tab.querySelector('aside[aria-label="scenario info"]');
const step = viewer && viewer.querySelector('.step-indicator');
const alertEl = tab && tab.querySelector('[aria-label="run failed"]');
return {
  tab: !!tab && !tab.hasAttribute('hidden'),
  viewerOpen: shown(viewer),
  viewing: shown(viewer) && info ? (info.querySelector('.scenario-id') || {}).textContent || null : null,
  button: !!button && shown(button), disabled: !!button && button.hasAttribute('disabled'),
  note: shown(note) ? note.textContent : null,
  runStatus: shown(status),
  marks: tab ? [...tab.querySelectorAll('article[aria-label="scenario"]')]
      .filter((a) => { const m = a.querySelector('[data-running]'); return m && !m.hasAttribute('hidden'); })
      .map((a) => a.getAttribute('data-id')) : [],
  listed: tab ? [...tab.querySelectorAll('article[aria-label="scenario"]')].map((a) => a.getAttribute('data-id')) : [],
  result: info && info.querySelector('[aria-label="scenario result"]') ? info.querySelector('[aria-label="scenario result"]').textContent : null,
  step: step ? step.textContent : null,
  runAlert: shown(alertEl) ? alertEl.textContent : null,
};
"""
# records every text the step indicator takes, in order, from the first call on (the playback of a stored recording)
_STEPS_JS = r"""
const el = document.querySelector('#scenarios-app [aria-label="scenario viewer"] .step-indicator');
window.__scenSteps = [el.textContent];
if (window.__scenObserver) window.__scenObserver.disconnect();
window.__scenObserver = new MutationObserver(() => {
  const last = window.__scenSteps[window.__scenSteps.length - 1];
  if (el.textContent !== last) window.__scenSteps.push(el.textContent);
});
window.__scenObserver.observe(el, {childList: true, characterData: true, subtree: true});
"""


class AppDriver:
    """The Scenarios tab of the real application. The application starts on ``start_app`` (never lazily: whether it has a
    workspace is the test's choice)."""

    def __init__(self) -> None:
        self._ui: real_ui.UiDriver | None = None
        self._workspace: Path | None = None
        self._scratch: Path | None = None
        self._last: str | None = None   # the scenario of the last run started: the viewer opens on it

    # ------------------------------------------------------------------ session ---
    @property
    def _overlay(self) -> Path:
        return app_data_folder() / "scenarios"

    def _driver(self):
        if self._ui is None:
            raise RuntimeError("app.start_app has not been called")
        return self._ui._driver()

    def start_app(self, workspace: bool) -> None:
        """Opens the application with a development workspace saved (``workspace``) or with none. The overlay of the runs is
        emptied first (it is shared by the tests of a worker); without a workspace one stored run is left in it (V23)."""
        self.close()
        ui = real_ui.UiDriver()
        ui._seeded = True   # the saved setting is written here, not by the driver's own seeding
        ui._place_embedded_python()
        shutil.rmtree(self._overlay, ignore_errors=True)
        setting = real_ui.app_setting_file()
        setting.parent.mkdir(parents=True, exist_ok=True)
        self._scratch = real_ui.DATA_FIXTURE_ROOT / f"scenarios-{uuid.uuid4().hex[:8]}"
        if workspace:
            self._workspace = make_scenario_workspace(
                self._scratch / "ws", Path(os.environ.get("MAL_UI_VENV", "/cache/venv")))
            setting.write_text(json.dumps({"workspace": str(self._workspace)}) + "\n")
        else:
            self._workspace = None
            setting.unlink(missing_ok=True)
            write_stored_run(self._overlay, "E05")
        self._ui = ui
        self._last = None
        ui._driver()
        self._open_tab()

    def close(self) -> None:
        if self._ui is not None:
            self._ui.close()
            self._ui = None
        if self._scratch is not None:
            shutil.rmtree(self._scratch, ignore_errors=True)
            self._scratch = None

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 - interpreter shutdown: nothing left to report to
            pass

    # ------------------------------------------------------------------ the page ---
    def _read(self) -> dict:
        return self._driver().execute_script(_READ_JS)

    def _wait(self, ready, timeout: float, what: str) -> dict:
        end = time.monotonic() + timeout
        while True:
            now = self._read()
            if ready(now):
                return now
            if time.monotonic() >= end:
                raise TimeoutError(f"timed out after {timeout} s waiting for {what}; last read {now}")
            time.sleep(POLL_S)

    def _click(self, selector: str) -> None:
        from selenium.webdriver.common.by import By
        self._ui._click(self._driver().find_element(By.CSS_SELECTOR, selector))

    def _open_tab(self) -> None:
        """The Scenarios tab, with its list read."""
        end = time.monotonic() + PAGE_WAIT_S
        while not self._driver().execute_script('return document.querySelector(\'button[data-screen="scenarios"]\') !== null;'):
            if time.monotonic() >= end:
                raise TimeoutError("the page has no Scenarios button")
            time.sleep(POLL_S)
        self._click('button[data-screen="scenarios"]')
        self._wait(lambda s: s["tab"] and bool(s["listed"]), PAGE_WAIT_S, "the Scenarios tab with its list")

    def _to_list(self) -> dict:
        s = self._read()
        if s["viewerOpen"]:
            self._click(_VIEWER + ' button[aria-label="back to list"]')
            s = self._wait(lambda x: not x["viewerOpen"], PAGE_WAIT_S, "the list")
        return s

    def _open_viewer(self, id_: str) -> dict:
        """The viewer on the scenario (the list is left if it shows another one); the page is settled on it."""
        s = self._read()
        if not (s["viewerOpen"] and s["viewing"] == id_):
            s = self._to_list()
            if id_ not in s["listed"]:
                raise LookupError(f"{id_} is not in the list of the tab")
            self._click(f'{_TAB} article[data-id="{id_}"] button[data-open]')
            s = self._wait(lambda x: x["viewerOpen"] and x["viewing"] == id_ and x["result"] is not None,
                           PAGE_WAIT_S, f"the viewer of {id_}")
        return s

    def _settled(self, s: dict) -> bool:
        """The application has said whether a run can start: the control is enabled, the note says no, or a run is going."""
        return (s["button"] and not s["disabled"]) or s["note"] is not None or s["runStatus"] or bool(s["marks"])

    # ------------------------------------------------------------------ the runs ---
    def start_run(self, id_: str) -> None:
        """Presses Run scenario of the scenario in its viewer; returns when the click is done, not when the run ends."""
        self._open_viewer(id_)
        self._wait(lambda s: s["button"] and not s["disabled"], AVAILABILITY_WAIT_S, "the Run scenario control to be enabled")
        self._click(_VIEWER + ' button[aria-label="run scenario"]')
        self._last = id_

    def wait_run_end(self) -> dict:
        """Waits for the run in progress and returns ``{result, frames}`` of the run, as the application kept it. The page
        must show that result (its status) and that recording (its steps); a run the application reports as failed raises."""
        id_ = self._last
        if id_ is None:
            raise RuntimeError("no run was started")
        now = self._wait(lambda s: not s["marks"] and not s["runStatus"], RUN_WAIT_S, "the run to end")
        if now["runAlert"] is not None:
            raise RuntimeError(f"the application reports that the run of {id_} failed: {now['runAlert']}")
        result = read_result(self._overlay, id_)
        if result is None:
            raise RuntimeError(f"the run of {id_} ended and the application kept no result")
        frames = recording_frame_count(self._overlay, id_)
        self._open_viewer(id_)
        shown = self._wait(lambda s: s["result"] == result["status"], PAGE_WAIT_S, f"the tab to show the result {result['status']!r}")
        if frames > 0:
            step = self._wait(lambda s: parse_step(s["step"]) is not None, PAGE_WAIT_S, "the step of the recording")
            assert parse_step(step["step"]) == (1, frames), f"the tab shows {step['step']!r} for a recording of {frames} frames"
        assert shown["result"] == result["status"]
        return {"result": result, "frames": list(range(1, frames + 1))}

    def fail_next_run(self, id_: str) -> None:
        if self._workspace is None:
            raise RuntimeError("a run cannot be made to fail without a workspace")
        ask_next_run_to_fail(self._workspace, id_)

    # ------------------------------------------------------------------ what the application keeps ---
    def stored_result(self, id_: str) -> dict | None:
        return read_result(self._overlay, id_)

    def stored_frames(self, id_: str) -> int:
        return recording_frame_count(self._overlay, id_)

    def stored_runs(self, id_: str) -> list[dict]:
        return kept_runs(self._overlay, id_)

    def results_snapshot(self) -> dict:
        return all_results(self._overlay)

    # ------------------------------------------------------------------ what the page shows ---
    def run_progress(self, id_: str) -> str | None:
        """The progress the list shows in the entry of the scenario (``running``), None when it does not run."""
        self._to_list()
        mark = self._driver().execute_script(
            "const m = document.querySelector(arguments[0]);"
            "return m && !m.hasAttribute('hidden') ? m.textContent : null;",
            f'{_TAB} article[data-id="{id_}"] [data-running]')
        return mark

    def _viewed(self) -> dict:
        """The viewer on the scenario of the last run, else on the first the list shows, with the control's state settled."""
        s = self._read()
        id_ = self._last or (s["viewing"] if s["viewerOpen"] else None) or (s["listed"][0] if s["listed"] else None)
        if id_ is None:
            raise LookupError("the tab lists no scenario")
        self._open_viewer(id_)
        return self._wait(self._settled, AVAILABILITY_WAIT_S, "the application to say whether a run can start")

    def run_control(self) -> dict:
        s = self._viewed()
        return {"shown": s["button"], "disabled": s["disabled"]}

    def page_notice(self) -> str | None:
        return self._viewed()["note"]

    def play_stored(self, id_: str) -> list[int]:
        """Plays the stored recording of the scenario through (the viewer's play control); the steps the viewer shows, in order."""
        self._open_viewer(id_)
        self._wait(lambda s: parse_step(s["step"]) is not None, PAGE_WAIT_S, "the recording of the viewer")
        self._driver().execute_script(_STEPS_JS)
        self._click(_VIEWER + ' button[aria-label="play"]')
        end = time.monotonic() + PLAY_WAIT_S
        while True:
            seen = self._driver().execute_script("return window.__scenSteps;")
            last = parse_step(seen[-1])
            if last is not None and last[0] == last[1]:
                break
            if time.monotonic() >= end:
                raise TimeoutError(f"the playback of {id_} did not reach its last step; it showed {seen}")
            time.sleep(POLL_S)
        steps = [parse_step(t) for t in seen]
        return [s[0] for s in steps if s is not None]
