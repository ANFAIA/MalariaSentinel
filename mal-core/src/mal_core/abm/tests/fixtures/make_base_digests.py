"""Writes the E00-E19 baseline of the plan charcas-individuales (W0).

``tests/golden/base_E00_E19/digests.json`` maps ``<scenario>[_<variant>]`` to the
SHA-256 of every deterministic artefact (``.tif``, ``.json``, ``.jsonl``,
``.parquet``) that the UNCHANGED engine writes. The W2 gate (``pools.enabled =
false``) and the W3 cutover compare against it.

Usage (from the repo root, with the engine copied to ``abm/bin``)::

    uv run --project mal-core python \
        mal-core/src/mal_core/abm/tests/fixtures/make_base_digests.py [--check]

``--check`` recomputes and compares with the stored file (exit 1 on a difference).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ABM_TESTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ABM_TESTS))

from scenarios import harness as h  # noqa: E402

OUT = ABM_TESTS / "golden" / "base_E00_E19" / "digests.json"


def compute(src: str | None) -> dict[str, dict[str, str]]:
    script = h.REPO_ROOT / "mal-execution" / "scripts" / "make_synthetic_aoi.py"
    cmd = [sys.executable, str(script), "--out", str(h.DATA_ROOT / h.AOI_SLUG), "--scenario", "E00"]
    if src:
        cmd += ["--src", src]
    subprocess.run(cmd, check=True, cwd=h.REPO_ROOT, capture_output=True)
    digests: dict[str, dict[str, str]] = {}
    # legacy=True: the baseline is the PATCH route (a constants copy with
    # pools.enabled = false, and the spec's legacy_overrides), whatever the
    # default of model_constants.yaml is.
    with tempfile.TemporaryDirectory() as tmp:
        for sid in h.ALL_IDS:
            for run in h.run_scenario(sid, out_root=Path(tmp), legacy=True):
                key = sid if run.variant is None else f"{sid}_{run.variant}"
                digests[key] = h.artifact_digests(run.out_dir)
    return digests


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--src", help="data/accra-coastal-test directory (gitignored data; default: <repo>/data/accra-coastal-test)")
    args = ap.parse_args()
    digests = compute(args.src)
    if args.check:
        stored = json.loads(OUT.read_text())
        bad = sorted(k for k in set(stored) | set(digests) if stored.get(k) != digests.get(k))
        if bad:
            print("DIFFERENT:", bad)
            return 1
        print("E00-E19 identical to the baseline")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(digests, indent=1, sort_keys=True) + "\n")
    print(f"wrote {OUT} ({len(digests)} runs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
