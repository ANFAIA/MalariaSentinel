"""The ensemble of the in-process route: one Python process per rollout (plan abm-handle-unico, P1d3).

(a) An ensemble of 3 rollouts (synthetic AOI, no scenario, 30 days, base seed 1) gives the frozen
    reference's file names and SHA-256 (``reference_hashes.json``, ``runs.ensemble3``), and the data of
    each rollout equals the data of the single run with that seed (``runs.solo_seed<k>``), except the
    transmission debug log.
(b) When rollout 2 fails (its launch is replaced), the command fails with a message that names
    ``rollout 2``, the other two rollouts finish, and their files are the ones of an ensemble without
    failure.

The runs use temporary copies of the synthetic AOI: the real AOI is never written.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
from pathlib import Path

import pytest

ABM_UNICO = Path(__file__).resolve().parent / "abm_unico"
BASE = "accra-synth-10x10_abm_seed0001"
DEBUG_ROLE = "_transmission_debug.jsonl"


def _load_gen_reference():
    spec = importlib.util.spec_from_file_location("gen_reference", ABM_UNICO / "gen_reference.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_ensemble_once(out_dir: Path, tmp: Path):
    """The ensemble3 entry of the reference, through the default route (``run_in_process``)."""
    from mal_core.abm.tests.scenarios import harness
    from mal_core.abm.wrapper import run_abm_from_manifest

    gen = _load_gen_reference()
    cfg = gen.ENTRIES["ensemble3"]
    data_root = tmp / "data"
    shutil.copytree(gen._aoi_source(cfg), data_root / cfg["aoi"])   # the real AOI is never written
    bbox_kw = {"bbox": harness.AOI_BBOX} if cfg["aoi"] == harness.AOI_SLUG else {}
    with harness._constants_for(False, tmp / "consts"):
        return run_abm_from_manifest(
            aoi=cfg["aoi"], data_root=data_root, year=2024, month=cfg["month"], days=cfg["days"],
            seed=cfg["seed"], n_rollouts=cfg["n_rollouts"], output_dir=out_dir,
            enable_transmission=True, debug=False, observe=None, **bbox_kw)


def _digests(out_dir: Path) -> dict[str, str]:
    return {p.name: _sha256(p) for p in sorted(out_dir.iterdir()) if p.is_file()}


def _owner(name: str) -> int | None:
    """The 1-based rollout a file of the ensemble belongs to (its ``_seedNNNN`` token), or None."""
    rest = name[len(BASE):] if name.startswith(BASE) else name
    for k in (1, 2, 3):
        if f"_seed{k - 1:04d}" in rest:
            return k
    return None


@pytest.fixture(scope="module")
def clean_ensemble(tmp_path_factory):
    """One ensemble without failure, shared by the tests that compare against it."""
    tmp = tmp_path_factory.mktemp("ensemble_clean")
    out = tmp / "out"
    out.mkdir()
    result = _run_ensemble_once(out, tmp)
    assert result["returncode"] == 0, result["stderr"]
    return out


def test_a_ensemble_of_three_matches_the_frozen_reference(clean_ensemble, tmp_path):
    gen = _load_gen_reference()
    reference = json.loads((ABM_UNICO / "reference_hashes.json").read_text())["runs"]
    aoi = gen.ENTRIES["ensemble3"]["aoi"]

    got = _digests(clean_ensemble)
    assert sorted(got) == sorted(reference["ensemble3"]["files"]), (
        f"files differ: only here {sorted(set(got) - set(reference['ensemble3']['files']))}, "
        f"missing {sorted(set(reference['ensemble3']['files']) - set(got))}")
    mismatched = sorted(n for n in got if got[n] != reference["ensemble3"]["files"][n])
    assert not mismatched, f"content differs: {mismatched}"

    rollouts = gen._rollout_data(got, aoi, 1, 3)
    assert rollouts == reference["ensemble3"]["rollout_data"]

    def without_debug(roles):
        return {role: sha for role, sha in roles.items() if not role.endswith(DEBUG_ROLE)}

    for k in (1, 2, 3):
        solo = reference[f"solo_seed{k}"]["files"]
        solo_roles = gen._rollout_data(solo, aoi, k, 1)["1"]
        assert without_debug(rollouts[str(k)]) == without_debug(solo_roles), f"rollout {k} differs from solo_seed{k}"


def test_b_failure_of_rollout_2_fails_the_command_and_keeps_the_others(clean_ensemble, tmp_path, monkeypatch):
    from mal_core.abm import wrapper

    real_launch = wrapper._launch_rollout

    def launch_with_rollout_2_failing(index, n_rollouts, flags, observe, timeout_s):
        if index == 1:                                   # rollout 2 (0-based index 1)
            return {"returncode": 1, "stdout": "", "stderr": "fallo inyectado en el lanzamiento"}
        return real_launch(index, n_rollouts, flags, observe, timeout_s)

    monkeypatch.setattr(wrapper, "_launch_rollout", launch_with_rollout_2_failing)
    out = tmp_path / "out"
    out.mkdir()
    result = _run_ensemble_once(out, tmp_path)

    assert result["returncode"] != 0
    assert "rollout 2" in result["stderr"]
    assert "rollout 1" not in result["stderr"] and "rollout 3" not in result["stderr"]

    got = _digests(out)
    clean = _digests(clean_ensemble)
    assert not [n for n in got if _owner(n) == 2], "rollout 2 wrote files"
    kept = [n for n in clean if _owner(n) in (1, 3)]
    assert kept, "the clean ensemble has no files of rollouts 1 and 3"
    assert sorted(n for n in got if _owner(n) in (1, 3)) == sorted(kept)
    assert {n: got[n] for n in kept} == {n: clean[n] for n in kept}
