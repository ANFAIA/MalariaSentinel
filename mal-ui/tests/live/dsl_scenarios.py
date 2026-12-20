# SPDX-License-Identifier: MIT
"""Layer 2 of the Scenarios tab (plan mal-ui-escenarios, sections 2 and 3, V1-V18): the vocabulary of the scenarios.

Every step takes ``sv`` (a ``ScenariosWorld``) and goes through its four drivers only: ``sv.catalog``, ``sv.replay``,
``sv.screen``, ``sv.record``. Nothing here names a selector or a technology. The DSL keeps what a Given remembers in
``sv.memo``. Numbers of steps are 1-based: step 1 is the first recorded state.

The expected values of a catalogue entry come from the test's own docstring (``then_entry_is_the_text_of_test``):
the text written in the test is the oracle, not a copy made here.
"""
from __future__ import annotations

import inspect
import re

STEP_RE = re.compile(r"^(Given|When|Then|And|But) (.+)$")
PLAYBACK_CONTROLS = ("play", "pause", "back", "forward")


# --- helpers that read the expected values from a test's own docstring (no driver involved) ----------------------

def _lines_of_test(test_fn) -> list[str]:
    return inspect.cleandoc(test_fn.__doc__ or "").splitlines()


def _expected_from_test(test_fn) -> tuple[str, str, str, list[tuple[str, str]]]:
    """(id, title, text, steps) as the test writes them: first line `ID: title`, the rest is the scenario text."""
    lines = _lines_of_test(test_fn)
    head, _, title = lines[0].partition(": ")
    text = "\n".join(lines[1:])
    steps = [(m.group(1), m.group(2)) for m in (STEP_RE.match(line.strip()) for line in lines[1:]) if m]
    return head, title, text, steps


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


# --- catalogue (level [catalog]): V1-V3 ------------------------------------------------------------------------------

def given_test_files(sv, dirs) -> None:
    sv.catalog.use_test_files(list(dirs))


def given_test_run_record(sv, passed, failed, not_run) -> None:
    """The record of the last test run: ids that passed, a dict id -> reason for the ones that failed, ids not run."""
    sv.memo["run_record"] = {"passed": list(passed), "failed": dict(failed), "not_run": list(not_run)}


def given_catalogue(sv) -> None:
    sv.catalog.build(sv.memo.get("run_record"))


def when_catalogue_is_built(sv, with_record: bool = True) -> None:
    sv.catalog.build(sv.memo.get("run_record") if with_record else None)


def then_catalogue_has_ids(sv, ids) -> None:
    listed = sv.catalog.ids()
    missing = sorted(set(ids) - set(listed))
    extra = sorted(set(listed) - set(ids))
    assert not missing, f"the catalogue lacks the scenarios {missing}"
    assert not extra, f"the catalogue lists scenarios that have no test: {extra}"


def then_no_duplicates(sv) -> None:
    listed = sv.catalog.ids()
    repeated = sorted({i for i in listed if listed.count(i) > 1})
    assert not repeated, f"scenarios listed more than once: {repeated}"


def then_entry_has(sv, id_, title, text, steps) -> None:
    e = sv.catalog.entry(id_)
    assert e is not None, f"{id_} is not in the catalogue"
    assert e["id"] == id_, f"entry id is {e['id']!r}, expected {id_!r}"
    assert e["title"] == title, f"{id_}: title is {e['title']!r}"
    assert e["text"] == text, f"{id_}: the text of the entry differs from the text of the test"
    assert e["steps"] == steps, f"{id_}: steps are {e['steps']!r}, expected {steps!r}"


def then_entry_is_the_text_of_test(sv, id_, test_fn) -> None:
    """The entry carries the id, the title, the text and the steps that the test's own docstring states."""
    expected_id, title, text, steps = _expected_from_test(test_fn)
    assert expected_id == id_, f"the test {test_fn.__name__} is written for {expected_id}, not {id_}"
    then_entry_has(sv, id_, title, text, steps)


def then_entry_result(sv, id_, status, reason=None) -> None:
    e = sv.catalog.entry(id_)
    assert e is not None, f"{id_} is not in the catalogue"
    assert e["status"] == status, f"{id_}: status is {e['status']!r}, expected {status!r}"
    if reason is not None:
        assert e["reason"] == reason, f"{id_}: reason is {e['reason']!r}, expected {reason!r}"


def then_every_entry_status_is(sv, status) -> None:
    wrong = {i: sv.catalog.entry(i)["status"] for i in sv.catalog.ids()
             if sv.catalog.entry(i)["status"] != status}
    assert not wrong, f"entries whose status is not {status!r}: {wrong}"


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


# --- the viewer (level [screen]): V7, V8, V14, V15 -------------------------------------------------------------------

def when_choose(sv, id_) -> None:
    sv.screen.choose(id_)


def then_viewer_is_read_only(sv) -> None:
    """No launch form, no left sidebar, no edit tools and no engine controls: the viewer offers none of them."""
    offered = sorted(name for name, shown in sv.screen.viewer_read_only_report().items() if shown)
    assert not offered, f"the viewer offers {offered}"


def then_viewer_shows_live_parts(sv) -> None:
    parts = set(sv.screen.viewer_parts())
    missing = {"map", "summary", "series", "zoom"} - parts
    assert not missing, f"the viewer lacks {sorted(missing)}"


def then_viewer_shows_step(sv, n) -> None:
    shown = sv.screen.viewer_step()
    assert shown == n, f"the viewer shows step {shown}, expected {n}"


def then_sidebar_shows_only_test_info(sv, id_) -> None:
    """The right sidebar shows the id, the title, the text, the steps and the result of the test, and nothing else."""
    e = sv.catalog.entry(id_)
    info = sv.screen.sidebar_info()
    assert info["id"] == id_, f"the sidebar shows id {info['id']!r}"
    assert info["title"] == e["title"], "the sidebar shows another title"
    assert info["text"] == e["text"], "the sidebar shows another text"
    assert info["steps"] == e["steps"], "the sidebar shows other steps"
    assert info["status"] == e["status"], f"the sidebar shows status {info['status']!r}"
    sections = sorted(sv.screen.sidebar_sections())
    assert sections == sorted(["id", "title", "text", "steps", "result"]), f"the sidebar shows sections {sections}"


def then_sidebar_result(sv, status, reason=None) -> None:
    info = sv.screen.sidebar_info()
    assert info["status"] == status, f"the sidebar says {info['status']!r}, expected {status!r}"
    if reason is not None:
        assert info["reason"] == reason, f"the sidebar gives reason {info['reason']!r}, expected {reason!r}"


def then_no_recording_notice(sv) -> None:
    notice = sv.screen.notice()
    assert notice == "no_recording", f"the viewer says {notice!r}, expected the no-recording notice"


def then_no_playback_control(sv) -> None:
    offered = sorted(sv.replay.controls_offered())
    assert offered == [], f"playback controls offered without a recording: {offered}"


def then_recorded_steps_playable(sv) -> None:
    """The steps recorded before a failure can be played: all of them, in order."""
    count = sv.replay.recording_length()
    assert count > 0, "the failed scenario has no recorded steps"
    sv.replay.play()
    sv.replay.wait_until_stopped()
    shown = sv.replay.shown_log()
    assert shown == list(range(1, count + 1)), f"the playback showed {shown}, expected steps 1 to {count}"


# --- the recording and the playback (level [replay]): V9-V13 ---------------------------------------------------------

def given_recording(sv, steps) -> None:
    sv.replay.load_recording(steps)


def given_playback_running(sv) -> None:
    sv.replay.play()


def given_viewer_paused_at(sv, n) -> None:
    sv.replay.seek(n)


def given_viewer_played_forward_to(sv, n) -> None:
    """The viewer played forward until step n was shown; its view at n is kept to compare after stepping."""
    sv.replay.play_until(n)
    assert sv.replay.shown_step() == n, f"playing forward showed step {sv.replay.shown_step()}, expected {n}"
    sv.memo.setdefault("first_view", {})[n] = sv.replay.view_snapshot()


def given_viewer_at_last_step(sv) -> None:
    sv.replay.seek_last()


def when_play(sv) -> None:
    sv.replay.play()


def when_pause(sv) -> None:
    sv.replay.pause()
    sv.memo["held_step"] = sv.replay.shown_step()


def when_step_forward(sv) -> None:
    sv.replay.step_forward()


def when_step_back(sv) -> None:
    sv.replay.step_back()


def then_steps_shown_in_order(sv, last) -> None:
    sv.replay.wait_until_stopped()
    shown = sv.replay.shown_log()
    assert shown == list(range(1, last + 1)), f"the playback showed {shown}, expected steps 1 to {last} in order"


def then_playback_stopped_at_end(sv) -> None:
    last = sv.replay.recording_length()
    assert not sv.replay.playing(), "the playback still runs after the last step"
    assert sv.replay.shown_step() == last, f"the playback stopped at step {sv.replay.shown_step()}, expected {last}"


def then_step_is(sv, n) -> None:
    shown = sv.replay.shown_step()
    assert shown == n, f"the viewer shows step {shown}, expected {n}"


def then_step_holds_for_ticks(sv, ticks) -> None:
    """After a pause the step shown stays the same while the clock keeps running."""
    held = sv.memo["held_step"]
    sv.replay.tick(ticks)
    assert sv.replay.shown_step() == held, f"after pause the step moved from {held} to {sv.replay.shown_step()}"
    assert not sv.replay.playing(), "the playback runs after pause"


def then_control_offered(sv, name, offered) -> None:
    assert name in PLAYBACK_CONTROLS, f"{name!r} is not a playback control"
    shown = name in sv.replay.controls_offered()
    assert shown == offered, f"control {name!r} offered={shown}, expected {offered}"


def then_view_equals_first_time(sv, n) -> None:
    """The map, the summary and the series at step n equal those shown the first time the viewer showed n."""
    assert sv.replay.shown_step() == n, f"the viewer shows step {sv.replay.shown_step()}, expected {n}"
    first = sv.memo["first_view"][n]
    now = sv.replay.view_snapshot()
    assert now == first, f"the view at step {n} differs from the one shown the first time"


# --- the runner and the recorder (level [record]): V17-V18 -----------------------------------------------------------

def given_scenario_that_launches(sv, id_) -> None:
    sv.memo["scenario"] = id_


def given_scenario_with_fixed_seed(sv, id_) -> None:
    sv.memo["scenario"] = id_


def when_run_scenario(sv, id_):
    """Runs the scenario, records what the application published and returns the run handle."""
    run = sv.record.run_scenario(id_)
    sv.memo.setdefault("runs", []).append(run)
    return run


def then_recording_matches_published_states(sv, run) -> None:
    """One recorded step for each state the application published, in order; replaying each step shows the same
    day, summary and map that the application showed at that step."""
    published = sv.record.published_states(run)
    recorded = sv.record.recorded_steps(run)
    assert len(recorded) == len(published), f"{len(recorded)} steps recorded for {len(published)} published states"
    assert recorded == published, "the recorded steps differ from the published states, or are out of order"
    sv.replay.load_run(run)
    for n, state in enumerate(published, start=1):
        sv.replay.seek(n)
        assert sv.replay.view_snapshot() == state, f"replaying step {n} shows another day, summary or map"


def then_recordings_same(sv, first, second) -> None:
    a, b = sv.record.recorded_steps(first), sv.record.recorded_steps(second)
    assert a == b, f"the two recordings differ: {len(a)} steps against {len(b)}"
