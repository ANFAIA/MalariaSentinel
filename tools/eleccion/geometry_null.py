"""CONTROL (no es una regla del motor ni una propuesta): expectativa de la heterogeneidad que producirian
solo la geometria de la cascada (la hembra que parte de un punto uniforme se posa sobre la persona mas
cercana si esta a <= olfactory_radius) y un campo de partida uniforme. Se obtiene por Monte Carlo
espacial: se lanzan puntos uniformes en el nucleo, cada uno se asigna a la persona mas cercana (si
d <= r_olf) y la exposicion relativa e_i de cada persona es la fraccion de puntos que le tocan; las
picaduras esperadas son Poisson(mean * e_i / mean(e))."""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree


def exposure(hx, hy, core, r_olf=50.0, n_pts=2_000_000, rng=None, centre=(5000.0, 5000.0)):
    rng = rng or np.random.default_rng(1)
    cx, cy, rr = core
    ang = rng.random(n_pts) * 2 * np.pi
    rad = rr * np.sqrt(rng.random(n_pts))
    px, py = cx + rad * np.cos(ang), cy + rad * np.sin(ang)
    tree = cKDTree(np.c_[hx, hy])
    d, i = tree.query(np.c_[px, py])
    ok = d <= r_olf
    e = np.bincount(i[ok], minlength=len(hx)).astype(float)
    inside = np.hypot(hx - cx, hy - cy) <= rr * 0.999
    return e, inside


def poisson_metrics(e, inside, mean_bites, rng, reps=50):
    from analysis import concentration
    eo = e[inside]
    lam = mean_bites * eo / eo.mean()
    acc = {}
    for _ in range(reps):
        c = rng.poisson(lam).astype(float)
        m = concentration(c[c > 0], c)
        for k, v in m.items():
            acc.setdefault(k, []).append(v)
    return {k: float(np.nanmean(v)) for k, v in acc.items()}
