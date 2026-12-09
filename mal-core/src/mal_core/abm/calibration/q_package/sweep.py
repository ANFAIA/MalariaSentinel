"""Sweep of radii x variables, model selection and the Pareto front (plan section 6, points 6 and 7)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .metrics import score
from .models import FAMILIES, RADII, FeatureSet, Model, fit_family, log_loss

TOLERANCE = 0.01          # criterion (c): 1 % of log-loss


def grid() -> list[FeatureSet]:
    """Every radius of D-A x (wind in / out) x (animals in / out). The base inputs (counts, nearest
    distance, local bin density) are always in; each candidate variable enters or not (decisions 8, 9)."""
    return [FeatureSet(r, w, a) for r in RADII for w in (False, True) for a in (False, True)]


def group_folds(layout_ids: np.ndarray, n_folds: int = 5, seed: int = 0) -> list[np.ndarray]:
    """Split the layouts into n_folds folds by layout id, so that a layout never appears in both train and test."""
    ids = np.unique(layout_ids)
    rng = np.random.default_rng(seed)
    rng.shuffle(ids)
    return [np.flatnonzero(np.isin(layout_ids, ids[f::n_folds])) for f in range(n_folds)]


def cv_log_loss(family: str, fs: FeatureSet, train: pd.DataFrame, n_folds: int = 5) -> float:
    """Group-wise cross-validated log-loss on the training partition (groups = layouts)."""
    folds = group_folds(train["layout_id"].to_numpy(), n_folds)
    kt, k, q = train["k_truth"].to_numpy(float), train["k"].to_numpy(float), np.empty(len(train))
    for held in folds:
        mask = np.ones(len(train), bool)
        mask[held] = False
        m = fit_family(family, fs, train[mask])
        q[held] = m.predict(train.iloc[held])
    return log_loss(kt, k, q)


@dataclass
class Point:
    """One evaluated point of the sweep: feature set, family, cross-validated log-loss and parameter count."""
    group: str
    fs: FeatureSet
    family: str
    cv_log_loss: float
    n_params: int
    test: dict[str, dict]       # partition -> score
    model: Model | None = None


def evaluate_point(group: str, fs: FeatureSet, train: pd.DataFrame, tests: dict[str, pd.DataFrame],
                   families: tuple[str, ...] = FAMILIES, boot: int = 0) -> list[Point]:
    """Evaluate every family for one feature set: cross-validated log-loss, then the fit on the full train set."""
    out = []
    for fam in families:
        cv = cv_log_loss(fam, fs, train)
        m = fit_family(fam, fs, train)
        res = {name: score(df, m.predict(df), boot=boot) for name, df in tests.items()}
        out.append(Point(group, fs, fam, cv, m.n_params, res, m))
    return out


def choose_family(points: list[Point], tol: float = TOLERANCE) -> Point:
    """D-B criterion: the simplest model (fewest parameters) whose cross-validated log-loss is within
    ``tol`` of the best (never decided on the test partition)."""
    best = min(p.cv_log_loss for p in points)
    ok = [p for p in points if p.cv_log_loss <= best * (1.0 + tol)]
    return min(ok, key=lambda p: (p.n_params, p.cv_log_loss))


def pareto_front(rows: pd.DataFrame, cost: str = "cost_ns", loss: str = "test_log_loss") -> pd.Series:
    """Boolean mask of the non-dominated points (lower cost AND lower loss are better)."""
    c, l = rows[cost].to_numpy(), rows[loss].to_numpy()
    keep = np.ones(len(rows), bool)
    for i in range(len(rows)):
        dom = (c <= c[i]) & (l <= l[i]) & ((c < c[i]) | (l < l[i]))
        keep[i] = not dom.any()
    return pd.Series(keep, index=rows.index)


def recommend(front: pd.DataFrame, tol: float = TOLERANCE, loss: str = "test_log_loss",
              cost: str = "cost_ns") -> dict[str, Any]:
    """RECOMMENDATION only (decision 10: the author chooses the point). Criterion (c): the cheapest
    point of the front whose log-loss is within ``tol`` of the best of the front."""
    best = front[loss].min()
    ok = front[front[loss] <= best * (1.0 + tol)].sort_values(cost)
    row = ok.iloc[0]
    return {"label": row["label"], "family": row["family"], loss: float(row[loss]), cost: float(row[cost]),
            "best_log_loss_of_front": float(best), "rule": f"cheapest point of the front within {tol:.0%} of the best log-loss"}
