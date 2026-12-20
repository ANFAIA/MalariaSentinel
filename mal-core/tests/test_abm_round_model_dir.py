"""Where the wrapper finds the trained models q (stage C2): a checkout, the installed package, or the environment."""
from __future__ import annotations

from mal_core.abm import wrapper

SPECIES = ("arabiensis", "coluzzii", "funestus", "gambiae_ss", "melas", "stephensi")


def test_checkout_models_are_the_default_and_cover_every_species(monkeypatch):
    monkeypatch.delenv("MAL_ROUND_MODEL_DIR", raising=False)
    folder = wrapper._default_round_model_dir()
    assert folder.is_dir()
    assert all((folder / f"{name}.json").is_file() for name in SPECIES)


def test_environment_names_the_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MAL_ROUND_MODEL_DIR", str(tmp_path))
    assert wrapper._default_round_model_dir() == tmp_path


def test_installed_package_folder_is_used_when_there_is_no_checkout(tmp_path, monkeypatch):
    # an installed package: no mal-core/config next to the sources, the models sit in mal_core/round_models
    pkg = tmp_path / "site" / "mal_core"
    (pkg / "abm").mkdir(parents=True)
    (pkg / "round_models").mkdir()
    fake = pkg / "abm" / "wrapper.py"
    fake.write_text("")
    monkeypatch.delenv("MAL_ROUND_MODEL_DIR", raising=False)
    monkeypatch.setattr(wrapper, "__file__", str(fake))
    assert wrapper._default_round_model_dir() == pkg / "round_models"
