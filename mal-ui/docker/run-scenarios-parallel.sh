#!/bin/bash
# Desde el Mac: ejecuta los escenarios [UI]/[host]/[view] en N contenedores a la vez (cada uno con su Xvfb, su
# tauri-driver y su app: no comparten puertos ni display, porque cada contenedor tiene los suyos).
#
#   mal-ui/docker/run-scenarios-parallel.sh [-n N] [-k EXPR] [--fast]
#
#   -n N        contenedores en paralelo (por defecto 4; ~2 GiB de pico cada uno, OrbStack tiene ~15 GiB)
#   -k EXPR     solo los escenarios que cumplen la expresion de pytest -k
#   --fast      modo rapido para el dia a dia: omite los escenarios que costaron mas de 60 s (scenario-costs.txt)
#
# Reparto: los escenarios se colectan dentro del contenedor y se reparten con LPT (el mas caro al grupo menos
# cargado) segun mal-ui/docker/scenario-costs.txt (coste medido de la pasada base; sin entrada: 5 s).
# Resultados: ~/.cache/malariasentinel-ui/<worktree>/runs/<fecha>/ (un log por contenedor y el resumen).
# Los escenarios no cambian: solo se reparten entre contenedores; la semantica la fijan los tests.
set -eu

N=4; K=""; FAST=0
while [ $# -gt 0 ]; do
  case $1 in
    -n) N=$2; shift 2 ;;
    -k) K=$2; shift 2 ;;
    --fast) FAST=1; shift ;;
    *) echo "uso: $0 [-n N] [-k EXPR] [--fast]" >&2; exit 2 ;;
  esac
done

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
RUNS="$HOME/.cache/malariasentinel-ui/$(basename "$ROOT")/runs/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$RUNS"
COSTS="$ROOT/mal-ui/docker/scenario-costs.txt"
START=$(date +%s)

# 1) la lista de escenarios, colectada dentro del contenedor (mismo entorno que la ejecucion)
COLLECT_ARGS=(--collect-only -q -p no:cacheprovider --confcutdir=.)
[ -n "$K" ] && COLLECT_ARGS+=(-k "$K")
"$ROOT/mal-ui/docker/run.sh" bash -c "cd /work/mal-ui/tests/live && UV_NO_SYNC=1 pytest $(printf '%q ' "${COLLECT_ARGS[@]}")" \
  > "$RUNS/collected.raw" 2>&1 || { echo "la coleccion fallo: $RUNS/collected.raw" >&2; exit 1; }
grep '::' "$RUNS/collected.raw" > "$RUNS/collected.txt" || { echo "no hay escenarios" >&2; exit 1; }

# 2) reparto LPT por coste; --fast omite lo que costo mas de 60 s
python3 - "$COSTS" "$RUNS/collected.txt" "$N" "$FAST" "$RUNS" <<'PY'
import sys, pathlib
costs_path, collected, n, fast, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4] == "1", sys.argv[5]
costs = {}
for line in pathlib.Path(costs_path).read_text().splitlines():
    if line and not line.startswith("#"):
        name, secs = line.rsplit(" ", 1)
        costs[name] = float(secs)
ids = ["/work/mal-ui/tests/live/" + l.strip().split("/")[-1] for l in pathlib.Path(collected).read_text().splitlines() if "::" in l]  # ids absolutos: run-scenarios.sh trabaja en su propio cwd
def cost(node):
    return costs.get(node.split("::", 1)[1], 5.0)
if fast:
    ids = [i for i in ids if cost(i) <= 60.0]
groups = [[] for _ in range(n)]
load = [0.0] * n
for node in sorted(ids, key=lambda i: -cost(i)):
    k = load.index(min(load))
    groups[k].append(node)
    load[k] += cost(node)
for k, g in enumerate(groups):
    pathlib.Path(out, f"worker-{k}.ids").write_text("\n".join(g) + "\n")
print(f"{len(ids)} escenarios en {n} contenedores; carga estimada por contenedor (s): " +
      ", ".join(f"{x:.0f}" for x in load))
PY

# 3) un contenedor por grupo; cada uno ejecuta su lista (node ids: el argumento va entero, con sus espacios)
PIDS=()
for k in $(seq 0 $((N - 1))); do
  NODES=()
  while IFS= read -r line; do [ -n "$line" ] && NODES+=("$line"); done < "$RUNS/worker-$k.ids"
  [ "${#NODES[@]}" -gt 0 ] || continue
  (
    set +e
    "$ROOT/mal-ui/docker/run.sh" env MAL_UI_TIMING="${MAL_UI_TIMING:-0}" \
      /work/mal-ui/docker/run-scenarios.sh --durations=40 "${NODES[@]}" > "$RUNS/worker-$k.log" 2>&1
    echo $? > "$RUNS/worker-$k.exit"
  ) &
  PIDS+=($!)
done
for pid in "${PIDS[@]}"; do wait "$pid" || true; done

# 4) resumen: totales, fallos y tiempo de pared
END=$(date +%s)
echo "== resumen ($RUNS) =="
grep -h -E "^=+ .*(passed|failed|error).* in [0-9.]+s" "$RUNS"/worker-*.log || true
grep -h "^FAILED" "$RUNS"/worker-*.log || true
echo "tiempo de pared: $((END - START)) s"
for f in "$RUNS"/worker-*.exit; do
  [ -e "$f" ] || continue
  [ "$(cat "$f")" = "0" ] || { echo "contenedor con codigo distinto de 0: $f"; RC=1; }
done
exit "${RC:-0}"
