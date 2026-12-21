# SPDX-License-Identifier: MIT
"""Layer 2: domain vocabulary of the live-simulation scenarios (plan abm-en-directo, section 3).

Nothing here names a selector, a URL, a JSON key or a file: that is layer 3 (``drivers.py``).
Cells are ``(row, column)``, base 0; ranges are inclusive. ``Series`` is a list of dicts, one per day.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from statistics import mean


SEED = 20261117
REGION = "accra-coastal-test"


@dataclass
class World:
    sut: object          # the three drivers (drivers.Sut)
    cell: tuple | None = None
    memo: dict = field(default_factory=dict)   # what a scenario remembers (the options it launched)

    @property
    def host(self):
        return self.sut.host

    @property
    def ui(self):
        return self.sut.ui

    @property
    def view(self):
        return self.sut.view


# ------------------------------------------------------------------ given_ ---
def given_options(w, region=REGION, seed=SEED, days=30, threads=1, population_limit=0, **flags):
    return {"region": region, "year": 2024, "month": 1, "seed": seed, "days": days,
            "threads": threads, "population_limit": population_limit, **flags}


def given_limit_that_breaks_on_day(w, options, day):
    return w.host.limit_that_breaks_on_day(options, day)


def given_live_simulation(w, options=None, at_day=0, state="idle"):
    """A live simulation launched with `options`, brought to `at_day` in `state`
    (idle | paused | running | finished)."""
    options = options or given_options(w)
    w.memo["options"] = options
    w.ui.launch(options)
    if state == "idle":
        return
    if state == "finished":
        w.ui.continue_(until=options["days"])
        w.ui.wait_until_state("finished")
        return
    if at_day > 0:
        w.ui.continue_(until=at_day)
        w.ui.wait_until_state("paused")
    if state == "running":
        w.ui.continue_()
        w.ui.wait_until_day_beyond(at_day)


def given_view(w, rows, cols):
    w.ui.zoom_on(rows, cols)


def given_cell_with_mosquitoes(w, minimum=1):
    w.cell = w.ui.find_cell_with_mosquitoes(minimum)
    return w.cell


def given_cell_without_mosquitoes(w):
    w.cell = w.ui.find_cell_without_mosquitoes()
    return w.cell


def given_cell_with_person(w):
    w.cell = w.ui.find_cell_with_person()
    return w.cell


# ------------------------------------------------------------------ when_ ----
def when_launch(w, options):
    w.memo["options"] = options
    return w.ui.launch(options)


def when_batch_run(w, options):
    return w.host.run_batch(options)


def when_continue(w, until=None):
    return w.ui.continue_(until=until)


def when_pause(w):
    return w.ui.pause()


def when_wait_until_paused(w):
    w.ui.wait_until_state("paused")


def when_zoom_on(w, rows, cols):
    w.ui.zoom_on(rows, cols)


def when_move_view(w, d_row=0, d_col=0):
    w.ui.move_view(d_row, d_col)


def when_zoom_out(w):
    w.ui.zoom_out()


def when_open(w, kind, id):
    return w.ui.open_individual(kind, id)


def when_set_constant(w, key, value):
    return w.ui.set_constant(key, value)


def when_add(w, kind, cell, position, spec=None):
    return w.ui.add(kind, cell, position, spec or {})


def when_begin_add(w, kind, cell):
    return w.ui.begin_add(kind, cell)


def when_edit(w, kind, id, changes):
    return w.ui.edit(kind, id, changes)


def when_remove(w, kind, id):
    return w.ui.remove(kind, id)


def when_restart_application(w):
    w.ui.restart_application()


def when_observe_updates(w, n):
    return w.ui.observe_updates(n)


_SITUATION_DAY = {"running": 3, "idle": 0, "paused": 10}


def given_simulation_in_situation(w, situation):
    """running between day 3 and 4 | idle at day 0 | paused at day 10."""
    return w.host.start_simulation(situation, _SITUATION_DAY[situation])


def when_close_application(w, handle):
    return w.host.close_application(handle)


def when_wait_until_day_beyond(w, n):
    w.ui.wait_until_day_beyond(n)


# ------------------------------------------------------------------ then_ ----
def then_day_is(w, n):
    assert w.ui.day() == n, f"day shown is {w.ui.day()}, expected {n}"


def then_state_is(w, state):
    assert w.ui.state() == state, f"state is {w.ui.state()}, expected {state}"


def then_total_days_is(w, n):
    assert w.ui.days_total() == n


def then_options_shown_are(w, options):
    shown = w.ui.options_shown()
    for k, v in options.items():
        assert shown.get(k) == v, f"option {k}: shown {shown.get(k)!r}, given {v!r}"


def then_state_can_be_read_and_edited(w):
    assert w.ui.tools_offered() >= {"add", "edit", "remove", "set_constant"}
    then_state_can_be_read(w)


def then_state_can_be_read(w, day=None):
    s = w.ui.summary()
    assert s is not None and s.get("day") == w.ui.day()
    if day is not None:
        assert s["day"] == day


def then_no_simulation_created(w):
    assert not w.ui.simulation_exists()


def then_message_names(w, option):
    assert option in w.ui.message_names()


def then_rejected_with_a_reason(w):
    assert w.ui.reason()


def then_rejected(w, reason):
    assert w.ui.reason() == reason, f"reason {w.ui.reason()!r}, expected {reason!r}"


def then_accepted(w):
    assert w.ui.reason() is None and not w.ui.error_shown()


def then_no_error_shown(w):
    assert not w.ui.error_shown()


def then_series_points(w, kind, n):
    assert len(w.ui.series(kind)) == n, f"{kind}: {len(w.ui.series(kind))} points, expected {n}"


def then_series_one_per_completed_day(w):
    days = [p["day"] for p in w.ui.series("population")]
    assert days == list(range(1, w.ui.completed_days() + 1)), days


def then_series_days_are(w, kind, first, last):
    days = [p["day"] for p in w.ui.series(kind)]
    assert days == list(range(first, last + 1)), days


def then_series_fields(w, kind, fields):
    for p in w.ui.series(kind):
        assert set(fields) <= set(p), f"{kind}: missing {set(fields) - set(p)}"


def then_series_say_no_days_yet(w):
    for kind in ("population", "weather"):
        assert w.ui.no_days_notice(kind)


def then_series_shown(w, kind, shown=True):
    assert w.ui.series_shown(kind) == shown


def then_scale_is_log(w, label_contains, kind="map"):
    sc = w.ui.scale_label(kind)
    assert sc["log"] and label_contains in sc["text"]


def then_equal_series(w, a, b, fields=("adults",), days=None):
    assert len(a) == len(b) and len(a) > 0
    if days is not None:
        assert len(a) == days
    for pa, pb in zip(a, b):
        for f in fields:
            assert pa[f] == pb[f], f"day {pa['day']}: {f} {pa[f]} != {pb[f]}"


def then_daily_series_equal_reference(w, days, fields=("adults", "eggs", "larvae", "pupae")):
    """The daily series the page shows (one point per completed day) equals the first `days` days of a reference run
    with the live simulation's options and no population limit."""
    reference = host_run_embedded(w, {**w.memo["options"], "population_limit": 0})
    then_equal_series(w, read_series(w, "population"), reference[:days], fields, days=days)


def then_map_has_all_region_cells(w):
    r, c = w.ui.region_size()
    assert w.ui.map_cells() == r * c


def then_map_sum_equals_summary_adults(w):
    s = w.ui.summary()
    assert w.ui.map_sum() == s["females"] + s["males"]


def then_map_labelled_day(w, n):
    assert w.ui.map_label_day() == n


def then_summary_has(w, keys):
    assert set(keys) <= set(w.ui.summary())


def then_summary_coherent(w):
    s = w.ui.summary()
    assert s["infectious_adults"] <= s["females"] + s["males"]
    assert s["wet_pools"] <= s["pools"] and s["pools_with_immatures"] <= s["pools"]


def then_view_holds(w, rows, cols):
    expected = {(r, c) for r in range(rows[0], rows[1] + 1) for c in range(cols[0], cols[1] + 1)}
    assert set(w.ui.view_cells()) == expected


def then_view_holds_all_region_cells(w):
    r, c = w.ui.region_size()
    assert len(w.ui.view_cells()) == r * c


def then_no_cell_of_column_held(w, col):
    assert all(c != col for _, c in w.ui.view_cells())


def then_view_shows_individuals(w):
    assert w.ui.view_mode() == "individuals"


def then_view_shows_aggregates(w):
    assert w.ui.view_mode() == "aggregates"


def then_listed(w, kind, n=None, id=None, at_least=1):
    items = w.ui.listed(kind)
    assert len(items) >= at_least, f"{kind}: nothing listed"
    if n is not None:
        assert len(items) == n, f"{kind}: {len(items)} listed, expected {n}"
    if id is not None:
        assert any(i["id"] == id for i in items)
    return items


def then_not_listed(w, kind, id):
    items = w.ui.listed(kind)
    assert items, f"{kind}: the view lists nothing, so 'not listed' proves nothing"
    assert all(i["id"] != id for i in items)


def then_entries_show(w, kind, fields):
    for i in w.ui.listed(kind):
        assert set(fields) <= set(i)


def then_says_no_mosquitoes(w):
    assert w.ui.no_mosquitoes_notice()


def then_individual_detail_shows(w, detail, fields, id=None):
    assert set(fields) <= set(detail)
    if id is not None:
        assert detail["id"] == id


def then_tools_not_offered(w, tools):
    assert not (set(tools) & w.ui.tools_offered())


def then_no_tools_while_pausing(w, tools):
    """The pause is not taken yet: in a single reading of the page, a state of `pausing` goes with no edit tool.
    A reading that already says `paused` means the pause was taken in between: the tools may then be offered."""
    state, offered = w.ui.tools_offered_with_state()
    assert state in ("pausing", "paused"), f"state is {state}, expected pausing"
    if state == "pausing":
        assert not (set(tools) & offered), f"tools offered while pausing: {set(tools) & offered}"


def then_tools_offered(w, tools):
    assert set(tools) <= w.ui.tools_offered()


def then_placement_limited_to(w, cell):
    assert w.ui.placement_limited_to(cell)


def then_changes(w):
    return w.ui.changes()


def then_population_unchanged(w, before):
    now = w.ui.population_snapshot()
    assert set(before) == set(now) and {"males", "females", "people", "pools"} <= set(now)
    assert now == before


def then_failed_during_day(w, day, reason):
    assert w.ui.failed_day() == day and w.ui.reason() == reason


def then_no_process_alive(w):
    assert w.host.application_processes_alive() == 0


def then_equal_cells(w, expected_by_cell):
    got = w.ui.adults_by_cell()
    for cell in set(got) | set(expected_by_cell):
        assert got.get(cell, 0) == expected_by_cell.get(cell, 0), \
            f"cell {cell}: {got.get(cell, 0)} != {expected_by_cell.get(cell, 0)}"


def then_mean_lower(w, lower, higher):
    assert mean(lower) < mean(higher), f"{mean(lower)} is not lower than {mean(higher)}"


def then_day_stays_for(w, seconds):
    """The day shown does not change during `seconds` (the only fixed wait of the plan, L8)."""
    d = w.ui.day()
    w.ui.hold_for(seconds)
    assert w.ui.day() == d


def when_wait_until_state(w, state):
    w.ui.wait_until_state(state)


# ---- reads (a test reads through these, never through a driver) ----------------------------
def read_summary(w): return w.ui.summary()
def read_series(w, kind): return w.ui.series(kind)
def read_listed(w, kind): return w.ui.listed(kind)
def read_adults_by_cell(w): return w.ui.adults_by_cell()
def read_population_snapshot(w): return w.ui.population_snapshot()
def read_region_size(w): return w.ui.region_size()
def read_completed_days(w): return w.ui.completed_days()
def read_changes(w): return w.ui.changes()
def read_day(w): return w.ui.day()
def read_reason(w): return w.ui.reason()
def read_tools_offered(w): return w.ui.tools_offered()
def read_scale(w, kind="map"): return w.ui.scale_label(kind)
def host_run_previous_route(w, o): return w.host.run_previous_route(o)
def host_run_embedded(w, o): return w.host.run_embedded(o)
def host_adults_by_cell_at(w, o, day): return w.host.adults_by_cell_at(o, day)
def host_population_at(w, o, day): return w.host.population_at(o, day)


# ---- [vista]: the view logic alone, against its own driver --------------------------------
def given_view_logic(w, region=REGION):
    """The zoom logic over the grid of `region`, with no simulation behind it."""
    rows, cols = w.host.region_size(region)
    w.view.set_grid(rows, cols)
    return rows, cols


def view_zoom_on(w, rows, cols): w.view.zoom_on(rows, cols)
def view_move(w, d_row=0, d_col=0): w.view.move_view(d_row, d_col)
def view_zoom_out(w): w.view.zoom_out()


def then_view_logic_holds(w, rows, cols):
    expected = {(r, c) for r in range(rows[0], rows[1] + 1) for c in range(cols[0], cols[1] + 1)}
    assert set(w.view.cells_held()) == expected


def then_view_logic_holds_all(w, rows, cols):
    assert len(w.view.cells_held()) == rows * cols


def then_view_logic_has_no_cell_of_column(w, col):
    assert all(c != col for _, c in w.view.cells_held())


def then_view_logic_mode(w, mode):
    assert w.view.mode() == mode


# ---------------------------------------------------------------------------------------------------------------------
# Plan abm-en-directo, Grupo I (extension approved 2026-12-14: completeness of the editing, L47-L55). Appended; the
# vocabulary above is unchanged. Panel rows are read by path (the engine's path of the constant).
# ---------------------------------------------------------------------------------------------------------------------
PANEL_CONSTANT = "species.coluzzii.male_daily_survival"   # the male daily survival of the active species (L49, L50)


def when_read_every_constant(w, options):
    return w.host.constants_check(options)


# the values of the configuration that do not reach the engine: the Python pipeline reads them (validation, the wildlife
# map) and the engine's configuration has no entry for them. The habitat types reach the engine as habitat_types.types.<i>.
NOT_IN_THE_ENGINE = ("habitat_types.types", "wildlife.class_suitability.", "wildlife.weights.")


def then_every_configured_constant_is_listed(w, report):
    """Each value is listed as itself or as the table it belongs to (the weights and preferences of a species)."""
    listed = {c["path"] for c in report["checks"]}
    missing = []
    for path in report["configured"]:
        if path.startswith(NOT_IN_THE_ENGINE) or path.startswith("species.active."):
            continue
        parts = path.split(".")
        if not any(".".join(parts[:n]) in listed for n in range(len(parts), 0, -1)):
            missing.append(path)
    assert not missing, f"not listed by the engine: {missing[:10]}"


def then_refusals_are_the_engines_refusals(w, report):
    """Each constant with a reason is refused with that reason; each one without is accepted (own value)."""
    wrong = [c for c in report["checks"] if c["refusal"] is None and c["accepted"] is not True
             or c["refusal"] is not None and (c["accepted"] is not False or c["reason"] != c["refusal"])]
    assert not wrong, f"read_constants and change_constant disagree: {wrong[:5]}"


def when_panel_set(w, path, value):
    return w.ui.panel_set(path, value)


def when_panel_filter(w, text):
    return w.ui.panel_filter(text)


def then_panel_shows(w, path, value):
    assert w.ui.panel_value(path) == value, f"{path} shows {w.ui.panel_value(path)!r}, not {value!r}"


def then_panel_has_no_edit(w, path):
    assert not w.ui.panel_offers_edit(path), f"{path} offers an edit"
    assert not w.ui.panel_editable(path)


def then_panel_reason_is(w, path, reason):
    got = w.ui.panel_reason(path)
    assert reason in got, f"{path} says {got!r}, not {reason!r}"


def then_panel_offers_edit(w, path):
    w.ui.panel_wait_offers_edit(path)


def then_alert_says(w, phrase):
    reason = w.ui.reason() or ""
    assert phrase in reason, f"the alert says {reason!r}, not {phrase!r}"


def then_change_entry(w, kind, target, value, day=None):
    entries = [c for c in w.ui.change_entries(kind) if c["target"] == target and c["value"] == value]
    assert entries, f"no {kind} change {target!r} with value {value!r} in {w.ui.changes()}"
    if day is not None:
        assert entries[-1]["day"] == day, f"the change is at day {entries[-1]['day']}, not {day}"


def then_no_change_entry_for(w, kind, target):
    assert not [c for c in w.ui.change_entries(kind) if c["target"] == target], f"a change of {target} is listed"


def when_edit_mosquito_state(w, id, state):
    return w.ui.edit_mosquito_state(id, "gonotrophic_state", state)


def then_listed_with_state(w, kind, id, state):
    entries = [e for e in w.ui.listed(kind) if int(e["id"]) == id]
    assert entries and entries[0].get("gonotrophic_state") == state, f"{kind} {id} is not listed as {state}: {entries}"


def when_set_pool_area(w, id, area):
    return w.ui.edit_pool_area(id, area)


def when_move_person(w, id, cell):
    return w.ui.move_person(id, cell)


def then_not_listed_by_id(w, kind, id):
    assert not [e for e in w.ui.listed(kind) if int(e["id"]) == id], f"{kind} {id} is still listed"


def then_listed_count(w, kind, n):
    got = len(w.ui.listed(kind))
    assert got == n, f"{got} {kind} listed, not {n}"


def read_listed_count(w, kind): return len(w.ui.listed(kind))


def then_panel_lists_every_group(w, report):
    groups = {p.split(".")[0] if not p.startswith("species.") else ".".join(p.split(".")[:2]) for p in report["configured"]}
    shown = set(w.ui.panel_groups())
    assert groups <= shown, f"groups not shown: {sorted(groups - shown)}"


def read_panel_shown(w): return w.ui.panel_shown()


# ---- data preparation (plan mal-ui-datos, section 3): the application prepares the data ----------------------
# The workspace and the fake malariasim are set up through the screen where the scenario says so; the commands the
# fake received are read from the workspace. Option names are the keys of the screen (`data_root`, `ingest_scope`, ...).
DATA_OPTIONS = ("region", "datasets", "outputs", "years", "months", "data_root", "ingest_year", "ingest_month",
                "ingest_scope", "data_dir")


def given_data_options(w, region=REGION, **overrides):
    """The options of a data job: the region, and the overrides (keys of DATA_OPTIONS). Nothing else by default."""
    unknown = set(overrides) - set(DATA_OPTIONS)
    assert not unknown, f"not a data option: {sorted(unknown)}"
    return {"region": region, **overrides}


def given_workspace(w, mode="ok", real=False):
    """A valid workspace, saved through the data screen. The fake malariasim of `mode`, or the real checkout."""
    path = w.ui.workspace_fixture(mode=mode, real=real)
    w.ui.open_data_screen()
    w.ui.set_workspace(path)
    w.memo["workspace"] = path
    return path


def given_folder_with_malariasim(w, mode="ok"):
    """A folder that is a valid workspace, not yet given to the application."""
    return w.ui.workspace_fixture(mode=mode, real=False)


def given_folder_without_malariasim(w):
    """A folder with no malariasim in it: the application must refuse it."""
    return w.ui.scratch_folder("no-malariasim")


def given_no_workspace(w):
    """The application starts with no saved workspace (the setting is removed before the window opens)."""
    w.ui.forget_workspace()
    w.memo["workspace"] = None


def given_data_root(w):
    """A folder for the data root option (inside the container, outside the workspace data folder)."""
    return w.ui.scratch_folder("data-root")


def workspace_data_root(w):
    """The data folder of the workspace given by the scenario: where the application sends the download by default."""
    return f"{w.memo['workspace']}/data"


def given_job_process(w, kind):
    """The fake malariasim behaves as `kind`: ok | lines | hang | credentials | ingest-fails."""
    w.ui.set_job_mode(kind)


# the real download of a region reaches the network: its wait is longer than the fake's (the scenarios say no time)
REAL_JOB_S = 900


def given_region_prepared_from_data_screen(w, region=REGION):
    """A region whose data were prepared from the data screen, with the real malariasim (DA12)."""
    given_workspace(w, real=True)
    when_prepare_data(w, given_data_options(w, region=region))
    then_job_state_is(w, "finished", within=REAL_JOB_S)


def given_present_region(w, region=REGION):
    """The region's data are on disk, valid and registered: an earlier download left them (DA1)."""
    w.ui.seed_present_region(region)


def when_prepare_data(w, options):
    w.ui.prepare_data(options)


def when_download(w, options):
    w.ui.download_data(options)


def when_ingest(w, options):
    w.ui.ingest_data(options)


def when_stop_job(w):
    w.ui.stop_data_job()


def when_set_workspace(w, path):
    w.ui.set_workspace(path)


def when_open_data_screen(w):
    w.ui.open_data_screen()


def when_launch_live_simulation(w, options):
    w.ui.open_simulation_screen()
    w.ui.launch(options)


def then_job_state_is(w, state, within=60):
    w.ui.wait_data_job_state(state, within)


def then_steps_ran(w, order):
    assert [c[0] for c in w.ui.commands_received()] == order


def then_command_received(w, step, flags, absent=()):
    """The command of `step` the fake received has each flag with its value, and none of the absent flags."""
    received = [c for c in w.ui.commands_received() if c and c[0] == step]
    assert received, f"no {step} command was received: {w.ui.commands_received()}"
    argv = received[0]
    for flag, value in flags.items():
        assert flag in argv, f"{step}: {flag} missing in {argv}"
        assert argv[argv.index(flag) + 1] == value, f"{step}: {flag} is {argv[argv.index(flag) + 1]!r}, not {value!r}"
    for flag in absent:
        assert flag not in argv, f"{step}: {flag} should not be there: {argv}"


def then_no_command_received(w):
    assert w.ui.commands_received() == [], "a process was started"


def then_data_message_names(w, option):
    """The alert of the data screen names the option (its `data-option`)."""
    alert = w.ui.data_alert()
    assert alert is not None and alert["option"] == option, f"alert {alert} does not name {option!r}"


def then_data_alert_says(w, phrase):
    alert = w.ui.data_alert()
    assert alert is not None and phrase in alert["reason"], f"alert {alert} does not say {phrase!r}"


def then_log_shows(w, lines, within):
    """The lines of the output, in order, each shown within `within` seconds of its printing (the printing time is
    the `[t=...]` the fake writes in front of each line)."""
    shown = w.ui.log_lines_with_arrival()
    texts = [(text, arrived) for text, arrived in shown if text.split("] ", 1)[-1] in lines]
    assert [t.split("] ", 1)[-1] for t, _ in texts] == lines, f"lines not in order or missing: {shown}"
    for text, arrived in texts:
        printed = float(text[text.index("t=") + 2:text.index("]")])
        assert arrived - printed <= within, f"{text!r} shown {arrived - printed:.1f} s after printing"


def then_no_job_process_alive(w):
    assert w.ui.job_processes_alive() == 0


def then_failed_step_is(w, step):
    assert w.ui.failed_step() == step


def then_job_says(w, *words):
    """The status of the job shows each of `words` (the screen's status line)."""
    text = w.ui.data_job_text()
    for word in words:
        assert word in text, f"the job status does not say {word!r}: {text!r}"


def then_data_resumed(w, item):
    """The download found `item` present and did not download it again (the screen's resumed list)."""
    resumed = w.ui.data_resumed()
    assert item in resumed, f"{item!r} is not shown as resumed: {resumed}"


def then_downloaded_files_kept(w, region):
    assert w.ui.downloaded_files_kept(region)


def then_actions_offered(w, actions):
    assert set(w.ui.actions_offered()) == set(actions), w.ui.actions_offered()


def then_workspace_asked(w):
    assert w.ui.workspace_state() == "missing"
    assert w.ui.workspace_asked()


def then_workspace_is(w, path):
    assert w.ui.workspace_path() == path, f"workspace is {w.ui.workspace_path()!r}, not {path!r}: {w.ui.workspace_debug()}"


def then_region_ready(w, region):
    """The region's data are ready for a simulation: its manifest registers files and every one of them is on disk.
    The check reads what the download and the ingest left in the workspace (the driver), so it holds for the test double
    and for the real malariasim. The simulation itself is covered by DA12 with the real command."""
    assert w.ui.region_ready(region), f"the data of {region} are not registered and on disk: {w.ui.region_debug(region)}"


def then_simulation_does_not_say(w, word):
    assert not w.ui.simulation_text_mentions(word), f"the simulation says {word!r}"
