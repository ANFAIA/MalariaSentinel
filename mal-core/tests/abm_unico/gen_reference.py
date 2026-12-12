"""Generador de la referencia congelada de la CLI vieja (plan abm-handle-unico, sección 3/8).

Ejecuta una entrada de referencia con el binario viejo a través del mismo camino que el
harness de escenarios (``via_api=False``, es decir, el programa compilado) y guarda el
SHA-256 de cada fichero de salida y el contenido de los sidecars JSON en
``reference_hashes.json``.

Trabaja sobre una copia temporal del AOI: el harness declara el escenario en el
``manifest.json`` del AOI antes de cada ejecución, y el AOI real no debe modificarse.

Uso (desde mal-core):
    uv run python tests/abm_unico/gen_reference.py <entrada>
    uv run python tests/abm_unico/gen_reference.py verdicts

``verdicts`` ejecuta las suites del harness de escenarios por la CLI vieja (ROUTE='cli') en
una copia temporal del árbol y guarda ``reference_hashes.json["verdicts"]``: un veredicto por
escenario del catálogo (pasa, falla_esperado, informativo, omitido).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]                       # tests/abm_unico -> mal-core -> raíz del repositorio
OUT_FILE = HERE / "reference_hashes.json"
CLI_TAG = "cli-vieja-abm-handle-unico"
SIDECAR_KEYS = ("n_rollouts", "rollout_index", "seed")   # campos pequeños que guardan las entradas compactas

# Entradas de referencia.
# "variant": la variante del escenario que se ejecuta (None = el escenario sin variantes).
# "compact": True guarda de cada sidecar solo SIDECAR_KEYS (el contenido completo sería demasiado grande).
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
    # S8 (ensemble) sobre el AOI sintético, sin escenario, 30 días, año 2024 (mes 6).
    # La CLI vieja rechaza --scenario con --n-rollouts distinto de 1 (run_cli.cpp).
    "ensemble3": {"aoi": "accra-synth-10x10", "scenario": None, "variant": None,
                  "seed": 1, "days": 30, "month": 6, "n_rollouts": 3, "compact": True,
                  "note": ("Ensemble de 3 rollouts, semilla base 1 (semillas 1, 2, 3), 30 dias, "
                           "AOI accra-synth-10x10, sin escenario, anio 2024 mes 6. Sidecars compactos.")},
    # Solos del ensemble: mismo AOI, 30 días, un rollout, semillas 1, 2 y 3.
    "solo_seed1": {"aoi": "accra-synth-10x10", "scenario": None, "variant": None,
                   "seed": 1, "days": 30, "month": 6, "compact": True},
    "solo_seed2": {"aoi": "accra-synth-10x10", "scenario": None, "variant": None,
                   "seed": 2, "days": 30, "month": 6, "compact": True},
    "solo_seed3": {"aoi": "accra-synth-10x10", "scenario": None, "variant": None,
                   "seed": 3, "days": 30, "month": 6, "compact": True},
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _cli_commit() -> str:
    out = subprocess.run(["git", "rev-parse", f"{CLI_TAG}^{{commit}}"], cwd=REPO,
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()


def _aoi_source(cfg: dict[str, Any]) -> Path:
    return REPO / "runs" / "synthetic" / cfg["aoi"]


def _run_plain(cfg: dict[str, Any], data_root: Path, out_dir: Path, consts_dir: Path) -> None:
    """A plain AOI run (no scenario) through the wrapper, with the harness's constants.

    The synthetic AOI takes the harness bbox (it is not in the catalog). The year is 2024.
    """
    from mal_core.abm.tests.scenarios import harness
    from mal_core.abm.wrapper import run_abm_from_manifest

    bbox_kw = {"bbox": harness.AOI_BBOX} if cfg["aoi"] == harness.AOI_SLUG else {}
    with harness._constants_for(False, consts_dir):
        result = run_abm_from_manifest(
            aoi=cfg["aoi"], data_root=data_root, year=2024, **bbox_kw,
            month=cfg["month"], days=cfg["days"], seed=cfg["seed"],
            n_rollouts=cfg.get("n_rollouts", 1), output_dir=out_dir,
            enable_transmission=True, debug=False, via_api=False, observe=None)
    if result.get("returncode", 0) != 0:
        raise RuntimeError(f"{cfg['aoi']} (plain): binary exited {result['returncode']}: "
                           f"{result.get('stderr', '')[-800:]}")


def _run_scenario(cfg: dict[str, Any], data_root: Path, out_dir: Path, consts_dir: Path) -> None:
    """A scenario entry (one rollout): the harness's own run path, as the scenario tests use it."""
    from mal_core.abm.tests.scenarios import harness

    sid, aoi = cfg["scenario"], cfg["aoi"]
    spec = harness.load_spec(sid)
    wanted = cfg["variant"]                    # None: the scenario without variants
    chosen = [eng for label, eng in harness.expand_variants(spec) if label == wanted]
    if len(chosen) != 1:
        raise RuntimeError(f"{sid} has no variant {wanted!r} (one run per entry)")
    eng = {**chosen[0], "seed": cfg["seed"], "days": cfg["days"]}
    # A per-day series must match the run length: E20 declares 40 days of rain, and the
    # entry runs 10, so the entry takes the first 10 values of the scenario's own series.
    if isinstance(eng.get("rain_series_mm"), list) and len(eng["rain_series_mm"]) > cfg["days"]:
        eng["rain_series_mm"] = eng["rain_series_mm"][:cfg["days"]]
    with harness._constants_for(False, consts_dir), \
            harness._spec_constants(spec.get("config_overrides"), consts_dir / sid):
        harness._run_engine_once(sid, None, eng, harness._engine_spec(eng, legacy=False),
                                 out_dir, data_root, True, cfg["month"], False)


def _rollout_data(files: dict[str, str], aoi: str, seed: int, n_rollouts: int) -> dict[str, dict[str, str]]:
    """Digest of each rollout's data files (every non-JSON file), keyed by role.

    Rollout k (1-based) of an ensemble writes its files with the index token ``_seed<k-1>``
    (4 digits) inserted after the base stem ``<aoi>_abm_seed<seed>``, either right after it
    (``..._seed0000.tif``, ``..._seed0000_day001.tif``) or after a component
    (``..._transmission_seed0000.tif``). The role is the file name with that token removed:
    ``.tif``, ``_day001.tif``, ``_transmission.tif``. A single-rollout run has no token, and its
    roles line up with the ensemble's. Every data file must belong to exactly one rollout.
    """
    base = f"{aoi}_abm_seed{seed:04d}"
    data = {n: d for n, d in files.items() if not n.endswith(".json")}
    out: dict[str, dict[str, str]] = {}
    owner: dict[str, int] = {}
    for k in range(1, n_rollouts + 1):
        token = "" if n_rollouts == 1 else f"_seed{k - 1:04d}"
        roles: dict[str, str] = {}
        for n, d in data.items():
            if not n.startswith(base):
                continue
            rest = n[len(base):]
            if n_rollouts == 1:
                if re.search(r"_seed\d{4}", rest):
                    continue
                role = rest
            else:
                if rest.count(token) != 1 or re.search(r"_seed\d{4}", rest.replace(token, "", 1)):
                    continue
                role = rest.replace(token, "", 1)
            roles[role] = d
            owner[n] = owner.get(n, 0) + 1
        out[str(k)] = roles
    bad = sorted(n for n in data if owner.get(n, 0) != 1)
    if bad:
        raise RuntimeError(f"data files not owned by exactly one rollout: {bad}")
    return out


def _compact(sidecar: dict[str, Any]) -> dict[str, Any]:
    return {k: sidecar[k] for k in SIDECAR_KEYS if k in sidecar}


def generate(name: str) -> dict[str, Any]:
    """Run entry ``name`` with the old CLI in a temporary directory.

    Returns ``{"files": {name: sha256}, "sidecars": {name.json: parsed content}}``, plus
    ``rollout_data`` for ensembles.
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
        shutil.copytree(_aoi_source(cfg), data_root / aoi)   # copy: the real AOI is never written
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        consts_dir = tmp_path / "consts"

        previous_route = harness.ROUTE
        harness.ROUTE = "cli"                # via_api=False: the compiled program, as the harness does
        try:
            if sid is None:
                _run_plain(cfg, data_root, out_dir, consts_dir)
            else:
                _run_scenario(cfg, data_root, out_dir, consts_dir)
        finally:
            harness.ROUTE = previous_route

        files = {p.name: _sha256(p) for p in sorted(out_dir.iterdir()) if p.is_file()}
        sidecars = {n: json.loads((out_dir / n).read_text()) for n in files if n.endswith(".json")}
    if cfg.get("compact"):
        sidecars = {n: _compact(s) for n, s in sidecars.items()}
    result: dict[str, Any] = {"files": files, "sidecars": sidecars}
    if cfg.get("n_rollouts", 1) > 1:
        result["rollout_data"] = _rollout_data(files, aoi, cfg["seed"], cfg["n_rollouts"])
    return result


# ----------------------------------------------------------------------------
# Veredictos de los escenarios del catálogo (S11, fase 0)
#
# Las suites del harness (test_scenarios.py, test_bite_scenarios.py, test_pool_scenarios.py)
# se ejecutan con MAL_SCENARIO_ROUTE=cli en una copia temporal del árbol: sus fixtures
# regeneran el AOI sintético en runs/synthetic, y ese directorio no debe tocarse. Cada test se
# asigna a un escenario por su parametrización ([E20]) o por su nombre (test_e20_...,
# test_e_df_...). Un escenario recibe:
#   falla_esperado  si algún test suyo es xfail (strict, la clasificación de pytest);
#   informativo     si su spec es mode "report" y ninguno falla ni es xfail;
#   omitido         si no hay tests que lo cubran o todos se saltan;
#   pasa            en el resto.
# Un test que falla no encaja en las cuatro categorías: el veredicto sale "falla".
# ----------------------------------------------------------------------------

VERDICT_SUITES = (
    "mal-core/src/mal_core/abm/tests/test_scenarios.py",
    "mal-core/src/mal_core/abm/tests/test_bite_scenarios.py",
    "mal-core/src/mal_core/abm/tests/test_pool_scenarios.py",
)
SCENARIOS_REL = Path("mal-core/src/mal_core/abm/tests/scenarios")
COPY_TREES = ("mal-core/src", "mal-core/config", "mal-commonlib/src", "mal-execution/scripts")
COPY_IGNORE = shutil.ignore_patterns("__pycache__", "build", ".pytest_cache", "*.pyc")


def catalog_ids() -> list[str]:
    """Los identificadores de primer nivel de catalog.yaml, en su orden."""
    text = (REPO / SCENARIOS_REL / "catalog.yaml").read_text()
    return re.findall(r"^(E[\w-]*):\s*$", text, flags=re.M)


def _outcomes(junit: Path) -> list[tuple[str, str]]:
    """(nombre del test, resultado) de un informe JUnit de pytest."""
    out = []
    for case in ET.parse(junit).getroot().iter("testcase"):
        kids = {c.tag: c for c in case}
        if "failure" in kids or "error" in kids:
            outcome = "falla"
        elif "skipped" in kids:
            outcome = "xfail" if kids["skipped"].get("type") == "pytest.xfail" else "skipped"
        else:
            outcome = "passed"
        out.append((case.get("name", ""), outcome))
    return out


def _scenario_of(test_name: str) -> str | None:
    """El escenario que cubre un test: por su parametrización o por el prefijo de su nombre."""
    m = re.search(r"\[(E-DF|E\d{2})(?=[\]-])", test_name)
    if m:
        return m.group(1)
    if test_name.startswith("test_e_df"):
        return "E-DF"
    m = re.match(r"test_e(\d{2})_", test_name)
    return f"E{m.group(1)}" if m else None


def _verdict(outcomes: set[str], mode: str | None) -> str:
    if not outcomes or outcomes <= {"skipped"}:
        return "omitido"
    if "falla" in outcomes:
        return "falla"
    if "xfail" in outcomes:
        return "falla_esperado"
    if mode == "report":
        return "informativo"
    return "pasa"


def generate_verdicts() -> tuple[dict[str, str], dict[str, set[str]]]:
    """Ejecuta las suites por la CLI vieja en una copia temporal y devuelve el veredicto de cada
    escenario del catálogo y los resultados de los tests que lo cubren."""
    ids = catalog_ids()
    with tempfile.TemporaryDirectory(prefix="abm_unico_verdicts_") as tmp:
        tmp_path = Path(tmp)
        dest = tmp_path / "tree"
        for rel in COPY_TREES:
            shutil.copytree(REPO / rel, dest / rel, ignore=COPY_IGNORE)
        # El AOI de origen es un enlace simbólico a data/ (solo lectura); copytree lo sigue.
        shutil.copytree(REPO / "data" / "accra-coastal-test",
                        dest / "data" / "accra-coastal-test", ignore=COPY_IGNORE)
        junit = tmp_path / "junit.xml"
        env = {**os.environ, "MAL_SCENARIO_ROUTE": "cli", "PYTHONDONTWRITEBYTECODE": "1",
               "PYTHONPATH": os.pathsep.join([str(dest / "mal-core" / "src"),
                                              str(dest / "mal-commonlib" / "src")])}
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", *VERDICT_SUITES, "-p", "no:cacheprovider", "-q",
             "-o", "junit_family=xunit2", f"--junitxml={junit}",
             # fija la ruta del harness (h.ROUTE == "api") en lugar de comprobar un comportamiento
             "--deselect", "mal-core/src/mal_core/abm/tests/test_scenarios.py::"
             "test_e07_emergence_is_observable_through_the_state_api_without_debug"],
            cwd=dest, env=env, capture_output=True, text=True)
        print(proc.stdout.splitlines()[-1] if proc.stdout.strip() else "(sin salida de pytest)")
        if not junit.exists():
            raise RuntimeError(f"pytest no produjo informe JUnit; cola de stderr:\n{proc.stderr[-1500:]}")
        outcomes = _outcomes(junit)

    covered: dict[str, set[str]] = {sid: set() for sid in ids}
    for name, outcome in outcomes:
        sid = _scenario_of(name)
        if sid in covered:
            covered[sid].add(outcome)
    verdicts: dict[str, str] = {}
    for sid in ids:
        spec = json.loads((REPO / SCENARIOS_REL / f"{sid}.json").read_text())
        verdicts[sid] = _verdict(covered[sid], spec.get("mode"))
    return verdicts, covered


def verdicts_main() -> int:
    verdicts, covered = generate_verdicts()
    doc: dict[str, Any] = {}
    if OUT_FILE.exists():
        doc = json.loads(OUT_FILE.read_text())
    doc["verdicts"] = verdicts
    OUT_FILE.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    for sid, verdict in verdicts.items():
        print(f"{sid:6s} {verdict:15s} resultados de tests: {', '.join(sorted(covered[sid])) or '-'}")
    print(f"{len(verdicts)} escenarios -> {OUT_FILE} (clave 'verdicts')")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[1] == "verdicts":
        return verdicts_main()
    if len(argv) != 2 or argv[1] not in ENTRIES:
        print(f"usage: gen_reference.py {{{'|'.join(sorted(ENTRIES))}|verdicts}}", file=sys.stderr)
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
