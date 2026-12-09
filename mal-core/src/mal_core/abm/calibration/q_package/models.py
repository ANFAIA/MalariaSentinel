"""Candidate forms of q (decision D-B): lookup table, logistic regression, small tree.

No neural network (D-B: no data justifies its implementation cost). The logistic regression is
the default and the only form the C++ engine loads (``LogisticRoundModel``); the table and the
tree are evaluated here, on the same partitions, as the baseline and the alternative of D-B.

Features are the named transforms of ``round_model.hpp`` (``round_feature_value``) computed here
from the SAME raw inputs the engine logs; ``tests/test_q_package.py`` checks the two against each
other through the engine.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import minimize

RADII = (50, 70, 100, 150, 200, 250, 300)
MAX_RADIUS = 300.0
EPS = 1e-6


def feature_columns(df: pd.DataFrame, names: list[str], query_radius: float) -> np.ndarray:
    """Matrix (rows x features) of the named features; mirrors ``round_feature_value``."""
    cols = []
    for nm in names:
        if nm.startswith("ln_n_"):
            cols.append(np.log1p(df[f"n{int(nm[5:])}"].to_numpy(float)))
        elif nm == "d_near":
            d = df["d"].to_numpy(float)
            d = np.where(d < 0.0, query_radius, np.minimum(d, query_radius))
            cols.append(d / query_radius)
        elif nm == "crowd":
            cols.append(df["crowd"].to_numpy(float))
        elif nm == "wind_u":
            cols.append(df["wu"].to_numpy(float))
        elif nm == "wind_v":
            cols.append(df["wv"].to_numpy(float))
        elif nm == "wind_speed":
            cols.append(np.hypot(df["wu"].to_numpy(float), df["wv"].to_numpy(float)))
        elif nm == "ln_animals":
            cols.append(np.log1p(np.maximum(df["animals_km2"].to_numpy(float), 0.0)))
        else:
            raise ValueError(f"unknown feature {nm!r}")
    return np.column_stack(cols)


@dataclass(frozen=True)
class FeatureSet:
    """One point of the sweep: the largest radius, and which candidate variables enter."""
    radius: int
    wind: bool
    animals: bool
    crowd: bool = True

    @property
    def names(self) -> list[str]:
        """Feature names of the feature set: log counts per radius, the nearest distance, and the optional crowd, wind and animal terms."""
        out = [f"ln_n_{r}" for r in RADII if r <= self.radius] + ["d_near"]
        if self.crowd:
            out.append("crowd")
        if self.wind:
            out += ["wind_u", "wind_v", "wind_speed"]
        if self.animals:
            out.append("ln_animals")
        return out

    @property
    def label(self) -> str:
        """Short label of the feature set, such as R50+wind+animals."""
        return f"R{self.radius}" + ("+wind" if self.wind else "") + ("+animals" if self.animals else "")


def _bce(p_hat: np.ndarray, q: np.ndarray, w: np.ndarray) -> float:
    q = np.clip(q, EPS, 1.0 - EPS)
    return float(-(w * (p_hat * np.log(q) + (1.0 - p_hat) * np.log1p(-q))).sum() / w.sum())


def log_loss(k_truth: np.ndarray, k: np.ndarray, q: np.ndarray) -> float:
    """Log-loss on HARD outcomes: every one of the k females of a position is a Bernoulli(q) trial."""
    q = np.clip(q, EPS, 1.0 - EPS)
    n = k.sum()
    return float(-(k_truth * np.log(q) + (k - k_truth) * np.log1p(-q)).sum() / n)


class Model:
    """Base class of the round models: a fitted probability of a female round bite given the features."""
    family = "base"
    n_params = 0

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        """Predicted probability for each row of df. Implemented by each family."""
        raise NotImplementedError


@dataclass
class Logistic(Model):
    """Logistic round model: standardised features and an intercept, fitted by weighted log-loss."""
    fs: FeatureSet
    l2: float = 1e-4
    family = "logistic"
    mean: np.ndarray = field(default=None, repr=False)
    scale: np.ndarray = field(default=None, repr=False)
    coef: np.ndarray = field(default=None, repr=False)
    intercept: float = 0.0

    @property
    def n_params(self) -> int:  # type: ignore[override]
        """Number of fitted parameters: the intercept plus one per feature."""
        return len(self.fs.names) + 1

    def fit(self, df: pd.DataFrame) -> "Logistic":
        """Fit the standardised logistic regression to the per-query proportions by weighted log-loss."""
        x = feature_columns(df, self.fs.names, float(self.fs.radius))
        self.mean = x.mean(axis=0)
        self.scale = np.where(x.std(axis=0) > 1e-9, x.std(axis=0), 1.0)
        z = (x - self.mean) / self.scale
        p_hat = (df["k_truth"] / df["k"]).to_numpy(float)
        w = df["k"].to_numpy(float)

        def loss(theta: np.ndarray) -> tuple[float, np.ndarray]:
            """Weighted log-loss and its gradient for the logistic fit."""
            b, c = theta[0], theta[1:]
            s = b + z @ c
            q = 1.0 / (1.0 + np.exp(-np.clip(s, -40, 40)))
            qc = np.clip(q, EPS, 1.0 - EPS)
            val = -(w * (p_hat * np.log(qc) + (1.0 - p_hat) * np.log1p(-qc))).sum() / w.sum()
            val += self.l2 * float(c @ c)
            r = w * (q - p_hat) / w.sum()
            return val, np.concatenate([[r.sum()], z.T @ r + 2.0 * self.l2 * c])

        res = minimize(loss, np.zeros(1 + z.shape[1]), jac=True, method="L-BFGS-B", options={"maxiter": 500})
        self.intercept, self.coef = float(res.x[0]), res.x[1:].copy()
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        """Predicted probability from the standardised features through the logistic link."""
        z = (feature_columns(df, self.fs.names, float(self.fs.radius)) - self.mean) / self.scale
        return 1.0 / (1.0 + np.exp(-np.clip(self.intercept + z @ self.coef, -40, 40)))

    def to_json(self, *, model_id: str, species: str, cascade_version: str, cascade_hash: str,
                heuristic_mode: str = "oracle") -> dict[str, Any]:
        """The file ``LogisticRoundModel::from_file`` reads (schema malaria-sentinel.round-model v1)."""
        return {"schema": "malaria-sentinel.round-model", "schema_version": 1, "family": "logistic",
                "model_id": model_id, "species": species, "cascade_version": cascade_version,
                "cascade_params_hash": cascade_hash, "heuristic_mode": heuristic_mode,
                "features": self.fs.names, "mean": [float(v) for v in self.mean],
                "scale": [float(v) for v in self.scale], "coef": [float(v) for v in self.coef],
                "intercept": float(self.intercept), "query_radius_m": float(self.fs.radius)}


@dataclass
class Tree(Model):
    """Regression-tree round model: a depth-limited tree fitted to the per-query proportions."""
    fs: FeatureSet
    max_depth: int = 5
    min_leaf_frac: float = 0.005
    family = "tree"
    _tree: Any = field(default=None, repr=False)

    @property
    def n_params(self) -> int:  # type: ignore[override]
        """Number of leaves of the fitted tree, or 0 before fitting."""
        return int(self._tree.get_n_leaves()) if self._tree is not None else 0

    def fit(self, df: pd.DataFrame) -> "Tree":
        """Fit a depth-limited regression tree to the per-query proportions."""
        from sklearn.tree import DecisionTreeRegressor

        x = feature_columns(df, self.fs.names, float(self.fs.radius))
        p_hat = (df["k_truth"] / df["k"]).to_numpy(float)
        self._tree = DecisionTreeRegressor(
            max_depth=self.max_depth, min_samples_leaf=max(5, int(self.min_leaf_frac * len(df))),
            random_state=0).fit(x, p_hat, sample_weight=df["k"].to_numpy(float))
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        """Predicted probability from the tree, clipped to the open interval (EPS, 1 - EPS)."""
        return np.clip(self._tree.predict(feature_columns(df, self.fs.names, float(self.fs.radius))), EPS, 1 - EPS)

    def to_json(self, *, model_id: str, species: str, cascade_version: str, cascade_hash: str,
                heuristic_mode: str = "oracle") -> dict[str, Any]:
        """The file ``TreeRoundModel`` reads: sklearn's node arrays (leaf = feature -1), leaf values clipped
        to [EPS, 1 - EPS] as ``predict`` does. Thresholds are compared in float32 on both sides."""
        t = self._tree.tree_
        feature = [int(f) if f >= 0 else -1 for f in t.feature]
        return {"schema": "malaria-sentinel.round-model", "schema_version": 1, "family": "tree",
                "model_id": model_id, "species": species, "cascade_version": cascade_version,
                "cascade_params_hash": cascade_hash, "heuristic_mode": heuristic_mode,
                "features": self.fs.names, "query_radius_m": float(self.fs.radius),
                "node_feature": feature, "node_threshold": [float(v) for v in t.threshold],
                "node_left": [int(v) for v in t.children_left], "node_right": [int(v) for v in t.children_right],
                "node_value": [float(np.clip(v, EPS, 1 - EPS)) for v in t.value[:, 0, 0]]}


@dataclass
class Table(Model):
    """Lookup table (D-B baseline): the count at the radius and the nearest distance quantised, plus
    the wind speed / animal density when those variables enter. A cell holds the mean soft label shrunk
    towards its parent (the coarser table) with a prior of ``prior`` pseudo-trials."""
    fs: FeatureSet
    prior: float = 20.0
    family = "table"
    _cells: dict = field(default_factory=dict, repr=False)
    _edges: dict = field(default_factory=dict, repr=False)
    _marginal: float = 0.5
    _parents: dict = field(default_factory=dict, repr=False)

    @property
    def n_params(self) -> int:  # type: ignore[override]
        """Number of cells of the lookup table."""
        return len(self._cells)

    def _keys(self, df: pd.DataFrame) -> list[np.ndarray]:
        n = df[f"n{self.fs.radius}"].to_numpy(float)
        d = df["d"].to_numpy(float)
        d = np.where(d < 0.0, self.fs.radius, np.minimum(d, self.fs.radius))
        keys = [np.digitize(n, [1, 2, 3, 5, 9, 17, 33, 65]),
                np.digitize(d, np.array([10, 25, 50, 75, 100, 150, 200]) * self.fs.radius / 300.0)]
        if self.fs.wind:
            keys.append(np.digitize(np.hypot(df["wu"].to_numpy(float), df["wv"].to_numpy(float)),
                                    [0.1, 0.3, 0.6, 1.5, 3.0]))
        if self.fs.animals:
            keys.append(np.digitize(df["animals_km2"].to_numpy(float), self._edges["animals"]))
        return keys

    def fit(self, df: pd.DataFrame) -> "Table":
        """Fit the lookup table: cells by radius count, distance and optional animal terciles, with the marginal rate as fallback."""
        if self.fs.animals:
            self._edges["animals"] = np.quantile(df["animals_km2"].to_numpy(float), [1 / 3, 2 / 3])
        k_t, k = df["k_truth"].to_numpy(float), df["k"].to_numpy(float)
        self._marginal = float(k_t.sum() / k.sum())
        keys = self._keys(df)
        # parent chain: drop the last key one at a time (the marginal at the root)
        acc: dict[tuple, list[float]] = {}
        for depth in range(1, len(keys) + 1):
            for key, a, b in zip(zip(*keys[:depth]), k_t, k):
                s = acc.setdefault(key, [0.0, 0.0])
                s[0] += a
                s[1] += b
        self._cells = {}
        for key in sorted(acc, key=len):
            parent = self._cells.get(key[:-1], self._marginal) if len(key) > 1 else self._marginal
            a, b = acc[key]
            self._cells[key] = (a + self.prior * parent) / (b + self.prior)
        self._depth = len(keys)
        return self

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        """Predicted probability by lookup. A cell never seen backs off to the longest known prefix of its key."""
        keys = list(zip(*self._keys(df)))
        out = np.empty(len(df))
        for i, key in enumerate(keys):
            v = self._cells.get(key)
            if v is None:                            # a cell never seen: back off to the longest known prefix
                for cut in range(len(key) - 1, 0, -1):
                    v = self._cells.get(key[:cut])
                    if v is not None:
                        break
            out[i] = self._marginal if v is None else v
        return np.clip(out, EPS, 1 - EPS)


FAMILIES = ("table", "logistic", "tree")


def fit_family(family: str, fs: FeatureSet, df: pd.DataFrame, **kw: Any) -> Model:
    """Fit a model of the given family (logistic, tree or table) on the training rows."""
    if family == "logistic":
        return Logistic(fs, **kw).fit(df)
    if family == "tree":
        return Tree(fs, **kw).fit(df)
    if family == "table":
        return Table(fs, **kw).fit(df)
    raise ValueError(family)


def save_model_json(model: Model, path: str, **meta: Any) -> None:
    """Write a model to a JSON file."""
    from pathlib import Path

    Path(path).write_text(json.dumps(model.to_json(**meta), indent=2) + "\n")
