"""Runs the C++ engine on a synthetic scenario and reads back what the package needs.

The oracle is the engine itself: ``--heuristic-mode oracle`` resolves every round with the full
cascade, with the mobility on as shipped, and ``--debug`` writes the reference log (one JSON line
per female-day with the raw inputs of q and the truth). Common random numbers (decision 20): the
streams of a female-day are a function of (micro seed, uid, day, phase) only, so the same seed
gives the same cascade in ``oracle`` and ``approx``.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from mal_core.abm.clean_parquet import read_parquet_clean_frame

# pandas 3 keeps strings in pyarrow arrays; once the engine module (its own Arrow) has run in this
# process those strings come back zeroed (column names included). Object strings avoid it.
pd.set_option("future.infer_string", False)

AOI_SLUG = "accra-synth-10x10"
AOI_BBOX = "-0.2,5.7,-0.10971147034573944,5.789842104336081"
SCENARIO_ID = "QCAL"
REPO_ROOT = Path(__file__).resolve().parents[6]
CONSTANTS_YAML = REPO_ROOT / "mal-core" / "config" / "model_constants.yaml"
DEFAULT_AOI_SRC = REPO_ROOT / "runs" / "synthetic" / AOI_SLUG

INPUT_COLUMNS = ["n50", "n70", "n100", "n150", "n200", "n250", "n300", "d", "crowd", "wu", "wv", "animals_km2"]


def _yaml_scalar(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    return f'"{v}"'


def constants_text(overrides: dict[str, Any]) -> str:
    """``model_constants.yaml`` with dotted scalar keys replaced (comments kept). A missing key
    is an error, never a silent no-op."""
    lines = CONSTANTS_YAML.read_text().split("\n")
    for dotted, value in overrides.items():
        want = dotted.split(".")
        stack: list[tuple[int, str]] = []
        hit = False
        for i, line in enumerate(lines):
            m = re.match(r"^(\s*)([A-Za-z_]\w*):(.*)$", line)
            if m is None:
                continue
            indent, key, rest = len(m.group(1)), m.group(2), m.group(3)
            while stack and stack[-1][0] >= indent:
                stack.pop()
            if [k for _, k in stack] + [key] == want:
                comment = re.search(r"\s+#.*$", rest)
                lines[i] = f"{m.group(1)}{key}: {_yaml_scalar(value)}" + (comment.group(0) if comment else "")
                hit = True
                break
            stack.append((indent, key))
        if not hit:
            raise KeyError(f"model_constants.yaml has no key {dotted!r}")
    return "\n".join(lines)


@dataclass
class Workspace:
    """A private copy of the synthetic AOI (a worker never shares files with another)."""
    root: Path
    aoi_dir: Path = field(init=False)

    def __post_init__(self) -> None:
        self.root = Path(self.root)
        self.aoi_dir = self.root / AOI_SLUG

    @classmethod
    def create(cls, root: str | Path, aoi_src: str | Path = DEFAULT_AOI_SRC) -> "Workspace":
        """Create a calibration workspace from the synthetic AOI at aoi_src, under root."""
        ws = cls(Path(root))
        src = Path(aoi_src)
        if not (src / "manifest.json").exists():
            raise FileNotFoundError(
                f"synthetic AOI not found at {src}: build it with mal-execution/scripts/make_synthetic_aoi.py "
                "(--src <accra-coastal-test dir>)")
        if not ws.aoi_dir.exists():
            ws.aoi_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, ws.aoi_dir, ignore=shutil.ignore_patterns("scenarios", "*_weak.nc"))
        (ws.aoi_dir / "scenarios").mkdir(exist_ok=True)
        return ws

    def host_static(self) -> Path:
        """Path of the host-static NetCDF of this workspace AOI."""
        return self.aoi_dir / f"{AOI_SLUG}_host_static.nc"

    def _strong_wind_name(self) -> str:
        stash = self.aoi_dir / "wind_entry.json"
        return json.loads(stash.read_text())["files"]["wind"]

    def scaled_wind_file(self, max_ms: float) -> Path:
        """A copy of the synthetic wind field scaled so its largest speed is ``max_ms``."""
        import xarray as xr

        strong = self.aoi_dir / self._strong_wind_name()
        out = self.aoi_dir / f"wind_max{max_ms:.3f}.nc"
        if out.exists():
            return out
        with xr.open_dataset(strong) as ds:
            ds = ds.load()
        speed = np.hypot(ds["u100"], ds["v100"])
        scale = max_ms / float(speed.max())
        ds["u100"] = ds["u100"] * scale
        ds["v100"] = ds["v100"] * scale
        ds.to_netcdf(out)
        return out

    def declare(self, wind_max_ms: float) -> None:
        """One scenario key; the wind entry present only when the run has wind."""
        manifest = json.loads((self.aoi_dir / "manifest.json").read_text())
        ds = manifest["datasets"]
        for key in [k for k in ds if k.startswith("scenario:")]:
            ds.pop(key)
        ds.pop("wind", None)
        if wind_max_ms > 0.0:
            entry = json.loads((self.aoi_dir / "wind_entry.json").read_text())
            entry["files"] = {"wind": self.scaled_wind_file(wind_max_ms).name}
            ds["wind"] = entry
        manifest["expected_files"] = [f for f in manifest.get("expected_files", [])
                                      if not f.startswith("scenarios/")] + [f"scenarios/{SCENARIO_ID}.json"]
        ds[f"scenario:{SCENARIO_ID}"] = {"type": "static", "format": "json", "required_for_abm": False,
                                         "files": {SCENARIO_ID: f"scenarios/{SCENARIO_ID}.json"}}
        (self.aoi_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))


def scenario_spec(seed: int, days: int, females: np.ndarray, people: np.ndarray, *,
                  inseminated: bool = True, swarm_sites: np.ndarray | None = None) -> dict[str, Any]:
    """The engine's scenario: ``females`` is an (n, 2) array (or (n, 3) with a 0/1 inseminated column)
    of host-seeking adults; ``people`` an (m, 2) array of susceptible people."""
    ins_col = females[:, 2] if females.shape[1] > 2 else np.full(len(females), 1.0 if inseminated else 0.0)
    spec: dict[str, Any] = {
        "id": SCENARIO_ID, "mode": "report", "seed": int(seed), "days": int(days),
        "agents": [{"x": round(float(x), 1), "y": round(float(y), 1), "sex": "FEMALE",
                    "state": "HOST_SEEKING", "age_days": 0, "inseminated": bool(i)}
                   for (x, y), i in zip(females[:, :2], ins_col)],
        "aquatic": [], "livestock": [], "overrides": {},
        "humans": [{"x": round(float(x), 1), "y": round(float(y), 1), "state": "SUSCEPTIBLE", "timer": 0}
                   for x, y in people],
    }
    if swarm_sites is not None:                    # Paso 8c: the swarm stimulus of the uninseminated female
        spec["swarm_sites"] = [{"id": i, "x_m": round(float(x), 1), "y_m": round(float(y), 1),
                                "marker_type": "firewood_pile"} for i, (x, y) in enumerate(swarm_sites)]
    return spec


@dataclass
class RunResult:
    """Result of one engine run: output directory, manifest, wall time and the reference log columns."""
    out_dir: Path
    manifest: dict[str, Any]
    seconds: float
    reference: dict[str, np.ndarray] | None = None   # columns of the reference log


def write_parquet_clean(frame: Any, path: str | Path) -> None:
    """Writes a DataFrame as Parquet from a clean child process (``-I``), not in this process: once
    the engine module is loaded here, pyarrow fails in-process (ArrowKeyError). The frame travels as
    a pickle beside the target, so its dtypes are kept exactly."""
    path = Path(path)
    tmp = path.parent / (path.name + ".pickle")
    frame.to_pickle(tmp)
    try:
        subprocess.run([sys.executable, "-I", "-c",
                        "import pandas as pd,sys;pd.read_pickle(sys.argv[1]).to_parquet(sys.argv[2])",
                        str(tmp), str(path)], check=True, capture_output=True, text=True)
    finally:
        tmp.unlink(missing_ok=True)


def read_reference(path: Path) -> dict[str, np.ndarray]:
    """Read the reference log (one JSON row per query) into arrays of inputs and labels."""
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    n = len(rows)
    inputs = np.zeros((n, len(INPUT_COLUMNS)))
    for i, r in enumerate(rows):
        inputs[i, :7] = r["n"]
        inputs[i, 7:] = (r["d"], r["crowd"], r["wu"], r["wv"], r["animals_km2"])
    return {"uid": np.array([r["uid"] for r in rows], dtype=np.int64),
            "day": np.array([r["day"] for r in rows], dtype=np.int32),
            "x": np.array([r["x"] for r in rows]), "y": np.array([r["y"] for r in rows]),
            "truth": np.array([r["truth"] for r in rows], dtype=np.int8),
            "q": np.array([r["q"] for r in rows]), "inputs": inputs}


def run_engine(ws: Workspace, spec: dict[str, Any], *, species: str, wind_max_ms: float,
               mode: str = "oracle", round_model: str | Path | None = None,
               round_model_dir: str | Path | None = None,
               config_overrides: dict[str, Any] | None = None, debug: bool = True,
               out_dir: Path | None = None, keep: bool = False, flight_threads: int = 2,
               timeout: int = 1800) -> RunResult:
    """One engine run. ``config_overrides`` are dotted ``model_constants.yaml`` keys (the species
    row of the run is always set from ``species``)."""
    from mal_core.abm.wrapper import run_abm_from_manifest

    out_dir = Path(out_dir) if out_dir else ws.root / "runs" / f"{spec['seed']}-{species}-{mode}"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    consts = out_dir / "model_constants.yaml"
    consts.write_text(constants_text({"species.default_species": species, **(config_overrides or {})}))
    (ws.aoi_dir / "scenarios" / f"{SCENARIO_ID}.json").write_text(json.dumps(spec))
    ws.declare(wind_max_ms)
    previous = os.environ.get("MAL_MODEL_CONSTANTS")
    os.environ["MAL_MODEL_CONSTANTS"] = str(consts)
    t0 = time.perf_counter()
    try:
        kw: dict[str, Any] = dict(heuristic_mode=mode, threads=flight_threads)
        if round_model is not None:
            kw["round_model"] = str(round_model)
        if round_model_dir is not None:
            kw["round_model_dir"] = str(round_model_dir)
        res = run_abm_from_manifest(
            aoi=AOI_SLUG, data_root=ws.root, scenario=SCENARIO_ID, bbox=AOI_BBOX, year=2024, month=6,
            days=int(spec["days"]), seed=int(spec["seed"]), output_dir=out_dir,
            enable_transmission=False, debug=debug, timeout=timeout, **kw)
    finally:
        if previous is None:
            os.environ.pop("MAL_MODEL_CONSTANTS", None)
        else:
            os.environ["MAL_MODEL_CONSTANTS"] = previous
    seconds = time.perf_counter() - t0
    if res.get("returncode", 0) != 0:
        raise RuntimeError(f"engine exited {res['returncode']}: {res.get('stderr', '')[-1200:]}")
    stem = f"{AOI_SLUG}_abm_seed{int(spec['seed']):04d}"
    manifest = json.loads((out_dir / f"{stem}_run_manifest.json").read_text())
    ref = None
    ref_path = out_dir / f"{stem}_rounds_reference.jsonl"
    if debug and ref_path.exists():
        ref = read_reference(ref_path)
    if not keep:
        shutil.rmtree(out_dir, ignore_errors=True)
    return RunResult(out_dir, manifest, seconds, ref)
