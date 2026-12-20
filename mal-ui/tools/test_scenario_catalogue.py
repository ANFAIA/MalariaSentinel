"""Tests for scenario_catalogue.py: synthetic test files, junit and green records, and the real tests dir."""

import json
import re
from pathlib import Path

import pytest

from scenario_catalogue import build_catalogue, main

REAL_TESTS = Path(__file__).resolve().parents[1] / "tests" / "live"

SYNTHETIC = '''
import pytest

@pytest.mark.ui
def test_L56_view_shows_the_cell_size(w):
    """L56: la vista indica el tamaño real de la celda y una barra de escala
    Given a live simulation paused at day 10
    When I look at the whole territory
    Then the page says the cell is 1 km by 1 km
    And a scale bar is shown, labelled with a length
        in metres or kilometres
    """

@pytest.mark.host
@pytest.mark.parametrize("situation", ["running", "idle", "paused"])
def test_L2_closing_ends_cleanly(w, situation):
    """L2: closing ends cleanly
    Given a simulation that is <situation>
    When the application is asked to close
    Then it ends within 10 seconds
    """

@pytest.mark.ui
@pytest.mark.parametrize("fault,option", [("a", "x"), ("b", "y"), ("c", "z")])
@pytest.mark.parametrize("n", [1, 2])
def test_L5_invalid_option(w, fault, option, n):
    """L5: invalid option launches nothing
    Given the options with <fault>
    When I launch
    Then nothing is created
    """

@pytest.mark.ui
def test_DA2_without_options(w):
    """DA2: without options the defaults are used
        Given the indented steps
        When I prepare the data
        And I wait
        """

def test_L9_no_steps(w):
    """L9: a docstring with only prose and no steps"""

def test_L7_duplicate_first(w):
    """L7: first definition
    Given first
    When first
    Then first
    """

def test_L7_duplicate_second(w):
    """L7: second definition
    Given second
    """

def test_DA18_only_then(w):
    """DA18: only a then line
    Then the message names years
    """

def test_L12_plain(w):
    """L12: plain
    Given something
    """

def test_L1_plain(w):
    """L1: plain
    Given something
    """

def test_not_a_scenario(w):
    """Not counted at all."""
'''


@pytest.fixture
def tests_dir(tmp_path):
    d = tmp_path / "tests"
    d.mkdir()
    (d / "test_a.py").write_text(SYNTHETIC, encoding="utf-8")
    (d / "helper.py").write_text("def test_L99_not_collected():\n    pass\n", encoding="utf-8")
    return d


def by_id(catalogue):
    return {e["id"]: e for e in catalogue}


def test_one_entry_per_id_sorted_and_filtered(tests_dir):
    cat = build_catalogue([tests_dir])
    ids = [e["id"] for e in cat]
    assert ids == ["L1", "L2", "L5", "L7", "L9", "L12", "L56", "DA2", "DA18"]
    assert len(ids) == len(set(ids))


def test_parametrised_is_one_entry_with_case_count(tests_dir):
    entries = by_id(build_catalogue([tests_dir]))
    assert entries["L2"]["cases"] == 3
    assert entries["L5"]["cases"] == 6  # 3 x 2 product of two parametrize decorators
    assert entries["L56"]["cases"] == 1


def test_duplicate_ids_merge_into_one_entry(tests_dir):
    entries = by_id(build_catalogue([tests_dir]))
    assert entries["L7"]["title"] == "first definition"
    assert entries["L7"]["cases"] == 2


def test_title_text_and_steps(tests_dir):
    e = by_id(build_catalogue([tests_dir]))["L56"]
    assert e["title"] == "la vista indica el tamaño real de la celda y una barra de escala"
    assert e["file"] == "test_a.py"
    assert e["level"] == "ui"
    assert e["text"].startswith("L56: la vista")
    assert e["text"].splitlines()[1] == "Given a live simulation paused at day 10"
    assert [s["kind"] for s in e["steps"]] == ["Given", "When", "Then", "And"]
    assert e["steps"][0]["text"] == "a live simulation paused at day 10"
    # continuation line indented under the And step is appended to it
    assert e["steps"][3]["text"] == "a scale bar is shown, labelled with a length in metres or kilometres"


def test_text_is_the_docstring_dedented_only(tests_dir):
    e = by_id(build_catalogue([tests_dir]))["L56"]
    assert e["text"] == (
        "L56: la vista indica el tamaño real de la celda y una barra de escala\n"
        "Given a live simulation paused at day 10\n"
        "When I look at the whole territory\n"
        "Then the page says the cell is 1 km by 1 km\n"
        "And a scale bar is shown, labelled with a length\n"
        "    in metres or kilometres"
    )


def test_indented_docstring_title_and_steps(tests_dir):
    e = by_id(build_catalogue([tests_dir]))["DA2"]
    assert e["title"] == "without options the defaults are used"
    assert [s["kind"] for s in e["steps"]] == ["Given", "When", "And"]
    assert e["steps"][1]["text"] == "I prepare the data"


def test_description_is_first_when_and_then(tests_dir):
    e = by_id(build_catalogue([tests_dir]))["L56"]
    assert e["description"] == (
        "When I look at the whole territory, then the page says the cell is 1 km by 1 km"
    )


def test_description_falls_back_to_first_step(tests_dir):
    e = by_id(build_catalogue([tests_dir]))["DA18"]
    assert e["description"] == "the message names years"
    assert e["steps"] == [{"kind": "Then", "text": "the message names years"}]


def test_entry_without_steps_has_empty_steps_and_description(tests_dir):
    e = by_id(build_catalogue([tests_dir]))["L9"]
    assert e["title"] == "a docstring with only prose and no steps"
    assert e["steps"] == []
    assert e["description"] == ""


def test_level_from_marker_or_empty(tests_dir):
    entries = by_id(build_catalogue([tests_dir]))
    assert entries["L2"]["level"] == "host"
    assert entries["L1"]["level"] == ""


def test_default_status_is_not_run(tests_dir):
    cat = build_catalogue([tests_dir])
    assert all(e["status"] == "not run" and e["reason"] is None for e in cat)


JUNIT = """<?xml version="1.0" encoding="utf-8"?>
<testsuites>
  <testsuite name="pytest" tests="6">
    <testcase classname="t.test_a" name="test_L56_view_shows_the_cell_size" time="0.1"/>
    <testcase classname="t.test_a" name="test_L2_closing_ends_cleanly[running]" time="0.1"/>
    <testcase classname="t.test_a" name="test_L2_closing_ends_cleanly[idle]" time="0.1">
      <failure message="assert 12 &lt;= 10">long traceback</failure>
    </testcase>
    <testcase classname="t.test_a" name="test_L5_invalid_option[a-x]" time="0.1"/>
    <testcase classname="t.test_a" name="test_L5_invalid_option[b-y]" time="0.1"><skipped/></testcase>
    <testcase classname="t.test_a" name="test_DA2_without_options" time="0.1"/>
  </testsuite>
</testsuites>
"""


def test_junit_passed_failed_and_not_run(tests_dir, tmp_path):
    junit = tmp_path / "report.xml"
    junit.write_text(JUNIT, encoding="utf-8")
    entries = by_id(build_catalogue([tests_dir], junit=junit))
    assert entries["L56"]["status"] == "passed"
    assert entries["L56"]["reason"] is None
    assert entries["L2"]["status"] == "failed"
    assert entries["L2"]["reason"] == "assert 12 <= 10"
    # one case passed and one skipped: not all passed, no failure -> not run
    assert entries["L5"]["status"] == "not run"
    assert entries["DA2"]["status"] == "passed"
    # absent from junit
    assert entries["L1"]["status"] == "not run"


def test_junit_reason_truncated_to_300_chars(tests_dir, tmp_path):
    junit = tmp_path / "long.xml"
    long_msg = "x" * 500
    junit.write_text(
        f'<testsuites><testsuite><testcase name="test_L2_closing_ends_cleanly[idle]">'
        f'<failure message="{long_msg}"/></testcase></testsuite></testsuites>',
        encoding="utf-8",
    )
    entry = by_id(build_catalogue([tests_dir], junit=junit))["L2"]
    assert entry["status"] == "failed"
    assert entry["reason"] == "x" * 300


def test_junit_wins_over_green(tests_dir, tmp_path):
    junit = tmp_path / "report.xml"
    junit.write_text(JUNIT, encoding="utf-8")
    green = tmp_path / "green.txt"
    green.write_text("L2 L1\n", encoding="utf-8")
    entries = by_id(build_catalogue([tests_dir], junit=junit, green=green))
    assert entries["L2"]["status"] == "failed"
    assert entries["L1"]["status"] == "not run"


def test_green_file_marks_listed_ids_passed(tests_dir, tmp_path):
    green = tmp_path / "green.txt"
    green.write_text("L56\nL57\tL58\n  L1 \n", encoding="utf-8")
    entries = by_id(build_catalogue([tests_dir], green=green))
    assert entries["L56"]["status"] == "passed"
    assert entries["L1"]["status"] == "passed"
    assert entries["L2"]["status"] == "not run"
    assert entries["L2"]["reason"] is None


def test_cli_writes_json(tests_dir, tmp_path):
    out = tmp_path / "catalogue.json"
    assert main(["--tests", str(tests_dir), "--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert [e["id"] for e in data][:2] == ["L1", "L2"]


def test_real_tests_catalogue():
    cat = build_catalogue([REAL_TESTS])
    ids = [e["id"] for e in cat]

    # no duplicates, one entry per id
    assert len(ids) == len(set(ids))

    # every scenario function on disk appears exactly once
    on_disk = set()
    for path in REAL_TESTS.glob("test_*.py"):
        on_disk.update(re.findall(r"^(?:async )?def test_((?:L|DA)\d+)_", path.read_text(encoding="utf-8"), re.M))
    assert set(ids) == on_disk   # V* (the viewer's own scenarios, test_09) are left out by default
    with_meta = [e["id"] for e in build_catalogue([REAL_TESTS], include_meta=True)]
    assert {i for i in with_meta if i.startswith("V")} == {f"V{n}" for n in range(1, 19)}
    for n in range(1, 62):
        if f"L{n}" in on_disk:
            assert ids.count(f"L{n}") == 1
    for n in range(1, 19):
        assert ids.count(f"DA{n}") == 1

    for e in cat:
        assert e["title"], e["id"]
        assert e["steps"], e["id"]

    assert by_id(cat)["L2"]["cases"] >= 2
