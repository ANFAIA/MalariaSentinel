"""CONTROLES estadisticos (no son reglas del motor): Poisson uniforme y 'solo geometria' (persona mas
cercana de un campo de partida uniforme) para la aldea del informe, a varias medias de picaduras por persona."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np, pandas as pd, lib, geometry_null as gn
from analysis import concentration

rows = []
for seed in range(20261202, 20261207):
    g = lib.h.generate_humans({"count": 100000, "seed": seed, "width_m": 10000., "height_m": 10000., "state": "S"})
    hx = np.array([p["x"] for p in g]); hy = np.array([p["y"] for p in g])
    e, inside = gn.exposure(hx, hy, (5000., 5000., 1500.), r_olf=1e9)
    for mean in (2.1, 2.5, 7.1):
        m = gn.poisson_metrics(e, inside, mean, np.random.default_rng(seed))
        rows.append({"modelo": "solo geometria (Voronoi)", "media": mean, "seed": seed, **{k: m[k] for k in ("disp_index", "gini_at_risk", "top5pct_at_risk", "top20pct_at_risk")}})
        rng = np.random.default_rng(seed)
        acc = []
        for _ in range(50):
            c = rng.poisson(mean, inside.sum()).astype(float)
            acc.append(concentration(c[c > 0], c))
        rows.append({"modelo": "Poisson uniforme", "media": mean, "seed": seed,
                     **{k: float(np.mean([a[k] for a in acc])) for k in ("disp_index", "gini_at_risk", "top5pct_at_risk", "top20pct_at_risk")}})
d = pd.DataFrame(rows).groupby(["modelo", "media"]).mean(numeric_only=True).drop(columns="seed").round(3)
print(d)
d.to_csv(lib.REPO / "docs/plans/in-process/eleccion-persona/t11_nulos.csv")
