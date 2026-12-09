"""Metrics of the package: log-loss, ECE (calibration against the oracle) and the aggregate."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .models import EPS, log_loss


def ece(k_truth: np.ndarray, k: np.ndarray, q: np.ndarray, bins: int = 10) -> float:
    """Expected calibration error with equal-width bins on q and HARD outcomes (the k females of a
    position are k Bernoulli trials): sum_b (n_b / N) |observed_b - mean_q_b|."""
    idx = np.minimum((np.clip(q, 0.0, 1.0) * bins).astype(int), bins - 1)
    n = k.sum()
    total = 0.0
    for b in range(bins):
        m = idx == b
        if not m.any():
            continue
        nb = k[m].sum()
        obs = k_truth[m].sum() / nb
        pred = float((q[m] * k[m]).sum() / nb)
        total += nb / n * abs(obs - pred)
    return float(total)


def reliability(k_truth: np.ndarray, k: np.ndarray, q: np.ndarray, bins: int = 10) -> list[dict]:
    """Reliability table: the mean predicted probability against the observed fraction in each probability bin."""
    idx = np.minimum((np.clip(q, 0.0, 1.0) * bins).astype(int), bins - 1)
    rows = []
    for b in range(bins):
        m = idx == b
        if m.any():
            nb = float(k[m].sum())
            rows.append({"bin": b, "n": nb, "mean_q": float((q[m] * k[m]).sum() / nb),
                         "observed": float(k_truth[m].sum() / nb)})
    return rows


def aggregate_error(k_truth: np.ndarray, k: np.ndarray, q: np.ndarray) -> float:
    """Relative error of the expected number of human rounds: sum q / sum truth - 1."""
    return float((q * k).sum() / k_truth.sum() - 1.0)


def score(df: pd.DataFrame, q: np.ndarray, *, boot: int = 0, seed: int = 0) -> dict:
    """Log-loss, ECE and aggregate error of ``q`` on the configurations of ``df``; with ``boot`` > 0 a
    percentile interval of the ECE by resampling LAYOUTS (the unit of the partition)."""
    kt, k = df["k_truth"].to_numpy(float), df["k"].to_numpy(float)
    out = {"log_loss": log_loss(kt, k, q), "ece": ece(kt, k, q), "aggregate_error": aggregate_error(kt, k, q),
           "n_configs": int(len(df)), "n_females": int(k.sum())}
    if boot > 0:
        rng = np.random.default_rng(seed)
        groups = df["layout_id"].to_numpy()
        ids = np.unique(groups)
        pos = {g: np.flatnonzero(groups == g) for g in ids}
        vals = []
        for _ in range(boot):
            pick = rng.choice(ids, len(ids))
            sel = np.concatenate([pos[g] for g in pick])
            vals.append(ece(kt[sel], k[sel], q[sel]))
        out["ece_ci95"] = [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]
    return out


def entropy_floor(df: pd.DataFrame) -> float:
    """Log-loss of the empirical soft labels themselves (the floor no q can beat on this sample,
    up to the sampling noise of K): the part of the log-loss that is the oracle's own randomness."""
    p = np.clip((df["k_truth"] / df["k"]).to_numpy(float), EPS, 1 - EPS)
    return log_loss(df["k_truth"].to_numpy(float), df["k"].to_numpy(float), p)
