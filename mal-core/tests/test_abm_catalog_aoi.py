"""Catalog AOIs must reach the C++ engine with their aois.yaml bbox.

The C++ binary only knows ``ghana`` natively; every other catalog slug
(``accra-coastal-test``, future regions) must receive the registry bbox,
resolution and scale from the Python wrapper.  Without this the run aborts
with ``unknown --aoi slug`` even though ``malariasim datasets`` reports the
AOI as complete.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from mal_commonlib.aoi import AOI


def _run_manifest(tmp_path: Path, **kwargs):
    from mal_core.abm.wrapper import run_abm_from_manifest

    captured: dict = {}

    def fake_run(**flags):
        captured.update(flags)
        return {"stdout": "", "stderr": "", "returncode": 0}

    with (
        patch(
            "mal_core.download.manifest.validate_completeness",
            return_value=[],
        ),
        patch("mal_core.download.catalog.resolve", return_value=tmp_path / "x"),
        patch("mal_core.abm.wrapper.CppAbmWrapper") as wrapper_cls,
    ):
        wrapper_cls.return_value.run.side_effect = fake_run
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
    return captured


def test_catalog_slug_forwards_registry_bbox_resolution_scale(tmp_path):
    flags = _run_manifest(tmp_path)
    aoi = AOI.from_slug("accra-coastal-test")

    assert flags["bbox"] == ",".join(f"{coord:g}" for coord in aoi.bbox)
    assert flags["resolution_m"] == aoi.resolution_m
    assert flags["scale"] == aoi.scale.value


def test_explicit_bbox_is_not_overridden(tmp_path):
    flags = _run_manifest(tmp_path, bbox="1,2,3,4")
    assert flags["bbox"] == "1,2,3,4"


# -- 100 m artefact flag (follows pools.enabled; default true since W3) -------


def _run_with_artefact(tmp_path: Path, artefact: Path | None, **kwargs):
    from mal_core.abm.wrapper import run_abm_from_manifest

    captured: dict = {}

    def fake_run(**flags):
        captured.update(flags)
        return {"stdout": "", "stderr": "", "returncode": 0}

    def fake_resolve(aoi, key, **_kw):
        return artefact if key == "lc_class_fractions_100m" else tmp_path / "x"

    with (
        patch("mal_core.download.manifest.validate_completeness", return_value=[]),
        patch("mal_core.download.catalog.resolve", side_effect=fake_resolve),
        patch("mal_core.abm.wrapper.CppAbmWrapper") as wrapper_cls,
    ):
        wrapper_cls.return_value.run.side_effect = fake_run
        run_abm_from_manifest(
            aoi="accra-coastal-test", days=1, output_dir=tmp_path,
            data_root=tmp_path, **kwargs,
        )
    return captured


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


def test_artefact_flag_is_on_by_default(tmp_path):
    # W3 step 1: pools.enabled defaults to true, so the artefact is passed
    # without asking. This replaces the pre-W3 assertion that it was off by
    # default (the opt-in default was the legacy route, which is no longer the default).
    art = _tiny_artefact(tmp_path)
    flags = _run_with_artefact(tmp_path, art)
    assert flags["lc_class_fractions"] == art


def test_artefact_flag_is_off_on_the_legacy_route(tmp_path, monkeypatch):
    # LEGACY route, pinned by a constants copy with pools.enabled = false.
    # Removed with the legacy code (next step of W3).
    constants = Path(__file__).resolve().parents[1] / "config" / "model_constants.yaml"
    legacy = tmp_path / "legacy_constants.yaml"
    text = constants.read_text()
    assert text.count("  enabled: true") == 1       # the only enabled key is pools.enabled
    legacy.write_text(text.replace("  enabled: true", "  enabled: false", 1))
    monkeypatch.setenv("MAL_MODEL_CONSTANTS", str(legacy))
    flags = _run_with_artefact(tmp_path, _tiny_artefact(tmp_path))
    assert "lc_class_fractions" not in flags


def test_artefact_flag_opt_in_passes_validated_path(tmp_path):
    art = _tiny_artefact(tmp_path)
    flags = _run_with_artefact(tmp_path, art, use_lc_artifact=True)
    assert flags["lc_class_fractions"] == art


def test_artefact_flag_rejects_wrong_version(tmp_path):
    import pytest

    with pytest.raises(ValueError, match="contract_version"):
        _run_with_artefact(tmp_path, _tiny_artefact(tmp_path, "4.0"), use_lc_artifact=True)


def test_artefact_flag_requires_manifest_entry_and_file(tmp_path):
    import pytest

    with pytest.raises(FileNotFoundError, match="100 m land-cover artefact"):
        _run_with_artefact(tmp_path, None, use_lc_artifact=True)
    with pytest.raises(FileNotFoundError, match="not found"):
        _run_with_artefact(tmp_path, tmp_path / "missing.nc", use_lc_artifact=True)
