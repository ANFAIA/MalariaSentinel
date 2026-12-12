"""Catalog AOIs must reach the C++ engine with their aois.yaml bbox.

The C++ binary only knows ``ghana`` natively; every other catalog slug
(``accra-coastal-test``, future regions) must receive the registry bbox,
resolution and scale from the Python wrapper.  Without this the run aborts
with ``unknown --aoi slug`` even though ``malariasim datasets`` reports the
AOI as complete.

The tests fix the argv that the in-process run hands to the Handle (``create_engine_cli``).
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from mal_commonlib.aoi import AOI


class _FakeEngine:
    def run_until(self, day):
        pass

    def write_outputs(self):
        pass

    def stop_now(self):
        pass

    def is_broken(self):
        return False


def _record_argv(monkeypatch) -> list[list[str]]:
    """Replace ``create_engine_cli`` by a recorder; returns the list of argv it received."""
    from mal_core.abm import state_module

    argvs: list[list[str]] = []

    class _Module:
        @staticmethod
        def create_engine_cli(argv, **_kwargs):
            argvs.append(list(argv))
            return _FakeEngine()

    monkeypatch.setattr(state_module, "import_state_module", lambda: _Module)
    return argvs


def _value(argv: list[str], flag: str) -> str:
    """The value that follows ``flag`` in the argv (the flag must be there)."""
    return argv[argv.index(flag) + 1]


def _run_manifest(tmp_path: Path, monkeypatch, **kwargs) -> list[str]:
    from mal_core.abm.wrapper import run_abm_from_manifest

    argvs = _record_argv(monkeypatch)
    with (
        patch(
            "mal_core.download.manifest.validate_completeness",
            return_value=[],
        ),
        patch("mal_core.download.catalog.resolve", return_value=tmp_path / "x"),
    ):
        run_abm_from_manifest(
            aoi="accra-coastal-test",
            days=1,
            output_dir=tmp_path,
            data_root=tmp_path,
            # these tests are about the bbox and the resolution, not the 100 m
            # artefact (which the default route, pools on, would require)
            use_lc_artifact=False,
            **kwargs,
        )
    (argv,) = argvs
    return argv


def test_catalog_slug_forwards_registry_bbox_resolution_scale(tmp_path, monkeypatch):
    argv = _run_manifest(tmp_path, monkeypatch)
    aoi = AOI.from_slug("accra-coastal-test")

    assert _value(argv, "--bbox") == ",".join(f"{coord:g}" for coord in aoi.bbox)
    assert _value(argv, "--resolution-m") == str(aoi.resolution_m)
    assert _value(argv, "--scale") == aoi.scale.value


def test_explicit_bbox_is_not_overridden(tmp_path, monkeypatch):
    argv = _run_manifest(tmp_path, monkeypatch, bbox="1,2,3,4")
    assert _value(argv, "--bbox") == "1,2,3,4"


# -- 100 m artefact flag (always passed since W3 step 2: the pool route is the only route) --


def _run_with_artefact(tmp_path: Path, monkeypatch, artefact: Path | None, **kwargs) -> list[str]:
    from mal_core.abm.wrapper import run_abm_from_manifest

    argvs = _record_argv(monkeypatch)

    def fake_resolve(aoi, key, **_kw):
        return artefact if key == "lc_class_fractions_100m" else tmp_path / "x"

    with (
        patch("mal_core.download.manifest.validate_completeness", return_value=[]),
        patch("mal_core.download.catalog.resolve", side_effect=fake_resolve),
    ):
        run_abm_from_manifest(
            aoi="accra-coastal-test", days=1, output_dir=tmp_path,
            data_root=tmp_path, **kwargs,
        )
    if not argvs:               # a refused request never reaches the Handle
        return []
    (argv,) = argvs
    return argv


def _tiny_artefact(tmp_path: Path, version: str = "5.0") -> Path:
    import xarray as xr

    src = (
        Path(__file__).resolve().parents[1]
        / "src/mal_core/abm/tests/fixtures/tiny_lc_class_fractions_100m.nc"
    )
    with xr.open_dataset(src) as ds:
        ds = ds.load()
    ds.attrs["contract_version"] = version
    out = tmp_path / f"lc_{version}.nc"
    ds.to_netcdf(out)
    return out


def test_artefact_flag_is_on_by_default(tmp_path, monkeypatch):
    # The pool route is the only route, so the artefact is passed
    # without asking. This replaces the pre-W3 assertion that it was off by
    # default (the opt-in default was the legacy route, which is no longer the default).
    art = _tiny_artefact(tmp_path)
    argv = _run_with_artefact(tmp_path, monkeypatch, art)
    assert _value(argv, "--lc-class-fractions") == str(art)


def test_artefact_flag_opt_in_passes_validated_path(tmp_path, monkeypatch):
    art = _tiny_artefact(tmp_path)
    argv = _run_with_artefact(tmp_path, monkeypatch, art, use_lc_artifact=True)
    assert _value(argv, "--lc-class-fractions") == str(art)


def test_artefact_flag_rejects_wrong_version(tmp_path, monkeypatch):
    import pytest

    with pytest.raises(ValueError, match="contract_version"):
        _run_with_artefact(tmp_path, monkeypatch, _tiny_artefact(tmp_path, "4.0"), use_lc_artifact=True)


def test_artefact_flag_requires_manifest_entry_and_file(tmp_path, monkeypatch):
    import pytest

    with pytest.raises(FileNotFoundError, match="100 m land-cover artefact"):
        _run_with_artefact(tmp_path, monkeypatch, None, use_lc_artifact=True)
    with pytest.raises(FileNotFoundError, match="not found"):
        _run_with_artefact(tmp_path, monkeypatch, tmp_path / "missing.nc", use_lc_artifact=True)
