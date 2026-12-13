# SPDX-License-Identifier: MIT
"""Each operation of the real UiDriver reads or writes the contract DOM correctly (fixture page, section 4)."""
import re
import time

import pytest

from conftest import LIVE, options

DAYS = 30


def adults_at(day, seed=7):          # the fixture's deterministic population
    return 100 + 10 * day + seed % 7


# -------------------------------------------------------------------- before launching ---
def test_none_before_launch(ui):
    assert ui.state() == "none" and not ui.simulation_exists()
    assert not ui.error_shown() and ui.reason() is None and ui.message_names() == []
    assert ui.tools_offered() == {"launch"}
    assert ui.region_size() == (3, 4)


# -------------------------------------------------------------------- launch (L3) ---
def test_launch_fills_the_form_and_shows_idle_day_0(ui):
    o = options(days=12, seed=9, threads=2, seeding_mode="random", population_limit=0, enable_transmission=False)
    ui.launch(o)
    assert (ui.state(), ui.day(), ui.days_total()) == ("idle", 0, 12)
    assert ui.simulation_exists()
    shown = ui.options_shown()
    for k, v in o.items():
        assert shown[k] == v and type(shown[k]) is type(v), (k, shown.get(k), v)
    assert ui.tools_offered() == {"continue", "continue_until", "launch"}
    assert not ui.error_shown()


def test_summary_and_map_at_day_0(ui):
    ui.launch(options())
    s = ui.summary()
    assert s["day"] == 0 == ui.day()
    assert {"females", "males", "infectious", "infectious_adults", "eggs", "larvae", "pupae",
            "wet_pools", "pools", "pools_with_immatures"} <= set(s)
    assert s["females"] + s["males"] == adults_at(0)
    assert ui.map_cells() == 12 == ui.region_size()[0] * ui.region_size()[1]
    assert ui.map_sum() == s["females"] + s["males"]
    assert ui.map_label_day() == 0
    cells = ui.adults_by_cell()
    assert set(cells) == {(r, c) for r in range(3) for c in range(4)} and sum(cells.values()) == ui.map_sum()
    assert ui.scale_label() == {"log": True, "text": "adults per cell"}
    assert ui.summary(day=0)["day"] == 0
    with pytest.raises(LookupError):
        ui.summary(day=3)


# -------------------------------------------------------------------- errors (L5, L6) ---
@pytest.mark.parametrize("fault,option", [
    ({"seeding_mode": "banana"}, "seeding mode"), ({"days": 0}, "days"), ({"region": "atlantis"}, "region"),
    ({"n_rollouts": 3}, "rollouts"), ({"gif": True}, "gif")])
def test_invalid_option_creates_nothing_and_names_it(ui, fault, option):
    ui.launch(options(**fault))
    assert ui.state() == "none" and not ui.simulation_exists()
    assert ui.error_shown() and ui.reason()
    assert option in ui.message_names()


def test_second_launch_is_refused_and_the_first_is_untouched(ui):
    ui.launch(options(seed=7))
    ui.continue_(until=3)
    ui.wait_until_state("paused")
    ui.launch(options(seed=8))
    assert ui.reason() == "a simulation is already active" and ui.message_names() == []
    assert (ui.state(), ui.day()) == ("paused", 3)
    assert ui.options_shown()["seed"] == 7


# -------------------------------------------------------------------- continue, pause (L7-L13) ---
def test_continue_runs_and_pause_stops_at_a_boundary(ui):
    ui.launch(options())
    ui.continue_()
    ui.wait_until_day_beyond(2)
    assert ui.state() in ("running", "pausing") and ui.day() > 2
    assert ui.tools_offered() >= {"pause"} or ui.state() == "pausing"
    ui.pause()
    ui.wait_until_state("paused")
    d = ui.day()
    assert ui.tools_offered() >= {"continue", "continue_until"} and "pause" not in ui.tools_offered()
    assert ui.completed_days() == d
    assert [p["day"] for p in ui.series("population")] == list(range(1, d + 1))
    ui.hold_for(0.8)                       # the day is stable while paused
    assert ui.day() == d and ui.state() == "paused"
    assert ui.summary(day=d)["day"] == d == ui.map_label_day()


def test_continue_until_ends_paused_and_series_is_one_point_per_day(ui):
    ui.launch(options(seed=7))
    ui.continue_(until=3)
    ui.wait_until_state("paused")
    ui.continue_(until=6)
    ui.wait_until_state("paused")
    assert ui.day() == 6
    series = ui.series("population")
    assert [p["day"] for p in series] == [1, 2, 3, 4, 5, 6]
    assert [p["adults"] for p in series] == [adults_at(d) for d in range(1, 7)]
    assert all({"females", "males", "eggs", "larvae", "pupae"} <= set(p) for p in series)
    assert ui.series("population") == series                       # idempotent read


def test_reaching_the_last_day_finishes_and_state_stays_readable(ui):
    ui.launch(options(days=4))
    ui.continue_(until=4)
    ui.wait_until_state("finished")
    assert ui.state() == "finished" and ui.day() == 4
    assert "continue" not in ui.tools_offered() and "continue_until" not in ui.tools_offered()
    assert ui.summary(day=4)["day"] == 4
    assert [p["day"] for p in ui.series("population")] == [1, 2, 3, 4]
    with pytest.raises(RuntimeError):                               # not offered: nothing to press
        ui.continue_()


@pytest.mark.parametrize("n", [3, 1])
def test_continue_until_a_passed_day_is_rejected(ui, n):
    ui.launch(options())
    ui.continue_(until=3)
    ui.wait_until_state("paused")
    ui.continue_(until=n)
    assert ui.reason() == "the day has passed" and ui.error_shown()
    assert (ui.state(), ui.day()) == ("paused", 3)


@pytest.mark.parametrize("finish", [False, True])
def test_pausing_when_not_running_changes_nothing(ui, finish):
    ui.launch(options(days=5))
    ui.continue_(until=5 if finish else 2)
    ui.wait_until_state("finished" if finish else "paused")
    before = (ui.state(), ui.day())
    ui.pause()
    ui.pause()
    assert (ui.state(), ui.day()) == before and not ui.error_shown() and ui.reason() is None


def test_failure_by_population_limit(ui):
    ui.launch(options(population_limit=135))           # adults(4) = 140 > 135
    ui.continue_(until=10)
    ui.wait_until_state("failed")
    assert ui.failed_day() == 4 and ui.day() == 3 == ui.completed_days()
    assert ui.reason() == "population limit exceeded" and ui.error_shown()
    assert "continue" not in ui.tools_offered() and "launch" in ui.tools_offered()
    assert ui.summary(day=3)["day"] == 3
    assert ui.failed_day() == 4


def test_failed_day_is_none_unless_failed(ui):
    assert ui.failed_day() is None
    ui.launch(options())
    assert ui.failed_day() is None


# -------------------------------------------------------------------- waits, updates ---
def test_waits_time_out_with_timeout_error(ui):
    ui.launch(options())
    t0 = time.monotonic()
    with pytest.raises(TimeoutError):
        ui.wait_until_state("running", timeout=0.4)
    with pytest.raises(TimeoutError):
        ui.wait_until_day_beyond(100, timeout=0.4)
    assert time.monotonic() - t0 < 5


def test_waiting_for_a_state_a_terminal_state_excludes_fails_fast(ui):
    ui.launch(options(days=2))
    ui.continue_(until=2)
    ui.wait_until_state("finished")
    with pytest.raises(AssertionError):
        ui.wait_until_state("paused", timeout=30)


def test_observe_updates_samples_per_published_update(ui):
    ui.launch(options())
    ui.continue_()
    ups = ui.observe_updates(3)
    assert len(ups) == 3
    days = [u["day"] for u in ups]
    assert days == sorted(set(days)) and days == list(range(days[0], days[0] + 3))
    for u in ups:
        assert u["map_sum"] == u["females"] + u["males"] == adults_at(u["day"])
        assert u["map_label_day"] == u["day"]
        assert len(u["view_cells"]) == 12 and (0, 0) in set(u["view_cells"])
    with pytest.raises(TimeoutError):
        ui.pause()
        ui.wait_until_state("paused")
        ui.observe_updates(1, timeout=0.6)          # nothing is published while paused


# -------------------------------------------------------------------- session ---
def test_restart_application_gives_a_fresh_page(ui):
    ui.launch(options())
    ui.continue_(until=2)
    ui.wait_until_state("paused")
    ui.restart_application()
    assert ui.state() == "none" and not ui.simulation_exists() and ui.series("population") == []


# -------------------------------------------------------------------- delegation and contract ---
def test_what_f1_cannot_support_is_not_implemented_or_delegated(ui):
    with pytest.raises(NotImplementedError, match="empty SUT"):
        ui.series("weather")
    with pytest.raises(NotImplementedError, match="empty SUT"):
        ui.scale_label("population")
    import real_ui
    from drivers import UI_OPS, EmptyDriver
    from real_drivers import _Composite
    for op in ("listed", "open_individual", "set_constant", "view_cells", "series_shown"):
        assert op not in real_ui.UiDriver.__dict__
    ui_composite = _Composite(ui, EmptyDriver("ui", UI_OPS))
    with pytest.raises(NotImplementedError, match="empty SUT: ui.listed"):
        ui_composite.listed("person")
    assert ui_composite.state() in ("none", "idle")                 # a real operation


def test_driver_reads_only_the_contract_selectors():
    src = (LIVE / "real_ui.py").read_text()
    assert not re.search(r"By\.(CLASS_NAME|XPATH|LINK_TEXT|PARTIAL_LINK_TEXT|ID|NAME|TAG_NAME)", src)
    assert not re.search(r"querySelector(All)?\(['\"]\.", src)       # no ".class" selectors
    selectors = re.findall(r"(?:querySelector(?:All)?\(|By\.CSS_SELECTOR, f?)['\"]([^'\"]*(?:\"[^\"]*\")?[^'\"]*)", src)
    for s in selectors:
        assert not s.startswith(("#", ".")), s
