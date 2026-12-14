"""Catalog AOIs must reach the C++ engine with their aois.yaml bbox.

The C++ binary only knows ``ghana`` natively; every other catalog slug
(``accra-coastal-test``, future regions) must receive the registry bbox,
resolution and scale from the Python wrapper.  Without this the run aborts
with ``unknown --aoi slug`` even though ``malariasim datasets`` reports the
AOI as complete.

The tests fix the config dict that the in-process run hands to the Handle (``create_engine_cli``).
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


def _record_config(monkeypatch) -> list[dict]:
    """Replace ``create_engine_cli`` by a recorder; returns the list of config dicts it received."""
    from mal_core.abm import state_module

    configs: list[dict] = []

    class _Module:
        @staticmethod
        def create_engine_cli(config, **_kwargs):
            configs.append(dict(config))
            return _FakeEngine()

    monkeypatch.setattr(state_module, "import_state_module", lambda: _Module)
    return configs


def _run_manifest(tmp_path: Path, monkeypatch, **kwargs) -> dict:
    from mal_core.abm.wrapper import run_abm_from_manifest

    configs = _record_config(monkeypatch)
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
    (cfg,) = configs
    return cfg


def test_catalog_slug_forwards_registry_bbox_resolution_scale(tmp_path, monkeypatch):
    cfg = _run_manifest(tmp_path, monkeypatch)
    aoi = AOI.from_slug("accra-coastal-test")

    assert cfg["bbox"] == [float(coord) for coord in aoi.bbox]
    assert cfg["resolution_m"] == aoi.resolution_m
    assert cfg["scale"] == aoi.scale.value


def test_explicit_bbox_is_not_overridden(tmp_path, monkeypatch):
    cfg = _run_manifest(tmp_path, monkeypatch, bbox="1,2,3,4")
    assert cfg["bbox"] == [1.0, 2.0, 3.0, 4.0]      # a command-line string is sent as an array


def test_slug_outside_the_catalog_without_bbox_is_refused_in_python(tmp_path, monkeypatch):
    import pytest

    from mal_core.abm.wrapper import run_abm_from_manifest

    configs = _record_config(monkeypatch)
    (tmp_path / "custom-aoi").mkdir()
    (tmp_path / "custom-aoi" / "manifest.json").write_text(
        '{"aoi": "custom-aoi", "datasets": {"env": "x", "host_static": "x"}}')
    with patch("mal_core.download.manifest.validate_completeness", return_value=[]), \
            pytest.raises(ValueError, match="no es un slug del catálogo"):
        run_abm_from_manifest(aoi="custom-aoi", days=1, output_dir=tmp_path, data_root=tmp_path,
                              use_lc_artifact=False)
    assert configs == []                     # the engine is never built


def test_ghana_is_in_the_catalog_with_its_grid():
    """The engine receives Ghana's grid from aois.yaml: the catalog must always resolve it."""
    aoi = AOI.from_slug("ghana")
    assert aoi.bbox == (-3.5, 4.5, 1.5, 11.5)
    assert aoi.resolution_m == 1000


# -- 100 m artefact flag (always passed since W3 step 2: the pool route is the only route) --


def _run_with_artefact(tmp_path: Path, monkeypatch, artefact: Path | None, **kwargs) -> dict:
    from mal_core.abm.wrapper import run_abm_from_manifest

    configs = _record_config(monkeypatch)

    def fake_resolve(aoi, key, **_kw):
        return artefact if key == "lc_class_fractions_100m" else tmp_path / "x"

    def fake_require(aoi, data_dir):
        # The contract checks are covered by the acceptance suite (S12, S13); here only the path route.
        if artefact is None:
            raise FileNotFoundError("'lc_class_fractions_100m' is not in the inventory (fake)")
        return artefact

    with (
        patch("mal_core.download.manifest.validate_completeness", return_value=[]),
        patch("mal_core.download.catalog.resolve", side_effect=fake_resolve),
        patch("mal_core.download.lc_class_100m.require_lc_artefact", side_effect=fake_require),
    ):
        run_abm_from_manifest(
            aoi="accra-coastal-test", days=1, output_dir=tmp_path,
            data_root=tmp_path, **kwargs,
        )
    if not configs:             # a refused request never reaches the Handle
        return {}
    (cfg,) = configs
    return cfg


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


def test_artefact_key_is_on_by_default(tmp_path, monkeypatch):
    # The pool route is the only route, so the artefact is passed
    # without asking. This replaces the pre-W3 assertion that it was off by
    # default (the opt-in default was the legacy route, which is no longer the default).
    art = _tiny_artefact(tmp_path)
    cfg = _run_with_artefact(tmp_path, monkeypatch, art)
    assert cfg["lc_class_fractions"] == str(art)


def test_artefact_key_opt_in_passes_the_path_unchecked_by_python(tmp_path, monkeypatch):
    """The contract of the artefact (version, shape) is the engine's check: Python only forwards the path."""
    art = _tiny_artefact(tmp_path, "4.0")
    cfg = _run_with_artefact(tmp_path, monkeypatch, art, use_lc_artifact=True)
    assert cfg["lc_class_fractions"] == str(art)


def test_artefact_key_requires_manifest_entry(tmp_path, monkeypatch):
    import pytest

    with pytest.raises(FileNotFoundError, match="lc_class_fractions_100m"):
        _run_with_artefact(tmp_path, monkeypatch, None, use_lc_artifact=True)
