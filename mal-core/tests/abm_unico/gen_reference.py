"""Generador de la referencia congelada de la CLI vieja (plan abm-handle-unico, sección 3/8).

Ejecuta una entrada de referencia con el binario viejo a través del mismo camino que el
harness de escenarios (``via_api=False``, es decir, el programa compilado) y guarda el
SHA-256 de cada fichero de salida y el contenido parseado de los sidecars JSON en
``reference_hashes.json``.

Trabaja sobre una copia temporal del AOI: el harness declara el escenario en el
``manifest.json`` del AOI antes de cada ejecución, y el AOI real no debe modificarse.

Uso (desde mal-core):
    uv run python tests/abm_unico/gen_reference.py standard|pools|transmission
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]                       # tests/abm_unico -> mal-core -> raíz del repositorio
OUT_FILE = HERE / "reference_hashes.json"
CLI_TAG = "cli-vieja-abm-handle-unico"

# Entradas de referencia (plan abm-handle-unico, sección 3: tres entradas).
# "variant": la variante del escenario que se ejecuta (None = el escenario sin variantes).
# E20 declara 200 réplicas de 40 días y cinco variantes de larvas; aquí se fuerza una sola
# ejecución: la variante n32 (la de menos larvas), semilla 1, 10 días.
ENTRIES: dict[str, dict[str, Any]] = {
    "standard": {"aoi": "accra-synth-10x10", "scenario": "E00", "variant": None,
                 "seed": 1, "days": 10, "month": 6},
    "pools": {
        "aoi": "accra-synth-10x10", "scenario": "E20", "variant": "n32",
        "seed": 1, "days": 10, "month": 6,
        "note": ("E20 variante n32 (32 larvas en la charca 0), semilla 1, 10 dias. E20 declara 200 "
                 "replicas de 40 dias: aqui una sola ejecucion, con los 10 primeros valores de su "
                 "rain_series_mm (la longitud debe coincidir con days)."),
    },
    "transmission": {
        "aoi": "accra-synth-10x10", "scenario": "E09", "variant": None,
        "seed": 1, "days": 10, "month": 6,
        "note": ("E09 (una hembra infecciosa y dos personas susceptibles, 10 dias). Es el unico "
                 "escenario del catalogo con un agente infective:true y personas, y es corto. Su "
                 "config_overrides fija p_animal=0, asi que las picaduras son humanas."),
    },
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _cli_commit() -> str:
    out = subprocess.run(["git", "rev-parse", f"{CLI_TAG}^{{commit}}"], cwd=REPO,
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()


def generate(name: str) -> dict[str, Any]:
    """Run entry ``name`` with the old CLI in a temporary directory.

    Returns ``{"files": {name: sha256}, "sidecars": {name.json: parsed content}}``.
    """
    if name not in ENTRIES:
        raise KeyError(f"unknown reference entry: {name!r} (known: {sorted(ENTRIES)})")
    cfg = ENTRIES[name]
    aoi, sid = cfg["aoi"], cfg["scenario"]

    # The harness runs the old CLI through the wrapper; importing it here keeps this
    # script on exactly the route the harness uses.
    from mal_core.abm.tests.scenarios import harness

    with tempfile.TemporaryDirectory(prefix="abm_unico_ref_") as tmp:
        tmp_path = Path(tmp)
        data_root = tmp_path / "data"
        shutil.copytree(REPO / "runs" / "synthetic" / aoi, data_root / aoi)
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        consts_dir = tmp_path / "consts"

        spec = harness.load_spec(sid)
        wanted = cfg["variant"]                # None: the scenario without variants
        chosen = [eng for label, eng in harness.expand_variants(spec) if label == wanted]
        if len(chosen) != 1:
            raise RuntimeError(f"{sid} has no variant {wanted!r} (one run per entry)")
        eng = {**chosen[0], "seed": cfg["seed"], "days": cfg["days"]}
        # A per-day series must match the run length: E20 declares 40 days of rain, and the
        # entry runs 10, so the entry takes the first 10 values of the scenario's own series.
        if isinstance(eng.get("rain_series_mm"), list) and len(eng["rain_series_mm"]) > cfg["days"]:
            eng["rain_series_mm"] = eng["rain_series_mm"][:cfg["days"]]

        previous_route = harness.ROUTE
        harness.ROUTE = "cli"                # via_api=False: the compiled program, as the harness does
        try:
            with harness._constants_for(False, consts_dir), \
                    harness._spec_constants(spec.get("config_overrides"), consts_dir / sid):
                harness._run_engine_once(sid, None, eng, harness._engine_spec(eng, legacy=False),
                                         out_dir, data_root, True, cfg["month"], False)
        finally:
            harness.ROUTE = previous_route

        files = {p.name: _sha256(p) for p in sorted(out_dir.iterdir()) if p.is_file()}
        sidecars = {n: json.loads((out_dir / n).read_text()) for n in files if n.endswith(".json")}
    return {"files": files, "sidecars": sidecars}


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in ENTRIES:
        print(f"usage: gen_reference.py {{{'|'.join(sorted(ENTRIES))}}}", file=sys.stderr)
        return 2
    name = argv[1]
    result = generate(name)
    if "note" in ENTRIES[name]:
        result["note"] = ENTRIES[name]["note"]

    doc: dict[str, Any] = {}
    if OUT_FILE.exists():
        doc = json.loads(OUT_FILE.read_text())
    doc["cli_commit"] = _cli_commit()
    doc.setdefault("runs", {})
    doc["runs"][name] = result
    doc.setdefault("verdicts", {})
    OUT_FILE.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")

    print(f"{name}: {len(result['files'])} files, {len(result['sidecars'])} sidecars -> {OUT_FILE}")
    for fname, digest in result["files"].items():
        print(f"  {digest}  {fname}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
