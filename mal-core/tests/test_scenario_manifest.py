"""Scenario definitions travel in the manifest as ``scenario:<id>`` keys.

Covers the Paso 0 plumbing: the manifest key is validated like any other
dataset, a scenario is resolved by its id only (never "the first one"), an
undeclared scenario is an explicit error, and ``--scenario`` reaches the Handle
(``create_engine_cli``) as a ``--scenario <path>`` argument. The engine itself is never executed.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from mal_core.download.catalog import (
    SCENARIO_ARTIFACT,
    catalog_status,
    declared_scenarios,
    resolve,
    resolve_scenario,
    scenario_key,
)
from mal_core.download.manifest import validate_completeness
from typer.testing import CliRunner

AOI = "synth-test"
# A slug outside the catalog needs its grid from the caller (the engine has no AOI of its own).
BBOX = "-0.2,5.7,-0.10971147034573944,5.789842104336081"


def _write_manifest(root: Path, datasets: dict) -> Path:
    d = root / AOI
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(
        json.dumps({"aoi": AOI, "datasets": datasets, "expected_files": []}),
        encoding="utf-8",
    )
    return d


def _base_datasets(scenarios: tuple[str, ...] = ("E01",)) -> dict:
    """Minimal manifest: env, the host grid and the 100 m artefact (required by the ABM) plus scenarios."""
    datasets: dict = {
        "env": {"type": "time-series", "files": {"2024": "env_2024.nc"}},
        "host_static": {"type": "static", "files": {"host_static": "host_static.nc"}},
        "lc_class_fractions_100m": {
            "type": "static", "files": {"lc_class_fractions_100m": "lc_class_fractions_100m.nc"},
        },
    }
    for sid in scenarios:
        datasets[scenario_key(sid)] = {
            "type": "static",
            "format": "json",
            "required_for_abm": False,
            "files": {sid: f"scenarios/{sid}.json"},
        }
    return datasets


def _populate(d: Path, scenarios: tuple[str, ...] = ("E01",)) -> None:
    (d / "env_2024.nc").write_bytes(b"nc")
    (d / "host_static.nc").write_bytes(b"nc")
    (d / "lc_class_fractions_100m.nc").write_bytes(b"nc")
    (d / "scenarios").mkdir(exist_ok=True)
    for sid in scenarios:
        (d / "scenarios" / f"{sid}.json").write_text(
            json.dumps({"id": sid}), encoding="utf-8"
        )


@pytest.fixture
def root(tmp_path: Path) -> Path:
    r = tmp_path / "data"
    d = _write_manifest(r, _base_datasets(("E01", "E02")))
    _populate(d, ("E01", "E02"))
    return r


# --- manifest validation and resolution -------------------------------------

def test_scenario_key_is_validated_by_completeness(root):
    assert validate_completeness(AOI, data_root=root) == []


def test_missing_scenario_file_is_reported_as_incomplete(root):
    (root / AOI / "scenarios" / "E02.json").unlink()
    missing = validate_completeness(AOI, data_root=root)
    assert "scenarios/E02.json" in missing


def test_resolve_returns_the_scenario_path(root):
    path = resolve(AOI, "scenario:E01", data_root=root)
    assert path == root / AOI / "scenarios" / "E01.json"


def test_resolve_returns_none_without_the_key(tmp_path):
    r = tmp_path / "data"
    d = _write_manifest(r, _base_datasets(scenarios=()))
    _populate(d, scenarios=())
    assert resolve(AOI, "scenario:E01", data_root=r) is None


def test_resolve_scenario_picks_the_requested_id_not_the_first(root):
    assert declared_scenarios(AOI, data_root=root) == ["E01", "E02"]
    assert resolve_scenario(AOI, "E02", data_root=root) == (
        root / AOI / "scenarios" / "E02.json"
    )


def test_undeclared_scenario_is_an_explicit_error(tmp_path):
    r = tmp_path / "data"
    d = _write_manifest(r, _base_datasets(scenarios=("E01",)))
    _populate(d, scenarios=("E01", "E07"))
    with pytest.raises(FileNotFoundError, match="E07.*not declared.*Declared scenarios: E01"):
        resolve_scenario(AOI, "E07", data_root=r)


def test_declared_scenario_without_file_entry_is_an_error(tmp_path):
    r = tmp_path / "data"
    datasets = _base_datasets(scenarios=())
    datasets[scenario_key("E01")] = {"type": "static", "files": {"other": "x.json"}}
    d = _write_manifest(r, datasets)
    _populate(d, scenarios=())
    with pytest.raises(FileNotFoundError, match="does not declare files\\['E01'\\]"):
        resolve_scenario(AOI, "E01", data_root=r)


@pytest.mark.parametrize("sid", ["E20", "E21", "E22", "E24", "E25", "E26"])
def test_pool_scenario_ids_travel_in_the_manifest(tmp_path, sid):
    """The pool scenarios (plan charcas-individuales) are ordinary scenario keys."""
    r = tmp_path / "data"
    d = _write_manifest(r, _base_datasets(scenarios=(sid,)))
    _populate(d, scenarios=(sid,))
    assert validate_completeness(AOI, data_root=r) == []
    assert declared_scenarios(AOI, data_root=r) == [sid]
    assert resolve_scenario(AOI, sid, data_root=r) == r / AOI / "scenarios" / f"{sid}.json"


def test_invalid_scenario_id_is_rejected(root):
    with pytest.raises(ValueError, match="invalid scenario id"):
        resolve_scenario(AOI, "../E01", data_root=root)


def test_catalog_status_lists_declared_scenarios_only(root):
    rows = [r for r in catalog_status(AOI, data_root=root) if r["kind"] == "scenario"]
    assert [r["key"] for r in rows] == ["scenario:E01", "scenario:E02"]
    assert all(r["in_manifest"] and r["on_disk"] for r in rows)
    assert all(r["required_for_abm"] is False for r in rows)
    # The bare artifact name is never a manifest key of its own.
    assert SCENARIO_ARTIFACT.key == "scenario"
    assert not any(r["key"] == "scenario" for r in catalog_status(AOI, data_root=root))


# --- scenario reaches create_engine_cli ---------------------------------------

class _FakeEngine:
    """The surface of the Handle that the in-process run uses, with no simulation behind it."""

    def run_until(self, day):
        pass

    def write_outputs(self):
        pass

    def stop_now(self):
        pass

    def is_broken(self):
        return False


def _fake_handle(monkeypatch) -> list[dict]:
    """Replace the Handle's constructor by a recorder. Returns the list that collects the config dict of every
    ``create_engine_cli`` call; no engine runs."""
    from mal_core.abm import state_module

    configs: list[dict] = []

    class _Module:
        @staticmethod
        def create_engine_cli(config, **_kwargs):
            configs.append(dict(config))
            return _FakeEngine()

    monkeypatch.setattr(state_module, "import_state_module", lambda: _Module)
    return configs


def _run_from_manifest(root: Path, monkeypatch, scenario):
    """Run the production path (``run_abm_from_manifest``, in process) with a fake Handle; return the config
    dict that ``create_engine_cli`` received."""
    from mal_core.abm import wrapper

    configs = _fake_handle(monkeypatch)
    result = wrapper.run_abm_from_manifest(
        aoi=AOI,
        days=1,
        bbox=BBOX,
        output_dir=root.parent / "runs",
        data_root=root,
        scenario=scenario,
        use_lc_artifact=False,   # these tests read the --scenario flag, not the 100 m artefact
    )
    assert result["returncode"] == 0
    assert len(configs) == 1
    return configs[0]


def test_scenario_key_reaches_create_engine_cli(root, monkeypatch):
    cfg = _run_from_manifest(root, monkeypatch, scenario="E02")
    assert cfg["scenario"] == str(root / AOI / "scenarios" / "E02.json")


def test_no_scenario_means_no_scenario_key(root, monkeypatch):
    cfg = _run_from_manifest(root, monkeypatch, scenario=None)
    assert "scenario" not in cfg


def test_undeclared_scenario_never_builds_the_engine(tmp_path, monkeypatch):
    from mal_core.abm import wrapper, state_module
    from mal_core.abm.option_rules import OptionError

    r = tmp_path / "data"
    d = _write_manifest(r, _base_datasets(scenarios=()))
    _populate(d, scenarios=())

    def boom(*_a, **_k):  # pragma: no cover - must not be reached
        raise AssertionError("the engine must not be built for an undeclared scenario")

    monkeypatch.setattr(state_module, "import_state_module", boom)
    # The wrapper names the wrong option (OptionError, a ValueError), not a bare FileNotFoundError.
    with pytest.raises(OptionError, match="E01.*not declared") as excinfo:
        wrapper.run_abm_from_manifest(
            aoi=AOI, days=1, bbox=BBOX, output_dir=tmp_path / "runs", data_root=r, scenario="E01",
        )
    assert excinfo.value.option == "scenario"


def test_cli_scenario_and_data_root_reach_the_wrapper(monkeypatch, tmp_path):
    import mal_core.abm as abm_pkg
    from mal_core.cli import app

    captured: dict = {}

    def fake(**kwargs):
        captured.update(kwargs)
        return {"returncode": 0, "stdout": "", "stderr": ""}

    monkeypatch.setattr(abm_pkg, "run_abm_from_manifest", fake)
    result = CliRunner().invoke(
        app,
        ["abm", "--aoi", AOI, "--days", "1", "--scenario", "E01",
         "--data-root", str(tmp_path / "data")],
    )
    assert result.exit_code == 0, result.output
    assert captured["scenario"] == "E01"
    assert captured["data_root"] == tmp_path / "data"


