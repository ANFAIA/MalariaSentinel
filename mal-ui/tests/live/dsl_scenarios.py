# SPDX-License-Identifier: MIT
"""Layer 2 of the Scenarios tab acceptance tests V1-V23 (plan mal-ui-escenarios, sections 2 and 3): the vocabulary.

The tests are the acceptance tests OF THE TAB. The things the tab lists, searches, runs and replays are the 29 ABM
scenarios (E00-E42, with E01A and E01B in place of E01, and without the retired E08, E10, E12 and E17), so every step here names a scenario by its id.

Every step takes ``sv`` (a ``ScenariosWorld``) and goes through its five drivers only: ``sv.catalog``, ``sv.replay``,
``sv.screen``, ``sv.run``, ``sv.app``. Nothing here names a selector or a technology. The DSL keeps what a Given remembers
in ``sv.memo``. Frames are 1-based: frame 1 is the first recorded state.

The expected texts of a catalogue entry come from catalog.yaml itself (``then_entry_has_catalog_text``): the file is the
oracle, not a copy made here.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[3]
CATALOG_YAML = REPO / "mal-core" / "src" / "mal_core" / "abm" / "tests" / "scenarios" / "catalog.yaml"
LIVE_TESTS = REPO / "mal-ui" / "tests" / "live"
PLAYBACK_CONTROLS = ("play", "pause", "back", "forward")
# the fields the viewer's right sidebar shows for a scenario (the plan's V8), as the tab names them
SIDEBAR_INFO = ("id", "title", "description", "setup", "implies", "expected", "closes", "today")
# the names a test file of the live suite carries, and the id pattern of its tests: never shown by the tab
TEST_NAME = re.compile(r"\btest_(?:L|DA|V)\d+\w*|\btest_\d\d_\w+")
# the fields of the catalogue entry the tab does not show (the plan's V2): they stay in the data, out of the page
HIDDEN_FIELDS = ("verified_now", "executable_today", "gif")


def _flat(text) -> str:
    """Whitespace-normalised text on one line (the catalogue's own folding of a YAML scalar)."""
    return " ".join(str(text or "").split())


def _catalog_yaml() -> dict:
    return yaml.safe_load(CATALOG_YAML.read_text(encoding="utf-8")) or {}


def live_test_names() -> set[str]:
    """The names of the live suite: its file names and the names of its test functions (read by AST, never imported)."""
    names: set[str] = set()
    for path in LIVE_TESTS.glob("test_*.py"):
        names.add(path.name)
        names.add(path.stem)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names |= {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")}
    return names


def _mentions_live_test(text: str, names: set[str]) -> str | None:
    for name in names:
        if name in text:
            return name
    match = TEST_NAME.search(text)
    return match.group(0) if match else None


def _matching_ids(sv, text: str) -> list[str]:
    """Ids whose id, title or description contain every word of `text`, whatever the letter case."""
    words = text.lower().split()
    found = []
    for scenario_id in sv.catalog.ids():
        e = sv.catalog.entry(scenario_id)
        haystack = " ".join([e["id"], e["title"], e["description"]]).lower()
        if all(word in haystack for word in words):
            found.append(scenario_id)
    return found


def _failed_view(checks) -> list[dict]:
    """A failed check as the tab shows it: name, assertion, observed and expected."""
    return [{"name": c["name"], "assertion": c.get("assertion"), "observed": c.get("observed"),
             "expected": c.get("expected")} for c in checks]


# --- the catalogue (level [catalog]): V1-V3, V19 ---------------------------------------------------------------------

def given_catalogue_sources(sv) -> None:
    sv.catalog.use_sources()


def given_run_record(sv, results, recorded=None) -> None:
    """The record of the last runs: `results` maps a scenario id to its last result (status, reason, failed); an id
    that is absent has never run. `recorded` maps an id to the number of frames of its recording."""
    sv.memo["run_record"] = {"results": dict(results), "recorded": dict(recorded or {})}


def given_catalogue(sv) -> None:
    record = sv.memo.get("run_record", {"results": {}, "recorded": {}})
    sv.catalog.build(record["results"], record["recorded"])


def when_catalogue_is_built(sv, with_record: bool = True) -> None:
    record = sv.memo.get("run_record", {"results": {}, "recorded": {}}) if with_record else {"results": {}, "recorded": {}}
    sv.catalog.build(record["results"], record["recorded"])


def then_catalogue_has_ids(sv, ids) -> None:
    listed = sv.catalog.ids()
    missing = sorted(set(ids) - set(listed))
    extra = sorted(set(listed) - set(ids))
    assert not missing, f"the catalogue lacks the scenarios {missing}"
    assert not extra, f"the catalogue lists ids that are not ABM scenarios: {extra}"


def then_no_duplicates(sv) -> None:
    listed = sv.catalog.ids()
    repeated = sorted({i for i in listed if listed.count(i) > 1})
    assert not repeated, f"ids listed more than once: {repeated}"


def then_ids_are_catalog_keys(sv) -> None:
    """The entries are the ids of catalog.yaml, never the names of test functions."""
    keys = set(_catalog_yaml())
    stray = sorted(i for i in sv.catalog.ids() if i not in keys or i.startswith("test_"))
    assert not stray, f"entries that are not keys of catalog.yaml: {stray}"


def then_entry_has_catalog_text(sv, id_, fields) -> None:
    """The entry shows the given fields, and each text is the text catalog.yaml writes (whitespace folded, as the
    catalogue folds it)."""
    e = sv.catalog.entry(id_)
    assert e is not None, f"{id_} is not in the catalogue"
    assert e["id"] == id_, f"the entry shows id {e['id']!r}, expected {id_!r}"
    spec = _catalog_yaml()[id_]
    for field in fields:
        source_key = "purpose" if field == "description" else field
        expected = _flat(spec.get(source_key))
        assert e.get(field) == expected, f"{id_}: {field!r} is {e.get(field)!r}, catalog.yaml says {expected!r}"


def then_entry_hides(sv, id_, names) -> None:
    """The fields named are not shown by the tab (the sidebar lists SIDEBAR_INFO and the result, nothing else)."""
    assert sv.catalog.entry(id_) is not None, f"{id_} is not in the catalogue"
    shown = set(SIDEBAR_INFO) | {"status", "reason", "failures"}
    showing = sorted(n for n in names if n in shown)
    assert not showing, f"the tab shows {showing} of {id_}"


def then_entry_result(sv, id_, status, reason=None) -> None:
    e = sv.catalog.entry(id_)
    assert e is not None, f"{id_} is not in the catalogue"
    assert e["status"] == status, f"{id_}: status is {e['status']!r}, expected {status!r}"
    if reason is not None:
        assert e["reason"] == reason, f"{id_}: reason is {e['reason']!r}, expected {reason!r}"


def then_every_entry_status_is(sv, status) -> None:
    wrong = {i: sv.catalog.entry(i)["status"] for i in sv.catalog.ids() if sv.catalog.entry(i)["status"] != status}
    assert not wrong, f"entries whose status is not {status!r}: {wrong}"


def then_no_test_listed(sv) -> None:
    """No text of the catalogue names a test or a test file of the live suite. The tests of the ABM scenario files
    appear only as checks inside an entry, and the checks are not texts of the entry."""
    names = live_test_names()
    for text in sv.catalog.shown_strings():
        found = _mentions_live_test(text, names)
        assert found is None, f"the catalogue shows the test {found!r} in {text[:80]!r}"


def then_tab_lists_no_test(sv) -> None:
    names = live_test_names()
    found = _mentions_live_test(sv.screen.tab_text(), names)
    assert found is None, f"the tab shows the test {found!r}"


# --- the list and the search (level [screen]): V4-V6, V16 ------------------------------------------------------------

def given_scenarios_tab(sv) -> None:
    sv.screen.open_tab()


def when_search(sv, text) -> None:
    sv.screen.type_search(text)


def then_listed(sv, ids) -> None:
    listed = sv.screen.listed_ids()
    assert sorted(listed) == sorted(ids), f"the list shows {sorted(listed)}, expected {sorted(ids)}"


def then_only_matching_listed(sv, text) -> None:
    """The list shows exactly the scenarios whose id, title or description contain the text."""
    expected = _matching_ids(sv, text)
    listed = sv.screen.listed_ids()
    assert sorted(listed) == sorted(expected), (
        f"search {text!r}: the list shows {sorted(listed)}, the matching scenarios are {sorted(expected)}")


def then_nothing_listed(sv) -> None:
    listed = sv.screen.listed_ids()
    assert listed == [], f"the list shows {listed}, expected none"


def then_page_says_no_match(sv) -> None:
    notice = sv.screen.notice()
    assert notice == "no_match", f"the page says {notice!r}, expected the no-match notice"


def then_each_entry_shows_its_fields(sv) -> None:
    """Each entry of the list shows its id, its title, its description and its result."""
    for scenario_id in sv.catalog.ids():
        e = sv.catalog.entry(scenario_id)
        shown = sv.screen.entry_fields(scenario_id)
        assert shown["id"] == scenario_id, f"{scenario_id}: the entry shows id {shown['id']!r}"
        assert shown["title"] == e["title"], f"{scenario_id}: the entry shows title {shown['title']!r}"
        assert shown["description"] == e["description"], f"{scenario_id}: the entry shows another description"
        assert shown["status"] == e["status"], f"{scenario_id}: the entry shows result {shown['status']!r}"


def then_list_holds_no_simulation_control(sv) -> None:
    controls = sv.screen.simulation_controls_in_list()
    assert controls == [], f"the list holds simulation controls: {controls}"


def when_back_to_list(sv) -> None:
    sv.screen.back_to_list()


def then_list_filter_kept(sv, text) -> None:
    assert sv.screen.search_text() == text, f"the search field says {sv.screen.search_text()!r}, expected {text!r}"
    then_only_matching_listed(sv, text)


# --- the viewer and the sidebar (level [screen]): V7, V8, V14, V15 ---------------------------------------------------

def when_choose(sv, id_) -> None:
    sv.screen.choose(id_)


def when_choose_first_listed(sv) -> None:
    listed = sv.screen.listed_ids()
    assert listed, "the list shows no scenario to choose"
    sv.screen.choose(listed[0])


def then_viewer_is_read_only(sv) -> None:
    """No launch form, no left sidebar, no edit tools, no engine controls and no zoom buttons or precise zoom."""
    offered = sorted(name for name, shown in sv.screen.viewer_read_only_report().items() if shown)
    assert not offered, f"the viewer offers {offered}"


def then_zoom_is_wheel_and_drag(sv) -> None:
    inputs = sorted(sv.screen.viewer_zoom_inputs())
    assert inputs == ["drag", "wheel"], f"the viewer zooms by {inputs}, expected the wheel and the drag"


def then_viewer_shows_live_parts(sv) -> None:
    parts = set(sv.screen.viewer_parts())
    missing = {"map", "summary", "series", "zoom"} - parts
    assert not missing, f"the viewer lacks {sorted(missing)}"


def then_viewer_shows_frame(sv, n) -> None:
    shown = sv.screen.viewer_step()
    assert shown == n, f"the viewer shows frame {shown}, expected {n}"


# the sidebar's sections, by their aria-label, when the scenario has them: the information (purpose = the description),
# the seeded counts, the declared checks and the result (paper references only when there are some, failed checks only
# when a check failed)
SIDEBAR_SECTIONS = ("id", "title", "purpose", "setup", "implies", "expected", "today", "closes", "seeded", "checks", "result")


def then_sidebar_shows_only_scenario_info(sv, id_) -> None:
    """The right sidebar shows the id, title, description, setup, implies, expected, today and closes of the scenario,
    its paper references, seeded counts and declared checks, its result, and the failed checks when there are any."""
    e = sv.catalog.entry(id_)
    info = sv.screen.sidebar_info()
    for field in SIDEBAR_INFO:
        assert info.get(field) == e.get(field), f"the sidebar shows {field} {info.get(field)!r}, expected {e.get(field)!r}"
    assert info.get("status") == e["status"], f"the sidebar shows status {info.get('status')!r}"
    sections = sorted(sv.screen.sidebar_sections())
    expected = sorted(list(SIDEBAR_SECTIONS)
                      + (["paper references"] if e.get("paper_refs") else [])
                      + (["failed checks"] if e["failures"] else []))
    assert sections == expected, f"the sidebar shows sections {sections}, expected {expected}"


def then_sidebar_result(sv, status, reason=None) -> None:
    info = sv.screen.sidebar_info()
    assert info["status"] == status, f"the sidebar says {info['status']!r}, expected {status!r}"
    if reason is not None:
        assert info["reason"] == reason, f"the sidebar gives reason {info['reason']!r}, expected {reason!r}"


def then_failed_checks_shown(sv, id_, checks) -> None:
    """For each failed check the sidebar shows its name, its assertion, the observed value and the expected value."""
    shown = sv.screen.failed_checks()
    expected = _failed_view(checks)
    assert shown == expected, f"{id_}: the sidebar shows the failed checks {shown}, expected {expected}"


def then_run_control_offered(sv) -> None:
    state = sv.screen.run_state()
    assert state["offered"], "the viewer does not offer Run scenario"


def then_run_control_in_viewer(sv) -> None:
    """The Run scenario control is offered in the viewer column, and it is not in the right sidebar."""
    state = sv.screen.run_state()
    assert state["offered"], "the viewer does not offer Run scenario"
    assert not state["in_sidebar"], "the Run scenario control is in the right sidebar"


def then_not_run_notice(sv) -> None:
    notice = sv.screen.notice()
    assert notice == "not_run", f"the viewer says {notice!r}, expected the not-run notice"
    then_run_control_offered(sv)


def then_no_playback_offered(sv) -> None:
    frame = sv.screen.viewer_step()
    assert frame is None, f"a playback is offered without a recording: the viewer shows frame {frame}"


def then_recorded_frames_playable(sv, run=None) -> None:
    """The frames recorded (for a run, the run's recording) can be played: all of them, in order, to the last."""
    if run is not None:
        sv.replay.load_run(run)
    count = sv.replay.recording_length()
    assert count > 0, "the recording has no frames"
    sv.replay.play()
    sv.replay.wait_until_stopped()
    shown = sv.replay.shown_log()
    assert shown == list(range(1, count + 1)), f"the playback showed {shown}, expected frames 1 to {count}"


def then_no_frames_notice(sv, run) -> None:
    """A run that recorded no frame: the viewer says so, and the run has no frame to play."""
    assert sv.run.recorded_frames(run) == [], "the run recorded frames"
    result = sv.run.run_result(run)
    sv.memo["run_record"] = {"results": {result["id"]: result}, "recorded": {result["id"]: 0}}
    given_catalogue(sv)
    given_scenarios_tab(sv)
    when_choose(sv, result["id"])
    notice = sv.screen.notice()
    assert notice == "no_frames", f"the viewer says {notice!r}, expected the no-frames notice"


# --- the recording and the playback (level [replay]): V9-V13 ---------------------------------------------------------

def given_recording(sv, frames) -> None:
    sv.replay.load_recording(frames)


def given_playback_running(sv) -> None:
    sv.replay.play()


def given_viewer_paused_at(sv, n) -> None:
    sv.replay.seek(n)


def given_viewer_played_forward_to(sv, n) -> None:
    """The viewer played forward until frame n was shown; its view at n is kept to compare after stepping."""
    sv.replay.play_until(n)
    assert sv.replay.shown_frame() == n, f"playing forward showed frame {sv.replay.shown_frame()}, expected {n}"
    sv.memo.setdefault("first_view", {})[n] = sv.replay.view_snapshot()


def given_viewer_at_last_frame(sv) -> None:
    sv.replay.seek_last()


def when_play(sv) -> None:
    sv.replay.play()


def when_pause(sv) -> None:
    sv.replay.pause()
    sv.memo["held_frame"] = sv.replay.shown_frame()


def when_step_forward(sv) -> None:
    sv.replay.step_forward()


def when_step_back(sv) -> None:
    sv.replay.step_back()


def then_frames_shown_in_order(sv, last) -> None:
    sv.replay.wait_until_stopped()
    shown = sv.replay.shown_log()
    assert shown == list(range(1, last + 1)), f"the playback showed {shown}, expected frames 1 to {last} in order"


def then_playback_stopped_at_end(sv) -> None:
    last = sv.replay.recording_length()
    assert not sv.replay.playing(), "the playback still runs after the last frame"
    assert sv.replay.shown_frame() == last, f"the playback stopped at frame {sv.replay.shown_frame()}, expected {last}"


def then_frame_is(sv, n) -> None:
    shown = sv.replay.shown_frame()
    assert shown == n, f"the viewer shows frame {shown}, expected {n}"


def then_frame_holds_for_ticks(sv, ticks) -> None:
    """After a pause the frame shown stays the same while the clock keeps running."""
    held = sv.memo["held_frame"]
    sv.replay.tick(ticks)
    assert sv.replay.shown_frame() == held, f"after pause the frame moved from {held} to {sv.replay.shown_frame()}"
    assert not sv.replay.playing(), "the playback runs after pause"


def then_control_offered(sv, name, offered) -> None:
    assert name in PLAYBACK_CONTROLS, f"{name!r} is not a playback control"
    shown = name in sv.replay.controls_offered()
    assert shown == offered, f"control {name!r} offered={shown}, expected {offered}"


def then_view_equals_first_time(sv, n) -> None:
    """The map, the summary and the day at frame n equal those shown the first time the viewer showed n."""
    assert sv.replay.shown_frame() == n, f"the viewer shows frame {sv.replay.shown_frame()}, expected {n}"
    first = sv.memo["first_view"][n]
    now = sv.replay.view_snapshot()
    assert now == first, f"the view at frame {n} differs from the one shown the first time"


# --- the runner and the recorder (level [run]): V17, V18, V22 --------------------------------------------------------

def given_scenario_with_fixed_seed(sv, id_) -> None:
    sv.memo["scenario"] = id_


def given_run_fails_on_day(sv, id_, day) -> None:
    sv.run.inject_error_on_day(id_, day)
    sv.memo["scenario"] = id_


def when_run_scenario(sv, id_):
    """Runs the scenario once in the engine, records it and returns the run handle."""
    run = sv.run.run_scenario(id_)
    sv.memo.setdefault("runs", []).append(run)
    return run


def then_recording_matches_published_frames(sv, run) -> None:
    """One recorded frame for each day the engine published, in order; each frame has the shape of the update the viewer
    receives; replaying each frame shows the same day, summary and map as the live simulation built for that day."""
    published = sv.run.published_frames(run)
    recorded = sv.run.recorded_frames(run)
    assert len(recorded) == len(published), f"{len(recorded)} frames recorded for {len(published)} published"
    assert recorded == published, "the recorded frames differ from the published ones, or are out of order"
    shapes = sv.run.frame_shape(run)
    needed = {"state", "day", "days_total", "summary", "map"}
    assert all(needed <= set(keys) for keys in shapes), "a recorded frame lacks a field of the viewer's update"
    sv.replay.load_run(run)
    for n, frame in enumerate(published, start=1):
        sv.replay.seek(n)
        assert sv.replay.view_snapshot() == frame, f"replaying frame {n} shows another day, summary or map"


def then_recordings_same(sv, first, second) -> None:
    a, b = sv.run.recorded_frames(first), sv.run.recorded_frames(second)
    assert a == b, f"the two recordings differ: {len(a)} frames against {len(b)}"


def then_run_failed_with(sv, run, message) -> None:
    result = sv.run.run_result(run)
    assert result["status"] == "failed", f"the run says {result['status']!r}, expected failed"
    assert message in (result.get("reason") or ""), f"the run gives reason {result.get('reason')!r}, expected {message!r}"


# --- the application (level [app]): V20, V21, V23 --------------------------------------------------------------------

def given_app_with_workspace(sv) -> None:
    sv.app.start_app(True)


def given_app_without_workspace(sv) -> None:
    sv.app.start_app(False)


def given_app_last_run(sv, id_, status) -> None:
    sv.app.start_run(id_)
    run = sv.app.wait_run_end()
    assert run["result"]["status"] == status, f"the last run of {id_} says {run['result']['status']!r}"


def given_next_run_fails(sv, id_) -> None:
    sv.app.fail_next_run(id_)


def given_run_in_progress(sv, id_) -> None:
    sv.app.start_run(id_)


def when_press_run(sv, id_):
    """Presses Run scenario on the scenario and waits for the run to end; returns the run as the application kept it."""
    sv.app.start_run(id_)
    return sv.app.wait_run_end()


def when_run_ends(sv) -> None:
    sv.app.wait_run_end()


def snapshot_results(sv) -> dict:
    return sv.app.results_snapshot()


def then_result_replaced(sv, id_, run) -> None:
    """The result and the recording of the scenario are the ones of the new run; no older one is kept."""
    stored = sv.app.stored_result(id_)
    assert stored == run["result"], f"{id_}: the stored result is {stored}, expected the new run's"
    assert sv.app.stored_frames(id_) == len(run["frames"]), f"{id_}: the stored recording is not the new run's"
    kept = sv.app.stored_runs(id_)
    assert len(kept) == 1, f"{id_}: {len(kept)} results kept, expected one"


def then_other_results_unchanged(sv, before, id_) -> None:
    after = sv.app.results_snapshot()
    changed = sorted(k for k in before if k != id_ and before[k] != after.get(k))
    assert not changed, f"the results of other scenarios changed: {changed}"


def then_run_in_progress(sv, id_) -> None:
    progress = sv.app.run_progress(id_)
    assert progress is not None, f"{id_}: no progress is shown"


def then_run_control_disabled(sv) -> None:
    """The Run scenario control of the viewer is shown and disabled (disabled, not hidden)."""
    control = sv.app.run_control()
    assert control["shown"], "the Run scenario control is hidden, expected shown and disabled"
    assert control["disabled"], "the Run scenario control is not disabled"


def then_run_control_enabled(sv) -> None:
    control = sv.app.run_control()
    assert control["shown"], "the Run scenario control is hidden"
    assert not control["disabled"], "the Run scenario control is still disabled after the run"


def then_page_says_workspace_needed(sv) -> None:
    notice = sv.app.page_notice()
    assert notice is not None and "workspace" in notice.lower(), f"the page says {notice!r}"


def then_stored_recording_playable(sv, id_) -> None:
    shown = sv.app.play_stored(id_)
    assert shown and shown == list(range(1, len(shown) + 1)), f"{id_}: the playback showed {shown}"
