# SPDX-License-Identifier: MIT
"""Layer 3: the real ``[UI]`` driver of the live-simulation scenarios (plan abm-en-directo, section 4).

It drives the real application through ``tauri-driver`` (WebDriver, Selenium client) and reads the page ONLY
through the published contract (``mal-ui/docs/ui-contract.md``, section 4): ARIA roles and labels plus ``data-*``
attributes. No selector by CSS class, no selector by visible text.

Runs only in the Linux container (``mal-ui/docker/run.sh``). Selenium is imported lazily, so importing this module
on macOS never fails and the red harness (``red_check.py``) keeps working: ``available()`` tells ``real_drivers``
whether to wire this driver at all (``MAL_UI_APP_BIN`` set, ``selenium`` importable, ``tauri-driver`` on PATH).

Configuration (environment, read when the driver is built):

* ``MAL_UI_APP_BIN``: the application binary ``tauri-driver`` launches.
* ``MAL_UI_START_URL`` (optional): a URL the webview is navigated to after each start. Used by ``driver_checks`` to
  load the contract fixture page in the minimal spike app; the real application leaves it unset.

Operations the DOM of F1 does not carry are NOT defined here: ``real_drivers`` falls back to the empty SUT for them.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import subprocess
import time
import shlex
import uuid
from pathlib import Path
from urllib.request import urlopen

from timing import traced

POLL_S = 0.05
PAGE_READY_S = 15
# a 91-day run takes more than a minute (about a second per day): the plazo of a wait is the whole run, never less
DEFAULT_TIMEOUT_S = 300
TERMINAL = ("finished", "failed")

# constants of the plan's scenarios -> engine paths (the alias `species.active.` is the active species)
CONSTANT_PATH = {"male_daily_survival": "species.active.male_daily_survival",
                 "initial_vector_infected_frac": "transmission.initial_vector_infected_frac"}

# option keys of the plan/contract (section 5) -> aria-label of the form field (section 4)
ADD_KINDS = {"mosquito", "pool"}   # the kinds the add form offers (contract section 4)

FIELD_LABEL = {
    "region": "region", "year": "year", "month": "month", "seed": "seed", "days": "days", "threads": "threads",
    "seeding_mode": "seeding mode", "enable_transmission": "transmission", "population_limit": "population limit",
    "n_rollouts": "rollouts", "rollouts": "rollouts", "gif": "gif",
}
INT_OPTIONS = {"year", "month", "seed", "days", "threads", "population_limit", "n_rollouts"}
BOOL_OPTIONS = {"enable_transmission", "gif"}

# One script reads everything the driver needs from the contract DOM. `withCells` adds the grid's cells.
# It also installs (once per page) the recorder: a MutationObserver that stores one entry per published
# update, i.e. per change of (state, day, summary, map); this is what `series` and `observe_updates` read.
_JS = r"""
function snap(withCells) {
  const num = (s) => { const t = String(s == null ? "" : s).replace(/[^0-9.\-]/g, ""); return t === "" ? null : Number(t); };
  const st = document.querySelector('[role="status"][data-state]');
  const al = document.querySelector('[role="alert"]:not([hidden])');   // a hidden one (the scenario list has its own) is not the page's alert
  const dl = document.querySelector('dl[aria-label="now summary"]');
  const od = document.querySelector('dl[aria-label="options shown"]');
  const grid = document.querySelector('[role="grid"][aria-label="map"]');
  const scale = document.querySelector('[aria-label="map scale"]');
  const launch = document.querySelector('button[aria-label="launch"]');
  const out = {state: st ? st.getAttribute("data-state") : null,
               day: st ? num(st.getAttribute("data-day")) : null,
               daysTotal: st ? num(st.getAttribute("data-days-total")) : null,
               failedDay: st && st.hasAttribute("data-failed-day") ? num(st.getAttribute("data-failed-day")) : null,
               alert: al ? {reason: al.getAttribute("data-reason"), option: al.getAttribute("data-option"),
                            text: al.textContent.trim(),
                            failedDay: al.hasAttribute("data-failed-day") ? num(al.getAttribute("data-failed-day")) : null} : null,
               launchEnabled: !!launch && !launch.disabled,
               offered: [], options: null, summary: null, grid: null, scale: null};
  document.querySelectorAll('[data-offered="true"]').forEach((e) => {
    const l = e.getAttribute("aria-label");
    if (l && !e.disabled) out.offered.push(l);
  });
  if (od) { out.options = {}; od.querySelectorAll("dd[data-option]").forEach((e) => { out.options[e.getAttribute("data-option")] = e.getAttribute("data-value"); }); }
  if (dl) { out.summary = {}; dl.querySelectorAll("[data-metric]").forEach((e) => {
    out.summary[e.getAttribute("data-metric")] = num(e.hasAttribute("data-value") ? e.getAttribute("data-value") : e.textContent); }); }
  if (grid) {
    const cells = grid.querySelectorAll('[role="gridcell"]');
    let sum = 0; const list = [];
    cells.forEach((c) => { const a = num(c.getAttribute("data-adults")) || 0; sum += a;
      if (withCells) list.push([num(c.getAttribute("data-row")), num(c.getAttribute("data-col")), a]); });
    out.grid = {rows: num(grid.getAttribute("data-rows")), cols: num(grid.getAttribute("data-cols")),
                day: num(grid.getAttribute("data-day")), n: cells.length, sum: sum};
    if (withCells) out.grid.cells = list;
  }
  if (scale) out.scale = {log: scale.getAttribute("data-log") === "true", text: scale.textContent.trim()};
  out.edits = st && st.hasAttribute("data-edits") ? num(st.getAttribute("data-edits")) : null;
  out.changes = [];
  document.querySelectorAll('ol[aria-label="changes"] > li').forEach((li) => out.changes.push(
    {day: num(li.getAttribute("data-day")), kind: li.getAttribute("data-kind"),
     target: li.getAttribute("data-target"), value: num(li.getAttribute("data-value"))}));
  const pl = document.querySelector('[aria-label="placement"]');
  out.placement = pl && !pl.hidden && pl.hasAttribute("data-row") ?
    [num(pl.getAttribute("data-row")), num(pl.getAttribute("data-col"))] : null;
  out.individuals = !!document.querySelector('section[aria-label="individuals"]');
  return out;
}
function install() {
  if (window.__malRec) return;
  const rec = {log: [], key: null};
  window.__malRec = rec;
  const take = () => {
    const s = snap(true);
    if (!s.state) return;
    const cells = s.grid ? s.grid.cells.map((c) => [c[0], c[1]]) : [];
    const key = JSON.stringify([s.state, s.day, s.summary, s.grid && [s.grid.day, s.grid.sum, s.grid.n]]);
    if (key === rec.key) return;
    rec.key = key;
    rec.log.push({state: s.state, day: s.day, daysTotal: s.daysTotal, summary: s.summary,
                  mapSum: s.grid ? s.grid.sum : null, mapDay: s.grid ? s.grid.day : null, cells: cells});
  };
  new MutationObserver(take).observe(document.documentElement,
    {subtree: true, childList: true, attributes: true, characterData: true});
  take();
}
install();
"""

# The series of the page: one <li data-day> per completed day inside <div aria-label="<name> series">; every
# data-* attribute other than data-day is a value (contract section 4). Returns null when the block is missing.
_SERIES_JS = r"""
const block = document.querySelector('[aria-label="' + arguments[0] + ' series"]');
if (!block) return null;
const num = (t) => (t == null || t === "" ? null : Number(t));
return [...block.querySelectorAll("li[data-day]")].map((li) => {
  const out = {day: num(li.getAttribute("data-day"))};
  for (const a of li.attributes) {
    if (a.name.startsWith("data-") && a.name !== "data-day") out[a.name.slice(5)] = num(a.value);
  }
  return out;
});
"""

# Name of a series or a scale in the page (contract section 4), by the kind the scenarios use.
SERIES_NAME = {"population": "population", "weather": "weather", "seir": "SEIR",
               "bites": "bites per day", "infectious_vectors": "infectious vectors"}
SCALE_NAME = {"map": "map scale", "population": "population scale"}

_SNAP = _JS + "\nreturn snap(false);"
_SNAP_CELLS = _JS + "\nreturn snap(true);"
_LOG = _JS + "\nreturn window.__malRec.log;"


# The embedded Python of the application (the resource `python/`, plan mal-ui-datos DA14-DA16). Tauri's resource_dir
# (tauri-utils, platform.rs, resource_dir_from) is the folder of the binary only when the binary sits in a cargo folder
# named `target`; the container builds into /cache/cargo-target, so the binary's resource folder is /usr/lib/<name>, and
# <name> is the productName of tauri.conf.json (tauri-codegen: PackageInfo.name = product_name when it is set).
EMBEDDED_RESOURCE = Path("/usr/lib/MalariaSentinel/python")
EMBEDDED_STAGE = Path(os.environ.get("MAL_UI_EMBEDDED_STAGE", "/cache/python-staging/py"))   # `build-app.sh embedded`


def available() -> bool:
    """True when this driver can run: the app binary is configured, Selenium imports and tauri-driver exists."""
    if not os.environ.get("MAL_UI_APP_BIN") or shutil.which("tauri-driver") is None:
        return False
    try:
        import selenium  # noqa: F401
    except ImportError:
        return False
    return True


_INT_KEYS = {"id", "age", "eggs", "larvae", "pupae"}


def _snake(key: str) -> str:
    return key.replace("-", "_")


def _entry(raw: dict) -> dict:
    """A listed entry: keys in snake case, numbers as numbers, `wet` as a boolean."""
    out = {}
    for k, v in raw.items():
        key = _snake(k)
        if key in _INT_KEYS:
            out[key] = int(float(v))
        elif key == "wet":
            out[key] = v == "true"
        else:
            out[key] = v
    return out


def _typed_field(field: str, raw):
    return int(float(raw)) if field in _INT_KEYS else raw


def _typed(name: str, raw):
    """A ``data-value`` string back to the type the plan's options use."""
    if raw is None:
        return None
    if name in BOOL_OPTIONS or raw in ("true", "false"):
        return raw == "true"
    if name in INT_OPTIONS:
        try:
            return int(float(raw))
        except ValueError:
            return raw
    return raw


# ---- data preparation (plan mal-ui-datos, section 4): the data screen, read through the contract (section 6) ----
DATA_FIXTURE_ROOT = Path(os.environ.get("MAL_UI_FIXTURE_ROOT", "/tmp/mal-ui-da"))
# one read of the data screen: the job, its alert, the workspace, the enabled actions and the log lines
_DATA_JS = r"""
const shown = (e) => !!e && !e.hasAttribute("hidden");
const st = document.querySelector('[aria-label="data job"]');
const al = document.querySelector('[aria-label="data alert"]');
const ws = document.querySelector('[aria-label="workspace folder"]');
const wf = document.querySelector('[aria-label="workspace form"]');
const wa = document.querySelector('[aria-label="workspace alert"]');
const enabled = {};
for (const [k, label] of [["prepare", "prepare data"], ["download", "download data"], ["ingest", "ingest data"]]) {
  const b = document.querySelector('[aria-label="' + label + '"]');
  enabled[k] = !!b && !b.disabled;
}
const lines = [...document.querySelectorAll('[aria-label="data log"] > li')].map((li) => ({
  text: li.textContent, step: li.getAttribute("data-step"), stream: li.getAttribute("data-stream"),
  seen: li.getAttribute("data-seen") === null ? null : Number(li.getAttribute("data-seen"))}));
return {
  status: st ? {state: st.getAttribute("data-state"), step: st.getAttribute("data-step"),
                failed: st.getAttribute("data-failed-step"), text: st.textContent.trim()} : null,
  alert: shown(al) ? {reason: al.getAttribute("data-reason") || al.textContent.trim(), option: al.getAttribute("data-option")} : null,
  workspace: ws ? {state: ws.getAttribute("data-state"), text: ws.textContent.trim()} : null,
  asked: shown(wf), workspaceAlert: shown(wa) ? wa.textContent.trim() : null,
  enabled: enabled, lines: lines};
"""
# stamps each log line with the time the page put it on the screen (the arrival of DA5), from the first call on
_DATA_OBSERVE_JS = r"""
const ol = document.querySelector('[aria-label="data log"]');
if (ol && !ol.__stamped) {
  ol.__stamped = true;
  const stamp = (n) => { if (n.nodeType === 1 && n.tagName === "LI" && !n.hasAttribute("data-seen")) n.setAttribute("data-seen", String(Date.now() / 1000)); };
  ol.querySelectorAll("li").forEach(stamp);
  new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach(stamp))).observe(ol, {childList: true});
}
"""
# the data options of the screen: key -> aria-label of its field (advanced options included)
DATA_FIELD = {"region": "region", "datasets": "datasets", "outputs": "outputs", "years": "years", "months": "months",
              "data_root": "data root", "ingest_year": "ingest year", "ingest_month": "ingest month",
              "ingest_scope": "ingest scope", "data_dir": "data dir"}
DATA_ACTION = {"prepare": "prepare data", "download": "download data", "ingest": "ingest data"}
DATA_WAIT_S = 60


def app_setting_file() -> Path:
    """The saved workspace setting of the application (Tauri's configuration folder on Linux)."""
    base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / "org.anfaia.malui" / "workspace.json"


def real_workspace() -> Path:
    """The workspace of the real malariasim in the container (`MAL_UI_REAL_WORKSPACE` overrides it)."""
    env = os.environ.get("MAL_UI_REAL_WORKSPACE")
    if env:
        return Path(env)
    import data_fixtures
    return data_fixtures.make_real_workspace(
        DATA_FIXTURE_ROOT / "real-ws",
        venv=Path(os.environ.get("MAL_UI_VENV", "/cache/venv")),
        data_src=Path(os.environ.get("MAL_UI_DATA_SRC", "/data")))


class UiDriver:
    """The real application through tauri-driver. Starts lazily on the first operation."""

    def __init__(self, app: str | None = None, start_url: str | None = None, port: int = 4444) -> None:
        self._app = app or os.environ.get("MAL_UI_APP_BIN")
        self._start_url = start_url or os.environ.get("MAL_UI_START_URL")
        self._port = port
        self._proc = None
        self._d = None

    # ------------------------------------------------------------------ session ---
    @traced("ui.session_start")
    def _driver(self):
        if self._d is not None:
            return self._d
        from selenium import webdriver  # lazy: only exists in the Linux container
        if self._proc is None:
            self._proc = subprocess.Popen(["tauri-driver", "--port", str(self._port)])
            for _ in range(100):
                try:
                    urlopen(f"http://127.0.0.1:{self._port}/status", timeout=1)
                    break
                except Exception:
                    time.sleep(0.2)
        self._seed_workspace_setting()
        opts = webdriver.ChromeOptions()  # only a W3C capabilities container (see the F-1 spike)
        opts.set_capability("browserName", "wry")
        opts.set_capability("tauri:options", {"application": self._app})
        self._d = webdriver.Remote(command_executor=f"http://127.0.0.1:{self._port}", options=opts)
        if self._start_url:
            self._d.get(self._start_url)
        return self._d

    def _seed_workspace_setting(self) -> None:
        """The saved workspace of the scenario, written before the first start of the application. A simulation
        scenario starts with the real workspace; a data scenario (one that made a fixture) starts with none and
        gives its own through the screen. The configuration folder is shared by a worker's scenarios, so it is reset
        here, once per driver."""
        if getattr(self, "_seeded", False):
            return
        self._seeded = True
        self._place_embedded_python()
        setting = app_setting_file()
        if getattr(self, "_fixture_made", False) or getattr(self, "_embedded", False):
            self._reset_app_data_folder()
        if getattr(self, "_fixture_made", False):
            setting.unlink(missing_ok=True)
        else:
            setting.parent.mkdir(parents=True, exist_ok=True)
            setting.write_text(json.dumps({"workspace": str(real_workspace())}) + "\n")

    def _reset_app_data_folder(self) -> None:
        """Empties the data folder of the application (`<app data>/data`, the default data root). It is shared by a worker's
        scenarios like the configuration folder: what DA15 puts there would change the default of the years field of
        DA16 (the years its manifest registers) and make the download of DA16 fetch what that manifest does not register."""
        data_home = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
        shutil.rmtree(data_home / "org.anfaia.malui" / "data", ignore_errors=True)

    def _quit_session(self) -> None:
        if self._d is not None:
            try:
                self._d.quit()
            finally:
                self._d = None

    def use_embedded_python(self, on: bool = True) -> None:
        """Whether the application starts with its embedded Python (an installed application: DA14-DA16) or without it
        (a build without bundle: the screen asks for a workspace, DA10). Chosen before the application starts: each
        scenario's driver places the resource at its first start, so a scenario never inherits another one's choice."""
        if getattr(self, "_d", None) is not None or getattr(self, "_seeded", False):
            raise RuntimeError("the embedded Python is chosen before the application starts")
        self._embedded = on

    def _place_embedded_python(self) -> None:
        """The resource `python/` of the binary: a copy of the staged Python (`build-app.sh embedded`) when the scenario
        wants it, none otherwise. Copied from the staging, never linked: the staging is the build's own copy."""
        dest = EMBEDDED_RESOURCE
        if not getattr(self, "_embedded", False):
            shutil.rmtree(dest, ignore_errors=True)
            return
        if (dest / "bin" / "python3.12").is_file():
            return
        if not (EMBEDDED_STAGE / "bin" / "python3.12").is_file():
            raise RuntimeError(f"the embedded Python is not staged in {EMBEDDED_STAGE}: run docker/build-app.sh embedded")
        shutil.rmtree(dest, ignore_errors=True)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(EMBEDDED_STAGE, dest, symlinks=True)

    @traced("ui.close")
    def close(self) -> None:
        try:
            self._quit_session()
        except Exception:  # a session that cannot quit is already gone: the driver and the application end below
            self._d = None
        if self._proc is not None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._proc.kill()
            self._proc = None
        # an application left running by a session that ended first would be counted by the next launch
        # (`_application_pids`); this container runs its scenarios one after another, so none of them is still needed
        subprocess.run(["pkill", "-x", "mal-ui"], check=False, capture_output=True)

    @traced("ui.restart_application")
    def restart_application(self) -> None:
        """Closes the application and starts a new one (a new WebDriver session)."""
        self._quit_session()
        self._driver()

    # ------------------------------------------------------------------ reading ---
    @traced("ui.snap")
    def _snap(self, cells: bool = False) -> dict:
        script = _SNAP_CELLS if cells else _SNAP
        s = self._driver().execute_script(script)
        # right after the window opens the page may still be loading (module script, async backend): wait for it
        end = time.monotonic() + PAGE_READY_S
        while s["state"] is None and time.monotonic() < end:
            time.sleep(POLL_S)
            s = self._driver().execute_script(script)
        if s["state"] is None:
            raise RuntimeError('the page has no <div role="status" data-state>: contract section 4 not met')
        return s

    def _by_label(self, label: str, root=None):
        from selenium.webdriver.common.by import By
        return (root or self._driver()).find_element(By.CSS_SELECTOR, f'[aria-label="{label}"]')

    def _click(self, el) -> None:
        """Clicks after scrolling the element to the middle of the window: with a tall page (the map) a plain click
        on an element below the fold lands outside the viewport and does nothing."""
        self._driver().execute_script("arguments[0].scrollIntoView({block: 'center'});", el)
        el.click()

    @traced("ui.wait")
    def _wait(self, predicate, timeout: float, what: str):
        end = time.monotonic() + timeout
        while True:
            s = self._snap()
            if predicate(s):
                return s
            if time.monotonic() >= end:
                raise TimeoutError(f"timed out after {timeout} s waiting for {what}; "
                                   f"last seen state={s['state']} day={s['day']}")
            time.sleep(POLL_S)

    # ------------------------------------------------------------------ launch ---
    @traced("ui.launch")
    def launch(self, options: dict, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        """Fills the launch form by aria-label and presses launch; returns when the page answered
        (an error alert appeared or the simulation state changed)."""
        from selenium.common.exceptions import NoSuchElementException
        from selenium.webdriver.support.ui import Select
        pre = self._snap()
        form = self._by_label("launch form")
        for key, value in options.items():
            label = FIELD_LABEL.get(key, key.replace("_", " "))
            try:
                el = self._by_label(label, form)
            except NoSuchElementException:
                raise KeyError(f"the launch form has no field aria-label={label!r} (option {key!r})") from None
            tag, kind = el.tag_name.lower(), (el.get_attribute("type") or "").lower()
            if kind == "checkbox":
                if el.is_selected() != bool(value):
                    self._click(el)
            elif tag == "select":
                Select(el).select_by_value(str(value).lower() if isinstance(value, bool) else str(value))
            else:
                text = str(value).lower() if isinstance(value, bool) else str(value)
                el.clear()
                if text:
                    el.send_keys(text)
        self._click(self._by_label("launch"))
        answered = self._wait(lambda s: self._answered(pre, s), timeout, "the launch to be answered")
        if os.environ.get("MAL_UI_TIMING") == "1":
            print(f"[timing] launch answered: state={answered['state']} alert={answered['alert']} pre_state={pre['state']}",
                  file=sys.__stderr__)

    @staticmethod
    def _answered(pre: dict, now: dict) -> bool:
        return (now["alert"] is not None and now["alert"] != pre["alert"]) or \
            (now["state"], now["day"], now["daysTotal"], now["options"]) != \
            (pre["state"], pre["day"], pre["daysTotal"], pre["options"])

    # ------------------------------------------------------------------ state ---
    def state(self) -> str:
        return self._snap()["state"]

    def day(self) -> int:
        return int(self._snap()["day"])

    def days_total(self) -> int:
        return int(self._snap()["daysTotal"])

    def simulation_exists(self) -> bool:
        return self.state() != "none"

    def completed_days(self) -> int:
        """Days completed = the day shown (a failed day D+1 leaves D completed)."""
        return self.day()

    def options_shown(self) -> dict:
        opts = self._snap()["options"]
        if opts is None:
            raise RuntimeError('the page has no <dl aria-label="options shown">')
        return {k: _typed(k, v) for k, v in opts.items()}

    def summary(self, day: int | None = None) -> dict | None:
        """The "Now" summary of the day shown (key `day` = that day). F1 shows no other day:
        asking for a different one raises LookupError."""
        s = self._snap()
        if s["summary"] is None:
            return None
        if day is not None and day != s["day"]:
            raise LookupError(f"the summary shown is of day {s['day']}, not of day {day}")
        out = {"day": int(s["day"]), **{k: v for k, v in s["summary"].items()}}
        if "infectious" in out:                      # the DSL says infectious_adults, the contract says infectious
            out["infectious_adults"] = out["infectious"]
        return out

    @traced("ui.series")
    def series(self, kind: str) -> list:
        """The points of a series of the page, one per completed day, in day order. `population` gives adults,
        eggs, larvae and pupae; `weather` gives rain, temperature and moisture (the last 90 days). The transmission
        series are only checked for their presence (`series_shown`): their values are not read yet."""
        if kind not in ("population", "weather"):
            raise NotImplementedError(f"empty SUT: ui.series({kind!r}) (no reading of that series yet)")
        self._snap()
        points = self._driver().execute_script(_SERIES_JS + "\n", SERIES_NAME[kind])
        if points is None:
            raise RuntimeError(f'the page has no <div aria-label="{SERIES_NAME[kind]} series">')
        return points

    def series_shown(self, kind: str) -> bool:
        """True when the page shows the block of that series (contract section 4, the transmission blocks)."""
        if kind not in SERIES_NAME:
            raise NotImplementedError(f"empty SUT: ui.series_shown({kind!r})")
        self._snap()
        return bool(self._driver().execute_script(
            'return document.querySelector(\'[aria-label="\' + arguments[0] + \' series"]\') !== null;',
            SERIES_NAME[kind]))

    def no_days_notice(self, kind: str) -> bool:
        """True when the block of that series says it has no completed day yet."""
        self._snap()
        return bool(self._driver().execute_script(
            'return document.querySelector(\'[aria-label="\' + arguments[0] + \' series"] [data-no-days]\') !== null;',
            SERIES_NAME[kind]))

    # ------------------------------------------------------------------ controls ---
    def tools_offered(self) -> set:
        """Names of the offered controls: each element with data-offered="true" and not disabled, by aria-label
        with spaces as underscores ("continue", "pause", "continue_until", ...), plus "launch" when the launch button
        is enabled (the contract gives launch no data-offered)."""
        s = self._snap()
        tools = {label.replace(" ", "_") for label in s["offered"]}
        if s["launchEnabled"]:
            tools.add("launch")
        return tools

    def tools_offered_with_state(self) -> tuple:
        """(state, offered tools) from ONE page snapshot, so the two cannot belong to different moments."""
        s = self._snap()
        tools = {label.replace(" ", "_") for label in s["offered"]}
        if s["launchEnabled"]:
            tools.add("launch")
        return s["state"], tools

    def _offered(self, label: str) -> bool:
        return label in self._snap()["offered"]

    @traced("ui.continue")
    def continue_(self, until: int | None = None, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        """Presses "continue", or types the day in "continue until day" and presses "continue until".
        Returns when the page answered (alert, or a change of state or day)."""
        label = "continue" if until is None else "continue until"
        if not self._offered(label):
            raise RuntimeError(f"{label!r} is not offered in state {self.state()!r}")
        pre = self._snap()
        if until is not None:
            box = self._by_label("continue until day")
            box.clear()
            box.send_keys(str(until))
        self._click(self._by_label(label))
        self._wait(lambda s: (s["alert"] is not None and s["alert"] != pre["alert"]) or
                   (s["state"], s["day"]) != (pre["state"], pre["day"]), timeout, f"{label!r} to be answered")

    def pause(self) -> None:
        """Presses "pause". When it is not offered (already paused or finished) there is nothing to press (L13)."""
        if self._offered("pause"):
            self._click(self._by_label("pause"))
            # the click is answered by the app a moment later: return once the page no longer says "running"
            # (pausing, or already paused), so a check made right after sees the pause that was asked for
            self._wait(lambda s: s["state"] != "running", 5.0, "the page to answer the pause")

    @traced("ui.wait_until_day_beyond")
    def wait_until_day_beyond(self, n: int, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        self._wait(lambda s: s["day"] is not None and s["day"] > n, timeout, f"the day to go beyond {n}")

    @traced("ui.wait_until_state")
    def wait_until_state(self, state: str, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        def reached(s):
            if s["state"] == state:
                return True
            if s["state"] in TERMINAL:   # a terminal state never changes: do not wait the whole timeout
                raise AssertionError(f"waiting for {state!r} but the simulation is {s['state']!r} at day {s['day']}")
            return False
        self._wait(reached, timeout, f"state {state!r}")

    @traced("ui.hold_for")
    def hold_for(self, seconds: float) -> None:
        time.sleep(seconds)

    # ------------------------------------------------------------------ map ---
    def map_cells(self) -> int:
        return self._grid()["n"]

    def map_sum(self) -> int:
        return int(self._grid()["sum"])

    def map_label_day(self) -> int:
        return int(self._grid()["day"])

    def region_size(self) -> tuple:
        g = self._grid()
        return int(g["rows"]), int(g["cols"])

    def adults_by_cell(self) -> dict:
        return {(int(r), int(c)): int(a) for r, c, a in self._grid(cells=True)["cells"]}

    def scale_label(self, kind: str = "map") -> dict:
        """The text and the `data-log` flag of the scale of the map or of the population series."""
        if kind not in SCALE_NAME:
            raise NotImplementedError(f"empty SUT: ui.scale_label({kind!r})")
        self._snap()
        s = self._driver().execute_script(
            'const e = document.querySelector(\'[aria-label="\' + arguments[0] + \'"]\');'
            ' return e === null ? null : {log: e.getAttribute("data-log") === "true", text: e.textContent.trim()};',
            SCALE_NAME[kind])
        if s is None:
            raise RuntimeError(f'the page has no [aria-label="{SCALE_NAME[kind]}"]')
        return s

    def view_mode(self) -> str:
        """`individuals` when the view holds one cell, `aggregates` otherwise (the grid's data-mode)."""
        from selenium.webdriver.common.by import By
        grid = self._driver().find_element(By.CSS_SELECTOR, '[role="grid"][aria-label="map"]')
        return grid.get_attribute("data-mode")

    def view_cells(self) -> list:
        """The cells the map holds now (what the backend sent for the view)."""
        return [(int(r), int(c)) for r, c, _ in self._grid(cells=True)["cells"]]

    def _grid(self, cells: bool = False) -> dict:
        g = self._snap(cells)["grid"]
        if g is None:
            raise RuntimeError('the page has no <div role="grid" aria-label="map">')
        return g

    # ------------------------------------------------------------------ edits (F5) ---
    def _edit_answered(self, pre: dict, timeout: float, what: str) -> dict:
        """Waits until the page has answered the last edit (its `data-edits` counter went up)."""
        return self._wait(lambda s: (s["edits"] or 0) > (pre["edits"] or 0), timeout, what)

    def set_constant(self, key: str, value, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        """"set constant" -> the constant form -> the path and the value -> "apply constant"; returns when answered."""
        if not self._offered("set constant"):
            raise RuntimeError(f"'set constant' is not offered in state {self.state()!r}")
        path = CONSTANT_PATH.get(key, key)
        self._click(self._by_label("set constant"))
        form = self._by_label("constant form")
        name = self._by_label("constant", form)
        name.clear()
        name.send_keys(path)
        field = self._by_label("value", form)
        field.clear()
        field.send_keys(str(value))
        pre = self._snap()
        self._click(self._by_label("apply constant", form))
        self._edit_answered(pre, timeout, "the constant to be answered")

    def _placement(self):
        return self._by_label("placement")

    def _grid_cell(self, cell):
        from selenium.webdriver.common.by import By
        row, col = cell
        return self._driver().find_element(
            By.CSS_SELECTOR, f'[role="grid"][aria-label="map"] [role="gridcell"][data-row="{row}"][data-col="{col}"]')

    def begin_add(self, kind: str, cell, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        """"add", then the cell: the view holds only that cell and the placement frame is shown (A6)."""
        if kind not in ADD_KINDS:
            raise ValueError(f"the add form offers {sorted(ADD_KINDS)}, not {kind!r}")
        if not self._offered("add"):
            raise RuntimeError(f"'add' is not offered in state {self.state()!r}")
        self._click(self._by_label("add"))
        self._click(self._grid_cell(cell))
        self._wait(lambda s: s["placement"] == [cell[0], cell[1]], timeout, f"the placement of cell {cell}")

    def _click_in_placement(self, fx: float, fy: float) -> None:
        """One click at the fraction (fx, fy) of the cell (fy from its north border), at the frame's offset."""
        frame = self._placement()
        geo = self._driver().execute_script(
            "const f = arguments[0].getBoundingClientRect();"
            "const c = arguments[0].querySelector('[aria-label=\"placement cell\"]').getBoundingClientRect();"
            "arguments[0].scrollIntoView({block: 'center'});"
            "return {left: c.left - f.left, top: c.top - f.top, w: c.width, h: c.height, fw: f.width, fh: f.height};", frame)
        # Selenium's offset of move_to_element_with_offset is measured from the element's CENTRE (W3C origin "element")
        dx = geo["left"] + fx * geo["w"] - geo["fw"] / 2
        dy = geo["top"] + fy * geo["h"] - geo["fh"] / 2
        from selenium.webdriver.common.action_chains import ActionChains
        ActionChains(self._driver()).move_to_element_with_offset(frame, dx, dy).click().perform()

    def add(self, kind: str, cell, position, spec=None, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        """Adds one individual per position (a tuple, or a list of tuples in one action) in `cell`; returns when answered.
        A click the page refuses (outside the cell) is answered by the page itself: the confirm is then not pressed."""
        from selenium.webdriver.support.ui import Select
        if self._snap()["placement"] != [cell[0], cell[1]]:
            self.begin_add(kind, cell, timeout)
        positions = [position] if isinstance(position, tuple) else list(position)
        form = self._by_label("add form")
        for fx, fy in positions:
            if 0 <= fx < 1 and 0 <= fy < 1:
                self._click_in_placement(fx, fy)
            else:
                # the zoomed cell fills the stage, so a point outside it cannot be clicked: the typed position
                # (the page's alternative to the click) is where the page refuses it
                for label, v in (("add x in cell", fx), ("add y in cell", fy)):
                    box = self._by_label(label, form) if form.find_elements("css selector", f'[aria-label="{label}"]') \
                        else self._by_label(label)
                    self._click(box)
                    box.clear()
                    box.send_keys(str(v))
                self._click(self._by_label("add position", form) if form.find_elements(
                    "css selector", '[aria-label="add position"]') else self._by_label("add position"))
        Select(self._by_label("kind", form)).select_by_value(kind)
        if kind == "mosquito":                       # a pool has no sex
            Select(self._by_label("sex", form)).select_by_value((spec or {}).get("sex", "female"))
        if self._snap()["alert"] is not None:
            return
        pre = self._snap()
        self._click(self._by_label("confirm add", form))
        self._edit_answered(pre, timeout, "the addition to be answered")

    def remove(self, kind: str, id: int, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        """The remove button of one listed individual; returns when the page answered, accepted or refused (L38, L40)."""
        from selenium.common.exceptions import NoSuchElementException
        from selenium.webdriver.common.by import By
        from selenium.common.exceptions import StaleElementReferenceException
        sel = f'button[aria-label="remove"][data-kind="{kind}"][data-id="{id}"]'
        end = time.monotonic() + timeout
        pre = self._snap()
        while True:   # the page re-renders on each update: the button can be replaced between find and click
            try:
                self._click(self._driver().find_element(By.CSS_SELECTOR, sel))
                break
            except NoSuchElementException:
                raise LookupError(f"no {kind} {id} is listed with a remove button") from None
            except StaleElementReferenceException:
                if time.monotonic() >= end:
                    raise
                time.sleep(POLL_S)
        self._edit_answered(pre, timeout, f"the removal of {kind} {id} to be answered")

    def edit(self, kind: str, id: int, changes: dict, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        """Edits one listed individual through its own control: a person's state (the `state` select of the person)."""
        from selenium.common.exceptions import NoSuchElementException
        from selenium.webdriver.common.by import By
        if kind != "person" or set(changes) != {"state"}:
            raise ValueError(f"the page edits a person's state only, not {kind!r} {sorted(changes)}")
        try:
            select = self._driver().find_element(
                By.CSS_SELECTOR, f'select[aria-label="state"][data-kind="person"][data-id="{id}"]')
        except NoSuchElementException:
            raise LookupError(f"no person {id} is listed with a state") from None
        pre = self._snap()
        self._driver().execute_script(
            "arguments[0].scrollIntoView({block: 'center'}); arguments[0].value = arguments[1];"
            "arguments[0].dispatchEvent(new Event('change', {bubbles: true}));", select, changes["state"])
        self._edit_answered(pre, timeout, f"the edit of person {id} to be answered")

    def changes(self) -> list:
        """The accepted changes of the simulation, in order: {day, kind, target, value} (the list of the page)."""
        return [{"day": int(c["day"]), "kind": c["kind"], "target": c["target"], "value": c["value"]}
                for c in self._snap()["changes"]]

    def population_snapshot(self) -> dict:
        s = self.summary()
        return {k: int(s[k]) for k in ("males", "females", "people", "pools")}

    def placement_limited_to(self, cell) -> bool:
        """True when the placement frame is for that cell and the view holds only that cell."""
        return self._snap()["placement"] == [cell[0], cell[1]] and \
            [(int(r), int(c)) for r, c, _ in self._grid(cells=True)["cells"]] == [(cell[0], cell[1])]

    # ------------------------------------------------------------------ zoom (contract section 4) ---
    def _expected_view(self, rows, cols, region: tuple) -> set:
        """The cells an inclusive view holds, clipped to the grid (empty when it holds none)."""
        R, C = region
        r0, r1 = max(rows[0], 0), min(rows[1], R - 1)
        c0, c1 = max(cols[0], 0), min(cols[1], C - 1)
        return {(r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)}

    def _settled(self, expected: set, one_cell: bool) -> bool:
        """The map shows exactly the expected cells and the individuals are there (one cell) or absent."""
        s = self._snap(cells=True)
        g = s["grid"]
        if g is None:
            return False
        held = {(int(r), int(c)) for r, c, _ in g["cells"]}
        return held == expected and bool(s["individuals"]) == one_cell

    def _zoom_to(self, rows, cols, timeout: float) -> None:
        """A range of cells, by the keyboard as a reader takes it (the numeric fields are retired, 2026-12-20): the whole
        map first ("Show whole map"), then Shift+Enter on the two corner cells, and the driver waits for the view."""
        self.zoom_out(timeout)   # the whole map is there before the corners are looked for
        g = self._snap(cells=True)["grid"]
        R, C = int(g["rows"]), int(g["cols"])
        # the keyboard takes corners on the map only: a range that runs past its edge is clipped to it (L21's outcome)
        r0, r1 = max(min(rows), 0), min(max(rows), R - 1)
        c0, c1 = max(min(cols), 0), min(max(cols), C - 1)
        if r0 > r1 or c0 > c1:
            raise ValueError(f"the range rows {rows} x cols {cols} holds no cell of the {R} x {C} map")
        self._shift_enter_cell((r0, c0))
        self._shift_enter_cell((r1, c1))
        self._await_view((r0, r1), (c0, c1), timeout)

    def _shift_enter_cell(self, cell) -> None:
        """Shift+Enter on the gridcell of `cell`: the keyboard's range gesture (the first corner, then the second)."""
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.common.keys import Keys
        from selenium.common.exceptions import StaleElementReferenceException
        # the page rebuilds its cells when the backend answers: a cell found just before can be gone, so it is found again
        for _ in range(50):
            try:
                el = self._grid_cell(cell)
                # the focus goes to the cell by script: send_keys_to_element would CLICK it first (W3C actions), and a click
                # opens the cell's menu instead of being the keyboard's gesture
                self._driver().execute_script("arguments[0].scrollIntoView({block: 'center'}); arguments[0].focus();", el)
                (ActionChains(self._driver()).key_down(Keys.SHIFT).send_keys(Keys.ENTER).key_up(Keys.SHIFT).perform())
                return
            except StaleElementReferenceException:
                time.sleep(0.1)
        raise RuntimeError(f"the cell {cell} kept going stale: the view does not settle")

    @traced("ui.await_view")
    def _await_view(self, rows, cols, timeout: float) -> None:
        g = self._snap(cells=True)["grid"]
        if g is None:
            raise RuntimeError('the page has no <div role="grid" aria-label="map">: no view to zoom on')
        region = (int(g["rows"]), int(g["cols"]))
        expected = self._expected_view(rows, cols, region)
        one_cell = len(expected) == 1
        end = time.monotonic() + timeout
        t0, polls = time.monotonic(), 0
        while not self._settled(expected, one_cell):
            polls += 1
            if time.monotonic() >= end:
                raise TimeoutError(f"timed out after {timeout} s waiting for the view {rows} x {cols}")
            time.sleep(POLL_S)
        if os.environ.get("MAL_UI_TIMING") == "1":
            print(f"[timing] await_view rows={rows} cols={cols} cells={len(expected)} polls={polls} "
                  f"secs={time.monotonic() - t0:.2f}", file=sys.__stderr__)

    @traced("ui.zoom_on")
    def zoom_on(self, rows, cols, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        """Zooms on the inclusive cell ranges (rows, cols), 0-based; returns when the page shows exactly those cells."""
        self._zoom_to(rows, cols, timeout)

    @traced("ui.zoom_out")
    def zoom_out(self, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        """Back to the whole territory."""
        self._click(self._by_label("show whole map"))
        g = self._snap(cells=True)["grid"]
        self._await_view((0, int(g["rows"]) - 1), (0, int(g["cols"]) - 1), timeout)

    # ------------------------------------------------------------------ zoom gestures (the wheel and the drag) ---
    # The map zooms by the mouse wheel and pans by a drag: no buttons (contract section 4, "Nota de zoom por rueda y
    # arrastre"). These two methods are the driver's only gestures on the map; every scenario that zooms or moves the map
    # by the pointer goes through them. The numeric fields (zoom_on) stay the way to an exact range of cells.
    def _map_stage(self):
        """The map's stage: the parent of the grid (``[role="grid"][aria-label="map"]``), the box the pointer acts on."""
        from selenium.webdriver.common.by import By
        return self._by_label("map").find_element(By.XPATH, "./..")

    @traced("ui.zoom_by_wheel")
    def zoom_by_wheel(self, zoom_in: bool, target=None, dx: float = 0, dy: float = 0) -> None:
        """One notch of the mouse wheel over the map: up (``zoom_in``) zooms in, down zooms out. The pointer is `dx`, `dy` px
        from the centre of `target` (the stage by default). The page zooms around the pointer, one step per 100 px of wheel."""
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.common.actions.wheel_input import ScrollOrigin
        element = target if target is not None else self._map_stage()
        self._driver().execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
        notch = -100 if zoom_in else 100
        origin = ScrollOrigin.from_element(element, int(dx), int(dy))
        ActionChains(self._driver()).scroll_from_origin(origin, 0, notch).perform()

    @traced("ui.drag_map")
    def drag_map(self, dx: float, dy: float, start=(0, 0), target=None) -> None:
        """A drag over the map: the button is pressed `start` px from the centre of `target` (the stage by default), moved
        by (`dx`, `dy`) px in two moves, and released. Without a move past the page's threshold it would be a click."""
        from selenium.webdriver.common.action_chains import ActionChains
        element = target if target is not None else self._map_stage()
        self._driver().execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
        half_x, half_y = int(dx) // 2, int(dy) // 2
        (ActionChains(self._driver()).move_to_element_with_offset(element, int(start[0]), int(start[1])).click_and_hold()
         .move_by_offset(half_x, half_y).move_by_offset(int(dx) - half_x, int(dy) - half_y).release().perform())

    # ------------------------------------------------------------------ individuals (contract section 4) ---
    @traced("ui.listed")
    def listed(self, kind: str) -> list:
        """The entries of one kind listed in the cell in view (`li[data-kind]` inside the individuals section; the
        changes list has `li[data-kind]` too, and it is not a listing of individuals), with their data attributes as keys."""
        raw = self._driver().execute_script(
            "return Array.from(document.querySelectorAll('section[aria-label=\"individuals\"] li[data-kind]'))"
            ".filter((li) => li.dataset.kind === arguments[0])"
            ".map((li) => Object.fromEntries(Array.from(li.attributes).filter((a) => a.name.startsWith('data-'))"
            ".map((a) => [a.name.slice(5), a.value])));", kind)
        return [_entry(e) for e in raw]

    def no_mosquitoes_notice(self) -> bool:
        from selenium.webdriver.common.by import By
        return bool(self._driver().find_elements(By.CSS_SELECTOR, "[data-no-mosquitoes]"))

    @traced("ui.open_individual")
    def open_individual(self, kind: str, id: int, timeout: float = DEFAULT_TIMEOUT_S) -> dict:
        """Opens the detail of one listed individual and returns its fields (`dd[data-field]`)."""
        from selenium.common.exceptions import StaleElementReferenceException
        from selenium.webdriver.common.by import By
        sel = f'section[aria-label="individual detail"][data-kind="{kind}"][data-id="{id}"] dd[data-field]'
        end = time.monotonic() + timeout
        # the page re-renders on each update: a button found just before can be replaced before the click
        while True:
            try:
                self._click(self._driver().find_element(
                    By.CSS_SELECTOR, f'button[aria-label="open"][data-kind="{kind}"][data-id="{id}"]'))
                break
            except StaleElementReferenceException:
                if time.monotonic() >= end:
                    raise
                time.sleep(POLL_S)
        while True:
            found = self._driver().find_elements(By.CSS_SELECTOR, sel)
            if found:
                return {e.get_attribute("data-field"): _typed_field(e.get_attribute("data-field"), e.get_attribute("data-value"))
                        for e in found}
            if time.monotonic() >= end:
                raise TimeoutError(f"timed out after {timeout} s waiting for the detail of {kind} {id}")
            time.sleep(POLL_S)

    @traced("ui.find_cell")
    def _find_cell(self, want, most_first: bool, limit: int = 25) -> tuple:
        """A cell whose adults satisfy `want`, and which lists at least one person when zoomed on it. The view is
        taken whole first; each candidate is zoomed on (the scenario zooms on the cell it is given anyway)."""
        self.zoom_out()
        grid = self._grid(cells=True)
        cands = [(int(r), int(c), int(a)) for r, c, a in grid["cells"] if want(int(a))]
        cands.sort(key=lambda t: ((-t[2]) if most_first else 0, t[0], t[1]))
        for r, c, _ in cands[:limit]:
            self.zoom_on((r, r), (c, c))
            if self.listed("person"):
                return (r, c)
        raise AssertionError(f"no cell among {min(len(cands), limit)} candidates lists a person with the wanted adults")

    def find_cell_with_mosquitoes(self, minimum: int = 1) -> tuple:
        return self._find_cell(lambda a: a >= minimum, most_first=True)

    def find_cell_without_mosquitoes(self) -> tuple:
        return self._find_cell(lambda a: a == 0, most_first=False)

    def find_cell_with_person(self) -> tuple:
        """A cell that lists at least one person (the most populated first)."""
        return self._find_cell(lambda a: True, most_first=True)

    # ------------------------------------------------------------------ errors ---
    def error_shown(self) -> bool:
        return self._snap()["alert"] is not None

    def reason(self) -> str | None:
        """The domain phrase of the visible error (``data-reason``), or None when no error is shown."""
        a = self._snap()["alert"]
        if a is None:
            return None
        return a["reason"] or a["text"]

    def message_names(self) -> list:
        """The option(s) the visible error names (``data-option``), in the form's wording and in the key wording
        ("seeding mode" and "seeding_mode"; "rollouts" and "n_rollouts")."""
        a = self._snap()["alert"]
        if a is None or not a["option"]:
            return []
        raw = a["option"].strip()
        names = {raw, raw.replace("_", " "), raw.replace(" ", "_")}
        if raw.replace("_", " ") == "n rollouts":
            names.add("rollouts")
        return sorted(names)

    def failed_day(self) -> int | None:
        """The day during which the engine failed. The contract's DOM has no attribute for it, so: an optional
        ``data-failed-day`` (status or alert) when the page offers it, else the day after the last completed one."""
        s = self._snap()
        if s["state"] != "failed":
            return None
        for v in (s["failedDay"], (s["alert"] or {}).get("failedDay")):
            if v is not None:
                return int(v)
        return int(s["day"]) + 1

    # ------------------------------------------------------------------ updates ---
    @traced("ui.observe_updates")
    def observe_updates(self, n: int, timeout: float = DEFAULT_TIMEOUT_S) -> list:
        """The next `n` published day-boundary updates (one per distinct day), sampled by the page's own DOM
        mutations (never by a timer). Each is {state, day, days_total, <summary metrics>, map_sum, map_label_day,
        view_cells}; the whole map is the view in F1."""
        self._snap()
        start = len(self._boundaries())
        end = time.monotonic() + timeout
        while True:
            fresh = self._boundaries()[start:]
            if len(fresh) >= n:
                break
            if time.monotonic() >= end:
                raise TimeoutError(f"timed out after {timeout} s waiting for {n} updates (got {len(fresh)})")
            time.sleep(POLL_S)
        return [{"state": e["state"], "day": e["day"], "days_total": e["daysTotal"], **(e["summary"] or {}),
                 "map_sum": e["mapSum"], "map_label_day": e["mapDay"],
                 "view_cells": [tuple(c) for c in e["cells"]]} for e in fresh[:n]]

    def _boundaries(self) -> list:
        log = self._driver().execute_script(_LOG)
        return [e for i, e in enumerate(log) if i == 0 or e["day"] != log[i - 1]["day"]]

    # ------------------------------------------------- completeness (plan abm-en-directo, Grupo I: L49-L55) ---
    # Added by the extension of 2026-12-14; the operations above are unchanged. The panel is `constants-panel.ts`,
    # the edit controls of an individual are `entity-editor.ts` (contract section 4, the additions).
    def _when_present(self, selector: str, timeout: float, what: str) -> None:
        """Waits until an element matches the selector (the page renders after an update, not at once)."""
        end = time.monotonic() + timeout
        while not self._driver().execute_script("return document.querySelector(arguments[0]) !== null;", selector):
            if time.monotonic() >= end:
                raise LookupError(f"{what} is not on the page: {selector}")
            time.sleep(POLL_S)

    def _panel_row(self, path: str):
        from selenium.common.exceptions import NoSuchElementException
        from selenium.webdriver.common.by import By
        selector = f'section[aria-label="constants panel"] li[data-path="{path}"]'
        self._when_present(selector, DEFAULT_TIMEOUT_S, f"the constants panel row of {path}")
        try:
            return self._driver().find_element(By.CSS_SELECTOR, selector)
        except NoSuchElementException:
            raise LookupError(f"the constants panel does not list {path}") from None

    def panel_value(self, path: str) -> str:
        """The value the panel shows for a constant, as text (`data-value`)."""
        from selenium.webdriver.common.by import By
        return self._panel_row(path).find_element(By.CSS_SELECTOR, "[data-value]").get_attribute("data-value")

    def panel_editable(self, path: str) -> bool:
        return self._panel_row(path).get_attribute("data-editable") == "true"

    def panel_offers_edit(self, path: str) -> bool:
        """True when the row has a value field and an apply button."""
        from selenium.webdriver.common.by import By
        row = self._panel_row(path)
        return bool(row.find_elements(By.CSS_SELECTOR, 'input[aria-label="constant value"]')) and \
            bool(row.find_elements(By.CSS_SELECTOR, 'button[aria-label="apply value"]'))

    def panel_reason(self, path: str) -> str:
        """Why the constant cannot be changed now (`data-reason` of the row), or "" when it can."""
        from selenium.webdriver.common.by import By
        spans = self._panel_row(path).find_elements(By.CSS_SELECTOR, "[data-reason]")
        return spans[0].get_attribute("data-reason") or "" if spans else ""

    def panel_set(self, path: str, value, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        """Types a value in the row of a constant and applies it; returns when the page answered (accepted or refused)."""
        row = f'section[aria-label="constants panel"] li[data-path="{path}"]'
        self._when_present(f'{row} button[aria-label="apply value"]', timeout, f"the apply button of {path}")
        pre = self._snap()
        self._act(f'{row} input[aria-label="constant value"]', f'{row} button[aria-label="apply value"]', str(value))
        self._edit_answered(pre, timeout, f"the edit of {path} from the panel to be answered")
        # the panel reads the value again once the page has the answer: wait for the row to show the value or the refusal
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.panel_value(path) == str(value) or self.error_shown():
                return
            time.sleep(POLL_S)

    def panel_wait_offers_edit(self, path: str, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        """Waits until the row of a constant offers its edit (the panel reads the constants again after a pause)."""
        end = time.monotonic() + timeout
        while True:
            if self.panel_offers_edit(path) and self.panel_editable(path):
                return
            if time.monotonic() >= end:
                row = self._driver().execute_script(
                    "const r = document.querySelector(arguments[0]); return r ? Object.fromEntries("
                    "Array.from(r.attributes).map((a) => [a.name, a.value])) : null;",
                    f'section[aria-label="constants panel"] li[data-path="{path}"]')
                state = self._snap()["state"]
                raise TimeoutError(f"the panel does not offer an edit of {path} within {timeout} s; "
                                   f"page state {state!r}, row {row}")
            time.sleep(POLL_S)

    def _act(self, control: str, button: str, value: str) -> None:
        """Sets a value in a control and clicks a button, in one script (the page may render again in between)."""
        self._driver().execute_script(
            "const c = document.querySelector(arguments[0]); c.scrollIntoView({block: 'center'});"
            "c.value = arguments[2]; c.dispatchEvent(new Event('input', {bubbles: true}));"
            "document.querySelector(arguments[1]).click();", control, button, value)

    def _set_and_change(self, control: str, value: str) -> None:
        self._driver().execute_script(
            "const c = document.querySelector(arguments[0]); c.scrollIntoView({block: 'center'});"
            "c.value = arguments[1]; c.dispatchEvent(new Event('change', {bubbles: true}));", control, value)

    def panel_filter(self, text: str) -> None:
        field = self._by_label("filter constants")
        field.clear()
        if text:
            field.send_keys(text)

    def panel_shown(self) -> list:
        """The paths of the constants the panel shows (not hidden by the filter)."""
        return self._driver().execute_script(
            "return Array.from(document.querySelectorAll('section[aria-label=\"constants panel\"] li[data-path]'))"
            ".filter((li) => !li.hidden).map((li) => li.getAttribute('data-path'));")

    def panel_groups(self) -> list:
        """The names of the groups (sections of the configuration) the panel shows, in order."""
        return self._driver().execute_script(
            "return Array.from(document.querySelectorAll('section[aria-label=\"constants panel\"] section[data-group]'))"
            ".filter((g) => !g.hidden).map((g) => g.getAttribute('data-group'));")

    def panel_group_count(self) -> int:
        """How many constants the panel lists in all (hidden or not)."""
        return int(self._driver().execute_script(
            "return document.querySelectorAll('section[aria-label=\"constants panel\"] li[data-path]').length;"))

    def _individual_box(self, label: str, kind: str, id: int):
        from selenium.common.exceptions import NoSuchElementException
        from selenium.webdriver.common.by import By
        try:
            return self._driver().find_element(
                By.CSS_SELECTOR, f'div[aria-label="{label}"][data-kind="{kind}"][data-id="{id}"]')
        except NoSuchElementException:
            raise LookupError(f"no {kind} {id} has its edit controls on the page") from None

    def _set_control(self, control, value) -> None:
        self._driver().execute_script(
            "arguments[0].scrollIntoView({block: 'center'}); arguments[0].value = arguments[1];"
            "arguments[0].dispatchEvent(new Event('change', {bubbles: true}));", control, str(value))

    def edit_mosquito_state(self, id: int, field: str, value: str, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        """A mosquito's gonotrophic state (`field` = gonotrophic_state) through the controls of its detail (L52)."""
        from selenium.webdriver.common.by import By
        if field != "gonotrophic_state":
            raise ValueError(f"only the gonotrophic state is edited here, not {field!r}")
        self.open_individual("mosquito", id)
        box = f'div[aria-label="edit mosquito"][data-kind="mosquito"][data-id="{id}"]'
        self._when_present(f'{box} select[aria-label="gonotrophic state"]', timeout, f"the edit controls of mosquito {id}")
        pre = self._snap()
        self._set_and_change(f'{box} select[aria-label="gonotrophic state"]', value)
        self._edit_answered(pre, timeout, f"the gonotrophic state of mosquito {id} to be answered")

    def edit_pool_area(self, id: int, area: float, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        """A breeding pool's area through its controls in the listing of its cell (L53)."""
        box = f'div[aria-label="edit pool"][data-kind="pool"][data-id="{id}"]'
        self._when_present(f'{box} button[aria-label="apply area"]', timeout, f"the edit controls of pool {id}")
        pre = self._snap()
        self._act(f'{box} input[aria-label="area m2"]', f'{box} button[aria-label="apply area"]', str(area))
        self._edit_answered(pre, timeout, f"the area of pool {id} to be answered")

    def move_person(self, id: int, cell, timeout: float = DEFAULT_TIMEOUT_S) -> None:
        """Moves a person to another cell through her or his move controls (L54)."""
        box = f'div[aria-label="edit person"][data-kind="person"][data-id="{id}"]'
        self._when_present(f'{box} button[aria-label="apply move"]', timeout, f"the move controls of person {id}")
        pre = self._snap()
        self._set_and_change(f'{box} input[aria-label="move to row"]', str(cell[0]))
        self._set_and_change(f'{box} input[aria-label="move to column"]', str(cell[1]))
        self._driver().execute_script("document.querySelector(arguments[0]).click();", f'{box} button[aria-label="apply move"]')
        self._edit_answered(pre, timeout, f"the move of person {id} to be answered")

    def _find_cell_listing(self, kind: str, limit: int = 60) -> tuple:
        """A cell that lists at least one entry of `kind` when zoomed on it (the most populated first)."""
        self.zoom_out()
        grid = self._grid(cells=True)
        cands = sorted(((int(r), int(c), int(a)) for r, c, a in grid["cells"]), key=lambda t: (-t[2], t[0], t[1]))
        for r, c, _ in cands[:limit]:
            self.zoom_on((r, r), (c, c))
            if self.listed(kind):
                return (r, c)
        raise AssertionError(f"no cell among {min(len(cands), limit)} candidates lists a {kind}")

    def find_cell_with_pool(self) -> tuple:
        return self._find_cell_listing("pool")

    def change_entries(self, kind: str) -> list:
        """The changes of the list of one kind (`kind`), in order."""
        return [c for c in self.changes() if c["kind"] == kind]


    # -------------------------------------------------------------- data preparation (plan mal-ui-datos, section 4) ---
    def _data_run_folder(self) -> Path:
        """A folder for this driver's scenario: each scenario starts from a new one (one driver per scenario)."""
        if getattr(self, "_run", None) is None:
            self._run = uuid.uuid4().hex[:8]
        return DATA_FIXTURE_ROOT / self._run

    @traced("ui.data.scratch_folder")
    def scratch_folder(self, name: str) -> str:
        folder = self._data_run_folder() / name
        folder.mkdir(parents=True, exist_ok=True)
        return str(folder)

    @traced("ui.data.workspace_fixture")
    def workspace_fixture(self, mode: str = "ok", real: bool = False) -> str:
        """The workspace of a scenario: the fake malariasim of `mode`, or the real checkout (`MAL_UI_REAL_WORKSPACE`)."""
        self._fixture_made = True
        if real:
            ws = str(real_workspace())
            self._workspace = ws
            return ws
        import data_fixtures
        ws = self._data_run_folder() / "ws"
        data_fixtures.make_workspace(ws, mode)
        self._workspace = str(ws)
        return str(ws)

    @traced("ui.data.set_job_mode")
    def set_job_mode(self, kind: str) -> None:
        import data_fixtures
        data_fixtures.set_mode(Path(self._workspace), kind)

    @traced("ui.data.forget_workspace")
    def forget_workspace(self) -> None:
        """Removes the saved workspace setting of the application (before the window opens)."""
        self._quit_session()
        app_setting_file().unlink(missing_ok=True)
        self._reset_app_data_folder()
        self._place_embedded_python()   # the first start of this scenario: the resource is placed here, as in _seed
        self._seeded = True  # a data scenario: the saved setting is not written again before the start
        self._driver()

    def _data_field(self, label: str):
        """An element of the Data screen by its aria-label: scoped to `#data-app`, because the simulation's launch form
        has fields with the same labels (`region`, `data root`)."""
        from selenium.webdriver.common.by import By
        return self._driver().find_element(By.CSS_SELECTOR, f'#data-app [aria-label="{label}"]')

    def _data_snap(self) -> dict:
        s = self._driver().execute_script(_DATA_JS)
        return s

    def _data_observe(self) -> None:
        self._driver().execute_script(_DATA_OBSERVE_JS)

    @traced("ui.data.open_data_screen")
    def open_data_screen(self) -> None:
        self._click(self._by_label("data screen"))
        self._when_present('#data-app [aria-label="data options"]', DATA_WAIT_S, "the data screen")

    @traced("ui.data.open_simulation_screen")
    def open_simulation_screen(self) -> None:
        self._click(self._by_label("simulation screen"))

    @traced("ui.data.set_workspace")
    def set_workspace(self, path: str) -> None:
        """Gives the workspace through the screen: the folder is typed and accepted or refused (DA10, DA11)."""
        self.open_data_screen()
        field = self._data_field("workspace path")
        field.clear()
        field.send_keys(path)
        self._click(self._data_field("set workspace"))
        end = time.monotonic() + DATA_WAIT_S
        while time.monotonic() < end:
            s = self._data_snap()
            # accepted (the folder shows as the workspace) or refused (an alert that names the workspace option: an
            # alert left by an earlier step does not count)
            if (s["workspace"] or {}).get("state") == "ok":
                return
            if s["alert"] is not None and s["alert"]["option"] == "workspace":
                return
            time.sleep(POLL_S)
        raise TimeoutError("the workspace was neither accepted nor refused")

    def _workspace_loaded(self) -> dict:
        """The data screen's workspace as the application loaded it: the page reads it asynchronously after it opens,
        so a read right after a (re)start waits for it."""
        end = time.monotonic() + DATA_WAIT_S
        while True:
            s = self._data_snap()
            if (s["workspace"] or {}).get("state") in ("ok", "missing") or time.monotonic() >= end:
                return s
            time.sleep(POLL_S)

    def workspace_debug(self) -> dict:
        """What the screen and the saved setting say (for the message of a failed workspace check)."""
        setting = app_setting_file()
        return {"screen": self._data_snap()["workspace"],
                "setting": setting.read_text() if setting.exists() else None}

    def workspace_state(self) -> str | None:
        ws = self._workspace_loaded()["workspace"]
        return ws["state"] if ws else None

    def workspace_path(self) -> str | None:
        ws = self._workspace_loaded()["workspace"]
        if not ws or ws["state"] != "ok":
            return None
        return ws["text"].removeprefix("Workspace:").strip()

    def workspace_asked(self) -> bool:
        return bool(self._workspace_loaded()["asked"])

    def data_alert(self) -> dict | None:
        """The visible alert of the data screen (`reason`, `option`); a failed job's reason when no alert is shown."""
        s = self._data_snap()
        if s["alert"] is not None:
            return {"reason": s["alert"]["reason"], "option": s["alert"]["option"]}
        if s["status"] and s["status"]["state"] == "failed":
            return {"reason": s["status"]["text"], "option": None}
        return None

    def _fill_data(self, options: dict) -> None:
        self._driver().execute_script('document.querySelector(\'#data-app [aria-label="advanced options"]\').open = true;')
        for key, label in DATA_FIELD.items():
            if key not in options:
                continue
            value = options[key]
            el = self._data_field(label)
            if str(value) == "":
                # an emptied field: the screen is told first that the user touched it (an `input` event: clear() fires none),
                # or the default of the region, which arrives asynchronously after the region field loses the focus, would
                # fill it again; and send_keys("") is refused by the driver ("Missing text parameter")
                self._driver().execute_script("arguments[0].dispatchEvent(new Event('input', {bubbles: true}));", el)
                el.clear()
                continue
            el.clear()
            el.send_keys(str(value))

    def _start_data(self, action: str, options: dict) -> None:
        self._data_observe()
        # a job that started is recognised by a change of the log (a new job clears it) or of the status: the lines of an
        # earlier job may still be on the screen, so a count of them proves nothing
        before = self._data_snap()
        self._fill_data(options)
        self._click(self._data_field(DATA_ACTION[action]))
        end = time.monotonic() + DATA_WAIT_S
        while time.monotonic() < end:
            s = self._data_snap()
            started = s["lines"] != before["lines"] or s["status"] != before["status"]
            if s["alert"] is not None or started:
                return
            time.sleep(POLL_S)
        raise TimeoutError(f"the {action} data job neither started nor was refused; screen: {self._data_snap()}")

    @traced("ui.data.prepare")
    def prepare_data(self, options: dict) -> None:
        self._start_data("prepare", options)

    @traced("ui.data.download")
    def download_data(self, options: dict) -> None:
        self._start_data("download", options)

    @traced("ui.data.ingest")
    def ingest_data(self, options: dict) -> None:
        self._start_data("ingest", options)

    @traced("ui.data.stop")
    def stop_data_job(self) -> None:
        self._click(self._data_field("stop data job"))

    def data_job_state(self) -> dict | None:
        return self._data_snap()["status"]

    @traced("ui.data.wait_state")
    def wait_data_job_state(self, state: str, within: float = DATA_WAIT_S) -> None:
        end = time.monotonic() + within
        status = None
        while time.monotonic() < end:
            status = self.data_job_state()
            if status and status["state"] == state:
                return
            time.sleep(POLL_S)
        raise TimeoutError(f"the data job did not reach {state!r} within {within} s; last state {status}")

    def failed_step(self) -> str | None:
        status = self.data_job_state()
        return status["failed"] if status else None

    def commands_received(self) -> list:
        """The argument lists of the steps the last job ran, read from the lines the screen shows (`$ <command>`).
        A job still running is waited for (a real download takes minutes): its later steps are not on the screen yet."""
        end = time.monotonic() + 900
        while time.monotonic() < end:
            status = self.data_job_state()
            if not status or status["state"] != "running":
                break
            time.sleep(POLL_S)
        out = []
        for line in self._data_snap()["lines"]:
            if line["stream"] == "app" and line["text"].startswith("$ "):
                tokens = shlex.split(line["text"][2:])
                idx = next((i for i, t in enumerate(tokens) if t in ("download", "ingest")), None)
                if idx is not None:
                    out.append(tokens[idx:])
        return out

    def log_lines_with_arrival(self, timeout: float = DATA_WAIT_S) -> list:
        """(text, arrived) of the lines of the log, `arrived` = the time the page showed each line (epoch seconds)."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            s = self._data_snap()
            if s["status"] and s["status"]["state"] != "running":
                break
            time.sleep(POLL_S)
        return [(line["text"], line["seen"]) for line in self._data_snap()["lines"] if line["stream"] != "app"]

    def job_processes_alive(self) -> int:
        """How many of the processes of the last `hang` job are alive (the pids the fake wrote in the workspace)."""
        import data_fixtures
        return sum(1 for pid in data_fixtures.job_pids(Path(self._workspace)) if data_fixtures.alive(pid))

    def downloaded_files_kept(self, region: str) -> bool:
        import data_fixtures
        return any(name.endswith("_population.tif") for name in data_fixtures.product_files(Path(self._workspace), region))

    def actions_offered(self) -> list:
        """The job actions the screen enables ('prepare', 'download', 'ingest')."""
        return [k for k, on in self._data_snap()["enabled"].items() if on]

    @traced("ui.data.seed_present")
    def seed_present_region(self, region: str) -> None:
        """The region's product is on disk, valid and registered (DA1): a download finds it present."""
        import data_fixtures
        data_fixtures.seed_present_region(Path(self._workspace), region)

    def region_ready(self, region: str) -> bool:
        """The region's manifest registers files, and every registered file is on disk (what a download and an ingest
        leave in the workspace)."""
        return self._region_files(region) is not None

    def region_debug(self, region: str) -> dict:
        folder = Path(self._workspace) / "data" / region
        manifest = folder / "manifest.json"
        return {"folder": str(folder), "manifest": manifest.exists(), "files": self._region_files(region)}

    def _region_files(self, region: str):
        import json
        manifest = Path(self._workspace) / "data" / region / "manifest.json"
        if not manifest.exists():
            return None
        datasets = json.loads(manifest.read_text()).get("datasets", {})
        names = [f for ds in datasets.values() for f in ds.get("files", {}).values()]
        folder = manifest.parent
        if not names or not all((folder / n).is_file() for n in names):
            return None
        return sorted(names)

    def data_failed(self) -> list:
        """The items the download did not obtain, as the screen shows them: `[{item, reason}]` (the retired list
        `data omitted` is not read any more: docs/ui-contract.md, section 6, note of the failure rule)."""
        from selenium.webdriver.common.by import By
        out = []
        for li in self._driver().find_elements(By.CSS_SELECTOR, '#data-app [aria-label="data failed"] li'):
            out.append({"item": li.get_attribute("data-item"), "reason": li.get_attribute("data-reason") or ""})
        return out

    def data_job_text(self) -> str:
        """The words of the job's status as the screen shows them, e.g. `Failed in download: <item>: <cause>`."""
        from selenium.webdriver.common.by import By
        return self._driver().find_element(By.CSS_SELECTOR, '#data-app [aria-label="data job"]').text

    def data_resumed(self) -> list:
        """The items the download found present and did not download again (the screen's resumed list)."""
        from selenium.webdriver.common.by import By
        return [li.get_attribute("data-item")
                for li in self._driver().find_elements(By.CSS_SELECTOR, '#data-app [aria-label="data resumed"] li')]

    def simulation_text_mentions(self, word: str) -> bool:
        text = self._driver().execute_script('const a = document.getElementById("app"); return a ? a.innerText : "";')
        return word.lower() in text.lower()

    # ------------------------------------------------ scale (plan abm-en-directo, Grupo J: L56-L61) ---
    # Added by the extension of 2026-12-19; the operations above are unchanged. The scale elements are read by
    # real_ui_escala.py (contract, section "Nota de escala").
    def scale(self):
        """The scale driver of the zoom: the scale bar, the cell size and the metric zoom (real_ui_escala.py)."""
        if getattr(self, "_escala", None) is None:
            from real_ui_escala import EscalaDriver  # lazy, like selenium: the host never imports it
            self._escala = EscalaDriver(self)
        return self._escala
